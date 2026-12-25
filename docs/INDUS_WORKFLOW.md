# Indus GitHub App Connector & PR Audit Workflow

`cellgym-sovereign` integrates with **Sarvam Indus** (hackathon credits + the new GitHub app connector, replacing the retired legacy connector) so every pull request receives automated sovereignty, provenance, and preclinical-safety governance.

## 1. Connecting the Repository

1. Open `indus.sarvam.ai` and navigate to **Connectors → GitHub App**.
2. Install the Indus GitHub App on **`Sandeep-Hipparagi/cellgym-sovereign`** (read access to repo contents, PRs, and Actions artifacts; zero access to `.env` or secrets).
3. Ensure `.github/workflows/ci.yml` and `.github/workflows/sovereign-scan.yml` remain enabled with `CELLGYM_EGRESS_MODE: airgapped_only` so CI checks never consume paid Token Factory credits.

## 2. Automated Checks Per PR

- `ci.yml` runs `verify_hackathon_window.py`, `ruff check`, `mypy src`, `pytest -q`, and `sovereign scan . --format md`.
- `sovereign-scan.yml` generates `sovereign.sarif` (SARIF 2.1.0 across `PROV`, `CLIN`, `INJ`, `SEC`, `PRIV`) and attaches it as a workflow artifact (plus optional Code Scanning upload).

## 3. Copy-Paste Indus PR Audit Prompt Templates

### Security & Provenance Digest
```text
Review the latest PR on cellgym-sovereign along with the uploaded sovereign.sarif artifact.
1. Summarize any findings across PROV, CLIN, INJ, SEC, and PRIV rule families.
2. Confirm CELLGYM_EGRESS_MODE=airgapped_only is pinned in CI workflows.
3. Verify no API keys, preview TTS codenames/URLs, or raw expression vectors were added.
4. Keep feedback strictly preclinical-scoped (no clinical diagnosis or dosing advice).
```

### Audit Chain & Provenance Check
```text
Inspect results/demos/demo_audit_ledger.jsonl (and results/sarvam_eval/ if present).
1. Confirm every PC9 candidate shows explicit per-drug provenance (measured_replay vs replay_out_of_data).
2. Confirm offline_stub outputs are never presented as live Token Factory latency measurements.
3. Confirm claim_verifier verdicts block TTS playback whenever status != VERIFIED.
```
