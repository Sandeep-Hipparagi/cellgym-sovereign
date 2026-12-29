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

### Added (Milestone 3 — Editorial Web UI, Indus Workflow & Reproducible Demos)
- Added `candidate_provenance` per-drug tracking on `TrajectorySummary` (`PC9`: `crizotinib` → `measured_replay`, `NVP-BHG712` → `replay_out_of_data`).
- Built FastAPI backend (`src/cellgym_sovereign/web/app.py`) with CSP/nosniff/no-referrer headers, server-side `allow_tts_playback` cache preventing spoofing, Vercel temp ledger handling, and endpoints (`/`, `/api/health`, `/api/privacy/preview`, `/api/copilot/run`, `/api/copilot/sop-upload`, `/api/copilot/speak`, `/api/scan`, `/api/audit/status`, `/api/benchmarks`).
- Built accessible, zero-CDN, zero-`.innerHTML` editorial 3-tab UI (`src/cellgym_sovereign/web/templates/index.html`) in `#FAF9F6` / `#0A0A0A` / `#FF5500`.
- Wired `sovereign serve` (`--host`, `--port`, `--reload`) using lazy `uvicorn` import.
- Pinned `CELLGYM_EGRESS_MODE: airgapped_only` in `.github/workflows/ci.yml` and new `.github/workflows/sovereign-scan.yml` (SARIF 2.1.0 artifact + optional Code Scanning upload).
- Added `docs/INDUS_WORKFLOW.md`, thin Vercel ASGI shim (`api/index.py`, `vercel.json`, `.vercelignore`, `requirements.txt`), `scripts/generate_demos.py`, and reproducible demo artifacts under `results/demos/`.
- Added `tests/test_web_app.py` (pinned `airgapped_only`).

### Added (Milestone 4 — Pre-Deploy Hardening, Submission Kit & Release Freeze)
- Replaced in-memory speech cache with stateless `HMAC-SHA256` `speech_receipt` tokens (`CELLGYM_RECEIPT_SECRET` with ephemeral process-local dev warning) surviving Vercel multi-worker hops while rejecting tampered, expired, or spoofed `allow_tts_playback=true` requests (`HTTP 403`).
- Hardened `api/index.py` import path (`parents[1] / "src"`) and `.vercelignore` (keeps `fixtures/` and `results/sarvam_eval/`, excludes `.venv/`, `tests/`, `docs/`, `scripts/`, `dist/`, `build/`, `results/_tmp*/`), smoke-tested cleanly from `%TEMP%` with `PYTHONPATH=""`.
- Rewrote judge-ready `README.md` with honest eval status (`results/sarvam_eval/` pending `--live`), added `docs/HACKATHON_SUBMISSION.md` (pitch, 90s demo video script, manual screenshot checklist, Discord `#community-buildathons` blurb), and added embargo-safe `docs/LAUNCH_POSTS.md` (LinkedIn + X 4-post thread).
- Expanded `tests/test_web_app.py` covering valid, tampered-text, tampered-signature, expired, and spoofed HMAC speech receipts.
- Added zero-dependency `.env` loader (never overrides explicit shell env vars like CI `CELLGYM_EGRESS_MODE=airgapped_only`) and full per-case `SarvamClient.last_result` telemetry (`latency_ms`, `ttft_ms`, `tokens_in`, `tokens_out`, `estimated_cost_inr`, `reasoning_present`, `redaction_receipt`, `candidate_provenance`) to `scripts/run_sarvam_eval.py`.

### Added (Milestone 5 — Multi-Step Biological Core, Indic Numeral Verifier & PR Readiness)
- Upgraded `schemas.py` (`TrajectoryStep`, `budget_usd`, `spent_usd`, `steps_trace`), `lab/runner.py` (multi-step `PC9` replay trace, real external `cellgym.BioLabEnv` sequential protocol ending in `DECLARE_RESISTANT` on stalled `TPC-1` killing, plus 3-step `surrogate_sim` fallback), `web/app.py` (`steps[]` payload), and Tab 1 UI (`stepsTableBody` + budget utilization bar).
- Hardened `verification/claim_verifier.py` to normalize Devanagari (`०–९`) and Kannada (`೦–೯`) digits, `×`/`％`/`।` punctuation, localized/mixed-script paraphrases, and transliterated clinical/surrogate keywords.
- Added `scripts/run_multilingual_stress.py`, `scripts/make_sample_pdf.py`, 1-page synthetic `fixtures/sample_protocols/tpc1_preclinical_sop.pdf`, and `scripts/run_multimodal_smoke.py`.
- Fixed `README.md` anchor link (`#6-manual-screenshot-checklist`), explicit `results/sarvam_eval/` artifact paths, `HACKATHON_SUBMISSION.md` test count/video cue sheet/telemetry fields, and `LAUNCH_POSTS.md` default-vs-configurable model slugs.

### Fixed (Milestone 6 — Vercel Build Fix, Dual-Mode Runner & Contract Audit)
- Fixed Vercel `BUILD_FAILED` (`cellgym>=0.3.0` unsatisfiable in PyPI during Vercel's `uv lock` step; no `uv.lock` is committed to the repo — CI installs via `pip install -e ".[dev]"`): removed unpublished `cellgym` optional extra from `pyproject.toml`, added `fastapi>=0.115.0` to core `dependencies`, added `[tool.vercel] entrypoint = "api.index:app"`, and modernized `vercel.json` (`$schema` + `functions` replacing legacy `builds`/`routes`).
- Hardened `_has_optional_cellgym()` in `lab/runner.py` to catch `ValueError` when `sys.modules["cellgym"] = None`, ensuring clean 3-step `surrogate_sim` fallback on Vercel while using real `cellgym.BioLabEnv` locally.
- Verified `gemma4` payload contract omits `reasoning_effort`/`thinking` fields with a regression assertion in `tests/test_sarvam_client.py`.
- Updated `PRIOR_WORK.md` and `README.md` to reflect local-wheel `cellgym` installation vs. PyPI-only Vercel builds.

### Changed (Milestone 7 — Editorial UI Polish, Single-Denominator Budget & Doc Sync)
- Applied the editorial Swiss-lab design system (`93352e4`) and `.agent/skills/cellgym-editorial-ui/SKILL.md`, fixing single-denominator `PC9` budget accounting (`$470.00 / $500.00`, `6.00%` saved, `budget_cap_halted:dmso_vehicle`).
- Synced doc counts and ledger hashes (`31` passing tests / `87%` coverage, `56` scanned files / `0` findings, `demo_audit_ledger.jsonl` `8` entries / head `1cf30c54…`) across `README.md` and `docs/HACKATHON_SUBMISSION.md` while keeping live Token Factory metrics strictly pending.
- Added 3 UI micro-fixes in `src/cellgym_sovereign/web/templates/index.html`: appended ` · halted (cap)` on `budget_cap_halted:<name>` candidate provenance chips, updated `PC9` `COHORT` sublabel to `replay fixture (mixed)` when `replay_out_of_data` is present, and styled `input[type="file"]::file-selector-button` to match editorial tonal buttons.

## [0.1.0] - 2026-12-27

### Added & Fixed (Milestone 8 — Pre-Flight UX, Indic Parity, Surface B Archive & Final Assets)
- **Surface A UX fixes (`src/cellgym_sovereign/web/templates/index.html`, `48,986 / 49,152` bytes, `0` `.innerHTML`, `0` external CDNs):**
  - Added plain-English preclinical mission line, 3-step Start Here guide, and compact glossary (`PC9`, `TPC-1`, `GPNMB`, `OOD`, `HMAC`, `SARIF`, `ZDR`, `offline_stub`) inside cold-start `#receiptBox`; tightened vertical spacing so all 3 CTAs sit above the fold at `1280×720`.
  - Fixed `PC9` trajectory table clipping (`COST / LEFT` `0px` overflow at `1440×900`), wrapped `nav[role="tablist"]` and `.seg.cohorts` below `560px` (`0px` mobile clipping at `375×812`), and added `aria-controls` to all 3 tabs.
  - Replaced misleading `blocked (preview_only)` pill with `local preview · no egress`, added an amber note clarifying PrivacyGate vs. Tab 2 Scanner rule scope, switched unlocked `#btnSpeak` copy to `Verified · Ready to speak`, distinguished `0` vs. `—` in Tab 3 telemetry columns, and added input-numeral tooltip on Claim Verifier heading.
- **Indic linguistic fixes (`src/cellgym_sovereign/sarvam/agents.py` + regression tests):**
  - Restored `"not biological evidence"` (`ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ.`) in Kannada `surrogate_sim` briefs and replaced Hindi `व्यवहार्यता` ("feasibility") with `कोशिका जीवितता` ("cell viability") with consistent colon and `।` punctuation; added unit tests in `tests/test_agents_and_runner.py` and `tests/test_claim_verifier.py`.
- **Hygiene & experimental Surface B archive:**
  - Updated `.gitignore` (`artifacts/qa_preflight/`, `artifacts/*.mp4`, `artifacts/*.wav`) and `.vercelignore` (`artifacts/`, `sovereign_brain/`); added `sovereign_brain/README.md` archiving Surface B as experimental local-only prototype with known defects transparently listed.
- **Assets, video spec & unified docs:**
  - Captured verified `1440×900` screenshots under `docs/assets/` (`copilot-pc9-ood-verifier.png`, `scanner-adversarial-sarif.png`, `audit-ledger-benchmarks.png`) and authored `docs/FINAL_VIDEO_SCRIPT.md` (`82s` blueprint addressing V2 loudness/pacing/caption findings).
  - Synced `README.md`, `docs/HACKATHON_SUBMISSION.md`, `docs/LAUNCH_POSTS.md`, and `index.html` trust strip to verified metrics (`52` passing tests, `88%` coverage on `src/`, `0` scanner findings across `100` files, `demo_audit_ledger.jsonl` `8` entries intact). Live Token Factory eval and real Checkpoint 3 human notes remain honestly pending.

### Security, Reliability & UI/UX Remediation (Milestone 9 — Deep Audit)
- **Security & privacy hardening (`src/cellgym_sovereign/`):**
  - `vision_ingest.py`: validated Vision 2.1 `download_url` against SSRF (`https://`, public IP/no-userinfo check, same-origin `Authorization` header scoping, `follow_redirects=False`) and added bounded ZIP member/total limits (`10 MB` / `25 MB`).
  - `config.py`: blocked private/loopback/link-local/IMDS/IPv4-mapped IP literals and userinfo in `extract_https_host()`, and rejected `NaN`/`Inf`/negative rates in `_parse_optional_tariffs()`.
  - `privacy_gate.py`: stripped zero-width Unicode chars (`\u200b`–`\u200f`, `\u2060`, `\ufeff`), added standalone JWT / `Basic` / `Bearer%20` secret detection, normalized Devanagari/Kannada digits on PII checks, and rejected JSON-escaped `\n`/`\r`/`\t` boundaries in `_is_smiles_token()` (fixing `PRIV-002` false positives on strings like `CAP\n$500.00\n2`).
  - `audit_ledger.py`: shared per-resolved-path `threading.Lock` registry with tail re-sync inside lock, eliminating concurrent SHA-256 chain forks.
  - `scanner.py`: redacted sibling keys in `SEC-004` snippets and stripped script query strings in `SEC-003` messages.
  - `web/app.py`: bound `lang` inside HMAC `speech_receipt` verification, returned HTTP `403` (never `500`) on non-ASCII/malformed receipts, enforced per-response nonce `script-src` CSP (`X-Frame-Options: SAMEORIGIN`, `Permissions-Policy`, `/api/*` `Cache-Control: no-store`), and hardened SOP uploads (traversal/null-byte/reserved Windows names, empty checks, `%PDF-`/PNG/JPEG magic bytes).
- **Backend correctness (`claim_verifier.py`, `client.py`, `runner.py`, `agents.py`, `cli.py`):**
  - Fixed same-sentence disclaimer bypasses across EN/HI/KN clauses (`,`, `;`, `but`, `however`, `लेकिन`, `परंतु`, `ಆದರೆ`, `॥`), zero-width obfuscation, thousands commas (`1,234.5`), negative numbers, and `NaN`/`Infinity` claims.
  - Hardened `SarvamClient` against malformed valid-JSON `200` bodies, null `usage` tokens, and empty `finish_reason="length"` responses; prevented `ProtocolPlanner` from coercing `budget_usd=NaN` to `$20,000`; made missing `pc9_replay_sample.json` fail closed (`FileNotFoundError`).
  - Resolved `cli.py:258` `[unused-ignore]` so strict `mypy src` passes locally and in CI without extra flags.
- **UI/UX, Indic & bundle headroom (`index.html`: `48,986` → `47,294` bytes, `1,858` bytes headroom, `0` unsafe DOM / external URLs / inline handlers):**
  - Fixed `.preview-pre` overriding `[lang="hi"],[lang="kn"]` (restoring `"Nirmala UI"` `13px`, `line-height: 1.6`), added safe `fetchJson()` non-JSON error handling (`role="alert"`, clears stale results & locks TTS), stacked `.intake-grid` (`#sopFile` `157px` → `340px`, no truncation), shifted `.grid` breakpoint to `1080px` (`0px` table overflow at `1024×768`), cleared `.seg` focus-ring clipping, fixed `TPC-1` language-switch stale Kannada prompt reset, shortened unlocked `#btnSpeak` copy, and added unique Copy `aria-label`s.
- **CI, hygiene & docs:** Added `permissions`, `timeout-minutes`, and `concurrency` to GitHub Actions workflows, added `artifacts/audit_deep/` to `.gitignore`, removed broken `README.md` link to untracked `sovereign_brain/README.md`, fixed `docs/ARCHITECTURE.md` unbacked TTFT/default-model labels, added `tests/test_audit_deep_fixes.py`, and synced docs/trust strip to exact tracked-CI metrics (`56` tracked tests / `89%` cov / `58` tracked scannable files; `65` tests locally incl. untracked `sovereign_brain/`).

### Fixed & Synced (Milestone 10 — Pre-CP3 Edge Guard & Roadmap Readiness Sync)
- Added `Cache-Control: no-store` and `CDN-Cache-Control: no-store` on nonce-CSP `GET /` responses (`bfd6828`) with byte-for-byte nonce regression test (`test_root_html_no_store_and_matching_csp_nonce`).
- Synced tracked CI counts (`57` passing tracked tests / `89%` cov / `58` tracked scannable files; `66` local tests incl. untracked experimental suite), documented `CELLGYM_RECEIPT_SECRET`, `CELLGYM_AUDIT_LEDGER_PATH`, and `SARVAM_SYNTH_MODEL` in `.env.example`, updated `.agent/skills/cellgym-editorial-ui/SKILL.md` CSP rule, and refreshed `docs/assets/copilot-pc9-ood-verifier.png`.

## [0.1.0] - 2026-12-29

### Fixed & Synced (Milestone 11 — Final Pre-Submission Truth & UI Sync)
- Regenerated `results/demos/02_tpc1_multilingual_sop.json` so committed HI/KN briefs match the Dec 27 `agents.py` linguistic fix (`कोशिका जीवितता`, `।`, `ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ.`).
- Normalized `offline_stub` `TOKENS` display (`—` instead of mixed `0`/`—`), added `PC9` KPI inline OOD cue, and refreshed `docs/assets/`.
- Synced docs and submission kit (`README.md`, `PRIOR_WORK.md`, `docs/HACKATHON_SUBMISSION.md`, `docs/LAUNCH_POSTS.md`, `docs/FINAL_VIDEO_SCRIPT.md`): filled verified GitHub repo & PR #1 URLs, clarified `no uv.lock committed; CI uses pip install -e ".[dev]"`, added Surface A vs. Surface B model honesty notes, reconciled video script word count/pace target (`~138–160 words` / `~105–125 WPM`), and updated scan counts (`60` tracked scannable files incl. `.env.example`, `59` suffix-only; `114` local files scanned pre-edit).
