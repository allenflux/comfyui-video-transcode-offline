# video transcode

通过 FFmpeg 和 NVIDIA NVENC 将本地视频转为 H.264 或 H.265 编码的 MP4，可调整码率并选择加密输出。转码直接处理文件，适合放在成片交付环节。

[节点索引](#catalog)　·　[打包说明](PACKAGING.md)　·　[原版说明](#original)

## 使用示例

```mermaid
flowchart LR
    A["指定本地视频路径"] --> B["选择编码格式"] --> C["调整目标码率"] --> D["硬件转码生成成片"]
    style A fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    style B fill:#ede9fe,stroke:#8b5cf6,color:#4c1d95
    style C fill:#ede9fe,stroke:#8b5cf6,color:#4c1d95
    style D fill:#ccfbf1,stroke:#0d9488,color:#134e4a
```

## 安装与定位

接口参考版本 **1.0.3**　·　**1** 个节点　·　部署基线 **Linux x86_64 / Python 3.12 / ComfyUI 0.48.1**

在已配置对应 Registry 的 ComfyUI 环境中，使用以下命令安装指定版本。`--no-deps` 会跳过依赖安装，运行时使用镜像和包内提供的依赖。

```bash
comfy node install comfyui-video-transcode-offline@1.0.3 --mode local --no-deps --exit-on-fail
```

重启 ComfyUI 后，在画布上双击并搜索 **视频转码 H.264 / H.265（NVENC，可加密）**。导入 API 工作流时，用下表中的 `class_type` 核对节点标识。

<a name="catalog"></a>

## 节点索引

点击节点名查看接线图。蓝色表示必填项，橙色表示可选项，绿色表示输出。`COMBO` 表示下拉选择。端口较多时，图中每组展示前四项，完整顺序见图下方的表格。

| 节点接线图 | 工作流 class_type | 必填 / 可选 | 输出类型 |
|:---|:---|---:|:---|
| [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) | `VideoTranscodeH264` | 6 / 5 | `STRING` |

<a name="node-1"></a>

### 视频转码 H.264 / H.265（NVENC，可加密）

工作流标识 `VideoTranscodeH264`　·　菜单 `VideoTranscode`

```mermaid
flowchart LR
    N["视频转码 H.264 / H.265 NVENC 可加密"]
    A["video_path · STRING<br/>encrypt · BOOLEAN<br/>key · STRING<br/>video_bitrate_kbps · INT<br/>另有 2 项"] -->|必填| N
    B["codec · COMBO<br/>speed · COMBO<br/>algorithm · COMBO<br/>filename_prefix · STRING<br/>另有 1 项"] -->|可选| N
    N -->|输出| Z["output_path · STRING<br/>result_json · STRING"]
    style N fill:#ede9fe,stroke:#8b5cf6,color:#4c1d95
    style A fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    style B fill:#fef3c7,stroke:#d97706,color:#78350f
    style Z fill:#ccfbf1,stroke:#0d9488,color:#134e4a
```

| 方向 | 端口或参数 | 数据类型 | 说明或取值 |
|:---|:---|:---|:---|
| 必填 | `video_path` | `STRING` | 文本 |
| 必填 | `encrypt` | `BOOLEAN` | 布尔值 |
| 必填 | `key` | `STRING` | 文本 |
| 必填 | `video_bitrate_kbps` | `INT` | 100 ～ 100000 |
| 必填 | `max_bitrate_kbps` | `INT` | 100 ～ 100000 |
| 必填 | `audio_bitrate_kbps` | `INT` | 32 ～ 512 |
| 可选 | `codec` | `COMBO` | 下拉选项 |
| 可选 | `speed` | `COMBO` | 下拉选项 |
| 可选 | `algorithm` | `COMBO` | 下拉选项 |
| 可选 | `filename_prefix` | `STRING` | 文本 |
| 可选 | `subfolder` | `STRING` | 文本 |
| 输出 1 | `output_path` | `STRING` | 文本 |
| 输出 2 | `result_json` | `STRING` | 文本 |

可作为工作流执行终点。

<a name="original"></a>

## 原版说明

<details>
<summary>展开查看原有文档、来源与版本说明</summary>

# comfyui-video-transcode-offline

Offline-ready, memory-guarded ComfyUI custom node pack (`comfyui-video-transcode`) prepared for air-gapped deployments and memory-bounded containers.

## Offline & Stability Hardening

- **Preflight RAM/VRAM OOM protection (`_offline_memory.py`)**: Guards large (`>= 64 MiB`) tensor allocations, concatenations, upscales, and batch repeats (`0` call sites) via ComfyUI `comfy.memory_management.check_cpu_allocation` (with cgroup v2/v1 fallback) and GPU free VRAM checks.
- **Zero startup/runtime pip installs**: Removed `install.py` / `requirements.txt` (`dependencies = []` in `pyproject.toml`) and neutralized `0` runtime pip call(s).
- **Offline-first model loading**: Enforced `local_files_only=True` on `0` HuggingFace loader/download call(s) (overridable via `COMFYUI_OFFLINE_ALLOW_DOWNLOAD=1`).
- **CPU-only & headless safety**: Guarded `0` `torch.cuda.empty_cache()` call(s) and `0` top-level `PromptServer.instance` reference(s).
- **Public sanitization**: 公开化元数据脱敏.
- **Built-in offline fallbacks**: none required.


</details>
