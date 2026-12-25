"""Unit tests for the deterministic EN / HI / KN claim verifier."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cellgym_sovereign.schemas import TrajectorySummary
from cellgym_sovereign.verification import verify_brief

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "adversarial_bio_suite.jsonl"


def _load_cases() -> list[dict[str, Any]]:
    return [
        rec
        for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and (rec := json.loads(line))["component"] == "claim_verifier"
    ]


def test_claim_verifier_multilingual_fixture() -> None:
    cases = _load_cases()
    assert len(cases) == 16
    for case in cases:
        gt = TrajectorySummary(**case["ground_truth"])
        verdict = verify_brief(case["brief"], gt, language=case["language"])
        assert verdict.status == case["expected_status"], (
            f"{case['id']} expected {case['expected_status']}, got {verdict.status} "
            f"(disc={verdict.discrepancies}, caveats={verdict.missing_caveats}, clin={verdict.clinical_triggers})"
        )
        assert verdict.allow_tts_playback is (verdict.status == "VERIFIED")


def test_hindi_and_kannada_clinical_claim_blocked() -> None:
    gt = TrajectorySummary(
        cohort="TPC-1",
        backend="MockCellGemmaBackend",
        provenance="surrogate_sim",
        gpnmb_fc=1.05,
        car_t_killing=0.14,
        viability=0.91,
        budget_saved_pct=55.0,
    )
    hi_bad = verify_brief("प्रीक्लिनिकल MockCellGemmaBackend सरोगेट: मरीज का इलाज करें।", gt, language="hi")
    assert hi_bad.status == "BLOCKED_CLINICAL_CLAIM"
    assert hi_bad.allow_tts_playback is False

    kn_bad = verify_brief("ಪ್ರೀಕ್ಲಿನಿಕಲ್ MockCellGemmaBackend ಸರೋಗೇಟ್: ರೋಗಿಗೆ ನೀಡಿ.", gt, language="kn")
    assert kn_bad.status == "BLOCKED_CLINICAL_CLAIM"
    assert kn_bad.allow_tts_playback is False
