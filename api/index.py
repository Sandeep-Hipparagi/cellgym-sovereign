"""Thin Vercel ASGI entrypoint exporting the CellGym Sovereign FastAPI app."""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if SRC_DIR.is_dir() and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cellgym_sovereign.web.app import app  # noqa: E402, F401
