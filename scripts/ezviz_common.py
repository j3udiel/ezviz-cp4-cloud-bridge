from __future__ import annotations

import importlib
import inspect
import json
import os
import sys
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - handled by check script
    load_dotenv = None


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_SERIAL = ""


def log(message: str) -> None:
    print(message, file=sys.stderr)


def load_environment() -> None:
    if load_dotenv is not None:
        load_dotenv(PROJECT_ROOT / ".env")


def env_required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def env_optional(name: str, default: str) -> str:
    return os.getenv(name, default).strip() or default


def normalize_region(region: str) -> str:
    aliases = {
        "eu": "apiieu.ezvizlife.com",
        "europe": "apiieu.ezvizlife.com",
        "us": "apiius.ezvizlife.com",
        "usa": "apiius.ezvizlife.com",
    }
    return aliases.get(region.strip().lower(), region.strip())


def ensure_output_dir() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            key_l = str(key).lower()
            if any(secret in key_l for secret in ("password", "passwd", "token", "session", "secret")):
                redacted[key] = "***REDACTED***"
            else:
                redacted[key] = redact(item)
        return redacted
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def to_jsonable(value: Any, depth: int = 0) -> Any:
    if depth > 8:
        return repr(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): to_jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v, depth + 1) for v in value]
    if hasattr(value, "dict") and callable(value.dict):
        try:
            return to_jsonable(value.dict(), depth + 1)
        except Exception:
            pass
    if hasattr(value, "model_dump") and callable(value.model_dump):
        try:
            return to_jsonable(value.model_dump(), depth + 1)
        except Exception:
            pass
    if hasattr(value, "__dict__"):
        try:
            return to_jsonable(vars(value), depth + 1)
        except Exception:
            pass
    return repr(value)


def write_json(path: Path, data: Any) -> None:
    ensure_output_dir()
    path.write_text(json.dumps(redact(to_jsonable(data)), indent=2, ensure_ascii=False), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def find_candidate_classes() -> list[type]:
    candidates: list[type] = []
    module_names = [
        "pyezvizapi",
        "pyezvizapi.client",
        "pyezvizapi.api",
        "pyezviz",
        "pyezviz.client",
        "pyEzviz",
        "pyEzviz.client",
    ]
    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        for _, obj in inspect.getmembers(module, inspect.isclass):
            name = obj.__name__.lower()
            if issubclass(obj, Exception):
                continue
            if "client" in name or name in {"ezvizcamera", "pyezviz"}:
                if obj not in candidates:
                    candidates.append(obj)
    return sorted(candidates, key=lambda cls: 0 if cls.__name__.lower() == "ezvizclient" else 1)


def instantiate_client(username: str, password: str, region: str, token: Any | None = None) -> Any:
    errors: list[str] = []
    normalized_region = normalize_region(region)
    for cls in find_candidate_classes():
        attempts = [
            {"account": username, "password": password, "url": normalized_region, "token": token},
            {"account": username, "password": password, "url": normalized_region},
            {"username": username, "password": password, "region": normalized_region},
            {"username": username, "password": password},
            {"account": username, "password": password, "region": normalized_region},
            {"account": username, "password": password},
            {"user": username, "password": password, "region": normalized_region},
            {"user": username, "password": password},
            (username, password, normalized_region),
            (username, password),
        ]
        for args in attempts:
            try:
                if isinstance(args, dict):
                    log(f"[client] Trying {cls.__module__}.{cls.__name__}(kwargs: {', '.join(args.keys())})")
                    return cls(**args)
                log(f"[client] Trying {cls.__module__}.{cls.__name__}(positional args: {len(args)})")
                return cls(*args)
            except TypeError as exc:
                errors.append(f"{cls.__module__}.{cls.__name__}: {exc}")
            except Exception as exc:
                errors.append(f"{cls.__module__}.{cls.__name__}: {type(exc).__name__}: {exc}")
    raise RuntimeError("Could not instantiate an EZVIZ client. Tried candidate classes:\n" + "\n".join(errors[-20:]))


def call_first_available(obj: Any, method_names: list[str], *args: Any, **kwargs: Any) -> tuple[str, Any]:
    last_errors: list[str] = []
    for name in method_names:
        method = getattr(obj, name, None)
        if method is None or not callable(method):
            continue
        try:
            log(f"[call] {type(obj).__name__}.{name}()")
            return name, method(*args, **kwargs)
        except TypeError as exc:
            last_errors.append(f"{name}: {exc}")
        except Exception as exc:
            last_errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise RuntimeError("No available method succeeded:\n" + "\n".join(last_errors))


def login_if_available(client: Any) -> None:
    mfa_code = os.getenv("EZVIZ_MFA_CODE", "").strip()
    for name in ["login", "connect", "authenticate", "load_session"]:
        method = getattr(client, name, None)
        if callable(method):
            try:
                if mfa_code and name == "login":
                    log(f"[auth] Calling {type(client).__name__}.{name}(sms_code=***REDACTED***)")
                    method(mfa_code)
                else:
                    log(f"[auth] Calling {type(client).__name__}.{name}()")
                    method()
                return
            except TypeError:
                continue
            except Exception as exc:
                raise RuntimeError(f"Login failed in {name}(): {type(exc).__name__}: {exc}") from exc
    log("[auth] No explicit login method found; assuming the client authenticates lazily.")


def extract_devices(raw: Any) -> list[Any]:
    data = to_jsonable(raw)
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    serial_mapped_devices = []
    for key, value in data.items():
        if isinstance(value, dict) and (
            str(key).startswith(("K", "C", "D", "E", "F"))
            or any(device_key in {str(k).lower() for k in value.keys()} for device_key in ("serial", "deviceserial"))
        ):
            device = dict(value)
            device.setdefault("serial", str(key))
            serial_mapped_devices.append(device)
    if serial_mapped_devices:
        return serial_mapped_devices
    for key in ["devices", "deviceInfos", "device_infos", "items", "data"]:
        value = data.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            nested = extract_devices(value)
            if nested:
                return nested
    return []


def get_devices(client: Any) -> tuple[str, Any, list[Any]]:
    method, raw = call_first_available(
        client,
        [
            "load_devices",
            "get_device_infos",
            "get_devices_status",
            "get_page_list",
            "load_cameras",
            "get_cameras",
            "get_devices",
            "devices",
            "list_devices",
            "device_infos",
        ],
    )
    return method, raw, extract_devices(raw)


def get_field(obj: Any, names: list[str]) -> Any:
    if not isinstance(obj, dict):
        return None
    lower_map = {str(k).lower(): v for k, v in obj.items()}
    for name in names:
        value = lower_map.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def device_serial(device: Any) -> str | None:
    return get_field(
        device,
        ["serial", "deviceSerial", "device_serial", "serialNo", "deviceSerialNo", "cameraNo", "cameraSerial"],
    )


def summarize_device(device: Any) -> dict[str, Any]:
    return {
        "serial": device_serial(device),
        "name": get_field(device, ["name", "deviceName", "cameraName", "displayName"]),
        "model": get_field(device, ["model", "deviceType", "deviceModel", "productModel"]),
        "status": get_field(device, ["status", "online", "deviceStatus", "connectionStatus"]),
        "battery": get_field(device, ["battery", "batteryLevel", "battery_level", "power", "electricity"]),
    }
