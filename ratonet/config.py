"""Configuração centralizada do RatoNet via variáveis de ambiente."""

from __future__ import annotations

import json
from typing import Annotated, List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode


class EnvSettings(BaseSettings):
    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


class SRTConfig(EnvSettings):
    """Configuração do pipeline SRT."""

    model_config = {"env_prefix": "SRT_"}

    base_port: int = Field(default=9000, description="Porta base SRT (incrementa por link)")
    latency_ms: int = Field(default=500, description="Latência SRT em milissegundos")
    max_links: int = Field(default=4, ge=2, description="Tamanho do bloco de portas por streamer")
    max_streamers: int = Field(default=25, ge=1, le=1000)


class RTMPConfig(EnvSettings):
    """Destinos RTMP para relay (os destinos em si ficam no painel de cada streamer)."""

    model_config = {"env_prefix": "RTMP_"}

    allow_private_hosts: bool = Field(default=False, description="Aceita destinos RTMP em loopback/rede privada (só para testes)")


class OBSConfig(EnvSettings):
    """Configuração do OBS WebSocket."""

    model_config = {"env_prefix": "OBS_"}

    host: str = Field(default="localhost", description="Host do OBS WebSocket")
    port: int = Field(default=4455, description="Porta do OBS WebSocket")
    password: str = Field(default="", description="Senha do OBS WebSocket")
    streamer_id: str = Field(default="", description="Streamer que controla este OBS; vazio desabilita automação")
    scene_live: str = Field(default="LIVE", description="Nome da cena ao vivo")
    scene_brb: str = Field(default="BRB", description="Nome da cena de fallback")
    fallback_delay_s: float = Field(default=3.0, description="Delay antes de acionar fallback (segundos)")
    recovery_delay_s: float = Field(default=5.0, description="Delay antes de restaurar cena ao vivo")


DEFAULT_SERVER_WS_URL = "ws://localhost:8000/ws/field"


class FieldConfig(EnvSettings):
    """Configuração do agente de campo."""

    model_config = {"env_prefix": "FIELD_"}

    server_ws_url: str = Field(default=DEFAULT_SERVER_WS_URL, description="URL WebSocket do servidor")
    streamer_id: str = ""
    api_key: str = ""
    telemetry_interval_s: float = Field(default=1.0, description="Intervalo de envio de telemetria (segundos)")
    gps_device: str = Field(default="localhost:2947", description="Endereço do gpsd (host:port)")
    starlink_addr: str = Field(default="192.168.100.1:9200", description="Endereço gRPC do Starlink dish")
    network_interfaces: Annotated[List[str], NoDecode] = Field(default_factory=list, description="Interfaces de rede para bonding")
    video_device: str = Field(default="/dev/video0", description="Dispositivo de captura de vídeo")
    audio_device: str = Field(
        default="", description="Áudio mestre (ex.: hw:1,0 com alsa); silence, none, ou vazio: silêncio "
                                "para V4L2/DirectShow/multicâmera e áudio da própria entrada nas demais")
    audio_format: str = Field(default="alsa", description="Backend de FIELD_AUDIO_DEVICE: alsa, pulse, dshow ou avfoundation")
    video_bitrate: str = Field(default="4000k", description="Bitrate do vídeo")
    video_resolution: str = Field(default="1920x1080", description="Resolução do vídeo")
    video_codec: str = Field(default="libx264", description="Codec de vídeo")
    video_fps: int = Field(default=30, ge=1, le=120)
    camera_sources: List[dict] = Field(default_factory=list, description="JSON: id, device, model, transport")
    active_camera: str = Field(default="", description="ID inicial em camera_sources; vazio = a primeira")

    @field_validator("network_interfaces", mode="before")
    @classmethod
    def parse_interfaces(cls, value):
        if isinstance(value, str):
            if value.strip().startswith("["):
                return json.loads(value)
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class HealthConfig(EnvSettings):
    """Intervalo da checagem de saúde (os limites vêm do vídeo recebido, em RTMPRelay.health)."""

    model_config = {"env_prefix": "HEALTH_"}

    check_interval_s: float = Field(default=2.0, description="Intervalo de checagem (segundos)")


class DatabaseConfig(EnvSettings):
    """Configuração do banco de dados."""

    model_config = {"env_prefix": "DB_"}

    path: str = Field(default="ratonet.db", description="Caminho do arquivo SQLite")
    auto_approve: bool = Field(default=False, description="Aprovar streamers automaticamente no cadastro")


class AdminConfig(EnvSettings):
    """Configuração de administração."""

    model_config = {"env_prefix": "ADMIN_"}

    token: str = Field(default="", description="Token de autenticação do admin (obrigatório em produção)")


class SRTLAConfig(EnvSettings):
    """Configuração do SRTLA (bonding BELABOX)."""

    model_config = {"env_prefix": "SRTLA_"}

    enabled: bool = Field(default=False, description="Preferir srtla_send/rec ao SRT direto")
    send_port: int = Field(default=5000, description="Porta local FFmpeg → srtla_send")
    binary_path: str = Field(default="", description="Caminho do binário srtla (vazio = busca no PATH)")


class DashboardConfig(EnvSettings):
    """Configuração do dashboard/API."""

    model_config = {"env_prefix": "DASHBOARD_"}

    host: str = Field(default="0.0.0.0", description="Host do servidor")
    port: int = Field(default=8000, description="Porta do servidor")
    static_dir: str = Field(default=".", description="Diretório dos arquivos estáticos")
    cors_origins: str = ""
    geocoder_user_agent: str = Field(
        default="RatoNet/1.0 (https://github.com/Captando/RatoNet)",
        description="User-Agent enviado ao Nominatim; a política exige identificar a instalação (ex.: com um contato)")
    map_tile_url: str = Field(
        default="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        description="Modelo de URL dos tiles do mapa público; o servidor do OSM não aceita tráfego pesado")
    map_attribution: str = Field(
        default='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        description="Atribuição (HTML) exigida pelo provedor de tiles, sempre visível no mapa")


class Settings(BaseSettings):
    """Configuração raiz que agrega todas as sub-configurações."""

    model_config = {"extra": "ignore"}

    srt: SRTConfig = Field(default_factory=SRTConfig)
    rtmp: RTMPConfig = Field(default_factory=RTMPConfig)
    obs: OBSConfig = Field(default_factory=OBSConfig)
    field: FieldConfig = Field(default_factory=FieldConfig)
    health: HealthConfig = Field(default_factory=HealthConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    admin: AdminConfig = Field(default_factory=AdminConfig)
    srtla: SRTLAConfig = Field(default_factory=SRTLAConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)


settings = Settings()
