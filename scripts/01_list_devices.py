from __future__ import annotations

from ezviz_common import (
    OUTPUT_DIR,
    env_optional,
    env_required,
    get_devices,
    instantiate_client,
    load_environment,
    login_if_available,
    normalize_region,
    summarize_device,
    write_json,
)


def main() -> int:
    load_environment()
    username = env_required("EZVIZ_USERNAME")
    password = env_required("EZVIZ_PASSWORD")
    region = env_optional("EZVIZ_REGION", "eu")

    print(f"[config] username={username} region={region} host={normalize_region(region)} password=***REDACTED***")
    client = instantiate_client(username, password, region)
    login_if_available(client)

    method, raw, devices = get_devices(client)
    write_json(OUTPUT_DIR / "devices_raw.json", {"method": method, "raw": raw, "devices": devices})

    print(f"\nFound {len(devices)} device(s). Raw data saved to output/devices_raw.json")
    for idx, device in enumerate(devices, start=1):
        summary = summarize_device(device)
        print(
            f"{idx:02d}. serial={summary['serial']} "
            f"name={summary['name']} model={summary['model']} "
            f"status={summary['status']} battery={summary['battery']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
