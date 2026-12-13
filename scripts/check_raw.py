"""Step 2 check: read every downloaded month straight from Parquet with DuckDB
and print rows, date range and a quick sanity summary per month.

Run from the repo root:  python scripts/check_raw.py
"""
import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]
RAW_GLOB = (ROOT / os.environ.get("DATA_DIR", "data") / "raw" / "yellow" / "**" / "*.parquet").as_posix()

con = duckdb.connect()
print(f"Reading {RAW_GLOB}\n")

summary = con.execute(
    f"""
    SELECT
        year, month,
        COUNT(*)                                   AS trips,
        MIN(tpep_pickup_datetime)                  AS first_pickup,
        MAX(tpep_pickup_datetime)                  AS last_pickup,
        ROUND(AVG(trip_distance), 2)               AS avg_miles,
        ROUND(100.0 * AVG(CASE WHEN fare_amount <= 0 THEN 1 ELSE 0 END), 2) AS pct_bad_fare
    FROM read_parquet('{RAW_GLOB}', hive_partitioning = true, union_by_name = true)
    GROUP BY year, month
    ORDER BY year, month
    """
).fetchall()

print(f"{'month':<9}{'trips':>12}  {'first pickup':<20}{'last pickup':<20}{'avg mi':>7}{'bad fare %':>11}")
total = 0
for year, month, trips, first, last, miles, bad in summary:
    total += trips
    print(f"{year}-{int(month):02d}  {trips:>12,}  {str(first):<20}{str(last):<20}{miles:>7}{bad:>11}")
print(f"\nTotal trips: {total:,} across {len(summary)} months")
print("Note: a few pickups outside each month are normal in TLC data - we clean them in dbt later.")
