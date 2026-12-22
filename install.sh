#!/bin/sh
# Install (or upgrade) Second - your personal chess second.
#
#   curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh
#
# Environment:
#   SECOND_REPO=owner/repo   install from a fork (default Mohammed-Ashour/second)
#   SECOND_REF=branch|tag    install a specific git ref (default: the latest release; main for the newest code)
#   SECOND_NO_STOCKFISH=1    don't download Stockfish
#
# Re-running it upgrades Second in place. Your games live in the data dir and are never touched.
set -eu

REPO=${SECOND_REPO:-Mohammed-Ashour/second}
REF=${SECOND_REF:-}

BRASS=''; IVORY=''; GREEN=''; DIM=''; RESET=''
if [ -t 1 ] && [ -z "${NO_COLOR+x}" ] && [ "${TERM:-}" != dumb ]; then
    BRASS=$(printf '\033[38;5;179m')
    IVORY=$(printf '\033[1;38;5;230m')
    GREEN=$(printf '\033[32m')
    DIM=$(printf '\033[2m')
    RESET=$(printf '\033[0m')
fi

case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *[Uu][Tt][Ff]-8* | *[Uu][Tt][Ff]8*) OK='✓'; FAIL='✗' ;;
    *) OK='ok'; FAIL='x' ;;
esac

step() { printf '\n  %s[%s/4]%s %s%s%s\n' "$BRASS" "$1" "$RESET" "$IVORY" "$2" "$RESET"; }
done_step() { printf '    %s%s%s  %s\n' "$GREEN" "$OK" "$RESET" "$1"; }
skip_step() { printf '    %s-%s  %s\n' "$DIM" "$RESET" "$1"; }
warn() { printf '    %s%s%s  %s\n' "$BRASS" "$FAIL" "$RESET" "$1"; }
die() { warn "$1" >&2; exit 1; }

# Keep progress bars on their terminal and preserve the command's exit status.
run() {
    printf '%s' "$DIM"
    status=0
    "$@" || status=$?
    printf '%s' "$RESET"
    return "$status"
}

banner() { printf '  %s%-18s%s%s%s\n' "$BRASS" "$1" "$IVORY" "${2:-}" "$RESET"; }
printf '\n'
banner '         /|'
banner '     .--" |_'       '  ____                           _'
banner '   ."/    o \ '     ' / ___|  ___  ___ ___  _ __   __| |'
banner '  / /  (     \ '    ' \___ \ / _ \/ __/ _ \| '"'"'_ \ / _` |'
banner ' / |    \__  .)'    '  ___) |  __/ (_| (_) | | | | (_| |'
banner ' | |   /   "--'     ' |____/ \___|\___\___/|_| |_|\__,_|'
banner ' |  \  "--.'
banner ' |_________\ '      ' Your personal chess second.'
banner '/___________\ '

case "$(uname -s)" in
    Linux | Darwin) ;;
    *) die "Second's installer supports Linux and macOS. On other systems, see https://github.com/$REPO#install" ;;
esac

BIN_DIR="$HOME/.local/bin"
ORIG_PATH=$PATH
PATH="$BIN_DIR:$HOME/.cargo/bin:$PATH"
export PATH

# 1. uv (manages Python for us; nothing is installed system-wide)
step 1 "Installing uv"
installed_uv=0
if ! command -v uv >/dev/null 2>&1; then
    tmp="${TMPDIR:-/tmp}/uv-install.sh.$$"
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf -o "$tmp" https://astral.sh/uv/install.sh || die "downloading uv failed (curl)"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$tmp" https://astral.sh/uv/install.sh || die "downloading uv failed (wget)"
    else
        die "need curl or wget to download uv"
    fi
    # Let uv see the real PATH when deciding whether to update the shell profile.
    PATH="$ORIG_PATH" run sh "$tmp" || die "the uv installer failed"
    installed_uv=1
    rm -f "$tmp"
    command -v uv >/dev/null 2>&1 || die "uv was installed but isn't on PATH; open a new terminal and re-run this script"
fi

done_step "$(uv --version)"

# 2. Second itself (an isolated tool environment with Python 3.13), from the latest release unless SECOND_REF says
latest_release() {
    api="https://api.github.com/repos/$REPO/releases/latest"
    if command -v curl >/dev/null 2>&1; then
        json=$(curl -fsSL "$api" 2>/dev/null) || return 0
    elif command -v wget >/dev/null 2>&1; then
        json=$(wget -qO- "$api" 2>/dev/null) || return 0
    else
        return 0
    fi
    printf '%s\n' "$json" | tr ',' '\n' | sed -n 's/.*"tag_name":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1
}
[ -n "$REF" ] || REF=$(latest_release)
SOURCE="git+https://github.com/$REPO"
[ -n "$REF" ] && SOURCE="$SOURCE@$REF"
step 2 "Installing Second${REF:+ ($REF)}"
run uv tool install --quiet --python 3.13 --force --reinstall "$SOURCE" || die "uv tool install failed"

SECOND=$(command -v second 2>/dev/null || true)
[ -n "$SECOND" ] || SECOND="$BIN_DIR/second"
[ -x "$SECOND" ] || die "second was installed but can't be found (looked in $BIN_DIR)"
done_step "$("$SECOND" --version)"

step 3 "Stockfish"
if [ "${SECOND_NO_STOCKFISH:-0}" = "1" ]; then
    done_step "Skipped (SECOND_NO_STOCKFISH=1)"
elif command -v stockfish >/dev/null 2>&1; then
    done_step "Found $(command -v stockfish)"
elif run "$SECOND" setup stockfish; then
    done_step "Ready for game analysis"
else
    warn "Download failed. Run 'second setup stockfish' later."
fi

step 4 "Teacher (optional)"
if command -v pi >/dev/null 2>&1; then
    done_step "Found $(command -v pi)"
else
    skip_step "Not set up (optional). Later: second setup teacher (needs Node 22.19+)"
fi

path_command="export PATH=\"\$HOME/.local/bin:\$PATH\""
case ":$ORIG_PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        printf '\n'
        if [ "$installed_uv" = 1 ]; then
            printf '  Open a new terminal, or run: %s\n' "$path_command"
        else
            printf '  %s is not on your PATH. Add this to your shell profile (~/.bashrc, ~/.zshrc):\n' "$BIN_DIR"
            printf '    %s\n' "$path_command" 'or run: uv tool update-shell'
        fi
        ;;
esac

rule() { printf '  %s------------------------------------------------%s\n' "$BRASS" "$RESET"; }
printf '\n'
rule
printf '    %sSecond is installed.%s\n\n' "$IVORY" "$RESET"
printf '    Open Second       %ssecond --open%s\n\n' "$BRASS" "$RESET"
printf '    Start at login    second service install\n'
printf '    Set up teacher    second setup teacher\n'
printf '    Check setup       second doctor\n'
rule
