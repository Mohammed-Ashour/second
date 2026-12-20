#!/bin/sh
# Kept for old docs and muscle memory: Stockfish setup now lives in the CLI.
#   second setup stockfish [--force]
set -eu
cd "$(dirname "$0")/.."
exec uv run second setup stockfish "$@"
