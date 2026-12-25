#!/bin/sh
# Every check, on this computer. About five minutes, and seconds with --fast. The first one that fails ends it.
#   ./check.sh          all of it
#   ./check.sh --fast   without the tests that start processes
set -e
cd "$(dirname "$0")"
step() { printf '\n== %s\n' "$1"; }

uv sync --quiet
step "Format and lint"
uv run ruff format --check --quiet .
uv run ruff check --quiet .
step "Types"
uv run mypy
if [ "$1" = "--fast" ]; then
  step "Unit tests"
  uv run pytest tests/test_foundation.py
  exit 0
fi
step "Crash matrix: every fault point against every service"
uv run pytest tests/test_crash_matrix.py
step "All other tests"
uv run pytest --ignore tests/test_crash_matrix.py
if [ -f ui/package.json ]; then
  step "UI: types and build"
  (cd ui && { [ -d node_modules ] || npm ci --no-audit --no-fund --silent; } && npm run build --silent)
fi
printf '\nAll checks passed\n'
