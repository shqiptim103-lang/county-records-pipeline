"""CLI entry point: python -m pipeline.run counties/<file>.json [--data-dir data]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import alerts, export, fetch, normalize, store
from .config import load_config


def run(config_path: str, data_dir: str = "data", get=fetch.http_get_json, run_id: str | None = None) -> dict:
    cfg = load_config(config_path)
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = Path(data_dir)
    slug = f"{cfg['county_id']}_{cfg['record_type']}"
    raw_dir = base / "raw" / slug / run_id
    conn = store.connect(base / "state.sqlite")
    summary = {"run_id": run_id, "county_id": cfg["county_id"], "record_type": cfg["record_type"],
               "raw_rows": 0, "found": 0, "new": 0, "changed": 0, "parse_errors": 0,
               "status": "ok", "csv": None, "alert": None, "problems": []}
    previous = store.previous_found(conn, cfg["county_id"], cfg["record_type"])
    try:
        rows = fetch.fetch_all(cfg["source"], raw_dir, get=get)
        records, errors = normalize.normalize_all(rows, cfg)
        summary.update(raw_rows=len(rows), found=len(records), parse_errors=len(errors))
        problems = alerts.evaluate(cfg, len(records), len(errors), len(rows), previous)
        blocking = [p for p in problems if "could not be parsed" not in p]
        if blocking:
            # Do not touch state on a suspicious run: a broken fetch must not look like "no changes".
            summary["status"] = "alert"
        else:
            new, changed = store.upsert(conn, records, run_id)
            summary.update(new=len(new), changed=len(changed))
            csv_path = base / "out" / f"{slug}_{run_id}.csv"
            export.write_csv(csv_path, new + changed, cfg)
            summary["csv"] = str(csv_path)
        if errors:
            (raw_dir / "parse_errors.txt").write_text("\n".join(errors), encoding="utf-8")
    except Exception as exc:
        problems = [f"run failed: {exc}"]
        summary["status"] = "failed"
    summary["problems"] = problems
    alert_path = alerts.send(problems, cfg, run_id, base / "alerts")
    summary["alert"] = str(alert_path) if alert_path else None
    store.log_run(conn, run_id, cfg, summary["found"], summary["new"], summary["changed"],
                  summary["parse_errors"], summary["status"])
    conn.close()
    log_dir = base / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(summary) + "\n")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one county adapter once.")
    parser.add_argument("config", help="path to a county JSON config")
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args(argv)
    summary = run(args.config, args.data_dir)
    print(json.dumps(summary, indent=2))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
