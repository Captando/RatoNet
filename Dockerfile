FROM python:3.11-slim

WORKDIR /app

# FFmpeg inclui o listener SRT e a distribuição RTMP.
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

# Servidor e FFmpeg rodam sem root; o setpriv (util-linux) faz a troca no entrypoint.
RUN useradd --system --no-create-home --shell /usr/sbin/nologin ratonet && \
    command -v setpriv

# Instala dependências Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia projeto
COPY . .

# Instala o pacote
RUN pip install --no-cache-dir -e .

EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/status')" || exit 1

ENTRYPOINT ["sh", "/app/scripts/docker-entrypoint.sh"]
CMD ["python", "-m", "ratonet.server.main"]
