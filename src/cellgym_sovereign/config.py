"""Environment-driven configuration loader with fail-closed sovereignty defaults.

Never logs, prints, or stores secret values. Early-access TTS models remain
strictly configurable via env vars and are referred to publicly only as
``"Sarvam's latest TTS model"``.
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from cellgym_sovereign.schemas import EgressMode

PUBLIC_TTS_LABEL = "Bulbul V4 Flash"
PRIVATE_TTS_DISPLAY_LABEL = "Sarvam's latest TTS model"

DEFAULT_PLANNER_MODEL = "gemma-4-31b"
DEFAULT_CRITIC_MODEL = "deepseek-v4.1-flash-1017"
DEFAULT_EXPLAINER_MODEL = "glm-5.3-flash"
DEFAULT_SYNTH_MODEL = "sarvam-105b"
DEFAULT_STT_MODEL = "saaras-v4"
DEFAULT_TTS_MODEL = "bulbul-v4-flash"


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


def extract_https_host(url: str) -> str | None:
    """Return lowercased hostname if ``url`` is a valid HTTPS URL with no whitespace."""
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() == "https" and parsed.hostname:
        return parsed.hostname.lower()
    return None


class SovereignConfig(BaseModel):
    """Top-level runtime configuration resolved from environment variables."""

    model_config = ConfigDict(frozen=True)

    egress_mode: EgressMode = "airgapped_only"
    token_factory_base_url: str = ""
    vision_base_url: str = ""
    stt_base_url: str = ""
    tts_base_url: str = ""
    planner_model: str = DEFAULT_PLANNER_MODEL
    critic_model: str = DEFAULT_CRITIC_MODEL
    explainer_model: str = DEFAULT_EXPLAINER_MODEL
    synth_model: str = DEFAULT_SYNTH_MODEL
    stt_model: str = DEFAULT_STT_MODEL
    tts_model: str = DEFAULT_TTS_MODEL
    allowed_hosts: tuple[str, ...] = ()
    zero_data_retention: bool = True
    request_timeout_s: float = Field(default=30.0, gt=0.0, le=120.0)
    max_retries: int = Field(default=2, ge=0, le=5)

    @property
    def has_api_key(self) -> bool:
        return bool(os.getenv("SARVAM_API_KEY", "").strip())

    @property
    def tts_display_name(self) -> str:
        """Public-safe display label honoring the preview TTS embargo."""
        if self.tts_model.strip().lower() in {"", "bulbul-v4-flash", "bulbul:v4-flash"}:
            return PUBLIC_TTS_LABEL
        return PRIVATE_TTS_DISPLAY_LABEL

    def zdr_headers(self) -> dict[str, str]:
        """Build Zero-Data-Retention request headers for India-hosted Sarvam APIs."""
        if not self.zero_data_retention:
            return {}
        return {
            "X-Zero-Data-Retention": "true",
            "X-Data-Residency": "IN",
        }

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

        return cls(
            egress_mode=resolve_egress_mode(),
            token_factory_base_url=tf_url,
            vision_base_url=vis_url,
            stt_base_url=stt_url,
            tts_base_url=tts_url,
            planner_model=os.getenv("SARVAM_PLANNER_MODEL", DEFAULT_PLANNER_MODEL).strip()
            or DEFAULT_PLANNER_MODEL,
            critic_model=os.getenv("SARVAM_CRITIC_MODEL", DEFAULT_CRITIC_MODEL).strip()
            or DEFAULT_CRITIC_MODEL,
            explainer_model=os.getenv("SARVAM_EXPLAINER_MODEL", DEFAULT_EXPLAINER_MODEL).strip()
            or DEFAULT_EXPLAINER_MODEL,
            synth_model=os.getenv("SARVAM_SYNTH_MODEL", DEFAULT_SYNTH_MODEL).strip()
            or DEFAULT_SYNTH_MODEL,
            stt_model=os.getenv("SARVAM_STT_MODEL", DEFAULT_STT_MODEL).strip()
            or DEFAULT_STT_MODEL,
            tts_model=os.getenv("SARVAM_TTS_MODEL", DEFAULT_TTS_MODEL).strip()
            or DEFAULT_TTS_MODEL,
            allowed_hosts=allowed,
        )
