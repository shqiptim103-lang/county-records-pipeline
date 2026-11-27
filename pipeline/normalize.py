"""Turn raw source rows into normalized records with a stable key and a content hash."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone


class ParseError(ValueError):
    pass


def clean_text(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def epoch_ms_to_date(value) -> str:
    """ArcGIS dates are epoch milliseconds (UTC). Empty stays empty."""
    if value in (None, ""):
        return ""
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


def normalize_row(raw: dict, cfg: dict) -> dict:
    for required in cfg.get("required_fields", []):
        if raw.get(required) in (None, ""):
            raise ParseError(f"required field {required!r} is missing or empty")
    record = {}
    for out_name, src_name in cfg["fields"].items():
        if src_name not in raw:
            raise ParseError(f"source field {src_name!r} not present (schema changed?)")
        value = raw[src_name]
        record[out_name] = epoch_ms_to_date(value) if out_name.endswith("_date") else clean_text(value)
    record["county_id"] = cfg["county_id"]
    record["state"] = cfg["state"]
    record["record_type"] = cfg["record_type"]
    record["source_url"] = cfg["source"]["url"]
    record["record_key"] = make_key(record, cfg)
    record["content_hash"] = make_hash(record, cfg)
    return record


def make_key(record: dict, cfg: dict) -> str:
    parts = [cfg["county_id"], cfg["record_type"]]
    parts += [re.sub(r"\s+", "", record[name]).upper() for name in cfg["key_fields"]]
    return "|".join(parts)


def make_hash(record: dict, cfg: dict) -> str:
    """Hash of the business fields only, so a moved sale date or new status counts as a change."""
    business = {name: record[name] for name in sorted(cfg["fields"])}
    return hashlib.sha256(json.dumps(business, sort_keys=True).encode("utf-8")).hexdigest()


def normalize_all(rows: list[dict], cfg: dict) -> tuple[list[dict], list[str]]:
    """Normalize rows; duplicate keys inside one run keep the last row. Returns (records, errors)."""
    by_key: dict[str, dict] = {}
    errors: list[str] = []
    for index, raw in enumerate(rows):
        try:
            record = normalize_row(raw, cfg)
        except ParseError as exc:
            errors.append(f"row {index}: {exc}")
            continue
        by_key[record["record_key"]] = record
    return list(by_key.values()), errors
