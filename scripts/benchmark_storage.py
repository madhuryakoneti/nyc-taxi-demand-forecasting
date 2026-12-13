"""Step 3b: measure how storage layout affects query speed.

Compares three ways of storing the same 2024 trips:
  partitioned  Hive-partitioned Parquet (year=/month= folders) - what ingestion produces
  single_file  all months in one Parquet file
  duckdb_table a native DuckDB table

on two queries:
  one_month    trips per pickup zone for March 2024 (selective filter)
  full_year    hourly trip counts for all of 2024 (scans everything)

Each query runs once to warm up, then REPEATS times; the median is reported.
Results are saved to docs/benchmarks/storage_benchmark.csv and .md (commit these).

Run from the repo root:  python scripts/benchmark_storage.py
Add --rebuild to recreate the single file and table.
"""
import argparse
import csv
import os
import platform
import statistics
import time
from datetime import date
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)

DATA_DIR = os.environ.get("DATA_DIR", "data")
RAW_GLOB = f"{DATA_DIR}/raw/yellow/**/*.parquet"
BENCH_DIR = Path(DATA_DIR) / "benchmark"
SINGLE_FILE = (BENCH_DIR / "yellow_2024_single.parquet").as_posix()
BENCH_DB = (BENCH_DIR / "bench.duckdb").as_posix()
OUT_DIR = Path("docs/benchmarks")
REPEATS = 5

PARTITIONED = f"read_parquet('{RAW_GLOB}', hive_partitioning = true, union_by_name = true)"
SINGLE = f"read_parquet('{SINGLE_FILE}')"
TABLE = "trips"

MARCH = "tpep_pickup_datetime >= TIMESTAMP '2024-03-01' AND tpep_pickup_datetime < TIMESTAMP '2024-04-01'"

QUERIES = {
    "one_month": {
        # the partitioned layout can skip 11 of 12 folders using the partition columns (month is read as text '03')
        "partitioned": f"SELECT PULocationID, COUNT(*) FROM {PARTITIONED} WHERE year = 2024 AND month = '03' AND {MARCH} GROUP BY 1",
        "single_file": f"SELECT PULocationID, COUNT(*) FROM {SINGLE} WHERE {MARCH} GROUP BY 1",
        "duckdb_table": f"SELECT PULocationID, COUNT(*) FROM {TABLE} WHERE {MARCH} GROUP BY 1",
    },
    "full_year": {
        layout: f"SELECT date_trunc('hour', tpep_pickup_datetime) AS h, COUNT(*) FROM {src} "
                f"WHERE tpep_pickup_datetime >= TIMESTAMP '2024-01-01' AND tpep_pickup_datetime < TIMESTAMP '2025-01-01' GROUP BY 1"
        for layout, src in {"partitioned": PARTITIONED, "single_file": SINGLE, "duckdb_table": TABLE}.items()
    },
}


def build(con: duckdb.DuckDBPyConnection, rebuild: bool) -> None:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    if rebuild or not Path(SINGLE_FILE).exists():
        print("Building single Parquet file (one-time, ~1 min)...")
        t0 = time.perf_counter()
        con.execute(f"COPY (SELECT * EXCLUDE (year, month) FROM {PARTITIONED}) TO '{SINGLE_FILE}' (FORMAT parquet)")
        print(f"  done in {time.perf_counter() - t0:.1f}s")
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if rebuild or TABLE not in tables:
        print("Building native DuckDB table (one-time, ~1 min)...")
        t0 = time.perf_counter()
        con.execute(f"CREATE OR REPLACE TABLE {TABLE} AS SELECT * EXCLUDE (year, month) FROM {PARTITIONED}")
        print(f"  done in {time.perf_counter() - t0:.1f}s")


def time_query(con: duckdb.DuckDBPyConnection, sql: str) -> tuple[float, int]:
    con.execute(sql).fetchall()  # warm-up
    runs, n = [], 0
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        n = len(con.execute(sql).fetchall())
        runs.append((time.perf_counter() - t0) * 1000)
    return statistics.median(runs), n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(BENCH_DB)
    build(con, args.rebuild)

    results = []
    for qname, variants in QUERIES.items():
        for layout, sql in variants.items():
            ms, n = time_query(con, sql)
            results.append({"query": qname, "layout": layout, "median_ms": round(ms, 1), "result_rows": n})
            print(f"{qname:<10} {layout:<13} {ms:>9.1f} ms   ({n:,} result rows)")
    con.close()

    # sanity: every layout must return the same number of result rows per query
    for qname in QUERIES:
        counts = {r["result_rows"] for r in results if r["query"] == qname}
        if len(counts) != 1:
            print(f"WARNING: layouts disagree on {qname}: {counts}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "storage_benchmark.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["query", "layout", "median_ms", "result_rows"])
        w.writeheader()
        w.writerows(results)

    lines = [
        "# Storage layout benchmark",
        "",
        f"- Date: {date.today()}  |  Machine: {platform.processor() or platform.machine()}, {platform.system()} {platform.release()}",
        f"- DuckDB {duckdb.__version__}  |  Data: NYC TLC yellow taxi, 2024  |  Median of {REPEATS} warm runs",
        "",
        "| Query | Layout | Median (ms) | Speedup vs single file |",
        "|---|---|---:|---:|",
    ]
    for qname in QUERIES:
        base = next(r["median_ms"] for r in results if r["query"] == qname and r["layout"] == "single_file")
        for r in (r for r in results if r["query"] == qname):
            lines.append(f"| {qname} | {r['layout']} | {r['median_ms']} | {base / r['median_ms']:.2f}x |")
    (OUT_DIR / "storage_benchmark.md").write_text("\n".join(lines) + "\n")
    print(f"\nSaved {OUT_DIR / 'storage_benchmark.md'} and .csv")


if __name__ == "__main__":
    main()
