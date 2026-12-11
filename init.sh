#!/bin/bash
# Quick health check for a new session: the venv, a compile of src/ and tests/, every test, one
# query. Stops at the first error.
# From PowerShell:  & 'C:\Program Files\Git\bin\bash.exe' init.sh
set -eo pipefail
cd "$(dirname "$0")"

echo "=== activate .venv ==="
if [ -f .venv/Scripts/activate ]; then
  source .venv/Scripts/activate      # Windows (Git Bash)
else
  source .venv/bin/activate          # Linux / macOS
fi
export PYTHONIOENCODING=utf-8
python --version

echo "=== compileall src tests ==="
python -m compileall -q src tests

echo "=== pytest -q ==="
python -m pytest -q

echo "=== sql/01_yearly.sql ==="
python src/run_sql.py sql/01_yearly.sql

echo "=== all checks passed ==="
echo "Next steps: read progress.md and feature_list.json, then work on ONE feature."
