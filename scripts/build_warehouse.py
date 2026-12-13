"""Step 3a: register the raw data in the DuckDB warehouse.

Creates in warehouse/nyc_taxi.duckdb:
  raw.yellow_trips      VIEW over the Hive-partitioned Parquet files (zero copy)
  raw.taxi_zone_lookup  TABLE with the 265 TLC zones

Run from the repo root:  python scripts/build_warehouse.py
"""
import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)  # relative paths inside the view resolve from the repo root

DATA_DIR = os.environ.get("DATA_DIR", "data")
DB_PATH = os.environ.get("DUCKDB_PATH", "warehouse/nyc_taxi.duckdb")
RAW_GLOB = f"{DATA_DIR}/raw/yellow/**/*.parquet"
ZONES_CSV = f"{DATA_DIR}/reference/taxi_zone_lookup.csv"

Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(DB_PATH)
con.execute("CREATE SCHEMA IF NOT EXISTS raw")

con.execute(f"""
    CREATE OR REPLACE VIEW raw.yellow_trips AS
    SELECT *
    FROM read_parquet('{RAW_GLOB}', hive_partitioning = true, union_by_name = true)
""")

if not Path(ZONES_CSV).exists():
    raise SystemExit(f"{ZONES_CSV} not found - run python scripts/smoke_test.py first")
con.execute(f"CREATE OR REPLACE TABLE raw.taxi_zone_lookup AS SELECT * FROM read_csv_auto('{ZONES_CSV}')")

trips = con.execute("SELECT COUNT(*) FROM raw.yellow_trips").fetchone()[0]
zones = con.execute("SELECT COUNT(*) FROM raw.taxi_zone_lookup").fetchone()[0]
cols = con.execute("DESCRIBE raw.yellow_trips").fetchall()

print(f"[OK] raw.yellow_trips      view   {trips:,} rows, {len(cols)} columns")
print(f"[OK] raw.taxi_zone_lookup  table  {zones} rows")
print("\nColumns in raw.yellow_trips:")
for name, dtype, *_ in cols:
    print(f"  {name:<24} {dtype}")
con.close()
