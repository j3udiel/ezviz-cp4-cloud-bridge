# Docker Bridge

The bridge is a small HTTP service that keeps a local image updated from EZVIZ cloud and exposes it to local tools.

## Endpoints

- `GET /status`: bridge state and last capture details.
- `GET /device_status`: device metadata, battery and last alarm fields.
- `POST /capture`: force a new cloud snapshot and update local images.
- `GET /latest.jpg`: latest image.
- `GET /live.jpg`: live/direct alias updated on every capture.
- `GET /direct.jpg`: same purpose as `/live.jpg`, useful for Home Assistant notifications.
- `GET /video.mjpg`: MJPEG stream for Shinobi/NVR software.
- MJPEG aliases: `/mjpeg`, `/stream.mjpg`, `/mjpeg.cgi`.
- Snapshot alias: `/snapshot.jpg`.

## Configuration

Credentials are loaded from `.env`:

```bash
EZVIZ_USERNAME=
EZVIZ_PASSWORD=
EZVIZ_REGION=eu
EZVIZ_DEVICE_SERIAL=
EZVIZ_DEVICE_CHANNEL=1
```

You can find the serial in the EZVIZ mobile app: open the camera, go to settings/properties/device information, and copy the serial number.

Bridge settings are in `docker-compose.yml`:

```yaml
CAPTURE_INTERVAL_SECONDS: "1200"
CAPTURE_ON_START: "true"
BRIDGE_PORT: "8080"
LATEST_IMAGE_STEM: "cp4_latest"
LIVE_IMAGE_STEMS: "cp4_live,latest"
MJPEG_FRAME_INTERVAL_SECONDS: "0.2"
```

`MJPEG_FRAME_INTERVAL_SECONDS=0.2` repeats the current local JPEG at 5 FPS. It does not call EZVIZ five times per second.

## Run

```bash
docker compose up -d --build
docker compose logs -f
```

Test:

```bash
curl -s http://localhost:8080/status
curl -o latest.jpg http://localhost:8080/latest.jpg
curl -X POST http://localhost:8080/capture
```

## Shinobi

Use:

```text
http://BRIDGE_HOST:8080/video.mjpg
```

Recommended settings:

- Input Type: `MJPEG`
- FPS: `5`
- Disable hardware acceleration for this monitor if you get black frames.
- Avoid stream codec `copy` if Shinobi intermittently shows black frames.
- Use the bridge host IP/name reachable from the Shinobi container or host.

## Home Assistant

Use `POST /capture` for an immediate image and `/direct.jpg` for the resulting image.

```yaml
rest_command:
  ezviz_cp4_capture:
    url: "http://BRIDGE_HOST:8080/capture"
    method: POST
    timeout: 45
```

The current image URL is:

```text
http://BRIDGE_HOST:8080/direct.jpg
```
