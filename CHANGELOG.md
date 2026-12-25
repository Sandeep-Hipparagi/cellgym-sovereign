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

### Added (Milestone 2 — Sarvam Full-Stack Integration, Offline-First)
- Extended `config.py` and `.env.example` with verified Sarvam defaults (`gemma4`, `sarvam-105b`, `glm5.2`, `sarvam-105b-conversations`, `saaras:v4`, `/doc-ai/v1/job/digitise`, `bulbul-v4-flash`, `SARVAM_MAX_TOKENS_REASONING=4096`, configurable ZDR headers and INR tariff JSON).
- Added `sarvam/client.py` (OpenAI-compatible client, `PrivacyGate.redact_and_check()` pre-egress, `reasoning_content` extraction, reasoning `max_tokens` floor, 429/5xx bounded retries, SSE TTFT timing, INR cost estimation, `offline_stub` provenance, `AuditLedger` receipts).
- Added `sarvam/vision_ingest.py` (2-call `/doc-ai/v1/job/digitise` upload/submit/poll handling lowercase `"rejected"`, zip manifest/bbox/confidence extraction, 200 MB / 10-page / PII caps, and local text SOP parser).
- Added `sarvam/voice_bridge.py` (`saaras:v4` 5 modes + bio keyterms + `transcript.partial` event parser; TTS synthesis gated strictly behind `ClaimVerdict.allow_tts_playback=True` with embargo-safe display labeling).
- Added `sarvam/agents.py` (Devanagari/Kannada Indic router to `sarvam-105b`/`sarvam-105b-conversations`, `ProtocolPlanner`, `EpistemicCritic`, `SecurityExplainer`, `MultilingualBriefWriter`).
- Added `lab/runner.py` (air-gapped local `PC9` replay + optional `cellgym>=0.3.0` + labeled `surrogate_sim` fallback).
- Wired `sovereign plan` CLI command and added `scripts/run_sarvam_eval.py` (`--dry-run` default temp sanity vs. `--live` real timestamped receipts under `results/sarvam_eval/`).
- Added mocked HTTP test suites (`test_sarvam_client.py`, `test_vision_ingest.py`, `test_voice_bridge.py`, `test_agents_and_runner.py`).
