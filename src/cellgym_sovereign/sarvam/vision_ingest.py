"""Vision 2.1 Document AI adapter using the 2-call ``/doc-ai/v1/job/digitise`` contract.

Enforces pre-egress file checks (PDF/PNG/JPEG, <= 200 MB, <= 10 pages, PII scan)
and provides a deterministic offline fallback parser for text SOPs such as
``fixtures/sample_protocols/tpc1_preclinical_sop.txt``. Never uses any retired
legacy digitization endpoint.
"""

from __future__ import annotations

import io
import json
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from cellgym_sovereign.config import DEFAULT_DOC_AI_PATH, SovereignConfig
from cellgym_sovereign.schemas import (
    SUPPORTED_ASSAYS,
    SUPPORTED_COHORTS,
    SUPPORTED_COMPOUNDS,
    ProtocolSpec,
    RedactionReceipt,
)
from cellgym_sovereign.security.privacy_gate import PrivacyGate, PrivacyGateConfig

ALLOWED_SUFFIXES = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".txt", ".md"})
MAX_DOCUMENT_BYTES = 200 * 1024 * 1024
MAX_DOCUMENT_PAGES = 10

_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?![sA-Za-z])")
_BUDGET_RE = re.compile(r"(?i)(?:budget[^0-9]{0,20}|\$)(\d{2,6}(?:\.\d+)?)")
_MAX_STEPS_RE = re.compile(r"(?i)max[_\s-]*steps\s*[:=]\s*(\d+)")
_DOSE_RANGE_RE = re.compile(r"(?i)dose\s+range\s*[:=]\s*(\d+(?:\.\d+)?)\s*(?:to|-)\s*(\d+(?:\.\d+)?)")


class DocumentIngestError(RuntimeError):
    """Raised when Document AI validation, submission, polling, or parsing fails."""


class DocumentBlock(BaseModel):
    """Single extracted text block with source ID, confidence, and optional normalized bbox."""

    model_config = ConfigDict(frozen=True)

    block_id: str
    text: str
    confidence: float | None = None
    page: int = 1
    bbox_norm: tuple[float, float, float, float] | None = None


class VisionIngestResult(BaseModel):
    """Structured result from Vision 2.1 digitization or local SOP parsing."""

    model_config = ConfigDict(frozen=True)

    source_path: str
    mode: Literal["live_vision_2_1", "offline_local_parser"]
    job_status: str
    blocks: tuple[DocumentBlock, ...]
    protocol: ProtocolSpec
    source_block_ids: tuple[str, ...]
    pii_warnings: tuple[str, ...] = ()
    receipt: RedactionReceipt


def _estimate_pdf_pages(raw_bytes: bytes) -> int:
    count = len(_PDF_PAGE_RE.findall(raw_bytes))
    return max(1, count)


_MAX_ZIP_MEMBER_BYTES = 10 * 1024 * 1024
_MAX_ZIP_TOTAL_BYTES = 25 * 1024 * 1024


def _validate_download_url(download_url: str, submit_url: str) -> tuple[str, bool]:
    """Validate Vision 2.1 download_url against SSRF; return ``(url, same_origin_for_auth)``."""
    from urllib.parse import urlparse

    from cellgym_sovereign.config import extract_https_host

    dl_host = extract_https_host(download_url)
    if not dl_host:
        raise DocumentIngestError(
            "Vision 2.1 download_url blocked: must be a public HTTPS URL with no userinfo or private/loopback IP."
        )
    sub_parsed = urlparse(submit_url)
    sub_host = (sub_parsed.hostname or "").lower()
    same_origin = bool(sub_host and dl_host == sub_host and sub_parsed.scheme.lower() == "https")
    return download_url.strip(), same_origin


def _extract_blocks_from_zip(zip_bytes: bytes) -> tuple[DocumentBlock, ...]:
    blocks: list[DocumentBlock] = []
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            names = [n for n in zf.namelist() if not n.startswith("__") and ".." not in n]
            total_uncompressed = 0
            for info in zf.infolist():
                if info.file_size > _MAX_ZIP_MEMBER_BYTES:
                    raise DocumentIngestError("Document AI output zip member exceeds 10 MB safety limit.")
                total_uncompressed += info.file_size
                if total_uncompressed > _MAX_ZIP_TOTAL_BYTES:
                    raise DocumentIngestError("Document AI output zip exceeds 25 MB total extracted size limit.")
            manifest_name = next((n for n in names if n.lower().endswith("manifest.json")), None)
            if manifest_name is None:
                manifest_name = next((n for n in names if n.lower().endswith(".json")), None)
            if manifest_name is None:
                raise DocumentIngestError("Document AI output zip missing manifest JSON.")
            raw_manifest = zf.read(manifest_name)
            if len(raw_manifest) > _MAX_ZIP_MEMBER_BYTES:
                raise DocumentIngestError("Document AI manifest exceeds 10 MB safety limit.")
            manifest = json.loads(raw_manifest.decode("utf-8"))
            raw_blocks = manifest.get("blocks") or []
            if not raw_blocks and isinstance(manifest.get("pages"), list):
                for page_obj in manifest["pages"]:
                    pno = int(page_obj.get("page", 1))
                    for blk in page_obj.get("blocks") or []:
                        raw_blocks.append({**blk, "page": blk.get("page", pno)})
            for idx, blk in enumerate(raw_blocks, start=1):
                raw_bbox = blk.get("bbox_norm") or blk.get("bbox")
                bbox: tuple[float, float, float, float] | None = None
                if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) == 4:
                    bbox = (
                        float(raw_bbox[0]),
                        float(raw_bbox[1]),
                        float(raw_bbox[2]),
                        float(raw_bbox[3]),
                    )
                conf = blk.get("confidence")
                blocks.append(
                    DocumentBlock(
                        block_id=str(blk.get("id") or blk.get("block_id") or f"b{idx}"),
                        text=str(blk.get("text") or "").strip(),
                        confidence=float(conf) if conf is not None else None,
                        page=int(blk.get("page", 1)),
                        bbox_norm=bbox,
                    )
                )
    except zipfile.BadZipFile as exc:
        raise DocumentIngestError(f"Invalid Document AI output zip: {exc}") from exc
    return tuple(blocks)


def parse_protocol_text_locally(
    text: str,
    *,
    planner_mode: Literal["live_token_factory", "offline_stub"] = "offline_stub",
) -> ProtocolSpec:
    """Deterministically compile SOP text into a schema-bounded :class:`ProtocolSpec`."""
    low = text.lower()
    cohort = next((c for c in SUPPORTED_COHORTS if c.lower() in low), "TPC-1")
    candidates = [c for c in SUPPORTED_COMPOUNDS if c.lower() in low]
    if not candidates:
        candidates = ["NVP-BHG712", "dmso_vehicle"]
    include_control = "dmso_vehicle" in candidates or "vehicle control" in low
    if include_control and "dmso_vehicle" not in candidates and len(candidates) < 8:
        candidates.append("dmso_vehicle")

    assay = next((a for a in SUPPORTED_ASSAYS if a.lower() in low), "TARGETED_PANEL_50")
    budget_match = _BUDGET_RE.search(text)
    budget_usd = float(budget_match.group(1)) if budget_match else 3000.0
    budget_usd = max(100.0, min(20000.0, budget_usd))

    steps_match = _MAX_STEPS_RE.search(text)
    max_steps = int(steps_match.group(1)) if steps_match else 6
    max_steps = max(1, min(12, max_steps))

    dose_min, dose_max = 0.1, 0.8
    dose_match = _DOSE_RANGE_RE.search(text)
    if dose_match:
        d1, d2 = float(dose_match.group(1)), float(dose_match.group(2))
        dose_min = max(0.0, min(1.0, min(d1, d2)))
        dose_max = max(0.05, min(1.0, max(d1, d2)))

    first_line = next(
        (ln.strip("#> -") for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(">")),
        "Preclinical SOP protocol",
    )
    return ProtocolSpec(
        goal_summary=first_line[:300],
        cohort=cohort,  # type: ignore[arg-type]
        candidates=tuple(candidates[:8]),
        include_control=include_control,
        dose_min_norm=dose_min,
        dose_max_norm=dose_max,
        assay=assay,  # type: ignore[arg-type]
        budget_usd=budget_usd,
        max_steps=max_steps,
        planner_mode=planner_mode,
    )


class VisionIngestService:
    """Client for Sarvam Vision 2.1 (``/doc-ai/v1/job/digitise``) + local SOP fallback."""

    def __init__(
        self,
        config: SovereignConfig | None = None,
        *,
        privacy_gate: PrivacyGate | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or SovereignConfig.from_env()
        if "doc-digitization" in self.config.doc_ai_path.lower():
            raise DocumentIngestError(
                f"Retired Document AI path prohibited; use '{DEFAULT_DOC_AI_PATH}'."
            )
        self.privacy_gate = privacy_gate or PrivacyGate(
            PrivacyGateConfig(
                egress_mode=self.config.egress_mode,
                allowed_hosts=self.config.allowed_hosts,
            )
        )
        self._transport = transport

    def _validate_file(self, path: Path, *, page_count: int | None) -> tuple[bytes, int]:
        if not path.is_file():
            raise DocumentIngestError(f"Protocol file not found: {path}")
        suffix = path.suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise DocumentIngestError(
                f"Unsupported file type {suffix!r}; allowed: {sorted(ALLOWED_SUFFIXES)}"
            )
        raw = path.read_bytes()
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise DocumentIngestError(
                f"Document size {len(raw)} bytes exceeds 200 MB Vision 2.1 limit."
            )
        pages = page_count if page_count is not None else (_estimate_pdf_pages(raw) if suffix == ".pdf" else 1)
        if pages > MAX_DOCUMENT_PAGES:
            raise DocumentIngestError(
                f"Document has {pages} pages, exceeding the 10-page Vision 2.1 project cap."
            )
        return raw, pages

    def ingest(
        self,
        file_path: str | Path,
        *,
        mode: Literal["auto", "offline", "live"] = "auto",
        page_count: int | None = None,
        poll_interval_s: float = 0.05,
        max_polls: int = 10,
    ) -> VisionIngestResult:
        """Ingest a PDF/image via Vision 2.1 or parse text SOPs cleanly offline."""
        path = Path(file_path)
        raw_bytes, pages = self._validate_file(path, page_count=page_count)
        suffix = path.suffix.lower()

        use_offline = (
            mode == "offline"
            or suffix in {".txt", ".md"}
            or (mode == "auto" and not (self.config.vision_base_url and self.config.has_api_key and self.config.egress_mode == "sovereign_token_factory"))
        )
        if use_offline:
            if suffix not in {".txt", ".md"}:
                raise DocumentIngestError(
                    "Offline fallback supports .txt/.md SOP fixtures; configure SARVAM_VISION_BASE_URL for binary PDF/image Vision 2.1 ingest."
                )
            text = raw_bytes.decode("utf-8", errors="replace")
            sanitized, receipt = self.privacy_gate.sanitize(
                {"source": path.name, "content": text},
                destination_url="https://offline.stub.local/doc-ai",
            )
            blocks = tuple(
                DocumentBlock(block_id=f"txt-{idx}", text=ln.strip(), page=1)
                for idx, ln in enumerate(str(sanitized["content"]).splitlines(), start=1)
                if ln.strip()
            )
            protocol = parse_protocol_text_locally(str(sanitized["content"]))
            return VisionIngestResult(
                source_path=str(path),
                mode="offline_local_parser",
                job_status="completed",
                blocks=blocks,
                protocol=protocol,
                source_block_ids=tuple(b.block_id for b in blocks),
                pii_warnings=receipt.redactions_applied,
                receipt=receipt,
            )

        if not self.config.vision_base_url:
            raise DocumentIngestError("Missing SARVAM_VISION_BASE_URL for live Vision 2.1 ingest.")
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise DocumentIngestError("Missing SARVAM_API_KEY for live Vision 2.1 ingest.")

        base = self.config.vision_base_url.rstrip("/")
        submit_url = f"{base}{self.config.doc_ai_path}"
        upload_url = f"{base}/doc-ai/v1/upload"

        # Gate metadata & filename through PrivacyGate before any network upload.
        meta_payload, receipt = self.privacy_gate.redact_and_check(
            {"filename": path.name, "pages": pages, "size_bytes": len(raw_bytes)},
            destination_url=submit_url,
        )
        headers = {"Authorization": f"Bearer {api_key}", **self.config.zdr_headers()}

        with httpx.Client(transport=self._transport, timeout=self.config.request_timeout_s) as http:
            # Call 1: Upload document
            r_upload = http.post(
                upload_url,
                headers=headers,
                files={"file": (str(meta_payload["filename"]), raw_bytes)},
            )
            if r_upload.status_code >= 400:
                raise DocumentIngestError(f"Vision 2.1 upload failed: HTTP {r_upload.status_code}")
            upload_data = r_upload.json()
            file_id = str(upload_data.get("file_id") or "")
            if not file_id:
                raise DocumentIngestError("Vision 2.1 upload response missing file_id.")

            # Call 2: Submit digitise job
            r_submit = http.post(
                submit_url,
                headers={**headers, "Content-Type": "application/json"},
                json={"file_id": file_id, "output_format": "zip", "include_bbox": True},
            )
            if r_submit.status_code >= 400:
                raise DocumentIngestError(f"Vision 2.1 submit failed: HTTP {r_submit.status_code}")
            submit_data = r_submit.json()
            job_id = str(submit_data.get("job_id") or "")
            if not job_id:
                raise DocumentIngestError("Vision 2.1 submit response missing job_id.")

            status_url = f"{submit_url}/{job_id}"
            status = str(submit_data.get("status") or "queued").strip().lower()
            download_url = str(submit_data.get("download_url") or "")
            for _ in range(max_polls):
                if status in {"completed", "failed", "rejected"}:
                    break
                if poll_interval_s > 0:
                    time.sleep(poll_interval_s)
                r_poll = http.get(status_url, headers=headers)
                if r_poll.status_code >= 400:
                    raise DocumentIngestError(f"Vision 2.1 status poll failed: HTTP {r_poll.status_code}")
                poll_data: dict[str, Any] = r_poll.json()
                status = str(poll_data.get("status") or "").strip().lower()
                download_url = str(poll_data.get("download_url") or download_url)

            if status == "rejected":
                raise DocumentIngestError("Vision 2.1 job status returned 'rejected'.")
            if status != "completed":
                raise DocumentIngestError(f"Vision 2.1 job did not complete (status={status!r}).")
            if not download_url:
                raise DocumentIngestError("Vision 2.1 completed job missing download_url.")

            safe_dl_url, same_origin = _validate_download_url(download_url, submit_url)
            dl_headers = headers if same_origin else {"Accept": "application/zip, application/octet-stream"}
            r_zip = http.get(safe_dl_url, headers=dl_headers, follow_redirects=False)
            if r_zip.status_code >= 400 or (300 <= r_zip.status_code < 400):
                raise DocumentIngestError(f"Vision 2.1 download failed: HTTP {r_zip.status_code}")

        blocks = _extract_blocks_from_zip(r_zip.content)
        joined = "\n".join(b.text for b in blocks if b.text)
        sanitized_text, _ = self.privacy_gate.sanitize(joined)
        protocol = parse_protocol_text_locally(
            str(sanitized_text), planner_mode="live_token_factory"
        )
        return VisionIngestResult(
            source_path=str(path),
            mode="live_vision_2_1",
            job_status=status,
            blocks=blocks,
            protocol=protocol,
            source_block_ids=tuple(b.block_id for b in blocks),
            pii_warnings=receipt.redactions_applied,
            receipt=receipt,
        )
