"""Sarvam speech adapters: ``saaras:v4`` STT (5 modes + keyterms) and verified TTS gate.

Honors preview TTS embargo strictly: any non-Bulbul override exposes only
``"Sarvam's latest TTS model"`` via :attr:`SovereignConfig.tts_display_name`.
TTS synthesis **refuses** to run unless ``claim_verdict.allow_tts_playback`` is ``True``.
"""

from __future__ import annotations

import os
import re
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.schemas import ClaimVerdict, RedactionReceipt
from cellgym_sovereign.security.privacy_gate import PrivacyGate, PrivacyGateConfig

STTMode = Literal["verbatim", "transcribe", "codemix", "translit", "translate"]
VALID_STT_MODES: frozenset[str] = frozenset(
    {"verbatim", "transcribe", "codemix", "translit", "translate"}
)
DEFAULT_BIO_KEYTERMS: tuple[str, ...] = (
    "GPNMB",
    "TPC-1",
    "B-CPAP",
    "IHH-4",
    "Marimastat",
    "crizotinib",
    "osimertinib",
    "nvp-bhg712",
)
_MARKDOWN_STRIP_RE = re.compile(r"[`*_>#~]+")


class UnverifiedSpeechBlockedError(RuntimeError):
    """Raised when TTS synthesis is attempted on unverified or clinical-flagged text."""


class STTResult(BaseModel):
    """Structured speech-to-text result from ``saaras:v4`` or offline stub."""

    model_config = ConfigDict(frozen=True)

    transcript: str
    mode: STTMode
    model_slug: str
    backend_mode: Literal["live_token_factory", "offline_stub"]
    keyterms: tuple[str, ...]
    language_code: str | None = None
    receipt: RedactionReceipt


class TTSResult(BaseModel):
    """Structured text-to-speech metadata emitted post-verification."""

    model_config = ConfigDict(frozen=True)

    spoken_text: str
    engine_label: str
    backend_mode: Literal["live_token_factory", "offline_stub"]
    char_count: int
    estimated_cost_inr: float
    audio_bytes_len: int
    receipt: RedactionReceipt


def parse_realtime_partial_event(event: dict[str, Any]) -> str | None:
    """Extract partial transcript text from a ``saaras:v4`` Realtime STT WebSocket event."""
    if str(event.get("type") or "").strip() != "transcript.partial":
        return None
    text = event.get("text") or event.get("transcript")
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    return cleaned or None


def _clean_text_for_speech(text: str) -> str:
    cleaned = _MARKDOWN_STRIP_RE.sub("", text)
    return re.sub(r"\s+", " ", cleaned).strip()


class VoiceBridge:
    """Privacy-gated ``saaras:v4`` STT and post-verifier-gated TTS bridge."""

    def __init__(
        self,
        config: SovereignConfig | None = None,
        *,
        privacy_gate: PrivacyGate | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or SovereignConfig.from_env()
        self.privacy_gate = privacy_gate or PrivacyGate(
            PrivacyGateConfig(
                egress_mode=self.config.egress_mode,
                allowed_hosts=self.config.allowed_hosts,
            )
        )
        self._transport = transport

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        stt_mode: STTMode = "codemix",
        keyterms: tuple[str, ...] = DEFAULT_BIO_KEYTERMS,
        language_code: str | None = None,
        mode: Literal["auto", "offline", "live"] = "auto",
        stub_transcript: str = "",
    ) -> STTResult:
        """Transcribe audio using ``saaras:v4`` (all 5 modes + bio keyterms)."""
        if stt_mode not in VALID_STT_MODES:
            raise ValueError(f"Unsupported STT mode {stt_mode!r}; expected {sorted(VALID_STT_MODES)}")

        use_offline = mode == "offline" or (
            mode == "auto"
            and not (
                self.config.stt_base_url
                and self.config.has_api_key
                and self.config.egress_mode == "sovereign_token_factory"
            )
        )
        if use_offline:
            sanitized, receipt = self.privacy_gate.sanitize(
                {"transcript": stub_transcript, "stt_mode": stt_mode, "keyterms": list(keyterms)},
                destination_url="https://offline.stub.local/stt",
            )
            return STTResult(
                transcript=str(sanitized["transcript"]),
                mode=stt_mode,
                model_slug=self.config.stt_model,
                backend_mode="offline_stub",
                keyterms=keyterms,
                language_code=language_code,
                receipt=receipt,
            )

        if not self.config.stt_base_url:
            raise RuntimeError("Missing SARVAM_STT_BASE_URL for live STT call.")
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Missing SARVAM_API_KEY for live STT call.")

        stt_url = self.config.stt_base_url.rstrip("/")
        meta, receipt = self.privacy_gate.redact_and_check(
            {"model": self.config.stt_model, "mode": stt_mode, "keyterms": list(keyterms), "audio_len": len(audio_bytes)},
            destination_url=stt_url,
        )
        headers = {"Authorization": f"Bearer {api_key}", **self.config.zdr_headers()}
        form_data = {
            "model": str(meta["model"]),
            "mode": str(meta["mode"]),
            "keyterms": ",".join(meta["keyterms"]),
        }
        if language_code:
            form_data["language_code"] = language_code

        with httpx.Client(transport=self._transport, timeout=self.config.request_timeout_s) as http:
            resp = http.post(
                stt_url,
                headers=headers,
                data=form_data,
                files={"file": ("query.wav", audio_bytes, "audio/wav")},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Saaras V4 STT failed: HTTP {resp.status_code}")
            body = resp.json()
        raw_text = str(body.get("transcript") or body.get("text") or "")
        safe_text, _ = self.privacy_gate.sanitize(raw_text)
        return STTResult(
            transcript=str(safe_text),
            mode=stt_mode,
            model_slug=self.config.stt_model,
            backend_mode="live_token_factory",
            keyterms=keyterms,
            language_code=body.get("language_code") or language_code,
            receipt=receipt,
        )

    def synthesize(
        self,
        text: str,
        *,
        verdict: ClaimVerdict,
        language_code: str = "en-IN",
        mode: Literal["auto", "offline", "live"] = "auto",
    ) -> TTSResult:
        """Synthesize verified briefing speech; hard-blocks unverified or clinical text."""
        if not verdict.allow_tts_playback or verdict.status != "VERIFIED":
            raise UnverifiedSpeechBlockedError(
                f"TTS synthesis blocked because ClaimVerdict status is {verdict.status!r} "
                "(only VERIFIED briefings may be spoken)."
            )

        spoken = _clean_text_for_speech(text)
        char_count = len(spoken)
        est_cost = self.config.estimate_tts_cost_inr(char_count)
        engine_label = self.config.tts_display_name

        use_offline = mode == "offline" or (
            mode == "auto"
            and not (
                self.config.tts_base_url
                and self.config.has_api_key
                and self.config.egress_mode == "sovereign_token_factory"
            )
        )
        if use_offline:
            sanitized, receipt = self.privacy_gate.sanitize(
                {"text": spoken, "language_code": language_code, "engine": engine_label},
                destination_url="https://offline.stub.local/tts",
            )
            return TTSResult(
                spoken_text=str(sanitized["text"]),
                engine_label=engine_label,
                backend_mode="offline_stub",
                char_count=char_count,
                estimated_cost_inr=est_cost,
                audio_bytes_len=0,
                receipt=receipt,
            )

        if not self.config.tts_base_url:
            raise RuntimeError("Missing SARVAM_TTS_BASE_URL for live TTS call.")
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Missing SARVAM_API_KEY for live TTS call.")

        tts_url = self.config.tts_base_url.rstrip("/")
        payload, receipt = self.privacy_gate.redact_and_check(
            {
                "model": self.config.tts_model,
                "text": spoken,
                "target_language_code": language_code,
            },
            destination_url=tts_url,
        )
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            **self.config.zdr_headers(),
        }
        with httpx.Client(transport=self._transport, timeout=self.config.request_timeout_s) as http:
            resp = http.post(tts_url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"TTS synthesis failed ({engine_label}): HTTP {resp.status_code}")
            audio_len = len(resp.content)

        return TTSResult(
            spoken_text=str(payload["text"]),
            engine_label=engine_label,
            backend_mode="live_token_factory",
            char_count=char_count,
            estimated_cost_inr=est_cost,
            audio_bytes_len=audio_len,
            receipt=receipt,
        )
