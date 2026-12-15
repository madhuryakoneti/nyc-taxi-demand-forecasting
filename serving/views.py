"""Pure-pandas helpers behind the dashboard (kept separate so they can be tested without Streamlit)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _wape(actual: pd.Series, pred: pd.Series) -> float:
    total = actual.sum()
    return float(100 * (pred - actual).abs().sum() / total) if total else float("nan")


def hourly_view(df: pd.DataFrame, zone_label: str, start: pd.Timestamp, end: pd.Timestamp,
                model_col: str, base_col: str) -> pd.DataFrame:
    """Actual vs forecasts for one zone between two dates (inclusive), indexed by hour."""
    sel = df[(df["zone_label"] == zone_label) & df["date"].between(start, end)].sort_values("pickup_hour")
    return sel.set_index("pickup_hour")[["trips", model_col, base_col]].rename(
        columns={"trips": "Actual", model_col: "LightGBM", base_col: "4-week baseline"}
    )


def period_summary(sel: pd.DataFrame, model_col: str, base_col: str) -> dict:
    return {
        "model_mae": float((sel[model_col] - sel["trips"]).abs().mean()),
        "base_mae": float((sel[base_col] - sel["trips"]).abs().mean()),
        "actual_trips": int(sel["trips"].sum()),
    }


def daily_errors(df: pd.DataFrame, model_col: str, base_col: str) -> pd.DataFrame:
    """Daily WAPE and bias for both models, indexed by date."""
    rows = []
    for date, g in df.groupby("date"):
        rows.append({
            "date": date,
            "LightGBM": _wape(g["trips"], g[model_col]),
            "4-week baseline": _wape(g["trips"], g[base_col]),
            "LightGBM bias %": float(100 * (g[model_col] - g["trips"]).sum() / g["trips"].sum()) if g["trips"].sum() else np.nan,
            "actual trips": int(g["trips"].sum()),
        })
    return pd.DataFrame(rows).set_index("date")


def zone_errors(df: pd.DataFrame, model_col: str, base_col: str) -> pd.DataFrame:
    """Per-zone MAE and WAPE for both models, sorted by model MAE (largest first)."""
    rows = []
    for (zone, borough), g in df.groupby(["zone", "borough"], observed=True):
        rows.append({
            "zone": str(zone),
            "borough": str(borough),
            "LightGBM MAE": float((g[model_col] - g["trips"]).abs().mean()),
            "Baseline MAE": float((g[base_col] - g["trips"]).abs().mean()),
            "LightGBM WAPE %": _wape(g["trips"], g[model_col]),
            "December trips": int(g["trips"].sum()),
        })
    return pd.DataFrame(rows).sort_values("LightGBM MAE", ascending=False).reset_index(drop=True)
