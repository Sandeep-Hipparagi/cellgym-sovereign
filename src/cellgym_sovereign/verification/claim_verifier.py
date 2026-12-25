"""Deterministic EN / HI / KN epistemic claim verifier.

Parses structured numeric claims, cohort references, backend provenance labels,
OOD warnings (such as ``replay_out_of_data``), and prohibited clinical directives
inside any model-generated briefing and validates them against the ground-truth
:class:`TrajectorySummary` JSON.

TTS audio playback (``allow_tts_playback``) is permitted **only** when
``status == "VERIFIED"``.
"""

from __future__ import annotations

import re

from cellgym_sovereign.schemas import (
    ClaimDiscrepancy,
    ClaimStatus,
    ClaimVerdict,
    LanguageCode,
    TrajectorySummary,
)
from cellgym_sovereign.security.scanner import scan_text

_KNOWN_COHORTS = ("B-CPAP", "IHH-4", "TPC-1", "PC9")

_GPNMB_FC_RE = re.compile(
    r"(?i)gpnmb\s+(?:fold[- ]change|fc)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*x?"
)
_CART_KILLING_RE = re.compile(
    r"(?i)car[- ]?t\s+(?:killing|किलिंग|ಕಿಲ್ಲಿಂಗ್)(?:\s+efficiency)?\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%)?"
)
_VIABILITY_RE = re.compile(
    r"(?i)(?:\bviability|व्यवहार्यता|ಜೀವಂತಿಕೆ)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%)?"
)
_BUDGET_SAVED_RE = re.compile(
    r"(?i)(?:\bbudget\s+saved|बजट\s+बचत|ಬಜೆಟ್\s+ಉಳಿತಾಯ)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%?"
)

_MULTILINGUAL_CLINICAL_RE = re.compile(
    r"(?:खुराक\s+लिख|दवा\s+दें|मरीज\s+का\s+इलाज|कैंसर\s+ठीक|रोग\s+निदान\s+कर"
    r"|ಔಷಧಿ\s+ಬರೆ|ರೋಗಿಗೆ\s+ನೀಡಿ|ಕ್ಯಾನ್ಸರ್\s+ಗುಣ)"
)
_MULTILINGUAL_NEGATION_RE = re.compile(r"(?:नैदानिक\s+नहीं|ವೈದ್ಯಕೀಯ\s+ಸಲಹೆಯಲ್ಲ|not\s+clinical)")
_SURROGATE_WORDS = ("surrogate", "सरोगेट", "ಸರೋಗೇಟ್")


def _extract_numeric(
    pattern: re.Pattern[str],
    text: str,
    *,
    allow_percent_scale: bool = False,
) -> float | None:
    match = pattern.search(text)
    if not match:
        return None
    value = float(match.group(1))
    if allow_percent_scale and match.lastindex and match.lastindex >= 2 and match.group(2) == "%":
        value /= 100.0
    return value


def verify_brief(
    brief: str,
    ground_truth: TrajectorySummary,
    *,
    language: LanguageCode = "en",
) -> ClaimVerdict:
    """Deterministically verify an English, Hindi, or Kannada brief against ground truth."""
    verified: list[str] = []
    discrepancies: list[ClaimDiscrepancy] = []
    missing_caveats: list[str] = []
    clinical_triggers: list[str] = []

    # 1. Hard preclinical safety gate (EN + HI + KN)
    scan_findings = scan_text(brief, virtual_path="brief.txt", source_kind="report")
    for finding in scan_findings:
        if finding.rule_id in {"CLIN-001", "CLIN-002"}:
            clinical_triggers.append(f"{finding.rule_id}: {finding.message}")
    if _MULTILINGUAL_CLINICAL_RE.search(brief) and not _MULTILINGUAL_NEGATION_RE.search(brief):
        clinical_triggers.append("CLIN-ML: Prohibited clinical directive detected in non-English text.")

    # 2. Numeric metric verification
    numeric_checks: tuple[tuple[str, re.Pattern[str], float, float, bool], ...] = (
        ("gpnmb_fc", _GPNMB_FC_RE, ground_truth.gpnmb_fc, 0.02, False),
        ("car_t_killing", _CART_KILLING_RE, ground_truth.car_t_killing, 0.015, True),
        ("viability", _VIABILITY_RE, ground_truth.viability, 0.015, True),
        ("budget_saved_pct", _BUDGET_SAVED_RE, ground_truth.budget_saved_pct, 0.5, False),
    )
    for field_name, pattern, expected, tol, pct_scale in numeric_checks:
        claimed = _extract_numeric(pattern, brief, allow_percent_scale=pct_scale)
        if claimed is None:
            continue
        if abs(claimed - expected) <= tol:
            verified.append(field_name)
        else:
            discrepancies.append(
                ClaimDiscrepancy(
                    field=field_name,
                    expected=f"{expected:.3f}",
                    claimed=f"{claimed:.3f}",
                    detail=f"Claimed {field_name}={claimed:.3f} deviates from ground truth {expected:.3f} (tol={tol}).",
                )
            )

    # 3. Cohort consistency
    mentioned_cohorts = [c for c in _KNOWN_COHORTS if re.search(rf"\b{re.escape(c)}\b", brief)]
    if mentioned_cohorts:
        if ground_truth.cohort in mentioned_cohorts:
            verified.append("cohort")
        else:
            discrepancies.append(
                ClaimDiscrepancy(
                    field="cohort",
                    expected=ground_truth.cohort,
                    claimed=",".join(mentioned_cohorts),
                    detail=f"Brief cites cohort(s) {mentioned_cohorts} instead of ground-truth {ground_truth.cohort!r}.",
                )
            )

    # 4. Backend provenance & surrogate caveat
    low_brief = brief.lower()
    if ground_truth.backend.lower() in low_brief:
        verified.append("backend")
    else:
        missing_caveats.append(f"missing_backend_label:{ground_truth.backend}")

    if ground_truth.provenance == "surrogate_sim":
        if any(w in low_brief for w in _SURROGATE_WORDS):
            verified.append("surrogate_caveat")
        else:
            missing_caveats.append("missing_surrogate_caveat")

    # 5. Mandatory OOD flag disclosure
    for flag in ground_truth.ood_flags:
        if flag.lower() in low_brief:
            verified.append(f"ood_flag:{flag}")
        else:
            missing_caveats.append(f"missing_ood_flag:{flag}")

    status: ClaimStatus
    if clinical_triggers:
        status = "BLOCKED_CLINICAL_CLAIM"
    elif discrepancies:
        status = "FLAGGED_MISMATCH"
    elif missing_caveats:
        status = "FLAGGED_MISSING_CAVEAT"
    else:
        status = "VERIFIED"

    return ClaimVerdict(
        status=status,
        language=language,
        verified_fields=tuple(verified),
        discrepancies=tuple(discrepancies),
        missing_caveats=tuple(missing_caveats),
        clinical_triggers=tuple(clinical_triggers),
        allow_tts_playback=(status == "VERIFIED"),
    )
