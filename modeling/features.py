"""Feature engineering for the day-ahead hourly demand model.

Every feature must be known at MIDNIGHT before the forecast day:
  * lags are >= 24 hours (lag 24 of 18:00 tomorrow = 18:00 today, known by midnight)
  * prev_day_trips is yesterday's full-day total for the zone
  * calendar and holiday features are known in advance
  * weather uses the ACTUAL observed weather. In production you would only have a
    weather FORECAST, so models using it are slightly optimistic ("oracle weather").
    That is why weather is a separate group: measure the model with and without it.

Feature groups (combine them to run experiments):
  base     zone, calendar, demand lags
  holiday  holiday flags, days around holidays, and whether the lags came from a holiday
  weather  temperature, precipitation, snow, wind at the forecast hour
"""
from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from modeling.data import lag_feature

LAGS = (24, 48, 168, 336, 504, 672)
WEEKLY_LAGS = (168, 336, 504, 672)

FEATURE_GROUPS = {
    "base": [
        "pu_location_id", "hour", "dow", "is_weekend",
        *[f"lag_{h}" for h in LAGS], "avg_4w", "prev_day_trips",
    ],
    "holiday": [
        "is_holiday", "is_day_before_holiday", "is_day_after_holiday",
        "lag_24_from_holiday", "lag_168_from_holiday",
    ],
    "weather": ["temp_f", "precip_in", "snow_in", "wind_mph"],
}


def features_for(*groups: str) -> list[str]:
    """Column list for a combination of groups, e.g. features_for('base', 'holiday')."""
    return [c for g in groups for c in FEATURE_GROUPS[g]]


def us_holidays(years: Iterable[int] = (2024,)) -> set[pd.Timestamp]:
    """US federal holidays as normalized timestamps (needs the `holidays` package)."""
    import holidays as hol

    return {pd.Timestamp(d) for y in years for d in hol.US(years=y)}


def add_calendar(df: pd.DataFrame) -> pd.DataFrame:
    df["date"] = df["pickup_hour"].dt.normalize()
    df["hour"] = df["pickup_hour"].dt.hour
    df["dow"] = df["pickup_hour"].dt.day_of_week
    df["is_weekend"] = (df["dow"] >= 5).astype("int8")
    # Month is deliberately NOT a feature: training covers Jan-Sep only, so the model
    # would never have seen October or November and would guess blindly for them.
    return df


def add_lags(df: pd.DataFrame) -> pd.DataFrame:
    for h in LAGS:
        df[f"lag_{h}"] = lag_feature(df, h)
    df["avg_4w"] = df[[f"lag_{h}" for h in WEEKLY_LAGS]].mean(axis=1, skipna=True)

    # Yesterday's full-day total for the zone: known at midnight, same for all 24 hours.
    daily = df.groupby(["pu_location_id", "date"], as_index=False)["trips"].sum()
    daily["date"] = daily["date"] + pd.Timedelta(days=1)
    daily = daily.rename(columns={"trips": "prev_day_trips"})
    df = df.merge(daily, on=["pu_location_id", "date"], how="left", validate="many_to_one")
    return df


def add_holidays(df: pd.DataFrame, holiday_dates: set[pd.Timestamp]) -> pd.DataFrame:
    hol = {pd.Timestamp(d).normalize() for d in holiday_dates}
    near = hol | {d - pd.Timedelta(days=1) for d in hol} | {d + pd.Timedelta(days=1) for d in hol}
    one_day = pd.Timedelta(days=1)

    df["is_holiday"] = df["date"].isin(hol).astype("int8")
    df["is_day_before_holiday"] = (df["date"] + one_day).isin(hol).astype("int8")
    df["is_day_after_holiday"] = (df["date"] - one_day).isin(hol).astype("int8")
    # Was the value the lag looks back at taken on or next to a holiday?
    # Lets the model learn to distrust lags from abnormal days (e.g. the week after Thanksgiving).
    df["lag_24_from_holiday"] = (df["date"] - one_day).isin(near).astype("int8")
    df["lag_168_from_holiday"] = (df["date"] - 7 * one_day).isin(near).astype("int8")
    return df


def add_weather(df: pd.DataFrame, weather: pd.DataFrame) -> pd.DataFrame:
    w = weather.rename(columns={"hour": "pickup_hour"})[["pickup_hour", *FEATURE_GROUPS["weather"]]]
    w = w.assign(pickup_hour=pd.to_datetime(w["pickup_hour"]))
    return df.merge(w, on="pickup_hour", how="left", validate="many_to_one")


def build_features(
    demand: pd.DataFrame,
    holiday_dates: set[pd.Timestamp] | None = None,
    weather: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return demand with all feature columns added (row count unchanged)."""
    n = len(demand)
    df = demand.sort_values(["pu_location_id", "pickup_hour"]).reset_index(drop=True).copy()
    df = add_calendar(df)
    df = add_lags(df)
    df = add_holidays(df, holiday_dates if holiday_dates is not None else us_holidays())
    if weather is not None:
        df = add_weather(df, weather)
    df["pu_location_id"] = df["pu_location_id"].astype("category")  # LightGBM treats it as a category
    assert len(df) == n, "a merge changed the number of rows"
    return df
