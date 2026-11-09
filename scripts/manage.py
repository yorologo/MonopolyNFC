#!/usr/bin/env python3
"""Compatibilidad para administrar el checkout con la misma CLI del wheel."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from monopoly_nfc.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
