#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
cd "$ROOT"
if [ ! -x .venv/bin/monopoly-nfc ]; then
  printf '%s\n' 'MonopolyNFC: entorno no instalado. Ejecuta python -m venv .venv y .venv/bin/python -m pip install -e .' >&2
  exit 1
fi
exec .venv/bin/monopoly-nfc serve "$@"
