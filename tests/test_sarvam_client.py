"""Mocked HTTP tests for SarvamClient (zero live network calls)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.sarvam.client import SarvamClient
from cellgym_sovereign.security import AuditLedger, EgressBlockedError, verify_ledger


def _live_cfg(base_url: str = "https://tf.sarvam.invalid") -> SovereignConfig:
    return SovereignConfig(
        egress_mode="sovereign_token_factory",
        token_factory_base_url=base_url,
        allowed_hosts=("tf.sarvam.invalid",),
        max_retries=2,
        model_tariffs_inr_per_1m={"glm5.2": (10.0, 20.0)},
    )


def test_airgapped_mode_blocks_live_call_and_audits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    ledger_path = tmp_path / "ledger.jsonl"
    ledger = AuditLedger(ledger_path)
    cfg = SovereignConfig(
        egress_mode="airgapped_only",
        token_factory_base_url="https://tf.sarvam.invalid",
        allowed_hosts=("tf.sarvam.invalid",),
    )
    called = {"count": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        called["count"] += 1
        return httpx.Response(200, json={})

    client = SarvamClient(cfg, audit_ledger=ledger, transport=httpx.MockTransport(handler))
    with pytest.raises(EgressBlockedError) as exc_info:
        client.chat([{"role": "user", "content": "Hello"}], mode="live")
    assert called["count"] == 0
    assert exc_info.value.receipt.block_reason == "egress_mode_airgapped_only"
    check = verify_ledger(ledger_path)
    assert check.ok is True and check.entries_checked == 1


def test_redaction_zdr_reasoning_max_tokens_and_429_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    monkeypatch.setattr("cellgym_sovereign.sarvam.client.time.sleep", lambda _s: None)
    ledger_path = tmp_path / "ledger.jsonl"
    ledger = AuditLedger(ledger_path)
    captured: list[dict[str, Any]] = []
    attempts = {"n": 0}
    fake_secret = "sk-" + "synth" + "0" * 20

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        body = json.loads(req.content.decode("utf-8"))
        captured.append({"headers": dict(req.headers), "body": body, "url": str(req.url)})
        if attempts["n"] == 1:
            return httpx.Response(429, json={"error": "rate_limit"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "Safe remediation summary.",
                            "reasoning_content": "Checked sanitized rule IDs.",
                        }
                    }
                ],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            },
        )

    client = SarvamClient(_live_cfg(), audit_ledger=ledger, transport=httpx.MockTransport(handler))
    res = client.chat(
        [{"role": "user", "content": f"Audit donor@demo.invalid with {fake_secret}"}],
        model="glm5.2",
        mode="live",
        max_tokens=128,
    )
    assert attempts["n"] == 2
    assert res.backend_mode == "live_token_factory"
    assert res.reasoning_content == "Checked sanitized rule IDs."
    assert res.estimated_cost_inr == round((1000 * 10.0 + 500 * 20.0) / 1_000_000.0, 6)
    sent_body = captured[0]["body"]
    assert sent_body["max_tokens"] == 4096  # Reasoning floor enforced
    sent_msg = sent_body["messages"][0]["content"]
    assert "donor@demo.invalid" not in sent_msg
    assert fake_secret not in sent_msg
    assert captured[0]["headers"]["x-zero-data-retention"] == "true"
    assert captured[0]["headers"]["x-data-residency"] == "IN"
    assert "PII_EMAIL" in res.receipt.redactions_applied
    assert "API_SECRET" in res.receipt.redactions_applied
    assert verify_ledger(ledger_path).ok is True


def test_sse_stream_ttft_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "unit-test-key")
    sse_body = "\n".join(
        [
            'data: {"choices":[{"delta":{"reasoning_content":"think..."}}]}',
            'data: {"choices":[{"delta":{"content":"Hello "}}]}',
            'data: {"choices":[{"delta":{"content":"world"},"finish_reason":"stop"}],"usage":{"prompt_tokens":12,"completion_tokens":4}}',
            "data: [DONE]",
        ]
    )
    seen_bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(req.content.decode("utf-8")))
        return httpx.Response(200, text=sse_body, headers={"content-type": "text/event-stream"})

    client = SarvamClient(_live_cfg(), transport=httpx.MockTransport(handler))
    res = client.chat([{"role": "user", "content": "hi"}], model="gemma4", mode="live", stream=True)
    assert res.content == "Hello world"
    assert res.reasoning_content == "think..."
    assert res.ttft_ms is not None and res.ttft_ms >= 0.0
    assert res.tokens_in == 12 and res.tokens_out == 4
    assert client.last_result is res
    # gemma4 contract: never send reasoning_effort or thinking fields; keep requested max_tokens.
    assert "reasoning_effort" not in seen_bodies[0]
    assert "thinking" not in seen_bodies[0]
    assert seen_bodies[0]["max_tokens"] == 1024


def test_eval_dotenv_loader_respects_existing_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    script = Path(__file__).resolve().parent.parent / "scripts" / "run_sarvam_eval.py"
    spec = importlib.util.spec_from_file_location("run_sarvam_eval", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nCELLGYM_EGRESS_MODE=sovereign_token_factory\nSARVAM_TEST_LOAD_ONLY=ok_val\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CELLGYM_EGRESS_MODE", "airgapped_only")
    monkeypatch.delenv("SARVAM_TEST_LOAD_ONLY", raising=False)
    loaded = mod.load_dotenv_file(env_file)
    assert loaded == 1
    assert __import__("os").environ["CELLGYM_EGRESS_MODE"] == "airgapped_only"
    assert __import__("os").environ["SARVAM_TEST_LOAD_ONLY"] == "ok_val"
