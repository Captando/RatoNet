"""Explicit capture inputs and continuous, video-only multi-camera switching."""
from __future__ import annotations
import asyncio
import logging
import time
from dataclasses import dataclass

from ratonet.common.logger import get_logger

log = get_logger("capture")
# Only capabilities explicitly listed in DJI's webcam/livestream guides.
UVC = {"action2", "action3", "action4", "action5pro", "action6", "pocket3", "pocket4", "pocket4p"}
MIMO = UVC | {"action1", "pocket2", "osmo360"}
FRAME_TIMEOUT = 2
STARTUP_TIMEOUT = 15


class CameraUnavailable(ValueError):
    """A known camera has no recent video."""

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
                raise ValueError(f"DJI {self.model}: transporte {transport} não documentado. "
                                 "Consulte a matriz de compatibilidade.")
        if transport == "rtmp":
            if not self.device.startswith("rtmp://"):
                raise ValueError("Mimo requer URL rtmp:// de um servidor RTMP acessível pelo agente")
            # Keep FFmpeg's default analysis duration for video that starts after audio.
            return ["-probesize", "49152", "-fpsprobesize", "0", "-i", self.device]
        if self.device.startswith(("/dev/video", "/dev/v4l/")):
            return ["-f", "v4l2", "-video_size", resolution, "-framerate", str(fps), "-i", self.device]
        if self.device.startswith("dshow:"):
            return ["-f", "dshow", "-video_size", resolution, "-framerate", str(fps), "-i", "video=" + self.device[6:]]
        if self.device.startswith("avfoundation:"):
            return ["-f", "avfoundation", "-framerate", str(fps), "-i", self.device.split(":", 1)[1]]
        if self.device.startswith("lavfi:"):
            return ["-re", "-f", "lavfi", "-i", self.device[6:]]
        return ["-i", self.device]

class CameraMixer:
    """Cut to the first ready reserve when the active input loses video.

    Each source owns its decoder and frame buffer. Audio stays in the encoder.
    """
    def __init__(self, sources, resolution, fps, active=""):
        self.sources = [CaptureSource(**s) for s in sources]
        ids = [s.id for s in self.sources]
        invalid_ids = any(not isinstance(i, str) or not i.strip() or len(i) > 128 for i in ids)
        if not ids or invalid_ids or len(ids) != len(set(ids)):
            raise ValueError("Cada câmera requer um ID único com 1 a 128 caracteres")
        self.active = active or ids[0]
        if self.active not in ids:
            raise ValueError("Câmera ativa desconhecida")
        self.resolution, self.fps = resolution, fps
        w, h = map(int, resolution.split("x"))
        if w <= 0 or h <= 0 or fps <= 0:
            raise ValueError("Resolução e FPS devem ser positivos")
        self.black = bytes(w * h * 3)
        self.frames = {}
        self.tasks = []
        self.processes = {}
        self._startup_until = 0.0
        # Fail invalid profiles before creating any processes.
        for source in self.sources:
            source.arguments(resolution, fps)

    def select(self, camera_id):
        if camera_id not in {s.id for s in self.sources}:
            raise ValueError("Câmera desconhecida")
        if self._recent_frame(camera_id) is None:
            raise CameraUnavailable("Câmera indisponível: aguarde a chegada de vídeo e tente novamente")
        self.active = camera_id
        self._startup_until = 0.0

    def _recent_frame(self, camera_id):
        sample = self.frames.get(camera_id)
        if sample and time.monotonic() - sample[1] < FRAME_TIMEOUT:
            return sample[0]
        return None

    def frame(self):
        frame = self._recent_frame(self.active)
        if frame is not None:
            self._startup_until = 0.0
            return frame
        for source in self.sources:
            frame = self._recent_frame(source.id)
            if frame is not None:
                # Na partida a reserva só cobre a fonte inicial, que assume assim que chegar.
                if time.monotonic() >= self._startup_until:
                    self.active = source.id
                    log.warning("Corte automático para câmera %s", source.id)
                return frame
        return self.black

    async def _decode(self, source):
        failures = 0
        while True:
            process = None
            try:
                process = await asyncio.create_subprocess_exec(
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    *source.arguments(self.resolution, self.fps), "-an",
                    "-vf", f"scale={self.resolution.replace('x', ':')},fps={self.fps}",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                    limit=len(self.black) * 2)
                self.processes[source.id] = process
                timeout = STARTUP_TIMEOUT
                while True:
                    data = await self._read_frame(process, timeout)
                    self.frames[source.id] = (data, time.monotonic())
                    timeout, failures = FRAME_TIMEOUT, 0
            except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError):
                self.frames.pop(source.id, None)
                failures += 1
                # Só a primeira falha seguida vira WARNING: uma reserva desplugada não enche o cartão do Pi.
                log.log(logging.WARNING if failures == 1 else logging.DEBUG,
                        "Câmera %s indisponível. Confira cabo, modo Webcam, dispositivo "
                        "ou servidor Mimo/RTMP. Reconectando.", source.id)
            finally:
                try:
                    if process:
                        if process.returncode is None:
                            try:
                                process.kill()
                            except ProcessLookupError:
                                pass
                        await process.communicate()
                finally:
                    self.processes.pop(source.id, None)
            await asyncio.sleep(min(2 * failures, 10))  # teto baixo: câmera replugada volta rápido

    async def _read_frame(self, process, timeout):
        read = asyncio.create_task(process.stdout.readexactly(len(self.black)))
        try:
            done, _ = await asyncio.wait({read}, timeout=timeout)
            if not done:
                raise asyncio.TimeoutError
            return read.result()
        finally:
            read.cancel()
            await asyncio.gather(read, return_exceptions=True)

    async def start(self):
        self._startup_until = time.monotonic() + STARTUP_TIMEOUT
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
