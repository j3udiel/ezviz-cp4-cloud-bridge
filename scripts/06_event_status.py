from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests

from ezviz_common import (
    OUTPUT_DIR,
    device_serial,
    env_optional,
    env_required,
    get_devices,
    instantiate_client,
    load_environment,
    login_if_available,
    write_json,
)


def get_nested(data: dict[str, Any], path: list[str]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def first_present(data: dict[str, Any], names: list[str]) -> Any:
    for name in names:
        if name in data and data[name] not in (None, ""):
            return data[name]
    return None


def image_extension(content: bytes, content_type: str | None) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if content_type and "jpeg" in content_type.lower():
        return ".jpg"
    if content_type and "png" in content_type.lower():
        return ".png"
    return ".bin"


def maybe_download(url: str, event_id: str) -> dict[str, Any]:
    safe_id = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in event_id)[:80] or "latest"
    response = requests.get(url, timeout=30)
    ext = image_extension(response.content, response.headers.get("Content-Type"))
    output_path = OUTPUT_DIR / f"latest_alarm_{safe_id}{ext}"
    output_path.write_bytes(response.content)
    return {
        "status_code": response.status_code,
        "content_type": response.headers.get("Content-Type"),
        "bytes": len(response.content),
        "file": str(output_path),
    }


def main() -> int:
    load_environment()
    serial = env_required("EZVIZ_DEVICE_SERIAL")
    download = env_optional("EZVIZ_EVENT_DOWNLOAD", "0").lower() in {"1", "true", "yes", "on"}

    client = instantiate_client(
        env_required("EZVIZ_USERNAME"),
        env_required("EZVIZ_PASSWORD"),
        env_optional("EZVIZ_REGION", "eu"),
    )
    login_if_available(client)

    method, raw, devices = get_devices(client)
    device = next((item for item in devices if device_serial(item) == serial), None)
    if device is None:
        payload = {"ok": False, "serial": serial, "error": "device not found", "available_serials": [device_serial(d) for d in devices]}
        print(json.dumps(payload, ensure_ascii=False))
        return 2

    last_alarm_time = first_present(device, ["last_alarm_time", "lastAlarmTime", "alarmTime"])
    last_alarm_pic = first_present(device, ["last_alarm_pic", "lastAlarmPic", "alarmPic", "picUrl"])
    last_alarm_type = first_present(device, ["last_alarm_type_name", "lastAlarmTypeName", "alarmTypeName"])
    last_alarm_code = first_present(device, ["last_alarm_type_code", "lastAlarmTypeCode", "alarmType"])
    battery = first_present(device, ["battery", "batteryLevel", "powerRemaining"])
    if battery is None:
        battery = get_nested(device, ["STATUS", "optionals", "powerRemaining"]) or get_nested(device, ["optionals", "powerRemaining"])

    event_id = str(last_alarm_time or "unknown")
    payload: dict[str, Any] = {
        "ok": True,
        "method": method,
        "serial": serial,
        "name": first_present(device, ["name", "deviceName", "cameraName"]),
        "battery": battery,
        "last_alarm_time": last_alarm_time,
        "last_alarm_type_name": last_alarm_type,
        "last_alarm_type_code": last_alarm_code,
        "last_alarm_pic": last_alarm_pic,
        "event_id": event_id,
        "has_alarm_picture": bool(last_alarm_pic),
    }

    if download and last_alarm_pic:
        payload["download"] = maybe_download(str(last_alarm_pic), event_id)

    write_json(OUTPUT_DIR / "event_status.json", payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
