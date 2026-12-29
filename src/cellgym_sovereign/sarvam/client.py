"""OpenAI-compatible Sarvam Token Factory & Sarvam 105B client with fail-closed egress.

Every outbound HTTP request passes through :meth:`PrivacyGate.redact_and_check`
before any socket opens. Supports ``offline_stub`` mode (explicitly labeled),
bounded retries on ``429``/``5xx``, configurable Zero-Data-Retention headers,
separate ``reasoning_content`` parsing (for ``glm5.2`` / reasoning models),
reasoning token budget floors, SSE TTFT timing, INR tariff estimation, and
append-only :class:`AuditLedger` logging.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.schemas import RedactionReceipt
from cellgym_sovereign.security.audit_ledger import AuditLedger, hash_json_artifact
from cellgym_sovereign.security.privacy_gate import (
    EgressBlockedError,
    PrivacyGate,
    PrivacyGateConfig,
)

BackendMode = Literal["live_token_factory", "offline_stub"]
_REASONING_MODELS = frozenset({"sarvam-105b", "sarvam-105b-conversations", "glm5.2"})


class SarvamClientError(RuntimeError):
    """Raised when a live Sarvam HTTP request fails after retries or returns bad JSON."""


class ChatCompletionResult(BaseModel):
    """Structured result emitted by :meth:`SarvamClient.chat`."""

    model_config = ConfigDict(frozen=True)

    content: str
    reasoning_content: str | None = None
    model_slug: str
    backend_mode: BackendMode
    latency_ms: float
    ttft_ms: float | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    estimated_cost_inr: float | None = None
    receipt: RedactionReceipt
    request_sha256: str


def _is_reasoning_model(model_slug: str) -> bool:
    low = model_slug.strip().lower()
    return low in _REASONING_MODELS or "deepseek" in low or "glm" in low


def _build_chat_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    if re.search(r"/v\d+$", cleaned):
        return f"{cleaned}/chat/completions"
    return f"{cleaned}/v1/chat/completions"


def _parse_sse_stream(lines: list[str], t0: float) -> tuple[str, str | None, float | None, int, int]:
    """Parse OpenAI-compatible SSE chunks, capturing TTFT, content, reasoning, and usage."""
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    ttft_ms: float | None = None
    tokens_in = 0
    tokens_out = 0
    for raw in lines:
        line = raw.strip()
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        try:
            chunk = json.loads(data_str)
        except ValueError:
            continue
        if not isinstance(chunk, dict):
            continue
        usage = chunk.get("usage")
        if isinstance(usage, dict):
            if usage.get("prompt_tokens") is not None:
                tokens_in = int(usage["prompt_tokens"])
            if usage.get("completion_tokens") is not None:
                tokens_out = int(usage["completion_tokens"])
        raw_choices = chunk.get("choices")
        choices = raw_choices if isinstance(raw_choices, list) else []
        if not choices or not isinstance(choices[0], dict):
            continue
        delta = choices[0].get("delta")
        if not isinstance(delta, dict):
            continue
        text_chunk = delta.get("content")
        reason_chunk = delta.get("reasoning_content")
        if (text_chunk or reason_chunk) and ttft_ms is None:
            ttft_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if isinstance(text_chunk, str):
            content_parts.append(text_chunk)
        if isinstance(reason_chunk, str):
            reasoning_parts.append(reason_chunk)
    reasoning = "".join(reasoning_parts) or None
    return "".join(content_parts), reasoning, ttft_ms, tokens_in, tokens_out


class SarvamClient:
    """Privacy-gated OpenAI-compatible client for Sarvam Token Factory & Sarvam 105B."""

    def __init__(
        self,
        config: SovereignConfig | None = None,
        *,
        privacy_gate: PrivacyGate | None = None,
        audit_ledger: AuditLedger | None = None,
        transport: httpx.BaseTransport | None = None,
        allow_loopback_http: bool = False,
        session_id: str = "default",
        stub_responder: Callable[[str, list[dict[str, Any]], dict[str, Any] | None], str] | None = None,
    ) -> None:
        self.config = config or SovereignConfig.from_env()
        self.privacy_gate = privacy_gate or PrivacyGate(
            PrivacyGateConfig(
                egress_mode=self.config.egress_mode,
                allowed_hosts=self.config.allowed_hosts,
                allow_loopback_http=allow_loopback_http,
            )
        )
        self.audit_ledger = audit_ledger
        self._transport = transport
        self._session_id = session_id
        self._stub_responder = stub_responder
        self.last_result: ChatCompletionResult | None = None

    def _effective_max_tokens(self, model_slug: str, max_tokens: int | None) -> int:
        requested = max_tokens if max_tokens is not None else 1024
        if _is_reasoning_model(model_slug):
            return max(requested, self.config.max_tokens_reasoning)
        return requested

    def _log_audit(
        self,
        *,
        event_type: str,
        request_hash: str,
        receipt: RedactionReceipt,
        model_slug: str,
        backend_mode: BackendMode,
        latency_ms: float = 0.0,
        ttft_ms: float | None = None,
        tokens_in: int | None = 0,
        tokens_out: int | None = 0,
        estimated_cost_inr: float | None = None,
    ) -> None:
        if self.audit_ledger is None:
            return
        self.audit_ledger.record_interaction(
            session_id=self._session_id,
            request_hash=request_hash,
            event_type=event_type,
            redaction_receipt=receipt,
            model_meta={
                "model_slug": model_slug,
                "backend_mode": backend_mode,
                "latency_ms": round(latency_ms, 2),
                "ttft_ms": ttft_ms,
                "tokens_in": None if backend_mode == "offline_stub" else tokens_in,
                "tokens_out": None if backend_mode == "offline_stub" else tokens_out,
                "estimated_cost_inr": estimated_cost_inr,
            },
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        mode: Literal["auto", "offline", "live"] = "auto",
        response_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.1,
        stream: bool = False,
    ) -> ChatCompletionResult:
        """Send a chat completion request through ``PrivacyGate`` and record audit metadata."""
        model_slug = (model or self.config.planner_model).strip()
        effective_max_tokens = self._effective_max_tokens(model_slug, max_tokens)

        payload: dict[str, Any] = {
            "model": model_slug,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
            "stream": stream,
        }
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "sovereign_structured_output",
                    "strict": True,
                    "schema": response_schema,
                },
            }

        req_hash = hash_json_artifact(payload)

        use_offline = mode == "offline" or (
            mode == "auto" and bool(self.config.missing_live_env_vars())
        )
        if use_offline:
            t0 = time.perf_counter()
            sanitized, receipt = self.privacy_gate.sanitize(
                payload, destination_url="https://offline.stub.local/v1/chat/completions"
            )
            if self._stub_responder is not None:
                content = self._stub_responder(model_slug, sanitized["messages"], response_schema)
            else:
                content = json.dumps(
                    {
                        "mode": "offline_stub",
                        "model_slug": model_slug,
                        "note": "Offline stub active; no external Sarvam API call was made.",
                    }
                )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._log_audit(
                event_type="sarvam_chat_stub",
                request_hash=req_hash,
                receipt=receipt,
                model_slug=model_slug,
                backend_mode="offline_stub",
                latency_ms=latency_ms,
                tokens_in=None,
                tokens_out=None,
            )
            res_stub = ChatCompletionResult(
                content=content,
                reasoning_content=None,
                model_slug=model_slug,
                backend_mode="offline_stub",
                latency_ms=latency_ms,
                receipt=receipt,
                request_sha256=req_hash,
            )
            self.last_result = res_stub
            return res_stub

        if not self.config.token_factory_base_url:
            raise SarvamClientError("Missing SARVAM_TOKEN_FACTORY_BASE_URL for live call.")
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        if not api_key:
            raise SarvamClientError("Missing SARVAM_API_KEY for live call.")

        chat_url = _build_chat_url(self.config.token_factory_base_url)
        try:
            sanitized_payload, receipt = self.privacy_gate.redact_and_check(
                payload, destination_url=chat_url
            )
        except EgressBlockedError as exc:
            self._log_audit(
                event_type="egress_blocked",
                request_hash=req_hash,
                receipt=exc.receipt,
                model_slug=model_slug,
                backend_mode="live_token_factory",
            )
            raise

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            **self.config.zdr_headers(),
        }

        last_err: str | None = None
        t0 = time.perf_counter()
        with httpx.Client(
            transport=self._transport,
            timeout=self.config.request_timeout_s,
        ) as http:
            for attempt in range(self.config.max_retries + 1):
                try:
                    resp = http.post(chat_url, headers=headers, json=sanitized_payload)
                except httpx.HTTPError as exc:
                    last_err = f"network error: {exc}"
                    if attempt < self.config.max_retries:
                        time.sleep(min(0.5 * (2**attempt), 2.0))
                        continue
                    raise SarvamClientError(f"Sarvam chat request failed: {last_err}") from exc

                if resp.status_code in {429, 500, 502, 503, 504}:
                    last_err = f"HTTP {resp.status_code}"
                    if attempt < self.config.max_retries:
                        time.sleep(min(0.5 * (2**attempt), 2.0))
                        continue
                    raise SarvamClientError(f"Sarvam chat request failed after retries: {last_err}")

                if resp.status_code >= 400:
                    raise SarvamClientError(f"Sarvam chat rejected with HTTP {resp.status_code}.")

                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                ttft_ms: float | None = None
                if stream:
                    content, reasoning_content, ttft_ms, tokens_in, tokens_out = _parse_sse_stream(
                        resp.text.splitlines(), t0
                    )
                else:
                    try:
                        data = resp.json()
                    except ValueError as exc:
                        raise SarvamClientError("Sarvam chat returned non-JSON response.") from exc
                    if not isinstance(data, dict):
                        raise SarvamClientError("Sarvam chat returned unexpected non-object JSON payload.")
                    raw_choices = data.get("choices")
                    if not isinstance(raw_choices, list) or not raw_choices or not isinstance(raw_choices[0], dict):
                        raise SarvamClientError("Sarvam chat response missing valid choices[0] object.")
                    first_choice = raw_choices[0]
                    msg = first_choice.get("message")
                    if not isinstance(msg, dict):
                        raise SarvamClientError("Sarvam chat response missing choices[0].message object.")
                    content = str(msg.get("content") or "")
                    if not content and first_choice.get("finish_reason") == "length":
                        raise SarvamClientError(
                            "Sarvam chat truncated at finish_reason='length' with empty content; raise max_tokens."
                        )
                    raw_reason = msg.get("reasoning_content")
                    reasoning_content = str(raw_reason) if raw_reason else None
                    raw_usage = data.get("usage")
                    usage = raw_usage if isinstance(raw_usage, dict) else {}
                    tokens_in = int(usage.get("prompt_tokens") or 0)
                    tokens_out = int(usage.get("completion_tokens") or 0)

                est_cost = self.config.estimate_chat_cost_inr(model_slug, tokens_in, tokens_out)
                self._log_audit(
                    event_type="sarvam_chat_live",
                    request_hash=req_hash,
                    receipt=receipt,
                    model_slug=model_slug,
                    backend_mode="live_token_factory",
                    latency_ms=latency_ms,
                    ttft_ms=ttft_ms,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    estimated_cost_inr=est_cost,
                )
                res_live = ChatCompletionResult(
                    content=content,
                    reasoning_content=reasoning_content,
                    model_slug=model_slug,
                    backend_mode="live_token_factory",
                    latency_ms=latency_ms,
                    ttft_ms=ttft_ms,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    estimated_cost_inr=est_cost,
                    receipt=receipt,
                    request_sha256=req_hash,
                )
                self.last_result = res_live
                return res_live

        raise SarvamClientError(f"Sarvam chat request failed: {last_err or 'unknown'}")
