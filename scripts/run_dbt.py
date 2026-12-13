"""Run dbt from the repo root with this project's folders.

Calls dbt through Python (dbtRunner) instead of dbt.exe, which Windows
Smart App Control may block - the same issue as pip.exe.

Examples (from the repo root):
    python scripts/run_dbt.py debug
    python scripts/run_dbt.py build
    python scripts/run_dbt.py show --select data_quality_summary --limit 10
"""
import os
import sys
from pathlib import Path

from dbt.cli.main import dbtRunner

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)  # the DuckDB path and the raw views are relative to the repo root

args = sys.argv[1:] or ["--help"]
if args[0] not in ("--help", "--version"):
    args += ["--project-dir", "dbt", "--profiles-dir", "dbt"]

result = dbtRunner().invoke(args)
sys.exit(0 if result.success else 1)
