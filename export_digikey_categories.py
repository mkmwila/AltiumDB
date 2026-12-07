"""Export Digi-Key's category tree using credentials saved by the app."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import requests
from PyQt6.QtCore import QSettings


APP_ORGANIZATION = "AltiumDbLibManager"
APP_NAME = "Altium DbLib Manager"
DIGIKEY_TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
DIGIKEY_CATEGORIES_URL = "https://api.digikey.com/products/v4/search/categories"
OUTPUT_DIRECTORY = Path(__file__).resolve().parent


def flatten_categories(
    categories: list[dict[str, Any]],
    parent_path: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for category in categories:
        name = str(category.get("Name") or "").strip()
        if not name:
            continue
        path = parent_path + (name,)
        rows.append(
            {
                "Category ID": category.get("CategoryId", ""),
                "Category": name,
                "Parent Category": parent_path[-1] if parent_path else "",
                "Level": len(path),
                "Product Count": category.get("ProductCount", ""),
                "Category Path": " > ".join(path),
            }
        )
        children = category.get("Children") or category.get("ChildCategories") or []
        if isinstance(children, list):
            rows.extend(flatten_categories(children, path))
    return rows


def fetch_categories(client_id: str, client_secret: str) -> dict[str, Any]:
    token_response = requests.post(
        DIGIKEY_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "client_credentials",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    token_response.raise_for_status()
    token = token_response.json().get("access_token")
    if not token:
        raise RuntimeError("Digi-Key authentication returned no access token.")

    response = requests.get(
        DIGIKEY_CATEGORIES_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "X-DIGIKEY-Client-Id": client_id,
            "X-DIGIKEY-Locale-Site": "US",
            "X-DIGIKEY-Locale-Language": "en",
            "Accept": "application/json",
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(
        payload.get("Categories"), list
    ):
        raise RuntimeError("Digi-Key returned an unexpected categories response.")
    return payload


def main() -> int:
    settings = QSettings(APP_ORGANIZATION, APP_NAME)
    client_id = settings.value("client_id", "", type=str).strip()
    client_secret = settings.value("client_secret", "", type=str).strip()
    if not client_id or not client_secret:
        print(
            "Digi-Key API credentials are not saved. Add them in the app's "
            "Advanced Settings, save, then run this exporter again."
        )
        return 1

    try:
        payload = fetch_categories(client_id, client_secret)
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        print(f"Could not retrieve Digi-Key categories: {exc}")
        return 1

    rows = flatten_categories(payload["Categories"])
    csv_path = OUTPUT_DIRECTORY / "DigiKey Categories.csv"
    json_path = OUTPUT_DIRECTORY / "DigiKey Categories.json"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as output:
        writer = csv.DictWriter(
            output,
            fieldnames=(
                "Category ID",
                "Category",
                "Parent Category",
                "Level",
                "Product Count",
                "Category Path",
            ),
        )
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Exported {len(rows)} categories.")
    print(f"CSV:  {csv_path}")
    print(f"JSON: {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
