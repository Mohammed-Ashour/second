#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
uv lock --check
uv run --locked ruff check .
uv run --locked ty check --error-on-warning
uv run --locked pytest -q
for asset in coach/static/*.js; do
    node --input-type=module --check < "$asset"
done
