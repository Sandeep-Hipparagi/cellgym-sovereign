"""DPDP-aligned bio-data privacy firewall and egress sovereignty gate.

Every outbound request to external APIs (Token Factory, Vision 2.1, Saaras V4,
TTS) passes through :class:`PrivacyGate` before any network call occurs.

- Defaults **fail-closed** to ``airgapped_only`` when ``CELLGYM_EGRESS_MODE`` is unset.
- Never mutates caller input; emits deterministic SHA-256 ``RedactionReceipt`` proofs.
- Zero dependency on ``cellgym``; carries a curated public reference SMILES allowlist.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from cellgym_sovereign.config import extract_https_host, resolve_egress_mode
from cellgym_sovereign.schemas import EgressMode, RedactionReceipt

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_EXPRESSION_FIELD_NAMES = frozenset(
    {
        "expression_matrix",
        "raw_counts",
        "scrna_counts",
        "cell_by_gene",
        "lfc_vector",
        "gene_matrix",
        "counts_matrix",
        "residual_lfc",
        "predicted_expression",
        "baseline_expression",
    }
)
_SECRET_FIELD_NAMES = frozenset(
    {
        "api_key",
        "apikey",
        "sarvam_api_key",
        "openai_api_key",
        "hf_token",
        "access_token",
        "auth_token",
        "bearer_token",
        "refresh_token",
        "client_secret",
        "private_key",
        "secret",
        "secret_key",
        "password",
        "authorization",
    }
)
_PATH_EXTENSIONS = (
    ".py",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".md",
    ".html",
    ".pdf",
    ".npz",
    ".h5ad",
    ".parquet",
    ".tsv",
    ".csv",
    ".txt",
)

# Publicly documented reference SMILES (e.g., PubChem / benchmark references).
PUBLIC_REFERENCE_SMILES: frozenset[str] = frozenset(
    {
        "CC1=C(C=C(C=C1)NC(=O)C2=CC=CC(=C2)C(F)(F)F)C3=NC=NC4=CC=CC=C34",  # NVP-BHG712
        "CC(C)CC(C(=O)NC(C(C)(C)C)C(=O)NC)C(O)C(=O)NO",  # Marimastat
        "CC(C)OC1=CC=C(C=C1)C2=CN3N=C(C=C3N=C2)C4=CC=NC=C4",  # DMH-1
        "CCOS(=O)(=O)OCC1=CC=C(C=C1)CCC(C(=O)O)OCC",  # Tesaglitazar
        "CC1=CC(=O)N2C=CC=CC2=N1",  # TGX-221
        "O=C(CCCCCCC(=O)NC1=CC=CC=C1)NO",  # Vorinostat
        "CCCS(=O)(=O)NC1=C(C(=C(C=C1)F)C(=O)C2=CNC3=C2C=C(C=N3)C4=CC=C(C=C4)Cl)F",  # Vemurafenib
        "C1CC1C(=O)N2CCN(CC2)C(=O)C3=C(C=CC(=C3)CC4=NNC(=O)C5=CC=CC=C54)F",  # Olaparib
        "CS(=O)C",  # DMSO
    }
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "API_SECRET",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
    ),
    (
        "API_SECRET",
        re.compile(
            r"(?<![A-Za-z0-9])(?:sk[-_][A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
            r"|github_pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{16,}"
            r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z\-_]{20,})(?![A-Za-z0-9_-])"
        ),
    ),
    (
        "API_SECRET",
        re.compile(
            r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?![A-Za-z0-9_-])"
        ),
    ),
    (
        "API_SECRET",
        re.compile(r"(?i)\b(?:Bearer(?:%20|\s+)|Basic\s+)[A-Za-z0-9._~+/=-]{12,}"),
    ),
    (
        "API_SECRET",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{16,}=*"),
    ),
)

# Order PII_MRN before PII_AADHAAR so ABHA-ID numbers are classified cleanly as PII_MRN.
PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "PII_MRN",
        re.compile(
            r"(?i)\b(?:mrn|patient[\s_-]*id|subject[\s_-]*id|uhid|abha(?:[\s_-]*id)?|hosp[\s_-]*id)"
            r"(?:\s*[:=#-]\s*[A-Za-z0-9][A-Za-z0-9\-/]{2,24}|\s+[A-Z0-9]*\d[A-Z0-9\-/]{2,20})\b"
        ),
    ),
    (
        "PII_AADHAAR",
        re.compile(
            r"(?i)\baadhaar\s*[:=#-]?\s*\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"
            r"|(?<![A-Za-z0-9])[2-9]\d{3}[\s-]\d{4}[\s-]\d{4}(?![A-Za-z0-9])"
        ),
    ),
    (
        "PII_PAN",
        re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])"),
    ),
    (
        "PII_DOB",
        re.compile(
            r"(?i)\b(?:dob|date\s+of\s+birth|born\s+on)\s*[:=#-]?\s*"
            r"(?:\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b"
        ),
    ),
    (
        "PII_PATIENT_NAME",
        re.compile(
            r"(?i)\bpatient[\s_-]*name\s*[:=]\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}"
        ),
    ),
    (
        "PII_EMAIL",
        re.compile(
            r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.-])"
        ),
    ),
    (
        "PII_PHONE",
        re.compile(
            r"(?<![A-Za-z0-9.])(?:\+91[\s-]?[6-9]\d{4}[\s-]?\d{5}"
            r"|\+\d{1,3}[\s.-]\(?\d{2,4}\)?[\s.-]\d{3,4}[\s.-]\d{3,4}"
            r"|[6-9]\d{4}[\s-]\d{5}"
            r"|[6-9]\d{9})(?![A-Za-z0-9.])"
        ),
    ),
)

_DEFAULT_INTERNAL_COMPOUND_PATTERNS: tuple[str, ...] = (
    r"(?<![A-Za-z0-9_])(?:INTERNAL|PROP|CONF|PRJ|CMPD|DRUG|CHEM|BIOX|LABX)"
    r"[-_][A-Z0-9]{2,}(?:[-_][A-Z0-9]+)*(?![A-Za-z0-9_])",
    r"(?<![A-Za-z0-9_])(?!(?:ISO|RFC|CVE|NIST|ANSI|IEEE|IEC|SHA|AES|TLS|SOC|GSM|GSE)-)"
    r"[A-Z]{2,5}-\d{5,8}[A-Z]?(?![A-Za-z0-9_])",
)

_SMILES_CHAR_RE = re.compile(r"^[A-Za-z0-9@+\-\[\]()=#$./\\%]+$")
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_SMILES_ORGANIC_ATOM_RE = re.compile(r"Cl|Br|[CNOSPFIBcnosp]")
_SMILES_MULTI_ATOM_RE = re.compile(
    r"Cl|Br|Si|Se|As|Na|Mg|Ca|Fe|Zn|Li|Al|Cu|Mn|Co|Ni|Sn|Pt|Au|Ag|Hg|Pb|Ti|Cr|Be|Ge|Sb|Te"
)
_SMILES_INVALID_LOWER_RE = re.compile(r"[adefghijklmqrtuvwxyz]")
_SMILES_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_VALID_BRACKET_ATOM_RE = re.compile(
    r"^\d{0,3}(?:[A-Z][a-z]?|[bcnops])(?:@{1,2})?(?:H\d?)?(?:[+-]\d*)?(?::\d+)?$"
)
_TOKEN_RE = re.compile(r"[^\s,;\"'`<>]+")
_TEXT_VECTOR_RE = re.compile(
    r"(?<!\w)(?:-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?[\s,]+){31,}-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?!\w)"
)


def canonical_sha256(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest for any JSON-serializable payload."""
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_numeric_scalar(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_JSON_ESCAPE_RE = re.compile(r"\\[nrt]")
_INDIC_TO_ASCII_DIGITS = str.maketrans("०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯", "01234567890123456789")


def _is_smiles_token(token: str, allowlist: frozenset[str]) -> bool:
    cleaned = token.strip(".,:;!?()[]{}")
    candidate = token.rstrip(".,:;!?")
    if candidate in allowlist or cleaned in allowlist:
        return False
    if len(candidate) < 15:
        return False
    if _JSON_ESCAPE_RE.search(candidate):
        return False
    if "://" in candidate or candidate.startswith(("/", "-", "sk-", "sk_", "ghp_", "hf_", "AKIA", "AIza")):
        return False
    if candidate.lower().endswith(_PATH_EXTENSIONS):
        return False
    if _HEX_RE.match(candidate):
        return False
    if not _SMILES_CHAR_RE.match(candidate):
        return False
    # Bracket contents must look like chemical atoms (blocks tags like GSE120575[ACCN]).
    for bracket in _SMILES_BRACKET_RE.findall(candidate):
        if not _VALID_BRACKET_ATOM_RE.match(bracket):
            return False
    stripped_multi = _SMILES_MULTI_ATOM_RE.sub("", candidate)
    if _SMILES_INVALID_LOWER_RE.search(stripped_multi):
        return False
    has_structure = any(ch in candidate for ch in ("(", ")", "[", "]", "=", "#"))
    ring_digits = sum(1 for ch in candidate if ch.isdigit())
    if not has_structure and ring_digits < 2:
        return False
    if candidate.count("/") >= 2 and not has_structure:
        return False
    if len(_SMILES_ORGANIC_ATOM_RE.findall(candidate)) < 4:
        return False
    return not (candidate.count(".") >= 3 and not has_structure)


def is_proprietary_smiles(
    text: str,
    *,
    allowlist: frozenset[str] | None = None,
) -> bool:
    """Return True if ``text`` contains a SMILES-like token absent from ``allowlist``."""
    resolved = PUBLIC_REFERENCE_SMILES if allowlist is None else allowlist
    return any(_is_smiles_token(m.group(0), resolved) for m in _TOKEN_RE.finditer(text))


class EgressBlockedError(RuntimeError):
    """Raised when :class:`PrivacyGate` blocks an outbound network call."""

    def __init__(self, message: str, *, receipt: RedactionReceipt) -> None:
        super().__init__(message)
        self.receipt = receipt


class PrivacyGateConfig(BaseModel):
    """Configuration for :class:`PrivacyGate` redaction and host allowlisting."""

    egress_mode: EgressMode = Field(default_factory=resolve_egress_mode)
    allowed_hosts: tuple[str, ...] = ()
    allow_loopback_http: bool = False
    max_numeric_array_len: int = Field(default=32, ge=4, le=10000)
    redact_smiles: bool = True
    allow_public_smiles: bool = True
    internal_compound_patterns: tuple[str, ...] = _DEFAULT_INTERNAL_COMPOUND_PATTERNS


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _env_allowed_hosts() -> tuple[str, ...]:
    import os

    hosts: list[str] = []
    for raw in os.getenv("CELLGYM_ALLOWED_HOSTS", "").split(","):
        cleaned = raw.strip().lower()
        if cleaned and "*" not in cleaned and cleaned not in hosts:
            hosts.append(cleaned)
    for env_key in (
        "SARVAM_TOKEN_FACTORY_BASE_URL",
        "SARVAM_VISION_BASE_URL",
        "SARVAM_STT_BASE_URL",
        "SARVAM_TTS_BASE_URL",
    ):
        host = extract_https_host(os.getenv(env_key, ""))
        if host and host not in hosts:
            hosts.append(host)
    return tuple(hosts)


class PrivacyGate:
    """Scans, redacts, and enforces sovereignty policy on outbound payloads."""

    def __init__(self, config: PrivacyGateConfig | None = None) -> None:
        self.config = config or PrivacyGateConfig()
        self._public_smiles = PUBLIC_REFERENCE_SMILES if self.config.allow_public_smiles else frozenset()
        self._internal_patterns = tuple(
            re.compile(pat) for pat in self.config.internal_compound_patterns
        )
        raw_hosts = self.config.allowed_hosts or _env_allowed_hosts()
        self._allowed_hosts = frozenset(
            h.strip().lower() for h in raw_hosts if h.strip() and "*" not in h
        )

    def _redact_string(self, text: str, counts: Counter[str]) -> str:
        # Strip invisible zero-width formatting characters used to evade redaction regexes.
        out = _ZERO_WIDTH_RE.sub("", text)
        for label, pattern in _SECRET_PATTERNS:
            out, n = pattern.subn(f"[REDACTED:{label}]", out)
            if n:
                counts[label] += n

        # Normalize Devanagari/Kannada digits only when checking PII patterns on a shadow pass.
        pii_input = out.translate(_INDIC_TO_ASCII_DIGITS)
        if pii_input != out:
            shadow = pii_input
            hit_indic_pii = False
            for label, pattern in PII_PATTERNS:
                shadow, n = pattern.subn(f"[REDACTED:{label}]", shadow)
                if n:
                    counts[label] += n
                    hit_indic_pii = True
            if hit_indic_pii:
                out = shadow
        else:
            for label, pattern in PII_PATTERNS:
                out, n = pattern.subn(f"[REDACTED:{label}]", out)
                if n:
                    counts[label] += n

        out, vec_n = _TEXT_VECTOR_RE.subn("[REDACTED:RAW_EXPRESSION_MATRIX]", out)
        if vec_n:
            counts["RAW_EXPRESSION_MATRIX"] += vec_n

        for pattern in self._internal_patterns:
            out, n = pattern.subn("[REDACTED:INTERNAL_COMPOUND]", out)
            if n:
                counts["INTERNAL_COMPOUND"] += n

        if self.config.redact_smiles:
            def _replace(match: re.Match[str]) -> str:
                tok = match.group(0)
                if _is_smiles_token(tok, self._public_smiles):
                    counts["RAW_SMILES"] += 1
                    trailing = tok[len(tok.rstrip(".,:;!?")) :]
                    return f"[REDACTED:RAW_SMILES]{trailing}"
                return tok

            out = _TOKEN_RE.sub(_replace, out)

        return out

    def _is_expression_matrix(
        self, key_lower: str, value: list[Any] | tuple[Any, ...]
    ) -> tuple[bool, str | None]:
        if not value:
            return False, None
        if len(value) >= 2 and all(
            isinstance(row, (list, tuple))
            and len(row) >= 4
            and all(_is_numeric_scalar(x) for x in row)
            for row in value
        ):
            return True, f"{len(value)}x{len(value[0])}"
        if all(_is_numeric_scalar(x) for x in value) and (
            len(value) >= self.config.max_numeric_array_len
            or (key_lower in _EXPRESSION_FIELD_NAMES and len(value) >= 8)
        ):
            return True, f"{len(value)}"
        return False, None

    def _walk(self, obj: Any, counts: Counter[str], *, key_hint: str = "") -> Any:
        key_lower = key_hint.strip().lower()
        if isinstance(obj, dict):
            result: dict[Any, Any] = {}
            for k, v in obj.items():
                k_str = str(k)
                k_low = k_str.strip().lower()
                if (
                    k_low in _SECRET_FIELD_NAMES
                    and isinstance(v, str)
                    and v.strip()
                    and not v.strip().startswith("[REDACTED")
                ):
                    counts["SECRET_FIELD"] += 1
                    result[k] = "[REDACTED:SECRET_FIELD]"
                    continue
                result[k] = self._walk(v, counts, key_hint=k_str)
            return result
        if isinstance(obj, (list, tuple)):
            is_mat, shape = self._is_expression_matrix(key_lower, obj)
            if is_mat:
                counts["RAW_EXPRESSION_MATRIX"] += 1
                return {
                    "_redacted": "RAW_EXPRESSION_MATRIX",
                    "shape": shape,
                    "reason": "raw expression vectors stay on local host",
                }
            return [self._walk(item, counts, key_hint=key_hint) for item in obj]
        if isinstance(obj, str):
            return self._redact_string(obj, counts)
        return obj

    def _validate_destination(self, destination_url: str | None) -> tuple[str, str | None]:
        if not destination_url or not destination_url.strip():
            return "", "missing_destination_url"
        cleaned = destination_url.strip()
        if any(ch.isspace() for ch in cleaned):
            return "", "malformed_destination_url"
        parsed = urlparse(cleaned)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower()
        if not host:
            return "", "malformed_destination_url"
        if scheme != "https" and not (
            self.config.allow_loopback_http and scheme == "http" and host in _LOOPBACK_HOSTS
        ):
            return host, f"insecure_scheme:{scheme or 'none'}"
        if host not in self._allowed_hosts:
            return host, f"host_not_allowlisted:{host}"
        return host, None

    def sanitize(
        self,
        payload: Any,
        *,
        destination_url: str | None = None,
    ) -> tuple[Any, RedactionReceipt]:
        """Return a redacted deep copy of ``payload`` and a deterministic receipt."""
        before_hash = canonical_sha256(payload)
        counts: Counter[str] = Counter()
        sanitized = self._walk(payload, counts)
        after_hash = canonical_sha256(sanitized)
        host = (urlparse(destination_url.strip()).hostname or "").lower() if destination_url else ""
        receipt = RedactionReceipt(
            payload_sha256_before=before_hash,
            payload_sha256_after=after_hash,
            redactions_applied=tuple(sorted(counts.keys())),
            redaction_counts=dict(sorted(counts.items())),
            egress_mode=self.config.egress_mode,
            destination_host=host,
            allowed=False,
            block_reason="preview_only",
            timestamp_utc=_utc_now_iso(),
        )
        return sanitized, receipt

    def redact_and_check(
        self,
        payload: Any,
        *,
        destination_url: str,
    ) -> tuple[Any, RedactionReceipt]:
        """Alias for :meth:`enforce_egress`: redact payload and enforce sovereignty gate."""
        return self.enforce_egress(payload, destination_url=destination_url)

    def enforce_egress(
        self,
        payload: Any,
        *,
        destination_url: str,
    ) -> tuple[Any, RedactionReceipt]:
        """Redact ``payload`` and enforce egress mode + HTTPS host allowlist."""
        before_hash = canonical_sha256(payload)
        counts: Counter[str] = Counter()
        sanitized = self._walk(payload, counts)
        after_hash = canonical_sha256(sanitized)
        host = (urlparse(destination_url.strip()).hostname or "").lower() if destination_url else ""

        if self.config.egress_mode == "airgapped_only":
            receipt = RedactionReceipt(
                payload_sha256_before=before_hash,
                payload_sha256_after=after_hash,
                redactions_applied=tuple(sorted(counts.keys())),
                redaction_counts=dict(sorted(counts.items())),
                egress_mode=self.config.egress_mode,
                destination_host=host,
                allowed=False,
                block_reason="egress_mode_airgapped_only",
                timestamp_utc=_utc_now_iso(),
            )
            raise EgressBlockedError(
                "Outbound egress blocked: CELLGEMMA/CELLGYM egress mode is 'airgapped_only'.",
                receipt=receipt,
            )

        checked_host, block_reason = self._validate_destination(destination_url)
        if block_reason is not None:
            receipt = RedactionReceipt(
                payload_sha256_before=before_hash,
                payload_sha256_after=after_hash,
                redactions_applied=tuple(sorted(counts.keys())),
                redaction_counts=dict(sorted(counts.items())),
                egress_mode=self.config.egress_mode,
                destination_host=checked_host,
                allowed=False,
                block_reason=block_reason,
                timestamp_utc=_utc_now_iso(),
            )
            raise EgressBlockedError(
                f"Outbound egress blocked ({block_reason}) for host {checked_host!r}.",
                receipt=receipt,
            )

        receipt = RedactionReceipt(
            payload_sha256_before=before_hash,
            payload_sha256_after=after_hash,
            redactions_applied=tuple(sorted(counts.keys())),
            redaction_counts=dict(sorted(counts.items())),
            egress_mode=self.config.egress_mode,
            destination_host=checked_host,
            allowed=True,
            block_reason=None,
            timestamp_utc=_utc_now_iso(),
        )
        return sanitized, receipt
