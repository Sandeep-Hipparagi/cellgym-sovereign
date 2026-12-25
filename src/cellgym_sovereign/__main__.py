"""Allow running the CLI via ``python -m cellgym_sovereign``."""

from __future__ import annotations

from cellgym_sovereign.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
