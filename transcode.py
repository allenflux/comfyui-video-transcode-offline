"""文件进、文件出的 H.264 / H.265 转码，只用显卡编码（NVENC）。全程由 ffmpeg 子进程完成，画面不进 ComfyUI 内存。"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 输出编码对应的 NVENC 编码器。
ENCODERS = {"h264": "h264_nvenc", "h265": "hevc_nvenc"}
# 速度档对应的 NVENC 预设。
SPEEDS = {"fast": "p1", "balanced": "p4", "quality": "p7"}
# 只有 8 位 4:2:0 的源能整条留在显存里直接喂给 NVENC；其余格式要在 CPU 上转成 yuv420p。
GPU_DECODE_PIX_FMTS = frozenset({"yuv420p", "nv12"})
TRANSCODE_TIMEOUT_S = 3600
PROBE_TIMEOUT_S = 60
ERROR_TAIL_CHARS = 2000
BINARY_ENV = {"ffmpeg": "VIDEO_TRANSCODE_FFMPEG", "ffprobe": "VIDEO_TRANSCODE_FFPROBE"}
# 指向一个预加载库（.so）。多卡机器上容器只拿到一张卡时，NVENC 需要它才能在每个容器里用，见 README。
PRELOAD_ENV = "VIDEO_TRANSCODE_PRELOAD"


class TranscodeError(RuntimeError):
    """转码失败：输入不对、ffmpeg 不可用或 ffmpeg 报错。"""


@dataclass(frozen=True)
class Settings:
    speed: str = "balanced"
    video_kbps: int = 2500
    max_kbps: int = 3000
    audio_kbps: int = 128
    codec: str = "h264"

    def __post_init__(self) -> None:
        if self.codec not in ENCODERS:
            raise TranscodeError(f"codec 只支持 {list(ENCODERS)}，收到 {self.codec!r}")
        if self.speed not in SPEEDS:
            raise TranscodeError(f"speed 只支持 {list(SPEEDS)}，收到 {self.speed!r}")
        if self.video_kbps <= 0 or self.audio_kbps <= 0:
            raise TranscodeError("视频码率和音频码率必须大于 0")
        if self.max_kbps < self.video_kbps:
            raise TranscodeError(f"峰值码率 {self.max_kbps}k 不能小于视频码率 {self.video_kbps}k")


def binary(name: str) -> str:
    """环境变量可以指到自带 NVENC 的 ffmpeg，不用动系统里那份。"""
    path = os.environ.get(BINARY_ENV[name]) or shutil.which(name)
    if not path:
        raise TranscodeError(f"找不到 {name}：请安装 FFmpeg，或设置环境变量 {BINARY_ENV[name]}")
    return path


def preload_library() -> str | None:
    """环境变量指到的预加载库；没设或文件不存在时返回 None。"""
    library = os.environ.get(PRELOAD_ENV, "").strip()
    return library if library and os.path.isfile(library) else None


def ffmpeg_environment() -> dict[str, str] | None:
    """转码用的 ffmpeg 子进程的环境：有预加载库时带上 LD_PRELOAD，否则沿用当前环境（None）。

    只用在转码这一个子进程上，ffprobe 和 ComfyUI 进程自己不受影响。"""
    library = preload_library()
    if library is None:
        return None
    existing = os.environ.get("LD_PRELOAD", "")
    return {**os.environ, "LD_PRELOAD": f"{library}:{existing}" if existing else library}


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _rate(value: object) -> float:
    numerator, _, denominator = str(value or "0").partition("/")
    bottom = _number(denominator, 1.0) or 1.0
    return _number(numerator) / bottom


def _rotation(stream: dict) -> int:
    for item in stream.get("side_data_list", []):
        if "rotation" in item:
            return int(_number(item["rotation"])) % 360
    return int(_number(stream.get("tags", {}).get("rotate"))) % 360


def probe(path: str | Path) -> dict:
    """视频文件的关键信息；没有视频流就报错。"""
    args = [binary("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    try:
        result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=PROBE_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TranscodeError(f"ffprobe 执行失败：{exc}") from exc
    if result.returncode != 0:
        raise TranscodeError(f"ffprobe 读不了这个文件：{result.stderr.strip()[-ERROR_TAIL_CHARS:]}")
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise TranscodeError(f"文件里没有视频流：{path}")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    container = data.get("format", {})
    rotation = _rotation(video)
    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    sideways = rotation in (90, 270)
    return {
        "stream_index": int(video["index"]),
        "codec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "width": width,
        "height": height,
        "rotation": rotation,
        # 播放器里实际看到的宽高：带 90/270 度旋转标记的视频宽高对调。
        "display_width": height if sideways else width,
        "display_height": width if sideways else height,
        "fps": round(_rate(video.get("avg_frame_rate")), 3),
        "duration": _number(container.get("duration")),
        "bit_rate": int(_number(container.get("bit_rate"))),
        "size_bytes": int(_number(container.get("size"))),
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_bit_rate": int(_number(audio.get("bit_rate"))) if audio else 0,
        # 下面四项原样取自 ffprobe，给 media_metadata 用。
        "format_name": container.get("format_name"),
        "avg_frame_rate": video.get("avg_frame_rate"),
        "audio_sample_rate": int(_number(audio.get("sample_rate"))) if audio else 0,
        "audio_channels": int(_number(audio.get("channels"))) if audio else 0,
    }


def media_metadata(info: dict) -> dict:
    """成片的媒体参数，给 gifs 里的 metadata 字段用：.bin 读不出时长和分辨率，下游靠它定价。

    字段名和取值与 comfyui-videocrypt 的 VideoEncrypt 一致（它的 media_metadata.py）；取不到的项不输出。"""
    has_duration = info["duration"] > 0
    has_frame_rate = has_duration and info["avg_frame_rate"] not in (None, "0/0")
    has_audio = bool(info["audio_codec"])
    fields = {
        "format": info["format_name"],
        "mime_type": "video/mp4",
        "size_bytes": info["size_bytes"],
        "duration_seconds": info["duration"] if has_duration else None,
        "duration_scope": "file" if has_duration else None,
        "width": info["width"],
        "height": info["height"],
        "video_codec": info["codec"],
        "avg_frame_rate": info["avg_frame_rate"] if has_frame_rate else None,
        "audio_codec": info["audio_codec"],
        "sample_rate": info["audio_sample_rate"] if has_audio else None,
        "channels": info["audio_channels"] if has_audio else None,
    }
    return {name: value for name, value in fields.items() if value not in (None, 0)}


def needs_padding(info: dict) -> bool:
    return info["width"] % 2 == 1 or info["height"] % 2 == 1


def decode_plan(info: dict) -> tuple[str, ...]:
    """先试的解码方式排前面。显卡解码只在画面能原样留在显存时才试，失败再退回 CPU 解码。"""
    gpu_ok = info["pix_fmt"] in GPU_DECODE_PIX_FMTS and info["rotation"] == 0 and not needs_padding(info)
    return ("gpu", "cpu") if gpu_ok else ("cpu",)


def build_command(ffmpeg: str, source: str | Path, target: str | Path, info: dict,
                  settings: Settings, decode: str) -> list[str]:
    args = [ffmpeg, "-v", "error", "-nostdin", "-y"]
    if decode == "gpu":
        args += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    args += ["-i", str(source), "-map", f"0:{info['stream_index']}", "-map", "0:a:0?", "-sn", "-dn"]
    if decode == "cpu":
        if needs_padding(info):
            # 4:2:0 要求宽高为偶数，奇数边补 1 个像素。
            args += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]
        args += ["-pix_fmt", "yuv420p"]
    args += ["-c:v", ENCODERS[settings.codec], "-preset", SPEEDS[settings.speed], "-rc", "vbr",
             "-b:v", f"{settings.video_kbps}k", "-maxrate", f"{settings.max_kbps}k",
             "-bufsize", f"{settings.max_kbps * 2}k"]
    if settings.codec == "h265":
        # MP4 里用 hvc1 标记，苹果设备才能直接播；和 VideoEncrypt 的 h265 输出一致。
        args += ["-tag:v", "hvc1"]
    args += ["-c:a", "aac", "-b:a", f"{settings.audio_kbps}k",
             "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", "-f", "mp4", str(target)]
    return args


def run(args: list[str], duration: float, on_progress: Callable[[float], None],
        check_interrupt: Callable[[], None]) -> None:
    """跑 ffmpeg，边跑边报进度；中断或超时就杀掉子进程。"""
    deadline = time.monotonic() + TRANSCODE_TIMEOUT_S
    with tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors, text=True,
                                       env=ffmpeg_environment())
        except OSError as exc:
            raise TranscodeError(f"ffmpeg 启动失败：{exc}") from exc
        output = process.stdout
        assert output is not None  # stdout=PIPE
        try:
            for line in output:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration > 0:
                    on_progress(min(1.0, int(value) / 1_000_000 / duration))
                check_interrupt()
                if time.monotonic() > deadline:
                    raise TranscodeError(f"转码超过 {TRANSCODE_TIMEOUT_S} 秒，已终止")
            code = process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
        finally:
            output.close()
        if code != 0:
            errors.seek(0)
            tail = errors.read().decode(errors="replace").strip()[-ERROR_TAIL_CHARS:]
            raise TranscodeError(f"ffmpeg 退出码 {code}：{tail}")


def transcode(source: str | Path, target: str | Path, settings: Settings,
              on_progress: Callable[[float], None] = lambda fraction: None,
              check_interrupt: Callable[[], None] = lambda: None,
              runner: Callable[..., None] = run) -> dict:
    """把 source 转成 target（MP4 / H.264 或 H.265 / yuv420p / AAC），返回转码报告。

    先写到同目录的临时文件，成功后才改名，失败不会留下半截成片。"""
    source, target = Path(source), Path(target)
    if not source.is_file():
        raise TranscodeError(f"输入文件不存在：{source}")
    info = probe(source)
    ffmpeg = binary("ffmpeg")
    partial = target.with_name(f".{target.stem}.part.mp4")
    started = time.monotonic()
    failures = []
    used = None
    try:
        for decode in decode_plan(info):
            try:
                runner(build_command(ffmpeg, source, partial, info, settings, decode),
                       info["duration"], on_progress, check_interrupt)
            except TranscodeError as exc:
                failures.append(f"[{decode} 解码] {exc}")
                continue
            used = decode
            break
        if used is None:
            raise TranscodeError("转码失败。" + " ".join(failures))
        output = probe(partial)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return {
        "status": "success",
        "encoder": ENCODERS[settings.codec],
        "decode": used,
        "preload": preload_library(),
        "padded": needs_padding(info),
        "elapsed_s": round(time.monotonic() - started, 2),
        "source": {k: v for k, v in info.items() if k != "stream_index"},
        "output": {k: v for k, v in output.items() if k != "stream_index"},
        "fallback_reason": failures[0] if failures else None,
    }
