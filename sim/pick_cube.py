"""Antioch scenario: an SO-101 grips a cube and lifts it, across a grid of friction and mass.

DRAFT, NOT YET RUN ON ANTIOCH. Every Isaac call below exists in Isaac Sim 6.0.1's type stubs (shipped with
antioch-sim 0.5.748), and the scenario API matches Antioch's starters, but the scene has never stepped in
the cloud. The things to tune on the first run are listed in docs/challenge-day.md ("First cloud run").

Why a pedestal: placing the cube needs no inverse kinematics. The arm moves to a fixed "ready" pose, we read
where its jaws ended up, and put the cube on a small fixed pedestal exactly between them. Close, lift, hold.
Whether the cube stays in the jaws depends on friction, mass, grip effort and lift speed, which is the
failure the loop is built to find and fix.

Same parameter names as the offline model (antioch_alloy/grasp_model.py), so the loop swaps backends freely.
"""

from __future__ import annotations

import json
from pathlib import Path

import antioch

from antioch_alloy.sweep import FRICTIONS, MASSES_KG

SO101_JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
CUBE_SIZE_M = 0.03
PHYSICS_DT = 1 / 120
DROP_SLIP_M = 0.02


def _dof_indices(dof_names: list[str]) -> list[int]:
    """Our joint order → the asset's DOF order (matched by name; USD order is not guaranteed)."""
    out = []
    for joint in SO101_JOINTS:
        hits = [i for i, n in enumerate(dof_names) if joint in n.lower()]
        if len(hits) != 1:
            raise ValueError(f"joint {joint!r}: expected one match in {dof_names}, got {hits}")
        out.append(hits[0])
    return out


@antioch.scenario(
    tags=["pick", "loop"],
    capture=False,
    cases=[antioch.case(grid={"friction": FRICTIONS, "mass_kg": MASSES_KG}, id="mu{friction}-m{mass_kg}")],
    config=antioch.SimulationConfig(physics_dt=PHYSICS_DT, render_dt=1 / 30),
)
def pick_cube(
    run: antioch.ScenarioRun,
    friction: float = antioch.param(0.5, ge=0.0, le=2.0, description="Cube static & dynamic friction"),
    mass_kg: float = antioch.param(0.2, ge=0.001, le=2.0, description="Cube mass"),
    grip_force_n: float = antioch.param(5.0, ge=0.001, le=50.0, description="Gripper squeeze (converted to torque)"),
    lift_accel_m_s2: float = antioch.param(1.0, ge=0.001, le=20.0, description="Lift acceleration, sets lift speed"),
    loop_iter: int = antioch.param(1, ge=0, description="Learning-loop iteration (becomes Alloy's release)"),
    # --- calibration: tune these on the first cloud run (see docs/challenge-day.md) ---
    ready_pose_rad: str = antioch.param("0,-0.6,0.9,0.9,0", description="5 arm joints; gripper set separately"),
    lift_joint: str = antioch.param("shoulder_lift", description="Joint that raises the jaws"),
    lift_delta_rad: float = antioch.param(-0.35, description="Lift joint change for a ~10 cm rise (sign!)"),
    jaw_lever_m: float = antioch.param(0.04, ge=0.001, description="Gripper axis → jaw contact, for N → N·m"),
    robot_asset: str = "robots/so101-follower",
    robot_version: str = "v2",
) -> None:
    import numpy as np
    from isaacsim.core.api.materials import PhysicsMaterial
    from isaacsim.core.api.objects import DynamicCuboid, FixedCuboid
    from isaacsim.core.experimental.prims import Articulation, XformPrim
    from isaacsim.core.utils.viewports import set_camera_view
    from pxr import Usd, UsdLux, UsdPhysics

    from antioch_alloy.mcap_log import TeeLogger, open_recorder
    from antioch_alloy.sidecar import write_sidecar

    run_id = run.scenario_run_id
    out = Path("outputs") / run_id
    log = TeeLogger(open_recorder(out), rerun_logger=antioch.Logger("pick"))
    params = {"friction": friction, "mass_kg": mass_kg, "grip_force_n": grip_force_n,
              "lift_accel_m_s2": lift_accel_m_s2, "loop_iter": loop_iter}

    # --- scene ---
    world = antioch.world()
    stage = antioch.stage()
    world.scene.add_ground_plane()
    UsdLux.DomeLight.Define(stage, "/World/Light").CreateIntensityAttr(900)
    antioch.load_asset(robot_asset, prim_path="/World/so101", version=robot_version)
    world.reset()
    roots = [str(p.GetPath()) for p in Usd.PrimRange(stage.GetPrimAtPath("/World/so101"))
             if p.HasAPI(UsdPhysics.ArticulationRootAPI)]
    if len(roots) != 1:
        raise ValueError(f"expected one articulation root, found {roots}")
    robot = Articulation(roots[0])
    idx = _dof_indices(list(robot.dof_names))
    lower, upper = (a.numpy()[0, idx] for a in robot.get_dof_limits())
    g = SO101_JOINTS.index("gripper")
    lj = SO101_JOINTS.index(lift_joint)

    ready = np.array([float(x) for x in ready_pose_rad.split(",")[:5]] + [upper[g]])  # gripper fully open
    robot.set_dof_positions([ready], dof_indices=idx)
    robot.set_dof_position_targets([ready], dof_indices=idx)
    for _ in range(int(1.0 / PHYSICS_DT)):
        world.step(render=False)

    # Where did the jaws end up? Midpoint of the fixed jaw (gripper link) and the moving jaw.
    links = {p.GetName().lower(): str(p.GetPath()) for p in Usd.PrimRange(stage.GetPrimAtPath("/World/so101"))}
    jaw_paths = [links[n] for n in links if "jaw" in n] + [links[n] for n in links if n.startswith("gripper")]
    if len(jaw_paths) < 2:
        raise ValueError(f"couldn't find both jaws among links: {sorted(links)}")
    jaws = XformPrim(jaw_paths[:2])

    def jaw_mid() -> np.ndarray:
        return jaws.get_world_poses()[0].numpy().mean(axis=0)

    mid = jaw_mid()
    material = PhysicsMaterial("/World/CubeMaterial", static_friction=friction, dynamic_friction=friction)
    pedestal_h = max(0.005, float(mid[2]) - CUBE_SIZE_M / 2)
    world.scene.add(FixedCuboid("/World/Pedestal", name="pedestal", size=1.0,
                                position=np.array([mid[0], mid[1], pedestal_h / 2]),
                                scale=np.array([0.02, 0.02, pedestal_h])))
    cube = world.scene.add(DynamicCuboid("/World/Cube", name="cube", size=CUBE_SIZE_M, mass=mass_kg,
                                         position=np.array([mid[0], mid[1], pedestal_h + CUBE_SIZE_M / 2]),
                                         physics_material=material, color=np.array([0.9, 0.4, 0.1])))
    set_camera_view(eye=[mid[0] + 0.35, mid[1] - 0.35, mid[2] + 0.25], target=mid.tolist())

    # Grip "force" → max effort on the gripper's revolute drive (N·m) via the jaw lever arm.
    efforts = robot.get_dof_max_efforts().numpy()[0, idx]
    efforts[g] = grip_force_n * jaw_lever_m
    robot.set_dof_max_efforts([efforts], dof_indices=idx)

    t = 0.0
    step = 0
    slip_onset = None
    dropped_at = None
    offset0 = None
    target = ready.copy()

    def tick(phase: str, accel: float = 0.0) -> None:
        nonlocal t, step, slip_onset, dropped_at, offset0
        run.raise_if_cancelled()
        robot.set_dof_position_targets([target], dof_indices=idx)
        world.step(render=step % 4 == 0)
        t += PHYSICS_DT
        step += 1
        if step % 4:
            return
        log.set_time(t)
        q = robot.get_dof_positions().numpy()[0, idx]
        cube_p = cube.get_world_pose()[0]
        m = jaw_mid()
        offset = float(m[2] - cube_p[2])
        if phase in ("lift", "hold") and offset0 is None:
            offset0 = offset
        slip = 0.0 if offset0 is None else max(0.0, offset - offset0)
        log.record("joint_states", {"name": SO101_JOINTS, "position_rad": q.tolist(), "target_rad": target.tolist()})
        log.record("gripper", {"position_rad": float(q[g]), "max_effort_nm": float(efforts[g]),
                               "force_cmd_n": grip_force_n})
        log.record("object/pose", {"x": float(cube_p[0]), "y": float(cube_p[1]), "z": float(cube_p[2])})
        log.record("arm/state", {"phase": phase, "gripper_z_m": float(m[2]), "lift_accel_m_s2": accel})
        log.record("slip", {"slip_m": slip})
        if slip > 0.005 and slip_onset is None:
            slip_onset = t
            log.event("slip_onset", slip_m=slip)
        if slip > DROP_SLIP_M and dropped_at is None:
            dropped_at = t
            log.event("object_dropped", height_m=float(cube_p[2]))
        if step % 60 == 0:
            frame = antioch.capture_viewport()
            if frame is not None and np.asarray(frame).ndim == 3:
                log.image("camera/overview", np.asarray(frame)[..., :3], max_width=480)

    log.event("phase/close")
    target[g] = lower[g]  # squeeze: the drive presses until max effort, set from grip_force_n
    for _ in range(int(0.6 / PHYSICS_DT)):
        tick("close")
    q_closed = robot.get_dof_positions().numpy()[0, idx]
    grasp_ok = q_closed[g] > lower[g] + 0.02  # jaws stopped on the cube rather than closing on air

    log.event("phase/lift")
    # Lift time from a 10 cm accel/decel move: T = 2*sqrt(h / a). Joint ramps along a smoothstep.
    lift_t = 2 * (0.10 / lift_accel_m_s2) ** 0.5
    n = max(1, int(lift_t / PHYSICS_DT))
    for i in range(n):
        s = (i + 1) / n
        target[lj] = ready[lj] + lift_delta_rad * (3 * s * s - 2 * s * s * s)
        tick("lift", accel=lift_accel_m_s2 if s < 0.5 else -lift_accel_m_s2)
    log.event("phase/hold")
    for _ in range(int(2.0 / PHYSICS_DT)):
        tick("hold")

    cube_z = float(cube.get_world_pose()[0][2])
    lifted = cube_z > pedestal_h + CUBE_SIZE_M / 2 + 0.05
    held = grasp_ok and dropped_at is None and lifted
    log.set_time(t)
    log.event("result", held=held, final_height_m=cube_z)
    log.close()

    outcome = "passed" if held else "failed"
    write_sidecar(out, run_id=run_id, scenario="pick_cube", params=params, outcome=outcome,
                  loop_iter=loop_iter, backend="antioch-isaac-sim")
    case = f"mu{friction:.1f}-m{mass_kg:.2f}"
    result = {"run_id": run_id, "case": case, "loop_iter": loop_iter, "outcome": outcome, "params": params,
              "held": held, "final_height_m": cube_z, "slip_onset_s": slip_onset, "grasp_ok": grasp_ok,
              "grip_margin": None}
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    run.add_results({k: v for k, v in result.items() if k != "params"})
    for f in sorted(out.iterdir()):
        run.add_artifact(f, name=f.name)

    run.check("jaws closed on the cube", grasp_ok, detail=f"gripper stopped at {q_closed[g]:.3f} rad")
    run.check("cube lifted", lifted, detail=f"cube at {cube_z:.3f} m")
    run.check("cube held without slipping", dropped_at is None,
              detail="no slip" if slip_onset is None else f"slip began at {slip_onset:.2f} s")
