"""The parameter grid both backends run, and the on-disk layout they both produce.

Layout (what Alloy receives, one folder per run):

    outputs/iter-<N>/<run_id>/run.mcap        telemetry (see docs/telemetry.md for topics)
    outputs/iter-<N>/<run_id>/metadata.json   Alloy sidecar: robot, release=loop-iter-N, params, outcome
    outputs/iter-<N>/<run_id>/result.json     our own verdict: the ground truth to score Alloy's findings against
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

FRICTIONS = [0.1, 0.2, 0.3, 0.5, 0.7, 0.9]
MASSES_KG = [0.05, 0.2, 0.5]

# The controller's settings: the "knobs" a fix is allowed to turn between iterations.
DEFAULT_KNOBS = {"grip_force_n": 5.0, "lift_accel_m_s2": 1.0}

OUTPUTS = Path("outputs")


def case_id(friction: float, mass_kg: float) -> str:
    return f"mu{friction:.1f}-m{mass_kg:.2f}"


def grid() -> list[dict]:
    """Every case: friction × mass, each with a fixed seed so reruns are comparable."""
    return [
        {"friction": f, "mass_kg": m, "seed": i, "case": case_id(f, m)}
        for i, (f, m) in enumerate(itertools.product(FRICTIONS, MASSES_KG))
    ]


def iter_dir(loop_iter: int, root: Path = OUTPUTS) -> Path:
    return root / f"iter-{loop_iter}"


def load_results(loop_iter: int, root: Path = OUTPUTS) -> list[dict]:
    """Every run's result.json for one iteration, from either backend."""
    rows = []
    for path in sorted(iter_dir(loop_iter, root).rglob("result.json")):
        rows.append(json.loads(path.read_text()))
    return rows
