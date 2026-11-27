import asyncio
import json
import shutil
import subprocess
import time
import pytest
from ratonet.field.capture import CaptureSource, CameraMixer
from ratonet.field.encoder import SRTEncoder

@pytest.mark.parametrize("model", ["action1", "pocket2", "osmo360", "pocket1"])
def test_unconfirmed_usb_is_rejected(model):
    with pytest.raises(ValueError):
        CaptureSource("a", "dshow:UVC Camera", model).arguments("1920x1080", 30)

@pytest.mark.parametrize("model", ["action2", "action3", "action4", "action5pro", "action6", "pocket3", "pocket4", "pocket4p"])
def test_documented_webcams(model):
    args = CaptureSource("a", "dshow:UVC Camera", model).arguments("1920x1080", 30)
    assert args[-1] == "video=UVC Camera"


def test_sources_ids_and_audio_mapping():
    with pytest.raises(ValueError):
        CameraMixer([{"id":"a", "device":"testsrc"}]*2, "16x16", 10)
    cmd = SRTEncoder(device="dshow:UVC Camera", audio_device="silence", srt_url="localhost:9000")._build_command()
    assert "anullsrc=r=48000:cl=stereo" in cmd
    assert cmd[cmd.index("-map")+1] == "0:v:0"
    assert "1:a:0" in cmd
    assert "none" not in SRTEncoder(device="avfoundation:0:none", srt_url="localhost:9000")._build_command()[-1]

@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg/ffprobe required")
async def test_two_synthetic_cameras_continuous_encoder_and_isolated_failure(tmp_path):
    sources = [{"id":"red", "device":"lavfi:color=red:s=64x48:r=10"},
               {"id":"blue", "device":"lavfi:color=blue:s=80x60:r=15"}]
    encoder = SRTEncoder(sources=sources, resolution="64x48", fps=10,
                         bitrate="200k", srt_url="localhost:9000")
    output = tmp_path / "program.ts"
    original = encoder._build_command
    encoder._build_command = lambda: original()[:-1] + ["-y", str(output)]
    await encoder.start()
    mixer = encoder.mixer
    try:
        async def ready():
            while len(mixer.frames) != 2:
                await asyncio.sleep(.05)
        await asyncio.wait_for(ready(), 10)
        pid = encoder._process.pid
        assert mixer.frame()[0] > 200  # red
        mixer.select("blue")
        assert mixer.frame()[2] > 200
        with pytest.raises(ValueError):
            mixer.select("unknown")
        # Kill only red's decoder; blue and the program must continue.
        blue_time = mixer.frames["blue"][1]
        mixer.processes["red"].kill()
        await asyncio.sleep(.5)
        assert mixer.frames["blue"][1] > blue_time
        # Simulate an active input that cannot reconnect: stale frame => black.
        mixer.tasks[1].cancel()
        await asyncio.gather(mixer.tasks[1], return_exceptions=True)
        await asyncio.sleep(2.2)
        assert mixer.frame() == mixer.black
        mixer.select("red")
        await asyncio.sleep(.5)
        assert time.monotonic() - mixer.frames["red"][1] < 2
        assert mixer.frame()[0] > 200
        assert encoder._process.pid == pid
        assert encoder._restart_count == 0
    finally:
        await encoder.stop()
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_packets", "-of", "json", str(output)], capture_output=True, check=True)
    data = json.loads(probe.stdout)
    assert {s["codec_type"] for s in data["streams"]} == {"video", "audio"}
    for kind in ("video", "audio"):
        pts = [float(p["pts_time"]) for p in data["packets"] if p["codec_type"] == kind and "pts_time" in p]
        assert len(pts) > 15
        assert all(0 < b-a < .2 for a,b in zip(pts, pts[1:]))
    assert not mixer.processes
