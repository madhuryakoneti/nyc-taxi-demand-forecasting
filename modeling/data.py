"""Load the hourly demand table and define the forecasting setup.

Forecasting task
----------------
Every night at midnight, forecast trips for each of the next 24 hours, for each
of the top-N zones. So a value is usable as a feature only if it is known by
midnight before the forecast day: lags of 24 hours and more are fine, shorter
lags are leakage.

Splits (chronological, never shuffled)
--------------------------------------
    train  2024-01-01 .. 2024-09-30   fit models
    valid  2024-10-01 .. 2024-11-30   compare models and tune them
    test   2024-12-01 .. 2024-12-31   touch ONCE, at the very end
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "warehouse" / "nyc_taxi.duckdb"

SPLITS = {
    "train": ("2024-01-01 00:00", "2024-09-30 23:00"),
    "valid": ("2024-10-01 00:00", "2024-11-30 23:00"),
    "test": ("2024-12-01 00:00", "2024-12-31 23:00"),
}


def load_demand(top_n: int = 50) -> pd.DataFrame:
    """Hourly demand for the top_n zones by total 2024 trips.

    Returns one row per (pickup_hour, pu_location_id) with columns:
        pickup_hour, pu_location_id, zone, borough, trips, is_dst_fallback_hour
    The spring-forward DST hour does not exist in the table (it never happened).
    """
    import duckdb  # imported here so the helpers below work without a database

    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        df = con.execute(
            """
            with top_zones as (
                select pu_location_id
                from marts.fct_hourly_zone_demand
                group by 1
                order by sum(trips) desc
                limit ?
            )
            select d.pickup_hour, d.pu_location_id, d.zone, d.borough, d.trips, d.is_dst_fallback_hour
            from marts.fct_hourly_zone_demand d
            join top_zones using (pu_location_id)
            order by d.pu_location_id, d.pickup_hour
            """,
            [top_n],
        ).df()
    finally:
        con.close()
    df["pickup_hour"] = pd.to_datetime(df["pickup_hour"])
    return df


def split_of(hours: pd.Series) -> pd.Series:
    """Label each timestamp 'train', 'valid' or 'test'."""
    out = pd.Series(pd.NA, index=hours.index, dtype="object")
    for name, (start, end) in SPLITS.items():
        out[(hours >= pd.Timestamp(start)) & (hours <= pd.Timestamp(end))] = name
    return out


def lag_feature(df: pd.DataFrame, hours: int, col: str = "trips") -> pd.Series:
    """Value of `col` for the same zone exactly `hours` earlier (by clock time).

    Uses a time-based lookup, not .shift(), so a missing timestamp (the DST gap)
    gives NaN instead of silently pulling the wrong hour.
    """
    past = df[["pu_location_id", "pickup_hour", col]].copy()
    past["pickup_hour"] = past["pickup_hour"] + pd.Timedelta(hours=hours)
    merged = df[["pu_location_id", "pickup_hour"]].merge(
        past, on=["pu_location_id", "pickup_hour"], how="left", validate="one_to_one"
    )
    return pd.Series(merged[col].to_numpy(), index=df.index, name=f"{col}_lag_{hours}")
