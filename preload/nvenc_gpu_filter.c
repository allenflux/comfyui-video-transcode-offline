/*
 * nvenc_gpu_filter —— 给 ffmpeg 子进程用的预加载库（LD_PRELOAD）。
 *
 * 背景：NVIDIA 570 以后的驱动里，NVENC/NVDEC 的库初始化时会向驱动要"整机已挂载的显卡列表"，
 * 然后去打开列表里某一张卡的 /dev/nvidiaN。容器里只有自己那张卡的设备节点，于是只有刚好分到
 * 那张卡的容器能用硬件编解码。
 *
 * 做法：只改一件事——驱动返回显卡列表（NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS）之后，
 * 把容器里没有设备节点的显卡从列表里去掉。判断依据是容器里实际存在的 /dev/nvidiaN，
 * 不看 NVIDIA_VISIBLE_DEVICES。
 *
 * 原则：任何一步查不清（查询失败、/proc 读不到、结果为空）都原样放行，不猜。
 * 原始 ioctl 的返回值和 errno 不改。
 *
 * 数据结构取自 NVIDIA open-gpu-kernel-modules 580.105.08（MIT 许可）：
 *   ctrl0000gpu.h、nvos.h、nv_escape.h、nv-ioctl-numbers.h
 * 已实测的驱动：580.105.08、580.178.04。驱动升级后要重新核对并重测。
 *
 * 编译（要在目标镜像里编，别处编好的二进制可能因为系统 C 库版本不够而加载不上）：
 *   gcc -shared -fPIC -O2 -Wall -Wextra -o libnvenc_gpu_filter.so nvenc_gpu_filter.c -ldl
 * 调试：环境变量 NVENC_GPU_FILTER_DEBUG=1 时把每次过滤的结果打到 stderr。
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>

#define NV_IOCTL_MAGIC 'F'
#define NV_ESC_RM_CONTROL 0x2A
#define NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS 0x201U
#define NV0000_CTRL_CMD_GPU_GET_PCI_INFO 0x21bU
#define NV0000_CTRL_GPU_MAX_ATTACHED_GPUS 32U
#define NV0000_CTRL_GPU_INVALID_ID 0xffffffffU
#define NVIDIA_CHAR_MAJOR 195U
#define NVIDIACTL_MINOR 255U

/* NVOS54_PARAMETERS */
typedef struct {
    uint32_t hClient;
    uint32_t hObject;
    uint32_t cmd;
    uint32_t flags;
    uint64_t params __attribute__((aligned(8)));
    uint32_t paramsSize;
    uint32_t status;
} rm_control_t;

/* NV0000_CTRL_GPU_GET_ATTACHED_IDS_PARAMS */
typedef struct {
    uint32_t gpuIds[NV0000_CTRL_GPU_MAX_ATTACHED_GPUS];
} attached_ids_t;

/* NV0000_CTRL_GPU_GET_PCI_INFO_PARAMS */
typedef struct {
    uint32_t gpuId;
    uint32_t domain;
    uint16_t bus;
    uint16_t slot;
} pci_info_t;

_Static_assert(sizeof(rm_control_t) == 32, "NVOS54_PARAMETERS 大小不对");
_Static_assert(sizeof(attached_ids_t) == 128, "GET_ATTACHED_IDS 参数大小不对");
_Static_assert(sizeof(pci_info_t) == 12, "GET_PCI_INFO 参数大小不对");

#define RM_CONTROL_REQUEST _IOWR(NV_IOCTL_MAGIC, NV_ESC_RM_CONTROL, rm_control_t)

typedef int (*ioctl_fn)(int, unsigned long, ...);

static ioctl_fn real_ioctl(void) {
    static ioctl_fn cached;
    if (!cached) {
        cached = (ioctl_fn)dlsym(RTLD_NEXT, "ioctl");
    }
    return cached;
}

static int debug_enabled(void) {
    const char *value = getenv("NVENC_GPU_FILTER_DEBUG");
    return value && value[0] && value[0] != '0';
}

static int is_nvidiactl(int fd) {
    struct stat st;
    return fstat(fd, &st) == 0 && S_ISCHR(st.st_mode) && major(st.st_rdev) == NVIDIA_CHAR_MAJOR
           && minor(st.st_rdev) == NVIDIACTL_MINOR;
}

/* 这张卡的设备号（/dev/nvidiaN 的 N）。查不到返回 -1。 */
static int device_minor(const pci_info_t *pci) {
    char path[96];
    char line[256];
    int found = -1;
    snprintf(path, sizeof(path), "/proc/driver/nvidia/gpus/%04x:%02x:%02x.0/information",
             pci->domain, (unsigned)pci->bus, (unsigned)pci->slot);
    FILE *file = fopen(path, "r");
    if (!file) {
        return -1;
    }
    while (fgets(line, sizeof(line), file)) {
        int value;
        if (sscanf(line, "Device Minor: %d", &value) == 1) {
            found = value;
            break;
        }
    }
    fclose(file);
    return found;
}

/* 容器里有没有这张卡的设备节点，而且确实是这张卡。 */
static int device_node_present(int device) {
    char path[32];
    struct stat st;
    snprintf(path, sizeof(path), "/dev/nvidia%d", device);
    return stat(path, &st) == 0 && S_ISCHR(st.st_mode) && major(st.st_rdev) == NVIDIA_CHAR_MAJOR
           && (int)minor(st.st_rdev) == device;
}

/* 把容器里没有设备节点的显卡从列表里去掉。任何一步查不清就不动列表。 */
static void filter_attached_ids(int fd, const rm_control_t *control) {
    attached_ids_t *ids = (attached_ids_t *)(uintptr_t)control->params;
    uint32_t kept[NV0000_CTRL_GPU_MAX_ATTACHED_GPUS];
    unsigned total = 0;
    unsigned kept_count = 0;

    for (unsigned i = 0; i < NV0000_CTRL_GPU_MAX_ATTACHED_GPUS; i++) {
        uint32_t gpu_id = ids->gpuIds[i];
        if (gpu_id == NV0000_CTRL_GPU_INVALID_ID) {
            continue;
        }
        total++;
        pci_info_t pci = {.gpuId = gpu_id};
        rm_control_t query = {
            .hClient = control->hClient,
            .hObject = control->hObject,
            .cmd = NV0000_CTRL_CMD_GPU_GET_PCI_INFO,
            .params = (uint64_t)(uintptr_t)&pci,
            .paramsSize = sizeof(pci),
        };
        if (real_ioctl()(fd, RM_CONTROL_REQUEST, &query) != 0 || query.status != 0) {
            if (debug_enabled()) {
                fprintf(stderr, "[nvenc_gpu_filter] 查不到显卡 0x%x 的 PCI 位置，原样放行\n", gpu_id);
            }
            return;
        }
        int device = device_minor(&pci);
        if (device < 0) {
            if (debug_enabled()) {
                fprintf(stderr, "[nvenc_gpu_filter] 查不到显卡 0x%x 的设备号，原样放行\n", gpu_id);
            }
            return;
        }
        if (device_node_present(device)) {
            kept[kept_count++] = gpu_id;
        }
    }

    if (kept_count == 0 || kept_count == total) {
        return;
    }
    for (unsigned i = 0; i < NV0000_CTRL_GPU_MAX_ATTACHED_GPUS; i++) {
        ids->gpuIds[i] = i < kept_count ? kept[i] : NV0000_CTRL_GPU_INVALID_ID;
    }
    if (debug_enabled()) {
        fprintf(stderr, "[nvenc_gpu_filter] 显卡列表 %u 张 -> %u 张\n", total, kept_count);
    }
}

int ioctl(int fd, unsigned long request, ...) {
    va_list args;
    va_start(args, request);
    void *argument = va_arg(args, void *);
    va_end(args);

    ioctl_fn next = real_ioctl();
    if (!next) {
        errno = ENOSYS;
        return -1;
    }
    int result = next(fd, request, argument);
    if (result != 0 || request != RM_CONTROL_REQUEST || !argument) {
        return result;
    }

    const rm_control_t *control = (const rm_control_t *)argument;
    if (control->cmd != NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS || control->status != 0
        || control->paramsSize != sizeof(attached_ids_t) || !control->params) {
        return result;
    }

    int saved_errno = errno;
    if (is_nvidiactl(fd)) {
        filter_attached_ids(fd, control);
    }
    errno = saved_errno;
    return result;
}
