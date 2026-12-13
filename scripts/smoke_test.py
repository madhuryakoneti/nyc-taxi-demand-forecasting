"""Step 1 smoke test: proves Python can download TLC data, save it locally,
and load and query it with DuckDB.

Run from the repo root:  python scripts/smoke_test.py
"""
import os
from pathlib import Path

import duckdb
import requests
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / os.environ.get("DATA_DIR", "data")
DB_PATH = ROOT / os.environ.get("DUCKDB_PATH", "warehouse/nyc_taxi.duckdb")
BASE_URL = os.environ.get("TLC_BASE_URL", "https://d37ci6vzurychx.cloudfront.net")

ZONE_URL = f"{BASE_URL}/misc/taxi_zone_lookup.csv"


def download_zone_lookup() -> Path:
    target = DATA_DIR / "reference" / "taxi_zone_lookup.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    resp = requests.get(ZONE_URL, timeout=30)
    resp.raise_for_status()
    target.write_bytes(resp.content)
    print(f"[OK] Downloaded {ZONE_URL}")
    print(f"     -> {target.relative_to(ROOT)} ({target.stat().st_size / 1024:.1f} KB)")
    return target


def load_and_query(csv_path: Path) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        con.execute(
            "CREATE OR REPLACE TABLE raw.taxi_zone_lookup AS "
            "SELECT * FROM read_csv_auto(?)",
            [str(csv_path)],
        )
        n = con.execute("SELECT COUNT(*) FROM raw.taxi_zone_lookup").fetchone()[0]
        print(f"[OK] Loaded raw.taxi_zone_lookup into {DB_PATH.relative_to(ROOT)}: {n} rows")

        rows = con.execute(
            """
            SELECT Borough, COUNT(*) AS zones
            FROM raw.taxi_zone_lookup
            GROUP BY Borough
            ORDER BY zones DESC
            """
        ).fetchall()
        print("[OK] Zones per borough:")
        for borough, zones in rows:
            print(f"     {borough:<15} {zones}")
    finally:
        con.close()


if __name__ == "__main__":
    print(f"DuckDB version: {duckdb.__version__}")
    load_and_query(download_zone_lookup())
    print("\nAll good - Step 1 complete.")
