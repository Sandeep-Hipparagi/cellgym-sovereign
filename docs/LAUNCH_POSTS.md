# Launch Posts — Resolution: Post More Online (`cellgym-sovereign`)

> Strict guardrails observed: preclinical research disclaimer included, honest provenance labels (`measured_replay` / `surrogate_sim` / `live_token_factory` vs. `offline_stub`), and embargo-safe TTS naming (`Bulbul V4 Flash` or `"Sarvam's latest TTS model"` only — zero preview codenames or private URLs).

Replace `[INSERT_DEMO_URL]`, `[INSERT_VIDEO_URL]`, and `[INSERT_LIVE_METRICS]` (only after running `scripts/run_sarvam_eval.py --live`) before publishing.

---

## LinkedIn Post

Most AI bio-copilots ask researchers to pick between speed and sovereignty: paste proprietary compound structures or patient-adjacent metadata into a foreign cloud API—and hope the LLM doesn't hallucinate a fold-change number.

Over the Sarvam Year-End Hackathon (Dec 25–30, 2026), I built **CellGym Sovereign** (`v0.1.0`, Apache 2.0) from scratch to fix both gaps at once.

How the split-plane architecture works:
- **Local Air-Gapped Plane:** A DPDP-aligned `PrivacyGate` strips Aadhaar/PAN and medical-record identifiers, secrets, non-allowlisted SMILES, and raw expression matrices *before* any outbound request. It defaults fail-closed to `airgapped_only` with SHA-256 `RedactionReceipt` proofs.
- **India Sovereign Sarvam Plane:**
  - **Vision 2.1** (`/doc-ai/v1/job/digitise`) parses preclinical SOPs into schema-bounded `ProtocolSpec` JSON.
  - **Saaras V4** (`codemix` + bio keyterms) supports multilingual bench queries.
  - **Indic-aware routing** sends English structured planning to `gemma4`, security explanation to `glm5.2` (configurable for GLM 5.3 Flash), critique to `sarvam-105b` (configurable for DeepSeek V4.1 Flash 1017), and Hindi/Kannada/code-mixed workflows to `sarvam-105b` / `sarvam-105b-conversations`.
- **Epistemic Verification & Security:**
  - Per-candidate `PC9` provenance (`crizotinib` → `measured_replay`, `NVP-BHG712` → `replay_out_of_data`).
  - Deterministic EN/HI/KN claim verifier comparing every numeric claim and OOD caveat against ground-truth JSON.
  - Stateless `HMAC-SHA256` speech receipts refusing **Bulbul V4 Flash** playback (`HTTP 403`) on unverified or clinical-flagged text.
  - 5-family `sovereign scan` emitting SARIF 2.1.0 into GitHub Actions + **Sarvam Indus** PR reviews, plus a SHA-256 hash-chained audit ledger (`sovereign audit verify`).

Honest status: `[INSERT_LIVE_METRICS — pending live Token Factory eval or exact measured TTFT/latency from results/sarvam_eval/eval_results.json]`. Tracked CI gates: `58` passing tests (`89%` coverage), `0` scanner findings across `60` tracked scannable files (incl. `.env.example`; `59` suffix-only; `airgapped_only`). Fixture self-checks validate deterministic logic only; surrogate profiles are explicitly labeled `surrogate_sim`.

*Preclinical research and experimental-prioritization tool only — not clinical, diagnostic, or patient-treatment guidance.*

Repo: https://github.com/Sandeep-Hipparagi/cellgym-sovereign
Demo: `[INSERT_DEMO_URL]`
~80s Walkthrough: `[INSERT_VIDEO_URL]`

#SarvamAI #BuildInPublic #SovereignAI #ComputationalBiology #DPDP #OpenSource #AISecurity

---

## X (Twitter) 4-Post Thread

**Post 1/4**
Built **CellGym Sovereign** (`v0.1.0`, Apache 2.0) fresh during the @sarvamai Year-End Hackathon: a split-plane sovereign, multilingual, epistemically verified *preclinical* experimentation OS.

Raw matrices, secrets & DPDP-style PII stay local. Only redacted metadata hits India-hosted Sarvam APIs.

Repo: https://github.com/Sandeep-Hipparagi/cellgym-sovereign | ~80s demo: `[INSERT_VIDEO_URL]`

**Post 2/4**
Under the hood:
• Vision 2.1 (`/doc-ai/v1/job/digitise`) → `ProtocolSpec`
• Saaras V4 (`codemix` + bio keyterms)
• `gemma4` (EN planner) + `sarvam-105b` / `sarvam-105b-conversations` (HI/KN routing) + `glm5.2` (security explainer)
• Bulbul V4 Flash TTS hard-gated post-verification via stateless HMAC receipts (`HTTP 403` if unverified)

**Post 3/4**
No silent hallucinations or fake green badges:
• `PC9` shows per-drug provenance: `crizotinib` (`measured_replay`) vs `NVP-BHG712` (`replay_out_of_data`)
• Deterministic EN/HI/KN verifier catches mismatched metrics & omitted OOD caveats
• 5-family `sovereign scan` (SARIF 2.1.0) + SHA-256 hash-chained audit ledger + Indus GitHub App PR audits

**Post 4/4**
Honest scope & labels:
• Strictly preclinical research & experimental prioritization — zero clinical/diagnostic/treatment claims.
• Live Token Factory benchmarks: `[INSERT_LIVE_METRICS — run scripts/run_sarvam_eval.py --live]`; local fixtures explicitly labeled `offline_stub` / `fixture_self_check`.

Live demo: `[INSERT_DEMO_URL]`
#SarvamAI #SovereignAI #BuildInPublic #OpenSource
