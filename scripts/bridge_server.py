from __future__ import annotations

import json
import os
import shutil
import signal
import tempfile
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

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


STATE_LOCK = threading.RLock()
STOP_EVENT = threading.Event()
STATE: dict[str, Any] = {
    "ok": False,
    "last_capture_at": None,
    "last_error_at": None,
    "last_error": None,
    "last_file": None,
    "last_bytes": 0,
    "last_content_type": None,
    "capture_count": 0,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    return int(value)


def env_float(name: str, default: float) -> float:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    return float(value)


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


class EzvizBridge:
    def __init__(self) -> None:
        load_environment()
        self.serial = env_required("EZVIZ_DEVICE_SERIAL")
        self.channel = env_int("EZVIZ_DEVICE_CHANNEL", 1)
        self.interval_seconds = env_int("CAPTURE_INTERVAL_SECONDS", 600)
        self.capture_on_start = env_bool("CAPTURE_ON_START", True)
        self.latest_stem = env_optional("LATEST_IMAGE_STEM", "cp4_latest")
        self.live_stems = [
            stem.strip()
            for stem in env_optional("LIVE_IMAGE_STEMS", "cp4_live,latest").split(",")
            if stem.strip()
        ]
        self.timeout = env_int("EZVIZ_DOWNLOAD_TIMEOUT_SECONDS", 30)
        self.client: Any | None = None

    def _client(self) -> Any:
        if self.client is None:
            token_path = OUTPUT_DIR / "ezviz_token.json"
            token = None
            if token_path.exists():
                try:
                    token = json.loads(token_path.read_text(encoding="utf-8"))
                    print("[bridge] using cached EZVIZ token", flush=True)
                except Exception as exc:
                    print(f"[bridge] ignoring invalid token cache: {type(exc).__name__}: {exc}", flush=True)
            self.client = instantiate_client(
                env_required("EZVIZ_USERNAME"),
                env_required("EZVIZ_PASSWORD"),
                env_optional("EZVIZ_REGION", "eu"),
                token=token,
            )
            if token is None:
                login_if_available(self.client)
                export_token = getattr(self.client, "export_token", None)
                if callable(export_token):
                    write_json(token_path, export_token())
        return self.client

    def capture(self) -> dict[str, Any]:
        try:
            result = self._client().capture_picture(self.serial, self.channel, max_retries=2)
            write_json(OUTPUT_DIR / "bridge_capture_raw.json", result)
            pic_url = (result.get("captureInfo") or {}).get("picUrl")
            if not pic_url:
                raise RuntimeError("capture_picture returned no captureInfo.picUrl")

            response = requests.get(pic_url, timeout=self.timeout)
            if response.status_code >= 400:
                raise RuntimeError(f"image download failed: HTTP {response.status_code}")

            ext = image_extension(response.content, response.headers.get("Content-Type"))
            output_path = OUTPUT_DIR / f"{Path(self.latest_stem).stem}{ext}"
            with tempfile.NamedTemporaryFile(delete=False, dir=OUTPUT_DIR, suffix=ext) as tmp:
                tmp.write(response.content)
                tmp_path = Path(tmp.name)
            tmp_path.replace(output_path)
            output_path.chmod(0o644)

            alias_files = []
            for stem in self.live_stems:
                alias_path = OUTPUT_DIR / f"{Path(stem).stem}{ext}"
                if alias_path == output_path:
                    continue
                shutil.copyfile(output_path, alias_path)
                alias_path.chmod(0o644)
                alias_files.append(str(alias_path))

            payload = {
                "ok": True,
                "serial": self.serial,
                "channel": self.channel,
                "url": pic_url,
                "status_code": response.status_code,
                "content_type": response.headers.get("Content-Type"),
                "bytes": len(response.content),
                "file": str(output_path),
                "alias_files": alias_files,
                "captured_at": now_iso(),
            }
            write_json(OUTPUT_DIR / "bridge_status.json", payload)
            with STATE_LOCK:
                STATE.update(
                    {
                        "ok": True,
                        "last_capture_at": payload["captured_at"],
                        "last_error": None,
                        "last_file": str(output_path),
                        "last_bytes": payload["bytes"],
                        "last_content_type": payload["content_type"],
                        "capture_count": int(STATE.get("capture_count") or 0) + 1,
                    }
                )
            return payload
        except Exception as exc:
            self.client = None
            payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "failed_at": now_iso()}
            write_json(OUTPUT_DIR / "bridge_error.json", payload)
            with STATE_LOCK:
                STATE.update({"ok": False, "last_error_at": payload["failed_at"], "last_error": payload["error"]})
            return payload

    def device_status(self) -> dict[str, Any]:
        try:
            method, _raw, devices = get_devices(self._client())
            device = next((item for item in devices if device_serial(item) == self.serial), None)
            if device is None:
                return {
                    "ok": False,
                    "serial": self.serial,
                    "error": "device not found",
                    "available_serials": [device_serial(item) for item in devices],
                }

            battery = first_present(device, ["battery", "batteryLevel", "battery_level", "powerRemaining", "power"])
            if battery is None:
                battery = get_nested(device, ["STATUS", "optionals", "powerRemaining"])
            if battery is None:
                battery = get_nested(device, ["optionals", "powerRemaining"])

            payload = {
                "ok": True,
                "method": method,
                "serial": self.serial,
                "name": first_present(device, ["name", "deviceName", "cameraName", "displayName"]),
                "battery": battery,
                "online": first_present(device, ["online", "OnlineStatus"]),
                "last_alarm_time": first_present(device, ["last_alarm_time", "lastAlarmTime", "alarmTime"]),
                "last_alarm_type_name": first_present(device, ["last_alarm_type_name", "lastAlarmTypeName", "alarmTypeName"]),
                "last_alarm_type_code": first_present(device, ["last_alarm_type_code", "lastAlarmTypeCode", "alarmType"]),
                "last_alarm_pic": first_present(device, ["last_alarm_pic", "lastAlarmPic", "alarmPic", "picUrl"]),
                "updated_at": now_iso(),
            }
            payload["has_alarm_picture"] = bool(payload["last_alarm_pic"])
            payload["event_id"] = str(payload["last_alarm_time"] or "")
            write_json(OUTPUT_DIR / "bridge_device_status.json", payload)
            return payload
        except Exception as exc:
            self.client = None
            payload = {"ok": False, "serial": self.serial, "error": f"{type(exc).__name__}: {exc}", "failed_at": now_iso()}
            write_json(OUTPUT_DIR / "bridge_device_status_error.json", payload)
            return payload

    def poll_forever(self) -> None:
        if self.capture_on_start:
            print("[bridge] initial capture", flush=True)
            print(json.dumps(self.capture(), ensure_ascii=False), flush=True)
        while not STOP_EVENT.wait(self.interval_seconds):
            print("[bridge] periodic capture", flush=True)
            print(json.dumps(self.capture(), ensure_ascii=False), flush=True)

    def status(self) -> dict[str, Any]:
        with STATE_LOCK:
            state = dict(STATE)
        return {
            **state,
            "serial": self.serial,
            "channel": self.channel,
            "interval_seconds": self.interval_seconds,
            "latest_url": "/latest.jpg",
            "mjpeg_url": "/mjpeg",
        }


BRIDGE = EzvizBridge()


def first_present(data: dict[str, Any], names: list[str]) -> Any:
    for name in names:
        if name in data and data[name] not in (None, ""):
            return data[name]
    return None


def get_nested(data: dict[str, Any], path: list[str]) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "EzvizCp4Bridge/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[http] {self.address_string()} {fmt % args}", flush=True)

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _latest_path(self) -> Path | None:
        with STATE_LOCK:
            last_file = STATE.get("last_file")
        if not last_file:
            candidates = sorted(OUTPUT_DIR.glob(f"{Path(BRIDGE.latest_stem).stem}.*"), key=lambda p: p.stat().st_mtime, reverse=True)
            return candidates[0] if candidates else None
        path = Path(str(last_file))
        return path if path.exists() else None

    def _image_path_by_stem(self, stem: str) -> Path | None:
        candidates = sorted(OUTPUT_DIR.glob(f"{Path(stem).stem}.*"), key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0] if candidates else None

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in {"/", "/health", "/status"}:
            self._send_json(BRIDGE.status())
            return
        if path in {"/device_status", "/event_status", "/device"}:
            self._send_json(BRIDGE.device_status())
            return
        if path in {"/latest.jpg", "/latest.jpeg", "/latest.png", "/latest", "/snapshot.jpg"}:
            self._serve_image(self._latest_path())
            return
        if path in {"/live.jpg", "/direct.jpg", "/live", "/direct"}:
            self._serve_image(self._image_path_by_stem("cp4_live") or self._latest_path())
            return
        if path in {"/mjpeg", "/stream.mjpg", "/video.mjpg", "/mjpeg.cgi"}:
            self._serve_mjpeg()
            return
        self._send_json({"ok": False, "error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_HEAD(self) -> None:
        path = urlparse(self.path).path
        if path in {"/", "/health", "/status"}:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            return
        if path in {"/latest.jpg", "/latest.jpeg", "/latest.png", "/latest", "/snapshot.jpg", "/live.jpg", "/direct.jpg", "/live", "/direct"}:
            image_path = self._image_path_by_stem("cp4_live") if path in {"/live.jpg", "/direct.jpg", "/live", "/direct"} else self._latest_path()
            if image_path is None:
                self.send_response(HTTPStatus.NOT_FOUND)
                self.end_headers()
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path in {"/mjpeg", "/stream.mjpg", "/video.mjpg", "/mjpeg.cgi"}:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=ezvizcp4")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        self.send_response(HTTPStatus.NOT_FOUND)
        self.end_headers()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/capture":
            self._send_json(BRIDGE.capture(), HTTPStatus.OK)
            return
        self._send_json({"ok": False, "error": "not found"}, HTTPStatus.NOT_FOUND)

    def _serve_image(self, image_path: Path | None) -> None:
        if image_path is None:
            self._send_json({"ok": False, "error": "no capture available yet"}, HTTPStatus.NOT_FOUND)
            return
        content = image_path.read_bytes()
        content_type = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Pragma", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(content)

    def _serve_mjpeg(self) -> None:
        frame_interval = env_float("MJPEG_FRAME_INTERVAL_SECONDS", 1.0)
        boundary = "ezvizcp4"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={boundary}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Pragma", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        while not STOP_EVENT.is_set():
            latest = self._latest_path()
            if latest is None:
                time.sleep(frame_interval)
                continue
            content = latest.read_bytes()
            content_type = "image/png" if latest.suffix.lower() == ".png" else "image/jpeg"
            try:
                self.wfile.write(f"--{boundary}\r\n".encode("ascii"))
                self.wfile.write(f"Content-Type: {content_type}\r\n".encode("ascii"))
                self.wfile.write(f"Content-Length: {len(content)}\r\n\r\n".encode("ascii"))
                self.wfile.write(content)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
            time.sleep(frame_interval)


def handle_signal(signum: int, _frame: Any) -> None:
    print(f"[bridge] signal {signum}, stopping", flush=True)
    STOP_EVENT.set()


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    host = env_optional("BRIDGE_HOST", "0.0.0.0")
    port = env_int("BRIDGE_PORT", 8080)
    poller = threading.Thread(target=BRIDGE.poll_forever, daemon=True)
    poller.start()
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"[bridge] listening on http://{host}:{port}", flush=True)
    while not STOP_EVENT.is_set():
        server.handle_request()
    server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
