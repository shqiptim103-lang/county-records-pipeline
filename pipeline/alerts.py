"""Decide whether a run needs a human, and deliver the alert (file always, webhook if configured)."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path


def evaluate(cfg: dict, found: int, parse_errors: int, raw_rows: int, previous: int | None) -> list[str]:
    rules = cfg.get("alerts", {})
    problems: list[str] = []
    if found < int(rules.get("min_expected_records", 1)):
        problems.append(f"source returned {found} usable records (expected at least "
                        f"{rules.get('min_expected_records', 1)})")
    if raw_rows and parse_errors == raw_rows:
        problems.append("parser failed on every row: the source schema probably changed")
    elif parse_errors:
        problems.append(f"{parse_errors} of {raw_rows} rows could not be parsed")
    drop = float(rules.get("max_drop_ratio", 0.5))
    if previous and found < previous * (1 - drop):
        problems.append(f"record count fell from {previous} to {found} (more than {int(drop * 100)}% drop)")
    return problems


def send(problems: list[str], cfg: dict, run_id: str, out_dir: Path) -> Path | None:
    if not problems:
        return None
    message = {
        "run_id": run_id,
        "county": f"{cfg.get('county_name', cfg['county_id'])}, {cfg['state']}",
        "record_type": cfg["record_type"],
        "problems": problems,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ALERT_{cfg['county_id']}_{cfg['record_type']}_{run_id}.json"
    path.write_text(json.dumps(message, indent=2), encoding="utf-8")
    webhook = os.environ.get("ALERT_WEBHOOK_URL")  # Slack-compatible; never hardcoded
    if webhook:
        try:
            body = json.dumps({"text": f"[county-pipeline] {message['county']} "
                                       f"{message['record_type']}: " + " | ".join(problems)}).encode()
            req = urllib.request.Request(webhook, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=20).close()
        except Exception as exc:  # an alert that cannot be delivered must not hide the alert file
            path.write_text(json.dumps(dict(message, webhook_error=str(exc)), indent=2), encoding="utf-8")
    return path
