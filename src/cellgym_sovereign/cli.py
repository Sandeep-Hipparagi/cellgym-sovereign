"""CLI entrypoint for CellGym Sovereign (`sovereign`)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from cellgym_sovereign import __version__
from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.security.audit_ledger import verify_ledger
from cellgym_sovereign.security.scanner import scan_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sovereign",
        description="CellGym Sovereign — split-plane sovereign preclinical experimentation CLI.",
    )
    parser.add_argument("--version", action="version", version=f"cellgym-sovereign {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser(
        "scan",
        help="Scan files across PROV, CLIN, INJ, SEC, and PRIV rule families.",
    )
    p_scan.add_argument("path", nargs="?", default=".", help="File or directory to scan.")
    p_scan.add_argument("--format", dest="fmt", default="md", choices=("md", "json", "sarif"))
    p_scan.add_argument("--output", default=None, help="Optional output report path.")
    p_scan.add_argument(
        "--fail-on",
        default="none",
        choices=("none", "low", "medium", "high", "critical"),
    )

    p_audit = sub.add_parser("audit", help="Verify tamper-evident SHA-256 JSONL audit ledgers.")
    p_audit_sub = p_audit.add_subparsers(dest="audit_command", required=True)
    p_verify = p_audit_sub.add_parser("verify", help="Verify hash chain integrity (exit 0/2).")
    p_verify.add_argument("ledger_path", help="Path to audit_ledger.jsonl.")

    sub.add_parser(
        "verify-window",
        help="Run hackathon date-window, secret, and embargo compliance checks.",
    )

    p_plan = sub.add_parser(
        "plan",
        help="Compile a preclinical ProtocolSpec from natural language (live client arrives Milestone 2).",
    )
    p_plan.add_argument("goal", help="Natural-language research goal (EN/HI/KN).")

    sub.add_parser(
        "serve",
        help="Start the FastAPI editorial UI server (arrives Milestone 3).",
    )
    return parser


def _cmd_scan(args: argparse.Namespace) -> int:
    try:
        report = scan_path(args.path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.fmt == "json":
        rendered = json.dumps(report.to_dict(), indent=2) + "\n"
    elif args.fmt == "sarif":
        rendered = json.dumps(report.to_sarif(), indent=2) + "\n"
    else:
        rendered = report.to_markdown()

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"Wrote {out_path} ({len(report.findings)} findings across {report.files_scanned} files)")
    else:
        print(rendered, end="")

    return 2 if report.fails_threshold(args.fail_on) else 0


def _cmd_audit(args: argparse.Namespace) -> int:
    if args.audit_command != "verify":
        return 2
    res = verify_ledger(args.ledger_path)
    print(json.dumps(res.to_dict(), indent=2))
    return 0 if res.ok else 2


def _cmd_verify_window() -> int:
    repo_root = Path.cwd()
    script_path = repo_root / "scripts" / "verify_hackathon_window.py"
    if not script_path.is_file():
        print(f"error: script not found at {script_path}", file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location("verify_hackathon_window", script_path)
    if spec is None or spec.loader is None:
        return 2
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    errors = mod.verify_repo(repo_root)
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        return 2
    print("OK: hackathon window, secret hygiene, embargo safety, and disclosures verified.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "scan":
        return _cmd_scan(args)
    if args.command == "audit":
        return _cmd_audit(args)
    if args.command == "verify-window":
        return _cmd_verify_window()
    if args.command == "plan":
        cfg = SovereignConfig.from_env()
        missing = cfg.missing_live_env_vars()
        print(
            "error: live Sarvam Token Factory planner lands in Milestone 2 "
            f"(missing env: {', '.join(missing) or 'none'}).",
            file=sys.stderr,
        )
        return 2
    if args.command == "serve":
        print("error: FastAPI editorial UI server lands in Milestone 3.", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
