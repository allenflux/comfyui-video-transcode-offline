import importlib
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PACKAGE = "video_transcode_test"

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="需要 ffmpeg")

REAL_FFMPEG_ENV = "VIDEO_TRANSCODE_TEST_REAL_FFMPEG"
# 没有 NVENC 的机器上顶替 ffmpeg 的脚本：命令原样接收，只把显卡编解码换成软件实现后交给真 ffmpeg。
# 节点生成的命令、进度、回退、输出、加密都照常走真实流程；NVENC 本身只能在有显卡的机器上验证。
STAND_IN = """#!{python}
import os, sys
args, out, skip = sys.argv[1:], [], 0
for i, arg in enumerate(args):
    if skip:
        skip -= 1
    elif arg in ("-hwaccel", "-hwaccel_output_format", "-rc"):
        skip = 1
    elif arg == "h264_nvenc":
        out.append("libx264")
    elif arg == "hevc_nvenc":
        out.append("libx265")
    elif i and args[i - 1] == "-preset":
        out.append("veryfast")
    else:
        out.append(arg)
real = os.environ["{env}"]
os.execv(real, [real] + out)
"""


@pytest.fixture(scope="session")
def nvenc_available():
    """这台机器的 ffmpeg 能不能真开 NVENC（一帧测试）。"""
    probe = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=320x240",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], check=False, capture_output=True)
    return probe.returncode == 0


@pytest.fixture
def package(tmp_path, monkeypatch, nvenc_available):
    """不启动 ComfyUI 加载节点包：folder_paths 指到临时目录。没有 NVENC 时让节点调用替身 ffmpeg。"""
    if not nvenc_available:
        stand_in = tmp_path / "ffmpeg_stand_in"
        stand_in.write_text(STAND_IN.format(python=sys.executable, env=REAL_FFMPEG_ENV), encoding="utf-8")
        stand_in.chmod(0o755)
        monkeypatch.setenv(REAL_FFMPEG_ENV, shutil.which("ffmpeg"))
        monkeypatch.setenv("VIDEO_TRANSCODE_FFMPEG", str(stand_in))
    paths = types.ModuleType("folder_paths")
    for name in ("input", "output", "temp"):
        directory = tmp_path / name
        directory.mkdir()
        setattr(paths, f"get_{name}_directory", lambda directory=directory: str(directory))
    monkeypatch.setitem(sys.modules, "folder_paths", paths)
    for name in [key for key in sys.modules if key == PACKAGE or key.startswith(PACKAGE + ".")]:
        monkeypatch.delitem(sys.modules, name)
    shell = types.ModuleType(PACKAGE)
    shell.__path__ = [str(REPO)]
    monkeypatch.setitem(sys.modules, PACKAGE, shell)
    nodes = importlib.import_module(f"{PACKAGE}.nodes")
    engine = importlib.import_module(f"{PACKAGE}.transcode")
    return types.SimpleNamespace(nodes=nodes, engine=engine, output=tmp_path / "output",
                                 temp=tmp_path / "temp", root=tmp_path, real_nvenc=nvenc_available)


@pytest.fixture
def make_video(tmp_path):
    """用 ffmpeg 现造一段 2 秒的测试视频，参数按用例定。"""
    def build(name="source.mp4", size="320x240", pix_fmt="yuv420p", audio=True, rotation=0):
        target = tmp_path / "input" / name
        args = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration=2:size={size}:rate=25"]
        if audio:
            args += ["-f", "lavfi", "-i", "sine=frequency=440:duration=2"]
        args += ["-c:v", "libx264", "-pix_fmt", pix_fmt]
        if audio:
            args += ["-c:a", "aac", "-shortest"]
        args += [str(target)]
        subprocess.run(args, check=True, capture_output=True)
        if rotation:
            rotated = target.with_name(f"rotated_{name}")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", str(rotation), "-i", str(target),
                            "-c", "copy", str(rotated)], check=True, capture_output=True)
            return rotated
        return target
    return build
