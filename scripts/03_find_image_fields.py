from __future__ import annotations

import re
from typing import Any

from ezviz_common import OUTPUT_DIR, env_required, load_environment, read_json, write_json


KEYWORDS = ["alarm", "pic", "picture", "image", "snapshot", "url", "cloud", "media", "file"]
URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)


def path_join(base: str, part: str) -> str:
    if not base:
        return part
    if part.startswith("["):
        return f"{base}{part}"
    return f"{base}.{part}"


def search(value: Any, path: str = "") -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            next_path = path_join(path, str(key))
            key_match = any(keyword in str(key).lower() for keyword in KEYWORDS)
            if key_match:
                hits.append({"path": next_path, "match": "key", "key": str(key), "value": item})
            hits.extend(search(item, next_path))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            hits.extend(search(item, path_join(path, f"[{idx}]")))
    elif isinstance(value, str):
        value_l = value.lower()
        value_match = any(keyword in value_l for keyword in KEYWORDS)
        urls = URL_RE.findall(value)
        if value_match or urls:
            hits.append({"path": path, "match": "value", "value": value, "urls": urls})
    return hits


def main() -> int:
    load_environment()
    target_serial = env_required("EZVIZ_DEVICE_SERIAL")
    input_path = OUTPUT_DIR / f"device_{target_serial}_raw.json"
    if not input_path.exists():
        print(f"Missing {input_path}. Run scripts/02_dump_device.py first.")
        return 2

    device = read_json(input_path)
    hits = search(device)
    output_path = OUTPUT_DIR / "image_fields_found.json"
    write_json(output_path, hits)

    print(f"Found {len(hits)} image/alarm/media/cloud/url-related field(s).")
    print(f"Saved results to {output_path.relative_to(OUTPUT_DIR.parent)}")
    for hit in hits:
        value = hit.get("value")
        if isinstance(value, (dict, list)):
            preview = f"<{type(value).__name__}>"
        else:
            preview = str(value)[:180]
        print(f"- {hit['path']} [{hit['match']}]: {preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
