#!/usr/bin/env bash

set -euo pipefail

SOURCES="serializable tests"

if [ -n "${PYTHON:-}" ]; then
    PYTHON_BIN="${PYTHON}"
elif [ -n "${VIRTUAL_ENV:-}" ] && [ -x "${VIRTUAL_ENV}/bin/python" ]; then
    PYTHON_BIN="${VIRTUAL_ENV}/bin/python"
elif [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
else
    PYTHON_BIN="python3"
fi
PYTHON_EXE="$("${PYTHON_BIN}" -c 'import sys; print(sys.executable)')"

echo "Running ruff check..."
"${PYTHON_EXE}" -m ruff check $SOURCES

echo "Running ruff format check..."
"${PYTHON_EXE}" -m ruff format --check $SOURCES

echo "Running ty check..."
"${PYTHON_EXE}" -m ty check --error-on-warning --python "${PYTHON_EXE}" serializable

echo "All checks passed!"
