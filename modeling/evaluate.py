"""One evaluation function for every model, so comparisons are fair.

Metrics
-------
    MAE   mean absolute error, in trips per zone-hour       (main metric)
    RMSE  root mean squared error; punishes big misses more
    WAPE  sum|error| / sum(actual); a percentage that works with zeros
    bias  sum(error) / sum(actual); > 0 means over-forecasting

Rows are excluded when the prediction is missing (e.g. its lag points into the
DST gap) or the hour is the DST fall-back hour (two clock hours merged into one).
The number of excluded rows is reported so nothing is hidden.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LEADERBOARD = ROOT / "docs" / "results" / "leaderboard.csv"


def metrics(y_true, y_pred) -> dict:
    y_true = np.asarray(y_true, dtype=float)
    err = np.asarray(y_pred, dtype=float) - y_true
    total = y_true.sum()
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err**2).mean())),
        "wape_pct": float(100 * np.abs(err).sum() / total) if total else float("nan"),
        "bias_pct": float(100 * err.sum() / total) if total else float("nan"),
        "rows": int(len(y_true)),
    }


def eval_rows(df: pd.DataFrame, pred_col: str) -> pd.Series:
    """Boolean mask of rows that count toward evaluation."""
    return df[pred_col].notna() & ~df["is_dst_fallback_hour"].astype(bool)


def evaluate(df: pd.DataFrame, pred_col: str, by: str | list[str] | None = None) -> pd.DataFrame:
    """Metrics overall (by=None) or per group, e.g. by='pu_location_id' or by='hour'."""
    mask = eval_rows(df, pred_col)
    data = df[mask]
    if by is None:
        out = pd.DataFrame([metrics(data["trips"], data[pred_col])], index=[pred_col])
        out["excluded_rows"] = int((~mask).sum())
        return out
    return data.groupby(by).apply(
        lambda g: pd.Series(metrics(g["trips"], g[pred_col])), include_groups=False
    )


def log_result(model: str, split: str, df: pd.DataFrame, pred_col: str, notes: str = "") -> pd.DataFrame:
    """Append one model's overall metrics to docs/results/leaderboard.csv and return the full table.

    Re-logging the same (model, split) replaces the old row.
    """
    row = evaluate(df, pred_col).iloc[0].to_dict()
    row = {"model": model, "split": split, **{k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()},
           "notes": notes, "logged_at": pd.Timestamp.now().isoformat(timespec="seconds")}
    board = pd.read_csv(LEADERBOARD) if LEADERBOARD.exists() else pd.DataFrame()
    if not board.empty:
        board = board[~((board["model"] == model) & (board["split"] == split))]
    board = pd.concat([board, pd.DataFrame([row])], ignore_index=True).sort_values(["split", "mae"])
    LEADERBOARD.parent.mkdir(parents=True, exist_ok=True)
    board.to_csv(LEADERBOARD, index=False)
    return board
