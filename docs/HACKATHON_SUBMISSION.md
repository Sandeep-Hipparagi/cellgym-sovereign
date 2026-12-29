# Sarvam Year-End Hackathon — Submission Kit (`cellgym-sovereign`)

> **Preclinical Disclaimer:** `cellgym-sovereign` is strictly a **preclinical research and experimental-prioritization system**. It makes zero clinical, diagnostic, dosing, or patient-treatment claims.

## 1. Track Fit & Metadata

- **Project:** **CellGym Sovereign** (`cellgym-sovereign v0.1.0`, Apache 2.0)
- **Primary Track:** **Open Initiative** (full-stack Sarvam AI integration)
- **Bonus Track:** **Resolution: Post More Online** (build-in-public launch thread in [docs/LAUNCH_POSTS.md](LAUNCH_POSTS.md))
- **Optional Track:** **Beta Testers** voice only if early-access TTS is configured locally via env vars — publicly referred to solely as **"Sarvam's latest TTS model"** (zero preview codenames or private URLs anywhere in repo or posts)
- **Hackathon Window:** `2026-12-25T00:00:00+05:30` → `2026-12-30T00:00:00+05:30` (target submit freeze: `2026-12-29T22:00:00+05:30` IST)
- **Repository:** https://github.com/Sandeep-Hipparagi/cellgym-sovereign (fresh standalone repo; see [../PRIOR_WORK.md](../PRIOR_WORK.md))
- **Live Demo URL:** `[INSERT_DEMO_URL]`
- **Demo Video URL:** `[INSERT_VIDEO_URL]`

## 2. Two-Minute Judge Pitch

Preclinical drug-screening teams face a bad tradeoff: stick to passive ELNs and paper SOPs, or send proprietary chemical structures, assay matrices, and sensitive intake metadata to foreign cloud AI copilots that hallucinate biological numbers without warning.

**CellGym Sovereign** solves this with a **Split-Plane Sovereign, Voice- & Document-Native, Epistemically Verified Preclinical Experimentation OS** built on Sarvam AI:

1. **Multimodal Intake (India Sovereign Plane):** Researchers upload synthetic lab SOPs (**Vision 2.1**, 2-call `/doc-ai/v1/job/digitise`), speak code-mixed commands (**Saaras V4**, 5 modes + bio keyterms), or type in **English, Hindi, or Kannada**.
2. **Fail-Closed Privacy Firewall:** Before any request leaves the host, `PrivacyGate` redacts DPDP-aligned PII (Aadhaar/PAN/MRN/ABHA/DOB/phone/email), API secrets, proprietary SMILES, and raw expression matrices (`>=32` floats / 2D matrices), emitting a deterministic SHA-256 `RedactionReceipt`. Unset `CELLGYM_EGRESS_MODE` defaults fail-closed to `airgapped_only`.
3. **Indic-Aware Sarvam Routing:** English structured planning routes to `gemma4` (Gemma 4 31B), security explanation to `glm5.2` (configurable for GLM 5.3 Flash), critique to `sarvam-105b` (configurable for DeepSeek V4.1 Flash 1017), and Devanagari/Kannada/code-mix queries to `sarvam-105b` / `sarvam-105b-conversations`.
4. **Local Air-Gapped Execution & Per-Candidate Provenance:** `PC9` replays distinguish measured drugs (`crizotinib`, `osimertinib` → `measured_replay`) from absent drugs (`NVP-BHG712` → `replay_out_of_data`) right in the UI.
5. **Deterministic Verification + Stateless HMAC Speech Gate:** Every EN/HI/KN brief is checked against ground-truth JSON. If a hallucinated number, missing OOD caveat, or clinical claim appears, TTS playback (**Bulbul V4 Flash** or optional `"Sarvam's latest TTS model"`) is hard-blocked (`HTTP 403`) via a stateless `HMAC-SHA256` `speech_receipt` that survives Vercel serverless worker hops.
6. **Governance:** A 5-family scanner (`sovereign scan`, SARIF 2.1.0), append-only SHA-256 hash-chained audit ledger (`sovereign audit verify`), and **Indus GitHub App** PR review workflow keep every change auditable.

## 3. Results & Provenance Table

| Evaluation | Artifact | Status / Measured Result |
| :--- | :--- | :--- |
| Live Token Factory 14-prompt suite | `results/sarvam_eval/eval_results.json` (`latency_ms`, `ttft_ms`, `tokens_in`, `tokens_out`, `estimated_cost_inr`) | *Pending live run — run `.venv\Scripts\python.exe scripts\run_sarvam_eval.py --live` before final submission* |
| Live EN/HI/KN verifier stress | `results/sarvam_eval/live_verifier_stress.json` | *Pending live run — run `.venv\Scripts\python.exe scripts\run_multilingual_stress.py --live`* |
| Multimodal PDF / Speech smoke | `results/sarvam_eval/multimodal_smoke.json` | *Pending live run — `fixtures/sample_protocols/tpc1_preclinical_sop.pdf` ready* |
| Offline dry-run pipeline sanity | `scripts/run_sarvam_eval.py --dry-run` | `14` cases OK, `audit_chain_ok=True` (`offline_stub_dry_run`; zero live latency claims) |
| Deterministic fixture self-check | `fixtures/adversarial_bio_suite.jsonl` | 72 hand-authored regression cases (`24` privacy_gate, `32` scanner, `16` claim_verifier EN/HI/KN) — validates implementation logic, **not** general live-LLM recall |
| Disclaimer-bypass regression fix | `scripts/run_multilingual_stress.py --dry-run` | Recall jumped `0.75` (`3` FN) → `1.0` (`12/12` TP, `0` FN across EN/HI/KN) after sentence-scoped clinical detection (`offline_stub_dry_run`) |
| Demo pack audit ledger | `results/demos/demo_audit_ledger.jsonl` | Verified intact (`ok: true`, `8` hash-chained entries, head `e1cf797a…`) |
| PC9 demo budget accounting | `results/demos/01_pc9_ood_trap.json` | Single-denominator `$470.00 / $500.00` (`6.00%` saved, `budget_cap_halted:dmso_vehicle`) |
| Tracked CI test & coverage gate | `pytest -q --cov=src` (`airgapped_only`) | `58` passing tracked tests (`89%` coverage on `src/`), `ruff`/`mypy src` strict clean (`67` local incl. untracked experimental tests) |
| Self-scan (`sovereign scan .`) | CI `sovereign-scan.yml` | `0` findings across `60` tracked scannable files (incl. `.env.example`; `59` suffix-only; `PROV`/`CLIN`/`INJ`/`SEC`/`PRIV`, `--fail-on high`) |
| Indus PR review link | https://github.com/Sandeep-Hipparagi/cellgym-sovereign/pull/1 | Branch `feat/m5-core-live-eval` prepared for PR review |
| Commit window proof | `scripts/verify_hackathon_window.py` | Clean commits starting `9672074` (`2026-12-26T00:04:13+05:30`) strictly inside Dec 25–30, 2026 IST |

## 4. Known Limitations

- Live `results/sarvam_eval/` Token Factory latencies are not yet captured (pending `.env` dashboard URL + `--live` run).
- **Surface A vs. Surface B:** Flagship Surface A (`src/cellgym_sovereign/web/`) runs `offline_stub` by default until live Sarvam env vars are configured. `sovereign_brain/` (`CellGemma 4.5B` references + the live-verified `bulbul:v4-flash` narration adapter logged in `artifacts/v2_audio_meta.json`, `0.75s–1.99s` per segment) is a separate untracked local prototype excluded from Vercel via `.vercelignore`.
- `thyroid_gpnmb` fallback simulations use deterministic `surrogate_sim` profiles when optional `cellgym>=0.3.0` is not installed.
- Browser live-mic streaming UI is deferred until `SARVAM_STT_BASE_URL` credentials are configured.

## 5. Final Demo Video Blueprint (`60–85s` Target)

See [FINAL_VIDEO_SCRIPT.md](FINAL_VIDEO_SCRIPT.md) for the exact `82s` shot list, phonetic cues, lower-third caption rules, and `ffmpeg` `loudnorm=I=-16:TP=-1.5:LRA=9` mastering / silence-check commands.

## 6. Verified `1440×900` Screenshots (`docs/assets/`)

Captured cleanly via Playwright (`airgapped_only`, all `<= 800 KB`):

1. `docs/assets/copilot-pc9-ood-verifier.png` (`205 KB`) — Tab 1 showing `crizotinib -> measured_replay`, `NVP-BHG712 -> replay_out_of_data`, `dmso_vehicle · halted (cap)`, unclipped `$470.00 / $500.00` table, and red verifier diff.
2. `docs/assets/scanner-adversarial-sarif.png` (`95 KB`) — Tab 2 showing adversarial preset `5` findings across `CLIN` / `INJ` / `PRIV` / `SEC` + **Download SARIF 2.1.0**.
3. `docs/assets/audit-ledger-benchmarks.png` (`108 KB`) — Tab 3 showing `Audit: Intact`, `0` vs `—` telemetry, `fixture_self_check` (`72`), and honest `Live Token Factory Eval: Not Run`.

## 7. Discord `#community-buildathons` Blurb (Copy-Paste Ready)

```text
Submitting **CellGym Sovereign** (`cellgym-sovereign v0.1.0`, Apache 2.0) — built fresh Dec 25–30, 2026 IST for **Open Initiative** (+ **Resolution: Post More Online**).

What it does: Split-plane sovereign, voice- & document-native, epistemically verified **preclinical** experimentation OS built on Sarvam AI.
- Local DPDP-aligned PrivacyGate redacts PII, secrets, proprietary SMILES & raw expression matrices BEFORE egress (fail-closed `CELLGYM_EGRESS_MODE=airgapped_only` default).
- Full Sarvam stack: Vision 2.1 (`/doc-ai/v1/job/digitise`), Saaras V4 (`codemix` + keyterms), Gemma 4 31B (`gemma4`), `sarvam-105b` / `sarvam-105b-conversations` Indic routing, `glm5.2` security explainer, Bulbul V4 Flash (gated post-verification via stateless HMAC speech receipts), and Indus GitHub App PR audits.
- Per-candidate PC9 provenance (`crizotinib` measured_replay vs `NVP-BHG712` replay_out_of_data), EN/HI/KN deterministic claim verifier, 5-family `sovereign scan` (SARIF 2.1.0), and SHA-256 hash-chained audit ledger (`sovereign audit verify`).

Honest status: Preclinical research tool only (zero clinical/diagnostic claims). Fresh repo, clean CI (`0` scanner findings across `60` tracked scannable files, `58` tracked tests / `89%` cov, `ruff`/`mypy src` strict clean, `verify_hackathon_window.py`). Live Token Factory eval & real Checkpoint 3 notes updated only once genuinely run.
Repo: https://github.com/Sandeep-Hipparagi/cellgym-sovereign | Demo: [INSERT_DEMO_URL] | Video: [INSERT_VIDEO_URL]
```
