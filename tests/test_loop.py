"""End to end with the offline backend: run → stage for Alloy → report → score, no accounts needed."""

import json

from antioch_alloy import alloy_client, report
from antioch_alloy.__main__ import main
from antioch_alloy.antioch_runner import run_command
from antioch_alloy.grasp_model import GraspParams, simulate


def test_planted_failure_is_low_friction_heavy_cube():
    weak = GraspParams(friction=0.1, mass_kg=0.5, grip_force_n=5.0)
    assert not simulate(weak).held
    assert simulate(GraspParams(friction=0.9, mass_kg=0.05, grip_force_n=5.0)).held
    # the fix: more grip force holds a case that failed
    assert simulate(GraspParams(friction=0.2, mass_kg=0.2, grip_force_n=15.0)).held
    # but not past the actuator ceiling: a different fix is needed there
    assert not simulate(GraspParams(friction=0.1, mass_kg=0.5, grip_force_n=100.0)).held


def test_two_iterations_end_to_end(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ALLOY_API_KEY", raising=False)
    out = tmp_path / "outputs"
    main(["--outputs", str(out), "loop", "--iter", "1"])
    main(["--outputs", str(out), "loop", "--iter", "2", "--grip-force-n", "15"])

    s1, s2 = report.summarize(1, out), report.summarize(2, out)
    assert s1["runs"] == s2["runs"] == 18
    assert s2["failed"] < s1["failed"]
    assert all(r["params"]["friction"] <= 0.5 for r in s1["rows"] if r["outcome"] == "failed")

    # staged for Alloy: only .mcap and .json, one folder per run, sidecar next to each recording
    staged = out / "upload" / "iter-1"
    assert {p.suffix for p in staged.rglob("*") if p.is_file()} == {".mcap", ".json"}
    for mcap in staged.rglob("*.mcap"):
        meta = json.loads((mcap.parent / "metadata.json").read_text())
        assert meta["release"] == "loop-iter-1" and meta["outcome"] in ("passed", "failed")
    assert "not uploading" in capsys.readouterr().out
    assert (out / "report.md").exists()

    # scoring Alloy's answer: Antioch-style case ids and run ids both resolve
    failed = [r for r in s1["rows"] if r["outcome"] == "failed"]
    flagged = [failed[0]["run_id"], "mu0.1-m0.5", "mu0.9-m0.05"]  # last one is a false alarm
    sc = report.score(1, flagged, out)
    assert sc["correct"] == 2 and sc["false_alarms"] and sc["recall"] < 1


def test_stage_refuses_folder_without_recordings(tmp_path):
    (tmp_path / "iter-3").mkdir()
    try:
        alloy_client.stage(3, tmp_path)
    except SystemExit as e:
        assert "no .mcap" in str(e)
    else:
        raise AssertionError("expected SystemExit")


def test_antioch_command_carries_iteration_and_fix():
    cmd = run_command(2, {"grip_force_n": 15.0, "lift_accel_m_s2": 1.0}, "aal-i2-abc", parallel=4)
    joined = " ".join(cmd)
    assert "scenario run pick_cube --all-cases" in joined
    assert "--set loop_iter=2" in joined and "--set grip_force_n=15.0" in joined
    assert "--invocation-id aal-i2-abc" in joined
