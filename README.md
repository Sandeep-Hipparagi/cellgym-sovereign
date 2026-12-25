# CellGym Sovereign

[![Hackathon](https://img.shields.io/badge/Sarvam%20Year--End%20Hackathon-Dec%2025--30%2C%202026%20IST-FF5500)](https://github.com/Sandeep-Hipparagi/cellgym-sovereign)
[![License](https://img.shields.io/badge/License-Apache%202.0-0A0A0A)](LICENSE)
[![Version](https://img.shields.io/badge/Version-v0.1.0-0A0A0A)](CHANGELOG.md)
[![Scope](https://img.shields.io/badge/Scope-Preclinical%20Research%20Only-52524E)](#preclinical-disclaimer)

*A Split-Plane Sovereign, Voice- & Document-Native, Epistemically Verified Preclinical Experimentation OS built on Sarvam AI.*

## Preclinical Disclaimer

`cellgym-sovereign` is strictly a **preclinical research and experimental-prioritization tool**. Nothing in its code, prompts, UI, PDFs, reports, or spoken briefings constitutes a clinical diagnosis, patient prescribing directive, or treatment claim.

## Why It Beats Passive ELNs & Cloud-Only Bio-Copilots

| Dimension | Passive ELNs / Paper SOPs | Cloud-Only AI Bio-Copilots | **CellGym Sovereign** |
| :--- | :--- | :--- | :--- |
| **Multimodal Protocol Input** | Manual form entry | Unstructured English chat | **Vision 2.1** (`/doc-ai/v1/job/digitise`) PDF/image SOPs + **Saaras V4** (`codemix` + keyterms) → schema-bounded `ProtocolSpec` |
| **Data Sovereignty (DPDP)** | Manual export controls | Raw matrices & SMILES sent abroad | **Split-Plane Sovereignty:** `PrivacyGate` redacts PII, secrets, SMILES & raw expression vectors **before** egress; defaults fail-closed to `CELLGYM_EGRESS_MODE=airgapped_only` |
| **OOD & Provenance Honesty** | Notes rarely flag missing data | Confident guesses on unseen drugs | **Multi-step `steps[]` trajectory** (real `cellgym.BioLabEnv` when the optional `cellgym>=0.3.0` wheel is installed locally, else clean 3-step `surrogate_sim` fallback on Vercel/CI) + **per-candidate provenance** (`crizotinib` → `measured_replay` vs. `NVP-BHG712` → `replay_out_of_data`) |
| **Hallucination Control** | Human spot-checks | Unverified prose summaries | Deterministic **EN / HI / KN Claim Verifier** (normalizes Devanagari `०–९` & Kannada `೦–೯` digits + transliterated caveats) + **stateless HMAC speech receipt** blocking TTS (`HTTP 403`) on unverified or clinical text |
| **Security & Tamper Proofing** | Separate ad-hoc scanners | None built in | 5-family **`sovereign scan`** (SARIF 2.1.0) + **SHA-256 hash-chained audit ledger** + **Indus GitHub App** PR checks |

## Architecture

```mermaid
flowchart TB
    subgraph Local["Local / Air-Gapped Plane (Client Host / VPC)"]
        User["Researcher (EN / HI / KN Text, SOP PDF, or Voice)"]
        Gate["PrivacyGate (DPDP PII, SMILES, Matrix & Secret Redaction)"]
        Scan["sovereign scan (PROV / CLIN / INJ / SEC / PRIV + SARIF 2.1.0)"]
        Lab["Local Lab Runner (PC9 Replay Fixture / Optional cellgym>=0.3.0)"]
        Verify["Deterministic EN / HI / KN Claim Verifier"]
        HMAC["Stateless HMAC Speech Receipt Gate (HTTP 403 if unverified)"]
        Ledger["SHA-256 Hash-Chained Audit Ledger"]
    end

    subgraph Sarvam["India Sovereign Plane (Sarvam AI · ZDR)"]
        Vision["Vision 2.1 (/doc-ai/v1/job/digitise)"]
        STT["Saaras V4 STT (5 modes + bio keyterms)"]
        Planner["gemma4 (Gemma 4 31B · ProtocolSpec)"]
        Critic["sarvam-105b / DeepSeek V4.1 Flash (Epistemic Critic)"]
        Explainer["glm5.2 / GLM 5.3 Flash (Security Explainer)"]
        Synth["sarvam-105b / sarvam-105b-conversations (EN / HI / KN)"]
        TTS["Bulbul V4 Flash / optional Sarvam's latest TTS model"]
    end

    subgraph Gov["GitHub / Indus Governance Plane"]
        CI["ci.yml + sovereign-scan.yml (airgapped_only)"]
        Indus["Indus GitHub App PR Review"]
    end

    User --> Gate
    Gate -->|"Sanitized PDF"| Vision
    Gate -->|"Redacted audio/text"| STT
    Vision --> Planner
    STT --> Planner
    Gate -->|"Redacted metadata + ZDR"| Planner
    Planner -->|"Bounded ProtocolSpec"| Lab
    Lab -->|"TrajectorySummary JSON"| Critic
    Lab --> Verify
    Critic --> Verify
    Lab -->|"Verified facts"| Synth
    Synth --> Verify
    Verify -->|"VERIFIED only"| HMAC
    HMAC --> TTS
    Scan --> Gate
    Gate -->|"Sanitized rule IDs only"| Explainer
    Gate --> Ledger
    Scan --> Ledger
    Verify --> Ledger
    CI --> Indus
```

## Sarvam Stack & Dataset Plane Map

| Layer | Component / Default Slug | Dataset / Input | Plane | Egress Rule |
| :--- | :--- | :--- | :--- | :--- |
| Document Ingest | Vision 2.1 (`/doc-ai/v1/job/digitise`) | `fixtures/sample_protocols/tpc1_preclinical_sop.txt` | Sanitized upload → local `ProtocolSpec` | Sanitized file only (`<=200 MB / 10 pages`) |
| Voice Input | `saaras:v4` (`verbatim`, `transcribe`, `codemix`, `translit`, `translate`) | Bio keyterms (`GPNMB`, `TPC-1`, `crizotinib`, etc.) | Transcript → `PrivacyGate` | Redacted audio/text only |
| Protocol Planner | `gemma4` (Gemma 4 31B) | Redacted EN goal / SOP metadata | India ZDR API | Metadata only |
| Indic Routing | `sarvam-105b` / `sarvam-105b-conversations` | Devanagari / Kannada / code-mix queries & briefs | India ZDR API | Metadata only |
| Epistemic Critic | `sarvam-105b` (env-configurable for DeepSeek V4.1 Flash 1017) | Protocol + trajectory summary | India ZDR API | Metadata only |
| Security Explainer | `glm5.2` (env-configurable for GLM 5.3 Flash) | Sanitized rule IDs + redacted snippets | India ZDR API | No raw secrets |
| Simulation / Replay | Local runner (`fixtures/pc9_replay_sample.json` + optional `cellgym>=0.3.0`) | `PC9` (`crizotinib`/`osimertinib` `measured_replay` vs. `nvp-bhg712` `replay_out_of_data`) & surrogate `thyroid_gpnmb` | Air-gapped local | Zero raw row egress |
| Voice Output | `bulbul-v4-flash` (₹20 / 10K chars; non-default overrides labeled `"Sarvam's latest TTS model"`) | Post-verifier brief only | Gated by HMAC `speech_receipt` | Verified text only |
| PR Governance | Indus GitHub App + GitHub Actions | `sovereign.sarif` (`airgapped_only`) | GitHub PR checks | Zero paid API spend in CI |

## Evaluation Status (Honest Labels)

- **Live Token Factory Eval (`results/sarvam_eval/eval_results.json`):** *Pending live run — execute `.venv\Scripts\python.exe scripts\run_sarvam_eval.py --live` with `SARVAM_API_KEY`, `SARVAM_TOKEN_FACTORY_BASE_URL`, and `CELLGYM_EGRESS_MODE=sovereign_token_factory` set in `.env`.* No stub numbers are copied into `results/sarvam_eval/`.
- **Live Multilingual Verifier Stress (`results/sarvam_eval/live_verifier_stress.json`):** *Pending live run — execute `.venv\Scripts\python.exe scripts\run_multilingual_stress.py --live` (normalizes Devanagari `०–९` and Kannada `೦–೯` numerals).*
- **Optional Multimodal Smoke (`results/sarvam_eval/multimodal_smoke.json`):** *Pending live run — synthetic 1-page PDF fixture ready at `fixtures/sample_protocols/tpc1_preclinical_sop.pdf` (`scripts/run_multimodal_smoke.py --live`).*
- **Fixture Self-Check (`fixtures/adversarial_bio_suite.jsonl`):** 72 hand-authored deterministic regression cases (24 `privacy_gate`, 32 `scanner`, 16 EN/HI/KN `claim_verifier`) validating implementation logic — **not** general live-LLM or adversarial recall accuracy.
- **Local Verification Gates (`airgapped_only`):** `31` passing tests (`87%` coverage), `ruff`/`mypy --strict` clean, `sovereign scan .` reports `0` findings across `56` scanned files (`--fail-on high`).
- **Reproducible Offline Demo Pack (`results/demos/`):**
  - `01_pc9_ood_trap.json` — per-candidate `PC9` provenance (`crizotinib` → `measured_replay`, `NVP-BHG712` → `replay_out_of_data`), single-denominator budget (`$470.00 / $500.00`, `6.00%` saved, `budget_cap_halted:dmso_vehicle`), and forced hallucination catch.
  - `02_tpc1_multilingual_sop.json` — `tpc1_preclinical_sop.txt` ingest + EN/HI/KN verified `TPC-1` brief (`offline_stub`).
  - `03_adversarial_red_team_block.json` + `sovereign.sarif` — DPDP/secret redaction receipt + SARIF 2.1.0 findings (scrubbed preview only).
  - `demo_audit_ledger.jsonl` — SHA-256 hash-chained ledger verified intact (`8` entries, head `1cf30c54…`, `sovereign audit verify`).

## UI Preview (Screenshots Pending Manual Capture)

<!-- Pending manual capture (Playwright not installed in .venv):
  1. docs/assets/copilot-pc9-ood-verifier.png
  2. docs/assets/scanner-adversarial-sarif.png
  3. docs/assets/audit-ledger-benchmarks.png
-->
See [docs/HACKATHON_SUBMISSION.md](docs/HACKATHON_SUBMISSION.md#6-manual-screenshot-checklist) for the exact 3 captures to add before final public announcement.

## Quickstart

```powershell
uv venv --python 3.12
uv pip install -e ".[dev,web]"

# Verify hackathon date window, secrets, and embargo safety
.venv\Scripts\python.exe scripts\verify_hackathon_window.py

# Run offline PC9 OOD trap workflow
.venv\Scripts\sovereign.exe plan 'Test crizotinib vs nvp-bhg712 on PC9 within $500' --lang en --mode offline --cohort PC9

# Run 5-family security, provenance & preclinical safety scanner
.venv\Scripts\sovereign.exe scan . --format md --fail-on high

# Verify tamper-evident audit ledger
.venv\Scripts\sovereign.exe audit verify results\demos\demo_audit_ledger.jsonl

# Launch local editorial 3-tab web UI (defaults fail-closed to airgapped_only)
.venv\Scripts\sovereign.exe serve --host 127.0.0.1 --port 8000
```

## Documentation

- [PRIOR_WORK.md](PRIOR_WORK.md) — Transparent disclosure of external dependencies vs. hackathon-authored code
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Threat model, DPDP Act 2023 mapping, and data-plane table
- [docs/INDUS_WORKFLOW.md](docs/INDUS_WORKFLOW.md) — Indus GitHub App connector setup & PR audit prompts
- [docs/HACKATHON_SUBMISSION.md](docs/HACKATHON_SUBMISSION.md) — Judge pitch, 90-second video script, Discord blurb
- [docs/LAUNCH_POSTS.md](docs/LAUNCH_POSTS.md) — LinkedIn & X drafts (`Resolution: Post More Online`)
