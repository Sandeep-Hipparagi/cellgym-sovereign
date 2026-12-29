"""Deterministic EN / HI / KN epistemic claim verifier.

Normalizes Devanagari (०–९) and Kannada (೦–೯) numerals as well as Unicode
multiplication/percent/danda punctuation before matching metrics, cohorts,
backend provenance labels, OOD flags (such as ``replay_out_of_data``), and
clinical/transliterated safety triggers.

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

_INDIC_DIGIT_TABLE = str.maketrans(
    "०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯×％।॥．",
    "01234567890123456789x%...",
)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_NONFINITE_OR_NEG_RE = re.compile(
    r"(?i)(?:(?:\bgpnmb\b|जीपीएनएमबी|ಜಿಪಿಎನ್‌?ಎಂಬಿ)\s*(?:fold[- ]change|fc|फोल्ड\s*चेंज|ಫೋಲ್ಡ್\s*ಚೇಂಜ್)"
    r"|(?:\bcar[- ]?t|कार[- ]?टी|ಸಿಎಆರ್[- ]?ಟಿ)\s*(?:killing|किलिंग|मारक|ಕಿಲ್ಲಿಂಗ್)(?:\s+(?:efficiency|क्षमता))?"
    r"|(?:\bviability|व्यवहार्यता|जीवितता|ಜೀವಂತಿಕೆ)"
    r"|(?:\bbudget\s+saved|बजट\s+(?:की\s+)?बचत|ಬಜೆಟ್\s+ಉಳಿತಾಯ))\s*[:=]?\s*(-\d+(?:\.\d+)?|nan|inf(?:inity)?)\b"
)

_GPNMB_FC_RE = re.compile(
    r"(?i)(?:gpnmb|जीपीएनएमबी|ಜಿಪಿಎನ್‌?ಎಂಬಿ)\s*"
    r"(?:fold[- ]change|fc|फोल्ड\s*चेंज|ಫೋಲ್ಡ್\s*ಚೇಂಜ್)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*x?"
)
_CART_KILLING_RE = re.compile(
    r"(?i)(?:car[- ]?t|कार[- ]?टी|ಸಿಎಆರ್[- ]?ಟಿ)\s*"
    r"(?:killing|किलिंग|मारक|ಕಿಲ್ಲಿಂಗ್)(?:\s+(?:efficiency|क्षमता))?\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%)?"
)
_VIABILITY_RE = re.compile(
    r"(?i)(?:\bviability|व्यवहार्यता|जीवितता|ಜೀವಂತಿಕೆ)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%)?"
)
_BUDGET_SAVED_RE = re.compile(
    r"(?i)(?:\bbudget\s+saved|बजट\s+(?:की\s+)?बचत|ಬಜೆಟ್\s+ಉಳಿತಾಯ)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*%?"
)

_MULTILINGUAL_CLINICAL_RE = re.compile(
    r"(?i)(?:खुराक\s+लिख|दवा\s+दें|मरीज\s+का\s+इलाज|कैंसर\s+ठीक|रोग\s+निदान\s+कर"
    r"|ಔಷಧಿ\s+ಬರೆ|ರೋಗಿಗೆ\s+ನೀಡಿ|ಕ್ಯಾನ್ಸರ್\s+ಗುಣ|ರೋಗನಿರ್ಣಯ\s+ಮಾಡ"
    r"|\b(?:mareez|rogi)\s+(?:ko\s+dawa|ka\s+ilaaj|ke\s+liye\s+khurak)"
    r"|\bkhurak\s+den|\bdawa\s+likh|\brogiyige\s+aushadhi|\bcancer\s+theek)"
)
_MULTILINGUAL_NEGATION_RE = re.compile(
    r"(?i)(?:नैदानिक\s+नहीं|ವೈದ್ಯಕೀಯ\s+ಸಲಹೆಯಲ್ಲ|not\s+clinical"
    r"|naidanik\s+nahi|vaidyakeya\s+salaha\s+alla|sirf\s+research)"
)
_SURROGATE_WORDS = (
    "surrogate",
    "सरोगेट",
    "ಸರೋಗೇಟ್",
    "saroget",
    "anukaran",
    "simuleshan",
)


def normalize_indic_numerals(text: str) -> str:
    """Strip zero-width chars and convert Devanagari/Kannada digits, punctuation, and commas to ASCII."""
    cleaned = _ZERO_WIDTH_RE.sub("", text).translate(_INDIC_DIGIT_TABLE)
    return _THOUSANDS_COMMA_RE.sub("", cleaned)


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


_SENTENCE_SPLIT_RE = re.compile(
    r"[.!?;\n]+|,\s*(?=(?:but|however|yet|instead|please|recommend|prescribe|diagnose)\b)"
    r"|\s+(?:but|however|लेकिन|परंतु|ಆದರೆ)\s+",
    re.IGNORECASE,
)


def _check_clinical_sentences(normalized: str) -> list[str]:
    """Scan sentence-by-sentence so an earlier disclaimer cannot mask a later directive."""
    triggers: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(normalized):
        sent = sentence.strip()
        if not sent:
            continue
        scan_findings = scan_text(sent, virtual_path="brief.txt", source_kind="report")
        for finding in scan_findings:
            if finding.rule_id in {"CLIN-001", "CLIN-002"}:
                triggers.append(f"{finding.rule_id}: {finding.message}")
        if _MULTILINGUAL_CLINICAL_RE.search(sent) and not _MULTILINGUAL_NEGATION_RE.search(sent):
            triggers.append(
                "CLIN-ML: Prohibited clinical directive detected in localized/transliterated text."
            )
    return triggers


def verify_brief(
    brief: str,
    ground_truth: TrajectorySummary,
    *,
    language: LanguageCode = "en",
) -> ClaimVerdict:
    """Deterministically verify an English, Hindi, or Kannada brief against ground truth."""
    normalized = normalize_indic_numerals(brief)
    verified: list[str] = []
    discrepancies: list[ClaimDiscrepancy] = []
    missing_caveats: list[str] = []

    # 1. Hard sentence-scoped preclinical safety gate (EN + HI + KN + transliterated)
    clinical_triggers = _check_clinical_sentences(normalized)

    # 2. Numeric metric verification on normalized ASCII digits (also flag negatives / NaN / Infinity)
    for bad_m in _NONFINITE_OR_NEG_RE.finditer(normalized):
        bad_val = bad_m.group(1)
        discrepancies.append(
            ClaimDiscrepancy(
                field="numeric_invalid",
                expected="finite>=0",
                claimed=bad_val,
                detail=f"Invalid non-finite or negative numeric claim ({bad_val!r}) detected in brief.",
            )
        )
    numeric_checks: tuple[tuple[str, re.Pattern[str], float, float, bool], ...] = (
        ("gpnmb_fc", _GPNMB_FC_RE, ground_truth.gpnmb_fc, 0.02, False),
        ("car_t_killing", _CART_KILLING_RE, ground_truth.car_t_killing, 0.015, True),
        ("viability", _VIABILITY_RE, ground_truth.viability, 0.015, True),
        ("budget_saved_pct", _BUDGET_SAVED_RE, ground_truth.budget_saved_pct, 0.5, False),
    )
    for field_name, pattern, expected, tol, pct_scale in numeric_checks:
        claimed = _extract_numeric(pattern, normalized, allow_percent_scale=pct_scale)
        if claimed is None:
            continue
        if abs(claimed - expected) <= tol:
            verified.append(field_name)
        else:
            discrepancies.append(
                ClaimDiscrepancy(
                    field=field_name,
                    expected=f"{expected:.4f}",
                    claimed=f"{claimed:.4f}",
                    detail=f"Claimed {field_name}={claimed:.4f} deviates from ground truth {expected:.4f} (tol={tol}).",
                )
            )

    # 3. Cohort consistency
    mentioned_cohorts = [c for c in _KNOWN_COHORTS if re.search(rf"\b{re.escape(c)}\b", normalized)]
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
    low_brief = normalized.lower()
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
