"""Load and validate a county adapter config (one JSON file per county source)."""
from __future__ import annotations

import json
from pathlib import Path

REQUIRED_TOP = ("county_id", "state", "record_type", "source", "fields", "key_fields")


class ConfigError(ValueError):
    pass


def load_config(path: str | Path) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_TOP if k not in cfg]
    if missing:
        raise ConfigError(f"{path}: missing keys {missing}")
    if cfg["source"].get("kind") != "arcgis_table":
        raise ConfigError(f"{path}: unsupported source kind {cfg['source'].get('kind')!r}")
    for key in cfg["key_fields"]:
        if key not in cfg["fields"]:
            raise ConfigError(f"{path}: key field {key!r} is not mapped in 'fields'")
    cfg.setdefault("required_fields", [])
    cfg.setdefault("alerts", {})
    return cfg
