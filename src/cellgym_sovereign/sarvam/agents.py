"""Indic-aware multi-model agents built on :class:`SarvamClient`.

Routing rule verified from Sarvam documentation:
- Devanagari (Hindi), Kannada, romanised Indic hints, or code-mixed voice queries
  route to ``sarvam-105b`` / ``sarvam-105b-conversations``.
- English structured planning / large-context security explanation route to
  Token Factory open-weight models (``gemma4``, ``glm5.2``).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.sarvam.client import SarvamClient
from cellgym_sovereign.sarvam.vision_ingest import parse_protocol_text_locally
from cellgym_sovereign.schemas import (
    SUPPORTED_COMPOUNDS,
    ClaimVerdict,
    LanguageCode,
    ProtocolSpec,
    ScanFinding,
    TrajectorySummary,
)
from cellgym_sovereign.verification.claim_verifier import verify_brief

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_KANNADA_RE = re.compile(r"[\u0C80-\u0CFF]")
_ALLOWED_DRUGS_MAP = {d.lower(): d for d in SUPPORTED_COMPOUNDS}


def detect_indic_script(text: str) -> Literal["hi", "kn", "en"]:
    """Detect Devanagari (Hindi) or Kannada Unicode script inside ``text``."""
    if _DEVANAGARI_RE.search(text):
        return "hi"
    if _KANNADA_RE.search(text):
        return "kn"
    return "en"


def select_chat_model(
    text: str,
    config: SovereignConfig,
    *,
    role: Literal["planner", "critic", "explainer", "brief"],
    language: str = "en",
    voice_input: bool = False,
) -> str:
    """Select the Sarvam model slug respecting Indic-language routing guidance."""
    detected = detect_indic_script(text)
    is_indic = detected in {"hi", "kn"} or language.strip().lower() in {"hi", "kn", "codemix"}
    if voice_input and is_indic:
        return config.voice_chat_model
    if is_indic or role == "brief":
        return config.multilingual_model
    if role == "planner":
        return config.planner_model
    if role == "critic":
        return config.critic_model
    return config.explainer_model


class CritiqueResult(BaseModel):
    """Epistemic critique returned by :class:`EpistemicCritic`."""

    model_config = ConfigDict(frozen=True)

    model_slug: str
    backend_mode: Literal["live_token_factory", "offline_stub"]
    flags: tuple[str, ...]
    summary: str


class BriefResult(BaseModel):
    """Multilingual SOP brief paired with its deterministic :class:`ClaimVerdict`."""

    model_config = ConfigDict(frozen=True)

    text: str
    language: LanguageCode
    model_slug: str
    backend_mode: Literal["live_token_factory", "offline_stub"]
    verdict: ClaimVerdict


class ProtocolPlanner:
    """Compiles EN / HI / KN goals into strictly bounded :class:`ProtocolSpec` JSON."""

    def __init__(self, client: SarvamClient) -> None:
        self.client = client

    def plan(
        self,
        goal: str,
        *,
        language: LanguageCode = "en",
        cohort_hint: str | None = None,
        mode: Literal["auto", "offline", "live"] = "auto",
        voice_input: bool = False,
    ) -> tuple[ProtocolSpec, str, str]:
        """Return ``(ProtocolSpec, model_slug, backend_mode)``."""
        model_slug = select_chat_model(
            goal,
            self.client.config,
            role="planner",
            language=language,
            voice_input=voice_input,
        )
        local_draft = parse_protocol_text_locally(
            f"{goal}\nCohort: {cohort_hint}" if cohort_hint else goal,
            planner_mode="offline_stub",
        )
        if cohort_hint in {"B-CPAP", "IHH-4", "TPC-1", "PC9", "random_blinded"}:
            local_draft = local_draft.model_copy(update={"cohort": cohort_hint, "language": language})
        else:
            local_draft = local_draft.model_copy(update={"language": language})

        messages = [
            {
                "role": "system",
                "content": (
                    "Compile the user's preclinical research goal into ProtocolSpec JSON. "
                    f"Only choose compounds from: {sorted(SUPPORTED_COMPOUNDS)}. "
                    "Always stay preclinical-only; never recommend patient dosing."
                ),
            },
            {"role": "user", "content": goal},
        ]
        result = self.client.chat(
            messages,
            model=model_slug,
            mode=mode,
            response_schema=ProtocolSpec.model_json_schema(),
        )
        if result.backend_mode == "offline_stub":
            return local_draft, result.model_slug, result.backend_mode

        try:
            raw = json.loads(result.content)
        except ValueError:
            return local_draft.model_copy(update={"planner_mode": "live_token_factory"}), result.model_slug, result.backend_mode

        # Guardrail enforcement: reject unknown drug IDs, non-finite budgets, and clamp bounds strictly.
        if not isinstance(raw, dict):
            return local_draft.model_copy(update={"planner_mode": "live_token_factory"}), result.model_slug, result.backend_mode
        import math

        raw_cands = raw.get("candidates")
        filtered: list[str] = []
        if isinstance(raw_cands, list):
            for c in raw_cands:
                canon = _ALLOWED_DRUGS_MAP.get(str(c).strip().lower())
                if canon and canon not in filtered:
                    filtered.append(canon)
        if not filtered:
            filtered = list(local_draft.candidates)

        try:
            raw_budget = float(raw.get("budget_usd", local_draft.budget_usd))
            safe_budget = max(100.0, min(20000.0, raw_budget)) if math.isfinite(raw_budget) else local_draft.budget_usd
        except (TypeError, ValueError):
            safe_budget = local_draft.budget_usd
        try:
            safe_steps = max(1, min(12, int(raw.get("max_steps", local_draft.max_steps))))
        except (TypeError, ValueError):
            safe_steps = local_draft.max_steps

        merged = {
            **local_draft.model_dump(),
            "goal_summary": str(raw.get("goal_summary") or local_draft.goal_summary)[:500],
            "language": language,
            "cohort": raw.get("cohort") if raw.get("cohort") in {"B-CPAP", "IHH-4", "TPC-1", "PC9", "random_blinded"} else local_draft.cohort,
            "candidates": tuple(filtered[:8]),
            "budget_usd": safe_budget,
            "max_steps": safe_steps,
            "planner_mode": "live_token_factory",
            "preclinical_only": True,
        }
        return ProtocolSpec(**merged), result.model_slug, result.backend_mode


class EpistemicCritic:
    """Checks planned protocols & trajectories for missing controls, OOD, and overclaiming."""

    def __init__(self, client: SarvamClient) -> None:
        self.client = client

    def critique(
        self,
        protocol: ProtocolSpec,
        trajectory: TrajectorySummary,
        *,
        mode: Literal["auto", "offline", "live"] = "auto",
    ) -> CritiqueResult:
        flags: list[str] = []
        if "dmso_vehicle" not in [c.lower() for c in protocol.candidates]:
            flags.append("missing_dmso_vehicle_control")
        if "replay_out_of_data" in trajectory.ood_flags:
            flags.append("ood_flagged:replay_out_of_data")
        if trajectory.provenance == "surrogate_sim":
            flags.append("surrogate_non_biological_caveat")
        if trajectory.declared_resistant:
            flags.append("resistance_declared")
        executed = {s.action.lower() for s in trajectory.steps_trace}
        for cand in protocol.candidates:
            if cand.lower() not in executed and trajectory.cohort == "PC9":
                flags.append(f"budget_cap_halted:{cand}")

        model_slug = select_chat_model(protocol.goal_summary, self.client.config, role="critic", language=protocol.language)
        messages = [
            {
                "role": "system",
                "content": (
                    "Audit this preclinical protocol and trajectory summary for missing controls, "
                    "OOD caveats, and overclaiming. Keep response concise and preclinical-only."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "protocol": protocol.model_dump(),
                        "trajectory": trajectory.model_dump(),
                        "deterministic_flags": flags,
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        result = self.client.chat(messages, model=model_slug, mode=mode)
        summary = (
            f"Deterministic audit flags: {', '.join(flags) or 'none'}."
            if result.backend_mode == "offline_stub"
            else result.content
        )
        return CritiqueResult(
            model_slug=result.model_slug,
            backend_mode=result.backend_mode,
            flags=tuple(flags),
            summary=summary,
        )


class SecurityExplainer:
    """Explains sanitized scanner findings via GLM 5.2 / configurable Token Factory slug."""

    def __init__(self, client: SarvamClient) -> None:
        self.client = client

    def explain(
        self,
        findings: list[ScanFinding],
        *,
        mode: Literal["auto", "offline", "live"] = "auto",
    ) -> dict[str, Any]:
        # Send strictly sanitized rule metadata + already-redacted snippets (never secret values).
        sanitized_items = [
            {
                "rule_id": f.rule_id,
                "family": f.family,
                "severity": f.severity,
                "message": f.message,
                "snippet": f.snippet,
            }
            for f in findings[:20]
        ]
        messages = [
            {
                "role": "system",
                "content": "Explain each sanitized security rule finding and suggest concise remediation steps.",
            },
            {"role": "user", "content": json.dumps({"findings": sanitized_items}, ensure_ascii=False)},
        ]
        res = self.client.chat(messages, model=self.client.config.explainer_model, mode=mode)
        return {
            "model_slug": res.model_slug,
            "backend_mode": res.backend_mode,
            "explanation": (
                f"{len(sanitized_items)} finding(s) sanitized locally; configure live Token Factory for GLM remediation."
                if res.backend_mode == "offline_stub"
                else res.content
            ),
            "reasoning_present": bool(res.reasoning_content),
            "receipt": res.receipt.to_dict(),
        }


class MultilingualBriefWriter:
    """Generates EN / HI / KN preclinical SOP briefs verified against ground-truth JSON."""

    def __init__(self, client: SarvamClient) -> None:
        self.client = client

    @staticmethod
    def _deterministic_brief(t: TrajectorySummary, language: LanguageCode) -> str:
        ood_str = ", ".join(t.ood_flags)
        if language == "hi":
            caveat = " सरोगेट परिणाम — जैविक साक्ष्य नहीं।" if t.provenance == "surrogate_sim" else ""
            ood_part = f" चेतावनी: {ood_str}।" if ood_str else ""
            return (
                f"प्रीक्लिनिकल रिपोर्ट ({t.backend}, नैदानिक नहीं):{caveat} {t.cohort}: "
                f"GPNMB FC {t.gpnmb_fc:.3f}x, CAR-T किलिंग {t.car_t_killing:.4f}, "
                f"कोशिका जीवितता {t.viability:.4f}, बजट बचत {t.budget_saved_pct:.2f}%।{ood_part}"
            )
        if language == "kn":
            caveat = " ಸರೋಗೇಟ್ ಫಲಿತಾಂಶ — ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ." if t.provenance == "surrogate_sim" else ""
            ood_part = f" ಎಚ್ಚರಿಕೆ: {ood_str}." if ood_str else ""
            return (
                f"ಪ್ರೀಕ್ಲಿನಿಕಲ್ ವರದಿ ({t.backend}, ವೈದ್ಯಕೀಯ ಸಲಹೆಯಲ್ಲ):{caveat} {t.cohort}: "
                f"GPNMB FC {t.gpnmb_fc:.3f}x, CAR-T ಕಿಲ್ಲಿಂಗ್ {t.car_t_killing:.4f}, "
                f"ಜೀವಂತಿಕೆ {t.viability:.4f}, ಬಜೆಟ್ ಉಳಿತಾಯ {t.budget_saved_pct:.2f}%.{ood_part}"
            )
        caveat = " surrogate simulation (not biological evidence)." if t.provenance == "surrogate_sim" else ""
        ood_part = f" Warning: {ood_str} flagged." if ood_str else ""
        return (
            f"Preclinical briefing ({t.backend}, not clinical guidance){caveat} on {t.cohort}: "
            f"GPNMB FC {t.gpnmb_fc:.3f}x, CAR-T killing {t.car_t_killing:.4f}, "
            f"viability {t.viability:.4f}, budget saved {t.budget_saved_pct:.2f}%.{ood_part}"
        )

    def write(
        self,
        trajectory: TrajectorySummary,
        *,
        language: LanguageCode = "en",
        mode: Literal["auto", "offline", "live"] = "auto",
    ) -> BriefResult:
        model_slug = select_chat_model(
            trajectory.cohort, self.client.config, role="brief", language=language
        )
        messages = [
            {
                "role": "system",
                "content": (
                    f"Write a concise preclinical SOP brief in language '{language}' strictly citing "
                    "every exact metric, backend name, surrogate/OOD caveat, and non-clinical disclaimer."
                ),
            },
            {"role": "user", "content": json.dumps(trajectory.model_dump(), ensure_ascii=False)},
        ]
        res = self.client.chat(messages, model=model_slug, mode=mode)
        draft = (
            self._deterministic_brief(trajectory, language)
            if res.backend_mode == "offline_stub"
            else res.content
        )
        verdict = verify_brief(draft, trajectory, language=language)
        return BriefResult(
            text=draft,
            language=language,
            model_slug=res.model_slug,
            backend_mode=res.backend_mode,
            verdict=verdict,
        )
