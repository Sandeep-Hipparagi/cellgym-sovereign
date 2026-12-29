# Prior Work & External Dependencies Disclosure

**Project:** `cellgym-sovereign` (CellGym Sovereign)  
**Event:** Sarvam Year-End Hackathon (`2026-12-25T00:00:00+05:30` to `2026-12-30T00:00:00+05:30` IST)

This repository is a **brand-new standalone codebase** initialized on `2026-12-26 IST` inside the official Dec 25–30, 2026 hackathon window. No `.git` history, commits, or source tree from any prior repository were copied or rewritten into this repository.

## 1. External Open-Source Dependencies (Not Authored During Hackathon)

Just like `fastapi`, `pydantic`, `httpx`, `pyyaml`, `numpy`, or `gymnasium`, the following pre-existing packages are consumed solely as optional or pinned external dependencies declared in `pyproject.toml`:

| Dependency | License | Role |
| :--- | :--- | :--- |
| `cellgym>=0.3.0` (optional local wheel; not in `pyproject.toml` extras so PyPI/Vercel installs stay resolvable — note: no `uv.lock` is committed; CI installs via `pip install -e ".[dev]"`) | Apache 2.0 | Pre-existing external RL virtual lab simulator package (author's prior open-source release). Not vendored here; optionally detected at runtime via `importlib.util.find_spec("cellgym")` in `src/cellgym_sovereign/lab/runner.py`. |
| `pydantic>=2.7.0` | MIT | Schema validation |
| `httpx>=0.27.0` | BSD-3-Clause | HTTP client |
| `pyyaml>=6.0.1` | MIT | Safe YAML parsing (`yaml.safe_load` only) |
| `fastapi>=0.115.0` (core dependency; `uvicorn>=0.30.0` in optional `[web]`) | MIT | Web API & editorial UI server |
| `pytest`, `ruff`, `mypy` (optional `[dev]`) | MIT / Apache 2.0 | Verification tooling |

Publicly documented reference fixture values inside `fixtures/pc9_replay_sample.json` are attributed to the published `scperturb_aissa2021_pc9` dataset summary (Aissa et al., 2021; CC-BY-4.0) and labeled strictly as `measured_replay` reference fixtures for offline verification.

## 2. Newly Authored Inside This Hackathon Window (Dec 25–30, 2026 IST)

Every file inside `cellgym-sovereign` is authored fresh for this hackathon:

- `src/cellgym_sovereign/schemas.py` & `config.py`
- `src/cellgym_sovereign/security/` (`privacy_gate.py`, `scanner.py`, `audit_ledger.py`)
- `src/cellgym_sovereign/verification/claim_verifier.py`
- `src/cellgym_sovereign/sarvam/` (`client.py`, `vision_ingest.py`, `voice_bridge.py`, `agents.py` — Milestone 2)
- `src/cellgym_sovereign/lab/runner.py` (Milestone 2)
- `src/cellgym_sovereign/web/` (FastAPI backend + editorial 3-tab UI — Milestone 3)
- `src/cellgym_sovereign/cli.py`
- `scripts/verify_hackathon_window.py`, `scripts/run_sarvam_eval.py`, `scripts/run_multilingual_stress.py`, `scripts/run_multimodal_smoke.py`, `scripts/make_sample_pdf.py`, & `scripts/generate_demos.py`
- `fixtures/adversarial_bio_suite.jsonl` & `fixtures/sample_protocols/`
- `docs/`, `tests/`, and `.github/workflows/`

## 3. Compliance

Run `python scripts/verify_hackathon_window.py` to verify that every git commit timestamp sits inside the Dec 25–30, 2026 IST event window, zero secrets are tracked, zero embargoed preview TTS terms/URLs exist, and preclinical disclaimers remain intact.
