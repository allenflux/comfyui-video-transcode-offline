"""加密输出：.bin 要能被 VideoEncrypt 那套解密端原样解开。"""
import ast
import hashlib
import hmac
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

AES = pytest.importorskip("Crypto.Cipher.AES")
unpad = pytest.importorskip("Crypto.Util.Padding").unpad



def run_node(package, source, **overrides):
    inputs = {"video_path": str(source), "encrypt": False, "key": "", "video_bitrate_kbps": 2500,
              "max_bitrate_kbps": 3000, "audio_bitrate_kbps": 128, "speed": "fast",
              **overrides}
    return package.nodes.VideoTranscodeH264().transcode(**inputs)

KEY = "test-key-not-a-real-secret"
VIDEOCRYPT_SOURCE = Path(__file__).resolve().parents[2] / "comfyui-videocrypt" / "video_crypt.py"
# VideoEncrypt 生成 metadata 的那个文件；旁边的 comfyui-videocrypt 版本太旧没有它时，可以用环境变量指过去。
VIDEOCRYPT_METADATA_SOURCE = Path(os.environ.get("VIDEOCRYPT_MEDIA_METADATA")
                                  or VIDEOCRYPT_SOURCE.with_name("media_metadata.py"))
# AES-GCM 的 .bin 比明文多出的字节：算法名 16 + salt 16 + nonce 16 + tag 16 + 容器名 16。
GCM_OVERHEAD_BYTES = 80


def decrypt(blob: bytes, key: str) -> tuple[str, bytes]:
    """按 .bin 的文件格式独立写的解密，返回（容器名，视频内容）。"""
    algorithm, salt, rest = blob[:16].strip().decode(), blob[16:32], blob[32:]
    file_key = hmac.new(hashlib.sha256(key.encode()).digest(), salt, hashlib.sha256).digest()
    if algorithm == "AES-CBC":
        plain = unpad(AES.new(file_key, AES.MODE_CBC, iv=rest[:16]).decrypt(rest[16:]), AES.block_size)
    else:
        plain = AES.new(file_key, AES.MODE_GCM, nonce=rest[:16]).decrypt_and_verify(rest[32:], rest[16:32])
    return plain[:16].strip().decode(), plain[16:]


@pytest.mark.parametrize("algorithm", ["AES-GCM", "AES-CBC"])
def test_encrypted_output_decrypts_to_the_transcoded_mp4(package, make_video, algorithm):
    result = run_node(package, make_video(), encrypt=True, key=KEY, algorithm=algorithm)
    (video,) = result["ui"]["gifs"]
    report = json.loads(result["result"][1])

    assert video["filename"] == "VideoTranscode_00001.bin" and video["format"] == "video/h264-mp4"
    assert video["fullpath"] == result["result"][0] == str(package.output / "VideoTranscode_00001.bin")
    assert report["encrypted"] and report["algorithm"] == algorithm

    blob = (package.output / "VideoTranscode_00001.bin").read_bytes()
    assert blob[:16] == algorithm.ljust(16).encode()
    container, content = decrypt(blob, KEY)
    restored = package.root / "restored.mp4"
    restored.write_bytes(content)
    info = package.engine.probe(restored)
    assert container == "MP4"
    assert (info["codec"], info["pix_fmt"], info["width"], info["height"]) == ("h264", "yuv420p", 320, 240)


def test_encrypt_leaves_only_the_bin_and_no_plain_video(package, make_video):
    run_node(package, make_video(), encrypt=True, key=KEY)

    assert [p.name for p in package.output.iterdir()] == ["VideoTranscode_00001.bin"]
    assert list(package.temp.iterdir()) == []


def test_wrong_key_cannot_decrypt(package, make_video):
    run_node(package, make_video(), encrypt=True, key=KEY)
    blob = (package.output / "VideoTranscode_00001.bin").read_bytes()

    with pytest.raises(ValueError):
        decrypt(blob, "another-key")


def test_bin_and_mp4_counters_are_independent(package, make_video):
    source = make_video()
    plain = run_node(package, source)
    encrypted = run_node(package, source, encrypt=True, key=KEY)

    assert plain["ui"]["gifs"][0]["filename"] == "VideoTranscode_00001.mp4"
    assert encrypted["ui"]["gifs"][0]["filename"] == "VideoTranscode_00001.bin"


@pytest.mark.parametrize("overrides, message", [
    ({"key": ""}, "key"),
    ({"algorithm": "DES"}, "algorithm"),
])
def test_bad_encrypt_inputs_fail_before_transcoding(package, make_video, overrides, message):
    with pytest.raises(ValueError, match=message):
        run_node(package, make_video(), **{"encrypt": True, "key": KEY, **overrides})
    assert list(package.output.iterdir()) == [] and list(package.temp.iterdir()) == []


def test_failed_transcode_leaves_no_temp_file(package):
    broken = package.root / "input" / "broken.mp4"
    broken.write_text("not a video")

    with pytest.raises(package.engine.TranscodeError):
        run_node(package, broken, encrypt=True, key=KEY)
    assert list(package.output.iterdir()) == [] and list(package.temp.iterdir()) == []


@pytest.mark.skipif(not VIDEOCRYPT_SOURCE.is_file(), reason="旁边没有 comfyui-videocrypt 源码")
@pytest.mark.parametrize("algorithm", ["AES-GCM", "AES-CBC"])
def test_videocrypt_own_decrypt_code_reads_our_bin(package, make_video, algorithm):
    """直接取 comfyui-videocrypt 里 VideoDecryptShared 的源码来解我们的 .bin（不导入它的 torch/moviepy 依赖）。"""
    tree = ast.parse(VIDEOCRYPT_SOURCE.read_text(encoding="utf-8"))
    class_node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VideoDecryptShared")
    import os
    namespace = {"sha256": hashlib.sha256, "hmac": hmac, "hashlib": hashlib, "AES": AES, "unpad": unpad,
                 "os": os, "folder_paths": sys.modules["folder_paths"]}
    exec(compile(ast.Module(body=[class_node], type_ignores=[]), str(VIDEOCRYPT_SOURCE), "exec"), namespace)

    result = run_node(package, make_video(), encrypt=True, key=KEY, algorithm=algorithm)
    blob = Path(result["result"][0]).read_bytes()
    (decrypted_path,) = namespace["VideoDecryptShared"]()._decrypt_content(blob, KEY, "roundtrip")

    assert decrypted_path.endswith("roundtrip.mp4")
    assert package.engine.probe(decrypted_path)["codec"] == "h264"


def test_encrypted_output_carries_metadata_for_pricing(package, make_video):
    """.bin 读不出时长和分辨率，下游靠 gifs 里的 metadata 定价；字段和 VideoEncrypt 一致。"""
    result = run_node(package, make_video(), encrypt=True, key=KEY)
    (video,) = result["ui"]["gifs"]
    metadata = video["metadata"]

    assert metadata == {
        "format": "mov,mp4,m4a,3gp,3g2,mj2", "mime_type": "video/mp4",
        "size_bytes": Path(result["result"][0]).stat().st_size - GCM_OVERHEAD_BYTES,
        "duration_seconds": metadata["duration_seconds"], "duration_scope": "file",
        "width": 320, "height": 240, "video_codec": "h264", "avg_frame_rate": "25/1",
        "audio_codec": "aac", "sample_rate": 44100, "channels": 1,
    }
    assert metadata["duration_seconds"] == pytest.approx(2.0, abs=0.15)


def test_metadata_follows_codec_and_drops_audio_fields_without_audio(package, make_video):
    result = run_node(package, make_video(audio=False), encrypt=True, key=KEY, codec="h265")
    metadata = result["ui"]["gifs"][0]["metadata"]

    assert metadata["video_codec"] == "hevc" and metadata["mime_type"] == "video/mp4"
    assert not {"audio_codec", "sample_rate", "channels"} & metadata.keys()


def test_plain_mp4_output_has_no_metadata(package, make_video):
    # 和 VideoEncrypt 一样：不加密的 MP4 下游可以自己读，不带 metadata。
    result = run_node(package, make_video())

    assert "metadata" not in result["ui"]["gifs"][0]


@pytest.mark.skipif(not VIDEOCRYPT_METADATA_SOURCE.is_file(), reason="找不到 comfyui-videocrypt 的 media_metadata.py")
def test_metadata_equals_what_videocrypt_would_report(package, make_video):
    """拿 VideoEncrypt 自己的 probe_metadata 去读解密后的成片，结果要和我们给的一模一样。"""
    spec = importlib.util.spec_from_file_location("videocrypt_media_metadata", VIDEOCRYPT_METADATA_SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    result = run_node(package, make_video(), encrypt=True, key=KEY)
    _, content = decrypt(Path(result["result"][0]).read_bytes(), KEY)
    restored = package.root / "restored.mp4"
    restored.write_bytes(content)

    assert result["ui"]["gifs"][0]["metadata"] == module.probe_metadata(str(restored), "video/mp4")
