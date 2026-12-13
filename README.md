# NYC Taxi Demand Forecasting

End-to-end project: a data pipeline that ingests NYC TLC trip records into a local DuckDB warehouse, transforms them with dbt and orchestrates with Airflow, then forecasts hourly taxi demand per zone.

> Work in progress. This README will grow as each stage is built.

## Architecture (planned)

```
NYC TLC Parquet files (monthly)
   -> Python ingestion -> data/raw/ (Parquet, partitioned by year/month)
   -> DuckDB warehouse
   -> dbt (staging -> cleaned -> hourly demand per zone)
   -> Forecasting models (baseline, ARIMA/Prophet, LightGBM) tracked in MLflow
   -> Forecasts served via FastAPI / Streamlit
Orchestrated by Airflow (Docker)
```

Runs entirely on a laptop at zero cost.

## Repo layout

| Folder | Purpose |
|---|---|
| `ingestion/` | Download TLC data into `data/raw/` |
| `warehouse/` | Local DuckDB database file (git-ignored) |
| `dbt/` | SQL transformations and data tests |
| `airflow/dags/` | Pipeline orchestration |
| `modeling/` | EDA notebooks and forecasting models |
| `serving/` | API or dashboard for forecasts |
| `scripts/` | Utilities, e.g. `smoke_test.py` |

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
python scripts/smoke_test.py
```

On Mac/Linux use `source .venv/bin/activate` and `cp .env.example .env`.

## Results

Coming soon.
