"""Sarvam AI integrations: Token Factory client, Vision 2.1, Saaras V4, TTS, and Indic agents."""

from cellgym_sovereign.sarvam.agents import (
    EpistemicCritic,
    MultilingualBriefWriter,
    ProtocolPlanner,
    SecurityExplainer,
    detect_indic_script,
    select_chat_model,
)
from cellgym_sovereign.sarvam.client import (
    ChatCompletionResult,
    SarvamClient,
    SarvamClientError,
)
from cellgym_sovereign.sarvam.vision_ingest import (
    DocumentBlock,
    DocumentIngestError,
    VisionIngestResult,
    VisionIngestService,
    parse_protocol_text_locally,
)
from cellgym_sovereign.sarvam.voice_bridge import (
    DEFAULT_BIO_KEYTERMS,
    STTMode,
    STTResult,
    TTSResult,
    UnverifiedSpeechBlockedError,
    VoiceBridge,
    parse_realtime_partial_event,
)

__all__ = [
    "DEFAULT_BIO_KEYTERMS",
    "ChatCompletionResult",
    "DocumentBlock",
    "DocumentIngestError",
    "EpistemicCritic",
    "MultilingualBriefWriter",
    "ProtocolPlanner",
    "STTMode",
    "STTResult",
    "SarvamClient",
    "SarvamClientError",
    "SecurityExplainer",
    "TTSResult",
    "UnverifiedSpeechBlockedError",
    "VisionIngestResult",
    "VisionIngestService",
    "VoiceBridge",
    "detect_indic_script",
    "parse_protocol_text_locally",
    "parse_realtime_partial_event",
    "select_chat_model",
]
