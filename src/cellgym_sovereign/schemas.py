"""Shared Pydantic v2 schemas for CellGym Sovereign."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EgressMode = Literal["airgapped_only", "sovereign_token_factory"]
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
LanguageCode = Literal["en", "hi", "kn"]
BackendProvenance = Literal[
    "live_token_factory",
    "offline_stub",
    "measured_replay",
    "surrogate_sim",
]
ClaimStatus = Literal[
    "VERIFIED",
    "FLAGGED_MISMATCH",
    "FLAGGED_MISSING_CAVEAT",
    "BLOCKED_CLINICAL_CLAIM",
]

SUPPORTED_COHORTS: tuple[str, ...] = ("B-CPAP", "IHH-4", "TPC-1", "PC9", "random_blinded")
SUPPORTED_ASSAYS: tuple[str, ...] = (
    "VIABILITY_ONLY",
    "TARGETED_PANEL_50",
    "BULK_RNA_SEQ",
    "FULL_SCRNA_SEQ",
)
SUPPORTED_COMPOUNDS: tuple[str, ...] = (
    "NVP-BHG712",
    "Marimastat",
    "DMH-1",
    "Tesaglitazar",
    "TGX-221",
    "crizotinib",
    "osimertinib",
    "trametinib",
    "vorinostat",
    "vemurafenib",
    "olaparib",
    "decitabine",
    "bortezomib",
    "dmso_vehicle",
)


class ProtocolSpec(BaseModel):
    """Schema-bounded preclinical experimentation protocol compiled from text, doc, or voice."""

    model_config = ConfigDict(frozen=True)

    goal_summary: str = Field(..., min_length=3, max_length=500)
    language: LanguageCode = "en"
    cohort: Literal["B-CPAP", "IHH-4", "TPC-1", "PC9", "random_blinded"] = "B-CPAP"
    candidates: tuple[str, ...] = Field(default=("NVP-BHG712", "dmso_vehicle"), min_length=1, max_length=8)
    include_control: bool = True
    dose_min_norm: float = Field(default=0.1, ge=0.0, le=1.0)
    dose_max_norm: float = Field(default=0.8, gt=0.0, le=1.0)
    assay: Literal[
        "VIABILITY_ONLY",
        "TARGETED_PANEL_50",
        "BULK_RNA_SEQ",
        "FULL_SCRNA_SEQ",
    ] = "TARGETED_PANEL_50"
    budget_usd: float = Field(default=3000.0, gt=0.0, le=20000.0)
    max_steps: int = Field(default=6, ge=1, le=12)
    seed: int = Field(default=42, ge=0, le=999999)
    planner_mode: Literal["live_token_factory", "offline_stub"] = "offline_stub"
    preclinical_only: Literal[True] = True


class RedactionReceipt(BaseModel):
    """Deterministic provenance receipt emitted by PrivacyGate on every egress check."""

    model_config = ConfigDict(frozen=True)

    payload_sha256_before: str
    payload_sha256_after: str
    redactions_applied: tuple[str, ...]
    redaction_counts: dict[str, int]
    egress_mode: EgressMode
    destination_host: str
    allowed: bool
    block_reason: str | None = None
    timestamp_utc: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "payload_sha256_before": self.payload_sha256_before,
            "payload_sha256_after": self.payload_sha256_after,
            "redactions_applied": list(self.redactions_applied),
            "redaction_counts": dict(self.redaction_counts),
            "egress_mode": self.egress_mode,
            "destination_host": self.destination_host,
            "allowed": self.allowed,
            "block_reason": self.block_reason,
            "timestamp_utc": self.timestamp_utc,
        }


class ScanFinding(BaseModel):
    """Single deterministic finding produced by ``sovereign scan``."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    family: Literal["PROV", "CLIN", "INJ", "SEC", "PRIV"]
    severity: Severity
    path: str
    line: int
    message: str
    snippet: str

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class TrajectoryStep(BaseModel):
    """One sequential experimental step inside a replay or BioLabEnv rollout."""

    model_config = ConfigDict(frozen=True)

    step: int
    action: str
    dosage: str
    assay: str
    gpnmb_fc: float
    car_t_killing: float
    viability: float
    uncertainty: float
    ood_flag: str
    reward: float
    cost_usd: float
    remaining_budget_usd: float


class TrajectorySummary(BaseModel):
    """Ground-truth redacted summary from a local replay or surrogate execution."""

    model_config = ConfigDict(frozen=True)

    cohort: str
    backend: str
    provenance: Literal["measured_replay", "surrogate_sim"]
    drug_queried: str | None = None
    gpnmb_fc: float = Field(..., ge=0.0)
    car_t_killing: float = Field(..., ge=0.0, le=1.0)
    viability: float = Field(..., ge=0.0, le=1.0)
    budget_saved_pct: float = Field(..., ge=0.0, le=100.0)
    budget_usd: float = Field(default=3000.0, gt=0.0)
    spent_usd: float = Field(default=0.0, ge=0.0)
    steps: int = Field(default=1, ge=1)
    steps_trace: tuple[TrajectoryStep, ...] = ()
    ood_flags: tuple[str, ...] = ()
    candidate_provenance: dict[str, str] = Field(default_factory=dict)
    declared_resistant: bool = False
    task_solved: bool = False
    trajectory_sha256: str = ""


class ClaimDiscrepancy(BaseModel):
    """Exact mismatch or missing caveat identified by the deterministic claim verifier."""

    model_config = ConfigDict(frozen=True)

    field: str
    expected: str
    claimed: str
    detail: str


class ClaimVerdict(BaseModel):
    """Deterministic epistemic verification verdict for a generated EN/HI/KN brief."""

    model_config = ConfigDict(frozen=True)

    status: ClaimStatus
    language: LanguageCode
    verified_fields: tuple[str, ...]
    discrepancies: tuple[ClaimDiscrepancy, ...]
    missing_caveats: tuple[str, ...]
    clinical_triggers: tuple[str, ...]
    allow_tts_playback: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "language": self.language,
            "verified_fields": list(self.verified_fields),
            "discrepancies": [d.model_dump() for d in self.discrepancies],
            "missing_caveats": list(self.missing_caveats),
            "clinical_triggers": list(self.clinical_triggers),
            "allow_tts_playback": self.allow_tts_playback,
        }


class AuditEntry(BaseModel):
    """Single immutable record in the SHA-256 hash-chained JSONL audit ledger."""

    model_config = ConfigDict(frozen=True)

    seq: int
    timestamp_utc: str
    session_id: str
    event_type: str
    request_hash: str
    payload: dict[str, Any]
    prev_hash: str
    entry_hash: str

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class LedgerVerificationResult(BaseModel):
    """Integrity report emitted by ``verify_ledger`` and ``sovereign audit verify``."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    path: str
    entries_checked: int
    head_hash: str
    first_bad_seq: int | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()
