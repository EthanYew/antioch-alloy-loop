# Challenge day: decisions to make once the brief is revealed

The challenge itself is secret until kick-off (10:00, Sat 5 Dec; hard submission cutoff **18:30**). This repo
is built so most of it survives whatever the brief says. This page lists what we decide on the day, in order,
with a default for each so nobody stalls.

## What stays the same whatever the brief says

- `antioch_alloy/mcap_log.py`: any Antioch scenario gets MCAP for Alloy by swapping `antioch.Logger` for `TeeLogger`.
- `sidecar.py`, `alloy_client.py`: upload with a release label per loop iteration.
- `report.py` + `score`: our own verdicts vs what Alloy flagged. Keep this: it's how we *prove* the finding.
- The loop shape: `run → upload → find → fix → run again`, one CLI command per stage.

What changes: the scenario (`sim/pick_cube.py`), the grid (`sweep.py`), the knobs a fix may turn, and the
Alloy Scenario text.

## Decision 1: does the brief fit pick-and-lift? (10:00–10:15)

| If the brief… | Then |
|---|---|
| names no specific task, or a manipulation/grasp task | **Default: keep `pick_cube`.** Retune the grid to the brief's objects |
| names a different task (navigation, assembly, inspection) | Write a new Antioch scenario with the same shape: params → `TeeLogger` → `result.json` + sidecar → `add_artifact`. `antioch-waypoint-starter` (Jetbot) is a ready navigation base |
| supplies its own logs or robot data | Skip Antioch for "run"; point `upload` at their MCAP/bags and spend the time on find/fix |
| is hardware-first (SO-101 on the table) | Record real runs as MCAP with the same topics; Antioch replays the failure cases in sim |

Question to ask the organisers early: *is a simulation-only entry judged the same?* (The event page says yes.)

## Decision 2: what counts as "the fix"? (by 11:00)

Pick one, in this order of risk:

1. **A controller setting (default).** The agent reads Alloy's finding and changes a knob (`--grip-force-n`,
   `--lift-accel-m-s2`). Cheap, reliable, easy to show.
2. **A code change by a coding agent.** Codex/Claude Code, connected to Alloy's MCP, edits the scenario's
   controller (e.g. "slow the lift when the cube is heavy"). More impressive, riskier.
3. **A targeted regression suite.** Instead of fixing, the agent turns the failure region into new test cases
   (a denser grid around friction 0.1–0.3). Pairs well with 1 or 2.

Have a story for what a setting can't fix. In the offline model, friction 0.1 with a 0.5 kg cube fails even at
the gripper's maximum force. Saying "this needs a hardware change, and the loop told us so" is a strong point,
not a weakness.

## Decision 3: how does Alloy "find" it? (by 11:30)

| Option | Use when |
|---|---|
| **Alloy Scenario** (plain-English pattern, checks every new upload); text in `docs/telemetry.md` | Default. It's the repeatable part, and it catches the same failure automatically in iteration 2 |
| Alloy Agent investigation ("why did loop-iter-1 runs fail?") | For the root-cause sentence in the demo |
| MCP from Codex / Claude Code | When the fix is automated (Decision 2, options 1–2) |

Always run `python -m antioch_alloy score --iter 1 --flagged flagged.txt` on whatever Alloy returns. A finding
whose precision and recall we measured beats one that only sounds right.

## Access checks (10:30–11:00): each person does one

| Check | Command | Passes when |
|---|---|---|
| Antioch sign-in | `uv sync --extra antioch && uv run antioch setup` | browser login done; `antioch.yaml` made from `antioch.example.yaml` |
| Antioch discovers ours | `uv run antioch scenario collect pick_cube --all-cases` | lists 18 runs (already verified offline) |
| Antioch cloud smoke | `uv run antioch scenario run pick_cube --cases mu0.9-m0.05 --no-stream` | a verdict comes back, artifacts include `run.mcap` or `run.telemetry.jsonl` |
| Alloy SDK | `.env` from `.env.example`; `python -m antioch_alloy loop --iter 1` (offline) | prints `uploaded 18 recordings` |
| Alloy ingest | Alloy → Storage | the files reach **Ingested**; Replay shows `/slip` and `/events` |
| Alloy MCP | `codex mcp add alloy --url https://aus.usealloy.ai/mcp && codex mcp login alloy` | list the tools; write the names into `AGENTS.md` |

Fallbacks: no Alloy API key → `upload` stages the folder, then drag it into Alloy's web upload. Antioch blocked →
the offline backend keeps the Alloy half of the demo alive. Then decide whether to keep waiting.

## First cloud run: calibrate `pick_cube` (expect 30–60 min)

The Isaac scenario has never stepped (`docs/integration-notes.md`). Tune with one case, watching Mission Control:

1. `ready_pose_rad`: the arm should end with open jaws a few cm above the ground, pointing down. Check the
   viewport, adjust the 5 joint angles.
2. `jaw_lever_m` and `grip_force_n`: at friction 0.9 and 0.05 kg the cube must be held. Raise the lever arm if
   even easy cases slip.
3. `lift_delta_rad`: the sign and size that raise the jaws about 10 cm. Watch `/arm/state gripper_z_m`.
4. Then run the full grid and adjust the default `grip_force_n` until roughly a third of the cases fail, all at
   low friction. That's the planted failure.

Pass calibration values with `--set`, then bake them into the defaults once they work.

## Roles and timeline (team of 4–6)

| Time | Antioch | Bridge / loop | Alloy | Agent & demo |
|---|---|---|---|---|
| 10:00–10:30 | Brief → Decision 1 | | | |
| 10:30–11:00 | access checks (above) | | | |
| 11:00–13:00 | calibrate `pick_cube` | `--backend antioch` end to end on 2 cases | Alloy Scenario on offline iter-1; check it with `score` | MCP connected; agent answers "what failed in loop-iter-1?" |
| 13:30–15:30 | full grid, iter-1 on cloud | hardening, retries | Scenario + Agent on the cloud iter-1 | agent applies the fix → iter-2: **loop closes once** |
| 15:30–17:00 | iter-2 | `report --plot` chart | Alloy report iter-1 vs iter-2 | record a backup video of the whole loop |
| **17:00** | **code freeze** | | | pitch |
| **18:15** | **submit** (cutoff 18:30) | | | |

With 4 people: merge Bridge into Antioch and Agent into Alloy.

## Pitch (3 minutes)

1. The problem: simulation produces piles of logs nobody reads, so failures get rerun instead of understood.
2. The loop, live or on video: N Antioch runs → MCAP into Alloy → the Alloy Scenario flags the slips, all at low
   friction → the agent raises grip force through Alloy's MCP → iteration 2 → the chart.
3. Proof: our verdicts vs Alloy's flags (precision/recall from `score`), and the one failure a setting can't fix.
4. Why it generalises: one logger swap turns any Antioch scenario into an Alloy mission.
