"""Regression tests for deep security, privacy, bug, and web-hardening audit fixes."""

from __future__ import annotations

import base64
import json
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from cellgym_sovereign.config import SovereignConfig, _parse_optional_tariffs, extract_https_host
from cellgym_sovereign.lab.runner import LocalLabRunner
from cellgym_sovereign.sarvam.agents import ProtocolPlanner
from cellgym_sovereign.sarvam.client import SarvamClient, SarvamClientError
from cellgym_sovereign.sarvam.vision_ingest import DocumentIngestError, _validate_download_url
from cellgym_sovereign.schemas import ProtocolSpec, TrajectorySummary
from cellgym_sovereign.security.audit_ledger import AuditLedger, verify_ledger
from cellgym_sovereign.security.privacy_gate import PrivacyGate, is_proprietary_smiles
from cellgym_sovereign.security.scanner import scan_text
from cellgym_sovereign.verification.claim_verifier import verify_brief
from cellgym_sovereign.web.app import app, issue_speech_receipt, verify_speech_receipt


def test_sec01_vision_download_url_ssrf_and_auth_scope() -> None:
    submit_url = "https://api.sarvam.ai/doc-ai/v1/job/digitise"
    for bad in (
        "http://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/out.zip",
        "https://user:pass@api.sarvam.ai/out.zip",
        "https://[::ffff:127.0.0.1]/out.zip",
        "http://api.sarvam.ai/out.zip",
    ):
        with pytest.raises(DocumentIngestError):
            _validate_download_url(bad, submit_url)

    _, same = _validate_download_url("https://api.sarvam.ai/out.zip", submit_url)
    assert same is True
    _, cross = _validate_download_url("https://storage.example.org/out.zip", submit_url)
    assert cross is False


def test_sec07_extract_https_host_blocks_private_ips_and_userinfo() -> None:
    assert extract_https_host("https://api.sarvam.ai/v2") == "api.sarvam.ai"
    for bad in (
        "https://10.0.0.1/v2",
        "https://192.168.1.5/v2",
        "https://169.254.169.254/v2",
        "https://127.0.0.1/v2",
        "https://localhost/v2",
        "https://[::1]/v2",
        "https://user@api.sarvam.ai/v2",
    ):
        assert extract_https_host(bad) is None


def test_sec02_privacy_gate_zero_width_jwt_basic_urlencoded_and_indic_pii() -> None:
    gate = PrivacyGate()
    sample = (
        "key=" + "sk" + "-\u200b1234567890abcdefghijklmn "
        "jwt=" + "eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmno "
        "hdr=" + "Basic " + "dXNlcjpzZWNyZXRwYXNzd29yZA== "
        "enc=" + "Bearer" + "%20tokentokentoken12345 "
        "phone=९८७६५४३२१०"
    )
    sanitized, receipt = gate.sanitize(sample)
    assert isinstance(sanitized, str)
    assert "1234567890abcdefghijklmn" not in sanitized
    assert "eyJhbGciOiJIUzI1NiJ9" not in sanitized
    assert "dXNlcjpzZWNyZXRwYXNzd29yZA==" not in sanitized
    assert "tokentokentoken12345" not in sanitized
    assert "९८७६५४३२१०" not in sanitized
    assert "API_SECRET" in receipt.redactions_applied


def test_sec04_concurrent_audit_ledger_instances_stay_intact(tmp_path: Path) -> None:
    ledger_path = tmp_path / "concurrent.jsonl"
    errors: list[Exception] = []

    def worker(i: int) -> None:
        try:
            AuditLedger(ledger_path).append(
                "test_event",
                session_id=f"s-{i}",
                payload={"idx": i},
                request_hash=f"h-{i}",
            )
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    report = verify_ledger(ledger_path)
    assert report.ok is True
    assert report.entries_checked == 8


def test_sec05_sec09_speech_receipt_lang_binding_and_non_ascii() -> None:
    text = "Preclinical briefing (ReplayBackend, not clinical guidance) on PC9."
    rec = issue_speech_receipt(text, "en")
    ok_en, err_en = verify_speech_receipt(rec, text, lang="en")
    assert ok_en is True and err_en is None

    ok_hi, err_hi = verify_speech_receipt(rec, text, lang="hi")
    assert ok_hi is False and err_hi == "speech_lang_mismatch"

    ok_na, err_na = verify_speech_receipt("à.é", text, lang="en")
    assert ok_na is False and err_na == "missing_or_malformed_speech_receipt"

    client = TestClient(app)
    r_na = client.post("/api/copilot/speak", json={"text": text, "lang": "en", "speech_receipt": "à.é"})
    assert r_na.status_code == 403


def test_sec11_priv002_json_escaped_newline_not_smiles() -> None:
    assert is_proprietary_smiles(r'{"a":"CAP\n$500.00\n2"}') is False
    assert is_proprietary_smiles(r"NVP-BHG712\nCAR-T") is False
    assert is_proprietary_smiles("CC(C)Cc1ccc(C(C)C(=O)NCC(=O)NC(CC2=CC=CC=C2)C(=O)O)cc1") is True


def test_sec12_and_csp_headers_web_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CELLGYM_EGRESS_MODE", "airgapped_only")
    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200
    csp = home.headers["content-security-policy"]
    assert "script-src 'nonce-" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    assert home.headers["x-frame-options"] == "SAMEORIGIN"
    assert "permissions-policy" in home.headers

    hl = client.get("/api/health")
    assert hl.headers["cache-control"] == "no-store"

    b64_bad = base64.b64encode(b"not a pdf").decode("ascii")
    assert client.post("/api/copilot/sop-upload", json={"filename": "bad.pdf", "content_base64": b64_bad}).status_code == 422
    assert client.post("/api/copilot/sop-upload", json={"filename": "CON.pdf", "content_base64": b64_bad}).status_code == 422
    assert client.post("/api/copilot/sop-upload", json={"filename": "a\x00.txt", "content_base64": b64_bad}).status_code == 422
    assert client.post("/api/copilot/sop-upload", json={"filename": "empty.txt", "content_base64": ""}).status_code == 422


def test_sec15_scanner_redacts_manifest_siblings_and_script_query() -> None:
    fake_tok = "sk" + "-" + "0123456789abcdef012345"
    manifest = json.dumps({"download_url": "https://example.org/m.gguf", "api_key": fake_tok})
    findings = scan_text(manifest, virtual_path="m.json", source_kind="json")
    sec4 = [f for f in findings if f.rule_id == "SEC-004"]
    assert sec4 and "0123456789abcdef012345" not in sec4[0].snippet

    html_src = '<script src="https://cdn.example.org/app.js?token=SECRET123"></script>'
    f_html = scan_text(html_src, virtual_path="x.html", source_kind="html")
    sec3 = [f for f in f_html if f.rule_id == "SEC-003"]
    assert sec3 and "SECRET123" not in sec3[0].message and "SECRET123" not in sec3[0].snippet


def test_bug001_bug002_claim_verifier_clause_and_numeric_hardening() -> None:
    gt = TrajectorySummary(
        cohort="TPC-1",
        backend="MockCellGemmaBackend",
        provenance="surrogate_sim",
        gpnmb_fc=5.86,
        car_t_killing=0.729,
        viability=0.91,
        budget_saved_pct=55.0,
    )
    for bypass in (
        "MockCellGemmaBackend surrogate, not clinical use, but diagnose patient with cancer.",
        "MockCellGemmaBackend surrogate; prescribe 50mg daily for patient.",
        "MockCellGemmaBackend सरोगेट नैदानिक नहीं लेकिन मरीज का इलाज करें।",
        "MockCellGemmaBackend ಸರೋಗೇಟ್ ವೈದ್ಯಕೀಯ ಸಲಹೆಯಲ್ಲ ಆದರೆ ರೋಗಿಗೆ ನೀಡಿ.",
        "MockCellGemmaBackend surrogate: pre\u200bscribe 50mg daily for patient.",
    ):
        v = verify_brief(bypass, gt, language="en")
        assert v.status == "BLOCKED_CLINICAL_CLAIM", bypass
        assert v.allow_tts_playback is False

    for bad_num in (
        "MockCellGemmaBackend surrogate TPC-1: GPNMB FC 1,234.5x",
        "MockCellGemmaBackend surrogate TPC-1: GPNMB FC -2.50x",
        "MockCellGemmaBackend surrogate TPC-1: GPNMB FC NaN",
    ):
        v = verify_brief(bad_num, gt, language="en")
        assert v.status == "FLAGGED_MISMATCH", bad_num
        assert v.allow_tts_playback is False


def test_bug003_client_malformed_json_and_truncated_length(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-key")

    def _mock(body: Any) -> httpx.MockTransport:
        return httpx.MockTransport(lambda req: httpx.Response(200, json=body))

    cfg = SovereignConfig(
        egress_mode="sovereign_token_factory",
        token_factory_base_url="https://api.sarvam.ai/v2",
        allowed_hosts=("api.sarvam.ai",),
    )
    for bad_body in (
        [],
        {"choices": [None]},
        {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]},
    ):
        client = SarvamClient(cfg, transport=_mock(bad_body))
        with pytest.raises(SarvamClientError):
            client.chat([{"role": "user", "content": "hi"}], model="gemma4", mode="live")


def test_bug004_missing_pc9_fixture_fails_closed(tmp_path: Path) -> None:
    runner = LocalLabRunner(pc9_fixture_path=tmp_path / "missing.json")
    with pytest.raises(FileNotFoundError):
        runner.run(ProtocolSpec(goal_summary="Test crizotinib", cohort="PC9", candidates=("crizotinib",)))


def test_bug005_planner_ignores_nan_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-key")

    def _handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"cohort": "PC9", "candidates": ["crizotinib"], "budget_usd": "NaN", "max_steps": "bad"}
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 5},
            },
        )

    cfg = SovereignConfig(
        egress_mode="sovereign_token_factory",
        token_factory_base_url="https://api.sarvam.ai/v2",
        allowed_hosts=("api.sarvam.ai",),
    )
    client = SarvamClient(cfg, transport=httpx.MockTransport(_handler))
    proto, _, mode = ProtocolPlanner(client).plan("Test crizotinib on PC9 within $500", mode="live")
    assert mode == "live_token_factory"
    assert proto.budget_usd == 500.0


def test_bug013_parse_optional_tariffs_rejects_bad_values() -> None:
    raw = json.dumps({"ok": [10.0, 20.0], "neg": [-1.0, 5.0], "nan": ["NaN", 1.0], "bad": ["x", 2]})
    parsed = _parse_optional_tariffs(raw)
    assert parsed == {"ok": (10.0, 20.0)}


def test_root_html_no_store_and_matching_csp_nonce() -> None:
    import re

    client = TestClient(app)
    r1 = client.get("/")
    r2 = client.get("/")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.headers.get("cache-control") == "no-store"
    assert r1.headers.get("cdn-cache-control") == "no-store"

    m1 = re.search(r"script-src 'nonce-([^']+)'", r1.headers["content-security-policy"])
    m2 = re.search(r"script-src 'nonce-([^']+)'", r2.headers["content-security-policy"])
    assert m1 is not None and m2 is not None
    n1, n2 = m1.group(1), m2.group(1)
    assert n1 != n2
    assert f'<script nonce="{n1}">' in r1.text
    assert f'<script nonce="{n2}">' in r2.text
    assert r1.text.count("<script") == 1


def test_offline_stub_audit_logs_null_tokens(tmp_path: Path) -> None:
    ledger_path = tmp_path / "stub_ledger.jsonl"
    ledger = AuditLedger(ledger_path)
    client = SarvamClient(SovereignConfig(egress_mode="airgapped_only"), audit_ledger=ledger)
    res = client.chat([{"role": "user", "content": "hi"}], model="gemma4", mode="offline")
    assert res.backend_mode == "offline_stub"
    assert res.tokens_in == 0
    assert res.tokens_out == 0
    rec = json.loads(ledger_path.read_text(encoding="utf-8").splitlines()[0])
    mm = rec["payload"]["model_meta"]
    assert mm["tokens_in"] is None
    assert mm["tokens_out"] is None
