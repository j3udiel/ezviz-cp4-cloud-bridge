# EZVIZ CP4 Cloud Bridge

Unofficial Python/Docker bridge for EZVIZ CP4 peephole cameras and similar EZVIZ cloud devices.

It is useful when:

- RTSP is not available.
- EZVIZ Open Platform registration/API keys are not available.
- You want a local HTTP snapshot/MJPEG endpoint for Shinobi.
- You want Home Assistant to trigger an immediate cloud snapshot.

This project uses the normal EZVIZ cloud account path through `pyezvizapi`. It does not hardcode credentials and does not require EZVIZ Open Platform credentials.

## Features

- Login with EZVIZ username/password from environment variables.
- List EZVIZ devices and dump raw metadata for inspection.
- Locate image/event fields such as `last_alarm_pic`.
- Download event images when URLs are exposed.
- Capture a live still image with `capture_picture`.
- Docker bridge with:
  - `GET /latest.jpg`
  - `GET /live.jpg`
  - `GET /direct.jpg`
  - `GET /video.mjpg`
  - `GET /mjpeg`
  - `POST /capture`
  - `GET /status`
  - `GET /device_status`
- Token cache in `output/ezviz_token.json` to reduce repeated logins.

## Requirements

- Python 3.11+
- Docker, if using the bridge service
- EZVIZ cloud account with access to the device
- Device serial in `EZVIZ_DEVICE_SERIAL`

## Finding The Device Serial

Open the EZVIZ mobile app, select the camera/peephole, open its settings/properties page, and copy the device serial shown in the device information section. Use that value as `EZVIZ_DEVICE_SERIAL`.

## Quick Start

```bash
git clone https://github.com/YOUR_USER/ezviz-cp4-cloud-bridge.git
cd ezviz-cp4-cloud-bridge
cp .env.example .env
```

Edit `.env`:

```bash
EZVIZ_USERNAME=your_ezviz_account
EZVIZ_PASSWORD=your_ezviz_password
EZVIZ_REGION=eu
EZVIZ_DEVICE_SERIAL=your_device_serial
EZVIZ_DEVICE_CHANNEL=1
EZVIZ_MFA_CODE=
```

Then run the Docker bridge:

```bash
docker compose up -d --build
```

Check status:

```bash
curl http://localhost:8080/status
curl -o latest.jpg http://localhost:8080/latest.jpg
```

Force a live capture:

```bash
curl -X POST http://localhost:8080/capture
```

## Python Scripts

For investigation without Docker:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/00_check_imports.py
python scripts/01_list_devices.py
python scripts/02_dump_device.py
python scripts/03_find_image_fields.py
python scripts/04_download_alarm_picture.py
python scripts/05_capture_now.py
python scripts/06_event_status.py
```

Script summary:

- `00_check_imports.py`: inspect installed EZVIZ Python modules/classes.
- `01_list_devices.py`: login and list account devices.
- `02_dump_device.py`: dump selected device metadata.
- `03_find_image_fields.py`: recursively search image/event/cloud/media fields.
- `04_download_alarm_picture.py`: download URLs found by the previous script.
- `05_capture_now.py`: call `capture_picture` and save a current still image.
- `06_event_status.py`: print JSON with last event, event image URL and battery if available.

## Docker Bridge

Default `docker-compose.yml` settings:

```yaml
CAPTURE_INTERVAL_SECONDS: "1200"
CAPTURE_ON_START: "true"
BRIDGE_PORT: "8080"
LATEST_IMAGE_STEM: "cp4_latest"
LIVE_IMAGE_STEMS: "cp4_live,latest"
MJPEG_FRAME_INTERVAL_SECONDS: "0.2"
```

`CAPTURE_INTERVAL_SECONDS=1200` means one EZVIZ cloud capture every 20 minutes. The MJPEG endpoint repeats the last local JPEG at 5 FPS without calling EZVIZ again.

Endpoints:

- `GET /status`: bridge health and last capture info.
- `GET /device_status`: device metadata, battery and last alarm info.
- `POST /capture`: force immediate EZVIZ cloud snapshot.
- `GET /latest.jpg`: latest captured image.
- `GET /live.jpg` and `GET /direct.jpg`: aliases updated on every capture.
- `GET /video.mjpg`, `/mjpeg`, `/stream.mjpg`, `/video.mjpg`, `/mjpeg.cgi`: MJPEG stream for NVR software.

## Shinobi

Use the bridge MJPEG endpoint:

```text
http://BRIDGE_HOST:8080/video.mjpg
```

Recommended monitor settings:

- Input Type: `MJPEG`
- URL: `http://BRIDGE_HOST:8080/video.mjpg`
- FPS: `5`
- Width/Height: match your device output, often `1728x1080` for CP4 snapshots.
- Disable hardware acceleration for this monitor if the stream appears black.
- Avoid `copy` as the stream video codec if Shinobi intermittently shows black frames.

If Shinobi runs in Docker, do not use `localhost` unless the bridge runs inside the same container. Use the host LAN IP, Docker service name on a shared network, or another reachable hostname.

## Home Assistant

Immediate capture:

```yaml
rest_command:
  ezviz_cp4_capture:
    url: "http://BRIDGE_HOST:8080/capture"
    method: POST
    timeout: 45
```

Battery and last event sensors:

```yaml
rest:
  - resource: "http://BRIDGE_HOST:8080/device_status"
    scan_interval: 300
    sensor:
      - name: "EZVIZ CP4 Battery"
        unique_id: ezviz_cp4_battery
        value_template: "{{ value_json.battery }}"
        unit_of_measurement: "%"
        device_class: battery
        state_class: measurement

      - name: "EZVIZ CP4 Last Event"
        unique_id: ezviz_cp4_last_event
        value_template: "{{ value_json.event_id }}"
        json_attributes:
          - ok
          - serial
          - name
          - last_alarm_time
          - last_alarm_type_name
          - last_alarm_type_code
          - last_alarm_pic
          - has_alarm_picture
```

Download the latest image into Home Assistant `/config/www`:

```yaml
shell_command:
  ezviz_cp4_download_latest: 'curl -s -o /config/www/ezviz_cp4_direct.jpg http://BRIDGE_HOST:8080/direct.jpg'
```

Example automation:

```yaml
automation:
  - alias: "Capture EZVIZ CP4 on trigger"
    mode: single
    trigger:
      - platform: state
        entity_id: binary_sensor.example
        to: "on"
    action:
      - service: rest_command.ezviz_cp4_capture
      - delay: "00:00:03"
      - service: shell_command.ezviz_cp4_download_latest
```

## Telegram From Home Assistant

If Telegram can fetch your bridge URL directly:

```yaml
action:
  - service: rest_command.ezviz_cp4_capture
  - delay: "00:00:03"
  - service: notify.telegram
    data:
      message: "EZVIZ CP4 capture"
      data:
        photo:
          - url: "http://BRIDGE_HOST:8080/direct.jpg"
            caption: "EZVIZ CP4"
```

If Telegram cannot access your LAN, download the file first:

```yaml
action:
  - service: rest_command.ezviz_cp4_capture
  - delay: "00:00:03"
  - service: shell_command.ezviz_cp4_download_latest
  - service: notify.telegram
    data:
      message: "EZVIZ CP4 capture"
      data:
        photo:
          - file: "/config/www/ezviz_cp4_direct.jpg"
            caption: "EZVIZ CP4"
```

## EZVIZ Session Limits

EZVIZ may reject logins with an error similar to:

```text
code 1069: terminal limit reached
```

This means the account has too many active login terminals/sessions. Clean old sessions from the EZVIZ app or web account security page.

To reduce future issues:

- Run only one bridge instance.
- Do not run local scripts and Docker bridge repeatedly at the same time.
- Keep `output/ezviz_token.json`; it allows token reuse after a successful login.
- Avoid very short capture intervals.

## Security

- Never commit `.env`.
- Never commit `output/`.
- `output/ezviz_token.json` is sensitive and must stay private.
- The bridge has no authentication; expose it only on a trusted LAN/VPN or put it behind a reverse proxy with auth.
- This uses unofficial/private EZVIZ cloud behavior and can break if EZVIZ changes their API.

## License

MIT. See `LICENSE`.
