from __future__ import annotations

from ezviz_common import (
    DEFAULT_SERIAL,
    OUTPUT_DIR,
    device_serial,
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
    target_serial = env_required("EZVIZ_DEVICE_SERIAL")

    print(
        f"[config] target_serial={target_serial} username={username} "
        f"region={region} host={normalize_region(region)} password=***REDACTED***"
    )
    client = instantiate_client(username, password, region)
    login_if_available(client)

    method, raw, devices = get_devices(client)
    write_json(OUTPUT_DIR / "devices_raw.json", {"method": method, "raw": raw, "devices": devices})

    target = None
    for device in devices:
        if device_serial(device) == target_serial:
            target = device
            break

    if target is None:
        serials = [device_serial(device) for device in devices]
        print(f"Device {target_serial} not found.")
        print(f"Available serials: {serials}")
        return 2

    output_path = OUTPUT_DIR / f"device_{target_serial}_raw.json"
    write_json(output_path, target)

    summary = summarize_device(target)
    print(f"Saved full device dump to {output_path.relative_to(OUTPUT_DIR.parent)}")
    print("Summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
