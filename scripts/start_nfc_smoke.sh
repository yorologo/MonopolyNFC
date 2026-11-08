#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
cd "$ROOT"
exec python scripts/nfc_smoke_server.py "$@"
