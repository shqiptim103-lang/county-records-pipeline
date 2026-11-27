"""Offline tests: saved sample pages from the real source stand in for the network."""
import csv
import json
from pathlib import Path

import pytest

from pipeline import normalize
from pipeline.config import ConfigError, load_config
from pipeline.run import run

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "counties" / "dekalb_ga_delinquent_tax.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fake_get(pages):
    """Serve the given payloads in order, like the paginated source would."""
    queue = list(pages)

    def get(url):
        payload = queue.pop(0)
        return json.dumps(payload).encode(), payload
    return get


def load_pages():
    return [json.loads((FIXTURES / name).read_text()) for name in ("page_0001.json", "page_0002.json")]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_normalize_maps_fields_and_dates():
    cfg = load_config(CONFIG)
    raw = load_pages()[0]["features"][0]["attributes"]
    record = normalize.normalize_row(raw, cfg)
    assert record["parcel_number"] == "06 308 04 023"
    assert record["sale_date"] == "2023-04-04"
    assert record["tax_year"] == "2022"
    assert record["record_key"] == "dekalb_ga|tax_delinquent|0630804023|2022"


def test_first_run_reports_everything_as_new_and_keeps_raw_pages(tmp_path):
    summary = run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260101T000000Z")
    assert (summary["status"], summary["found"], summary["new"], summary["changed"]) == ("ok", 4, 4, 0)
    raw_dir = tmp_path / "raw" / "dekalb_ga_tax_delinquent" / "20260101T000000Z"
    assert sorted(p.name for p in raw_dir.glob("page_*.json")) == ["page_0001.json", "page_0002.json"]
    assert len(read_csv(summary["csv"])) == 4


def test_second_identical_run_outputs_nothing(tmp_path):
    run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260101T000000Z")
    summary = run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260102T000000Z")
    assert (summary["new"], summary["changed"]) == (0, 0)
    assert read_csv(summary["csv"]) == []


def test_moved_sale_date_and_new_parcel_are_the_only_output(tmp_path):
    run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260101T000000Z")
    pages = load_pages()
    pages[0]["features"][0]["attributes"]["saledate"] = 1688428800000  # auction moved to 2023-07-04
    pages[1]["features"].append({"attributes": {"esri_oid": 5, "excode": "", "parid": "15 001 01 001",
                                                "taxyr": 2023, "casestat": "T", "saledate": None,
                                                "zip1": "30032"}})
    summary = run(str(CONFIG), str(tmp_path), get=fake_get(pages), run_id="20260102T000000Z")
    assert (summary["new"], summary["changed"]) == (1, 1)
    rows = {row["change_type"]: row for row in read_csv(summary["csv"])}
    assert rows["new"]["parcel_number"] == "15 001 01 001"
    assert "sale_date: 2023-04-04 -> 2023-07-04" in rows["changed"]["changed_fields"]


def test_duplicate_rows_in_one_run_are_collapsed(tmp_path):
    pages = load_pages()
    pages[1]["features"].append(pages[0]["features"][0])
    summary = run(str(CONFIG), str(tmp_path), get=fake_get(pages), run_id="20260101T000000Z")
    assert summary["raw_rows"] == 5 and summary["found"] == 4


def test_zero_records_raises_alert_and_leaves_state_untouched(tmp_path):
    run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260101T000000Z")
    summary = run(str(CONFIG), str(tmp_path), get=fake_get([{"features": []}]), run_id="20260102T000000Z")
    assert summary["status"] == "alert" and summary["alert"]
    assert "0 usable records" in " ".join(summary["problems"])
    # the next healthy run must not report the old records as new again
    healthy = run(str(CONFIG), str(tmp_path), get=fake_get(load_pages()), run_id="20260103T000000Z")
    assert (healthy["status"], healthy["new"]) == ("ok", 0)


def test_schema_change_is_reported_as_parser_failure(tmp_path):
    pages = load_pages()
    for page in pages:
        for feature in page["features"]:
            feature["attributes"]["parcel_id"] = feature["attributes"].pop("parid")
    summary = run(str(CONFIG), str(tmp_path), get=fake_get(pages), run_id="20260101T000000Z")
    assert summary["status"] == "alert"
    assert any("schema probably changed" in p for p in summary["problems"])


def test_network_failure_is_logged_not_raised(tmp_path):
    def broken(url):
        raise OSError("connection reset")
    summary = run(str(CONFIG), str(tmp_path), get=broken, run_id="20260101T000000Z")
    assert summary["status"] == "failed" and summary["alert"]


def test_config_rejects_unmapped_key_field(tmp_path):
    cfg = json.loads(CONFIG.read_text())
    cfg["key_fields"] = ["case_number"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(cfg))
    with pytest.raises(ConfigError):
        load_config(bad)
