"""The ``metadata.json`` sidecar Alloy reads next to each MCAP.

Alloy only treats a JSON/YAML file as metadata if its name contains ``metadata`` and it sits in the MCAP's
folder or a parent (the closest wins). Its Scenarios filter matches by robot, location, date and release,
so ``release`` carries the loop iteration: that is what lets "iteration 1 vs iteration 2" be a filter.

Alloy doesn't document which sidecar keys it maps to those filters; the names below are our best guess
(see docs/integration-notes.md, open question 2). Check them against one upload and rename if needed.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def write_sidecar(
    folder: str | Path,
    *,
    run_id: str,
    scenario: str,
    params: dict[str, Any],
    outcome: str,
    loop_iter: int,
    backend: str,
    robot: str = "sim-so101",
    location: str = "antioch-cloud",
    extra: dict[str, Any] | None = None,
) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "robot": robot,
        "location": location,
        "release": f"loop-iter-{loop_iter}",
        "mission": f"{scenario}/{run_id}",
        "source": backend,
        "scenario": scenario,
        "run_id": run_id,
        "loop_iter": loop_iter,
        "outcome": outcome,
        "params": params,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        **(extra or {}),
    }
    path = folder / "metadata.json"
    path.write_text(json.dumps(meta, indent=2, sort_keys=False) + "\n")
    return path
