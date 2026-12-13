# RatoNet

[English](README.en.md) · Português · [Changelog](CHANGELOG.md) · [Segurança](SECURITY.md)

Plataforma open-source para **streaming IRL** (In Real Life) com foco em estabilidade de conexão, monitoramento em tempo real e operação resiliente em campo.

Projetada para streamers que transmitem de ambientes externos — estradas, expedições, regiões remotas — onde a conectividade é instável e múltiplos links de rede são essenciais.

---

## Arquitetura

```
┌─────────────────┐     WebSocket/REST      ┌─────────────────────────┐
│   Field Agent    │ ◄─────────────────────► │      VPS Server         │
│  (hardware IRL)  │     telemetria + GPS    │  (FastAPI + Dashboard)  │
└────────┬────────┘                          └────────┬──────┬────────┘
         │                                            │      │
   SRT + SRTLA bonding                          RTMP relay   │
         │                                            │      │
         └──────────────────────────┐    ┌────────────┘      │
                                    │    │              WebSocket
                                    ▼    ▼                   │
                              ┌──────────────┐    ┌──────────▼────────┐
                              │ Twitch/YouTube│    │  Dashboard Web    │
                              │  (via RTMP)   │    │  + Overlays OBS   │
                              └──────────────┘    │  + PWA GPS Tracker │
                                                   └───────────────────┘
```

O sistema tem três responsabilidades. Na VPS, um único processo FastAPI gerencia o ciclo de vida do dashboard, das entradas de vídeo, dos relays e do OBS:

| Componente | Função | Onde roda |
|---|---|---|
| **Field Agent** | Coleta GPS, hardware, rede; faz bonding SRT | No hardware de campo (Raspberry Pi, laptop, etc.) |
| **VPS Server** | Uma entrada SRT por streamer, relay RTMP, health monitor, OBS control | Servidor VPS na nuvem |
| **Dashboard** | API REST, WebSocket em tempo real, mapa ao vivo, overlays | Mesmo servidor (FastAPI) |

---

## Funcionalidades

### Telemetria em Tempo Real
- **GPS** — Posição, velocidade, altitude, heading, satélites (via gpsd)
- **Hardware** — CPU, temperatura, RAM, disco, bateria (via psutil)
- **Rede** — RTT, jitter, packet loss, bandwidth por interface
- **Starlink** — Latência, velocidade, obstrução (via gRPC). Experimental: exige `grpcio` e os protos `spacex.api.device`, gerados à parte (por exemplo com o [starlink-grpc-tools](https://github.com/sparky8512/starlink-grpc-tools)) e fora das dependências do RatoNet. Sem eles o agente avisa no log e manda a Starlink como desconectada
- **Reverse geocoding** — Nome do bairro/cidade via OpenStreetMap Nominatim

### Bonding de Rede
- **SRTLA** — Protocolo real de bonding do BELABOX (srtla_send + srtla_rec)
- **SRT direto** — Fallback de um link, pela rota de rede do sistema operacional
- **Negociação de sessão** — O servidor informa porta, transporte e senha SRT antes de iniciar o encoder
- **SRTLA opcional** — Exige `srtla_send` no campo e `srtla_rec` na VPS; sem os binários, a sessão usa SRT direto

### Health Monitor + OBS
- Saúde baseada em frames realmente recebidos pelo FFmpeg, por streamer
- Estados: UNKNOWN (aguardando vídeo), HEALTHY, DEGRADED e DOWN
- Telemetria conectada não significa vídeo recebido. O indicador mede a entrada de vídeo, não confirma publicação na plataforma de destino
- Troca automática de cena OBS (LIVE ↔ BRB) via OBS WebSocket. Se o OBS abrir depois do servidor ou reiniciar, a automação reconecta na próxima mudança de estado do vídeo
- Delay configurável para evitar flapping
- Configure `OBS_STREAMER_ID` para selecionar o streamer que controla a instância OBS

### RTMP Relay (Multi-Streamer)
- **Cada streamer configura suas próprias stream keys** (Twitch, YouTube, Kick, custom)
- Relay individual por streamer — quando o agente conecta com `--video`, inicia um FFmpeg; quando desconecta, encerra
- Suporte a múltiplos destinos simultâneos por streamer (multistream)
- URLs RTMP mascaradas na API (segurança das stream keys)
- Portas SRT limitadas e reutilizáveis; cada sessão recebe sua própria senha de criptografia
- Uma entrada H.264/AAC alimenta múltiplos destinos RTMP via tee/fifo, com recuperação independente dos destinos

### Dashboard Web
- Mapa em tela cheia com Leaflet local e tiles do OpenStreetMap escurecidos (provedor trocável por `DASHBOARD_MAP_TILE_URL`)
- Marcadores que giram com o rumo, etiqueta com nome e velocidade, e trilha de deslocamento
- Lista de streamers ao vivo e telemetria do selecionado (folha deslizante no celular)
- Atualização em tempo real via WebSocket
- API REST completa para integração

### Overlays OBS (estilo RealtimeIRL)
- **Mapa** — Mini-mapa Leaflet com posição e trilha
- **Velocidade** — Velocímetro digital com altitude e heading
- **Localização** — Nome do bairro/cidade (reverse geocoding)
- **Saúde** — Score e barras de qualidade de conexão
- **LivePix** — Alertas de doação animados (integração LivePix)

Cada overlay é um HTML autocontido, adicionado no OBS como Browser Source.

### Painel do Streamer (`/panel/`)
- Login com API key — responsivo (mobile + desktop)
- **Início** — Status ao vivo, velocidade, saúde do vídeo, API key e `.env` do field agent
- **Perfil** — Nome, foto, cor, redes sociais, privacidade e exclusão da conta
- **Destinos** — Destinos RTMP (Twitch, YouTube, Kick ou outro servidor)
- **Overlays** — URLs copiáveis para o OBS, nova pull key e token LivePix

### Painel Admin (`/admin/`)
- Login com ADMIN_TOKEN
- **Streamers** — Contadores, filtros (Todos, Pendentes, Ao vivo, Sem vídeo) e ações: aprovar, coroar, rotacionar key, remover
- **Ao vivo** — Quem está conectado agora, com saúde do vídeo, posição e aparelho

### PWA GPS Tracker
- App web instalável para celular do streamer
- Rastreamento GPS em primeiro plano (`watchPosition` + Wake Lock API)
- Sessão GPS separada da sessão de hardware; envio REST com confirmação de recebimento
- Fila offline persistente em IndexedDB, com reenvio ao reconectar ou reabrir e iniciar o tracker
- Service Worker para cache e operação sem rede

### Plataforma Multi-Streamer
- Registro de streamers com API key e pull key (read-only)
- Painel admin para aprovação e gerenciamento
- Suporte a múltiplos streamers simultâneos no mapa
- Cada streamer tem suas credenciais e configuração independente

---

## Hardware Recomendado

Guia completo para o streamer montar seu setup IRL solo:

### Encoder (computador de campo)

| Dispositivo | Uso | Observações |
|---|---|---|
| **Raspberry Pi 5 (8GB)** | Encoder + telemetria | Leve, barato, roda srtla_send + field agent. Melhor custo-benefício. |
| **Intel NUC / Mini PC** | Encoding pesado (1080p60) | Mais potência para encoding por hardware (Intel QuickSync) |
| **Laptop velho** | Alternativa zero custo | Qualquer laptop com Linux funciona |

### Modems / Conectividade

| Dispositivo | Tipo | Observações |
|---|---|---|
| **Huawei E3372h** | Modem USB 4G | Barato, plug-and-play no Linux. Use 2-4 unidades com chips de operadoras diferentes. |
| **Quectel RM520N** | Modem 5G M.2 | Alta performance, precisa de adaptador USB |
| **GL.iNet Mudi V2 (GL-E750V2)** | Roteador 4G portátil | Tem bateria própria, OpenWrt, bom para setup compacto |
| **NanoPi NEO3 Plus + Fibocom FM350-GL** | Gateway 5G DIY | Opção 5G barata (FM350-GL ~US$40, módulo de notebook). Imagem FriendlyWrt pronta com painel LuCI: [nanopi-fm350-manager](https://github.com/msaulohenrique/nanopi-fm350-manager). Entrega a internet pela porta RJ45 (NAT), então conta como 1 link Ethernet por unidade. |
| **Starlink Mini** | Internet satelital | Backup para áreas sem 4G. ~1kg, alimenta via USB-C PD. |
| **Peplink MAX BR1** | Roteador bonding | Bonding nativo por hardware (alternativa cara ao SRTLA) |

> **Dica:** Para bonding, use **2-4 chips de operadoras diferentes** (ex: Claro + Vivo + Tim + Oi). O SRTLA distribui pacotes entre todos os links automaticamente.

> **Atenção com gateways (Mudi, NanoPi, Peplink):** eles chegam no encoder como interface **Ethernet**, não como modem. Para bonding com mais de um, cada gateway precisa de um adaptador USB-Ethernet no encoder e de alimentação própria. O RSRP/SINR fica no painel do próprio gateway, não na telemetria do RatoNet.

### GPS

| Dispositivo | Uso | Observações |
|---|---|---|
| **u-blox 7/8/9 USB** | GPS dedicado | ~R$30, plug-and-play com gpsd. Precisão de 2-3m. |
| **Celular com PWA** | GPS via browser | Alternativa sem hardware extra — use a PWA em `/pwa/` |

### Camera / Captura

| Dispositivo | Uso | Observações |
|---|---|---|
| **GoPro Hero** | Camera de ação | Saída HDMI limpa (sem OSD), resistente a chuva |
| **Sony ZV-1 / ZV-E10** | Camera dedicada | Melhor qualidade de imagem, autofoco excelente |
| **Elgato Cam Link 4K** | Placa de captura USB | HDMI → USB, funciona como webcam no Linux |
| **Captura genérica USB** | Alternativa barata | ~R$50 no AliExpress, funciona com v4l2 |
| **Webcam USB** | Alternativa simples | Logitech C920/C922 — sem placa de captura |

### Energia

| Dispositivo | Uso | Observações |
|---|---|---|
| **Powerbank 20.000+ mAh** | Alimentação principal | USB-C PD (65W+) para Raspberry Pi + modems |
| **Powerbank 50.000 mAh** | Longa duração | Para lives de 8+ horas |
| **Bateria V-Mount** | Setup profissional | 14.4V, mais capacidade, mais pesada |

### Montagem

| Item | Uso |
|---|---|
| **Mochila com abertura lateral** | Acomoda encoder + modems + powerbank |
| **Gimbal DJI RS / Zhiyun** | Estabilização (opcional) |
| **Tripod de selfie** | Alternativa leve |

### Setup Mínimo (baixo custo)

```
Raspberry Pi 5 (8GB)       ~R$ 500
2x Huawei E3372h (4G)      ~R$ 200
GPS USB u-blox              ~R$  30
Webcam Logitech C920        ~R$ 300
Powerbank 20.000mAh PD      ~R$ 150
Mochila                     ~R$  80
                     Total: ~R$ 1.260
```

---

## VPS Recomendada

O servidor VPS precisa de:
- **IP público** com portas UDP abertas (SRT/SRTLA)
- **2+ vCPU, 4+ GB RAM** (SRT receiver + FFmpeg relay)
- **Localização próxima** ao streamer (latência menor = stream mais estável)

Recomendamos a [**Hostinger VPS**](https://hostinger.com.br?REFERRALCODE=BY1GDEV2DDXO) — planos KVM com IP dedicado, bom custo-benefício para IRL streaming:

| Plano | Specs | Uso |
|---|---|---|
| **KVM 1** | 1 vCPU, 4GB RAM | 1 streamer, relay simples |
| **KVM 2** | 2 vCPU, 8GB RAM | Recomendado — múltiplos streamers + SRTLA + relay |
| **KVM 4** | 4 vCPU, 16GB RAM | Setup profissional com vários destinos RTMP |

### Setup Rápido na VPS

```bash
# 1. Na VPS (Ubuntu 24.04; em outro sistema, instale o Docker Engine com o plugin Compose pelo guia da Docker)
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git

# 2. Clone o projeto
git clone https://github.com/Captando/RatoNet.git
cd RatoNet

# 3. Configure
cp .env.example .env
nano .env  # ajuste ADMIN_TOKEN (mínimo 24 caracteres) e RATONET_DOMAIN

# 4. Suba
docker compose --profile https up -d --build

# 5. Abra as portas no firewall
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 9000:9099/udp  # entradas SRT e SRTLA por sessão
```

Antes de iniciar, aponte o DNS de um domínio para a VPS e configure `RATONET_DOMAIN=live.seu-dominio.com`. Acesse `https://live.seu-dominio.com`. O Caddy obtém e renova o certificado, envia HSTS e limita o corpo das requisições a 1 MB; as portas 80 e 443 precisam estar acessíveis. `FIELD_SERVER_WS_URL` é opcional: sem ele, o servidor entrega aos streamers `wss://live.seu-dominio.com/ws/field`, derivado da requisição HTTPS.

O container roda como o usuário sem privilégio `ratonet`: o entrypoint ajusta o dono de `./data` e troca de usuário antes de iniciar. O `.env` entra como variáveis de ambiente (`env_file`), sem ser montado, e o log do Docker roda com até 3 arquivos de 10 MB.

Para desenvolvimento local, use `docker compose up -d --build` e `http://localhost:8000`. A porta 8000 fica vinculada ao loopback; em produção, o acesso público é pelo proxy HTTPS. GPS e Service Worker no celular exigem HTTPS.

### Atualização de instalações existentes

- **Antes de atualizar, faça backup do banco**: `docker compose stop ratonet && cp data/ratonet.db data/ratonet.db.bak-$(date +%F)`.
- Atualize **servidor e agente de campo juntos**: o agente agora espera `session_ready` antes de iniciar vídeo e manda a API key na primeira mensagem do WebSocket, não na URL. O servidor ainda aceita `?key=` de agentes antigos. A PWA usa `source=gps` para coexistir com o hardware.
- Destinos RTMP: no máximo 5 por streamer, sem `localhost` nem IP de loopback, privado ou link-local. Destinos já gravados que passem do limite ou não sejam mais válidos são ignorados pelo relay, com aviso no log.
- Configure destinos no painel de cada streamer. O relay global legado (`RTMP_PRIMARY_URL`/`RTMP_SECONDARY_URL`) foi substituído por entradas isoladas por streamer.
- O intervalo padrão é `9000–9099/udp`: 25 blocos de quatro portas. `SRT_MAX_STREAMERS`, `SRT_MAX_LINKS`, Compose e firewall devem representar o mesmo intervalo. Cada bloco usa sua primeira porta para SRT e a segunda para SRTLA, quando habilitado.
- SRT usa senha aleatória por sessão, enviada pelo WebSocket autenticado; `SRT_PASSPHRASE` não define mais uma senha compartilhada.
- Para SRTLA, instale os binários do [BELABOX](https://github.com/BELABOX/srtla) nas respectivas máquinas (ou na imagem Docker) e habilite `SRTLA_ENABLED=true` em ambas. Configure roteamento por IP de origem no Linux de campo. O sender gera o arquivo de IPs exigido pelo binário. A porta SRTLA remota agora é negociada por sessão; não é uma porta global fixa.
- Mantenha **um worker Uvicorn**: conexões, processos de vídeo e portas pertencem ao mesmo processo. Escala horizontal exige coordenação externa e não está implementada.
- Se uma versão anterior esteve exposta, substitua stream keys, tokens LivePix e credenciais que possam ter sido lidos pelas rotas corrigidas, e rotacione as API keys e pull keys (`/api/me/rotate-key` e `/api/me/rotate-pull-key`).

### Segurança em produção

- `ADMIN_TOKEN` com no mínimo 24 caracteres aleatórios.
- Rate limit em memória, por IP: cadastro (`/api/register`) 5 por hora; falhas de API key 20 a cada 5 minutos (429 no REST, close 4029 no WebSocket); falhas de token admin 10 a cada 15 minutos. Na API key só a tentativa errada é bloqueada: a key correta passa mesmo de um IP que estourou o limite (CGNAT do 4G). No admin o IP bloqueado espera os 15 minutos inclusive com o token certo, para que o 429 não revele quando um palpite acertou. IPv6 conta pela rede /64. Atrás de proxy, o IP vem do `X-Forwarded-For` dos proxies listados em `FORWARDED_ALLOW_IPS`: liste só a rede do proxy, nunca `*` (com `*` o uvicorn usa o primeiro IP do header, que o cliente escolhe quando o proxy acrescenta ao header em vez de sobrescrever). O Compose já configura isso: o Caddy roda na rede do host, para ver o IP real também de clientes IPv6, e repassa ao app pelo loopback (`127.0.0.1:8000`).
- `DB_AUTO_APPROVE=true` abre a plataforma: qualquer cadastro anônimo manda telemetria e aparece no mapa público. Vídeo não: a conta só recebe slot de vídeo (25 no total, `SRT_MAX_STREAMERS`) e FFmpeg depois que o admin a confirma em `/admin/`, para que cadastros anônimos não esgotem as entradas. Até lá o agente com `--video` conecta só com telemetria e avisa no log; depois da confirmação, reinicie o agente para o vídeo subir. Mesmo assim, prefira `false` e aprove pelo `/admin/`.
- Rode servidor e agente sob Docker ou systemd. Assim o FFmpeg e o `srtla_send` morrem junto com o processo principal; rodando solto, um `kill -9` deixa FFmpeg órfão segurando portas e câmera.
- `RTMP_ALLOW_PRIVATE_HOSTS=true` aceita destinos em loopback e rede privada. Use só em testes.
- O filtro de destinos RTMP olha o endereço escrito na URL; um nome DNS que resolva para IP interno passa. Para fechar de vez, bloqueie no firewall a saída do container para loopback, rede privada e link-local (`169.254.0.0/16`).

---

## Setup Rápido (Desenvolvimento Local)

### Requisitos
- Python 3.9+
- FFmpeg (para pipeline de vídeo)
- srtla_send / srtla_rec (opcional, para bonding BELABOX)
- gpsd (opcional, para GPS real)

### Instalação

```bash
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip   # instalação editável pede pip 21.3+
pip install -e ".[dev]"
```

### Configuração

Copie e edite o `.env`:

```bash
cp .env.example .env
```

Variáveis principais:

```env
# Dashboard
DASHBOARD_HOST=0.0.0.0
DASHBOARD_PORT=8000
DASHBOARD_STATIC_DIR=.
# Tiles do mapa público (padrão: OpenStreetMap) e a atribuição que o provedor exige
# DASHBOARD_MAP_TILE_URL=https://tile.openstreetmap.org/{z}/{x}/{y}.png
# DASHBOARD_MAP_ATTRIBUTION=&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>

# Banco de Dados
DB_PATH=ratonet.db
DB_AUTO_APPROVE=false

# Admin (mínimo 24 caracteres)
ADMIN_TOKEN=seu_token_seguro_aqui

# SRT
SRT_BASE_PORT=9000
SRT_LATENCY_MS=500
SRT_MAX_LINKS=4

# SRTLA (opcional — desabilitado por padrão)
SRTLA_ENABLED=false
SRTLA_SEND_PORT=5000
# A porta remota é negociada pelo servidor por sessão.

# RTMP Relay — destinos configurados por streamer no painel /panel/

# OBS WebSocket
OBS_HOST=localhost
OBS_PORT=4455
OBS_PASSWORD=
OBS_STREAMER_ID=UUID_DO_STREAMER
OBS_SCENE_LIVE=LIVE
OBS_SCENE_BRB=BRB

# Field Agent (wss://; ws:// só em localhost)
FIELD_SERVER_WS_URL=wss://seu-dominio/ws/field
FIELD_TELEMETRY_INTERVAL_S=1.0
FIELD_GPS_DEVICE=localhost:2947
FIELD_STARLINK_ADDR=192.168.100.1:9200
```

A saúde do vídeo usa limites fixos de frames recebidos (atraso acima de 2,5 s = DEGRADED, acima de 5 s = DOWN); `HEALTH_CHECK_INTERVAL_S` só define a frequência da checagem.

### Rodando

**Com Docker (recomendado para produção):**
```bash
cp .env.example .env
# edite .env com suas configurações
docker compose up -d
```

**Servidor (dashboard, API, entradas SRT, relay e OBS num processo só):**
```bash
source venv/bin/activate
python -m ratonet.dashboard.main
# Acesse http://localhost:8000
```

`python -m ratonet.server.main` é um atalho para o mesmo processo:
```bash
python -m ratonet.server.main
```

**Field Agent:**
```bash
# Setup interativo
python -m ratonet.field.setup

# Ou direto (lê FIELD_STREAMER_ID, FIELD_API_KEY e FIELD_SERVER_WS_URL do .env)
python -m ratonet.field.main
```

**Testes:**
```bash
pytest
```

Regressões no navegador e transmissão real (FFmpeg com suporte SRT):

```bash
pip install -e '.[dev,browser]'
python -m playwright install chromium
RATONET_BROWSER_TEST=1 pytest -q tests/test_browser.py
RATONET_MEDIA_TEST=1 pytest -q tests/test_media_integration.py
```

O teste de mídia usa vídeo sintético, SRT criptografado e dois receptores RTMP locais, e verifica os arquivos recebidos com `ffprobe`. Não usa contas de Twitch/YouTube. O GitHub Actions executa essas verificações em Linux com Python 3.11 e roda a suíte unitária também em 3.9 e 3.12. As dependências de teste ficam no extra `dev` do `pyproject.toml`; o `requirements.txt` e a imagem Docker levam só o necessário para rodar.

---

## Setup do Raspberry Pi (Field Agent)

Guia passo a passo para instalar o RatoNet no Raspberry Pi (ou qualquer Linux) que vai no campo com o streamer.

### 1. Preparar o Raspberry Pi

```bash
# Atualiza o sistema
sudo apt update && sudo apt upgrade -y

# Instala dependências
sudo apt install -y python3 python3-venv python3-pip git ffmpeg gpsd gpsd-clients

# (Opcional) Instala SRT tools para bonding
sudo apt install -y srt-tools
```

### 2. Instalar o RatoNet

```bash
git clone https://github.com/Captando/RatoNet.git
cd RatoNet
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -e .
```

### 3. Cadastrar na plataforma

**Opção A — Setup wizard interativo (recomendado):**
```bash
python -m ratonet.field.setup
```

O wizard vai:
1. Pedir a URL do servidor (ex: `wss://seu-dominio/ws/field`; só o domínio vira `wss://`, e `ws://` fora de localhost pede confirmação)
2. Cadastrar você automaticamente ou usar ID/key existentes
3. Detectar interfaces de rede (modems 4G, Wi-Fi, Ethernet)
4. Testar conectividade de cada interface
5. Gerar o `.env` pronto para uso, com permissão 0600

**Opção B — Cadastro manual via API:**
```bash
# Cadastra no servidor
curl -X POST https://SEU-DOMINIO/api/register \
  -H "Content-Type: application/json" \
  -d '{"name": "Meu Nome", "email": "email@exemplo.com"}'

# Anote o id, api_key e pull_key retornados
```

> **Importante:** Se `DB_AUTO_APPROVE=false` (padrão), o admin precisa aprovar seu cadastro em `/admin/` antes de você conseguir conectar. Com `true`, telemetria e mapa funcionam na hora, mas o vídeo só é liberado depois que o admin confirmar a conta (reinicie o agente depois disso).

### 4. Configurar stream keys (no painel web)

Acesse `https://SEU-DOMINIO/panel/`, faça login com sua API key e configure:
- **Destinos** — Adicione seus destinos RTMP (Twitch, YouTube, Kick)
- **Overlays** — Copie as URLs dos overlays para o OBS e, se quiser, salve o token LivePix para alertas de doação

### 5. Iniciar o Field Agent

```bash
cd RatoNet
source venv/bin/activate

# Modo básico (só telemetria GPS + hardware + rede)
python -m ratonet.field.main

# Com vídeo (FFmpeg + SRT bonding para a VPS)
python -m ratonet.field.main --video
```

O agente lê ID, API key e servidor do `.env`. Evite `--key`: a linha de comando aparece em `ps` para qualquer usuário. Ele recusa `ws://` fora de localhost (salvo com `--allow-insecure`) e para de reconectar quando o servidor recusa a key (close 4001, por exemplo após rotação) ou o cadastro não está aprovado (4003). Nesses casos ele sai com código 0; por isso a unit abaixo usa `Restart=on-failure`, que reinicia só em falha e não fica martelando o servidor com a key velha.

Se outra conexão com a mesma API key assumir a sessão (close 4000, "Sessão substituída"), o agente registra um erro e para, para não ficar disputando a live com a outra conexão. Se não foi você (nem um encoder reserva), rotacione a key no painel: alguém tem a sua.

Áudio com `--video`: câmera V4L2 (`/dev/videoN`) só entrega imagem. Indique o dispositivo ALSA da placa de captura ou do microfone em `FIELD_AUDIO_DEVICE` (por exemplo `hw:1,0`; liste com `arecord -l`). Vazio, o encoder manda silêncio, para os destinos RTMP receberem uma faixa de áudio. No macOS, use `FIELD_VIDEO_DEVICE=avfoundation:0:0` (índices de vídeo e áudio de `ffmpeg -f avfoundation -list_devices true -i ""`). Erros do FFmpeg aparecem no log como WARNING.

Para usar câmeras DJI Osmo por USB ou DJI Mimo/RTMP, várias câmeras com reserva automática e corte confirmado, consulte o [guia de captura e troca de câmera](hardware-streamer/README.md#captura-dji-osmo-e-troca-de-câmera).

### 6. Rodar como serviço (auto-start no boot)

Com o agente ligado desde o boot, a telemetria chega ao painel e aos overlays, mas o mapa público só mostra você (posição e selo Live) quando há vídeo chegando à VPS ou a PWA está compartilhando a posição. O equipamento ligado em casa não aparece no mapa.

```bash
sudo tee /etc/systemd/system/ratonet-field.service > /dev/null << 'EOF'
[Unit]
Description=RatoNet Field Agent
After=network-online.target gpsd.service
Wants=network-online.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/RatoNet
Environment=PATH=/home/pi/RatoNet/venv/bin:/usr/bin:/bin
# ID e API key ficam no .env (chmod 600), não na unit, que qualquer usuário lê
EnvironmentFile=/home/pi/RatoNet/.env
ExecStart=/home/pi/RatoNet/venv/bin/python -m ratonet.field.main --video
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# Ativa e inicia
sudo systemctl daemon-reload
sudo systemctl enable ratonet-field
sudo systemctl start ratonet-field

# Ver logs
journalctl -u ratonet-field -f
```

### 7. Configurar GPS (opcional)

Se tiver um receptor GPS USB (u-blox):

```bash
# Conecta o GPS USB e verifica
ls /dev/ttyACM*  # ou /dev/ttyUSB*

# Configura o gpsd
sudo dpkg-reconfigure gpsd
# Device: /dev/ttyACM0
# Start gpsd automatically: Yes

# Testa
cgps -s  # deve mostrar coordenadas após fix
```

Sem fix (túnel, receptor sem céu) ou sem receptor, o agente não manda posição: o mapa mantém a última posição real, ou a da PWA. O gpsd sem dispositivo também não trava o resto da telemetria.

Se não tiver GPS USB, use a **PWA GPS Tracker** no celular: acesse `https://SEU-DOMINIO/pwa/` e inicie o tracking. Ela pode funcionar ao mesmo tempo que o hardware; GPS recente do celular tem prioridade sobre o GPS do equipamento.

---

## API

### Registro

```bash
# Cadastrar novo streamer
curl -X POST http://localhost:8000/api/register \
  -H "Content-Type: application/json" \
  -d '{"name": "Meu Nome", "email": "email@exemplo.com"}'
```

Retorna `id`, `api_key` (escrita), `pull_key` (leitura para overlays) e `server_url` (URL do `/ws/field`). Limite de 5 cadastros por hora por IP.

O nome é único, sem diferenciar maiúsculas e minúsculas: cadastro ou troca de nome (`PUT /api/me`) para um nome já usado por outro streamer retorna 409. Assim ninguém põe no mapa um marcador com o nome de outro streamer.

As rotas `/api/me*` e `POST /api/location` recebem a API key no header `Authorization: Bearer SUA_API_KEY`. O parâmetro `?api_key=` ainda funciona, mas a URL acaba em logs e histórico.

### Rotação de chaves

Pelos botões do painel (`/panel/`) ou pela API:

```bash
# Nova API key: a antiga deixa de valer na hora e as sessões abertas (agente e PWA) caem com 4001
curl -X POST https://SEU-DOMINIO/api/me/rotate-key -H "Authorization: Bearer SUA_API_KEY"

# Nova pull key (overlays): atualize as URLs no OBS depois
curl -X POST https://SEU-DOMINIO/api/me/rotate-pull-key -H "Authorization: Bearer SUA_API_KEY"
```

Depois de rotacionar a API key, atualize `FIELD_API_KEY` no `.env` do equipamento e faça login de novo na PWA e no painel.

### Localização pública

A posição só aparece no mapa público enquanto você está ao vivo: vídeo chegando à VPS ou PWA com o tracking ativo. O agente conectado sozinho não publica posição nem selo Live. Os overlays (pull key) recebem a posição sempre que o agente está conectado.

Por padrão, durante a live, a posição aparece no mapa público. Para esconder, desmarque a opção no painel ou use a API (o mapa mostra o streamer sem `gps` nem `location_name`; os overlays com pull key continuam recebendo a posição):

```bash
curl -X PUT https://SEU-DOMINIO/api/me -H "Authorization: Bearer SUA_API_KEY" \
  -H "Content-Type: application/json" -d '{"public_location": false}'
```

### Excluir a conta

O titular pode apagar a própria conta pelo painel ou pela API. Saem do banco nome, e-mail, keys, destinos RTMP e token LivePix; as sessões abertas (agente e PWA) caem com 4001 e a posição sai da memória do servidor. Não há como desfazer.

```bash
curl -X DELETE https://SEU-DOMINIO/api/me -H "Authorization: Bearer SUA_API_KEY"
```

### Configurar Stream Keys

Cada streamer configura até 5 destinos de stream (Twitch, YouTube, Kick, etc.). `localhost` e IPs de loopback, rede privada ou link-local são recusados:

```bash
# Configurar destinos RTMP
curl -X PUT http://localhost:8000/api/me/destinations \
  -H "Authorization: Bearer SUA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '[
    {"platform": "twitch", "rtmp_url": "rtmp://live.twitch.tv/app/live_SUA_KEY", "enabled": true},
    {"platform": "youtube", "rtmp_url": "rtmp://a.rtmp.youtube.com/live2/SUA_KEY", "enabled": true}
  ]'

# Verificar destinos configurados (URLs mascaradas)
curl http://localhost:8000/api/me/destinations -H "Authorization: Bearer SUA_API_KEY"
```

Quando o field agent conectar com `--video`, o servidor negocia a entrada SRT e inicia um FFmpeg para todos os destinos habilitados. Ao desconectar, o relay é encerrado. Alterações de destinos entram em vigor na próxima conexão do agente.

### Endpoints Principais

| Método | Endpoint | Auth | Descrição |
|---|---|---|---|
| POST | `/api/register` | — | Cadastro de streamer (5/hora por IP) |
| GET | `/api/me` | api_key | Dados do próprio perfil |
| PUT | `/api/me` | api_key | Atualizar perfil (inclui `public_location`; nome único) |
| DELETE | `/api/me` | api_key | Excluir a própria conta e derrubar as sessões |
| POST | `/api/me/rotate-key` | api_key | Gera nova API key e derruba as sessões abertas |
| POST | `/api/me/rotate-pull-key` | api_key | Gera nova pull key |
| GET | `/api/me/config` | api_key | Config pronta para field agent |
| GET | `/api/me/destinations` | api_key | Lista destinos de stream (URLs mascaradas) |
| GET | `/api/me/destinations/full` | api_key | Lista destinos com URLs completas (para painel) |
| PUT | `/api/me/destinations` | api_key | Configura até 5 destinos RTMP (Twitch, YouTube, etc.) |
| POST | `/api/me/camera` | api_key | Corta para outra câmera do agente e espera a confirmação (conta confirmada pelo admin) |
| GET | `/api/me/livepix` | api_key | Token LivePix configurado |
| PUT | `/api/me/livepix` | api_key | Salvar token LivePix |
| GET | `/api/map` | — | URL dos tiles e atribuição do mapa público |
| GET | `/api/streamers` | — | Lista streamers ao vivo |
| GET | `/api/streamers/{id}` | — | Dados de um streamer |
| GET | `/api/overlay/data/{id}` | pull_key | Dados para overlays OBS |
| POST | `/api/location` | api_key | Push GPS (fallback REST) |
| GET | `/api/health` | — | Health de todos os streamers |
| GET | `/api/status` | — | Status geral do sistema |

`api_key` = header `Authorization: Bearer SUA_API_KEY`. Nas rotas admin, `Authorization: Bearer ADMIN_TOKEN`.

### Admin

| Método | Endpoint | Auth | Descrição |
|---|---|---|---|
| GET | `/api/admin/streamers` | admin_token | Lista todos os streamers |
| GET | `/api/admin/stats` | admin_token | Contadores e streamers online |
| POST | `/api/admin/streamers/{id}/approve` | admin_token | Aprovar streamer |
| POST | `/api/admin/streamers/{id}/crown` | admin_token | Toggle crown (destaque) |
| POST | `/api/admin/streamers/{id}/rotate-key` | admin_token | Nova API key para o dono (conta tomada com key vazada) |
| DELETE | `/api/admin/streamers/{id}` | admin_token | Remover streamer |

### WebSocket

| Endpoint | Direção | Descrição |
|---|---|---|
| `/ws/dashboard` | Server → Client | Atualizações de telemetria para browsers |
| `/ws/field/{id}?source=field&video=true` | Bidirecional | Negocia `session_ready` e recebe telemetria do field agent |
| `/ws/field/{id}?source=gps` | Bidirecional | Presença da PWA; coordenadas são confirmadas via REST |

Em `/ws/field`, a primeira mensagem do cliente deve ser `{"type": "auth", "key": "SUA_API_KEY"}`, em até 10 s. Key errada ou JSON inválido fecham com 4001; sem a auth em 10 s, 4008 (o cliente deve reconectar: em 4G lento a mensagem atrasa); cadastro não aprovado, 4003; excesso de falhas do mesmo IP, 4029. `?key=` na URL ainda é aceito para clientes antigos.

Troca de câmera: `POST /api/me/camera` manda ao field agent da própria sessão `{"type": "select_camera", "data": {"camera_id": ..., "request_id": ...}}`, e o agente responde com a mensagem `camera_result` (`request_id`, `status` e `active_camera`). Só a sessão `source=field` que recebeu o comando pode confirmá-lo; sem resposta em 5 s, a rota devolve 504. No modo multicâmera o agente também manda a mensagem `cameras` (`ids` e `active`) quando a lista ou a câmera no ar muda; `GET /api/me` devolve isso em `cameras` e o painel do streamer mostra um botão por câmera em "Câmera no ar". Os nomes das câmeras só aparecem para o dono, nunca no mapa público.

---

## Overlays OBS

Adicione como **Browser Source** no OBS:

```
https://SEU-DOMINIO/static/overlays/speed.html?streamer_id=UUID&pull_key=pk_XXX
https://SEU-DOMINIO/static/overlays/map.html?streamer_id=UUID&pull_key=pk_XXX
https://SEU-DOMINIO/static/overlays/location.html?streamer_id=UUID&pull_key=pk_XXX
https://SEU-DOMINIO/static/overlays/health.html?streamer_id=UUID&pull_key=pk_XXX
https://SEU-DOMINIO/static/overlays/livepix.html?streamer_id=UUID&pull_key=pk_XXX
```

> **LivePix:** Configure o token no painel do streamer (`/panel/` → aba Overlays, seção LivePix). O overlay conecta direto ao WebSocket da LivePix e exibe alertas de doação animados. Para testar, adicione `&test=1` na URL.

Tamanhos recomendados:
- **Mapa**: 400x300
- **Velocidade**: 300x120
- **Localização**: 500x60
- **Saúde**: 250x130
- **LivePix**: 450x200

---

## PWA GPS Tracker

Acesse `/pwa/` no celular do streamer:

1. Informe o servidor e a API key e toque "Conectar"
2. Toque "Compartilhar posição"
3. Para melhor experiência, use "Adicionar na tela inicial"

O tracker usa `watchPosition` com alta precisão e solicita Wake Lock para manter a tela ligada. A fila de até 1.000 pontos por streamer fica em IndexedDB e sobrevive a recargas. O reenvio acontece com o tracker ativo e remove cada ponto apenas após resposta do servidor.

Cada ponto carrega o horário da coleta. Pontos mais antigos que 60 segundos ou anteriores à última posição aceita não atualizam o mapa ao vivo; este projeto não mantém histórico de viagens no servidor. Ao sair da conta, a fila local desse streamer é apagada.

> **Nota:** Mantenha a PWA em primeiro plano tanto no iOS quanto no Android. Wake Lock não garante execução com a tela bloqueada ou com o app suspenso. Use o agente de hardware para coleta contínua independente do navegador.

---

## Painéis Web

### Painel do Streamer (`/panel/`)

Acesse `https://SEU-DOMINIO/panel/` e faça login com sua **API key**.

**Abas:**
- **Início** — Status ao vivo, velocidade, saúde do vídeo e posição; API key, `.env` do field agent, link da PWA e "Gerar nova key"
- **Perfil** — Nome, foto, cor no mapa, redes sociais; mostrar ou esconder a posição no mapa público; excluir a conta
- **Destinos** — Destinos RTMP (Twitch, YouTube, Kick ou outro servidor), até 5, com liga/desliga
- **Overlays** — URLs copiáveis de cada overlay OBS, "Gerar nova pull key" e o token LivePix

### Painel Admin (`/admin/`)

Acesse `https://SEU-DOMINIO/admin/` e faça login com o **ADMIN_TOKEN**.

**Abas:**
- **Streamers** — Contadores (cadastros, aprovados, conectados, mapas abertos, agentes de campo), busca, filtros (Todos, Pendentes, Ao vivo, Sem vídeo) e ações por streamer: aprovar (ou liberar vídeo), coroar, rotacionar key e remover. "Sem vídeo" lista contas aprovadas automaticamente que o admin ainda não confirmou; "Rotacionar key" gera uma API key nova para o dono quando a atual vazou
- **Ao vivo** — Quem está conectado agora, em tempo real via WebSocket: saúde do vídeo, velocidade, local, CPU/RAM, bateria e conexões

---

## Estrutura do Projeto

```
RatoNet/
├── index.html                    # Dashboard público (mapa + lista + telemetria)
├── pyproject.toml                # Packaging + entry points CLI
├── requirements.txt              # Dependências Python
├── Dockerfile                    # Container para VPS
├── docker-compose.yml            # Deploy com Docker Compose
├── .env.example                  # Template de configuração
├── LICENSE                       # MIT
├── CONTRIBUTING.md               # Guia de contribuição
│
├── ratonet/                      # Backend Python
│   ├── config.py                 # Configuração centralizada (env vars)
│   │
│   ├── common/                   # Módulos compartilhados
│   │   ├── logger.py             # Logger colorido estruturado
│   │   └── protocol.py           # Protocolo WebSocket (MessageType)
│   │
│   ├── dashboard/                # FastAPI — API + WebSocket + admin
│   │   ├── main.py               # App FastAPI (lifespan, rotas, static)
│   │   ├── routes.py             # Endpoints REST (/api/*)
│   │   ├── admin.py              # Endpoints admin (/api/admin/*)
│   │   ├── ws_handler.py         # WebSocket manager (field + dashboard)
│   │   ├── models.py             # Pydantic models (GPS, Health, Streamer...)
│   │   ├── db.py                 # SQLite async (aiosqlite)
│   │   └── geocoder.py           # Reverse geocoding (Nominatim)
│   │
│   ├── field/                    # Field Agent — roda no hardware de campo
│   │   ├── main.py               # Agent principal (WebSocket client)
│   │   ├── setup.py              # Wizard interativo de configuração
│   │   ├── telemetry.py          # Coleta GPS + hardware + Starlink
│   │   ├── network_monitor.py    # Monitor de interfaces de rede
│   │   ├── bonding.py            # Transporte SRTLA opcional (fallback SRT direto)
│   │   └── encoder.py            # FFmpeg SRT encoder
│   │
│   └── server/                   # VPS Server — recebe streams
│       ├── main.py               # Entry point do ciclo de vida unificado FastAPI
│       ├── srt_receiver.py       # Portas limitadas/reutilizáveis + proxy SRTLA
│       ├── relay.py              # RTMP relay (FFmpeg)
│       ├── health.py             # Estados de saúde usados pela automação do OBS
│       └── obs_controller.py     # OBS WebSocket (troca de cena)
│
├── design/                       # Regras visuais (REGRAS.md), guia da base (BASE.md) e galeria de componentes
│
├── static/                       # Arquivos estáticos
│   ├── css/                      # tokens.css (cores, tipo, espaço) + base.css (componentes)
│   ├── js/                       # ui.js (folha, segmentado, toast, copiar) + dom.js (escape, URL, cor)
│   ├── icons/                    # icons.svg (sprite Lucide) + licença
│   ├── fonts/                    # Barlow Semi Condensed, Atkinson Hyperlegible (woff2) + licenças OFL
│   ├── brand/                    # Favicons, ícones do app e imagem Open Graph
│   ├── vendor/leaflet-1.9.4/     # Leaflet local + licença
│   │
│   ├── overlays/                 # Overlays para OBS Browser Source
│   │   ├── map.html              # Mini-mapa Leaflet
│   │   ├── speed.html            # Velocímetro digital
│   │   ├── location.html         # Nome do local (geocoding)
│   │   ├── health.html           # Score de saúde da conexão
│   │   └── livepix.html          # Alertas de doação LivePix
│   │
│   ├── panel/                    # Painel do Streamer (SPA)
│   │   └── index.html            # Login + 4 abas (início, perfil, destinos, overlays)
│   │
│   ├── admin/                    # Painel Admin (SPA)
│   │   └── index.html            # Login + streamers e ao vivo, com mapa
│   │
│   └── pwa/                      # PWA GPS Tracker (celular)
│       ├── index.html            # Login
│       ├── tracker.html          # Tracker GPS principal
│       ├── manifest.json         # PWA manifest
│       ├── queue.js              # Fila de posições no IndexedDB
│       └── sw.js                 # Service Worker
│
├── scripts/
│   ├── build_field_bundle.py     # Pacote do field agent (hardware-streamer)
│   └── docker-entrypoint.sh      # Entrada do container (troca para usuário sem root)
│
└── tests/                        # Testes (pytest)
    ├── test_config.py            # Configuração
    ├── test_models.py            # Pydantic models
    ├── test_geocoder.py          # Geocoder + haversine
    ├── test_geocoder_async.py    # Geocoder assíncrono (não bloqueia, espaça requisições)
    ├── test_db.py                # CRUD SQLite
    ├── test_routes.py            # Endpoints REST
    ├── test_security.py          # Auth, rotação de keys, privacidade, limites e logs
    ├── test_sessions.py          # Sessões do agente e da PWA, capacidade de vídeo, broadcast
    ├── test_websocket_routes.py  # WebSocket real: GPS e hardware na mesma live
    ├── test_relay.py             # Relay, PortAllocator, SRTLA e OBS
    ├── test_field.py             # Field agent: encoder, GPS, reconexão, bundle
    ├── test_browser.py           # Navegador (Playwright, opt-in)
    └── test_media_integration.py # SRT → FFmpeg → RTMP real (opt-in)
```

---

## APIs Externas Consumidas

| API | Uso | Auth |
|---|---|---|
| **Nominatim (OpenStreetMap)** | Reverse geocoding (coordenadas → nome do local) | Nenhuma (rate limit: 1 req/s; identifique a instalação em `DASHBOARD_GEOCODER_USER_AGENT`) |
| **Tiles do OpenStreetMap** | Fundo do mapa público (o navegador do visitante baixa os tiles) | Nenhuma; a [política de uso](https://operations.osmfoundation.org/policies/tiles/) não aceita tráfego pesado: com muito acesso, aponte `DASHBOARD_MAP_TILE_URL` para outro provedor |
| **gpsd** | Dados GPS do receptor (via socket local) | Local |
| **Starlink gRPC** | Telemetria do dish Starlink (experimental) | Local (rede 192.168.100.x) |
| **OBS WebSocket** | Controle de cenas (fallback automático) | Password local |

O sistema pode ser estendido para consumir qualquer API REST/WebSocket. A arquitetura modular permite adicionar novos coletores de telemetria em `ratonet/field/telemetry.py` ou novos endpoints em `ratonet/dashboard/routes.py`.

---

## Stack Técnica

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.9+, FastAPI, aiosqlite, Pydantic v2, websockets |
| Frontend | HTML5, JavaScript vanilla, CSS próprio (`static/css`), Leaflet.js |
| Streaming | FFmpeg, SRT, SRTLA (BELABOX), RTMP |
| Banco | SQLite (async via aiosqlite) |
| GPS | gpsd, Geolocation Web API (PWA) |
| Overlays | HTML autocontido (OBS Browser Source) |
| PWA | Service Worker, Wake Lock API, IndexedDB |

As fontes (OFL), os ícones (Lucide, ISC) e o Leaflet (BSD-2) são servidos localmente, com as licenças nas próprias pastas em `static/`.

---

## Licença

MIT — veja [LICENSE](LICENSE).
