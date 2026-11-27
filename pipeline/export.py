"""Write the daily CSV that contains only new or changed records."""
from __future__ import annotations

import csv
from pathlib import Path

LEADING = ["change_type", "changed_fields", "county_id", "state", "record_type"]
TRAILING = ["source_url", "record_key"]


def write_csv(path: Path, rows: list[dict], cfg: dict) -> Path:
    columns = LEADING + list(cfg["fields"]) + TRAILING
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path
