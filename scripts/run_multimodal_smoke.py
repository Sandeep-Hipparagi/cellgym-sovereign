"""Optional multimodal smoke runner (Vision 2.1 PDF + Saaras V4 + Bulbul / latest TTS).

Writes redacted receipts to ``results/sarvam_eval/multimodal_smoke.json`` ONLY when
``--live`` runs against configured Sarvam multimodal URLs. Honors preview TTS embargo
strictly (never records preview codenames or private preview URLs).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.sarvam.vision_ingest import VisionIngestService
from cellgym_sovereign.sarvam.voice_bridge import VoiceBridge
from cellgym_sovereign.schemas import ClaimVerdict

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_PDF = REPO_ROOT / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.pdf"
SAMPLE_TXT = REPO_ROOT / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.txt"


def _load_dotenv_if_present() -> None:
    target = REPO_ROOT / ".env"
    if not target.is_file():
        return
    for raw in target.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ and v:
            os.environ[k] = v


def main() -> int:
    _load_dotenv_if_present()
    parser = argparse.ArgumentParser(description="Smoke-test Vision 2.1, Saaras V4, and verified TTS.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True)
    group.add_argument("--live", action="store_true", default=False)
    args = parser.parse_args()

    cfg = SovereignConfig.from_env()
    if not args.live:
        vis = VisionIngestService(cfg).ingest(SAMPLE_TXT, mode="offline")
        pdf_size = SAMPLE_PDF.stat().st_size if SAMPLE_PDF.is_file() else 0
        print(
            json.dumps(
                {
                    "mode": "offline_dry_run",
                    "sample_pdf_exists": SAMPLE_PDF.is_file(),
                    "sample_pdf_bytes": pdf_size,
                    "doc_ai_path": cfg.doc_ai_path,
                    "local_txt_cohort": vis.protocol.cohort,
                    "tts_display_name": cfg.tts_display_name,
                    "optional_env_present": {
                        "SARVAM_VISION_BASE_URL": bool(cfg.vision_base_url),
                        "SARVAM_STT_BASE_URL": bool(cfg.stt_base_url),
                        "SARVAM_TTS_BASE_URL": bool(cfg.tts_base_url),
                    },
                },
                indent=2,
            )
        )
        return 0

    missing: list[str] = []
    if not cfg.has_api_key:
        missing.append("SARVAM_API_KEY")
    if cfg.egress_mode != "sovereign_token_factory":
        missing.append("CELLGYM_EGRESS_MODE=sovereign_token_factory")
    if not (cfg.vision_base_url or cfg.stt_base_url or cfg.tts_base_url):
        missing.append(
            "at least one of SARVAM_VISION_BASE_URL, SARVAM_STT_BASE_URL, SARVAM_TTS_BASE_URL"
        )
    if missing:
        print(
            f"error: --live multimodal smoke missing required env vars: {', '.join(missing)}",
            file=sys.stderr,
        )
        return 2

    results: dict[str, Any] = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "live_multimodal_smoke",
        "disclaimer": "Preclinical research smoke receipt; zero PII or audio stored.",
        "tts_display_name": cfg.tts_display_name,
        "checks": {},
    }

    if cfg.vision_base_url and SAMPLE_PDF.is_file():
        vr = VisionIngestService(cfg).ingest(SAMPLE_PDF, mode="live")
        results["checks"]["vision_2_1"] = {
            "job_status": vr.job_status,
            "blocks_extracted": len(vr.blocks),
            "cohort": vr.protocol.cohort,
            "receipt": vr.receipt.to_dict(),
        }
    else:
        results["checks"]["vision_2_1"] = {"skipped": "SARVAM_VISION_BASE_URL or sample PDF missing"}

    if cfg.tts_base_url:
        verdict = ClaimVerdict(
            status="VERIFIED",
            language="en",
            verified_fields=("smoke",),
            discrepancies=(),
            missing_caveats=(),
            clinical_triggers=(),
            allow_tts_playback=True,
        )
        tr = VoiceBridge(cfg).synthesize(
            "Preclinical smoke check verified. Not clinical guidance.",
            verdict=verdict,
            language_code="en-IN",
            mode="live",
        )
        results["checks"]["tts"] = {
            "engine_label": tr.engine_label,
            "char_count": tr.char_count,
            "estimated_cost_inr": tr.estimated_cost_inr,
            "audio_bytes_len": tr.audio_bytes_len,
            "receipt": tr.receipt.to_dict(),
        }
    else:
        results["checks"]["tts"] = {"skipped": "SARVAM_TTS_BASE_URL missing"}

    results["checks"]["stt"] = (
        {"configured": True, "model": cfg.stt_model, "note": "Supply WAV query to run live STT."}
        if cfg.stt_base_url
        else {"skipped": "SARVAM_STT_BASE_URL missing"}
    )

    out_path = REPO_ROOT / "results" / "sarvam_eval" / "multimodal_smoke.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
