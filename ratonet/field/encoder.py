"""Gerenciamento do FFmpeg para captura de vídeo e envio via SRT.

Lança FFmpeg como subprocess assíncrono, monitora saúde do processo
e reinicia automaticamente em caso de crash.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import TYPE_CHECKING, List, Optional

from ratonet.common.logger import get_logger

if TYPE_CHECKING:
    from ratonet.field.bonding import SRTLASender

log = get_logger("encoder")

VIDEO_ONLY_DEVICES = ("/dev/video", "/dev/v4l/", "dshow:")  # capturas sem faixa de áudio própria


def _video_only(device: str) -> bool:
    """Captura simples sem áudio próprio: V4L2, DirectShow sem ':audio=' e AVFoundation sem índice de áudio."""
    if device.startswith("avfoundation:"):
        spec = device.split(":", 1)[1]
        return ":" not in spec or spec.rsplit(":", 1)[1] in ("", "none")
    return device.startswith(VIDEO_ONLY_DEVICES) and ":audio=" not in device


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
        audio_device: str = "",
        audio_format: str = "alsa",
        sources=None,
        active_camera: str = "",
    ) -> None:
        from ratonet.field.capture import CameraMixer
        self.mixer = CameraMixer(sources, resolution, fps, active_camera) if sources else None
        self._pump_task = None
        self.device = device
        self.audio_device = audio_device
        self.audio_format = audio_format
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
        self._launched_at = 0.0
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
        elif self.device.startswith(("dshow:", "avfoundation:") + VIDEO_ONLY_DEVICES):
            # V4L2 (Linux), DirectShow (Windows) ou macOS "avfoundation:VÍDEO:ÁUDIO" (ex.: avfoundation:0:0,
            # índices de ffmpeg -f avfoundation -list_devices true -i "")
            from ratonet.field.capture import CaptureSource
            cmd += CaptureSource("single", self.device).arguments(self.resolution, self.fps)
        elif self.device == "testsrc":
            # Fonte de teste (para desenvolvimento)
            cmd += [
                "-re", "-f", "lavfi",
                "-i", f"testsrc=size={self.resolution}:rate={self.fps}",
            ]
        else:
            # Tenta como input genérico
            cmd += ["-i", self.device]

        # Mixer e capturas só de imagem: sem FIELD_AUDIO_DEVICE vai silêncio,
        # porque os destinos RTMP esperam uma faixa de áudio.
        audio = self.audio_device or ("silence" if self.mixer or _video_only(self.device) else "")
        if audio == "none":
            cmd += ["-map", "0:v:0", "-an"]
        elif not audio and self.device != "testsrc":
            cmd += ["-map", "0:v:0", "-map", "0:a:0?"]  # áudio da própria entrada, se houver
        else:
            if audio == "silence":
                cmd += ["-re", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
            elif audio:
                if self.audio_format not in {"alsa", "pulse", "dshow", "avfoundation"}:
                    raise ValueError("Formato de áudio inválido: alsa, pulse, dshow ou avfoundation")
                cmd += ["-f", self.audio_format, "-i", audio]
            else:
                cmd += ["-re", "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000"]
            cmd += ["-map", "0:v:0", "-map", "1:a:0"]
            # Captura simples: áudio à parte nunca acaba e, sem -shortest, a câmera cai, o FFmpeg segue
            # só com o áudio e o monitor não relança. O mixer nunca para de mandar imagem e o stop()
            # encerra o processo: ali -shortest só atrapalha (no FFmpeg 6.x/8.0 a fila dele segura até
            # 10 s de pacotes, e com microfone derrubaria a live quando ele desconecta).
            if not self.mixer:
                cmd.append("-shortest")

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
        await self._launch()
        if self.mixer:
            await self.mixer.start()

        # Monitor de saúde em background
        self._monitor_task = asyncio.create_task(self._health_monitor())

    async def stop(self) -> None:
        """Para o encoder."""
        self._running = False
        if self._monitor_task:
            self._monitor_task.cancel()
            await asyncio.gather(self._monitor_task, return_exceptions=True)
            self._monitor_task = None
        if self._pump_task:
            self._pump_task.cancel()
            await asyncio.gather(self._pump_task, return_exceptions=True)
            self._pump_task = None
        if self.mixer:
            await self.mixer.stop()
        if self._process and self._process.returncode is None:
            if self.mixer and self._process.stdin:
                self._process.stdin.close()
            # O áudio à parte do mixer nunca acaba: sem SIGTERM o FFmpeg só sairia no kill, 5 s depois.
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
        self._launched_at = time.monotonic()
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

                # Só quedas seguidas aumentam a espera; um encoder que ficou de pé recomeça do zero.
                if time.monotonic() - self._launched_at > 30:
                    self._restart_count = 0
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
