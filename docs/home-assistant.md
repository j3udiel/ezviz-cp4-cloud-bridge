# Home Assistant

This project can be integrated with Home Assistant using REST commands and REST sensors.

Replace `BRIDGE_HOST` with the host/IP running the Docker bridge.

## Immediate Capture

```yaml
rest_command:
  ezviz_cp4_capture:
    url: "http://BRIDGE_HOST:8080/capture"
    method: POST
    timeout: 45
```

Call this service from automations:

```yaml
action:
  - service: rest_command.ezviz_cp4_capture
```

## Sensors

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

## Download Image Into Home Assistant

If your notification provider cannot fetch the bridge URL directly, download the image to `/config/www`.

```yaml
shell_command:
  ezviz_cp4_download_latest: 'curl -s -o /config/www/ezviz_cp4_direct.jpg http://BRIDGE_HOST:8080/direct.jpg'
```

Then send `/config/www/ezviz_cp4_direct.jpg` as a local file.

## Example Automation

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

## Telegram Example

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
