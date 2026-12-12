# nvenc_gpu_filter：转码用的预加载库

给转码的 ffmpeg 子进程用的一个小库（`LD_PRELOAD`），解决多卡机器上"每个 pod 只分到一张卡时 NVENC 开不了"的问题。背景见上一级 [README](../README.md) 的"多卡机器"一节。

## 它做什么

驱动返回"整机显卡列表"之后，把容器里没有设备节点（`/dev/nvidiaN`）的显卡从列表里去掉。别的调用一律原样通过。

- 判断依据是容器里实际存在的 `/dev/nvidiaN`，不看 `NVIDIA_VISIBLE_DEVICES`。
- 任何一步查不清（查询失败、`/proc` 读不到、过滤后为空）都原样放行，不猜。
- 原始调用的返回值和 `errno` 不改。

## 哪个镜像要加

- **5090 镜像要加**（`comfyui-rtx5090-*`，RTX 5090、RTX PRO 5000、RTX PRO 6000 的 pod 都用它）。
- **H200 镜像不需要加。**

## 放进镜像

要在目标镜像里编译。别处编好的二进制可能因为系统 C 库版本不够而加载不上。节点包装进镜像之后加两步：

```dockerfile
RUN gcc -shared -fPIC -O2 -o /usr/local/lib/libnvenc_gpu_filter.so /app/ComfyUI/custom_nodes/comfyui-video-transcode/preload/nvenc_gpu_filter.c -ldl
ENV VIDEO_TRANSCODE_PRELOAD=/usr/local/lib/libnvenc_gpu_filter.so
```

- 成品约 16 KB，只依赖系统 C 库。
- 不要写 `ENV LD_PRELOAD=...`，也不要写进 `/etc/ld.so.preload`。那样镜像里所有进程都会加载它；节点只需要转码的 ffmpeg 加载。

## 验证

在 pod 里对比加库前后（不加库失败、加库成功，说明这个 pod 需要它并且它生效了）：

```bash
ffmpeg -v error -f lavfi -i testsrc=d=1:s=1280x720 -c:v h264_nvenc -f null - && echo NVENC_OK
```

```bash
LD_PRELOAD=$VIDEO_TRANSCODE_PRELOAD NVENC_GPU_FILTER_DEBUG=1 ffmpeg -v error -f lavfi -i testsrc=d=1:s=1280x720 -c:v h264_nvenc -f null - && echo NVENC_OK
```

设了 `NVENC_GPU_FILTER_DEBUG=1` 时，库会在 stderr 打一行过滤结果，例如 `显卡列表 8 张 -> 1 张`。

## 实测范围

- 驱动 580.105.08 和 580.178.04（后者没有修这个问题）。
- RTX 5090、RTX PRO 5000、RTX PRO 6000，4 卡、7 卡、8 卡的机器。
- `h264_nvenc`、`hevc_nvenc`，以及显卡解码（`-hwaccel cuda`）。

没有实测：一个 pod 分到多张卡的情况；"查不清就原样放行"的分支（现网造不出查询失败）。

## 驱动升级后

库依赖驱动内部的几个数据结构。驱动换版本后：

1. 对照新版本的公开头文件核对源码开头列的结构定义。
2. 重跑上面的验证命令。
3. 如果新驱动已经修了这个问题（不加库也能开），就可以把库和环境变量从镜像里去掉。

## 来源

源码是自己写的。数据结构和常量参照 NVIDIA `open-gpu-kernel-modules` 580.105.08（MIT 许可）的公开头文件：`ctrl0000gpu.h`、`nvos.h`、`nv_escape.h`、`nv-ioctl-numbers.h`。
