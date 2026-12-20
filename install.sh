#!/bin/sh
# Install (or upgrade) Second - your personal chess second.
#
#   curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh
#
# Environment:
#   SECOND_REPO=owner/repo   install from a fork (default Mohammed-Ashour/second)
#   SECOND_REF=branch|tag    install a specific git ref (default: the default branch)
#   SECOND_NO_STOCKFISH=1    don't download Stockfish
#
# Re-running it upgrades Second in place. Your games live in the data dir and are never touched.
set -eu

REPO=${SECOND_REPO:-Mohammed-Ashour/second}
REF=${SECOND_REF:-}

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && command -v tput >/dev/null 2>&1 && [ "$(tput colors 2>/dev/null || echo 0)" -ge 8 ]; then
    BOLD=$(printf '\033[1m'); DIM=$(printf '\033[2m'); GREEN=$(printf '\033[32m')
    YELLOW=$(printf '\033[33m'); RED=$(printf '\033[31m'); RESET=$(printf '\033[0m')
else
    BOLD=''; DIM=''; GREEN=''; YELLOW=''; RED=''; RESET=''
fi

step() { printf '%s==>%s %s%s%s\n' "$GREEN" "$RESET" "$BOLD" "$1" "$RESET"; }
info() { printf '    %s\n' "$1"; }
warn() { printf '%s!!%s  %s\n' "$YELLOW" "$RESET" "$1"; }
die() { printf '%serror:%s %s\n' "$RED" "$RESET" "$1" >&2; exit 1; }

case "$(uname -s)" in
    Linux | Darwin) ;;
    *) die "Second's installer supports Linux and macOS. On other systems, see https://github.com/$REPO#install" ;;
esac

BIN_DIR="$HOME/.local/bin"
ORIG_PATH=$PATH
PATH="$BIN_DIR:$HOME/.cargo/bin:$PATH"
export PATH

# 1. uv (manages Python for us; nothing is installed system-wide)
if command -v uv >/dev/null 2>&1; then
    step "uv found: $(uv --version)"
else
    step "Installing uv (Python package manager from astral.sh)"
    tmp="${TMPDIR:-/tmp}/uv-install.sh.$$"
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf -o "$tmp" https://astral.sh/uv/install.sh || die "downloading uv failed (curl)"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$tmp" https://astral.sh/uv/install.sh || die "downloading uv failed (wget)"
    else
        die "need curl or wget to download uv"
    fi
    sh "$tmp" || die "the uv installer failed"
    rm -f "$tmp"
    command -v uv >/dev/null 2>&1 || die "uv was installed but isn't on PATH; open a new terminal and re-run this script"
fi

# 2. Second itself (an isolated tool environment with Python 3.13)
SOURCE="git+https://github.com/$REPO"
[ -n "$REF" ] && SOURCE="$SOURCE@$REF"
step "Installing Second from $SOURCE"
uv tool install --python 3.13 --force --reinstall "$SOURCE" || die "uv tool install failed"

SECOND=$(command -v second 2>/dev/null || true)
[ -n "$SECOND" ] || SECOND="$BIN_DIR/second"
[ -x "$SECOND" ] || die "second was installed but can't be found (looked in $BIN_DIR)"
info "$("$SECOND" --version)"

# 3. Stockfish (game analysis)
if [ "${SECOND_NO_STOCKFISH:-0}" = "1" ]; then
    step "Skipping Stockfish (SECOND_NO_STOCKFISH=1)"
elif command -v stockfish >/dev/null 2>&1; then
    step "Stockfish found: $(command -v stockfish)"
else
    step "Setting up Stockfish (game analysis engine)"
    "$SECOND" setup stockfish || warn "Stockfish download failed; run 'second setup stockfish' later."
fi

# 4. The AI teacher is optional and needs Node + pi; we don't install Node for you.
if ! command -v pi >/dev/null 2>&1; then
    step "Optional: AI teacher"
    info "The teacher runs on pi (needs Node 22.19+). To set it up later, run:"
    info "  ${BOLD}second setup teacher${RESET}"
fi

case ":$ORIG_PATH:" in
    *":$BIN_DIR:"*) ON_PATH=1 ;;
    *) ON_PATH=0 ;;
esac
if [ "$ON_PATH" = "0" ]; then
    warn "$BIN_DIR is not on your PATH. Add this to your shell profile (~/.bashrc, ~/.zshrc):"
    info "  export PATH=\"\$HOME/.local/bin:\$PATH\""
    info "or run: uv tool update-shell"
fi

printf '\n'
printf '  %s+--------------------------------------------+%s\n' "$GREEN" "$RESET"
printf '  %s|%s  Second is installed.                      %s|%s\n' "$GREEN" "$RESET" "$GREEN" "$RESET"
printf '  %s|%s                                            %s|%s\n' "$GREEN" "$RESET" "$GREEN" "$RESET"
printf '  %s|%s  Run:  %ssecond --open%s                       %s|%s\n' "$GREEN" "$RESET" "$BOLD" "$RESET" "$GREEN" "$RESET"
printf '  %s|%s                                            %s|%s\n' "$GREEN" "$RESET" "$GREEN" "$RESET"
printf '  %s|%s  %sStart at login:  second service install%s   %s|%s\n' "$GREEN" "$RESET" "$DIM" "$RESET" "$GREEN" "$RESET"
printf '  %s|%s  %sCheck setup:     second doctor%s            %s|%s\n' "$GREEN" "$RESET" "$DIM" "$RESET" "$GREEN" "$RESET"
printf '  %s+--------------------------------------------+%s\n' "$GREEN" "$RESET"
