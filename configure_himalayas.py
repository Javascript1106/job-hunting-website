"""Privately configure an optional Himalayas API key for higher limits."""

import getpass
from pathlib import Path


def configure_himalayas(environment_path=None):
    path = Path(environment_path or Path(__file__).resolve().parent / ".env")
    api_key = getpass.getpass("Himalayas API key (input hidden): ").strip()
    if not api_key:
        raise ValueError("A non-empty Himalayas API key is required.")

    retained = []
    if path.exists():
        retained = [
            line for line in path.read_text(encoding="utf-8").splitlines()
            if not line.strip().startswith("HIMALAYAS_API_KEY=")
        ]
    retained.append("HIMALAYAS_API_KEY=" + api_key)
    path.write_text("\n".join(retained).strip() + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    configured = configure_himalayas()
    print(f"Himalayas API key saved privately in {configured}")
    print("The .env file is excluded from Git.")
