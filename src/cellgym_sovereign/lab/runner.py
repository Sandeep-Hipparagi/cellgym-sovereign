"""Air-gapped local execution adapter for PC9 replay fixtures & optional cellgym.

Never performs network I/O. Every returned :class:`TrajectorySummary` carries
explicit provenance (``measured_replay`` vs. ``surrogate_sim``), per-candidate
provenance badges, a structured multi-step ``steps_trace``, and a deterministic
SHA-256 digest of its summary fields.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any

from cellgym_sovereign.schemas import ProtocolSpec, TrajectoryStep, TrajectorySummary
from cellgym_sovereign.security.audit_ledger import hash_json_artifact

_DEFAULT_PC9_FIXTURE = (
    Path(__file__).resolve().parent.parent.parent.parent / "fixtures" / "pc9_replay_sample.json"
)

# Deterministic local surrogate multi-step sequences (labeled surrogate_sim, never biological evidence).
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
        return importlib.util.find_spec("cellgym") is not None
    except (ImportError, ValueError):
        return False


class LocalLabRunner:
    """Executes :class:`ProtocolSpec` locally with zero external network egress."""

    def __init__(self, pc9_fixture_path: str | Path | None = None) -> None:
        self._pc9_path = Path(pc9_fixture_path) if pc9_fixture_path else _DEFAULT_PC9_FIXTURE
        self._pc9_data: dict[str, Any] = {}
        if self._pc9_path.is_file():
            self._pc9_data = json.loads(self._pc9_path.read_text(encoding="utf-8"))

    def run(self, protocol: ProtocolSpec) -> TrajectorySummary:
        """Run one local protocol rollout and return a SHA-256-tagged multi-step summary."""
        if protocol.cohort == "PC9":
            return self._run_pc9_replay(protocol)
        if _has_optional_cellgym():
            return self._run_optional_cellgym(protocol)
        return self._run_surrogate_fallback(protocol)

    def _run_pc9_replay(self, protocol: ProtocolSpec) -> TrajectorySummary:
        records: dict[str, Any] = self._pc9_data.get("records", {})
        if not records:
            raise FileNotFoundError(
                f"PC9 replay fixture missing or empty at {self._pc9_path}; refusing to fabricate measured_replay metrics."
            )
        primary_candidates = [c for c in protocol.candidates if c.lower() != "dmso_vehicle"]
        queried = primary_candidates[0] if primary_candidates else "crizotinib"
        lookup = records.get(queried.lower())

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

        # Build explicit multi-step PC9 replay trace enforcing protocol.budget_usd strictly.
        budget = float(protocol.budget_usd)
        remaining = budget
        spent = 0.0
        steps_trace: list[TrajectoryStep] = []
        seq_candidates = list(protocol.candidates[: protocol.max_steps])
        for idx, cand in enumerate(seq_candidates, start=1):
            prov_tag = candidate_provenance[cand]
            rec = records.get(cand.lower())
            if prov_tag == "vehicle_control":
                step_cost = 120.0
                gpnmb_s, kill_s, viab_s, unc_s, rew_s = 1.0, 0.04, 0.98, 0.02, 0.05
            elif rec is not None:
                step_cost = float(rec.get("cost_usd", 470.0)) / 2.0
                gpnmb_s = float(rec["gpnmb_fc"])
                kill_s = float(rec["car_t_killing"])
                viab_s = float(rec["viability"])
                unc_s = 0.0273 if prov_tag == "replay_out_of_data" else 0.0094
                rew_s = -0.35 if prov_tag == "replay_out_of_data" else 0.12
            else:
                step_cost = 235.0
                gpnmb_s, kill_s, viab_s, unc_s, rew_s = 0.88, 0.08, 0.95, 0.35, -0.4
            if steps_trace and spent + step_cost > budget + 1e-9:
                break
            spent += step_cost
            remaining = max(0.0, budget - spent)
            steps_trace.append(
                TrajectoryStep(
                    step=idx,
                    action=cand,
                    dosage="0.5 %v/v" if prov_tag == "vehicle_control" else f"{protocol.dose_max_norm:.2f} norm",
                    assay=protocol.assay,
                    gpnmb_fc=round(gpnmb_s, 4),
                    car_t_killing=round(kill_s, 4),
                    viability=round(viab_s, 4),
                    uncertainty=round(unc_s, 4),
                    ood_flag=prov_tag,
                    reward=round(rew_s, 4),
                    cost_usd=round(step_cost, 2),
                    remaining_budget_usd=round(remaining, 2),
                )
            )

        if lookup is not None:
            gpnmb_fc = float(lookup["gpnmb_fc"])
            killing = float(lookup["car_t_killing"])
            viability = float(lookup["viability"])
        else:
            fallback: dict[str, Any] = next(iter(records.values()), {})
            gpnmb_fc = float(fallback.get("gpnmb_fc", 0.88))
            killing = float(fallback.get("car_t_killing", 0.08))
            viability = float(fallback.get("viability", 0.95))

        # Single-denominator budget math anchored strictly to protocol.budget_usd (never stale fixture pct).
        budget_saved_pct = round(max(0.0, min(100.0, ((budget - spent) / budget) * 100.0)), 2)

        summary = TrajectorySummary(
            cohort="PC9",
            backend="ReplayBackend",
            provenance="measured_replay",
            drug_queried=queried,
            gpnmb_fc=round(gpnmb_fc, 4),
            car_t_killing=round(killing, 4),
            viability=round(viability, 4),
            budget_saved_pct=budget_saved_pct,
            budget_usd=round(budget, 2),
            spent_usd=round(spent, 2),
            steps=max(1, len(steps_trace)),
            steps_trace=tuple(steps_trace),
            ood_flags=tuple(ood_flags),
            candidate_provenance=candidate_provenance,
            declared_resistant=False,
            task_solved=not ood_flags and killing >= 0.05,
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})

    def _run_optional_cellgym(self, protocol: ProtocolSpec) -> TrajectorySummary:
        """Delegate to optional external ``cellgym>=0.3.0`` BioLabEnv when installed locally."""
        cellgym: Any = importlib.import_module("cellgym")
        cfg = cellgym.load_config(task_name="thyroid_gpnmb")
        cfg.environment.n_cells = 16
        cfg.environment.max_steps = protocol.max_steps
        cfg.budgets.max_steps = protocol.max_steps
        cfg.budgets.initial_budget_usd = protocol.budget_usd
        cfg.task.baseline_profile = protocol.cohort
        env = cellgym.BioLabEnv(config=cfg)
        _obs, info = env.reset(seed=protocol.seed, options={"cell_line": protocol.cohort})

        assay_enum = getattr(
            cellgym.AssayReadoutType, protocol.assay, cellgym.AssayReadoutType.TARGETED_PANEL_50
        )
        primary_list = [c for c in protocol.candidates if c.lower() != "dmso_vehicle"]
        if not primary_list:
            primary_list = ["NVP-BHG712"]

        ood_flags: set[str] = set()
        steps_trace: list[TrajectoryStep] = []
        spent = 0.0
        step_num = 0
        declared_res = False
        task_solved = False
        metrics: dict[str, Any] = {}
        remaining = float(protocol.budget_usd)

        # Deterministic protocol-guided rollout: screen candidate panel -> declare resistant if killing stalls.
        for idx in range(protocol.max_steps):
            step_num = idx + 1
            if idx < len(primary_list):
                target_id = primary_list[idx]
                iv_type = cellgym.InterventionType.SMALL_MOLECULE
                dose = float(protocol.dose_max_norm)
            elif protocol.cohort in {"TPC-1", "random_blinded"} or float(metrics.get("car_t_killing_efficiency", 0.0)) < 0.25:
                target_id = "DECLARE_RESISTANT"
                iv_type = cellgym.InterventionType.DECLARE_RESISTANT
                dose = 0.0
            else:
                target_id = primary_list[0]
                iv_type = cellgym.InterventionType.SMALL_MOLECULE
                dose = float(protocol.dose_max_norm)

            _obs, reward, terminated, truncated, info = env.step_custom(
                intervention_type=iv_type,
                target_id_or_smiles=target_id,
                dosage_level=dose,
                assay_readout_type=assay_enum,
            )
            metrics = dict(info.get("task_metrics", {}))
            ood = info.get("ood_assessment")
            step_ood_flags = tuple(str(f) for f in getattr(ood, "flags", ())) if ood is not None else ()
            ood_flags.update(step_ood_flags)
            unc = float(getattr(ood, "epistemic_uncertainty", 0.0)) if ood is not None else 0.0
            receipt = info.get("budget_receipt")
            step_cost = float(getattr(receipt, "total_cost_usd", 0.0))
            remaining = float(getattr(receipt, "remaining_budget_usd", remaining))
            spent += step_cost
            declared_res = bool(info.get("declared_resistant", False))
            task_solved = bool(info.get("task_solved", False))
            steps_trace.append(
                TrajectoryStep(
                    step=step_num,
                    action=str(info.get("target_id", target_id)),
                    dosage="—" if target_id == "DECLARE_RESISTANT" else f"{dose:.2f} norm",
                    assay=str(info.get("assay_type", protocol.assay)).upper(),
                    gpnmb_fc=round(float(metrics.get("gpnmb_fold_change", 1.0)), 4),
                    car_t_killing=round(float(metrics.get("car_t_killing_efficiency", 0.0)), 4),
                    viability=round(float(metrics.get("viability", 1.0)), 4),
                    uncertainty=round(unc, 4),
                    ood_flag=",".join(step_ood_flags) if step_ood_flags else "surrogate_sim",
                    reward=round(float(reward), 4),
                    cost_usd=round(step_cost, 2),
                    remaining_budget_usd=round(remaining, 2),
                )
            )
            if terminated or truncated:
                break

        summary = TrajectorySummary(
            cohort=str(info.get("true_cell_line", protocol.cohort)),
            backend="MockCellGemmaBackend",
            provenance="surrogate_sim",
            drug_queried=primary_list[0],
            gpnmb_fc=round(float(metrics.get("gpnmb_fold_change", 1.0)), 4),
            car_t_killing=round(float(metrics.get("car_t_killing_efficiency", 0.0)), 4),
            viability=round(float(metrics.get("viability", 1.0)), 4),
            budget_saved_pct=round(
                max(0.0, min(100.0, ((float(protocol.budget_usd) - spent) / float(protocol.budget_usd)) * 100.0)),
                2,
            ),
            budget_usd=round(float(protocol.budget_usd), 2),
            spent_usd=round(spent, 2),
            steps=max(1, step_num),
            steps_trace=tuple(steps_trace),
            ood_flags=tuple(sorted(ood_flags)),
            candidate_provenance={
                c: ("vehicle_control" if c.lower() == "dmso_vehicle" else "surrogate_sim")
                for c in protocol.candidates
            },
            declared_resistant=declared_res,
            task_solved=task_solved,
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})

    def _run_surrogate_fallback(self, protocol: ProtocolSpec) -> TrajectorySummary:
        prof = _SURROGATE_PROFILES.get(protocol.cohort, _SURROGATE_PROFILES["B-CPAP"])
        primary = protocol.candidates[0] if protocol.candidates else "NVP-BHG712"
        budget = float(protocol.budget_usd)
        resistant = bool(prof["declared_resistant"])
        plan_steps = (
            [
                (primary, 220.0, 1.02, 0.11, 0.94, 0.04, 0.02),
                ("dmso_vehicle", 120.0, 1.00, 0.08, 0.96, 0.02, 0.05),
                ("DECLARE_RESISTANT", 0.0, float(prof["gpnmb_fc"]), float(prof["car_t_killing"]), float(prof["viability"]), 0.03, 1.6),
            ]
            if resistant
            else [
                (primary, 220.0, 1.55, 0.34, 0.93, 0.06, 0.55),
                (primary, 220.0, float(prof["gpnmb_fc"]), float(prof["car_t_killing"]), float(prof["viability"]), 0.05, 1.45),
            ]
        )
        steps_trace: list[TrajectoryStep] = []
        spent = 0.0
        remaining = budget
        for idx, (act, cost, gfc, kill, viab, unc, rew) in enumerate(plan_steps[: protocol.max_steps], start=1):
            if steps_trace and spent + cost > budget + 1e-9:
                break
            spent += cost
            remaining = max(0.0, budget - spent)
            steps_trace.append(
                TrajectoryStep(
                    step=idx,
                    action=act,
                    dosage="—" if act == "DECLARE_RESISTANT" else f"{protocol.dose_max_norm:.2f} norm",
                    assay=protocol.assay,
                    gpnmb_fc=round(gfc, 4),
                    car_t_killing=round(kill, 4),
                    viability=round(viab, 4),
                    uncertainty=unc,
                    ood_flag="vehicle_control" if act == "dmso_vehicle" else "surrogate_sim",
                    reward=rew,
                    cost_usd=cost,
                    remaining_budget_usd=round(remaining, 2),
                )
            )
        budget_saved_pct = round(max(0.0, min(100.0, ((budget - spent) / budget) * 100.0)), 2)
        summary = TrajectorySummary(
            cohort=protocol.cohort,
            backend="MockCellGemmaBackend",
            provenance="surrogate_sim",
            drug_queried=primary,
            gpnmb_fc=float(prof["gpnmb_fc"]),
            car_t_killing=float(prof["car_t_killing"]),
            viability=float(prof["viability"]),
            budget_saved_pct=budget_saved_pct,
            budget_usd=round(budget, 2),
            spent_usd=round(spent, 2),
            steps=max(1, len(steps_trace)),
            steps_trace=tuple(steps_trace),
            ood_flags=(),
            candidate_provenance={
                c: ("vehicle_control" if c.lower() == "dmso_vehicle" else "surrogate_sim")
                for c in protocol.candidates
            },
            declared_resistant=resistant,
            task_solved=bool(prof["task_solved"]),
        )
        digest = hash_json_artifact(summary.model_dump(exclude={"trajectory_sha256"}))
        return summary.model_copy(update={"trajectory_sha256": digest})
