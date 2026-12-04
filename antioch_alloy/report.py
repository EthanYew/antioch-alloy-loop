"""Failure rates per iteration, our own read of *why* runs failed, and a score for Alloy's findings.

Every run has its own verdict (``result.json``), so we always know the true answer. That lets us check that
Alloy's finding (an agent's answer, or a Scenario's matches) picked out the right runs, not just a
plausible story: ``score`` compares a list of run ids Alloy flagged against the runs that really failed.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from antioch_alloy.sweep import FRICTIONS, MASSES_KG, OUTPUTS, case_id, iter_dir, load_results


def failure_table(rows: list[dict]) -> str:
    by_case = {r["case"]: r for r in rows}
    lines = ["| friction \\ mass | " + " | ".join(f"{m:.2f} kg" for m in MASSES_KG) + " |",
             "|---|" + "---|" * len(MASSES_KG)]
    for f in FRICTIONS:
        cells = []
        for m in MASSES_KG:
            r = by_case.get(case_id(f, m))
            cells.append("·" if r is None else ("held" if r["outcome"] == "passed" else "**FAIL**"))
        lines.append(f"| {f:.1f} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def summarize(loop_iter: int, root: Path = OUTPUTS) -> dict:
    rows = load_results(loop_iter, root)
    if not rows:
        raise SystemExit(f"no results under {iter_dir(loop_iter, root)}")
    failed = [r for r in rows if r["outcome"] != "passed"]
    knobs_file = iter_dir(loop_iter, root) / "knobs.json"
    knobs = json.loads(knobs_file.read_text()) if knobs_file.exists() else {}
    return {"iter": loop_iter, "runs": len(rows), "failed": len(failed),
            "failure_rate": len(failed) / len(rows), "knobs": knobs, "rows": rows}


def ground_truth_finding(rows: list[dict]) -> str:
    """What a correct root-cause answer should say: where failures sit in parameter space."""
    failed = [r for r in rows if r["outcome"] != "passed"]
    if not failed:
        return "No failures."
    by_friction = defaultdict(lambda: [0, 0])
    for r in rows:
        by_friction[r["params"]["friction"]][0] += r["outcome"] != "passed"
        by_friction[r["params"]["friction"]][1] += 1
    worst = max(r["params"]["friction"] for r in failed)
    lightest = min(r["params"]["mass_kg"] for r in failed)
    slips = sum(1 for r in failed if r.get("slip_onset_s") is not None)
    margins = [r["grip_margin"] for r in failed if r.get("grip_margin") is not None]
    parts = [f"{len(failed)}/{len(rows)} runs dropped the cube; {slips} of them slipped during the lift.",
             f"Every failure has friction ≤ {worst:.1f} and mass ≥ {lightest:.2f} kg; rate by friction: "
             + ", ".join(f"{f:.1f}→{n}/{t}" for f, (n, t) in sorted(by_friction.items())) + "."]
    if margins:
        parts.append(f"Grip margin (friction capacity ÷ load) in failed runs: {min(margins):.2f}–{max(margins):.2f} "
                     "(below 1 means the jaws can't hold the cube's weight plus lift acceleration).")
    return " ".join(parts)


def score(loop_iter: int, flagged_ids: list[str], root: Path = OUTPUTS) -> dict:
    """Precision/recall of Alloy's flagged runs against our own verdicts. Ids may be run ids or case ids."""
    rows = load_results(loop_iter, root)
    truth = {r["run_id"] for r in rows if r["outcome"] != "passed"}
    case_to_run = {r["case"]: r["run_id"] for r in rows}

    def resolve(s: str) -> str:
        # Antioch names cases "mu0.1-m0.5"; our files say "mu0.1-m0.50". Accept both, and plain run ids.
        m = re.fullmatch(r"mu([\d.]+)-m([\d.]+)", s)
        return case_to_run.get(case_id(float(m[1]), float(m[2])), s) if m else s

    flagged = {resolve(i) for i in (s.strip() for s in flagged_ids) if i}
    tp = len(flagged & truth)
    return {"flagged": len(flagged), "truly_failed": len(truth), "correct": tp,
            "precision": tp / len(flagged) if flagged else None,
            "recall": tp / len(truth) if truth else None,
            "missed": sorted(truth - flagged), "false_alarms": sorted(flagged - truth)}


def markdown(iters: list[int], root: Path = OUTPUTS) -> str:
    out = ["# Loop report", ""]
    summaries = [summarize(i, root) for i in iters]
    out += ["| iteration | knobs | runs | failed | failure rate |", "|---|---|---|---|---|"]
    for s in summaries:
        knobs = ", ".join(f"{k}={v}" for k, v in s["knobs"].items() if k != "backend")
        out.append(f"| {s['iter']} | {knobs} | {s['runs']} | {s['failed']} | {s['failure_rate']:.0%} |")
    for s in summaries:
        out += ["", f"## Iteration {s['iter']}", "", failure_table(s["rows"]), "",
                "**What a correct root cause says:** " + ground_truth_finding(s["rows"])]
    return "\n".join(out) + "\n"


def plot(iters: list[int], path: Path, root: Path = OUTPUTS) -> Path | None:
    """Failure rate by friction, one line per iteration. Needs matplotlib (`uv sync --extra plot`)."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping the chart (uv sync --extra plot)")
        return None
    fig, ax = plt.subplots(figsize=(6, 3.5))
    for i in iters:
        rows = load_results(i, root)
        rates = []
        for f in FRICTIONS:
            sub = [r for r in rows if abs(r["params"]["friction"] - f) < 1e-9]
            rates.append(100 * sum(r["outcome"] != "passed" for r in sub) / max(1, len(sub)))
        ax.plot(FRICTIONS, rates, marker="o", label=f"iteration {i}")
    ax.set_xlabel("surface friction coefficient")
    ax.set_ylabel("runs that dropped the cube (%)")
    ax.set_ylim(-5, 105)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    return path
