"""Explicit capture inputs and continuous, video-only multi-camera switching."""
from __future__ import annotations
import asyncio
import time
from dataclasses import dataclass
from ratonet.common.logger import get_logger

log = get_logger("capture")
# Only capabilities explicitly listed in DJI's webcam/livestream guides.
UVC = {"action2", "action3", "action4", "action5pro", "action6", "pocket3", "pocket4", "pocket4p"}
MIMO = UVC | {"action1", "pocket2", "pocket4p", "osmo360"}

@dataclass
class CaptureSource:
    id: str
    device: str
    model: str = "generic"
    transport: str = "auto"

    def arguments(self, resolution, fps):
        transport = self.transport
        if transport not in {"auto", "uvc", "rtmp"}:
            raise ValueError("Transporte deve ser auto, uvc ou rtmp")
        if self.model != "generic":
            allowed = UVC if transport != "rtmp" else MIMO
            if self.model not in allowed:
                raise ValueError(f"DJI {self.model}: transporte {transport} n?o documentado; use Mimo/RTMP quando suportado. Osmo Pocket original n?o suporta live.")
        if transport == "rtmp":
            if not self.device.startswith("rtmp://"):
                raise ValueError("Mimo requer URL rtmp:// de um servidor RTMP local; n?o ? uma URL SRT")
            return ["-i", self.device]
        if self.device.startswith("/dev/video"):
            return ["-f", "v4l2", "-video_size", resolution, "-framerate", str(fps), "-i", self.device]
        if self.device.startswith("dshow:"):
            return ["-f", "dshow", "-video_size", resolution, "-framerate", str(fps), "-i", "video=" + self.device[6:]]
        if self.device.startswith("avfoundation:"):
            return ["-f", "avfoundation", "-framerate", str(fps), "-i", self.device.split(":", 1)[1]]
        if self.device.startswith("lavfi:"):
            return ["-re", "-f", "lavfi", "-i", self.device[6:]]
        return ["-i", self.device]

class CameraMixer:
    """Keep one encoder alive; failed/stale inputs become black after 2 seconds.

    Each source owns its decoder and frame buffer. Audio stays in the encoder.
    """
    def __init__(self, sources, resolution, fps, active=""):
        self.sources = [CaptureSource(**s) for s in sources]
        ids = [s.id for s in self.sources]
        if not ids or len(ids) != len(set(ids)) or any(not i for i in ids):
            raise ValueError("Cada c?mera requer um ID ?nico e n?o vazio")
        self.active = active or ids[0]
        if self.active not in ids:
            raise ValueError("C?mera ativa desconhecida")
        self.resolution, self.fps = resolution, fps
        w, h = map(int, resolution.split("x"))
        if w <= 0 or h <= 0 or fps <= 0:
            raise ValueError("Resolu??o e FPS devem ser positivos")
        self.black = bytes(w * h * 3)
        self.frames = {}
        self.tasks = []
        self.processes = {}
        # Fail invalid profiles before creating any processes.
        for source in self.sources:
            source.arguments(resolution, fps)

    def select(self, camera_id):
        if camera_id not in {s.id for s in self.sources}:
            raise ValueError(f"C?mera desconhecida: {camera_id}")
        self.active = camera_id

    def frame(self):
        frame, timestamp = self.frames.get(self.active, (self.black, 0))
        return frame if time.monotonic() - timestamp < 2 else self.black

    async def _decode(self, source):
        while True:
            process = None
            try:
                process = await asyncio.create_subprocess_exec(
                    "ffmpeg", "-hide_banner", "-loglevel", "error",
                    *source.arguments(self.resolution, self.fps), "-an",
                    "-vf", f"scale={self.resolution.replace('x', ':')},fps={self.fps}",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    limit=len(self.black) * 2)
                self.processes[source.id] = process
                while True:
                    data = await process.stdout.readexactly(len(self.black))
                    self.frames[source.id] = (data, time.monotonic())
            except (asyncio.IncompleteReadError, OSError):
                log.warning("C?mera %s indispon?vel: confira cabo, modo Webcam, dispositivo e servidor Mimo/RTMP; reconectando", source.id)
            finally:
                if process and process.returncode is None:
                    process.kill()
                    await process.wait()
                self.processes.pop(source.id, None)
            await asyncio.sleep(2)

    async def start(self):
        self.tasks = [asyncio.create_task(self._decode(s)) for s in self.sources]

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []
        self.frames.clear()

    async def pump(self, writer):
        deadline = time.monotonic()
        while True:
            writer.write(self.frame())
            await writer.drain()
            deadline += 1 / self.fps
            await asyncio.sleep(max(0, deadline - time.monotonic()))
            if deadline < time.monotonic() - 1:
                deadline = time.monotonic()
