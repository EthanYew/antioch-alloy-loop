# Integration notes: what each platform actually does, and where they meet

Checked 2026-12-04 against antioch-sim **0.5.748** (the pin in Antioch's public starter), alloy-sdk
**0.1.5**, and the public docs linked at the bottom. "Verified" means we ran it or read it in the installed
package; "documented" means we read it in docs but haven't exercised it.

## Antioch (simulation)

| What | Status | Detail |
|---|---|---|
| Scenarios are Python functions with `@antioch.scenario` | verified | Parameters via `antioch.param(default, ge=, le=, description=)`; **no `gt`/`lt`**. Grids via `antioch.case(grid={...}, id="...")` |
| Discovery runs locally, no GPU | verified | `uv run antioch scenario collect pick_cube --all-cases` lists all 18 runs of `sim/pick_cube.py` |
| Runs execute only on Antioch's cloud sessions | documented | `scenario run` / `suite run`; `--parallel N`; waits for verdicts unless `--detach` |
| Override parameters per submission | verified (CLI help) | `scenario run --set key=value` (a comma list makes a grid). **`suite run` has no `--set`**, which is why the loop uses `scenario run --all-cases` |
| Idempotent resubmission | documented | Same `--invocation-id` returns the same runs |
| Telemetry format | verified | `antioch.Logger` → Rerun **`.rrd`**, not MCAP. `Logger.scalar/value/image` |
| Attach files to a run | verified (signature) | `run.add_artifact(path, name=, content_type=, description=)`; pull with `scenario download --invocation-id ID -o DIR` |
| Webhooks / completion callbacks | none found | Poll or block on the CLI |
| SO-101 model | documented | Catalog asset `robots/so101-follower@v2` (Antioch's starter loads it); joints named shoulder_pan … gripper |
| Isaac APIs used by `sim/pick_cube.py` | verified in type stubs only | `DynamicCuboid(physics_material=, mass=)`, `PhysicsMaterial(static_friction=)`, `Articulation.set_dof_max_efforts`, `XformPrim.get_world_poses` |

## Alloy (finding the failure)

| What | Status | Detail |
|---|---|---|
| Ingests MCAP | documented | Also ROS 1 bags. Lifecycle: Queued → Ingesting → **Ingested** (SQL needs Ingested; Replay works on landing) |
| Python SDK upload | verified (package source) | `pip install alloy-sdk` (Python 3.12 only). `from alloy import storage`; `storage.connect().upload_folder(dir, path=..., overwrite=False)`. Env: `ALLOY_API_KEY`, `ALLOY_DATA_URL` |
| Upload rules | verified (package source) | Only `.mcap`, `.json`, `.yml`, `.yaml`; one other file fails the whole folder. No overwrite: new path per upload |
| Metadata sidecar | documented | A JSON/YAML file whose name contains `metadata`, in the MCAP's folder or a parent (closest wins) |
| SQL from Python | documented | `from alloy import sql`; `sql.connect().fetch("SELECT ... FROM alloy.mesh.file_meta")`. Per-topic table names depend on the MCAP; discover with `list_mesh_tables` over MCP |
| MCP server (for Codex / Claude Code) | documented | `codex mcp add alloy --url https://aus.usealloy.ai/mcp` then `codex mcp login alloy`; `claude mcp add alloy --transport http https://aus.usealloy.ai/mcp` then `/mcp`. Browser sign-in. **Read-only**: query, compare missions, reports; no uploads |
| Scenarios (Alloy's, not Antioch's) | documented | A failure pattern written in plain English; scans history, then checks every new upload. Filter matches by robot, location, date, **release** |

Note the name clash: an **Antioch scenario** is a simulation test; an **Alloy Scenario** is a saved failure
pattern. The docs here say "Alloy Scenario" whenever they mean the second.

## Where they meet: this repo

```
Antioch run (Isaac Sim)                    this repo                               Alloy
─────────────────────────   ──────────────────────────────────────────   ─────────────────────────
antioch.Logger → .rrd   ─┐   TeeLogger: same calls, also writes MCAP
                         ├─▶ run.mcap + metadata.json + result.json   ─▶ Storage (SDK upload)
run.add_artifact(...)   ─┘   scenario download → outputs/iter-N/           → Alloy Scenario matches
                             stage (only .mcap/.json) → upload             → Agent / MCP: "why?"
                             report + score (our verdicts vs Alloy's)  ◀── run ids Alloy flagged
```

`result.json` is our own verdict per run. Because we know which runs really failed, `python -m antioch_alloy
score` can measure whether Alloy flagged the right ones (precision and recall), instead of trusting a story.

## Open questions (answer these with real accounts)

1. **Can the Antioch engine image install `mcap`?** The Dockerfile tries `pip install`; if it can't, the
   scenario writes `run.telemetry.jsonl` and the upload step converts it. Either way works; MCAP-in-cloud is tidier.
2. **Which sidecar keys does Alloy use for robot / release filters?** We write `robot`, `location`, `release`,
   `mission`. Upload one run, then check the Scenario filter dropdowns and rename keys if they don't show up.
3. **What does `scenario download -o DIR` lay out?** The loop finds files by name (`rglob`), so any nesting
   works, but artifacts with the same name from different runs must land in separate folders. Check once.
4. **What exit code does `scenario run` return when some runs fail?** The runner accepts 0 and 1. Adjust
   `antioch_runner.py` if failed checks return something else.
5. **How long from upload to Ingested?** It decides whether the loop can wait inline or should upload early.
6. **Does Alloy's replay render `foxglove.CompressedImage` JSON messages?** Foxglove does; Alloy's docs don't say.

## Sources

- Antioch's public starter: https://github.com/antioch-robotics/alloy-hackathon (validation status, SO-101 asset, pins)
- antioch-sim on PyPI: https://pypi.org/project/antioch-sim/ (CLI, scenarios, Rerun telemetry)
- Antioch console docs (sign-in needed): https://console.antioch.com/docs
- Alloy docs: https://docs.usealloy.ai/docs/get-started, SDK uploads https://docs.usealloy.ai/docs/mesh-storage/sdk/uploads,
  SDK quickstart https://docs.usealloy.ai/docs/storage/sdk/quickstart, Scenarios https://docs.usealloy.ai/docs/use-cases/scenarios,
  coding agents https://docs.usealloy.ai/docs/integrations/coding-agents
- Alloy MCP overview: https://www.usealloy.ai/product/mcp
