"""视频转码节点：本地视频路径进，H.264 或 H.265 的 MP4 成片出（可加密成 .bin），按 gifs 字段返回。"""
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

import folder_paths

from . import encryption
from . import transcode as engine

# gifs 里的 format 字段，取值和 VideoEncrypt 一致。
OUTPUT_FORMATS = {"h264": "video/h264-mp4", "h265": "video/h265-mp4"}
DEFAULT_PREFIX = "VideoTranscode"


def _progress_hooks() -> tuple[Callable[[float], None], Callable[[], None]]:
    """ComfyUI 里更新进度条并响应中断；脱离 ComfyUI（测试）时什么都不做。"""
    try:
        import comfy.model_management as model_management
        import comfy.utils
    except ImportError:
        return (lambda fraction: None), (lambda: None)
    bar = comfy.utils.ProgressBar(100)
    return (lambda fraction: bar.update_absolute(int(fraction * 100))), \
        model_management.throw_exception_if_processing_interrupted


def _output_target(filename_prefix: str, subfolder: str, extension: str) -> tuple[str, str, str]:
    """成片位置：output/<subfolder>/<prefix>_00001<ext>，序号取第一个没被占用的。

    返回（完整路径，文件名，相对 output 的子目录）。"""
    prefix = filename_prefix.strip() or DEFAULT_PREFIX
    if any(mark in prefix for mark in ("/", "\\", "..")):
        raise ValueError("filename_prefix 不能带路径")
    root = os.path.realpath(folder_paths.get_output_directory())
    output_dir = os.path.realpath(os.path.join(root, subfolder.strip()))
    if os.path.commonpath([root, output_dir]) != root:
        raise ValueError("subfolder 必须在 ComfyUI 的 output 目录内")
    os.makedirs(output_dir, exist_ok=True)
    counter = 1
    while os.path.exists(os.path.join(output_dir, f"{prefix}_{counter:05}{extension}")):
        counter += 1
    filename = f"{prefix}_{counter:05}{extension}"
    relative = os.path.relpath(output_dir, root).replace("\\", "/")
    return os.path.join(output_dir, filename), filename, "" if relative == "." else relative


class VideoTranscodeH264:
    OUTPUT_NODE = True
    CATEGORY = "VideoTranscode"
    FUNCTION = "transcode"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("output_path", "result_json")

    @classmethod
    def INPUT_TYPES(cls) -> dict:
        return {
            "required": {
                "video_path": ("STRING", {"default": "", "tooltip": "服务器上的本地视频文件，接 Load Video From URL (Cached) 的 video_path"}),
                "encrypt": ("BOOLEAN", {"default": False, "tooltip": "开：成片加密成 .bin（格式同 VideoEncrypt）；关：直接输出 MP4"}),
                "key": ("STRING", {"multiline": False, "default": "", "tooltip": "加密密钥，encrypt 打开时必填"}),
                "video_bitrate_kbps": ("INT", {"default": 2500, "min": 100, "max": 100000, "tooltip": "视频平均码率"}),
                "max_bitrate_kbps": ("INT", {"default": 3000, "min": 100, "max": 100000, "tooltip": "视频峰值码率，不能小于平均码率"}),
                "audio_bitrate_kbps": ("INT", {"default": 128, "min": 32, "max": 512, "tooltip": "AAC 音频码率"}),
            },
            "optional": {
                "codec": (list(engine.ENCODERS), {"default": "h264", "tooltip": "输出的视频编码，h265 同码率下画质更好，老设备可能播不了"}),
                "speed": (list(engine.SPEEDS), {"default": "balanced", "tooltip": "fast 最快、quality 画质最好"}),
                "algorithm": (list(encryption.ALGORITHMS), {"default": "AES-GCM"}),
                "filename_prefix": ("STRING", {"default": DEFAULT_PREFIX}),
                "subfolder": ("STRING", {"default": "", "tooltip": "output 下的子目录，留空就放在 output 根目录"}),
            },
        }

    def transcode(self, video_path: str, encrypt: bool, key: str, video_bitrate_kbps: int,
                  max_bitrate_kbps: int, audio_bitrate_kbps: int,
                  codec: str = "h264", speed: str = "balanced", algorithm: str = "AES-GCM",
                  filename_prefix: str = DEFAULT_PREFIX, subfolder: str = "") -> dict:
        source = video_path.strip()
        if not source:
            raise ValueError("video_path 不能为空")
        if encrypt and not key:
            raise ValueError("encrypt 打开时必须提供 key")
        if encrypt and algorithm not in encryption.ALGORITHMS:
            raise ValueError(f"algorithm 只支持 {list(encryption.ALGORITHMS)}")
        settings = engine.Settings(speed=speed, video_kbps=int(video_bitrate_kbps),
                                   max_kbps=int(max_bitrate_kbps), audio_kbps=int(audio_bitrate_kbps),
                                   codec=codec)
        output_path, filename, relative_subfolder = _output_target(
            filename_prefix, subfolder, ".bin" if encrypt else ".mp4")
        on_progress, check_interrupt = _progress_hooks()

        if encrypt:
            # 明文成片只落在 temp 目录，加密完就删，output 里只有 .bin。
            temp_dir = folder_paths.get_temp_directory()
            os.makedirs(temp_dir, exist_ok=True)
            handle, plain_path = tempfile.mkstemp(prefix="video_transcode_", suffix=".mp4", dir=temp_dir)
            os.close(handle)
            try:
                report = engine.transcode(source, plain_path, settings, on_progress, check_interrupt)
                encryption.encrypt_file(Path(plain_path), Path(output_path), key, algorithm)
            finally:
                Path(plain_path).unlink(missing_ok=True)
        else:
            report = engine.transcode(source, output_path, settings, on_progress, check_interrupt)
        report = {**report, "encrypted": bool(encrypt), "algorithm": algorithm if encrypt else None}

        # 字段和 VideoEncrypt 的输出一致（加密时文件是 .bin、format 仍是视频格式），调度按 gifs 取成片。
        file_result = {
            "filename": filename,
            "subfolder": relative_subfolder,
            "type": "output",
            "format": OUTPUT_FORMATS[settings.codec],
            "frame_rate": report["output"]["fps"],
            "fullpath": output_path,
        }
        if encrypt:
            # .bin 读不出时长和分辨率，下游靠 metadata 定价。不加密的 MP4 下游能自己读，不带（和 VideoEncrypt 一样）。
            file_result["metadata"] = engine.media_metadata(report["output"])
        return {"ui": {"gifs": [file_result]},
                "result": (output_path, json.dumps(report, ensure_ascii=False))}


NODE_CLASS_MAPPINGS = {"VideoTranscodeH264": VideoTranscodeH264}
NODE_DISPLAY_NAME_MAPPINGS = {"VideoTranscodeH264": "视频转码 H.264 / H.265（NVENC，可加密）"}
