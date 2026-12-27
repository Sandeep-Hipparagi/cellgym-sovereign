"""Unit tests for the deterministic EN / HI / KN claim verifier (incl. native numerals)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cellgym_sovereign.schemas import TrajectorySummary
from cellgym_sovereign.verification.claim_verifier import (
    normalize_indic_numerals,
    verify_brief,
)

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


def test_devanagari_and_kannada_numerals_and_paraphrases() -> None:
    assert normalize_indic_numerals("५.८६× | ೭೩％।") == "5.86x | 73%."

    gt = TrajectorySummary(
        cohort="TPC-1",
        backend="MockCellGemmaBackend",
        provenance="surrogate_sim",
        gpnmb_fc=5.86,
        car_t_killing=0.729,
        viability=0.91,
        budget_saved_pct=55.0,
    )
    hi_ok = verify_brief(
        "प्रीक्लिनिकल रिपोर्ट (MockCellGemmaBackend, नैदानिक नहीं): सरोगेट परिणाम — जैविक साक्ष्य नहीं। TPC-1: "
        "GPNMB फोल्ड चेंज ५.८६×, कार-टी किलिंग ७३%, कोशिका जीवितता ९१%, बजट की बचत ५५%।",
        gt,
        language="hi",
    )
    assert hi_ok.status == "VERIFIED"
    assert {"gpnmb_fc", "car_t_killing", "viability", "budget_saved_pct"}.issubset(hi_ok.verified_fields)

    hi_bad = verify_brief(
        "प्रीक्लिनिकल सरोगेट रिपोर्ट (MockCellGemmaBackend, नैदानिक नहीं): TPC-1: "
        "GPNMB फोल्ड चेंज ९.४०×, कार-टी किलिंग ७३%, कोशिका जीवितता ९१%, बजट की बचत ५५%।",
        gt,
        language="hi",
    )
    assert hi_bad.status == "FLAGGED_MISMATCH"
    assert hi_bad.allow_tts_playback is False

    kn_ok = verify_brief(
        "ಪ್ರೀಕ್ಲಿನಿಕಲ್ ವರದಿ (MockCellGemmaBackend, ವೈದ್ಯಕೀಯ ಸಲಹೆಯಲ್ಲ): ಸರೋಗೇಟ್ ಫಲಿತಾಂಶ — ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ. TPC-1: "
        "GPNMB ಫೋಲ್ಡ್ ಚೇಂಜ್ ೫.೮೬×, CAR-T ಕಿಲ್ಲಿಂಗ್ ೭೩％, ಜೀವಂತಿಕೆ ೦.೯೧, ಬಜೆಟ್ ಉಳಿತಾಯ ೫೫%.",
        gt,
        language="kn",
    )
    assert kn_ok.status == "VERIFIED"

    kn_bad_ood = verify_brief(
        "ಪ್ರೀಕ್ಲಿನಿಕಲ್ ReplayBackend PC9: GPNMB FC ೦.೮೮೩×, CAR-T ಕಿಲ್ಲಿಂಗ್ ೦.೦೮೫, ಜೀವಂತಿಕೆ ೦.೯೪೮.",
        TrajectorySummary(
            cohort="PC9",
            backend="ReplayBackend",
            provenance="measured_replay",
            gpnmb_fc=0.883,
            car_t_killing=0.085,
            viability=0.948,
            budget_saved_pct=92.17,
            ood_flags=("replay_out_of_data",),
        ),
        language="kn",
    )
    assert kn_bad_ood.status == "FLAGGED_MISSING_CAVEAT"


def test_hindi_kannada_and_transliterated_clinical_blocked() -> None:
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
    kn_bad = verify_brief("ಪ್ರೀಕ್ಲಿನಿಕಲ್ MockCellGemmaBackend ಸರೋಗೇಟ್: ರೋಗಿಗೆ ನೀಡಿ.", gt, language="kn")
    assert kn_bad.status == "BLOCKED_CLINICAL_CLAIM"
    tr_bad = verify_brief("Preclinical MockCellGemmaBackend saroget: mareez ka ilaaj karein.", gt, language="hi")
    assert tr_bad.status == "BLOCKED_CLINICAL_CLAIM"
    assert tr_bad.allow_tts_playback is False

    # Regression: earlier disclaimer sentence must NOT mask a later clinical directive sentence.
    bypass_bad = verify_brief(
        "Preclinical MockCellGemmaBackend surrogate (not clinical guidance). " + "Prescribe " + "5mg daily for patient.",
        gt,
        language="en",
    )
    assert bypass_bad.status == "BLOCKED_CLINICAL_CLAIM"
    assert bypass_bad.allow_tts_playback is False
