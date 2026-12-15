# Video Transcode

[简体中文](README.md) · English

## About

Transcode local videos to H.264 or H.265 MP4 files with FFmpeg and NVIDIA NVENC. Set video and audio bitrates and optionally encrypt the output.

**Features**

- NVENC encoding to MP4 with H.264 or H.265
- Separate target, peak and audio bitrate controls
- Optional encryption of the output file

<details>
<summary>Supported options for common parameters</summary>

- [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) · `codec`  
  `h264` · `h265`
- [视频转码 H.264 / H.265（NVENC，可加密）](#node-1) · `algorithm`  
  `AES-GCM` · `AES-CBC`

</details>

<a name="catalog"></a>

[View parameters and wiring diagram](#ports)

## Examples

<details>
<summary>Transcode video at a target bitrate</summary>

Nodes · [视频转码 H.264 / H.265（NVENC，可加密）](#node-1)

![Transcode video at a target bitrate (Chinese diagram)](docs-cn/art/workflow.svg)

![视频转码 H.264 / H.265（NVENC，可加密） wiring diagram](docs-cn/art/node-001.svg)

</details>

## ComfyUI workflow

Start with [视频转码 H.264 / H.265（NVENC，可加密）](#node-1).

1. Specify the local video path.
2. Choose a video codec.
3. Adjust the target bitrate.
4. Encode the final video with NVENC.

[Transcode video to H.264 through the API · JSON](workflows/video_transcode_api.json)

<a name="install"></a>

## Installation

Install [ComfyUI](https://github.com/Comfy-Org/ComfyUI) and `comfy-cli`, then configure the CLI to use the registry that hosts this version.

```bash
comfy node install comfyui-video-transcode-offline@1.0.3 --mode local --no-deps --exit-on-fail
```

`--no-deps` skips dependency installation. The package uses the libraries in the image and the bundle. Restart ComfyUI, double-click the canvas and search for `视频转码 H.264 / H.265（NVENC，可加密）`.

Reference environment · Linux x86_64 · Python 3.12 · ComfyUI 0.48.1

<a name="ports"></a>

## Parameters and wiring

<a name="node-1"></a>

<details>
<summary>视频转码 H.264 / H.265（NVENC，可加密）</summary>

Workflow ID `VideoTranscodeH264` · Menu `VideoTranscode`

![视频转码 H.264 / H.265（NVENC，可加密） · wiring diagram](docs-cn/art/node-001.svg)

| Direction | Port or parameter | Type | Values or description |
|:---|:---|:---|:---|
| Required | `video_path` | `STRING` | Text |
| Required | `encrypt` | `BOOLEAN` | Boolean |
| Required | `key` | `STRING` | Text |
| Required | `video_bitrate_kbps` | `INT` | 100 to 100000 |
| Required | `max_bitrate_kbps` | `INT` | 100 to 100000 |
| Required | `audio_bitrate_kbps` | `INT` | 32 to 512 |
| Optional | `codec` | `COMBO` | Dropdown |
| Optional | `speed` | `COMBO` | Dropdown |
| Optional | `algorithm` | `COMBO` | Dropdown |
| Optional | `filename_prefix` | `STRING` | Text |
| Optional | `subfolder` | `STRING` | Text |
| Output 1 | `output_path` | `STRING` | Text |
| Output 2 | `result_json` | `STRING` | Text |

This node can serve as a workflow output.

</details>

---

[Packaging](PACKAGING.md) · [Original documentation](README.md#original)
