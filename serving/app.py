"""Streamlit dashboard: explore the final model's December 2024 test forecasts.

Run from the repo root (after python modeling/train_final.py has been run once):
    python -m streamlit run serving/app.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from serving.views import daily_errors, hourly_view, period_summary, zone_errors  # noqa: E402

PRED_FILE = ROOT / "data" / "predictions" / "test_predictions.parquet"
META_FILE = ROOT / "models" / "lgbm_v2_final.json"
MODEL, BASE = "pred_lgbm_v2_final", "pred_avg4w"

st.set_page_config(page_title="NYC Taxi Demand Forecast", layout="wide")


@st.cache_data
def load() -> tuple[pd.DataFrame, dict]:
    df = pd.read_parquet(PRED_FILE)
    df["pickup_hour"] = pd.to_datetime(df["pickup_hour"])
    df["date"] = df["pickup_hour"].dt.normalize()
    df["zone_label"] = df["zone"].astype(str) + " (" + df["borough"].astype(str) + ")"
    return df, json.loads(META_FILE.read_text())


if not PRED_FILE.exists() or not META_FILE.exists():
    st.error("No saved predictions found. Run `python modeling/train_final.py` first.")
    st.stop()

df, meta = load()
tm, tb = meta["test_metrics"], meta["test_metrics_baseline_avg4w"]

# ---------- header ----------
st.title("NYC Taxi Demand Forecast")
st.caption(
    "Day-ahead hourly pickups for the 50 busiest NYC taxi zones. LightGBM trained on Jan-Nov 2024, "
    "scored once on the held-out December 2024 test set, compared with a 4-week seasonal baseline."
)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Test MAE (trips per zone-hour)", f"{tm['mae']:.2f}", f"{tm['mae'] - tb['mae']:.2f} vs baseline", delta_color="inverse")
c2.metric("Test WAPE", f"{tm['wape_pct']:.1f}%", f"{tm['wape_pct'] - tb['wape_pct']:.1f} pts vs baseline", delta_color="inverse")
c3.metric("Error reduction vs baseline", f"{100 * (1 - tm['mae'] / tb['mae']):.0f}%")
c4.metric("Model", f"{meta['num_trees']} trees", f"{len(meta['features'])} features", delta_color="off")

tab_zone, tab_days, tab_zones, tab_about = st.tabs(["Forecast by zone", "Daily accuracy", "Accuracy by zone", "About"])

# ---------- forecast by zone ----------
with tab_zone:
    zones = (df.groupby("zone_label", observed=True)["trips"].sum().sort_values(ascending=False).index.tolist())
    left, right = st.columns([2, 1])
    zone = left.selectbox("Zone (sorted by December demand)", zones)
    dates = sorted(df["date"].dt.date.unique())
    start, end = right.select_slider("Dates", options=dates, value=(dates[7], dates[13]))

    view = hourly_view(df, zone, pd.Timestamp(start), pd.Timestamp(end), MODEL, BASE)
    st.line_chart(view, height=380)
    s = period_summary(df[(df["zone_label"] == zone) & df["date"].between(pd.Timestamp(start), pd.Timestamp(end))], MODEL, BASE)
    st.write(
        f"**{zone}, {start} to {end}:** model MAE **{s['model_mae']:.1f}** vs baseline **{s['base_mae']:.1f}** "
        f"trips per hour ({s['actual_trips']:,} actual trips)."
    )

# ---------- daily accuracy ----------
with tab_days:
    daily = daily_errors(df, MODEL, BASE)
    st.subheader("Daily WAPE across December (lower is better)")
    st.line_chart(daily[["LightGBM", "4-week baseline"]], height=380)
    st.caption(
        "The holiday stretch (Dec 23-31) is the hardest: the model had never seen Christmas or New Year's Eve, "
        "and over-forecasts those days. Both models struggle there, the baseline far more."
    )
    st.dataframe(daily.round(1), width="stretch")

# ---------- accuracy by zone ----------
with tab_zones:
    z = zone_errors(df, MODEL, BASE)
    st.subheader("Error by zone")
    st.bar_chart(z.set_index("zone")[["LightGBM MAE", "Baseline MAE"]].head(20), height=420)
    st.caption("Busy zones (airports, Midtown) have the largest absolute errors; small zones the largest relative (WAPE) errors.")
    st.dataframe(z.round(2), width="stretch", hide_index=True)

# ---------- about ----------
with tab_about:
    st.markdown(
        f"""
**Task.** Every night at midnight, forecast each of the next 24 hours for the 50 busiest zones.
Only information known at midnight is used, so demand lags are 24 hours or longer.

**Data.** 41.2M NYC TLC yellow-taxi trips (2024), cleaned with dbt (3.9% invalid rows removed,
14 automated data tests), aggregated to hour x zone with zero-filled quiet hours.

**Model.** One LightGBM model across all zones (Poisson objective), features: zone, hour, weekday,
demand lags (24h to 4 weeks), 4-week average, yesterday's total, and holiday flags including
whether a lag value came from a holiday. Trained on {meta['trained_on'][0][:10]} to {meta['trained_on'][1][:10]}.

**Evaluation.** Chronological splits: train Jan-Sep, validation Oct-Nov (model selection),
test December (scored once). Metrics: MAE and WAPE (MAPE is undefined for zero-demand hours).
"""
    )
    st.json(meta, expanded=False)
