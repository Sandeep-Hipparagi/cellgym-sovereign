"""FastAPI backend for CellGym Sovereign (local uvicorn & Vercel ASGI compatible)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from cellgym_sovereign import __version__
from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.lab.runner import LocalLabRunner
from cellgym_sovereign.sarvam.agents import (
    EpistemicCritic,
    MultilingualBriefWriter,
    ProtocolPlanner,
    SecurityExplainer,
)
from cellgym_sovereign.sarvam.client import SarvamClient, SarvamClientError
from cellgym_sovereign.sarvam.vision_ingest import (
    ALLOWED_SUFFIXES,
    DocumentIngestError,
    VisionIngestService,
)
from cellgym_sovereign.sarvam.voice_bridge import (
    UnverifiedSpeechBlockedError,
    VoiceBridge,
)
from cellgym_sovereign.schemas import EgressMode, LanguageCode
from cellgym_sovereign.security.audit_ledger import (
    AuditLedger,
    hash_json_artifact,
    verify_ledger,
)
from cellgym_sovereign.security.privacy_gate import (
    EgressBlockedError,
    PrivacyGate,
    PrivacyGateConfig,
)
from cellgym_sovereign.security.scanner import ScanReport, scan_text
from cellgym_sovereign.verification.claim_verifier import verify_brief

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "index.html"
_CACHED_INDEX_HTML: str | None = (
    TEMPLATE_PATH.read_text(encoding="utf-8") if TEMPLATE_PATH.exists() else None
)
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_MAX_WEB_UPLOAD_BYTES = 5 * 1024 * 1024
_CSP_HEADER = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self' blob: data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'self'"
)
_PRECLINICAL_NOTE = (
    "Preclinical research and experimental-prioritization tool only; "
    "not clinical, diagnostic, or treatment guidance."
)

# Server-side cache preventing callers from spoofing allow_tts_playback=True on /api/copilot/speak.
_VERIFIED_SPEECH_LOCK = threading.Lock()
_VERIFIED_SPEECH_HASHES: dict[str, str] = {}

app = FastAPI(title="CellGym Sovereign", version=__version__)


def _active_ledger_path() -> Path:
    override = os.getenv("CELLGYM_AUDIT_LEDGER_PATH", "").strip()
    if override:
        return Path(override)
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return Path(tempfile.gettempdir()) / "cellgym_sovereign_ledger.jsonl"
    return _REPO_ROOT / "results" / "demos" / "web_audit_ledger.jsonl"


def _ledger() -> AuditLedger:
    return AuditLedger(_active_ledger_path())


def _brief_sha(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _register_verified_brief(text: str, lang: str) -> None:
    with _VERIFIED_SPEECH_LOCK:
        if len(_VERIFIED_SPEECH_HASHES) >= 256:
            _VERIFIED_SPEECH_HASHES.pop(next(iter(_VERIFIED_SPEECH_HASHES)))
        _VERIFIED_SPEECH_HASHES[_brief_sha(text)] = lang


@app.middleware("http")
async def _security_headers(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = _CSP_HEADER
    return response


class PrivacyPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)


class CopilotRunRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    lang: LanguageCode = "en"
    cohort: Literal["PC9", "B-CPAP", "IHH-4", "TPC-1", "random_blinded"] = "PC9"
    egress_mode_requested: EgressMode = "airgapped_only"
    sop_text: str | None = Field(default=None, max_length=20000)
    force_hallucinated_claim: bool = False


class SopUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=128)
    content_base64: str = Field(..., min_length=1, max_length=7_000_000)


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10000)
    lang: LanguageCode = "en"
    claim_verdict: dict[str, Any] | None = None


class ScanRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=20000)
    filename: str = Field(default="input.txt", min_length=1, max_length=128)
    explain_with_sarvam: bool = False


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    if _CACHED_INDEX_HTML is None:
        raise HTTPException(status_code=500, detail="UI template not found.")
    return HTMLResponse(_CACHED_INDEX_HTML)


@app.get("/api/health")
def health() -> dict[str, Any]:
    cfg = SovereignConfig.from_env()
    live_ready = len(cfg.missing_live_env_vars()) == 0
    ledger_path = _active_ledger_path()
    audit_ok = verify_ledger(ledger_path).ok if ledger_path.is_file() else True
    eval_dir = _REPO_ROOT / "results" / "sarvam_eval"
    live_eval_present = eval_dir.is_dir() and any(eval_dir.glob("*.json"))
    return {
        "status": "ok",
        "version": __version__,
        "egress_mode": cfg.egress_mode,
        "sarvam_mode": "live" if live_ready else "offline_stub",
        "tts_display_name": cfg.tts_display_name,
        "audit_chain_ok": audit_ok,
        "live_eval_present": live_eval_present,
        "disclaimer": _PRECLINICAL_NOTE,
    }


@app.post("/api/privacy/preview")
def privacy_preview(req: PrivacyPreviewRequest) -> dict[str, Any]:
    cfg = SovereignConfig.from_env()
    gate = PrivacyGate(PrivacyGateConfig(egress_mode=cfg.egress_mode, allowed_hosts=cfg.allowed_hosts))
    sanitized, receipt = gate.sanitize({"text": req.text})
    return {
        "sanitized_text": str(sanitized["text"]),
        "receipt": receipt.to_dict(),
        "disclaimer": _PRECLINICAL_NOTE,
    }


@app.post("/api/copilot/run")
def copilot_run(req: CopilotRunRequest) -> dict[str, Any]:
    cfg = SovereignConfig.from_env()
    live_ready = len(cfg.missing_live_env_vars()) == 0

    egress_notice: str | None = None
    run_mode: Literal["offline", "live"] = "offline"
    if req.egress_mode_requested == "sovereign_token_factory":
        if cfg.egress_mode != "sovereign_token_factory":
            egress_notice = (
                "Server policy CELLGYM_EGRESS_MODE=airgapped_only overrides UI toggle; "
                "ran locally in offline_stub mode with zero external egress."
            )
        elif not live_ready:
            egress_notice = (
                f"Live Sarvam Token Factory missing ({', '.join(cfg.missing_live_env_vars())}); "
                "ran in offline_stub mode."
            )
        else:
            run_mode = "live"

    gate = PrivacyGate(PrivacyGateConfig(egress_mode=cfg.egress_mode, allowed_hosts=cfg.allowed_hosts))
    sanitized_goal, redaction_receipt = gate.sanitize(
        {"query": req.query, "sop_text": req.sop_text or ""}
    )
    safe_goal = str(sanitized_goal["query"])
    if req.sop_text:
        safe_goal = f"{safe_goal}\n{sanitized_goal['sop_text']}"

    try:
        ledger = _ledger()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"Audit ledger error: {exc}") from exc

    client = SarvamClient(cfg, privacy_gate=gate, audit_ledger=ledger, session_id="web-copilot")
    planner = ProtocolPlanner(client)
    critic = EpistemicCritic(client)
    writer = MultilingualBriefWriter(client)
    runner = LocalLabRunner()

    try:
        protocol, planner_model, backend_mode = planner.plan(
            safe_goal,
            language=req.lang,
            cohort_hint=req.cohort,
            mode=run_mode,
        )
        trajectory = runner.run(protocol)
        critique = critic.critique(protocol, trajectory, mode=run_mode)
        brief_res = writer.write(trajectory, language=req.lang, mode=run_mode)
    except (EgressBlockedError, SarvamClientError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    brief_text = brief_res.text
    hallucination_injected = False
    if req.force_hallucinated_claim:
        hallucination_injected = True
        fake_fc = round(trajectory.gpnmb_fc + 3.25, 3)
        brief_text = (
            f"Preclinical briefing ({trajectory.backend}, not clinical guidance) on {trajectory.cohort}: "
            f"GPNMB FC {fake_fc:.3f}x, CAR-T killing {trajectory.car_t_killing:.4f}, "
            f"viability {trajectory.viability:.4f}, budget saved {trajectory.budget_saved_pct:.2f}%."
        )
        verdict = verify_brief(brief_text, trajectory, language=req.lang)
    else:
        verdict = brief_res.verdict

    if verdict.allow_tts_playback and verdict.status == "VERIFIED":
        _register_verified_brief(brief_text, req.lang)

    ledger.record_interaction(
        session_id="web-copilot",
        request_hash=hash_json_artifact({"query": safe_goal, "cohort": req.cohort, "lang": req.lang}),
        event_type="copilot_run",
        redaction_receipt=redaction_receipt,
        model_meta={"planner_model": planner_model, "backend_mode": backend_mode},
        trajectory_sha256=trajectory.trajectory_sha256,
        claim_verdict=verdict.status,
    )

    return {
        "disclaimer": _PRECLINICAL_NOTE,
        "egress_mode_effective": cfg.egress_mode,
        "egress_notice": egress_notice,
        "backend_mode": backend_mode,
        "planner_model": planner_model,
        "hallucination_injected": hallucination_injected,
        "redaction_receipt": redaction_receipt.to_dict(),
        "protocol": protocol.model_dump(),
        "trajectory": trajectory.model_dump(),
        "candidate_provenance": trajectory.candidate_provenance,
        "critique": critique.model_dump(),
        "brief": {
            "text": brief_text,
            "language": req.lang,
            "model_slug": brief_res.model_slug,
            "backend_mode": brief_res.backend_mode,
        },
        "claim_verdict": verdict.to_dict(),
        "tts_display_name": cfg.tts_display_name,
    }


@app.post("/api/copilot/sop-upload")
def copilot_sop_upload(req: SopUploadRequest) -> dict[str, Any]:
    suffix = Path(req.filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file extension {suffix!r}; allowed: {sorted(ALLOWED_SUFFIXES)}",
        )
    try:
        raw_bytes = base64.b64decode(req.content_base64, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid base64 upload content.") from exc
    if len(raw_bytes) > _MAX_WEB_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Web upload exceeds 5 MB demo limit.")

    cfg = SovereignConfig.from_env()
    with tempfile.TemporaryDirectory(prefix="sovereign_sop_") as tmp:
        safe_name = Path(req.filename).name
        target = Path(tmp) / safe_name
        target.write_bytes(raw_bytes)
        mode: Literal["offline", "live"] = (
            "live"
            if (suffix in {".pdf", ".png", ".jpg", ".jpeg"} and cfg.vision_base_url and cfg.has_api_key and cfg.egress_mode == "sovereign_token_factory")
            else "offline"
        )
        try:
            res = VisionIngestService(cfg).ingest(target, mode=mode)
        except (DocumentIngestError, EgressBlockedError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "mode": res.mode,
        "job_status": res.job_status,
        "protocol": res.protocol.model_dump(),
        "source_block_ids": list(res.source_block_ids[:20]),
        "pii_warnings": list(res.pii_warnings),
        "receipt": res.receipt.to_dict(),
    }


@app.post("/api/copilot/speak")
def copilot_speak(req: SpeakRequest) -> dict[str, Any]:
    cfg = SovereignConfig.from_env()
    # Ignore any caller-supplied claim_verdict; require server-side verification cache match.
    with _VERIFIED_SPEECH_LOCK:
        cached_lang = _VERIFIED_SPEECH_HASHES.get(_brief_sha(req.text))
    if cached_lang is None:
        raise HTTPException(
            status_code=403,
            detail="Speech playback blocked: text has no verified server-side ClaimVerdict receipt.",
        )
    # Double-check clinical safety gate on text before speech output.
    clin_findings = [
        f for f in scan_text(req.text, virtual_path="brief.txt", source_kind="report")
        if f.rule_id in {"CLIN-001", "CLIN-002"}
    ]
    if clin_findings:
        raise HTTPException(status_code=403, detail="Speech playback blocked: clinical claim detected.")

    from cellgym_sovereign.schemas import ClaimVerdict

    server_verdict = ClaimVerdict(
        status="VERIFIED",
        language=req.lang,
        verified_fields=("server_cache",),
        discrepancies=(),
        missing_caveats=(),
        clinical_triggers=(),
        allow_tts_playback=True,
    )
    lang_map = {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}
    live_tts = bool(
        cfg.tts_base_url and cfg.has_api_key and cfg.egress_mode == "sovereign_token_factory"
    )
    try:
        tts_res = VoiceBridge(cfg).synthesize(
            req.text,
            verdict=server_verdict,
            language_code=lang_map.get(req.lang, "en-IN"),
            mode="live" if live_tts else "offline",
        )
    except UnverifiedSpeechBlockedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "tts": tts_res.model_dump(),
        "tts_display_name": cfg.tts_display_name,
        "disclaimer": _PRECLINICAL_NOTE,
    }


@app.post("/api/scan")
def run_scan(req: ScanRequest) -> dict[str, Any]:
    findings = scan_text(req.content, virtual_path=Path(req.filename).name)
    report = ScanReport(
        target=Path(req.filename).name,
        files_scanned=1,
        scan_ms=0.1,
        findings=tuple(findings),
    )
    remediation: dict[str, Any] | None = None
    if req.explain_with_sarvam:
        cfg = SovereignConfig.from_env()
        client = SarvamClient(cfg)
        mode: Literal["offline", "live"] = (
            "live" if len(cfg.missing_live_env_vars()) == 0 else "offline"
        )
        remediation = SecurityExplainer(client).explain(findings, mode=mode)
    return {
        "summary": report.summary(),
        "findings": [f.to_dict() for f in report.findings],
        "sarif": report.to_sarif(),
        "remediation": remediation,
        "disclaimer": _PRECLINICAL_NOTE,
    }


@app.get("/api/audit/status")
def audit_status() -> dict[str, Any]:
    path = _active_ledger_path()
    if not path.is_file():
        return {
            "ok": True,
            "path": str(path.name),
            "entry_count": 0,
            "tail_hash": "0" * 64,
            "entries": [],
        }
    check = verify_ledger(path)
    entries: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return {
        "ok": check.ok,
        "path": str(path.name),
        "entry_count": check.entries_checked,
        "tail_hash": check.head_hash,
        "first_bad_seq": check.first_bad_seq,
        "reason": check.reason,
        "entries": entries[-25:],
    }


@app.get("/api/benchmarks")
def benchmarks() -> dict[str, Any]:
    fixture_path = _REPO_ROOT / "fixtures" / "adversarial_bio_suite.jsonl"
    fixture_counts: dict[str, int] = {}
    if fixture_path.is_file():
        for line in fixture_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            comp = str(json.loads(line).get("component", "unknown"))
            fixture_counts[comp] = fixture_counts.get(comp, 0) + 1

    eval_dir = _REPO_ROOT / "results" / "sarvam_eval"
    live_reports: list[dict[str, Any]] = []
    if eval_dir.is_dir():
        for jf in sorted(eval_dir.glob("*.json")):
            try:
                live_reports.append(json.loads(jf.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue

    return {
        "disclaimer": _PRECLINICAL_NOTE,
        "fixture_self_check": {
            "label": "fixture_self_check",
            "note": "Hand-authored deterministic regression fixtures validating implementation logic (not general live-LLM accuracy).",
            "counts_by_component": fixture_counts,
            "total_cases": sum(fixture_counts.values()),
        },
        "live_token_factory_eval": {
            "present": len(live_reports) > 0,
            "message": None
            if live_reports
            else "Not yet run — execute scripts/run_sarvam_eval.py --live with SARVAM_TOKEN_FACTORY_BASE_URL set.",
            "reports": live_reports,
        },
    }
