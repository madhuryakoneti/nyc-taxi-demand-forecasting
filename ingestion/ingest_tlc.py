"""Download NYC TLC yellow-taxi trip data into a local, partitioned raw zone.

Layout produced:
    data/raw/yellow/year=2024/month=01/yellow_tripdata_2024-01.parquet
    data/raw/_manifest.csv   (one row per month: rows, bytes, seconds, status)

Properties:
  * Idempotent  - a month already downloaded and valid is skipped.
  * Atomic      - files are written to a .part file and renamed only when
                  complete and readable, so a crash never leaves a half file.
  * Retries     - transient network errors are retried with backoff.
  * Validated   - every file is opened as Parquet and its row count recorded.

Usage (from the repo root):
    python ingestion/ingest_tlc.py --start 2024-01 --end 2024-12
    python ingestion/ingest_tlc.py --start 2024-01 --end 2024-01 --force
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq
import requests
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / os.environ.get("DATA_DIR", "data")
BASE_URL = os.environ.get("TLC_BASE_URL", "https://d37ci6vzurychx.cloudfront.net")
RAW_DIR = DATA_DIR / "raw"
MANIFEST = RAW_DIR / "_manifest.csv"
MANIFEST_FIELDS = ["service", "month", "path", "rows", "bytes", "seconds", "status", "ingested_at"]

CHUNK = 1024 * 1024  # 1 MB
MAX_RETRIES = 3

log = logging.getLogger("ingest_tlc")


@dataclass
class Result:
    service: str
    month: str
    path: Path
    rows: int
    bytes: int
    seconds: float
    status: str  # downloaded | skipped | missing | failed


def month_range(start: str, end: str) -> list[str]:
    """'2024-01', '2024-03' -> ['2024-01', '2024-02', '2024-03']"""
    s = datetime.strptime(start, "%Y-%m")
    e = datetime.strptime(end, "%Y-%m")
    if s > e:
        raise ValueError(f"--start {start} is after --end {end}")
    months, y, m = [], s.year, s.month
    while (y, m) <= (e.year, e.month):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


def target_path(service: str, month: str) -> Path:
    year, mon = month.split("-")
    return RAW_DIR / service / f"year={year}" / f"month={mon}" / f"{service}_tripdata_{month}.parquet"


def parquet_rows(path: Path) -> int:
    """Open the file as Parquet; raises if it is corrupt or not Parquet."""
    return pq.ParquetFile(path).metadata.num_rows


def download(url: str, dest: Path) -> int:
    """Stream url to dest atomically. Returns bytes written. Raises FileNotFoundError on 404/403."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with requests.get(url, stream=True, timeout=(10, 120)) as resp:
                if resp.status_code in (403, 404):
                    raise FileNotFoundError(f"{url} returned {resp.status_code} (not published yet?)")
                resp.raise_for_status()
                expected = int(resp.headers.get("Content-Length", 0))
                written = 0
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(CHUNK):
                        f.write(chunk)
                        written += len(chunk)
            if expected and written != expected:
                raise IOError(f"incomplete download: {written} of {expected} bytes")
            parquet_rows(tmp)  # validate before publishing
            tmp.replace(dest)
            return written
        except FileNotFoundError:
            tmp.unlink(missing_ok=True)
            raise
        except Exception as exc:  # network error, truncated or corrupt file
            tmp.unlink(missing_ok=True)
            if attempt == MAX_RETRIES:
                raise
            wait = 2 ** attempt
            log.warning("attempt %d/%d failed for %s: %s - retrying in %ds", attempt, MAX_RETRIES, url, exc, wait)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def ingest_month(service: str, month: str, force: bool = False) -> Result:
    dest = target_path(service, month)
    url = f"{BASE_URL}/trip-data/{service}_tripdata_{month}.parquet"

    if dest.exists() and not force:
        try:
            rows = parquet_rows(dest)
            log.info("%s %s already present (%s rows) - skipping", service, month, f"{rows:,}")
            return Result(service, month, dest, rows, dest.stat().st_size, 0.0, "skipped")
        except Exception:
            log.warning("%s %s exists but is unreadable - re-downloading", service, month)

    t0 = time.perf_counter()
    try:
        size = download(url, dest)
    except FileNotFoundError as exc:
        log.warning("%s", exc)
        return Result(service, month, dest, 0, 0, 0.0, "missing")
    except Exception as exc:
        log.error("%s %s failed: %s", service, month, exc)
        return Result(service, month, dest, 0, 0, time.perf_counter() - t0, "failed")

    secs = time.perf_counter() - t0
    rows = parquet_rows(dest)
    log.info("%s %s downloaded: %s rows, %.1f MB in %.1fs", service, month, f"{rows:,}", size / 1e6, secs)
    return Result(service, month, dest, rows, size, secs, "downloaded")


def write_manifest(results: list[Result]) -> None:
    """Upsert one manifest row per (service, month)."""
    existing: dict[tuple[str, str], dict] = {}
    if MANIFEST.exists():
        with open(MANIFEST, newline="") as f:
            for row in csv.DictReader(f):
                existing[(row["service"], row["month"])] = row
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for r in results:
        if r.status == "skipped" and (r.service, r.month) in existing:
            continue  # keep the original ingestion record
        existing[(r.service, r.month)] = {
            "service": r.service,
            "month": r.month,
            "path": r.path.relative_to(ROOT).as_posix(),
            "rows": r.rows,
            "bytes": r.bytes,
            "seconds": f"{r.seconds:.2f}",
            "status": r.status,
            "ingested_at": now,
        }
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        w.writeheader()
        for key in sorted(existing):
            w.writerow(existing[key])


def main() -> int:
    p = argparse.ArgumentParser(description="Download NYC TLC trip data into data/raw/")
    p.add_argument("--start", required=True, help="first month, YYYY-MM")
    p.add_argument("--end", required=True, help="last month, YYYY-MM")
    p.add_argument("--service", default="yellow", choices=["yellow", "green", "fhvhv"])
    p.add_argument("--force", action="store_true", help="re-download even if present")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")

    t0 = time.perf_counter()
    results = [ingest_month(args.service, m, args.force) for m in month_range(args.start, args.end)]
    write_manifest(results)

    ok = [r for r in results if r.status in ("downloaded", "skipped")]
    total_rows = sum(r.rows for r in ok)
    total_mb = sum(r.bytes for r in ok) / 1e6
    counts = {s: sum(r.status == s for r in results) for s in ("downloaded", "skipped", "missing", "failed")}
    log.info("done in %.1fs - %s | %s rows, %.1f MB on disk | manifest: %s",
             time.perf_counter() - t0, counts, f"{total_rows:,}", total_mb, MANIFEST.relative_to(ROOT).as_posix())
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
