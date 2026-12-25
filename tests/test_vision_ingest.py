"""Mocked HTTP tests for Vision 2.1 Document AI (/doc-ai/v1/job/digitise)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.sarvam.vision_ingest import (
    MAX_DOCUMENT_BYTES,
    DocumentIngestError,
    VisionIngestService,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_manifest_zip() -> bytes:
    buf = io.BytesIO()
    manifest = {
        "blocks": [
            {
                "id": "b1",
                "page": 1,
                "text": "Cohort: TPC-1",
                "confidence": 0.98,
                "bbox_norm": [0.1, 0.1, 0.5, 0.2],
            },
            {
                "id": "b2",
                "page": 1,
                "text": "Candidates: NVP-BHG712, dmso_vehicle. Budget: $2500. max_steps: 5",
                "confidence": 0.95,
                "bbox_norm": [0.1, 0.25, 0.9, 0.4],
            },
        ]
    }
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
    return buf.getvalue()


def _vis_cfg() -> SovereignConfig:
    return SovereignConfig(
        egress_mode="sovereign_token_factory",
        vision_base_url="https://doc.sarvam.invalid",
        allowed_hosts=("doc.sarvam.invalid",),
    )


def test_local_text_sop_fallback() -> None:
    sop_path = REPO_ROOT / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.txt"
    svc = VisionIngestService()
    res = svc.ingest(sop_path, mode="offline")
    assert res.mode == "offline_local_parser"
    assert res.protocol.cohort == "TPC-1"
    assert "NVP-BHG712" in res.protocol.candidates
    assert "dmso_vehicle" in res.protocol.candidates
    assert res.protocol.budget_usd == 3000.0
    assert res.protocol.max_steps == 6
    assert len(res.source_block_ids) > 0


def test_two_call_digitise_contract_and_zip_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    pdf_path = tmp_path / "sop.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj<< /Type /Page >>endobj\n%%EOF")
    seen_paths: list[str] = []
    zip_bytes = _make_manifest_zip()

    def handler(req: httpx.Request) -> httpx.Response:
        seen_paths.append(req.url.path)
        if req.url.path == "/doc-ai/v1/upload":
            return httpx.Response(200, json={"file_id": "file-123"})
        if req.url.path == "/doc-ai/v1/job/digitise":
            return httpx.Response(200, json={"job_id": "job-456", "status": "queued"})
        if req.url.path == "/doc-ai/v1/job/digitise/job-456":
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "download_url": "https://doc.sarvam.invalid/doc-ai/v1/download/job-456.zip",
                },
            )
        if req.url.path == "/doc-ai/v1/download/job-456.zip":
            return httpx.Response(200, content=zip_bytes)
        return httpx.Response(404)

    svc = VisionIngestService(_vis_cfg(), transport=httpx.MockTransport(handler))
    res = svc.ingest(pdf_path, mode="live", poll_interval_s=0.0)
    assert seen_paths == [
        "/doc-ai/v1/upload",
        "/doc-ai/v1/job/digitise",
        "/doc-ai/v1/job/digitise/job-456",
        "/doc-ai/v1/download/job-456.zip",
    ]
    assert res.mode == "live_vision_2_1"
    assert res.source_block_ids == ("b1", "b2")
    assert res.blocks[0].confidence == 0.98
    assert res.blocks[0].bbox_norm == (0.1, 0.1, 0.5, 0.2)
    assert res.protocol.cohort == "TPC-1"
    assert res.protocol.budget_usd == 2500.0


def test_rejected_status_and_caps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    pdf_path = tmp_path / "sop.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj<< /Type /Page >>endobj\n%%EOF")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/doc-ai/v1/upload":
            return httpx.Response(200, json={"file_id": "file-1"})
        if req.url.path == "/doc-ai/v1/job/digitise":
            return httpx.Response(200, json={"job_id": "job-rej", "status": "rejected"})
        return httpx.Response(404)

    svc = VisionIngestService(_vis_cfg(), transport=httpx.MockTransport(handler))
    with pytest.raises(DocumentIngestError, match="rejected"):
        svc.ingest(pdf_path, mode="live", poll_interval_s=0.0)

    with pytest.raises(DocumentIngestError, match="10-page"):
        svc.ingest(pdf_path, mode="live", page_count=11)

    # Retired path strictly refused
    with pytest.raises(ValueError, match="Retired Document AI path"):
        monkeypatch.setenv("SARVAM_DOC_AI_PATH", "/doc-digitization/job/v1")
        SovereignConfig.from_env()
    assert MAX_DOCUMENT_BYTES == 200 * 1024 * 1024
