"""Verify Sarvam Year-End Hackathon compliance for cellgym-sovereign.

Checks:
1. Every git commit author and committer timestamp sits inside
   [2026-12-25T00:00:00+05:30, 2026-12-30T00:00:00+05:30).
2. Zero hardcoded API keys/secrets appear in tracked files.
3. Zero embargoed preview TTS terms/private preview URLs appear in tracked files
   (checks optional comma-separated ``EMBARGO_BLOCKLIST`` env var plus generic
   private-preview URL indicators without committing any codename).
4. ``PRIOR_WORK.md`` and preclinical-only disclaimers are present.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW_START = datetime(2026, 12, 25, 0, 0, 0, tzinfo=IST)
WINDOW_END = datetime(2026, 12, 30, 0, 0, 0, tzinfo=IST)

_SECRET_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|(?<![A-Za-z0-9])sk-(?!synth)[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{24,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{24,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])hf_(?!0{16,})[A-Za-z0-9]{20,}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])AIza[0-9A-Za-z\-_]{24,}(?![A-Za-z0-9\-_])"
)
_PREVIEW_URL_RE = re.compile(
    r"(?i)https?://[^\s\"']*(?:sarvam[^\s\"']*(?:early[-_]?access|private[-_]?preview|beta[-_]?tts)|(?:early[-_]?access|private[-_]?preview)\.sarvam\.ai)[^\s\"']*"
)
_TEXT_EXTENSIONS = frozenset(
    {
        ".py",
        ".md",
        ".toml",
        ".yaml",
        ".yml",
        ".json",
        ".jsonl",
        ".txt",
        ".html",
        ".css",
        ".js",
        ".sh",
        ".ps1",
    }
)


def check_commit_timestamps(repo_root: Path) -> list[str]:
    """Validate every commit's author and committer timestamp falls in the IST window."""
    errors: list[str] = []
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "log", "--format=%H %aI %cI %s"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        # Fresh repo with zero commits yet is valid during bootstrap before initial commit.
        stderr_low = proc.stderr.lower()
        if "does not have any commits yet" in stderr_low:
            return []
        return [f"git log failed: {proc.stderr.strip()}"]

    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(" ", 3)
        if len(parts) < 3:
            errors.append(f"Unparseable git log line: {line}")
            continue
        commit_hash, author_iso, committer_iso = parts[0], parts[1], parts[2]
        for label, ts_str in (("author", author_iso), ("committer", committer_iso)):
            dt = datetime.fromisoformat(ts_str).astimezone(IST)
            if not (WINDOW_START <= dt < WINDOW_END):
                errors.append(
                    f"Commit {commit_hash[:8]} {label} timestamp {dt.isoformat()} "
                    f"is outside [{WINDOW_START.isoformat()}, {WINDOW_END.isoformat()})."
                )
    return errors


def _iter_candidate_files(repo_root: Path) -> list[Path]:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    files: list[Path] = []
    for rel in proc.stdout.splitlines():
        rel = rel.strip()
        if not rel:
            continue
        p = repo_root / rel
        if not p.is_file():
            continue
        if p.name == "adversarial_bio_suite.jsonl":
            continue
        if p.suffix.lower() in _TEXT_EXTENSIONS or p.name in {"LICENSE", ".env.example"}:
            files.append(p)
    return files


def check_files_for_secrets_and_embargo(
    repo_root: Path,
    *,
    embargo_terms: tuple[str, ...] = (),
) -> list[str]:
    """Scan tracked/unignored text files for secrets and embargoed preview TTS tokens/URLs."""
    errors: list[str] = []
    env_terms = [t.strip().lower() for t in os.getenv("EMBARGO_BLOCKLIST", "").split(",") if t.strip()]
    blocklist = tuple({*(t.strip().lower() for t in embargo_terms if t.strip()), *env_terms})

    for path in _iter_candidate_files(repo_root):
        rel = path.relative_to(repo_root).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            errors.append(f"Unable to read {rel}: {exc}")
            continue
        if path.name != "verify_hackathon_window.py":
            if _SECRET_RE.search(text):
                errors.append(f"Potential hardcoded secret detected in {rel}.")
            if _PREVIEW_URL_RE.search(text):
                errors.append(f"Potential private preview TTS URL detected in {rel}.")
        low_text = text.lower()
        for term in blocklist:
            if term in low_text:
                errors.append(f"Embargoed blocklist term matched in {rel}.")
    return errors


def check_required_docs(repo_root: Path) -> list[str]:
    """Ensure PRIOR_WORK.md and preclinical disclaimers exist."""
    errors: list[str] = []
    prior_work = repo_root / "PRIOR_WORK.md"
    if not prior_work.is_file():
        errors.append("Missing required PRIOR_WORK.md disclosure.")
    readme = repo_root / "README.md"
    if not readme.is_file():
        errors.append("Missing required README.md.")
    else:
        content = readme.read_text(encoding="utf-8", errors="ignore").lower()
        if "preclinical" not in content:
            errors.append("README.md missing explicit preclinical disclaimer.")
    return errors


def verify_repo(
    repo_root: Path,
    *,
    embargo_terms: tuple[str, ...] = (),
) -> list[str]:
    """Run all hackathon compliance checks and return a list of errors (empty = pass)."""
    errors: list[str] = []
    errors.extend(check_commit_timestamps(repo_root))
    errors.extend(check_files_for_secrets_and_embargo(repo_root, embargo_terms=embargo_terms))
    errors.extend(check_required_docs(repo_root))
    return errors


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    errors = verify_repo(repo_root)
    if errors:
        print("HACKATHON WINDOW VERIFICATION FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(
        f"OK: cellgym-sovereign complies with hackathon window "
        f"[{WINDOW_START.isoformat()}, {WINDOW_END.isoformat()}), "
        f"secret hygiene, embargo safety, and PRIOR_WORK/disclaimer checks."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
