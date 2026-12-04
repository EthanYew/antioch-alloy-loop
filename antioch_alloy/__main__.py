"""The loop, one command per stage.

    python -m antioch_alloy run    --iter 1 [--backend offline|antioch] [--grip-force-n 2.0]
    python -m antioch_alloy upload --iter 1 [--dry-run]
    python -m antioch_alloy report --iters 1 2 [--plot outputs/loop.png]
    python -m antioch_alloy score  --iter 1 --flagged flagged.txt   # run/case ids Alloy flagged, one per line
    python -m antioch_alloy loop   --iter 1 ...                     # run + upload + report
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from antioch_alloy import alloy_client, report
from antioch_alloy.sweep import DEFAULT_KNOBS, OUTPUTS


def _knobs(args: argparse.Namespace) -> dict:
    return {"grip_force_n": args.grip_force_n, "lift_accel_m_s2": args.lift_accel_m_s2}


def _run(args: argparse.Namespace) -> None:
    knobs = _knobs(args)
    if args.backend == "offline":
        from antioch_alloy import offline

        out = offline.run_grid(args.iter, knobs, root=args.outputs)
    else:
        from antioch_alloy import antioch_runner

        out = antioch_runner.run_grid(args.iter, knobs, parallel=args.parallel, root=args.outputs,
                                      dry_run=args.dry_run)
        if args.dry_run:
            return
    s = report.summarize(args.iter, args.outputs)
    print(f"[run] iteration {args.iter}: {s['failed']}/{s['runs']} runs failed ({s['failure_rate']:.0%}) → {out}")


def _upload(args: argparse.Namespace) -> None:
    alloy_client.upload(args.iter, root=args.outputs, tag=args.tag, dry_run=args.dry_run)


def _report(args: argparse.Namespace) -> None:
    text = report.markdown(args.iters, args.outputs)
    print(text)
    (args.outputs / "report.md").write_text(text)
    if args.plot:
        path = report.plot(args.iters, Path(args.plot), args.outputs)
        if path:
            print(f"[report] chart: {path}")


def _score(args: argparse.Namespace) -> None:
    ids = Path(args.flagged).read_text().split()
    print(json.dumps(report.score(args.iter, ids, args.outputs), indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m antioch_alloy", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--outputs", type=Path, default=OUTPUTS, help="where runs are written (default: outputs/)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def run_opts(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--iter", type=int, required=True, help="loop iteration number (1, 2, ...)")
        sp.add_argument("--backend", choices=["offline", "antioch"], default="offline")
        sp.add_argument("--grip-force-n", type=float, default=DEFAULT_KNOBS["grip_force_n"])
        sp.add_argument("--lift-accel-m-s2", type=float, default=DEFAULT_KNOBS["lift_accel_m_s2"])
        sp.add_argument("--parallel", type=int, default=4, help="antioch: concurrent cloud runs")
        sp.add_argument("--dry-run", action="store_true", help="print the antioch commands / don't upload")

    sp = sub.add_parser("run", help="run the parameter grid")
    run_opts(sp)
    sp.set_defaults(fn=_run)

    sp = sub.add_parser("upload", help="send an iteration's recordings to Alloy Storage")
    sp.add_argument("--iter", type=int, required=True)
    sp.add_argument("--tag", help="remote folder name (default iter-N); must be new each upload")
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(fn=_upload)

    sp = sub.add_parser("report", help="failure rates and the correct root cause, per iteration")
    sp.add_argument("--iters", type=int, nargs="+", required=True)
    sp.add_argument("--plot", help="also save a failure-rate chart here (needs matplotlib)")
    sp.set_defaults(fn=_report)

    sp = sub.add_parser("score", help="check the runs Alloy flagged against the runs that really failed")
    sp.add_argument("--iter", type=int, required=True)
    sp.add_argument("--flagged", required=True, help="text file of run or case ids, whitespace separated")
    sp.set_defaults(fn=_score)

    sp = sub.add_parser("loop", help="run, upload and report one iteration")
    run_opts(sp)
    sp.add_argument("--tag")

    def _loop(a: argparse.Namespace) -> None:
        _run(a)
        if a.backend == "antioch" and a.dry_run:
            return
        _upload(a)
        a.iters = [i for i in range(1, a.iter + 1) if (a.outputs / f"iter-{i}").exists()]
        a.plot = str(a.outputs / "loop.png")
        _report(a)

    sp.set_defaults(fn=_loop)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main(sys.argv[1:])
