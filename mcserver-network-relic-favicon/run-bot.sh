#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Létrejött a .env. Töltsd ki a DISCORD_TOKEN, Groq és BOT_BRIDGE_TOKEN értékeket, majd futtasd újra a ./run-bot.sh parancsot."
  exit 1
fi

PYTHON_BOOTSTRAP="$(command -v python3 || command -v python || true)"
if [[ -z "$PYTHON_BOOTSTRAP" ]]; then
  echo "Nem található Python 3."
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  "$PYTHON_BOOTSTRAP" -m venv .venv
fi
PYTHON_BIN="$(pwd)/.venv/bin/python"
if ! "$PYTHON_BIN" -c "import discord, httpx, groq, dotenv" >/dev/null 2>&1; then
  "$PYTHON_BIN" -m pip install --upgrade pip
  "$PYTHON_BIN" -m pip install -r requirements.txt
fi

exec "$PYTHON_BIN" -m bot.main
