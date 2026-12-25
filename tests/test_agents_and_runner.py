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

    ood = runner.run(ProtocolSpec(goal_summary="Test nvp-bhg712", cohort="PC9", candidates=("nvp-bhg712", "dmso_vehicle")))
    assert ood.provenance == "measured_replay"
    assert "replay_out_of_data" in ood.ood_flags
    assert ood.trajectory_sha256 != in_data.trajectory_sha256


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
