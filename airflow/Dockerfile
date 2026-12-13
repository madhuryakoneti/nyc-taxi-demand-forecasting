# Airflow image with the pipeline's own Python environment.
#
# Airflow and dbt pin different versions of shared libraries, so the project's
# packages (duckdb, dbt-duckdb, pyarrow...) live in a separate venv at
# /opt/pipeline-venv. Airflow only orchestrates: each task runs a project
# script with that venv's Python.
FROM apache/airflow:2.10.5-python3.12

USER root
RUN python -m venv /opt/pipeline-venv && chown -R airflow: /opt/pipeline-venv

USER airflow
COPY requirements.txt /tmp/requirements.txt
RUN /opt/pipeline-venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
