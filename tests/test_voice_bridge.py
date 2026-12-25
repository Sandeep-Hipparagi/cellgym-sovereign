"""Mocked HTTP tests for VoiceBridge (saaras:v4 STT + claim-gated TTS)."""

from __future__ import annotations

import httpx
import pytest

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.sarvam.voice_bridge import (
    DEFAULT_BIO_KEYTERMS,
    UnverifiedSpeechBlockedError,
    VoiceBridge,
    parse_realtime_partial_event,
)
from cellgym_sovereign.schemas import ClaimVerdict


def _voice_cfg(tts_model: str = "bulbul-v4-flash") -> SovereignConfig:
    return SovereignConfig(
        egress_mode="sovereign_token_factory",
        stt_base_url="https://voice.sarvam.invalid/stt",
        tts_base_url="https://voice.sarvam.invalid/tts",
        tts_model=tts_model,
        allowed_hosts=("voice.sarvam.invalid",),
    )


def test_saaras_five_modes_keyterms_and_partial_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    seen_modes: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body_text = req.content.decode("utf-8", errors="ignore")
        for m in ("verbatim", "transcribe", "codemix", "translit", "translate"):
            if f'name="mode"\r\n\r\n{m}' in body_text:
                seen_modes.append(m)
        assert "GPNMB" in body_text and "crizotinib" in body_text
        return httpx.Response(200, json={"transcript": "Screen GPNMB on TPC-1", "language_code": "en-IN"})

    bridge = VoiceBridge(_voice_cfg(), transport=httpx.MockTransport(handler))
    for stt_mode in ("verbatim", "transcribe", "codemix", "translit", "translate"):
        res = bridge.transcribe(b"RIFFWAVE", stt_mode=stt_mode, mode="live")
        assert res.model_slug == "saaras:v4"
        assert res.keyterms == DEFAULT_BIO_KEYTERMS
        assert res.transcript == "Screen GPNMB on TPC-1"
    assert len(seen_modes) == 5

    assert parse_realtime_partial_event({"type": "transcript.partial", "text": "  TPC-1 GPNMB "}) == "TPC-1 GPNMB"
    assert parse_realtime_partial_event({"type": "vad.end", "text": "ignored"}) is None


def test_tts_blocked_unless_verified_and_embargo_label(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    flagged = ClaimVerdict(
        status="FLAGGED_MISMATCH",
        language="en",
        verified_fields=(),
        discrepancies=(),
        missing_caveats=(),
        clinical_triggers=(),
        allow_tts_playback=False,
    )
    bridge = VoiceBridge(_voice_cfg(tts_model="custom-preview-local-only"))
    with pytest.raises(UnverifiedSpeechBlockedError):
        bridge.synthesize("Unverified draft.", verdict=flagged, mode="offline")

    verified = ClaimVerdict(
        status="VERIFIED",
        language="en",
        verified_fields=("gpnmb_fc",),
        discrepancies=(),
        missing_caveats=(),
        clinical_triggers=(),
        allow_tts_playback=True,
    )
    tts_res = bridge.synthesize("**Verified** `GPNMB` summary.", verdict=verified, mode="offline")
    assert tts_res.spoken_text == "Verified GPNMB summary."
    assert tts_res.engine_label == "Sarvam's latest TTS model"
    assert "custom-preview-local-only" not in tts_res.engine_label
    assert tts_res.estimated_cost_inr > 0.0
