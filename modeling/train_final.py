"""Train the final model and score it ONCE on the December test set.

Steps
  1. Fit v2 (base + holiday features) on train (Jan-Sep), early-stop on valid (Oct-Nov)
     -> reproduces the notebook result and gives the best number of trees.
  2. Refit on train + valid (Jan-Nov) with that tree count scaled up for the larger
     data (more data supports a few more trees before overfitting).
  3. Predict December, score it and the 4-week baseline on the same rows,
     log both to docs/results/leaderboard.csv.
  4. Save the model, its metadata and the test predictions; log everything to MLflow.

Run from the repo root (takes a few minutes):
    python modeling/train_final.py
    python modeling/train_final.py --no-mlflow      # if MLflow gives trouble

View runs afterwards:
    python -m mlflow ui --backend-store-uri sqlite:///mlflow.db
    then open http://127.0.0.1:5000
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import lightgbm as lgb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modeling.data import SPLITS, load_demand, split_of  # noqa: E402
from modeling.evaluate import evaluate, log_result  # noqa: E402
from modeling.features import build_features, features_for  # noqa: E402

FEATURE_SETS = ("base", "holiday")
FEATURES = features_for(*FEATURE_SETS)
PARAMS = {
    "objective": "poisson",
    "metric": "l1",
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_data_in_leaf": 50,
    "feature_fraction": 0.9,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "seed": 42,
    "verbose": -1,
}
MODEL_DIR = ROOT / "models"
MODEL_FILE = MODEL_DIR / "lgbm_v2_final.txt"
META_FILE = MODEL_DIR / "lgbm_v2_final.json"
PRED_FILE = ROOT / "data" / "predictions" / "test_predictions.parquet"


def rel(path: Path) -> str:
    """Path relative to the repo root for messages and metadata."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def dataset(frame: pd.DataFrame, reference: lgb.Dataset | None = None) -> lgb.Dataset:
    return lgb.Dataset(frame[FEATURES], label=frame["trips"], categorical_feature=["pu_location_id"],
                       reference=reference, free_raw_data=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-mlflow", action="store_true")
    ap.add_argument("--mlflow-only", action="store_true",
                    help="log the saved model and metrics to MLflow without retraining")
    args = ap.parse_args()

    if args.mlflow_only:
        meta = json.loads(META_FILE.read_text())
        log_to_mlflow(meta, meta["best_iteration_on_valid"], meta["valid_metrics_before_refit"],
                      meta["test_metrics"], meta["test_metrics_baseline_avg4w"])
        return

    print("Loading data and building features...")
    df = build_features(load_demand(top_n=50))
    df["split"] = split_of(df["pickup_hour"])
    train, valid, test = (df[df["split"] == s].copy() for s in ("train", "valid", "test"))
    trainvalid = pd.concat([train, valid])
    print(f"  train {len(train):,} | valid {len(valid):,} | test {len(test):,} rows | {len(FEATURES)} features")

    # 1. Reproduce v2 and find the tree count
    print("\n[1/3] Fitting on train, early stopping on valid...")
    dtrain = dataset(train)
    m1 = lgb.train(PARAMS, dtrain, num_boost_round=4000, valid_sets=[dataset(valid, dtrain)],
                   valid_names=["valid"], callbacks=[lgb.early_stopping(100), lgb.log_evaluation(500)])
    valid["pred"] = m1.predict(valid[FEATURES], num_iteration=m1.best_iteration)
    valid_scores = evaluate(valid, "pred").iloc[0].to_dict()
    best_iter = m1.best_iteration
    print(f"  best iteration {best_iter} | valid MAE {valid_scores['mae']:.4f} | WAPE {valid_scores['wape_pct']:.2f}%")

    # 2. Refit on train + valid
    scale = len(trainvalid) / len(train)
    final_rounds = int(round(best_iter * scale))
    print(f"\n[2/3] Refitting on Jan-Nov with {final_rounds} trees ({best_iter} x {scale:.2f} more data)...")
    final = lgb.train(PARAMS, dataset(trainvalid), num_boost_round=final_rounds)

    # 3. The one-time test
    print("\n[3/3] Scoring December (test)...")
    test["pred_lgbm_v2_final"] = final.predict(test[FEATURES])
    test["pred_avg4w"] = test["avg_4w"]
    test_model = evaluate(test, "pred_lgbm_v2_final").iloc[0].to_dict()
    test_base = evaluate(test, "pred_avg4w").iloc[0].to_dict()
    log_result("lgbm_v2_final", "test", test, "pred_lgbm_v2_final",
               notes=f"refit on Jan-Nov, {final_rounds} trees, features: {'+'.join(FEATURE_SETS)}")
    board = log_result("baseline_avg4w", "test", test, "pred_avg4w", notes="4-week average baseline on test")
    gain = 100 * (1 - test_model["mae"] / test_base["mae"])

    # Save model, metadata and predictions
    MODEL_DIR.mkdir(exist_ok=True)
    final.save_model(str(MODEL_FILE))
    meta = {
        "model_file": rel(MODEL_FILE),
        "features": FEATURES,
        "feature_sets": list(FEATURE_SETS),
        "params": PARAMS,
        "num_trees": final_rounds,
        "best_iteration_on_valid": best_iter,
        "trained_on": [SPLITS["train"][0], SPLITS["valid"][1]],
        "top_n_zones": 50,
        "valid_metrics_before_refit": {k: round(v, 4) for k, v in valid_scores.items()},
        "test_metrics": {k: round(v, 4) for k, v in test_model.items()},
        "test_metrics_baseline_avg4w": {k: round(v, 4) for k, v in test_base.items()},
    }
    META_FILE.write_text(json.dumps(meta, indent=2))
    PRED_FILE.parent.mkdir(parents=True, exist_ok=True)
    test[["pickup_hour", "pu_location_id", "zone", "borough", "trips", "is_dst_fallback_hour",
          "is_holiday", "is_day_before_holiday", "is_day_after_holiday",
          "pred_lgbm_v2_final", "pred_avg4w"]].to_parquet(PRED_FILE, index=False)

    print("\n" + "=" * 60)
    print(f"TEST (December)   model MAE {test_model['mae']:.4f}  WAPE {test_model['wape_pct']:.2f}%")
    print(f"                  baseline MAE {test_base['mae']:.4f}  WAPE {test_base['wape_pct']:.2f}%")
    print(f"                  improvement over baseline: {gain:.1f}% lower MAE")
    print("=" * 60)
    print(f"Saved {rel(MODEL_FILE)}, {rel(META_FILE)}, {rel(PRED_FILE)}")
    print(board[board["split"] == "test"][["model", "mae", "rmse", "wape_pct", "bias_pct"]].to_string(index=False))

    if not args.no_mlflow:
        log_to_mlflow(meta, best_iter, valid_scores, test_model, test_base)


def log_to_mlflow(meta, best_iter, valid_scores, test_model, test_base) -> None:
    import os

    # MLflow stores runs through SQLAlchemy. Its compiled speed-up DLLs can be blocked by
    # Windows Smart App Control, so use SQLAlchemy's pure-Python mode (same results, slightly slower).
    os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT_RUNTIME", "1")
    import mlflow

    mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
    name = "nyc-taxi-demand"
    if mlflow.get_experiment_by_name(name) is None:
        mlflow.create_experiment(name, artifact_location=(ROOT / "mlruns").as_uri())
    mlflow.set_experiment(name)
    with mlflow.start_run(run_name="lgbm_v2_final"):
        mlflow.log_params({**PARAMS, "features": "+".join(meta["feature_sets"]), "n_features": len(FEATURES),
                           "num_trees": meta["num_trees"], "best_iteration_on_valid": best_iter})
        mlflow.log_metrics({f"valid_{k}": v for k, v in valid_scores.items() if k in ("mae", "rmse", "wape_pct", "bias_pct")})
        mlflow.log_metrics({f"test_{k}": v for k, v in test_model.items() if k in ("mae", "rmse", "wape_pct", "bias_pct")})
        mlflow.log_metrics({f"test_baseline_{k}": v for k, v in test_base.items() if k in ("mae", "wape_pct")})
        mlflow.log_artifact(str(MODEL_FILE))
        mlflow.log_artifact(str(META_FILE))
    print("Logged run to MLflow (experiment 'nyc-taxi-demand').")


if __name__ == "__main__":
    main()
