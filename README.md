# antioch-alloy-loop

Run robot simulations on [Antioch](https://antioch.com), find out why they failed with
[Alloy](https://www.usealloy.ai), fix, and run again. A small, working bridge between the two.

**The problem it solves.** Antioch runs Isaac Sim scenarios on cloud GPUs and records their telemetry as Rerun
`.rrd` files. Alloy is built to investigate robot recordings, but it ingests **MCAP**. Neither has a hook into
the other. This repo connects them and closes the loop:

```
 1 RUN        Antioch: a scenario over a grid of conditions (here: friction × cube mass), N runs in parallel
 2 CAPTURE    TeeLogger: same calls as antioch.Logger, also writes run.mcap + a metadata.json sidecar
 3 FIND       Alloy: upload via SDK → an Alloy Scenario flags matching runs → Agent / MCP explains why
 4 FIX        change a controller setting (or code), as an agent or a person decides from Alloy's finding
 5 RUN AGAIN  same grid, new setting → compare iterations; score Alloy's flags against the true verdicts
```

## Try it in a minute, no accounts

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12.

```sh
uv sync --extra plot
uv run python -m antioch_alloy loop --iter 1                     # 18 runs, offline model
uv run python -m antioch_alloy loop --iter 2 --grip-force-n 15   # the fix
open outputs/report.md outputs/loop.png
```

The offline backend is a small deterministic grasp model with a **planted failure**: at the default grip force
a heavy cube slips out of the jaws on low-friction surfaces. Because we know the cause, we can check that Alloy
finds it.

| | grip force | failed runs | where |
|---|---|---|---|
| iteration 1 | 5 N | 6 / 18 (33%) | friction ≤ 0.5, mass ≥ 0.2 kg |
| iteration 2 | 15 N | 1 / 18 (6%) | friction 0.1 with 0.5 kg: beyond the gripper's max force; a setting can't fix it |

Every run folder in `outputs/iter-N/<run>/` has `run.mcap` (open it in [Foxglove](https://foxglove.dev) or
upload it to Alloy), `metadata.json` (Alloy's sidecar) and `result.json` (our own verdict).

## With real accounts

```sh
uv sync --extra antioch --extra alloy --extra plot
cp .env.example .env              # ALLOY_API_KEY, ALLOY_DATA_URL (Alloy → Storage → Data → API keys)
set -a; source .env; set +a
uv run antioch setup              # browser sign-in
cp antioch.example.yaml antioch.yaml   # fill id + organization_id (or `uv run antioch init`)

uv run python -m antioch_alloy loop --iter 1 --backend antioch            # cloud runs → Alloy
# In Alloy: create the Alloy Scenario from docs/telemetry.md, ask the Agent why loop-iter-1 runs failed.
# Save the run ids it flagged, one per line, then check them against the true verdicts:
uv run python -m antioch_alloy score --iter 1 --flagged flagged.txt
uv run python -m antioch_alloy loop --iter 2 --backend antioch --grip-force-n 15
```

A coding agent can drive steps 3–5 itself through Alloy's MCP server: see [AGENTS.md](AGENTS.md).

## Status: what works and what doesn't yet

| Part | Status |
|---|---|
| MCAP writer, sidecar, staging, report, scoring, offline backend | working, tested (`pytest`) |
| `sim/pick_cube.py` (SO-101 in Isaac Sim on Antioch) | discovered by `antioch scenario collect` (18 cases, `--set` overrides work); **never run in the cloud**. Its Isaac calls exist in Isaac Sim 6.0.1's type stubs. Calibration steps in [docs/challenge-day.md](docs/challenge-day.md#first-cloud-run-calibrate-pick_cube-expect-3060-min) |
| Alloy SDK upload | written against alloy-sdk 0.1.5's source; not yet run with a key |
| Alloy Scenario / Agent / MCP steps | done by hand or by an agent in Alloy; this repo supplies the data and the scoring |

## Layout

| Path | What |
|---|---|
| `antioch_alloy/mcap_log.py` | `TeeLogger` (drop-in for `antioch.Logger` that also writes MCAP), `McapRecorder`, JSON-lines fallback and converter |
| `antioch_alloy/sidecar.py` | `metadata.json` for Alloy: robot, release (= loop iteration), params, outcome |
| `antioch_alloy/grasp_model.py` | offline stand-in for the simulator, with the planted failure |
| `antioch_alloy/antioch_runner.py` | `antioch scenario run --all-cases --set ...` + `scenario download` |
| `antioch_alloy/alloy_client.py` | stage only Alloy-acceptable files, upload via SDK, SQL helper |
| `antioch_alloy/report.py` | failure tables, the correct root cause, chart, `score` (precision/recall of Alloy's flags) |
| `sim/pick_cube.py` | the Antioch scenario: SO-101 grips a cube on a pedestal (no IK needed) and lifts it |
| `docs/integration-notes.md` | what each platform does (verified vs documented), open questions, sources |
| `docs/telemetry.md` | MCAP topics, events, sidecar fields, a ready-to-paste Alloy Scenario |
| `docs/challenge-day.md` | decisions to make when a concrete challenge arrives, access checks, roles, timeline |

## Development

```sh
uv run --group dev pytest -q
uv run --group dev ruff check .
```

If pytest fails to start with a `launch_testing` plugin error, a ROS install is leaking plugins into Python:
run with `env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`.

Built on Antioch's public starter conventions ([antioch-robotics/alloy-hackathon](https://github.com/antioch-robotics/alloy-hackathon)):
same SDK pin (antioch-sim 0.5.748), engine image (Isaac Sim 6.0.1) and SO-101 catalog asset. No Antioch or
Alloy software is redistributed here. MIT licensed.
