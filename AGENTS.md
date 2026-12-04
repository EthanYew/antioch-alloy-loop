# Instructions for coding agents (Codex, Claude Code)

You close the loop: read what Alloy found in the last iteration, change one thing, run the next iteration,
and report whether it helped. Read README.md first.

## Setup (once per machine)

- Alloy MCP: `codex mcp add alloy --url https://aus.usealloy.ai/mcp && codex mcp login alloy`
  (Claude Code: `claude mcp add alloy --transport http https://aus.usealloy.ai/mcp`, then `/mcp` to sign in).
  The server is read-only: it queries, compares and reports; uploads go through `python -m antioch_alloy upload`.
- Alloy MCP tool names: _fill in after connecting (list them, then write the names here)._

## One iteration (N = the last finished iteration)

1. Ask Alloy (MCP) which runs with release `loop-iter-N` failed and why. Ask for the run ids and the
   parameters they share. Write the ids to `outputs/flagged-iter-N.txt`, one per line.
2. Check the finding before acting on it:
   `uv run python -m antioch_alloy score --iter N --flagged outputs/flagged-iter-N.txt`.
   If recall is below 0.8 or precision is below 0.8, say so, and refine the Alloy query before fixing anything.
3. Choose **one** change, justified by the finding:
   - a controller setting: `--grip-force-n` (0–15 N; the gripper can't exceed 15), `--lift-accel-m-s2`;
   - or a code change in `sim/pick_cube.py`'s controller (keep the parameter names; run `pytest`).
4. Run iteration N+1 with the same grid and backend as N:
   `uv run python -m antioch_alloy loop --iter N+1 --backend <same> <your change>`.
5. Report: the finding (one sentence, with the numbers), the change, failure rate N → N+1 from
   `outputs/report.md`, and any failures left that the change can't reach, with the reason.

## Rules

- Change one thing per iteration, or the comparison means nothing.
- Never edit `result.json` or `metadata.json` by hand: they are the evidence.
- Don't claim a fix from a single case. Compare the whole grid.
- Don't commit `outputs/`, `.env`, or `antioch.yaml` (they're gitignored for a reason).
