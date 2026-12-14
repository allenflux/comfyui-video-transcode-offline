<h1 align="center"><img width="100%" src="docs-cn/art/header.svg" alt="Video Transcode · 用显卡按目标码率转码本地视频"></h1>

<p align="center"><a href="#catalog"><img src="docs-cn/art/catalog.svg" alt="节点索引" width="144"></a>　<a href="#install"><img src="docs-cn/art/setup.svg" alt="安装指南" width="144"></a></p>

通过 FFmpeg 和 NVIDIA NVENC 将本地视频转为 H.264 或 H.265 编码的 MP4，可调整码率并选择加密输出。转码直接处理文件，适合放在成片交付环节。

## 使用示例

![指定本地视频路径 → 选择编码格式 → 调整目标码率 → 硬件转码生成成片](docs-cn/art/workflow.svg)

<a name="install"></a>

## 安装与定位

接口参考版本 **1.0.3**　·　**1** 个节点　·　部署基线 **Linux x86_64 / Python 3.12 / ComfyUI 0.48.1**

配置好对应的 Registry 后，执行以下命令。`--no-deps` 会跳过依赖安装，运行时使用镜像和包内提供的依赖。

```bash
comfy node install comfyui-video-transcode-offline@1.0.3 --mode local --no-deps --exit-on-fail
```

重启 ComfyUI 后，在画布上双击并搜索 **视频转码 H.264 / H.265（NVENC，可加密）**。导入 API 工作流时，用下表中的 `class_type` 核对节点标识。

<a name="catalog"></a>

## 节点索引

点击节点名查看接线图。实线表示必填输入或输出，虚线表示可选输入。`COMBO` 表示下拉选择。端口较多时，图中每组展示前四项，完整顺序见图下方的表格。

| 节点接线图 | 工作流 class_type | 必填 / 可选 | 输出类型 |
|:---|:---|---:|:---|
| [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) | `VideoTranscodeH264` | 6 / 5 | `STRING` |

<a name="node-1"></a>

### 视频转码 H.264 / H.265（NVENC，可加密）

工作流标识 `VideoTranscodeH264`　·　菜单 `VideoTranscode`

![视频转码 H.264 / H.265（NVENC，可加密） · 接线图](docs-cn/art/node-001.svg)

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

## 参考资料

[打包说明](PACKAGING.md)　 / 　[原版说明](#original)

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
