#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
cd "$ROOT"
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python scripts/manage.py serve "$@"
fi
exec python scripts/manage.py serve "$@"
