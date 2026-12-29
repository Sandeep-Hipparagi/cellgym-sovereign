"""Environment-driven configuration loader with fail-closed sovereignty defaults.

Uses ``CELLGYM_EGRESS_MODE`` (``airgapped_only`` default fail-closed vs.
``sovereign_token_factory``). Never prints or commits secrets. Non-default
TTS overrides are referred to publicly solely as ``"Sarvam's latest TTS model"``.
"""

from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from cellgym_sovereign.schemas import EgressMode

PUBLIC_TTS_LABEL = "Bulbul V4 Flash"
PRIVATE_TTS_DISPLAY_LABEL = "Sarvam's latest TTS model"

# Confirmed Sarvam API defaults (dashboard slugs remain env-overridable).
DEFAULT_PLANNER_MODEL = "gemma4"
DEFAULT_CRITIC_MODEL = "sarvam-105b"  # Set SARVAM_CRITIC_MODEL to DeepSeek V4.1 Flash 1017 slug once verified
DEFAULT_EXPLAINER_MODEL = "glm5.2"  # Set SARVAM_EXPLAINER_MODEL to GLM 5.3 Flash slug once verified
DEFAULT_MULTILINGUAL_MODEL = "sarvam-105b"
DEFAULT_VOICE_CHAT_MODEL = "sarvam-105b-conversations"
DEFAULT_STT_MODEL = "saaras:v4"
DEFAULT_TTS_MODEL = "bulbul-v4-flash"  # Hyphen default kept for env/tests; sovereign_brain/sarvam_voice.py normalizes to colon API slug bulbul:v4-flash (tts_display_name accepts both).
DEFAULT_DOC_AI_PATH = "/doc-ai/v1/job/digitise"
DEFAULT_ZDR_HEADER_NAME = "X-Zero-Data-Retention"
DEFAULT_ZDR_HEADER_VALUE = "true"
DEFAULT_MAX_TOKENS_REASONING = 4096

# Configurable INR tariff estimates (Bulbul V4 Flash confirmed at ₹20 / 10K chars).
DEFAULT_TTS_INR_PER_10K_CHARS = 20.0


def resolve_egress_mode(explicit_mode: str | None = None) -> EgressMode:
    """Resolve egress mode from explicit value or ``CELLGYM_EGRESS_MODE`` (fail-closed)."""
    raw = (
        explicit_mode
        if explicit_mode is not None
        else os.getenv("CELLGYM_EGRESS_MODE", "")
    ).strip().lower()
    if not raw or raw == "airgapped_only":
        return "airgapped_only"
    if raw == "sovereign_token_factory":
        return "sovereign_token_factory"
    raise ValueError(
        f"Invalid CELLGYM_EGRESS_MODE {raw!r}; expected 'airgapped_only' or 'sovereign_token_factory'."
    )


def _is_disallowed_ip(host: str) -> bool:
    """Return True if ``host`` parses as a private, loopback, link-local, or reserved IP literal."""
    import ipaddress

    cleaned = host.strip("[]").lower()
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def extract_https_host(url: str) -> str | None:
    """Return lowercased hostname if ``url`` is a valid public HTTPS URL with no userinfo/whitespace."""
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    host = parsed.hostname.lower()
    if host == "localhost" or _is_disallowed_ip(host):
        return None
    return host


def _parse_optional_tariffs(raw: str) -> dict[str, tuple[float, float]]:
    """Parse optional ``SARVAM_TARIFF_INR_PER_1M_JSON`` mapping model -> [in_inr, out_inr]."""
    import math

    cleaned = raw.strip()
    if not cleaned:
        return {}
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, tuple[float, float]] = {}
    for model, rates in parsed.items():
        if isinstance(rates, (list, tuple)) and len(rates) == 2:
            try:
                r_in = float(rates[0])
                r_out = float(rates[1])
            except (TypeError, ValueError):
                continue
            if math.isfinite(r_in) and math.isfinite(r_out) and r_in >= 0.0 and r_out >= 0.0:
                out[str(model)] = (r_in, r_out)
    return out


class SovereignConfig(BaseModel):
    """Top-level runtime configuration resolved from environment variables."""

    model_config = ConfigDict(frozen=True)

    egress_mode: EgressMode = "airgapped_only"
    token_factory_base_url: str = ""
    vision_base_url: str = ""
    doc_ai_path: str = DEFAULT_DOC_AI_PATH
    stt_base_url: str = ""
    tts_base_url: str = ""
    planner_model: str = DEFAULT_PLANNER_MODEL
    critic_model: str = DEFAULT_CRITIC_MODEL
    explainer_model: str = DEFAULT_EXPLAINER_MODEL
    multilingual_model: str = DEFAULT_MULTILINGUAL_MODEL
    voice_chat_model: str = DEFAULT_VOICE_CHAT_MODEL
    stt_model: str = DEFAULT_STT_MODEL
    tts_model: str = DEFAULT_TTS_MODEL
    zdr_header_name: str = DEFAULT_ZDR_HEADER_NAME
    zdr_header_value: str = DEFAULT_ZDR_HEADER_VALUE
    max_tokens_reasoning: int = Field(default=DEFAULT_MAX_TOKENS_REASONING, ge=256, le=32768)
    tts_inr_per_10k_chars: float = Field(default=DEFAULT_TTS_INR_PER_10K_CHARS, ge=0.0)
    model_tariffs_inr_per_1m: dict[str, tuple[float, float]] = Field(default_factory=dict)
    allowed_hosts: tuple[str, ...] = ()
    zero_data_retention: bool = True
    request_timeout_s: float = Field(default=30.0, gt=0.0, le=120.0)
    max_retries: int = Field(default=2, ge=0, le=5)

    @property
    def has_api_key(self) -> bool:
        return bool(os.getenv("SARVAM_API_KEY", "").strip())

    @property
    def synth_model(self) -> str:
        """Alias for ``multilingual_model`` kept for backward compatibility."""
        return self.multilingual_model

    @property
    def tts_display_name(self) -> str:
        """Public-safe display label honoring the preview TTS embargo."""
        if self.tts_model.strip().lower() in {"", "bulbul-v4-flash", "bulbul:v4-flash", "bulbul:v4"}:
            return PUBLIC_TTS_LABEL
        return PRIVATE_TTS_DISPLAY_LABEL

    def zdr_headers(self) -> dict[str, str]:
        """Build configurable Zero-Data-Retention headers for India-hosted Sarvam APIs."""
        if not self.zero_data_retention or not self.zdr_header_name.strip():
            return {}
        return {
            self.zdr_header_name.strip(): self.zdr_header_value.strip() or "true",
            "X-Data-Residency": "IN",
        }

    def estimate_chat_cost_inr(self, model: str, tokens_in: int, tokens_out: int) -> float | None:
        """Estimate chat cost in INR if a tariff entry is configured for ``model``."""
        rates = self.model_tariffs_inr_per_1m.get(model)
        if rates is None:
            return None
        in_rate, out_rate = rates
        return round((tokens_in * in_rate + tokens_out * out_rate) / 1_000_000.0, 6)

    def estimate_tts_cost_inr(self, char_count: int) -> float:
        """Estimate TTS cost in INR (Bulbul V4 Flash default ₹20 / 10,000 chars)."""
        return round((max(0, char_count) / 10_000.0) * self.tts_inr_per_10k_chars, 6)

    def missing_live_env_vars(self) -> list[str]:
        """List required environment variables missing for live Token Factory execution."""
        missing: list[str] = []
        if not self.has_api_key:
            missing.append("SARVAM_API_KEY")
        if not self.token_factory_base_url:
            missing.append("SARVAM_TOKEN_FACTORY_BASE_URL")
        if self.egress_mode != "sovereign_token_factory":
            missing.append("CELLGYM_EGRESS_MODE=sovereign_token_factory")
        return missing

    @classmethod
    def from_env(cls) -> SovereignConfig:
        """Load configuration from environment without exposing secret values."""
        tf_url = os.getenv("SARVAM_TOKEN_FACTORY_BASE_URL", "").strip()
        vis_url = os.getenv("SARVAM_VISION_BASE_URL", "").strip()
        stt_url = os.getenv("SARVAM_STT_BASE_URL", "").strip()
        tts_url = os.getenv("SARVAM_TTS_BASE_URL", "").strip()
        doc_ai_path = os.getenv("SARVAM_DOC_AI_PATH", DEFAULT_DOC_AI_PATH).strip() or DEFAULT_DOC_AI_PATH
        if "doc-digitization" in doc_ai_path.lower():
            raise ValueError(
                "Retired Document AI path detected in SARVAM_DOC_AI_PATH; "
                f"use '{DEFAULT_DOC_AI_PATH}' instead."
            )

        explicit_hosts = [
            h.strip().lower()
            for h in os.getenv("CELLGYM_ALLOWED_HOSTS", "").split(",")
            if h.strip() and "*" not in h
        ]
        derived_hosts: list[str] = []
        for candidate in (tf_url, vis_url, stt_url, tts_url):
            host = extract_https_host(candidate)
            if host and host not in derived_hosts:
                derived_hosts.append(host)
        allowed = tuple(dict.fromkeys((*explicit_hosts, *derived_hosts)))

        multilingual = (
            os.getenv("SARVAM_MULTILINGUAL_MODEL", "").strip()
            or os.getenv("SARVAM_SYNTH_MODEL", "").strip()
            or DEFAULT_MULTILINGUAL_MODEL
        )
        max_reasoning_raw = os.getenv("SARVAM_MAX_TOKENS_REASONING", str(DEFAULT_MAX_TOKENS_REASONING)).strip()
        max_reasoning = max(256, min(32768, int(max_reasoning_raw))) if max_reasoning_raw.isdigit() else DEFAULT_MAX_TOKENS_REASONING

        return cls(
            egress_mode=resolve_egress_mode(),
            token_factory_base_url=tf_url,
            vision_base_url=vis_url,
            doc_ai_path=doc_ai_path,
            stt_base_url=stt_url,
            tts_base_url=tts_url,
            planner_model=os.getenv("SARVAM_PLANNER_MODEL", DEFAULT_PLANNER_MODEL).strip() or DEFAULT_PLANNER_MODEL,
            critic_model=os.getenv("SARVAM_CRITIC_MODEL", DEFAULT_CRITIC_MODEL).strip() or DEFAULT_CRITIC_MODEL,
            explainer_model=os.getenv("SARVAM_EXPLAINER_MODEL", DEFAULT_EXPLAINER_MODEL).strip() or DEFAULT_EXPLAINER_MODEL,
            multilingual_model=multilingual,
            voice_chat_model=os.getenv("SARVAM_VOICE_CHAT_MODEL", DEFAULT_VOICE_CHAT_MODEL).strip() or DEFAULT_VOICE_CHAT_MODEL,
            stt_model=os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL).strip() or DEFAULT_STT_MODEL,
            tts_model=os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL,
            zdr_header_name=os.getenv("SARVAM_ZDR_HEADER_NAME", DEFAULT_ZDR_HEADER_NAME).strip() or DEFAULT_ZDR_HEADER_NAME,
            zdr_header_value=os.getenv("SARVAM_ZDR_HEADER_VALUE", DEFAULT_ZDR_HEADER_VALUE).strip() or DEFAULT_ZDR_HEADER_VALUE,
            max_tokens_reasoning=max_reasoning,
            model_tariffs_inr_per_1m=_parse_optional_tariffs(os.getenv("SARVAM_TARIFF_INR_PER_1M_JSON", "")),
            allowed_hosts=allowed,
        )
