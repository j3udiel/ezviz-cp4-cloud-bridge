from __future__ import annotations

import importlib
import inspect


MODULES = [
    "pyezvizapi",
    "pyezvizapi.client",
    "pyezvizapi.api",
    "pyezviz",
    "pyezviz.client",
    "pyEzviz",
    "pyEzviz.client",
]


def main() -> int:
    print("Checking EZVIZ Python imports...")
    found_any = False
    for module_name in MODULES:
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            print(f"[missing] {module_name}: {exc}")
            continue

        found_any = True
        version = getattr(module, "__version__", None)
        print(f"\n[ok] {module_name}")
        if version:
            print(f"  version: {version}")

        public_names = [name for name in dir(module) if not name.startswith("_")]
        print(f"  public names: {public_names[:80]}")

        classes = inspect.getmembers(module, inspect.isclass)
        if classes:
            print("  classes:")
            for name, cls in classes:
                try:
                    signature = str(inspect.signature(cls))
                except (TypeError, ValueError):
                    signature = "(signature unavailable)"
                print(f"    - {cls.__module__}.{name}{signature}")

    if not found_any:
        print("\nNo EZVIZ library import worked. Run: pip install -r requirements.txt")
        return 1

    print("\nImport inspection complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
