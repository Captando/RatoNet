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

Se outra conexão com a mesma key assumir a sessão (close 4000), o agente para; se não foi você, rotacione a key no painel. Com `--video` e câmera `/dev/videoN`, o áudio vem de `FIELD_AUDIO_DEVICE` (ALSA); vazio, vai silêncio. Erros do FFmpeg aparecem no log como WARNING.

## Dependências de sistema (fora do pip)

- `ping` (normalmente já disponível)
- `ffmpeg` (se usar `--video`)
- `gpsd` (se usar GPS USB)
- `srtla_send` (opcional, se usar SRTLA)

## Captura DJI Osmo e troca de câmera

Use um FFmpeg com SRT e com o backend de captura da sua plataforma. O Field Agent abre as fontes em paralelo e envia um único programa pelo SRT ou SRTLA negociado. Configure o agente e o dashboard com a mesma versão para receber confirmação de corte.

### Compatibilidade DJI

Os modos abaixo constam na documentação DJI. A operação com câmera física, firmware, drivers e app no ambiente de campo precisa de validação local.

| Modelo | ID no `.env` | Webcam USB (UVC) | DJI Mimo (RTMP) |
| --- | --- | --- | --- |
| Osmo Action original | `action1` | Sem confirmação DJI | Sim, até 720p |
| DJI Action 2 | `action2` | Sim | Sim |
| Osmo Action 3 / 4 | `action3` / `action4` | Sim | Sim |
| Osmo Action 5 Pro / Action 6 | `action5pro` / `action6` | Sim | Sim |
| Osmo Pocket original | `pocket1` | Sem confirmação DJI | Indisponível |
| DJI Pocket 2 | `pocket2` | Sem confirmação DJI | Sim, com Do-It-All Handle |
| Osmo Pocket 3 / 4 / 4P | `pocket3` / `pocket4` / `pocket4p` | Sim | Sim |
| Osmo 360 | `osmo360` | Sem confirmação DJI | Sim, em modo de lente única |
| Osmo Nano | `osmonano` | Sem confirmação DJI | Indisponível |

Fontes para a matriz [guia DJI de webcam](https://support.dji.com/help/content?customId=en-us03400006962&lang=en&re=US&spaceId=34), [guia DJI Mimo/RTMP](https://support.dji.com/help/content?customId=01700006728&lang=en&paperDocType=ARTICLE&re=PT&spaceId=17), [FAQ DJI Pocket 2](https://www.dji.com/pocket-2/faq) e [FAQ Osmo Pocket 4P](https://www.dji.com/uk/osmo-pocket-4p/faq).

### USB e RTMP

1. Para USB, conecte um cabo de dados e selecione **Webcam** na câmera. Identifique a entrada de vídeo antes de iniciar o agente.

   | Sistema | Listar entradas | Exemplo de `device` |
   | --- | --- | --- |
   | Linux / V4L2 | `v4l2-ctl --list-devices` | `/dev/video0` ou caminho persistente em `/dev/v4l/by-id/` |
   | Windows / DirectShow | `ffmpeg -list_devices true -f dshow -i dummy` | `dshow:UVC Camera` ou o nome alternativo do dispositivo |
   | macOS / AVFoundation | `ffmpeg -f avfoundation -list_devices true -i ""` | `avfoundation:0:none` para vídeo do índice 0 |

2. Para Mimo, configure um servidor RTMP acessível à câmera/celular na rede local e ao Field Agent. No DJI Mimo, abra a visualização da câmera, selecione **Livestream > RTMP** e use o endereço de publicação oferecido pelo servidor, por exemplo `rtmp://192.168.1.10:1935/live/dji`. No `.env`, use `"transport":"rtmp"` e o endereço de leitura oferecido pelo servidor. Use `127.0.0.1` na leitura apenas quando o servidor estiver na mesma máquina que o agente. O servidor precisa oferecer publicação e leitura. Consulte o [fluxo oficial de transmissão do DJI Mimo](https://support.dji.com/help/content?customId=01700006728&lang=en&paperDocType=ARTICLE&re=PT&spaceId=17).
3. Edite o `.env` do agente. Cada item da lista JSON tem um `id` único, `device`, e aceita `model` e `transport`. Use `model=generic` para webcam ou capturadora genérica. O transporte padrão é `auto`, que identifica o backend pelo `device`. Informe `rtmp` explicitamente para Mimo. `FIELD_ACTIVE_CAMERA` vazio seleciona o primeiro item. Uma lista vazia usa `FIELD_VIDEO_DEVICE`.

   ```dotenv
   FIELD_CAMERA_SOURCES=[{"id":"frente","device":"/dev/video0","model":"action4","transport":"uvc"},{"id":"lateral","device":"rtmp://127.0.0.1:1935/live/dji","model":"pocket3","transport":"rtmp"}]
   FIELD_ACTIVE_CAMERA=frente
   FIELD_VIDEO_RESOLUTION=1280x720
   FIELD_VIDEO_FPS=30
   FIELD_AUDIO_DEVICE=silence
   ```

   Escolha resolução e FPS aceitos pelas fontes V4L2/DirectShow. A saída normaliza o vídeo de todas as fontes para esses valores. Cadastre apenas câmeras autorizadas a ir ao ar. A ordem da lista define a prioridade das reservas. Cada fonte aberta consome CPU e banda de captura, então verifique o desempenho no equipamento com as câmeras simultâneas.
4. Inicie com `python -m ratonet.field.main --video`. Para áudio mestre, informe um dispositivo fixo em `FIELD_AUDIO_DEVICE` e o backend em `FIELD_AUDIO_FORMAT`. Exemplos de dispositivo incluem `hw:1,0` para `alsa`, `default` para `pulse`, `audio=Meu Microfone` para `dshow` e `:0` para `avfoundation`. Em multicâmera, valor vazio ou `silence` gera silêncio AAC a 48 kHz. Use `none` para sair sem faixa de áudio. Em captura simples, valor vazio gera silêncio nas entradas que só entregam imagem: V4L2 (`/dev/videoN`, `/dev/v4l/...`), DirectShow sem `:audio=` e AVFoundation sem índice de áudio (`avfoundation:0:none`). Nas demais, como `avfoundation:0:0` e RTMP, mantém a faixa da própria entrada. Erro em `FIELD_CAMERA_SOURCES`, `FIELD_ACTIVE_CAMERA`, `FIELD_AUDIO_FORMAT` ou no bitrate encerra o agente na partida, antes de conectar.

### Corte e recuperação

Envie o ID da câmera configurada com a API key no header `Authorization: Bearer`, como nas demais rotas `/api/me`. Exemplo em shell POSIX com `RATONET_URL` e `FIELD_API_KEY` carregados no ambiente:

```bash
curl -sS -X POST "${RATONET_URL}/api/me/camera" \
  -H "Authorization: Bearer $FIELD_API_KEY" \
  -H 'Content-Type: application/json' -d '{"camera_id":"lateral"}'
```

- HTTP 200 com `status=selected` e `camera_id` confirma o corte no agente.
- HTTP 401 indica key ausente ou inválida. HTTP 403 indica conta não aprovada ou ainda não confirmada pelo admin: como o vídeo, o corte só é liberado depois da confirmação manual em `/admin/`, mesmo com `DB_AUTO_APPROVE=true`.
- HTTP 404 com `status=unknown` ou HTTP 409 com `status=unavailable` preserva a seleção atual e devolve `detail.active_camera`. A câmera pedida precisa ter entregue um frame completo nos últimos dois segundos. Tente novamente quando ela voltar.
- HTTP 409 também informa agente desconectado ou sessão sem troca habilitada. HTTP 504 informa que o agente passou de cinco segundos sem confirmar. Um agente antigo sem suporte a confirmação também pode produzir 504.

Se a câmera no ar cair ou passar dois segundos sem entregar frames, a primeira reserva pronta da lista assume automaticamente, sem reiniciar o encoder ou inserir quadros pretos na troca. Durante esses dois segundos de detecção de travamento, o programa repete o último frame válido. O áudio configurado segue contínuo; se o microfone fixo desconectar, o programa segue só com imagem até o agente reconectar ou ser reiniciado. Ao iniciar, a fonte inicial tem até 15 segundos para entregar vídeo. Enquanto isso, a primeira reserva pronta aparece no programa, e a fonte inicial assume assim que chegar. Depois desse prazo, a reserva fica no ar. A câmera no ar, inclusive a escolhida por corte manual ou automático, continua a mesma quando o WebSocket cai e reconecta.

Para fontes com `transport=rtmp`, o decoder FFmpeg usa `-probesize 49152 -fpsprobesize 0` na abertura e nas reconexões. A sondagem usa um orçamento de 48 KiB e dispensa a estimativa inicial de FPS, pois o mixer produz quadros no FPS de saída configurado. O FFmpeg mantém seu limite padrão de tempo de análise, o que dá margem para chegar vídeo depois do áudio. O tempo até a primeira imagem também depende da conexão, dos metadados, do próximo quadro-chave e do receptor. Se a publicação enviar muito áudio ou outros dados antes do vídeo, o orçamento de sondagem pode acabar antes dos parâmetros de vídeo. Valide a partida e a recuperação com a câmera, o perfil de transmissão e a rede usados em campo.

O agente tenta reabrir a câmera que falhou após dois segundos de espera. Enquanto ela não volta, o intervalo cresce até dez segundos, e só a primeira falha seguida aparece como WARNING no log. A reserva continua no ar e a câmera recuperada volta à lista de fontes prontas. Para voltar a ela, envie um corte manual. Essa política evita alternar repetidamente entre câmeras durante uma falha intermitente. Se nenhuma fonte estiver pronta, o programa exibe preto e volta a ter imagem assim que houver uma fonte disponível. Se a falha persistir, verifique o cabo, o modo Webcam, a resolução/FPS ou a publicação RTMP.
