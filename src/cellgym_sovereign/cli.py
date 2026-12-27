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
        help="Compile ProtocolSpec, run local lab adapter, critique, verify EN/HI/KN brief, and log audit chain.",
    )
    p_plan.add_argument("goal", help="Natural-language research goal (EN/HI/KN).")
    p_plan.add_argument("--lang", default="en", choices=("en", "hi", "kn"))
    p_plan.add_argument("--mode", default="offline", choices=("offline", "live"))
    p_plan.add_argument(
        "--cohort",
        default=None,
        choices=("B-CPAP", "IHH-4", "TPC-1", "PC9", "random_blinded"),
    )
    p_plan.add_argument("--sop-file", default=None, help="Optional PDF/PNG/JPEG/TXT/MD SOP file for Vision 2.1 ingest.")
    p_plan.add_argument("--out", default=None, help="Optional output JSON path.")
    p_plan.add_argument("--ledger", default=None, help="Optional AuditLedger JSONL path.")
    p_plan.add_argument("--speak", action="store_true", default=False, help="Synthesize verified brief via VoiceBridge TTS gate.")

    p_serve = sub.add_parser(
        "serve",
        help="Start the FastAPI editorial UI server (requires uvicorn in [web] extra).",
    )
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true", default=False)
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


def _cmd_plan(args: argparse.Namespace) -> int:
    from cellgym_sovereign.lab.runner import LocalLabRunner
    from cellgym_sovereign.sarvam.agents import (
        EpistemicCritic,
        MultilingualBriefWriter,
        ProtocolPlanner,
    )
    from cellgym_sovereign.sarvam.client import SarvamClient, SarvamClientError
    from cellgym_sovereign.sarvam.vision_ingest import DocumentIngestError, VisionIngestService
    from cellgym_sovereign.sarvam.voice_bridge import UnverifiedSpeechBlockedError, VoiceBridge
    from cellgym_sovereign.security.audit_ledger import AuditLedger, hash_json_artifact
    from cellgym_sovereign.security.privacy_gate import EgressBlockedError

    cfg = SovereignConfig.from_env()
    if args.mode == "live":
        missing = cfg.missing_live_env_vars()
        if missing:
            print(
                f"error: live mode requires env vars: {', '.join(missing)}",
                file=sys.stderr,
            )
            return 2

    ledger = AuditLedger(args.ledger) if args.ledger else None
    client = SarvamClient(cfg, audit_ledger=ledger, session_id="cli-plan")
    goal_text: str = args.goal
    sop_meta: dict[str, object] | None = None
    if args.sop_file:
        try:
            ingested = VisionIngestService(cfg).ingest(args.sop_file, mode=args.mode)
        except (DocumentIngestError, EgressBlockedError) as exc:
            print(f"error: SOP ingest failed: {exc}", file=sys.stderr)
            return 2
        goal_text = f"{goal_text}\n{ingested.protocol.goal_summary}"
        sop_meta = {
            "source_path": ingested.source_path,
            "mode": ingested.mode,
            "job_status": ingested.job_status,
            "source_block_ids": list(ingested.source_block_ids[:10]),
        }

    planner = ProtocolPlanner(client)
    critic = EpistemicCritic(client)
    writer = MultilingualBriefWriter(client)
    runner = LocalLabRunner()

    try:
        protocol, planner_model, planner_mode = planner.plan(
            goal_text,
            language=args.lang,
            cohort_hint=args.cohort,
            mode=args.mode,
        )
        trajectory = runner.run(protocol)
        critique = critic.critique(protocol, trajectory, mode=args.mode)
        brief = writer.write(trajectory, language=args.lang, mode=args.mode)
    except (EgressBlockedError, SarvamClientError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    tts_out: dict[str, object] | None = None
    if args.speak:
        try:
            lang_map = {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}
            tts_res = VoiceBridge(cfg).synthesize(
                brief.text,
                verdict=brief.verdict,
                language_code=lang_map.get(args.lang, "en-IN"),
                mode=args.mode,
            )
            tts_out = tts_res.model_dump()
        except UnverifiedSpeechBlockedError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if ledger is not None:
        ledger.record_interaction(
            session_id="cli-plan",
            request_hash=hash_json_artifact({"goal": args.goal, "cohort": args.cohort, "lang": args.lang}),
            event_type="plan_completed",
            trajectory_sha256=trajectory.trajectory_sha256,
            claim_verdict=brief.verdict.status,
            model_meta={"planner_model": planner_model, "backend_mode": planner_mode},
        )

    bundle = {
        "disclaimer": (
            "Preclinical research and experimental-prioritization output; "
            "not clinical, diagnostic, or treatment guidance."
        ),
        "backend_mode": planner_mode,
        "planner_model": planner_model,
        "sop_ingest": sop_meta,
        "protocol": protocol.model_dump(),
        "trajectory": trajectory.model_dump(),
        "critique": critique.model_dump(),
        "brief": {
            "text": brief.text,
            "language": brief.language,
            "model_slug": brief.model_slug,
            "backend_mode": brief.backend_mode,
        },
        "claim_verdict": brief.verdict.to_dict(),
        "tts": tts_out,
    }
    rendered = json.dumps(bundle, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote {out_path}")
    else:
        print(rendered)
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
        return _cmd_plan(args)
    if args.command == "serve":
        try:
            import importlib

            uvicorn = importlib.import_module("uvicorn")
        except ImportError:
            print(
                "error: uvicorn is not installed; install with `uv pip install -e .[web]`.",
                file=sys.stderr,
            )
            return 2
        uvicorn.run(
            "cellgym_sovereign.web.app:app",
            host=args.host,
            port=args.port,
            reload=bool(args.reload),
        )
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
