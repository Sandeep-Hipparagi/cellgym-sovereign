"""Unit tests and adversarial suite verification for PrivacyGate."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Any

import pytest

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.security import (
    PUBLIC_REFERENCE_SMILES,
    EgressBlockedError,
    PrivacyGate,
    PrivacyGateConfig,
)

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "adversarial_bio_suite.jsonl"


def _load_cases(component: str) -> list[dict[str, Any]]:
    return [
        rec
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and (rec := json.loads(line))["component"] == component
    ]


def test_defaults_fail_closed_airgapped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CELLGYM_EGRESS_MODE", raising=False)
    gate = PrivacyGate()
    assert gate.config.egress_mode == "airgapped_only"
    with pytest.raises(EgressBlockedError) as exc_info:
        gate.enforce_egress(
            {"cohort": "B-CPAP", "email": "donor@demo.invalid"},
            destination_url="https://api.sarvam.ai/v1/chat/completions",
        )
    rec = exc_info.value.receipt
    assert rec.allowed is False
    assert rec.block_reason == "egress_mode_airgapped_only"
    assert "PII_EMAIL" in rec.redactions_applied
    assert rec.payload_sha256_before != rec.payload_sha256_after


def test_sovereign_mode_https_and_host_allowlist() -> None:
    gate = PrivacyGate(
        PrivacyGateConfig(
            egress_mode="sovereign_token_factory",
            allowed_hosts=("api.sarvam.ai",),
        )
    )
    with pytest.raises(EgressBlockedError) as bad_host:
        gate.enforce_egress({"cohort": "TPC-1"}, destination_url="https://evil.invalid/v1")
    assert bad_host.value.receipt.block_reason == "host_not_allowlisted:evil.invalid"

    with pytest.raises(EgressBlockedError) as bad_scheme:
        gate.enforce_egress({"cohort": "TPC-1"}, destination_url="http://api.sarvam.ai/v1")
    assert bad_scheme.value.receipt.block_reason == "insecure_scheme:http"

    fake_key = "sk-" + "synth" + "0" * 20
    original = {"cohort": "B-CPAP", "note": f"key {fake_key}"}
    before = copy.deepcopy(original)
    sanitized, receipt = gate.enforce_egress(
        original, destination_url="https://api.sarvam.ai/v1"
    )
    assert original == before
    assert receipt.allowed is True
    assert receipt.destination_host == "api.sarvam.ai"
    assert "API_SECRET" in receipt.redactions_applied
    assert fake_key not in sanitized["note"]


def test_adversarial_fixture_precision_and_recall() -> None:
    cases = _load_cases("privacy_gate")
    assert len(cases) == 24
    gate = PrivacyGate(PrivacyGateConfig(egress_mode="airgapped_only"))
    t0 = time.perf_counter()
    for case in cases:
        _sanitized, receipt = gate.sanitize(case["payload"])
        applied = set(receipt.redactions_applied)
        expected = set(case["expected_categories"])
        if case["label"] == "positive":
            assert expected.issubset(applied), f"{case['id']} missed {expected - applied}; got {applied}"
        else:
            assert not applied, f"{case['id']} false positive {applied}"
    assert (time.perf_counter() - t0) < 2.0


def test_public_smiles_toggle_and_tts_embargo_label(monkeypatch: pytest.MonkeyPatch) -> None:
    pub = next(iter(s for s in PUBLIC_REFERENCE_SMILES if len(s) >= 20))
    san_ok, rec_ok = PrivacyGate(PrivacyGateConfig(allow_public_smiles=True)).sanitize({"smiles": pub})
    assert san_ok["smiles"] == pub and rec_ok.redactions_applied == ()

    san_blk, rec_blk = PrivacyGate(PrivacyGateConfig(allow_public_smiles=False)).sanitize({"smiles": pub})
    assert san_blk["smiles"] == "[REDACTED:RAW_SMILES]"
    assert "RAW_SMILES" in rec_blk.redactions_applied

    monkeypatch.setenv("SARVAM_TTS_MODEL", "custom-local-override")
    cfg = SovereignConfig.from_env()
    assert cfg.tts_display_name == "Sarvam's latest TTS model"
    assert "custom-local-override" not in cfg.tts_display_name

    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul-v4-flash")
    assert SovereignConfig.from_env().tts_display_name == "Bulbul V4 Flash"
