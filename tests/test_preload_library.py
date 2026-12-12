"""预加载库的最小检查：能编译、能被加载、不相干的调用原样通过。只在 Linux + gcc 上跑。

过滤显卡列表本身要有 NVIDIA 驱动才能验证，方法见 preload/README.md。"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "preload" / "nvenc_gpu_filter.c"

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("gcc"),
                                reason="需要 Linux 和 gcc")

# 0xC020462A 是库拦截的那个显卡控制请求号。发给一个管道时，系统会报 ENOTTY，库不应该改这个结果。
PROBE = """
import errno, fcntl, os, struct, termios
reader, writer = os.pipe()
os.write(writer, b"abcde")
print(struct.unpack("i", fcntl.ioctl(reader, termios.FIONREAD, bytes(4)))[0])
try:
    fcntl.ioctl(reader, 0xC020462A, bytes(32))
    print("no error")
except OSError as exc:
    print(errno.errorcode[exc.errno])
"""


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    target = tmp_path_factory.mktemp("preload") / "libnvenc_gpu_filter.so"
    subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-Wall", "-Wextra", "-o", str(target), str(SOURCE), "-ldl"],
                   check=True, capture_output=True)
    return target


def run_probe(library=None):
    env = {key: value for key, value in os.environ.items() if key != "LD_PRELOAD"}
    if library is not None:
        env["LD_PRELOAD"] = str(library)
    return subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True, check=False)


def test_library_loads_without_loader_warning(library):
    result = run_probe(library)

    assert result.returncode == 0, result.stderr
    assert "cannot be preloaded" not in result.stderr


def test_unrelated_calls_pass_through_unchanged(library):
    with_library = run_probe(library)

    assert with_library.stdout == "5\nENOTTY\n"
    assert with_library.stdout == run_probe().stdout
