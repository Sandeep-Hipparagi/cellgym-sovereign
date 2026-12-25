# Changelog

All notable changes to `cellgym-sovereign` are documented here. Dates use IST (`+05:30`).

## [0.1.0] - 2026-12-25

### Added (Milestone 0 — Bootstrap & Date Anchor)
- Fresh standalone repository initialized for the Sarvam Year-End Hackathon (Dec 25–30, 2026 IST).
- Added Apache 2.0 `LICENSE`, `.gitignore`, `.env.example`, `PRIOR_WORK.md`, `pyproject.toml`, `README.md`, and `docs/ARCHITECTURE.md`.
- Added `scripts/verify_hackathon_window.py` enforcing event date window, secret hygiene, embargo safety, and preclinical disclaimer rules.

## [0.1.0] - 2026-12-26

### Added (Milestone 1 — Security & Verification Core)
- Added `schemas.py` and `config.py` with fail-closed `airgapped_only` default, Zero-Data-Retention headers, explicit HTTPS host allowlist, and embargo-safe TTS display labeling.
- Added `security/privacy_gate.py` (DPDP-aligned PII, secret, raw expression matrix, internal compound, and non-allowlisted SMILES redaction with strict bracket-atom checking).
- Added `security/audit_ledger.py` (append-only SHA-256 hash-chained JSONL ledger + tamper verifier).
- Added `security/scanner.py` (5 families: `PROV`, `CLIN`, `INJ`, `SEC` AST + YAML, `PRIV`; Markdown/JSON/SARIF 2.1.0 outputs).
- Added `verification/claim_verifier.py` (deterministic EN / HI / KN metric, cohort, backend provenance, OOD caveat, and clinical-claim verifier gating TTS playback).
- Added `cli.py` (`sovereign scan`, `sovereign audit verify`, `sovereign verify-window`, plus explicit Milestone-2/3-pending `plan` and `serve`).
- Added curated `fixtures/adversarial_bio_suite.jsonl` (72 cases), `fixtures/pc9_replay_sample.json`, `fixtures/sample_protocols/tpc1_preclinical_sop.txt`, and unit tests.
