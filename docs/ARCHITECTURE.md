# CellGym Sovereign — Split-Plane Architecture & Threat Model

> **Preclinical Disclaimer:** `cellgym-sovereign` is strictly a **preclinical research and experimental-prioritization tool**. Nothing in its code, UI, API, PDFs, or audio outputs provides clinical diagnosis, dosing, or patient-treatment guidance.

## 1. Split-Plane Architecture

```mermaid
flowchart TB
    subgraph Local["Local / Air-Gapped Plane (Client Hardware / VPC)"]
        User["Researcher (EN / HI / KN)"]
        Doc["Synthetic Preclinical SOP PDF / Image"]
        Mic["Optional Voice Query"]
        Gate["PrivacyGate (privacy_gate.py)"]
        Scan["Security & Safety Scanner (scanner.py)"]
        Runner["Local Lab Runner (optional cellgym>=0.3.0 / pc9_replay_sample.json)"]
        Verifier["Deterministic Claim Verifier (claim_verifier.py)"]
        Ledger["Append-Only SHA-256 Audit Ledger (audit_ledger.py)"]
    end

    subgraph Sarvam["India Sovereign Plane (Sarvam AI · ISO 27001 / SOC 2 Type II · ZDR)"]
        Vision["Vision 2.1 Extract API"]
        STT["Saaras V4 Realtime STT"]
        Planner["gemma4 (Gemma 4 31B · ProtocolSpec)"]
        Critic["sarvam-105b (configurable: DeepSeek V4.1 Flash)"]
        Explainer["glm5.2 (configurable: GLM 5.3 Flash)"]
        Synth["sarvam-105b / sarvam-105b-conversations (EN / HI / KN)"]
        TTS["Bulbul V4 Flash / optional Sarvam's latest TTS model"]
    end

    subgraph Gov["GitHub / Indus Governance Plane"]
        CI[".github/workflows/ci.yml + verify_hackathon_window.py"]
        SARIF[".github/workflows/sovereign-scan.yml (SARIF 2.1.0)"]
        Indus["Indus GitHub App Connector (PR Review & Audit Digest)"]
    end

    User --> Gate
    Doc --> Gate
    Mic --> Gate
    Gate -- "Sanitized PDF" --> Vision
    Gate -- "Redacted audio/text" --> STT
    Vision --> Planner
    STT --> Planner
    Gate -- "Redacted Metadata (sovereign_token_factory)" --> Planner
    Planner -- "Strict Pydantic ProtocolSpec" --> Runner
    Runner -- "Redacted TrajectorySummary" --> Critic
    Runner --> Verifier
    Critic --> Verifier
    Runner -- "Verified Facts" --> Synth
    Synth --> Verifier
    VerifyGate["Post-Verifier Output Gate"]
    Verifier --> VerifyGate
    VerifyGate -- "VERIFIED Only" --> TTS
    Scan --> Gate
    Gate -- "Sanitized Rule IDs + Redacted Snippets" --> Explainer
    Gate --> Ledger
    Scan --> Ledger
    Verifier --> Ledger
    CI --> SARIF
    SARIF --> Indus
```

## 2. Dataset & Processing Plane Map

| Layer | Sarvam / Local Component | Input Dataset / Artifact | Processing Plane | Egress Rule |
| :--- | :--- | :--- | :--- | :--- |
| Document Ingest | Vision 2.1 Extract API | `fixtures/sample_protocols/` | Redact PII first, then extract -> `ProtocolSpec` | Sanitized PDF only |
| Voice Input | Saaras V4 STT (`codemix`, `keyterm`) | Spoken queries (`GPNMB`, `TPC-1`, `crizotinib`, `osimertinib`) | Stream transcript -> `PrivacyGate` -> planner | Redacted audio/text only |
| Protocol Planner | `gemma4` (Gemma 4 31B, Token Factory) | Redacted hypothesis/SOP JSON | Compiles Pydantic `ProtocolSpec` (bounded doses/steps/budget) | India ZDR API |
| Epistemic Critic | `sarvam-105b` (env-configurable: DeepSeek V4.1 Flash 1017) | Protocol + trajectory summary | Flags missing `dmso_vehicle`, overclaiming, unflagged OOD | India ZDR API |
| Security Explainer | `glm5.2` (env-configurable: GLM 5.3 Flash) | Redacted rule IDs + sanitized snippets | Explains findings & suggests remediation patches | India ZDR API |
| Simulation / Replay | Local runner (`cellgym>=0.3.0` optional) | `fixtures/pc9_replay_sample.json` + surrogate `thyroid_gpnmb` | Strictly local / air-gapped | Zero raw row egress |
| Multilingual Brief | Sarvam 105B | Verified trajectory summary JSON | EN / HI / KN preclinical SOP briefs | India ZDR API |
| Voice Output | Bulbul V4 Flash / optional `"Sarvam's latest TTS model"` | Post-verifier text only | Blocks unverified or clinical outputs | Post-verifier only |
| PR Governance | Indus + GitHub Actions | PR diffs & SARIF 2.1.0 | Automated scan + hackathon window compliance | GitHub PR checks |

## 3. Threat Model & Failure Modes

| Threat | Mitigation | Verification |
| :--- | :--- | :--- |
| Raw expression vector, proprietary compound, SMILES, or secret egress | `PrivacyGate` redacts outbound payloads before HTTP send; catalog SMILES allowlist | `tests/test_privacy_gate.py` |
| Accidental outbound call when air-gapped | `CELLGYM_EGRESS_MODE` defaults **fail-closed** to `airgapped_only`; raises `EgressBlockedError` with receipt | `tests/test_privacy_gate.py` |
| Non-HTTPS redirect / SSRF via env URL | Strict `https://` + explicit host allowlist (no wildcards) | `tests/test_privacy_gate.py` |
| Prompt injection bypassing bio guardrails | `INJ-001..003` detection + Pydantic-bounded `ProtocolSpec` | `tests/test_scanner.py` |
| Clinical diagnosis, dosing, or cure claim | `CLIN-001..003` (disclaimer-negation aware) + `BLOCKED_CLINICAL_CLAIM` | `tests/test_scanner.py`, `tests/test_claim_verifier.py` |
| Hallucinated numeric metric or omitted OOD/surrogate caveat | Deterministic EN/HI/KN `claim_verifier.py` checks against `TrajectorySummary` | `tests/test_claim_verifier.py` |
| Unsafe YAML / pickle / `torch.load` / `eval` / `shell=True` / hardcoded secret | `SEC-001..004` AST + YAML/HTML scanner with SARIF 2.1.0 | `tests/test_scanner.py` |
| Audit log tampering | Append-only SHA-256 hash chain (`prev_hash -> entry_hash`); exit code `2` on edit/delete | `tests/test_audit_ledger.py` |
| Embargoed preview TTS codename or key leak | `scripts/verify_hackathon_window.py` + `EMBARGO_BLOCKLIST` env var + `.gitignore` | `tests/test_hackathon_window.py` |

## 4. DPDP Act 2023 Alignment

| Principle | Control |
| :--- | :--- |
| Data Minimization | Raw expression vectors (`>=32` numeric items / 2D matrices) and non-allowlisted SMILES stripped before egress |
| Personal Data Protection | Redacts Aadhaar-style, PAN-style, MRN/UHID/ABHA/patient IDs, DOB, patient names, emails, and `+91`/intl phone numbers |
| Purpose Limitation & Residency | Explicit host allowlist targeting India-hosted Sarvam Token Factory with zero-data-retention headers |
| Accountability | Deterministic `RedactionReceipt` (`payload_sha256_before`, `payload_sha256_after`, `redactions_applied[]`) logged in hash-chained JSONL |
| Fail-Closed Default | Missing `CELLGYM_EGRESS_MODE` defaults to `airgapped_only` |
