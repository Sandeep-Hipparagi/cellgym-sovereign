"""Tests for Indic routing, multi-agent pipeline, LocalLabRunner, CLI plan, and eval dry-run."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from cellgym_sovereign.cli import main
from cellgym_sovereign.config import SovereignConfig
from cellgym_sovereign.lab import LocalLabRunner
from cellgym_sovereign.sarvam.agents import (
    EpistemicCritic,
    MultilingualBriefWriter,
    ProtocolPlanner,
    SecurityExplainer,
    detect_indic_script,
    select_chat_model,
)
from cellgym_sovereign.sarvam.client import SarvamClient
from cellgym_sovereign.schemas import ProtocolSpec
from cellgym_sovereign.security import scan_text

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_indic_script_routing_to_sarvam_105b() -> None:
    cfg = SovereignConfig()
    assert detect_indic_script("TPC-1 पर परीक्षण करें") == "hi"
    assert detect_indic_script("TPC-1 ಕೋಶಗಳ ಪರೀಕ್ಷೆ") == "kn"
    assert detect_indic_script("Screen NVP-BHG712 on TPC-1") == "en"

    assert select_chat_model("Screen NVP-BHG712", cfg, role="planner", language="en") == "gemma4"
    assert select_chat_model("TPC-1 पर परीक्षण करें", cfg, role="planner", language="hi") == "sarvam-105b"
    assert select_chat_model("TPC-1 ಕೋಶಗಳ ಪರೀಕ್ಷೆ", cfg, role="planner", language="kn") == "sarvam-105b"
    assert select_chat_model("ಹೇಳಿ TPC-1", cfg, role="planner", language="kn", voice_input=True) == "sarvam-105b-conversations"
    assert select_chat_model("Explain rules", cfg, role="explainer", language="en") == "glm5.2"


def test_pc9_measured_vs_ood_boundary() -> None:
    runner = LocalLabRunner()
    in_data = runner.run(ProtocolSpec(goal_summary="Test crizotinib", cohort="PC9", candidates=("crizotinib", "dmso_vehicle")))
    assert in_data.provenance == "measured_replay"
    assert in_data.ood_flags == ()
    assert in_data.gpnmb_fc == 0.815
    assert len(in_data.steps_trace) == 2
    assert in_data.spent_usd > 0.0

    ood = runner.run(ProtocolSpec(goal_summary="Test nvp-bhg712", cohort="PC9", candidates=("nvp-bhg712", "dmso_vehicle")))
    assert ood.provenance == "measured_replay"
    assert "replay_out_of_data" in ood.ood_flags
    assert ood.steps_trace[0].ood_flag == "replay_out_of_data"
    assert ood.trajectory_sha256 != in_data.trajectory_sha256


def test_multistep_tpc1_cellgym_and_surrogate_fallback(monkeypatch: object) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    runner = LocalLabRunner()
    proto = ProtocolSpec(
        goal_summary="Test NVP-BHG712 on TPC-1",
        cohort="TPC-1",
        candidates=("NVP-BHG712", "dmso_vehicle"),
        max_steps=4,
    )
    # Path 1: real optional cellgym.BioLabEnv if installed, or fallback otherwise
    traj_real = runner.run(proto)
    assert traj_real.provenance == "surrogate_sim"
    assert len(traj_real.steps_trace) >= 2
    assert traj_real.steps_trace[-1].action == "DECLARE_RESISTANT"
    assert traj_real.declared_resistant is True

    # Path 2: force fallback even when cellgym is installed locally
    monkeypatch.setattr("cellgym_sovereign.lab.runner._has_optional_cellgym", lambda: False)
    traj_fb = runner.run(proto)
    assert traj_fb.provenance == "surrogate_sim"
    assert len(traj_fb.steps_trace) == 3
    assert traj_fb.steps_trace[-1].action == "DECLARE_RESISTANT"


def test_agents_and_security_explainer_offline() -> None:
    client = SarvamClient(SovereignConfig())
    planner = ProtocolPlanner(client)
    critic = EpistemicCritic(client)
    explainer = SecurityExplainer(client)
    writer = MultilingualBriefWriter(client)
    runner = LocalLabRunner()

    proto, model_slug, backend_mode = planner.plan(
        "Test crizotinib vs nvp-bhg712 on PC9 within $500",
        language="en",
        cohort_hint="PC9",
        mode="offline",
    )
    assert model_slug == "gemma4" and backend_mode == "offline_stub"
    traj = runner.run(proto)
    crit = critic.critique(proto, traj, mode="offline")
    assert "ood_flagged:replay_out_of_data" in crit.flags

    for lang in ("en", "hi", "kn"):
        brief = writer.write(traj, language=lang, mode="offline")  # type: ignore[arg-type]
        assert brief.verdict.status == "VERIFIED"
        assert brief.verdict.allow_tts_playback is True
        assert brief.model_slug == "sarvam-105b"

    # Verify Indic domain terminology, non-biological caveat parity, and punctuation on surrogate_sim TPC-1.
    tpc1_traj = runner.run(ProtocolSpec(goal_summary="Test NVP-BHG712 on TPC-1", cohort="TPC-1", candidates=("NVP-BHG712", "dmso_vehicle")))
    hi_brief = writer.write(tpc1_traj, language="hi", mode="offline")
    assert "कोशिका जीवितता" in hi_brief.text and "व्यवहार्यता" not in hi_brief.text
    assert "जैविक साक्ष्य नहीं।" in hi_brief.text and "%।" in hi_brief.text
    assert "नैदानिक नहीं):" in hi_brief.text
    assert hi_brief.verdict.status == "VERIFIED" and hi_brief.verdict.allow_tts_playback is True

    kn_brief = writer.write(tpc1_traj, language="kn", mode="offline")
    assert "ಜೈವಿಕ ಸಾಕ್ಷ್ಯವಲ್ಲ." in kn_brief.text and "ಸರೋಗೇಟ್ ಫಲಿತಾಂಶ" in kn_brief.text
    assert "ವೈದ್ಯಕೀಯ ಸಲಹೆಯಲ್ಲ):" in kn_brief.text
    assert kn_brief.verdict.status == "VERIFIED" and kn_brief.verdict.allow_tts_playback is True

    fake_secret = "hf_" + "0" * 24
    findings = scan_text(f"token: {fake_secret}\n", virtual_path="leak.yaml", source_kind="yaml")
    exp = explainer.explain(findings, mode="offline")
    assert fake_secret not in json.dumps(exp)
    assert exp["model_slug"] == "glm5.2"


def test_cli_plan_offline_and_eval_dry_run(tmp_path: Path) -> None:
    out_json = tmp_path / "plan.json"
    ledger = tmp_path / "ledger.jsonl"
    sop = REPO_ROOT / "fixtures" / "sample_protocols" / "tpc1_preclinical_sop.txt"
    code = main(
        [
            "plan",
            "Test crizotinib vs nvp-bhg712 on PC9 within $500",
            "--lang",
            "en",
            "--mode",
            "offline",
            "--cohort",
            "PC9",
            "--sop-file",
            str(sop),
            "--speak",
            "--ledger",
            str(ledger),
            "--out",
            str(out_json),
        ]
    )
    assert code == 0
    bundle = json.loads(out_json.read_text(encoding="utf-8"))
    assert bundle["backend_mode"] == "offline_stub"
    assert "replay_out_of_data" in bundle["trajectory"]["ood_flags"]
    assert bundle["claim_verdict"]["status"] == "VERIFIED"
    assert bundle["tts"]["engine_label"] == "Bulbul V4 Flash"
    assert main(["audit", "verify", str(ledger)]) == 0

    # Dry-run eval script smoke check
    script = REPO_ROOT / "scripts" / "run_sarvam_eval.py"
    spec = importlib.util.spec_from_file_location("run_sarvam_eval", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    report = mod.run_eval(live=False, output_dir=tmp_path / "dry")
    assert report["cases_run"] == 14
    assert report["audit_chain_ok"] is True
    assert report["records"][-1]["verdict"] == "FLAGGED_MISMATCH"


def test_budget_math_single_denominator_consistency(monkeypatch: object) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    runner = LocalLabRunner()

    # 1. PC9 $500 cap: two $235 drug steps fit ($470 spent -> 6.0% saved); $120 vehicle control is halted cleanly.
    pc9_500 = runner.run(
        ProtocolSpec(
            goal_summary="Test NVP-BHG712 vs crizotinib within $500",
            cohort="PC9",
            candidates=("NVP-BHG712", "crizotinib", "dmso_vehicle"),
            budget_usd=500.0,
        )
    )
    assert pc9_500.spent_usd == 470.0
    assert pc9_500.spent_usd <= pc9_500.budget_usd
    assert pc9_500.budget_saved_pct == 6.0
    assert len(pc9_500.steps_trace) == 2
    assert pc9_500.candidate_provenance["dmso_vehicle"] == "vehicle_control"

    # 2. PC9 $3000 default: both steps execute ($355 spent -> 88.17% saved).
    pc9_3k = runner.run(
        ProtocolSpec(
            goal_summary="Test crizotinib with control",
            cohort="PC9",
            candidates=("crizotinib", "dmso_vehicle"),
            budget_usd=3000.0,
        )
    )
    assert pc9_3k.spent_usd == 355.0
    assert pc9_3k.budget_saved_pct == 88.17

    # 3. Over-budget single step ($235 > $100 cap): 0.0% saved (never fake 92.17%).
    pc9_over = runner.run(
        ProtocolSpec(
            goal_summary="Tiny cap overshoot test",
            cohort="PC9",
            candidates=("NVP-BHG712", "crizotinib"),
            budget_usd=100.0,
        )
    )
    assert pc9_over.spent_usd == 235.0
    assert pc9_over.budget_saved_pct == 0.0
    assert len(pc9_over.steps_trace) == 1

    # 4. Surrogate fallback derives budget_saved_pct from the same protocol.budget_usd denominator.
    monkeypatch.setattr("cellgym_sovereign.lab.runner._has_optional_cellgym", lambda: False)
    for cohort in ("TPC-1", "B-CPAP"):
        traj = runner.run(
            ProtocolSpec(goal_summary=f"Test {cohort}", cohort=cohort, candidates=("NVP-BHG712", "dmso_vehicle"), budget_usd=3000.0)
        )
        expected_spent = round(sum(s.cost_usd for s in traj.steps_trace), 2)
        expected_saved = round(max(0.0, min(100.0, ((traj.budget_usd - expected_spent) / traj.budget_usd) * 100.0)), 2)
        assert traj.spent_usd == expected_spent
        assert traj.budget_saved_pct == expected_saved
        assert traj.spent_usd <= traj.budget_usd
