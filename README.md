# Video Transcode

简体中文 · [English](README.en.md)

## 简介

把 ComfyUI 中生成的本地视频转成适合交付的 MP4 文件。

**主要功能**

- 用 NVENC 将视频编码为 H.264 或 H.265 格式的 MP4
- 独立设置目标码率、峰值码率和音频码率
- 可选加密输出文件

<details>
<summary>常用参数的可选值</summary>

- [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) · `codec`  
  `h264` · `h265`
- [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) · `algorithm`  
  `AES-GCM` · `AES-CBC`

</details>

<a name="catalog"></a>

[查看参数与接线图](#ports)

## 示例

<details>
<summary>按目标码率转码视频</summary>

相关节点　[视频转码 H.264 / H.265（NVENC，可加密）](#node-1)

![按目标码率转码视频](docs-cn/art/workflow.svg)

![视频转码 H.264 / H.265（NVENC，可加密） 接线图](docs-cn/art/node-001.svg)

</details>

## ComfyUI 工作流

在画布上添加 [视频转码 H.264 / H.265（NVENC，可加密）](#node-1)。

将本地视频转为适合交付的 MP4 文件，分别设置视频目标码率、峰值码率和音频码率。硬件编码完成后，可按需要加密输出文件。

[通过 API 将视频转码为 H.264 · JSON](workflows/video_transcode_api.json)

<a name="install"></a>

## 安装

先安装 [ComfyUI](https://github.com/Comfy-Org/ComfyUI) 和 `comfy-cli`，将 CLI 指向提供此版本的 Registry。

```bash
comfy node install comfyui-video-transcode-offline@1.0.3 --mode local --no-deps --exit-on-fail
```

`--no-deps` 会跳过依赖安装，运行时使用镜像和包中已有的依赖。重启 ComfyUI 后，双击画布搜索 `视频转码 H.264 / H.265（NVENC，可加密）`。

参考环境为 Linux x86_64、Python 3.12 和 ComfyUI 0.48.1。

<a name="ports"></a>

## 参数与接线图

<a name="node-1"></a>

<details>
<summary>视频转码 H.264 / H.265（NVENC，可加密）</summary>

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

</details>

---

[打包说明](PACKAGING.md)

<a name="original"></a>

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
