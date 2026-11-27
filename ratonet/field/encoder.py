"""Gerenciamento do FFmpeg para captura de vídeo e envio via SRT.

Lança FFmpeg como subprocess assíncrono, monitora saúde do processo
e reinicia automaticamente em caso de crash.
"""

from __future__ import annotations

import asyncio
import shutil
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import TYPE_CHECKING, List, Optional

from ratonet.common.logger import get_logger

if TYPE_CHECKING:
    from ratonet.field.bonding import SRTLASender

log = get_logger("encoder")


class SRTEncoder:
    """Gerencia pipeline FFmpeg → SRT."""

    def __init__(
        self,
        device: str = "/dev/video0",
        bitrate: str = "4000k",
        resolution: str = "1920x1080",
        codec: str = "libx264",
        fps: int = 30,
        srt_url: Optional[str] = None,
        bonding: Optional[SRTLASender] = None,
        latency_ms: int = 500,
        passphrase: str = "",
        sources=None, active_camera: str = "", audio_device: str = "", audio_format: str = "alsa",
    ) -> None:
        from ratonet.field.capture import CameraMixer
        self.mixer = CameraMixer(sources, resolution, fps, active_camera) if sources else None
        self.audio_device, self.audio_format = audio_device, audio_format
        self._pump_task = None
        self.device = device
        self.bitrate = bitrate
        self.resolution = resolution
        self.codec = codec
        self.fps = fps
        self.srt_url = srt_url
        self.bonding = bonding
        self.latency_ms = latency_ms
        self.passphrase = passphrase

        self._process: Optional[asyncio.subprocess.Process] = None
        self._running = False
        self._restart_count = 0
        self._monitor_task = None
        self._stderr_task = None

    def _build_command(self) -> List[str]:
        """Constrói a linha de comando do FFmpeg."""
        match = re.fullmatch(r"(\d+)([kKmM]?)", self.bitrate)
        if not match:
            raise ValueError("Bitrate inválido; use 4000k ou 4M")
        bitrate = int(match[1]) * {"": 1, "k": 1000, "m": 1000000}[match[2].lower()]

        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning"]

        # Input — detecta tipo de dispositivo
        if self.mixer:
            cmd += ["-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", self.resolution,
                    "-framerate", str(self.fps), "-i", "pipe:0"]
        elif self.device.startswith(("dshow:", "avfoundation:")):
            from ratonet.field.capture import CaptureSource
            cmd += CaptureSource("single", self.device).arguments(self.resolution, self.fps)
        elif self.device.startswith("/dev/video"):
            # V4L2 (Linux — webcam, HDMI capture)
            cmd += ["-f", "v4l2", "-video_size", self.resolution, "-framerate", str(self.fps)]
            cmd += ["-i", self.device]
        elif self.device.startswith("avfoundation"):
            # macOS
            cmd += ["-f", "avfoundation", "-framerate", str(self.fps)]
            cmd += ["-i", self.device]
        elif self.device == "testsrc":
            # Fonte de teste (para desenvolvimento)
            cmd += [
                "-re", "-f", "lavfi",
                "-i", f"testsrc=size={self.resolution}:rate={self.fps}",
                "-f", "lavfi",
                "-i", f"sine=frequency=1000:sample_rate=48000",
            ]
        else:
            # Tenta como input genérico
            cmd += ["-i", self.device]

        if self.audio_device == "silence" or (self.mixer and not self.audio_device):
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0"]
        elif self.audio_device and self.audio_device != "none":
            if self.audio_format not in {"alsa", "pulse", "dshow", "avfoundation"}:
                raise ValueError("Formato de ?udio inv?lido: alsa, pulse, dshow ou avfoundation")
            cmd += ["-f", self.audio_format, "-i", self.audio_device, "-map", "0:v:0", "-map", "1:a:0"]
        elif self.audio_device == "none":
            cmd += ["-map", "0:v:0", "-an"]
        elif self.device == "testsrc":
            cmd += ["-map", "0:v:0", "-map", "1:a:0"]
        else:
            cmd += ["-map", "0:v:0", "-map", "0:a:0?"]

        # Encode
        cmd += [
            "-c:v", self.codec,
            "-preset", "ultrafast",
            "-tune", "zerolatency",
            "-b:v", self.bitrate,
            "-maxrate", self.bitrate,
            "-bufsize", str(bitrate * 2),
            "-pix_fmt", "yuv420p",
            "-g", str(self.fps * 2),  # GOP = 2 segundos
            "-c:a", "aac",
            "-b:a", "128k",
            "-ar", "48000",
        ]

        # Output SRT
        output_url = self._get_output_url()
        parts = urlsplit(output_url if output_url.startswith("srt://") else "srt://" + output_url)
        params = dict(parse_qsl(parts.query))
        params.update({"latency": str(self.latency_ms * 1000), "mode": "caller"})
        if self.passphrase:
            params.update({"passphrase": self.passphrase, "pbkeylen": "16"})

        cmd += [
            "-f", "mpegts",
            urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), "")),
        ]

        return cmd

    def _get_output_url(self) -> str:
        """Retorna URL SRT de destino."""
        if self.srt_url:
            return self.srt_url

        if self.bonding:
            # Usa o primeiro link ativo do bonding
            url = self.bonding.get_primary_srt_url()
            if url:
                return url

        raise ValueError("Destino SRT não negociado")

    async def start(self) -> None:
        """Inicia o encoder FFmpeg."""
        if not shutil.which("ffmpeg"):
            raise RuntimeError("FFmpeg não encontrado no PATH")

        self._running = True
        self._restart_count = 0
        if self.mixer:
            await self.mixer.start()
        await self._launch()

        # Monitor de saúde em background
        self._monitor_task = asyncio.create_task(self._health_monitor())

    async def stop(self) -> None:
        """Para o encoder."""
        self._running = False
        if self._pump_task:
            self._pump_task.cancel()
            await asyncio.gather(self._pump_task, return_exceptions=True)
            self._pump_task = None
        if self.mixer:
            await self.mixer.stop()
        if self._monitor_task:
            self._monitor_task.cancel()
            await asyncio.gather(self._monitor_task, return_exceptions=True)
            self._monitor_task = None
        if self._process and self._process.returncode is None:
            if self.mixer and self._process.stdin:
                self._process.stdin.close()
            else:
                self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), timeout=5)
            except asyncio.TimeoutError:
                self._process.kill()
                await self._process.wait()
            self._process = None
        if self._stderr_task:
            self._stderr_task.cancel()
            await asyncio.gather(self._stderr_task, return_exceptions=True)
            self._stderr_task = None
        log.info("Encoder parado")

    async def _launch(self) -> None:
        """Lança processo FFmpeg."""
        cmd = self._build_command()
        log.info("Iniciando encoder FFmpeg")

        self._process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if self.mixer else None,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        if self.mixer:
            if self._pump_task:
                self._pump_task.cancel()
                await asyncio.gather(self._pump_task, return_exceptions=True)
            self._pump_task = asyncio.create_task(self.mixer.pump(self._process.stdin))
        log.info("FFmpeg PID: %d", self._process.pid)

        # Log stderr em background
        self._stderr_task = asyncio.create_task(self._log_stderr())

    async def _log_stderr(self) -> None:
        """Loga stderr do FFmpeg."""
        if not self._process or not self._process.stderr:
            return
        async for line in self._process.stderr:
            text = line.decode(errors="replace").strip()
            if self.passphrase:
                text = text.replace(self.passphrase, "***")
            if text:
                log.warning("[FFmpeg] %s", text)

    async def _health_monitor(self) -> None:
        """Monitora processo FFmpeg e reinicia se necessário."""
        while self._running:
            await asyncio.sleep(2)

            if self._process is None:
                continue

            retcode = self._process.returncode
            if retcode is not None:
                # Processo morreu
                if not self._running:
                    break

                self._restart_count += 1
                log.warning(
                    "FFmpeg morreu (code %d), reiniciando (tentativa %d)...",
                    retcode, self._restart_count,
                )
                await asyncio.sleep(min(self._restart_count * 2, 15))
                if self._running:
                    await self._launch()

    @property
    def is_running(self) -> bool:
        """Retorna se o encoder está rodando."""
        return (
            self._running
            and self._process is not None
            and self._process.returncode is None
        )

    async def change_bitrate(self, new_bitrate: str) -> None:
        """Muda bitrate reiniciando o encoder."""
        self.bitrate = new_bitrate
        log.info("Mudando bitrate para %s, reiniciando encoder...", new_bitrate)
        if self._process:
            self._process.terminate()
            # O health_monitor vai relançar automaticamente
