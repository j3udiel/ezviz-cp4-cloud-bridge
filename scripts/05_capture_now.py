from __future__ import annotations

import json
from pathlib import Path

import requests

from ezviz_common import (
    OUTPUT_DIR,
    env_optional,
    env_required,
    instantiate_client,
    load_environment,
    login_if_available,
    write_json,
)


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


def main() -> int:
    load_environment()
    serial = env_required("EZVIZ_DEVICE_SERIAL")
    channel = int(env_optional("EZVIZ_DEVICE_CHANNEL", "1"))
    output_name = env_optional("EZVIZ_CAPTURE_OUTPUT", "capture_now")

    client = instantiate_client(
        env_required("EZVIZ_USERNAME"),
        env_required("EZVIZ_PASSWORD"),
        env_optional("EZVIZ_REGION", "eu"),
    )
    login_if_available(client)

    result = client.capture_picture(serial, channel, max_retries=2)
    write_json(OUTPUT_DIR / "capture_picture_now_raw.json", result)

    pic_url = (result.get("captureInfo") or {}).get("picUrl")
    if not pic_url:
        print(json.dumps({"ok": False, "error": "capture_picture returned no captureInfo.picUrl", "raw": result}))
        return 2

    response = requests.get(pic_url, timeout=30)
    ext = image_extension(response.content, response.headers.get("Content-Type"))
    output_path = OUTPUT_DIR / f"{Path(output_name).stem}{ext}"
    output_path.write_bytes(response.content)

    payload = {
        "ok": response.status_code < 400,
        "serial": serial,
        "channel": channel,
        "url": pic_url,
        "status_code": response.status_code,
        "content_type": response.headers.get("Content-Type"),
        "bytes": len(response.content),
        "file": str(output_path),
    }
    write_json(OUTPUT_DIR / "capture_now_download.json", payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
