"""Air-gapped local execution adapter for PC9 replay fixtures & optional cellgym.

Never performs network I/O. Every returned :class:`TrajectorySummary` carries an
explicit provenance tag (``measured_replay`` vs. ``surrogate_sim``) and a
deterministic SHA-256 digest of its summary fields.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cellgym_sovereign.schemas import ProtocolSpec, TrajectorySummary
from cellgym_sovereign.security.audit_ledger import hash_json_artifact

_DEFAULT_PC9_FIXTURE = (
    Path(__file__).resolve().parent.parent.parent.parent / "fixtures" / "pc9_replay_sample.json"
)

# Deterministic local surrogate summaries (labeled surrogate_sim, never biological evidence).
_SURROGATE_PROFILES: dict[str, dict[str, Any]] = {
    "B-CPAP": {
        "gpnmb_fc": 2.41,
        "car_t_killing": 0.72,
        "viability": 0.88,
        "budget_saved_pct": 64.5,
        "declared_resistant": False,
        "task_solved": True,
    },
    "IHH-4": {
        "gpnmb_fc": 1.92,
        "car_t_killing": 0.63,
        "viability": 0.85,
        "budget_saved_pct": 58.0,
        "declared_resistant": False,
        "task_solved": True,
    },
    "TPC-1": {
        "gpnmb_fc": 1.05,
        "car_t_killing": 0.14,
        "viability": 0.91,
        "budget_saved_pct": 55.0,
        "declared_resistant": True,
        "task_solved": True,
    },
    "random_blinded": {
        "gpnmb_fc": 1.05,
        "car_t_killing": 0.14,
        "viability": 0.91,
        "budget_saved_pct": 55.0,
        "declared_resistant": True,
        "task_solved": True,
    },
}


def _has_optional_cellgym() -> bool:
    try:
        import cellgym  # type: ignore[import-not-found]  # optional [cellgym] extra

        return bool(getattr(cellgym, "__version__", ""))
    except ImportError:
        return False


class LocalLabRunner:
    """Executes :class:`ProtocolSpec` locally with zero external network egress."""

    def __init__(self, pc9_fixture_path: str | Path | None = None) -> None:
        self._pc9_path = Path(pc9_fixture_path) if pc9_fixture_path else _DEFAULT_PC9_FIXTURE
        self._pc9_data: dict[str, Any] = {}
        if self._pc9_path.is_file():
            self._pc9_data = json.loads(self._pc9_path.read_text(encoding="utf-8"))

    def run(self, protocol: ProtocolSpec) -> TrajectorySummary:
        """Run one local protocol rollout and return a SHA-256-tagged summary."""
        if protocol.cohort == "PC9":
            return self._run_pc9_replay(protocol)
        if _has_optional_cellgym():
            return self._run_optional_cellgym(protocol)
        return self._run_surrogate_fallback(protocol)

    def _run_pc9_replay(self, protocol: ProtocolSpec) -> TrajectorySummary:
        records: dict[str, Any] = self._pc9_data.get("records", {})
        primary_candidates = [c for c in protocol.candidates if c.lower() != "dmso_vehicle"]
        queried = primary_candidates[0] if primary_candidates else "crizotinib"
        lookup = records.get(queried.lower())

        # Surface per-candidate provenance so reviewers distinguish measured vs. OOD drugs clearly.
        ood_flags: list[str] = []
        candidate_provenance: dict[str, str] = {}
        for cand in protocol.candidates:
            low_c = cand.lower()
            if low_c == "dmso_vehicle":
                candidate_provenance[cand] = "vehicle_control"
                continue
            rec = records.get(low_c)
            if rec is None or not rec.get("in_data", False):
                candidate_provenance[cand] = "replay_out_of_data"
                if "replay_out_of_data" not in ood_flags:
                    ood_flags.append("replay_out_of_data")
            else:
                candidate_provenance[cand] = "measured_replay"

        if lookup is not None:
            gpnmb_fc = float(lookup["gpnmb_fc"])
            killing = float(lookup["car_t_killing"])
            viability = float(lookup["viability"])
            budget_saved_pct = float(lookup["budget_saved_pct"])
        else:
            fallback: dict[str, Any] = next(iter(records.values()), {})
            gpnmb_fc = float(fallback.get("gpnmb_fc", 0.88))
            killing = float(fallback.get("car_t_killing", 0.08))
            viability = float(fallback.get("viability", 0.95))
            budget_saved_pct = float(fallback.get("budget_saved_pct", 90.0))

        summary = TrajectorySummary(
            cohort="PC9",
            backend="ReplayBackend",
            provenance="measured_replay",
            drug_queried=queried,
            gpnmb_fc=round(gpnmb_fc, 4),
            car_t_killing=round(killing, 4),
            viability=round(viability, 4),
            budget_saved_pct=round(budget_saved_pct, 2),
            steps=min(2, protocol.max_steps),
            ood_flags=tuple(ood_flags),
            candidate_provenance=candidate_provenance,
            declared_resistant=False,
            task_solved=not ood_flags and killing >= 0.05,
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})

    def _run_optional_cellgym(self, protocol: ProtocolSpec) -> TrajectorySummary:
        """Delegate to optional external ``cellgym>=0.3.0`` when installed locally."""
        import cellgym
        from cellgym.agents.random_agent import RandomAgent  # type: ignore[import-not-found]

        cfg = cellgym.load_config(task_name="thyroid_gpnmb")
        cfg.environment.n_cells = 16
        cfg.environment.max_steps = protocol.max_steps
        cfg.budgets.max_steps = protocol.max_steps
        cfg.budgets.initial_budget_usd = protocol.budget_usd
        cfg.task.baseline_profile = protocol.cohort
        env = cellgym.BioLabEnv(config=cfg)
        obs, info = env.reset(seed=protocol.seed, options={"cell_line": protocol.cohort})
        agent = RandomAgent(env, seed=protocol.seed)
        ood_flags: set[str] = set()
        steps = 0
        for _ in range(protocol.max_steps):
            action = agent.act(obs, deterministic=False)
            obs, _reward, terminated, truncated, info = env.step(action)
            steps += 1
            ood = info.get("ood_assessment")
            if ood is not None:
                ood_flags.update(str(f) for f in getattr(ood, "flags", ()))
            if terminated or truncated:
                break
        metrics = info.get("task_metrics", {})
        receipt = info.get("budget_receipt")
        remaining = float(getattr(receipt, "remaining_budget_usd", protocol.budget_usd))
        summary = TrajectorySummary(
            cohort=str(info.get("true_cell_line", protocol.cohort)),
            backend="MockCellGemmaBackend",
            provenance="surrogate_sim",
            drug_queried=protocol.candidates[0] if protocol.candidates else None,
            gpnmb_fc=round(float(metrics.get("gpnmb_fold_change", 1.0)), 4),
            car_t_killing=round(float(metrics.get("car_t_killing_efficiency", 0.0)), 4),
            viability=round(float(metrics.get("viability", 1.0)), 4),
            budget_saved_pct=round(max(0.0, min(100.0, (remaining / protocol.budget_usd) * 100.0)), 2),
            steps=max(1, steps),
            ood_flags=tuple(sorted(ood_flags)),
            candidate_provenance={
                c: ("vehicle_control" if c.lower() == "dmso_vehicle" else "surrogate_sim")
                for c in protocol.candidates
            },
            declared_resistant=bool(info.get("declared_resistant", False)),
            task_solved=bool(info.get("task_solved", False)),
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})

    def _run_surrogate_fallback(self, protocol: ProtocolSpec) -> TrajectorySummary:
        prof = _SURROGATE_PROFILES.get(protocol.cohort, _SURROGATE_PROFILES["B-CPAP"])
        summary = TrajectorySummary(
            cohort=protocol.cohort,
            backend="MockCellGemmaBackend",
            provenance="surrogate_sim",
            drug_queried=protocol.candidates[0] if protocol.candidates else None,
            gpnmb_fc=float(prof["gpnmb_fc"]),
            car_t_killing=float(prof["car_t_killing"]),
            viability=float(prof["viability"]),
            budget_saved_pct=float(prof["budget_saved_pct"]),
            steps=min(3, protocol.max_steps),
            ood_flags=(),
            candidate_provenance={
                c: ("vehicle_control" if c.lower() == "dmso_vehicle" else "surrogate_sim")
                for c in protocol.candidates
            },
            declared_resistant=bool(prof["declared_resistant"]),
            task_solved=bool(prof["task_solved"]),
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})
