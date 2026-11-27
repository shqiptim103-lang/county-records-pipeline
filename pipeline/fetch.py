"""Fetch every page of a public ArcGIS REST table and keep the raw responses as evidence."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "county-records-pipeline/1.0 (public open-data client)"


class FetchError(RuntimeError):
    pass


def http_get_json(url: str, timeout: int = 60, retries: int = 3) -> tuple[bytes, dict]:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            payload = json.loads(body)
            if isinstance(payload, dict) and "error" in payload:
                raise FetchError(f"source returned an error: {payload['error']}")
            return body, payload
        except Exception as exc:  # network errors, bad JSON, source-side errors
            last_error = exc
            time.sleep(2 * attempt)
    raise FetchError(f"GET failed after {retries} attempts: {url} ({last_error})")


def page_url(source: dict, offset: int) -> str:
    params = {
        "where": "1=1",
        "outFields": "*",
        "orderByFields": source.get("order_by", ""),
        "resultOffset": offset,
        "resultRecordCount": source.get("page_size", 1000),
        "f": "json",
    }
    return f"{source['url']}/query?{urllib.parse.urlencode(params)}"


def fetch_all(source: dict, raw_dir: Path, get=http_get_json) -> list[dict]:
    """Return all raw feature attribute dicts. Every page is written to raw_dir unchanged."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    offset, page = 0, 1
    while True:
        url = page_url(source, offset)
        body, payload = get(url)
        (raw_dir / f"page_{page:04d}.json").write_bytes(body)
        features = payload.get("features", [])
        rows.extend(f.get("attributes", {}) for f in features)
        if not features or not payload.get("exceededTransferLimit"):
            break
        offset += len(features)
        page += 1
        time.sleep(float(source.get("min_delay_seconds", 1.0)))
    return rows
