#!/usr/bin/env bash
# ==============================================================================
# ryannair installer & environment bootstrapper (Linux)
# ==============================================================================
# From nothing to a working `ryannair` command: a venv with requests +
# python-dotenv, and a launcher symlinked onto PATH. cli.py itself needs no
# credentials (Ryanair's public fare API, no login) -- only bot.py (the
# Discord alert worker, not installed here) reads DISCORD_BOT_TOKEN.
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv"
TARGET_BIN="$HOME/.local/bin"

say() { printf '\n\033[1;34m[ryannair]\033[0m \033[1m%s\033[0m\n' "$*"; }
info() { printf '  \033[32m✔\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m⚠\033[0m %s\n' "$*"; }

say "1. Checking Python"

PYTHON=""
for cand in python3.13 python3.12 python3.11 python3; do
    command -v "$cand" >/dev/null 2>&1 || continue
    ver="$("$cand" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
    major="${ver%%.*}"; minor="${ver#*.}"
    if [ "$major" -ge 3 ] && [ "$minor" -ge 11 ]; then
        PYTHON="$cand"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    say "Installing Python..."
    if command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm python
    elif command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update && sudo apt-get install -y python3 python3-venv
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3
    else
        echo "no supported package manager found -- install Python 3.11+ manually" >&2
        exit 1
    fi
    PYTHON="python3"
fi
info "using $PYTHON ($("$PYTHON" --version 2>&1))"

say "2. Creating the virtualenv"

if [ -d "$VENV" ] && [ ! -x "$VENV/bin/python" ]; then
    warn "existing .venv is broken -- rebuilding it"
    rm -rf "$VENV"
fi
if [ ! -d "$VENV" ]; then
    "$PYTHON" -m venv "$VENV"
    info "created $VENV"
else
    info "venv already present and working"
fi

say "3. Installing dependencies"

"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$SCRIPT_DIR/requirements.txt"
info "installed (requests, python-dotenv, discord.py, playwright)"

say "4. Installing the Playwright browser"

# playwright's browser cache is shared across venvs by default
# (~/.cache/ms-playwright), so this is a no-op if another project already
# pulled chromium down. Needed for browser_fetch.py's seats-left/flight-number
# lookup -- the plain HTTP path (get_flights in cli.py) doesn't need it.
if [ ! -d "$HOME/.cache/ms-playwright" ] || ! find "$HOME/.cache/ms-playwright" -maxdepth 1 -iname 'chromium-*' -print -quit | grep -q .; then
    "$VENV/bin/playwright" install chromium
    info "chromium installed for playwright"
else
    info "playwright's chromium already installed"
fi

say "5. Installing the launcher"

LAUNCHER="$SCRIPT_DIR/ryannair"
cat > "$LAUNCHER" <<EOF
#!/usr/bin/env sh
# Launcher for the ryanair_bot CLI (cli.py). Runs the project's own
# virtualenv interpreter directly, so ryannair works from any directory
# without activating anything. Regenerate with $SCRIPT_DIR/install.sh
# if the project moves.
RYANNAIR_HOME="\${RYANNAIR_HOME:-$SCRIPT_DIR}"
PY="\$RYANNAIR_HOME/.venv/bin/python"
if [ ! -x "\$PY" ]; then
    echo "ryannair: cannot find the project interpreter at \$PY" >&2
    echo "ryannair: set RYANNAIR_HOME if the project has moved" >&2
    exit 1
fi
exec "\$PY" "\$RYANNAIR_HOME/cli.py" "\$@"
EOF
chmod +x "$LAUNCHER"
mkdir -p "$TARGET_BIN"
ln -sf "$LAUNCHER" "$TARGET_BIN/ryannair"
info "linked ryannair -> $TARGET_BIN/ryannair"

LINE='export PATH="$HOME/.local/bin:$PATH"'
for rc in "$HOME/.bashrc" "$HOME/.zshrc"; do
    [ -f "$rc" ] || continue
    grep -qF "$LINE" "$rc" 2>/dev/null && continue
    printf '\n%s\n' "$LINE" >> "$rc"
    info "added PATH line to $rc"
done

say "6. Installing the man page"

MAN_DIR="$HOME/.local/share/man/man1"
mkdir -p "$MAN_DIR"
cp "$SCRIPT_DIR/ryannair.1" "$MAN_DIR/ryannair.1"
command -v mandb >/dev/null 2>&1 && mandb --user-db "$HOME/.local/share/man" >/dev/null 2>&1
info "man ryannair"

say "7. Smoke test"

if "$VENV/bin/python" "$SCRIPT_DIR/cli.py" --help >/dev/null 2>&1; then
    info "ryannair --help runs cleanly"
else
    warn "ryannair --help failed -- check the output above"
fi

say "Installation complete -- open a new terminal, then run: ryannair"
