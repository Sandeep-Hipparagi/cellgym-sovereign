"""Append-only SHA-256 hash-chained JSONL audit ledger for CellGym Sovereign."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from cellgym_sovereign.schemas import (
    AuditEntry,
    LedgerVerificationResult,
    RedactionReceipt,
)
from cellgym_sovereign.security.privacy_gate import canonical_sha256

GENESIS_HASH = "0" * 64
_REQUIRED_KEYS = (
    "seq",
    "timestamp_utc",
    "session_id",
    "event_type",
    "request_hash",
    "payload",
    "prev_hash",
    "entry_hash",
)


def hash_json_artifact(data: Any) -> str:
    """Return a deterministic SHA-256 hex digest for a JSON-serializable artifact."""
    return canonical_sha256(data)


def compute_entry_hash(
    *,
    seq: int,
    timestamp_utc: str,
    session_id: str,
    event_type: str,
    request_hash: str,
    payload: dict[str, Any],
    prev_hash: str,
) -> str:
    """Compute SHA-256 over the canonical JSON representation of an audit record."""
    body = {
        "seq": seq,
        "timestamp_utc": timestamp_utc,
        "session_id": session_id,
        "event_type": event_type,
        "request_hash": request_hash,
        "payload": payload,
        "prev_hash": prev_hash,
    }
    encoded = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}


def _lock_for_path(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


class AuditLedger:
    """Thread-safe append-only SHA-256 hash-chained JSONL audit ledger."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = _lock_for_path(self.path)
        self._next_seq = 0
        self._prev_hash = GENESIS_HASH
        with self._lock:
            self._sync_tail()

    def _sync_tail(self) -> None:
        if not self.path.exists():
            return
        lines = [
            line.strip()
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if not lines:
            return
        try:
            last = json.loads(lines[-1])
        except ValueError as exc:
            raise ValueError(f"Corrupt tail record in audit ledger {self.path}: {exc}") from exc
        if not isinstance(last, dict) or "seq" not in last or "entry_hash" not in last:
            raise ValueError(f"Malformed tail record in audit ledger {self.path}.")
        self._next_seq = int(last["seq"]) + 1
        self._prev_hash = str(last["entry_hash"])

    def append(
        self,
        event_type: str,
        *,
        session_id: str,
        payload: dict[str, Any],
        request_hash: str = "",
        timestamp_utc: str | None = None,
    ) -> AuditEntry:
        """Append one hash-chained event record to disk."""
        ts = timestamp_utc or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._lock:
            # Re-sync tail under shared per-path lock so separate AuditLedger instances never fork the chain.
            self._sync_tail()
            seq = self._next_seq
            prev_hash = self._prev_hash
            normalized_payload: dict[str, Any] = json.loads(
                json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
            )
            entry_hash = compute_entry_hash(
                seq=seq,
                timestamp_utc=ts,
                session_id=session_id,
                event_type=event_type,
                request_hash=request_hash,
                payload=normalized_payload,
                prev_hash=prev_hash,
            )
            entry = AuditEntry(
                seq=seq,
                timestamp_utc=ts,
                session_id=session_id,
                event_type=event_type,
                request_hash=request_hash,
                payload=normalized_payload,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(
                    json.dumps(entry.to_dict(), sort_keys=True, ensure_ascii=False) + "\n"
                )
            self._next_seq = seq + 1
            self._prev_hash = entry_hash
            return entry

    def record_interaction(
        self,
        *,
        session_id: str,
        request_hash: str,
        event_type: str = "sovereign_interaction",
        redaction_receipt: RedactionReceipt | None = None,
        model_meta: dict[str, Any] | None = None,
        trajectory_sha256: str | None = None,
        claim_verdict: str | None = None,
        scan_summary: dict[str, Any] | None = None,
    ) -> AuditEntry:
        """Record a structured Sovereign interaction without raw secret material."""
        payload: dict[str, Any] = {}
        if redaction_receipt is not None:
            payload["redaction_receipt"] = redaction_receipt.to_dict()
        if model_meta is not None:
            payload["model_meta"] = dict(model_meta)
        if trajectory_sha256 is not None:
            payload["trajectory_sha256"] = trajectory_sha256
        if claim_verdict is not None:
            payload["claim_verdict"] = claim_verdict
        if scan_summary is not None:
            payload["scan_summary"] = dict(scan_summary)
        return self.append(
            event_type,
            session_id=session_id,
            request_hash=request_hash,
            payload=payload,
        )


def verify_ledger(path: str | Path) -> LedgerVerificationResult:
    """Verify hash-chain integrity across every record in ``path``."""
    ledger_path = Path(path)
    if not ledger_path.is_file():
        return LedgerVerificationResult(
            ok=False,
            path=str(ledger_path),
            entries_checked=0,
            head_hash=GENESIS_HASH,
            reason=f"Ledger file not found: {ledger_path}",
        )
    try:
        raw_lines = ledger_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return LedgerVerificationResult(
            ok=False,
            path=str(ledger_path),
            entries_checked=0,
            head_hash=GENESIS_HASH,
            reason=f"Unable to read ledger: {exc}",
        )

    expected_seq = 0
    expected_prev = GENESIS_HASH
    checked = 0
    for line_no, raw_line in enumerate(raw_lines, start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=expected_seq,
                reason=f"Invalid JSON on line {line_no}: {exc}",
            )
        if not isinstance(record, dict):
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=expected_seq,
                reason=f"Line {line_no} is not a JSON object.",
            )
        missing = [k for k in _REQUIRED_KEYS if k not in record]
        if missing:
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=expected_seq,
                reason=f"Line {line_no} missing keys: {', '.join(missing)}",
            )
        seq = record["seq"]
        if not isinstance(seq, int) or isinstance(seq, bool) or seq != expected_seq:
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=expected_seq,
                reason=f"Sequence mismatch on line {line_no}: expected {expected_seq}, got {seq!r}.",
            )
        if record["prev_hash"] != expected_prev:
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=seq,
                reason=f"Broken prev_hash link at seq {seq}.",
            )
        payload = record["payload"]
        if not isinstance(payload, dict):
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=seq,
                reason=f"Payload at seq {seq} is not a JSON object.",
            )
        recomputed = compute_entry_hash(
            seq=seq,
            timestamp_utc=str(record["timestamp_utc"]),
            session_id=str(record["session_id"]),
            event_type=str(record["event_type"]),
            request_hash=str(record["request_hash"]),
            payload=payload,
            prev_hash=str(record["prev_hash"]),
        )
        if record["entry_hash"] != recomputed:
            return LedgerVerificationResult(
                ok=False,
                path=str(ledger_path),
                entries_checked=checked,
                head_hash=expected_prev,
                first_bad_seq=seq,
                reason=f"entry_hash mismatch at seq {seq} (record tampered).",
            )
        expected_prev = recomputed
        expected_seq += 1
        checked += 1

    return LedgerVerificationResult(
        ok=True,
        path=str(ledger_path),
        entries_checked=checked,
        head_hash=expected_prev,
    )
