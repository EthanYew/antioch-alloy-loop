"""Run the grid on Antioch's cloud and download what each run wrote.

Antioch has no webhooks (as of antioch-sim 0.5.748), so this waits on the CLI: ``scenario run`` blocks until
every run has a verdict, then ``scenario download --invocation-id`` pulls every run's artifacts. The
invocation id is saved, and resubmitting the same id returns the same runs, so a crashed loop can be rerun safely.

Flags were read from ``antioch scenario run --help`` on 0.5.748; recheck if the pinned version changes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from pathlib import Path

from antioch_alloy.sweep import OUTPUTS, iter_dir

SCENARIO = "pick_cube"


def _antioch() -> list[str]:
    exe = shutil.which("antioch")
    if exe:
        return [exe]
    if shutil.which("uv"):
        return ["uv", "run", "antioch"]
    raise SystemExit("antioch CLI not found: `uv sync --extra antioch` then `uv run antioch setup`")


def run_command(loop_iter: int, knobs: dict, invocation_id: str, parallel: int) -> list[str]:
    cmd = [*_antioch(), "scenario", "run", SCENARIO, "--all-cases",
           "--set", f"loop_iter={loop_iter}",
           "--invocation-id", invocation_id, "--parallel", str(parallel), "--no-stream", "--json"]
    for key, value in knobs.items():
        cmd += ["--set", f"{key}={value}"]
    return cmd


def run_grid(loop_iter: int, knobs: dict, *, parallel: int = 4, root: Path = OUTPUTS,
             dry_run: bool = False) -> Path:
    out = iter_dir(loop_iter, root)
    out.mkdir(parents=True, exist_ok=True)
    id_file = out / "invocation.txt"
    invocation_id = id_file.read_text().strip() if id_file.exists() else f"aal-i{loop_iter}-{uuid.uuid4().hex[:8]}"
    run = run_command(loop_iter, knobs, invocation_id, parallel)
    download = [*_antioch(), "scenario", "download", "--invocation-id", invocation_id, "-o", str(out), "--json"]
    if dry_run:
        print(" ".join(run))
        print(" ".join(download))
        return out
    id_file.write_text(invocation_id + "\n")
    (out / "knobs.json").write_text(json.dumps({"backend": "antioch", **knobs}, indent=2) + "\n")
    print(f"submitting {invocation_id} (waits for every verdict; failed runs are expected)")
    # A non-zero exit here usually means some runs failed their checks, which is the point of the sweep.
    proc = subprocess.run(run, capture_output=True, text=True, check=False)
    (out / "antioch_run.jsonl").write_text(proc.stdout)
    if proc.returncode not in (0, 1):
        raise SystemExit(f"antioch scenario run exited {proc.returncode}:\n{proc.stderr[-2000:]}")
    subprocess.run(download, check=True)
    return out
