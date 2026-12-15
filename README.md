# NYC Taxi Demand Forecasting

End-to-end project that forecasts **next-day hourly taxi demand for the 50 busiest NYC zones**, from raw public data to a tested pipeline, a tracked model and an interactive dashboard. Runs entirely on a laptop at zero cost.

**Result:** on a held-out December 2024 test set, the LightGBM model cut forecast error by **31% vs. a 4-week seasonal baseline** (MAE 17.06 vs. 24.61 trips per zone-hour).

| | |
|---|---|
| **Data** | 41.2M NYC TLC yellow-taxi trips (2024), hourly weather |
| **Pipeline** | Python ingestion → DuckDB → dbt (14 data tests) → orchestrated by Airflow in Docker |
| **Model** | One LightGBM model across all zones, tracked in MLflow |
| **App** | Streamlit dashboard comparing forecasts with actual demand |

![Airflow pipeline](docs/images/airflow_pipeline.png)

---

## Results

### Final test (December 2024, scored once)

| Model | MAE | WAPE | Bias |
|---|---:|---:|---:|
| 4-week average baseline | 24.61 | 27.3% | +4.1% |
| **LightGBM (final)** | **17.06** | **18.9%** | +1.8% |

| December period | LightGBM WAPE | Baseline WAPE |
|---|---:|---:|
| Normal days (Dec 1–22) | **14.9%** | 18.8% |
| Holiday stretch (Dec 23–31) | **35.6%** | 62.7% |

The model is strong on normal days and much better than the baseline over the holidays, but still over-forecasts Christmas and New Year's Eve, which it never saw in training (Jan–Nov). The holiday stretch is 29% of the test days but 37% of the model's total error.

![Dashboard](docs/images/dashboard.png)

### Model selection (validation, Oct–Nov)

| Model | MAE | WAPE |
|---|---:|---:|
| Same hour yesterday (lag 24) | 25.33 | 27.2% |
| Same hour last week (lag 168) | 19.56 | 21.0% |
| 4-week average | 16.11 | 17.3% |
| LightGBM v1: zone, calendar, lags | 13.95 | 15.0% |
| **LightGBM v2: + holiday features** | **13.67** | **14.7%** |
| LightGBM v3: + weather | 13.84 | 14.8% |

v2 was chosen. Weather did not help, and it used *observed* weather that would not be known at forecast time, so it was not taken forward. Holiday features cut Thanksgiving's error from 100% WAPE (baseline) to 31%, even though the training data (Jan–Sep) contained no Thanksgiving.

![MLflow run](docs/images/mlflow_run.png)

---

## Architecture

```mermaid
flowchart LR
    A[NYC TLC monthly<br/>Parquet files] -->|ingest_tlc.py<br/>idempotent, validated| B[data/raw<br/>partitioned Parquet]
    W[Open-Meteo<br/>weather] --> F
    B --> C[(DuckDB<br/>warehouse)]
    C -->|dbt: staging,<br/>cleaning, marts<br/>14 data tests| D[fct_hourly_zone_demand<br/>2.3M rows, zero-filled]
    D --> F[Features<br/>lags, calendar,<br/>holidays]
    F --> G[LightGBM<br/>Poisson]
    G -->|MLflow| H[Model + metrics]
    H --> I[Streamlit<br/>dashboard]
    subgraph Airflow in Docker
        B
        C
        D
    end
```

---

## How it works

### 1. Data pipeline
- **Ingestion** (`ingestion/ingest_tlc.py`): downloads monthly TLC files into Hive-partitioned folders. Idempotent (re-runs skip finished months), atomic writes, retries with backoff, Parquet validation, and a manifest of rows and sizes per month.
- **Warehouse** (DuckDB): raw data is registered as a zero-copy view. A [storage benchmark](docs/benchmarks/storage_benchmark.md) showed native DuckDB tables answer a one-month query **3.5× faster** than partitioned Parquet, so raw stays as Parquet (cheap monthly appends) and modeled tables are native.
- **dbt** (`dbt/`): staging → flagged → marts. Cleaning removed **3.9%** of rows (bad fares, distances, durations, unknown zones, broken meter clocks); a summary table counts what each rule removed. **14 data tests**, including a reconciliation check that hourly totals exactly equal the clean trip count, and a guardrail that fails if cleaning removes more than 10%.
- **Orchestration** (`airflow/`): one Airflow DAG runs download → validate → warehouse → dbt build, with retries, in Docker. Project code runs in its own Python environment because Airflow and dbt pin conflicting library versions.

### 2. Forecasting
- **Task:** at midnight, forecast each of the next 24 hours for the top 50 zones (95.6% of all trips). Only information known at midnight is used, so demand lags are **≥ 24 hours** (shorter lags would leak the future).
- **Splits:** chronological, never shuffled: train Jan–Sep, validation Oct–Nov, test December (scored once, after all choices were made).
- **Features:** zone, hour, weekday; lags from 24h to 4 weeks; 4-week average; yesterday's total; holiday, day-before and day-after flags, and **whether a lag value came from a holiday** (so the model learns to distrust last week's value after a holiday week).
- **Model:** one pooled LightGBM model with a Poisson objective. Trips are counts, and the log link makes effects multiplicative ("holidays are about 40% lower" applies to big and small zones alike).
- **Metrics:** MAE and WAPE. Many zone-hours have zero trips (56% across all zones), where MAPE is undefined.

### 3. Data issues handled
- **Daylight saving time:** timestamps are local time without a timezone. The spring-forward hour doesn't exist, so it is treated as a gap, not as zero demand; the fall-back hour merges two clock hours (about 1.6× normal demand), so it is flagged and excluded from evaluation. Lags are looked up by clock time, not row position, so the gap never shifts values.
- **Zero-filling:** quiet zone-hours are explicit zeros, so the model learns what "no demand" looks like.

---

## Notebooks

| Notebook | What it covers |
|---|---|
| [01_eda](modeling/notebooks/01_eda.ipynb) | Demand patterns by time, zone, holidays and weather; modeling decisions |
| [02_baselines](modeling/notebooks/02_baselines.ipynb) | Three baselines and where they fail |
| [03_lightgbm](modeling/notebooks/03_lightgbm.ipynb) | Feature-group experiments, error analysis, feature importance |
| [04_test_results](modeling/notebooks/04_test_results.ipynb) | Final December test, holiday breakdown |

---

## Run it yourself

Requires Python 3.12 and Docker (for Airflow only).

```bash
python -m venv .venv
source .venv/bin/activate                    # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp .env.example .env                         # Windows: copy .env.example .env

# Data pipeline (about 2 minutes, ~700 MB download)
python scripts/smoke_test.py
python ingestion/ingest_tlc.py --start 2024-01 --end 2024-12
python scripts/build_warehouse.py
python scripts/run_dbt.py build
python scripts/download_weather.py

# Model: trains, scores December once, logs to MLflow (about 5 minutes)
python modeling/train_final.py

# Dashboard
python -m streamlit run serving/app.py

# Optional: the whole pipeline in Airflow (UI at http://localhost:8080, admin / admin)
docker compose -f airflow/docker-compose.yml up -d --build
```

---

## Repository layout

```
ingestion/         download TLC data
scripts/           warehouse, dbt runner, benchmark, weather, checks
dbt/               models, cleaning rules, data tests
airflow/           Dockerfile, docker-compose, pipeline DAG
modeling/          data loading, features, evaluation, final training, notebooks
serving/           Streamlit dashboard
docs/              benchmark and results tables, screenshots
```

---

## Limitations and next steps

- **One year of data.** The model has seen each holiday at most once, and Christmas not at all. Multiple years would let it learn holiday-specific effects.
- **Holiday periods.** The whole Dec 23–31 stretch behaves unusually, but only federal holidays and their neighbors are flagged. A "school break" or "holiday season" feature should help.
- **Known special events** (e.g. Election Day, marathon, parades) could be added as an event calendar.
- **Weather forecasts.** Weather was tested with observed values only; using archived forecasts would give an honest test of its value.
- **Top 50 zones only.** The other 213 zones carry 4.4% of trips and are mostly zeros; they need a different approach (e.g. aggregating by borough).

---

*Data: [NYC Taxi & Limousine Commission trip records](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), [Open-Meteo](https://open-meteo.com/) historical weather.*
