"""NYC taxi data pipeline: download -> validate -> warehouse -> dbt (models + tests).

Each task runs one project script with the pipeline venv's Python, so the same
code runs identically from the terminal and from Airflow.

Every step is idempotent: re-running skips months already downloaded and
rebuilds the dbt models, so retries and re-runs are safe.
"""
import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator

PY = os.environ.get("PIPELINE_PYTHON", "python")
PROJECT = os.environ.get("PROJECT_DIR", "/opt/project")
MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


def run(script_and_args: str) -> str:
    """Shell command that runs a project script from the repo root."""
    return f"cd {PROJECT} && {PY} {script_and_args}"


with DAG(
    dag_id="nyc_taxi_pipeline",
    description="Ingest NYC TLC trips, load DuckDB, run dbt models and data tests",
    start_date=datetime(2024, 1, 1),
    schedule="@monthly",      # TLC publishes a new month of data roughly monthly
    catchup=False,
    max_active_runs=1,        # DuckDB allows one writer at a time
    default_args={
        "owner": "madhurya",
        "retries": 2,
        "retry_delay": timedelta(minutes=2),
    },
    params={
        "start_month": Param("2024-01", type="string", pattern=MONTH, description="First month, YYYY-MM"),
        "end_month": Param("2024-12", type="string", pattern=MONTH, description="Last month, YYYY-MM"),
    },
    tags=["nyc-taxi"],
) as dag:

    download_zone_lookup = BashOperator(
        task_id="download_zone_lookup",
        bash_command=run("scripts/smoke_test.py"),
    )

    ingest_trips = BashOperator(
        task_id="ingest_trips",
        bash_command=run("ingestion/ingest_tlc.py --start {{ params.start_month }} --end {{ params.end_month }}"),
        execution_timeout=timedelta(hours=1),
    )

    validate_raw = BashOperator(
        task_id="validate_raw",
        bash_command=run("scripts/check_raw.py"),
    )

    build_warehouse = BashOperator(
        task_id="build_warehouse",
        bash_command=run("scripts/build_warehouse.py"),
    )

    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=run("scripts/run_dbt.py build"),
        execution_timeout=timedelta(hours=1),
    )

    download_zone_lookup >> ingest_trips >> validate_raw >> build_warehouse >> dbt_build
