#!/usr/bin/env bash
# Download the official Stockfish release binary into ./bin (no root needed).
set -euo pipefail
cd "$(dirname "$0")/.."
ver="${STOCKFISH_VERSION:-sf_19}"
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  asset="stockfish-linux-x86-64-universal.tar.gz" ;;
  Linux-aarch64) asset="stockfish-linux-arm64-universal.tar.gz" ;;
  Darwin-*)      asset="stockfish-macos-universal.tar.gz" ;;
  *) echo "Unsupported platform; install stockfish yourself and set its path in Settings." >&2; exit 1 ;;
esac
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
echo "Downloading $ver/$asset ..."
curl -fsSL -o "$tmp/sf.tar.gz" "https://github.com/official-stockfish/Stockfish/releases/download/$ver/$asset"
tar -xzf "$tmp/sf.tar.gz" -C "$tmp"
bin="$(find "$tmp" -maxdepth 2 -type f -name 'stockfish-*' ! -name '*.tar.gz' | head -1)"
mkdir -p bin && install -m 755 "$bin" bin/stockfish
echo "Installed bin/stockfish: $(echo quit | bin/stockfish | head -1)"
