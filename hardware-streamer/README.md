# Pasta para hardware do streamer

O código do Field Agent tem uma única fonte em `ratonet/field/`. Este diretório contém a configuração e a lista de dependências para gerar uma distribuição leve.

## O que está incluso

- `ratonet/field/` (agente, setup, telemetria, encoder, bonding)
- `ratonet/common/` (logger e protocolo)
- `ratonet/config.py`
- `requirements.txt`
- `.env.example`

## Gerar o pacote para o hardware

Na raiz do repositório:

```bash
python3 scripts/build_field_bundle.py
```

Copie `dist/ratonet-field.tar.gz` para o equipamento. O pacote contém somente o agente, os módulos compartilhados e sua configuração, sem copiar segredos ou ambientes virtuais.

## Instalação do pacote no hardware

```bash
tar -xzf ratonet-field.tar.gz
cd ratonet-field
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Em um clone completo, instale com `pip install -e .` na raiz e execute o mesmo módulo. Não é necessário gerar o pacote nesse caso.

## Configuração guiada (recomendado)

```bash
python -m ratonet.field.setup
```

## Execução

O agente lê `FIELD_STREAMER_ID`, `FIELD_API_KEY` e `FIELD_SERVER_WS_URL` do `.env` (`chmod 600 .env`). Não passe `--key` na linha de comando: ela fica visível em `ps` para outros usuários.

Modo telemetria:

```bash
python -m ratonet.field.main
```

Modo telemetria + vídeo:

```bash
python -m ratonet.field.main --video
```

O servidor precisa ser `wss://`. O agente recusa `ws://` fora de `localhost`, salvo com `--allow-insecure` (só em rede confiável). Se o servidor recusar a key (rotacionada ou inválida) ou o cadastro não estiver aprovado, o agente para em vez de reconectar: corrija o `.env` e reinicie.

Se outra conexão com a mesma key assumir a sessão (close 4000), o agente espera 30 s e tenta de novo; se não foi você, rotacione a key no painel. Com `--video` e câmera `/dev/videoN`, o áudio vem de `FIELD_AUDIO_DEVICE` (ALSA); vazio, vai silêncio. Erros do FFmpeg aparecem no log como WARNING.

## Dependências de sistema (fora do pip)

- `ping` (normalmente já disponível)
- `ffmpeg` (se usar `--video`)
- `gpsd` (se usar GPS USB)
- `srtla_send` (opcional, se usar SRTLA)
