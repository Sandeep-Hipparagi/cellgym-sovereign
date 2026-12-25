"""Unit tests for scripts/verify_hackathon_window.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_verifier() -> ModuleType:
    script = REPO_ROOT / "scripts" / "verify_hackathon_window.py"
    spec = importlib.util.spec_from_file_location("verify_hackathon_window", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_current_repo_passes_hackathon_window() -> None:
    mod = _load_verifier()
    errors = mod.verify_repo(REPO_ROOT)
    assert errors == []


def test_embargo_and_missing_docs_detected(tmp_path: Path) -> None:
    mod = _load_verifier()
    import subprocess

    subprocess.run(["git", "-C", str(tmp_path), "init", "-b", "main"], check=True, capture_output=True)
    (tmp_path / "README.md").write_text("# Demo\nNo disclaimer here.\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("do-not-commit-token-xyz\n", encoding="utf-8")
    errs = mod.verify_repo(tmp_path, embargo_terms=("do-not-commit-token-xyz",))
    joined = "\n".join(errs)
    assert "PRIOR_WORK.md" in joined
    assert "preclinical" in joined.lower()
    assert "Embargoed blocklist" in joined
