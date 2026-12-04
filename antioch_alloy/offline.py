"""Run the grid locally with the stand-in grasp model: no GPU, no accounts, about a second."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from antioch_alloy.grasp_model import GraspParams, params_dict, simulate
from antioch_alloy.mcap_log import McapRecorder, TeeLogger
from antioch_alloy.sidecar import write_sidecar
from antioch_alloy.sweep import OUTPUTS, grid, iter_dir

SCENARIO = "pick_cube"


def run_grid(loop_iter: int, knobs: dict, root: Path = OUTPUTS) -> Path:
    out = iter_dir(loop_iter, root)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for case in grid():
        p = GraspParams(
            friction=case["friction"],
            mass_kg=case["mass_kg"],
            seed=case["seed"],
            grip_force_n=knobs["grip_force_n"],
            lift_accel_m_s2=knobs["lift_accel_m_s2"],
        )
        run_id = f"offline-i{loop_iter}-{case['case']}"
        folder = out / run_id
        log = TeeLogger(McapRecorder(folder / "run.mcap"))
        result = simulate(p, log)
        log.close()
        outcome = "passed" if result.held else "failed"
        params = {**params_dict(p), "loop_iter": loop_iter}
        write_sidecar(folder, run_id=run_id, scenario=SCENARIO, params=params, outcome=outcome,
                      loop_iter=loop_iter, backend="offline-model", location="local")
        (folder / "result.json").write_text(json.dumps({
            "run_id": run_id, "case": case["case"], "loop_iter": loop_iter, "outcome": outcome,
            "params": params, "held": result.held, "final_height_m": result.final_height_m,
            "max_slip_m": result.max_slip_m, "slip_onset_s": result.slip_onset_s,
            "grip_margin": result.grip_margin,
        }, indent=2) + "\n")
    (out / "knobs.json").write_text(json.dumps({"backend": "offline", **knobs}, indent=2) + "\n")
    return out
