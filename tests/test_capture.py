import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from array import array

import psutil
import pytest

from ratonet.field.capture import CameraMixer, CameraUnavailable, CaptureSource
from ratonet.field.encoder import SRTEncoder

@pytest.mark.parametrize("model", ["action1", "pocket2", "osmo360", "pocket1", "osmonano"])
def test_unconfirmed_usb_is_rejected(model):
    with pytest.raises(ValueError):
        CaptureSource("a", "dshow:UVC Camera", model).arguments("1920x1080", 30)

@pytest.mark.parametrize("model", ["action2", "action3", "action4", "action5pro", "action6", "pocket3", "pocket4", "pocket4p"])
def test_documented_webcams(model):
    args = CaptureSource("a", "dshow:UVC Camera", model).arguments("1920x1080", 30)
    assert args[-1] == "video=UVC Camera"


@pytest.mark.parametrize("model", ["action1", "action2", "action3", "action4", "action5pro", "action6",
                                   "pocket2", "pocket3", "pocket4", "pocket4p", "osmo360"])
def test_documented_mimo_rtmp_requires_rtmp_url(model):
    url = "rtmp://127.0.0.1:1935/live/dji"
    args = CaptureSource("a", url, model, "rtmp").arguments("1920x1080", 30)
    assert args == ["-probesize", "49152", "-fpsprobesize", "0", "-i", url]
    with pytest.raises(ValueError, match="rtmp://"):
        CaptureSource("a", "srt://localhost:9000", model, "rtmp").arguments("1920x1080", 30)


def test_rtmp_probe_limits_require_explicit_transport():
    url = "rtmp://127.0.0.1:1935/live/dji"
    assert CaptureSource("a", url).arguments("1920x1080", 30) == ["-i", url]
    command = SRTEncoder(device=url, srt_url="localhost:9000")._build_command()
    assert "-probesize" not in command and "-fpsprobesize" not in command


@pytest.mark.parametrize("model", ["pocket1", "osmonano"])
def test_unsupported_livestreams(model):
    with pytest.raises(ValueError, match="não documentado"):
        CaptureSource("a", "rtmp://localhost/live/dji", model, "rtmp").arguments("1920x1080", 30)


def test_manual_cut_requires_first_frame_and_rejects_stale_frame():
    mixer = CameraMixer([{"id": "a", "device": "/dev/video0"},
                         {"id": "b", "device": "/dev/video1"}], "16x16", 10)
    red = bytes([255, 0, 0]) * 16 * 16
    mixer.frames["a"] = (red, time.monotonic())
    with pytest.raises(CameraUnavailable):
        mixer.select("b")
    mixer.frames["b"] = (mixer.black, time.monotonic() - 3)
    with pytest.raises(CameraUnavailable):
        mixer.select("b")
    assert mixer.active == "a"
    assert mixer.frame() == red


def test_mixer_outputs_black_when_no_camera_is_ready():
    mixer = CameraMixer([{"id": "a", "device": "/dev/video0"},
                         {"id": "b", "device": "/dev/video1"}], "16x16", 10)
    assert mixer.frame() == mixer.black
    assert mixer.active == "a"


def test_sources_ids_and_audio_mapping():
    with pytest.raises(ValueError):
        CameraMixer([{"id":"a", "device":"testsrc"}]*2, "16x16", 10)
    cmd = SRTEncoder(device="dshow:UVC Camera", audio_device="silence", srt_url="localhost:9000")._build_command()
    silence = cmd.index("anullsrc=channel_layout=stereo:sample_rate=48000")
    assert cmd[silence - 4:silence] == ["-re", "-f", "lavfi", "-i"]
    assert cmd[cmd.index("-map")+1] == "0:v:0"
    assert "1:a:0" in cmd
    fixed =SRTEncoder(device="testsrc", audio_device="audio=Field Mic", audio_format="dshow",
                       srt_url="localhost:9000")._build_command()
    assert fixed[fixed.index("dshow"):fixed.index("-map")] == ["dshow", "-i", "audio=Field Mic"]
    assert "1:a:0" in fixed
    assert not any(arg.startswith("sine=") for arg in fixed)


@pytest.mark.parametrize(("options", "audio_map", "shortest"), [
    # Mixer: a imagem nunca acaba e o stop() encerra o FFmpeg. Com microfone, -shortest derrubaria a
    # live quando ele cai; com silêncio, a fila do -shortest atrasava a saída em até 10 s (FFmpeg 6.x/8.0).
    ({"sources": [{"id": "a", "device": "/dev/video0"}], "audio_device": "hw:1,0"}, "1:a:0", False),
    ({"sources": [{"id": "a", "device": "/dev/video0"}]}, "1:a:0", False),
    ({"device": "/dev/video0", "audio_device": "hw:1,0"}, "1:a:0", True),
    ({"device": "dshow:Cam:audio=Mic"}, "0:a:0?", False),
    ({"device": "dshow:Cam"}, "1:a:0", True),
    ({"device": "avfoundation:0:none"}, "1:a:0", True),
    ({"device": "avfoundation:0"}, "1:a:0", True),
    ({"device": "avfoundation:0:0"}, "0:a:0?", False),
])
def test_audio_track_and_shortest(options, audio_map, shortest):
    cmd = SRTEncoder(srt_url="localhost:9000", **options)._build_command()
    assert cmd[cmd.index("-map") + 3] == audio_map
    assert ("-shortest" in cmd) == shortest

@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg/ffprobe required")
@pytest.mark.parametrize(("receive_srt", "fixed_audio"), [
    pytest.param(False, False, id="file-silence"),
    pytest.param(True, False, id="srt-silence"),
    pytest.param(True, True, id="srt-master-tone"),
])
async def test_two_synthetic_cameras_continuous_encoder_and_isolated_failure(tmp_path, receive_srt, fixed_audio):
    if receive_srt and os.environ.get("RATONET_MEDIA_TEST") != "1":
        pytest.skip("Set RATONET_MEDIA_TEST=1 with SRT-enabled FFmpeg")
    sources = [{"id":"red", "device":"lavfi:color=red:s=64x48:r=10"},
               {"id":"blue", "device":"lavfi:color=blue:s=80x60:r=15"}]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"srt://127.0.0.1:{sock.getsockname()[1]}"
    encoder = SRTEncoder(sources=sources, resolution="64x48", fps=10,
                         bitrate="200k", srt_url=url, latency_ms=120,
                         audio_device="audio=Synthetic Microphone" if fixed_audio else "silence",
                         audio_format="dshow")
    output = tmp_path / "program.ts"
    original = encoder._build_command

    def build_command():
        cmd = original()
        if fixed_audio:
            # Substitute only the unavailable physical microphone input.
            index = cmd.index("dshow")
            cmd[index - 1:index + 3] = ["-re", "-f", "lavfi", "-i", "sine=frequency=997:sample_rate=48000"]
        return cmd if receive_srt else cmd[:-1] + ["-y", str(output)]

    encoder._build_command = build_command
    receiver = None
    mixer = encoder.mixer

    async def wait_for_frame(camera_id, ready=True):
        while (camera_id in mixer.frames) != ready:
            await asyncio.sleep(.02)

    async def wait_for_active(camera_id):
        while mixer.active != camera_id:
            await asyncio.sleep(.02)

    try:
        if receive_srt:
            receiver = await asyncio.create_subprocess_exec(
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                "-i", url + "?mode=listener&latency=120000", "-c", "copy",
                "-t", "11", "-y", str(output), stderr=asyncio.subprocess.PIPE)
            await asyncio.sleep(.25)
        started = time.monotonic()
        await encoder.start()
        await asyncio.wait_for(asyncio.gather(wait_for_frame("red"), wait_for_frame("blue")), 10)
        pid = encoder._process.pid
        assert mixer.frame()[0] > 200  # red
        await asyncio.sleep(.6)
        mixer.select("blue")
        assert mixer.frame()[2] > 200
        await asyncio.sleep(.6)
        with pytest.raises(ValueError):
            mixer.select("unknown")
        # Kill only red's decoder; blue and the program must continue.
        blue_time = mixer.frames["blue"][1]
        red_pid = mixer.processes["red"].pid
        mixer.processes["red"].kill()
        await asyncio.wait_for(wait_for_frame("red", ready=False), 1.5)
        with pytest.raises(CameraUnavailable):
            mixer.select("red")
        assert mixer.active == "blue"
        await asyncio.sleep(.3)
        assert mixer.frames["blue"][1] > blue_time
        await asyncio.wait_for(wait_for_frame("red"), 10)
        assert mixer.processes["red"].pid != red_pid

        # An abrupt active failure cuts directly to red. Recovered blue stays in reserve.
        blue_pid = mixer.processes["blue"].pid
        mixer.processes["blue"].kill()
        await asyncio.wait_for(wait_for_frame("blue", ready=False), 1.5)
        await asyncio.wait_for(wait_for_active("red"), .5)
        assert mixer.frame()[0] > 200
        assert mixer.active == "red"
        await asyncio.wait_for(wait_for_frame("blue"), 10)
        assert mixer.processes["blue"].pid != blue_pid
        assert mixer.frame()[0] > 200
        assert mixer.active == "red"
        mixer.select("blue")
        assert mixer.frame()[2] > 200
        await asyncio.sleep(.6)

        # A stalled decoder stays alive but emits no frames. The watchdog makes
        # the same direct cut once its buffered frame is stale.
        stalled = psutil.Process(mixer.processes["blue"].pid)
        stalled.suspend()
        await asyncio.wait_for(wait_for_frame("blue", ready=False), 4)
        await asyncio.wait_for(wait_for_active("red"), .5)
        assert mixer.frame()[0] > 200
        assert mixer.active == "red"
        await asyncio.wait_for(wait_for_frame("blue"), 10)
        assert mixer.processes["blue"].pid != stalled.pid
        await asyncio.sleep(.6)
        assert time.monotonic() - mixer.frames["red"][1] < 2
        assert mixer.frame()[0] > 200
        assert encoder._process.pid == pid
        assert encoder._restart_count == 0
        if receiver:
            _, error = await asyncio.wait_for(receiver.communicate(), 12)
            assert receiver.returncode == 0, error.decode(errors="replace")
        elapsed = time.monotonic() - started
    finally:
        await encoder.stop()
        if receiver and receiver.returncode is None:
            receiver.kill()
            await receiver.communicate()
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_packets", "-of", "json", str(output)], capture_output=True, check=True)
    data = json.loads(probe.stdout)
    assert {s["codec_type"] for s in data["streams"]} == {"video", "audio"}
    clocks = {}
    for kind in ("video", "audio"):
        pts = [float(p["pts_time"]) for p in data["packets"] if p["codec_type"] == kind and "pts_time" in p]
        assert len(pts) > 15
        assert all(0 < b-a < .2 for a,b in zip(pts, pts[1:]))
        assert abs(pts[-1] - pts[0] - elapsed) < 2
        clocks[kind] = (pts[0], pts[-1])
    assert all(abs(a - v) < 1 for a, v in zip(clocks["audio"], clocks["video"]))
    print(f"wall={elapsed:.3f}s, video_pts={clocks['video']}, audio_pts={clocks['audio']}")
    video = subprocess.run(["ffmpeg", "-v", "error", "-i", str(output), "-an",
                            "-vf", "scale=2:2", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                           capture_output=True, check=True).stdout
    colors = []
    for r, g, b in (video[i:i + 3] for i in range(0, len(video), 12)):
        color = "red" if r > 200 else "blue" if b > 200 else "black"
        if not colors or colors[-1] != color:
            colors.append(color)
    # Encoder startup can precede the first red frame.
    assert colors[colors.index("red"):] == ["red", "blue", "red", "blue", "red"]
    audio = subprocess.run(["ffmpeg", "-v", "error", "-i", str(output), "-vn",
                            "-f", "s16le", "pipe:1"], capture_output=True, check=True).stdout
    assert audio
    if fixed_audio:
        samples = array("h", audio)  # 48 kHz mono, in 100 ms windows
        windows = [samples[i:i + 4800] for i in range(4800, len(samples) - 4800, 4800)]
        assert windows and all(sum(s * s for s in window) / len(window) > 1000 ** 2 for window in windows)
    else:
        assert not any(audio)
    assert not mixer.processes


async def test_slow_initial_camera_keeps_its_place(monkeypatch):
    """A reserva cobre a partida, mas a câmera configurada assume quando entrega o 1º quadro."""
    from ratonet.field import capture
    now = [100.0]
    monkeypatch.setattr(capture.time, "monotonic", lambda: now[0])
    mixer = CameraMixer([{"id": "dji", "device": "/dev/video0"},
                         {"id": "reserva", "device": "/dev/video2"}], "16x16", 10)
    await mixer.start()  # sem await até o stop: as tarefas de decoder não chegam a rodar
    try:
        reserva, dji = b"R" * len(mixer.black), b"D" * len(mixer.black)
        mixer.frames["reserva"] = (reserva, now[0])
        now[0] += 2.6  # o decoder tolera até STARTUP_TIMEOUT pelo 1º quadro
        mixer.frames["reserva"] = (reserva, now[0])
        assert mixer.frame() == reserva and mixer.active == "dji"
        mixer.frames["dji"] = (dji, now[0])
        assert mixer.frame() == dji and mixer.active == "dji"
        now[0] += capture.STARTUP_TIMEOUT
        mixer.frames["reserva"] = (reserva, now[0])
        assert mixer.frame() == reserva and mixer.active == "reserva"  # depois da partida, corte normal
    finally:
        await mixer.stop()


async def test_absent_camera_backs_off_and_warns_once(monkeypatch, caplog):
    from ratonet.field import capture
    delays = []

    async def missing(*args, **kwargs):
        raise FileNotFoundError("ffmpeg")

    async def sleep(delay):
        delays.append(delay)
        if len(delays) == 7:
            raise asyncio.CancelledError

    monkeypatch.setattr(capture.asyncio, "create_subprocess_exec", missing)
    monkeypatch.setattr(capture.asyncio, "sleep", sleep)
    mixer = CameraMixer([{"id": "ausente", "device": "/dev/video99"}], "16x16", 10)
    with pytest.raises(asyncio.CancelledError):
        await mixer._decode(mixer.sources[0])
    assert delays == [2, 4, 6, 8, 10, 10, 10]
    assert [r.levelname for r in caplog.records if "indisponível" in r.getMessage()] == ["WARNING"]
