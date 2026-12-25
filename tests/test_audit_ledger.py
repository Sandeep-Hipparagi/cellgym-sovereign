"""Unit tests for the SHA-256 hash-chained AuditLedger and CLI verifier."""

from __future__ import annotations

import json
from pathlib import Path

from cellgym_sovereign.cli import main
from cellgym_sovereign.security import (
    GENESIS_HASH,
    AuditLedger,
    PrivacyGate,
    hash_json_artifact,
    verify_ledger,
)


def test_hash_chain_restart_tamper_and_cli(tmp_path: Path) -> None:
    ledger_path = tmp_path / "audit_ledger.jsonl"
    ledger = AuditLedger(ledger_path)
    e0 = ledger.append("init", session_id="s1", payload={"ok": True}, request_hash="req0")
    assert e0.seq == 0 and e0.prev_hash == GENESIS_HASH

    _, receipt = PrivacyGate().sanitize({"email": "synth@demo.invalid"})
    e1 = ledger.record_interaction(
        session_id="s1",
        request_hash=hash_json_artifact({"q": "tpc1"}),
        redaction_receipt=receipt,
        model_meta={"model": "gemma-4-31b", "ttft_ms": 400},
        trajectory_sha256="abcd1234",
        claim_verdict="VERIFIED",
    )
    assert e1.prev_hash == e0.entry_hash

    e2 = AuditLedger(ledger_path).append("scan", session_id="s1", payload={"total": 0})
    assert e2.seq == 2 and e2.prev_hash == e1.entry_hash

    res = verify_ledger(ledger_path)
    assert res.ok is True and res.entries_checked == 3 and res.head_hash == e2.entry_hash
    assert main(["audit", "verify", str(ledger_path)]) == 0

    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    rec1 = json.loads(lines[1])
    rec1["payload"]["claim_verdict"] = "TAMPERED"
    lines[1] = json.dumps(rec1)
    tampered = tmp_path / "tampered.jsonl"
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    bad = verify_ledger(tampered)
    assert bad.ok is False and bad.first_bad_seq == 1
    assert main(["audit", "verify", str(tampered)]) == 2

    deleted = tmp_path / "deleted.jsonl"
    deleted.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    assert verify_ledger(deleted).ok is False
    assert main(["audit", "verify", str(tmp_path / "missing.jsonl")]) == 2
