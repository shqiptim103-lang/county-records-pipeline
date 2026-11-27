# county-records-pipeline

A small daily pipeline that collects official county public records, keeps the raw
responses as evidence, and outputs **only new or changed records** per run.

It ships with one working adapter: **DeKalb County, GA – tax-delinquent parcels**, read
from the county's own public GIS REST service (no login, no captcha, no scraping of
protected pages). Standard library only; no third-party runtime dependencies.

## What one run does

1. **Fetch** every page of the source and save each response unchanged under
   `data/raw/<county>_<type>/<run_id>/`.
2. **Parse and normalize** rows into a fixed set of fields (parcel number, tax year,
   case status, sale date, ZIP, exemption code, source URL).
3. **Dedupe** on a stable key (`county | record type | parcel | tax year`).
4. **Compare with state** in SQLite. A record is output only if it is new, or if a
   business field changed (for example a sale date that moved). Changed rows say what
   changed: `sale_date: 2023-04-04 -> 2023-07-04`.
5. **Export** `data/out/<county>_<type>_<run_id>.csv`.
6. **Log** one JSON line per run in `data/logs/runs.jsonl` (rows fetched, records
   found, new, changed, parse errors, status).
7. **Alert** when something looks wrong (see below).

## Run it

```bash
python -m pipeline.run counties/dekalb_ga_delinquent_tax.json
```

Requires Python 3.10+. The first run reports every record as new; later runs report
only differences. Exit code is `0` for a clean run and `1` for an alert or failure, so a
scheduler can react to it.

### Run daily

Linux (cron, 06:15 every day):

```
15 6 * * * cd /opt/county-records-pipeline && /usr/bin/python3 -m pipeline.run counties/dekalb_ga_delinquent_tax.json >> data/logs/cron.log 2>&1
```

Windows (Task Scheduler):

```
schtasks /Create /SC DAILY /ST 06:15 /TN CountyPipeline /TR "cmd /c cd /d C:\county-records-pipeline && python -m pipeline.run counties\dekalb_ga_delinquent_tax.json"
```

## Alerts

A run writes `data/alerts/ALERT_<...>.json` and, if the environment variable
`ALERT_WEBHOOK_URL` is set, posts the same message to that Slack-compatible webhook when:

- the source returns zero usable records,
- every row fails to parse (the source schema probably changed),
- the record count falls by more than 50% against the last clean run,
- the fetch fails after three attempts.

On such a run the stored state is **not** updated. A broken fetch therefore never looks
like "no changes", and the next healthy run does not re-report old records as new.

## Add a county

For a county that publishes through an ArcGIS REST table, copy
`counties/dekalb_ga_delinquent_tax.json`, then change:

- `county_id`, `county_name`, `state`, `record_type`
- `source.url` (the layer or table endpoint)
- `fields` (output name -> source field name; names ending in `_date` are converted
  from epoch milliseconds to `YYYY-MM-DD`)
- `key_fields` (the output fields that identify one record)
- `required_fields` (source fields that must be present and non-empty)

Save two sample pages from the new source into `tests/fixtures/` and add a test. Other
source kinds (HTML tables, PDFs, bulk files) need a new fetch/parse module next to
`pipeline/fetch.py`; the normalize, state, export, log and alert steps are shared.

## Tests

```bash
pip install pytest
python -m pytest -q
```

The tests run offline against saved sample pages from the real source. They cover field
mapping, pagination with raw-page evidence, "second run outputs nothing", a moved sale
date plus a new parcel, duplicate rows inside one run, the zero-record alert, a schema
change, and a network failure.

## Scope and limits

- This is a working reference for one county and one record type, not a multi-county
  product. Foreclosure and probate records are published elsewhere and need their own
  adapters.
- Status and exemption codes are passed through exactly as the county publishes them;
  the pipeline does not interpret them.
- Only sources that a county publishes for public access are in scope. Sources behind a
  login, a paywall or a captcha, or whose terms forbid automated access, are out of
  scope: use the county's bulk file or open-data portal instead.
- No secrets are stored in the repository. The only optional secret, the alert webhook,
  comes from an environment variable.
