from __future__ import annotations

import mimetypes
import re
from pathlib import Path
from typing import Any

import requests

from ezviz_common import OUTPUT_DIR, load_environment, read_json, write_json


URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)


def collect_urls(value: Any) -> list[dict[str, str]]:
    urls: list[dict[str, str]] = []
    if isinstance(value, list):
        for item in value:
            path = str(item.get("path", "")) if isinstance(item, dict) else ""
            candidate = item.get("value") if isinstance(item, dict) else item
            if isinstance(candidate, str):
                for url in URL_RE.findall(candidate):
                    urls.append({"path": path, "url": url})
            if isinstance(item, dict):
                for url in item.get("urls", []) or []:
                    urls.append({"path": path, "url": url})
    return urls


def extension_for(content_type: str, content: bytes, fallback: str) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    content_type = content_type.split(";", 1)[0].strip().lower()
    if content_type in ("image/jpeg", "image/jpg"):
        return ".jpg"
    if content_type == "image/png":
        return ".png"
    guessed = mimetypes.guess_extension(content_type)
    return guessed or fallback


def main() -> int:
    load_environment()
    input_path = OUTPUT_DIR / "image_fields_found.json"
    if not input_path.exists():
        print(f"Missing {input_path}. Run scripts/03_find_image_fields.py first.")
        return 2

    hits = read_json(input_path)
    urls = collect_urls(hits)
    unique_urls = []
    seen = set()
    for item in urls:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique_urls.append(item)

    print(f"Found {len(unique_urls)} unique URL(s) to try.")
    errors: list[dict[str, Any]] = []
    downloads: list[dict[str, Any]] = []

    for idx, item in enumerate(unique_urls, start=1):
        url = item["url"]
        print(f"[download] {idx:03d} path={item['path']} url={url}")
        try:
            response = requests.get(url, timeout=30)
            content_type = response.headers.get("Content-Type", "application/octet-stream")
            status = response.status_code
            if status >= 400:
                error_path = OUTPUT_DIR / f"download_{idx:03d}_error_response.bin"
                error_path.write_bytes(response.content)
                errors.append(
                    {
                        "index": idx,
                        "path": item["path"],
                        "url": url,
                        "status_code": status,
                        "content_type": content_type,
                        "saved_response": str(error_path.relative_to(OUTPUT_DIR.parent)),
                    }
                )
                print(f"  failed: HTTP {status}; response saved to {error_path.name}")
                continue

            ext = extension_for(content_type, response.content, ".bin")
            output_path = OUTPUT_DIR / f"download_{idx:03d}{ext}"
            output_path.write_bytes(response.content)
            record = {
                "index": idx,
                "path": item["path"],
                "url": url,
                "status_code": status,
                "content_type": content_type,
                "bytes": len(response.content),
                "file": str(output_path.relative_to(OUTPUT_DIR.parent)),
            }
            downloads.append(record)
            if ext in (".jpg", ".png"):
                print(f"  saved image: {output_path.name} ({content_type}, {len(response.content)} bytes)")
            else:
                print(f"  saved raw response: {output_path.name} ({content_type}, {len(response.content)} bytes)")
        except Exception as exc:
            errors.append({"index": idx, "path": item["path"], "url": url, "error": f"{type(exc).__name__}: {exc}"})
            print(f"  failed: {type(exc).__name__}: {exc}")

    write_json(OUTPUT_DIR / "downloads.json", downloads)
    write_json(OUTPUT_DIR / "download_errors.json", errors)
    print("Saved download logs to output/downloads.json and output/download_errors.json")
    return 0 if downloads or not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
