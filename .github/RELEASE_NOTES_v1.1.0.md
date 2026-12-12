# RatoNet v1.1.0

Camera capture for DJI Osmo and multi-camera setups on the field agent.

## Highlights

- **Several cameras at once.** DJI Osmo over USB (UVC), DJI Mimo over RTMP and ordinary
  webcams are opened in parallel. One program goes out over the same SRT or SRTLA link.
- **Cuts without black frames.** `POST /api/me/camera` asks the agent to cut and waits for
  its confirmation. A camera without a frame in the last 2 s is refused, and the current
  one stays on air.
- **Automatic backup.** If the camera on air stops delivering frames for 2 s, the first
  ready camera in the list takes over without restarting the encoder.
- **Same rules as the rest of the API.** The camera route takes
  `Authorization: Bearer <api_key>` and works only for accounts confirmed by an admin,
  the same rule that gates video.

## Configure

In the agent's `.env`, list the cameras in backup priority order:

```dotenv
FIELD_CAMERA_SOURCES=[{"id":"frente","device":"/dev/video0","model":"action4","transport":"uvc"},{"id":"lateral","device":"rtmp://127.0.0.1:1935/live/dji","model":"pocket3","transport":"rtmp"}]
FIELD_ACTIVE_CAMERA=frente
FIELD_VIDEO_RESOLUTION=1280x720
FIELD_VIDEO_FPS=30
FIELD_AUDIO_DEVICE=silence
```

Start with `python -m ratonet.field.main --video`, then cut:

```bash
curl -sS -X POST "${RATONET_URL}/api/me/camera" \
  -H "Authorization: Bearer $FIELD_API_KEY" \
  -H 'Content-Type: application/json' -d '{"camera_id":"lateral"}'
```

An empty `FIELD_CAMERA_SOURCES=[]` keeps the single-camera mode with `FIELD_VIDEO_DEVICE`.
Update the agent and the server together: an older agent does not answer the cut, and
the request ends in 504.

## Not validated with real DJI hardware

The tests use synthetic FFmpeg sources. The DJI compatibility matrix comes from DJI's
documentation, not from tests with physical cameras. Before going live, check start-up,
cuts and recovery with your cameras, firmware, cables, RTMP server and network.

Full guide (in Portuguese), with the compatibility matrix and the response codes:
[hardware-streamer/README.md](https://github.com/Captando/RatoNet/blob/v1.1.0/hardware-streamer/README.md#captura-dji-osmo-e-troca-de-câmera).

## Full changelog

See [CHANGELOG.md](https://github.com/Captando/RatoNet/blob/v1.1.0/CHANGELOG.md).
