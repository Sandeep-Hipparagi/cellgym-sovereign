# CellGym Sovereign

[![Hackathon](https://img.shields.io/badge/Sarvam%20Year--End%20Hackathon-Dec%2025--30%2C%202026%20IST-FF5500)](https://github.com/Sandeep-Hipparagi/cellgym-sovereign)
[![License](https://img.shields.io/badge/License-Apache%202.0-0A0A0A)](LICENSE)

*A Split-Plane Sovereign, Voice- & Document-Native, Epistemically Verified Preclinical Experimentation OS built on Sarvam AI.*

> **Preclinical Research Disclaimer:** `cellgym-sovereign` is strictly a **preclinical research and experimental-prioritization system**. Nothing in its code, prompts, UI, PDFs, reports, or spoken outputs constitutes a clinical diagnosis, patient prescribing directive, or treatment claim.

> **Provenance & Backend Policy:** Every execution and briefing explicitly labels its mode (`live_token_factory` vs. `offline_stub`, `measured_replay` vs. `surrogate_sim`). Early-access TTS engines (when configured locally via env vars) are referred to strictly as **"Sarvam's latest TTS model"** with zero preview codenames or private URLs committed.

---

## Split-Plane Architecture

```mermaid
flowchart TB
    subgraph Local["Local / Air-Gapped Plane (Client Host / VPC)"]
        Input["Researcher Input (EN / HI / KN Text, PDF SOP, or Optional Voice)"]
        Gate["PrivacyGate (DPDP PII, SMILES, Matrix & Secret Redaction)"]
        Scan["sovereign scan (PROV / CLIN / INJ / SEC / PRIV + SARIF 2.1.0)"]
        Lab["Local Execution Plane (Optional cellgym>=0.3.0 / PC9 Replay Fixture)"]
        Verify["Deterministic Claim Verifier (EN / HI / KN Ground-Truth Check)"]
        Ledger["SHA-256 Hash-Chained Audit Ledger (sovereign audit verify)"]
    end

    subgraph Sarvam["India Sovereign Plane (Sarvam AI · ZDR)"]
        Vision["Vision 2.1 Extract API (PDF/PNG/JPEG SOPs)"]
        STT["Saaras V4 Realtime STT (codemix + keyterms)"]
        Planner["Gemma 4 31B (~0.40s TTFT / ProtocolSpec)"]
        Critic["DeepSeek V4.1 Flash 1017 (~0.50s TTFT / Epistemic Critic)"]
        Explainer["GLM 5.3 Flash (~0.72s TTFT / Security Explainer)"]
        Synth["Sarvam 105B (EN / HI / KN SOP Briefs)"]
        TTS["Bulbul V4 Flash / Sarvam's latest TTS model (Post-Verifier Only)"]
    end

    Input --> Gate
    Gate -- "Sanitized PDF" --> Vision
    Gate -- "Redacted Audio/Text" --> STT
    Vision --> Planner
    STT --> Planner
    Gate -- "Redacted Metadata + ZDR" --> Planner
    Planner -- "Pydantic ProtocolSpec" --> Lab
    Lab -- "TrajectorySummary JSON" --> Critic
    Lab --> Verify
    Critic --> Verify
    Lab -- "Verified Summary" --> Synth
    Synth --> Verify
    Verify -- "VERIFIED Only" --> TTS
    Scan --> Gate
    Gate -- "Sanitized Rule IDs" --> Explainer
    Gate --> Ledger
    Scan --> Ledger
    Verify --> Ledger
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full threat model, DPDP mapping, and dataset plane map. See [PRIOR_WORK.md](PRIOR_WORK.md) for transparent external-dependency boundaries.

## Quickstart (Offline Milestone 1)

```bash
uv venv --python 3.12
uv pip install -e ".[dev]"
python scripts/verify_hackathon_window.py
sovereign scan . --format md
pytest -q
```

## Status

- **Milestone 0 (Dec 25–26, 2026 IST):** Fresh repo bootstrap, `PRIOR_WORK.md`, architecture doc, date/secret/embargo compliance gate.
- **Milestone 1 (Dec 26, 2026 IST):** Privacy firewall, 5-family scanner (SARIF 2.1.0), SHA-256 hash-chained audit ledger, deterministic EN/HI/KN claim verifier, CLI, and adversarial benchmark suite.
- **Milestone 2 (Dec 27, 2026 IST):** Sarvam Token Factory, Vision 2.1, Saaras V4, TTS adapters, and live benchmark artifacts.
- **Milestone 3 (Dec 28, 2026 IST):** FastAPI backend, editorial 3-tab UI, Indus GitHub workflow, and 3 reproducible demos.
- **Milestone 4 (Dec 29, 2026 IST):** Freeze by `22:00 IST`, final verification gates, submission, and launch posts.
