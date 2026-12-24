#!/usr/bin/env bash
# Vérifications locales/CI : lint Ruff, import de l'API et suite de tests.
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ -n "${PYTHON:-}" ]]; then
  PY="$PYTHON"
elif [[ -x .venv/bin/python ]]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

echo "==> Ruff"
"$PY" -m ruff check . --exclude .venv

echo "==> Import de l'API"
"$PY" -c "from backend.main import app; assert app.title == 'Smart Tourism AI'"

echo "==> Tests"
"$PY" -m pytest -q "$@"
