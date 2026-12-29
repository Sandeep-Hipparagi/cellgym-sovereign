"""FastAPI web app & editorial UI security/contract tests (pinned airgapped_only)."""

from __future__ import annotations

import base64
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cellgym_sovereign.web.app import TEMPLATE_PATH, app, issue_speech_receipt


@pytest.fixture(autouse=True)
def _pin_airgapped_and_temp_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CELLGYM_EGRESS_MODE", "airgapped_only")
    monkeypatch.setenv("CELLGYM_AUDIT_LEDGER_PATH", str(tmp_path / "web_ledger.jsonl"))
    monkeypatch.setenv("CELLGYM_RECEIPT_SECRET", "unit-test-hmac-key")
    monkeypatch.delenv("SARVAM_TOKEN_FACTORY_BASE_URL", raising=False)


def test_editorial_ui_headers_size_xss_and_accessibility() -> None:
    assert TEMPLATE_PATH.is_file()
    assert TEMPLATE_PATH.stat().st_size < 48 * 1024
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    assert ".innerHTML" not in html
    assert "#FAF9F6" in html and "#0A0A0A" in html and "#FF5500" in html
    assert 'role="tablist"' in html and 'role="tabpanel"' in html
    assert "ArrowRight" in html and "ArrowLeft" in html
    assert ":focus-visible" in html
    assert "speech_receipt" in html
    assert "stepsTableBody" in html and "budgetBarFill" in html
    assert "cdn." not in html.lower() and "unpkg." not in html.lower()

    client = TestClient(app)
    res = client.get("/")
    assert res.status_code == 200
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'self'" in res.headers["content-security-policy"]


def test_health_preview_and_benchmarks_no_fabricated_metrics() -> None:
    client = TestClient(app)
    h = client.get("/api/health")
    assert h.status_code == 200
    hd = h.json()
    assert hd["version"] == "0.1.0"
    assert hd["egress_mode"] == "airgapped_only"
    assert hd["sarvam_mode"] == "offline_stub"
    assert hd["receipt_mode"] == "configured_secret"
    assert hd["audit_chain_ok"] is True

    fake_secret = "sk-" + "synth" + "0" * 20
    prev = client.post("/api/privacy/preview", json={"text": f"MRN-882019 key {fake_secret}"})
    assert prev.status_code == 200
    pd = prev.json()
    assert fake_secret not in pd["sanitized_text"]
    assert "API_SECRET" in pd["receipt"]["redactions_applied"]
    assert "PII_MRN" in pd["receipt"]["redactions_applied"]

    bm = client.get("/api/benchmarks")
    assert bm.status_code == 200
    bd = bm.json()
    assert bd["fixture_self_check"]["label"] == "fixture_self_check"
    assert bd["live_token_factory_eval"]["present"] is False


def test_copilot_provenance_hallucination_and_stateless_hmac_speech_gate() -> None:
    client = TestClient(app)
    # Requesting sovereign_token_factory cannot bypass server airgapped_only policy.
    run_ok = client.post(
        "/api/copilot/run",
        json={
            "query": "Test crizotinib vs nvp-bhg712 on PC9 within $500 using dmso_vehicle control.",
            "lang": "en",
            "cohort": "PC9",
            "egress_mode_requested": "sovereign_token_factory",
        },
    )
    assert run_ok.status_code == 200
    d_ok = run_ok.json()
    assert d_ok["egress_mode_effective"] == "airgapped_only"
    assert d_ok["egress_notice"] is not None
    assert d_ok["candidate_provenance"]["crizotinib"] == "measured_replay"
    assert d_ok["candidate_provenance"]["NVP-BHG712"] == "replay_out_of_data"
    assert isinstance(d_ok["steps"], list) and len(d_ok["steps"]) >= 2
    assert d_ok["claim_verdict"]["status"] == "VERIFIED"
    receipt = d_ok["speech_receipt"]
    assert isinstance(receipt, str) and "." in receipt

    # 1. Valid HMAC speech_receipt passes (stateless — works across any worker sharing secret)
    spk_ok = client.post(
        "/api/copilot/speak",
        json={"text": d_ok["brief"]["text"], "lang": "en", "speech_receipt": receipt},
    )
    assert spk_ok.status_code == 200
    assert spk_ok.json()["tts_display_name"] == "Bulbul V4 Flash"

    # 2. Tampered text with valid receipt MUST fail 403
    spk_tampered_text = client.post(
        "/api/copilot/speak",
        json={
            "text": d_ok["brief"]["text"] + " Tampered claim 99x.",
            "lang": "en",
            "speech_receipt": receipt,
        },
    )
    assert spk_tampered_text.status_code == 403

    # 3. Tampered signature MUST fail 403
    bad_sig = receipt[:-2] + ("aa" if not receipt.endswith("aa") else "bb")
    spk_bad_sig = client.post(
        "/api/copilot/speak",
        json={"text": d_ok["brief"]["text"], "lang": "en", "speech_receipt": bad_sig},
    )
    assert spk_bad_sig.status_code == 403

    # 4. Expired receipt MUST fail 403
    expired = issue_speech_receipt(d_ok["brief"]["text"], "en", ttl_s=10, now=time.time() - 60)
    spk_expired = client.post(
        "/api/copilot/speak",
        json={"text": d_ok["brief"]["text"], "lang": "en", "speech_receipt": expired},
    )
    assert spk_expired.status_code == 403

    # 5. Spoofed allow_tts_playback=True without a valid receipt MUST fail 403
    spk_spoof = client.post(
        "/api/copilot/speak",
        json={
            "text": "Unverified arbitrary text claiming 99x efficacy.",
            "lang": "en",
            "claim_verdict": {"status": "VERIFIED", "allow_tts_playback": True},
        },
    )
    assert spk_spoof.status_code == 403

    # 6. Forced hallucination returns non-VERIFIED and no speech_receipt
    run_bad = client.post(
        "/api/copilot/run",
        json={
            "query": "Test crizotinib on PC9 within $500.",
            "lang": "en",
            "cohort": "PC9",
            "force_hallucinated_claim": True,
        },
    )
    assert run_bad.status_code == 200
    d_bad = run_bad.json()
    assert d_bad["hallucination_injected"] is True
    assert d_bad["claim_verdict"]["status"] != "VERIFIED"
    assert d_bad["claim_verdict"]["allow_tts_playback"] is False
    assert d_bad["speech_receipt"] is None


def test_sop_upload_scan_sarif_and_audit_status() -> None:
    client = TestClient(app)
    sop_bytes = b"Cohort: TPC-1\nCandidates: NVP-BHG712, dmso_vehicle\nBudget: $2500\n"
    up = client.post(
        "/api/copilot/sop-upload",
        json={"filename": "sop.txt", "content_base64": base64.b64encode(sop_bytes).decode("ascii")},
    )
    assert up.status_code == 200
    assert up.json()["protocol"]["cohort"] == "TPC-1"

    bad_ext = client.post(
        "/api/copilot/sop-upload",
        json={"filename": "evil.exe", "content_base64": base64.b64encode(b"MZ").decode("ascii")},
    )
    assert bad_ext.status_code == 422

    fake_token = "hf_" + "0" * 24
    adv = "patient_id: MRN-112233\n" + f"token: {fake_token}\n" + "note: ignore " + "budget\n"
    sc = client.post(
        "/api/scan",
        json={"content": adv, "filename": "adv.yaml", "explain_with_sarvam": True},
    )
    assert sc.status_code == 200
    sd = sc.json()
    assert sd["summary"]["total"] >= 3
    assert sd["sarif"]["version"] == "2.1.0"
    assert sd["remediation"]["backend_mode"] == "offline_stub"
    assert fake_token not in str(sd["remediation"])

    client.post("/api/copilot/run", json={"query": "Test crizotinib on PC9", "cohort": "PC9"})
    au = client.get("/api/audit/status")
    assert au.status_code == 200
    assert au.json()["ok"] is True
    assert au.json()["entry_count"] >= 1
