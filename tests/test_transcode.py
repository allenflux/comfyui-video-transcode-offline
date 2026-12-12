"""真跑 ffmpeg 的测试。有 NVENC 的机器上直接真跑；没有时由 conftest 里的替身 ffmpeg 把显卡编解码换成软件实现。"""
import json
import subprocess

import pytest


def run_node(package, source, **overrides):
    inputs = {"video_path": str(source), "encrypt": False, "key": "", "video_bitrate_kbps": 2500,
              "max_bitrate_kbps": 3000, "audio_bitrate_kbps": 128, "speed": "fast",
              **overrides}
    return package.nodes.VideoTranscodeH264().transcode(**inputs)


def test_output_meets_spec_and_keeps_resolution(package, make_video):
    result = run_node(package, make_video(size="320x240"))
    output_path, report = result["result"][0], json.loads(result["result"][1])
    info = package.engine.probe(output_path)

    assert (info["codec"], info["pix_fmt"], info["audio_codec"]) == ("h264", "yuv420p", "aac")
    assert (info["width"], info["height"]) == (320, 240)
    assert report["status"] == "success" and report["decode"] == "gpu" and not report["padded"]
    assert report["encoder"] == "h264_nvenc" and report["fallback_reason"] is None


def test_output_goes_to_output_dir_as_gifs(package, make_video):
    result = run_node(package, make_video())
    (video,) = result["ui"]["gifs"]

    assert video["filename"] == "VideoTranscode_00001.mp4"
    assert video["subfolder"] == "" and video["type"] == "output"
    assert video["format"] == "video/h264-mp4" and video["frame_rate"] == 25
    assert video["fullpath"] == str(package.output / "VideoTranscode_00001.mp4")
    assert [p.name for p in package.output.iterdir()] == ["VideoTranscode_00001.mp4"]


def test_counter_and_subfolder(package, make_video):
    source = make_video()
    run_node(package, source, filename_prefix="clip", subfolder="transcode/a")
    second = run_node(package, source, filename_prefix="clip", subfolder="transcode/a")

    assert second["ui"]["gifs"][0]["filename"] == "clip_00002.mp4"
    assert second["ui"]["gifs"][0]["subfolder"] == "transcode/a"
    assert (package.output / "transcode" / "a" / "clip_00002.mp4").is_file()


def test_bitrate_is_capped(package, make_video):
    # 噪声画面原始码率几十 Mbps，限到 2000k / 2500k 后整体码率不应超过峰值。
    # 目标不能定得太低：H.264 的 NVENC 对这种画面压到头也有约 1 Mbps，定 200k 是达不到的。
    source = package.root / "input" / "noise.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=duration=4:size=640x360:rate=25,noise=alls=40:allf=t",
                    "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(source)],
                   check=True, capture_output=True)
    result = run_node(package, source, video_bitrate_kbps=2000, max_bitrate_kbps=2500)
    report = json.loads(result["result"][1])

    assert report["source"]["bit_rate"] > 10_000_000
    assert report["output"]["bit_rate"] < 2_700_000


def test_odd_size_and_444_source_becomes_even_420(package, make_video):
    result = run_node(package, make_video(size="321x241", pix_fmt="yuv444p"))
    report = json.loads(result["result"][1])

    assert (report["output"]["width"], report["output"]["height"]) == (322, 242)
    assert report["output"]["pix_fmt"] == "yuv420p" and report["padded"]


def test_rotated_source_keeps_displayed_shape(package, make_video):
    result = run_node(package, make_video(rotation=90))
    report = json.loads(result["result"][1])
    source, output = report["source"], report["output"]

    assert source["rotation"] in (90, 270)
    assert (source["display_width"], source["display_height"]) == (240, 320)
    assert (output["display_width"], output["display_height"]) == (240, 320)


def test_source_without_audio(package, make_video):
    result = run_node(package, make_video(audio=False))
    report = json.loads(result["result"][1])

    assert report["output"]["audio_codec"] is None and report["output"]["codec"] == "h264"


def test_nvenc_command_uses_gpu_decode_and_rate_limits(package, make_video):
    engine = package.engine
    info = engine.probe(make_video())
    settings = engine.Settings()
    args = engine.build_command("ffmpeg", "in.mp4", "out.mp4", info, settings, "gpu")
    joined = " ".join(args)

    assert engine.decode_plan(info) == ("gpu", "cpu")
    assert "-hwaccel cuda -hwaccel_output_format cuda -i in.mp4" in joined
    assert "-c:v h264_nvenc -preset p4 -rc vbr -b:v 2500k -maxrate 3000k -bufsize 6000k" in joined
    assert "-c:a aac -b:a 128k" in joined
    assert "-vf" not in args and "-pix_fmt" not in args


@pytest.mark.parametrize("speed, preset", [("fast", "p1"), ("balanced", "p4"), ("quality", "p7")])
def test_speed_maps_to_nvenc_preset(package, make_video, speed, preset):
    engine = package.engine
    args = engine.build_command("ffmpeg", "in.mp4", "out.mp4", engine.probe(make_video()), engine.Settings(speed=speed), "cpu")

    assert args[args.index("-c:v") + 1] == "h264_nvenc" and args[args.index("-preset") + 1] == preset


def test_node_offers_no_encoder_choice(package):
    inputs = package.nodes.VideoTranscodeH264.INPUT_TYPES()

    assert "encoder" not in inputs["required"] and "encoder" not in inputs["optional"]


def test_codec_defaults_to_h264_and_offers_h265(package):
    name, options = package.nodes.VideoTranscodeH264.INPUT_TYPES()["optional"]["codec"]

    assert name == ["h264", "h265"] and options["default"] == "h264"


def test_h265_output_meets_spec(package, make_video):
    result = run_node(package, make_video(size="320x240"), codec="h265")
    output_path, report = result["result"][0], json.loads(result["result"][1])
    info = package.engine.probe(output_path)
    tag = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=codec_tag_string", "-of", "csv=p=0", output_path],
                         check=True, capture_output=True, text=True).stdout.strip()
    (video,) = result["ui"]["gifs"]

    assert (info["codec"], info["pix_fmt"], info["audio_codec"]) == ("hevc", "yuv420p", "aac")
    assert (info["width"], info["height"]) == (320, 240)
    # hvc1 是苹果设备能直接播的写法，和 VideoEncrypt 的 h265 输出一致。
    assert tag == "hvc1"
    assert report["encoder"] == "hevc_nvenc" and report["decode"] == "gpu"
    assert video["filename"] == "VideoTranscode_00001.mp4" and video["format"] == "video/h265-mp4"


def test_h265_encrypted_output_keeps_h265_format(package, make_video):
    result = run_node(package, make_video(), codec="h265", encrypt=True, key="secret")
    (video,) = result["ui"]["gifs"]

    assert video["filename"] == "VideoTranscode_00001.bin" and video["format"] == "video/h265-mp4"
    assert [p.name for p in package.output.iterdir()] == ["VideoTranscode_00001.bin"]
    assert list(package.temp.iterdir()) == []


def test_h265_bitrate_is_capped(package):
    source = package.root / "input" / "noise.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=duration=4:size=640x360:rate=25,noise=alls=40:allf=t",
                    "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(source)],
                   check=True, capture_output=True)
    result = run_node(package, source, codec="h265", video_bitrate_kbps=2000, max_bitrate_kbps=2500)
    report = json.loads(result["result"][1])

    assert report["source"]["bit_rate"] > 10_000_000
    assert report["output"]["codec"] == "hevc" and report["output"]["bit_rate"] < 2_700_000


@pytest.mark.parametrize("codec, expected", [
    ("h264", "-c:v h264_nvenc -preset p4 -rc vbr -b:v 2500k -maxrate 3000k -bufsize 6000k -c:a aac"),
    ("h265", "-c:v hevc_nvenc -preset p4 -rc vbr -b:v 2500k -maxrate 3000k -bufsize 6000k -tag:v hvc1 -c:a aac"),
])
def test_codec_picks_encoder_and_only_h265_gets_hvc1_tag(package, make_video, codec, expected):
    engine = package.engine
    args = engine.build_command("ffmpeg", "in.mp4", "out.mp4", engine.probe(make_video()),
                                engine.Settings(codec=codec), "gpu")

    assert expected in " ".join(args)
    assert ("-tag:v" in args) == (codec == "h265")


@pytest.mark.parametrize("kwargs", [{"pix_fmt": "yuv444p"}, {"size": "321x241", "pix_fmt": "yuv444p"}, {"rotation": 90}])
def test_sources_that_cannot_stay_on_gpu_decode_on_cpu(package, make_video, kwargs):
    engine = package.engine
    info = engine.probe(make_video(**kwargs))
    args = engine.build_command("ffmpeg", "in.mp4", "out.mp4", info, engine.Settings(), "cpu")

    assert engine.decode_plan(info) == ("cpu",)
    assert "-hwaccel" not in args and args[args.index("-pix_fmt") + 1] == "yuv420p"


def test_gpu_decode_failure_falls_back_to_cpu_decode(package, make_video):
    engine = package.engine
    calls = []

    def fake_nvenc_runner(args, duration, on_progress, check_interrupt):
        calls.append("gpu" if "-hwaccel" in args else "cpu")
        if "-hwaccel" in args:
            raise engine.TranscodeError("No decoder surfaces left")
        engine.run(args, duration, on_progress, check_interrupt)

    target = package.output / "fallback.mp4"
    report = engine.transcode(make_video(), target, engine.Settings(), runner=fake_nvenc_runner)

    assert calls == ["gpu", "cpu"] and report["decode"] == "cpu"
    assert "No decoder surfaces left" in report["fallback_reason"]
    assert engine.probe(target)["codec"] == "h264"


def test_failure_leaves_no_file_behind(package):
    broken = package.root / "input" / "broken.mp4"
    broken.write_text("not a video")

    with pytest.raises(package.engine.TranscodeError):
        run_node(package, broken)
    assert list(package.output.iterdir()) == []


def test_encoder_failure_reports_ffmpeg_error_and_cleans_up(package, make_video):
    engine = package.engine

    with pytest.raises(engine.TranscodeError, match="转码失败"):
        engine.transcode(make_video(), package.output / "x.mp4", engine.Settings(),
                         runner=lambda *a: (_ for _ in ()).throw(engine.TranscodeError("Cannot load libnvidia-encode.so.1")))
    assert list(package.output.iterdir()) == []


def test_interrupt_kills_ffmpeg_and_cleans_up(package, make_video):
    engine = package.engine

    class Interrupted(Exception):
        pass

    def interrupt():
        raise Interrupted()

    with pytest.raises(Interrupted):
        engine.transcode(make_video(), package.output / "x.mp4", engine.Settings(),
                         check_interrupt=interrupt)
    assert list(package.output.iterdir()) == []


def test_progress_reaches_the_end(package, make_video):
    engine = package.engine
    seen = []
    engine.transcode(make_video(), package.output / "x.mp4", engine.Settings(speed="fast"),
                     on_progress=seen.append)

    assert seen and seen == sorted(seen) and seen[-1] > 0.8


@pytest.mark.parametrize("overrides, message", [
    ({"video_path": "  "}, "video_path"),
    ({"video_path": "/nonexistent/video.mp4"}, "不存在"),
    ({"max_bitrate_kbps": 2000}, "峰值码率"),
    ({"speed": "turbo"}, "speed"),
    ({"codec": "av1"}, "codec"),
    ({"filename_prefix": "../escape"}, "filename_prefix"),
    ({"subfolder": "../../etc"}, "subfolder"),
])
def test_bad_inputs_are_rejected(package, make_video, overrides, message):
    with pytest.raises((ValueError, RuntimeError), match=message):
        run_node(package, make_video(), **overrides)
    assert list(package.output.iterdir()) == []


def test_no_preload_without_env_or_when_library_is_missing(package, tmp_path, monkeypatch):
    engine = package.engine
    monkeypatch.delenv("VIDEO_TRANSCODE_PRELOAD", raising=False)
    assert engine.preload_library() is None and engine.ffmpeg_environment() is None

    monkeypatch.setenv("VIDEO_TRANSCODE_PRELOAD", str(tmp_path / "missing.so"))
    assert engine.preload_library() is None and engine.ffmpeg_environment() is None


def test_preload_library_goes_first_in_ld_preload(package, tmp_path, monkeypatch):
    engine = package.engine
    library = tmp_path / "libfilter.so"
    library.write_bytes(b"")
    monkeypatch.setenv("VIDEO_TRANSCODE_PRELOAD", str(library))

    monkeypatch.delenv("LD_PRELOAD", raising=False)
    assert engine.ffmpeg_environment()["LD_PRELOAD"] == str(library)
    monkeypatch.setenv("LD_PRELOAD", "/other.so")
    assert engine.ffmpeg_environment()["LD_PRELOAD"] == f"{library}:/other.so"


def test_preload_reaches_ffmpeg_but_not_ffprobe(package, make_video, tmp_path, monkeypatch):
    """预加载库只给转码的 ffmpeg 子进程，ffprobe 和 ComfyUI 自己的环境不受影响。"""
    import os
    import shutil
    import sys

    engine = package.engine
    library = tmp_path / "libfilter.so"
    library.write_bytes(b"")
    seen = {name: tmp_path / f"{name}.seen" for name in ("ffmpeg", "ffprobe")}
    wrapper = ("#!{python}\nimport os, sys\n"
               "open({seen!r}, 'a').write(os.environ.pop('LD_PRELOAD', '') + '\\n')\n"
               "os.execv({real!r}, [{real!r}] + sys.argv[1:])\n")
    for name, real in (("ffmpeg", engine.binary("ffmpeg")), ("ffprobe", shutil.which("ffprobe"))):
        script = tmp_path / f"{name}_spy"
        script.write_text(wrapper.format(python=sys.executable, seen=str(seen[name]), real=real), encoding="utf-8")
        script.chmod(0o755)
        monkeypatch.setenv(engine.BINARY_ENV[name], str(script))
    monkeypatch.setenv("VIDEO_TRANSCODE_PRELOAD", str(library))
    monkeypatch.delenv("LD_PRELOAD", raising=False)

    report = engine.transcode(make_video(), package.output / "x.mp4", engine.Settings(speed="fast"))

    assert report["preload"] == str(library)
    assert seen["ffmpeg"].read_text().split("\n")[:-1] == [str(library)]
    assert set(seen["ffprobe"].read_text().split("\n")[:-1]) == {""}
    assert "LD_PRELOAD" not in os.environ
