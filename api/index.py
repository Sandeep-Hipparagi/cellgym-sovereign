"""Thin Vercel ASGI entrypoint exporting the CellGym Sovereign FastAPI app."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cellgym_sovereign.web.app import app  # noqa: E402, F401
