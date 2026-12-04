"""A small, deterministic pick-and-lift model with a planted failure, for running the loop with no cloud.

It is not a physics engine. It exists so the whole pipeline (telemetry → MCAP → Alloy → fix → rerun) can be
built and tested before Antioch access, and so there is a failure whose cause we *know*: a fixed grip force
can't hold a heavy cube when friction is low, and the cube slips out during the lift.

Holding condition (two jaws, Coulomb friction): ``2 * mu * F_grip >= m * (g + a_lift)``.
When it fails the cube slides down relative to the jaws; past ``DROP_SLIP_M`` it is dropped.

The Antioch scenario in ``sim/pick_cube.py`` sets up the same experiment in Isaac Sim, with the same
parameter names, so the loop can swap backends without changes.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass

G = 9.81
DT = 1 / 60
MAX_GRIP_FORCE_N = 15.0  # the actuator's ceiling: no parameter change can grip harder than this
DROP_SLIP_M = 0.02
LIFT_HEIGHT_M = 0.10
CUBE_SIZE_M = 0.03


@dataclass
class GraspParams:
    friction: float = 0.5
    mass_kg: float = 0.2
    grip_force_n: float = 5.0
    lift_accel_m_s2: float = 1.0
    seed: int = 0


@dataclass
class GraspResult:
    held: bool
    final_height_m: float
    max_slip_m: float
    slip_onset_s: float | None
    drop_s: float | None
    grip_margin: float  # holding capacity / required force at peak lift acceleration (<1 means slip)


def simulate(p: GraspParams, log=None) -> GraspResult:
    """Run one pick. ``log`` is an optional TeeLogger-like object (``set_time``, ``record``, ``event``)."""
    rng = random.Random(p.seed)
    mu = max(0.0, p.friction * (1 + rng.gauss(0, 0.05)))  # per-run material scatter
    force_cmd = min(p.grip_force_n, MAX_GRIP_FORCE_N)
    phases = [("approach", 1.0), ("close", 0.5), ("lift", 1.0), ("hold", 2.0)]
    t = 0.0
    gripper_z = 0.0
    cube_z = 0.0
    cube_v = 0.0
    slip = 0.0
    rel_v = 0.0
    max_slip = 0.0
    slip_onset = None
    drop_t = None
    dropped = False
    width = 0.06
    lift_v = 0.0
    peak_required = p.mass_kg * (G + p.lift_accel_m_s2)
    margin = (2 * mu * force_cmd) / peak_required if peak_required > 0 else math.inf

    def emit(phase: str, force: float, contact: bool, accel: float) -> None:
        if log is None:
            return
        log.set_time(t)
        log.record("gripper", {"width_m": width, "force_n": force, "force_cmd_n": force_cmd, "contact": contact})
        log.record("object/pose", {"x": 0.25, "y": 0.0, "z": cube_z + CUBE_SIZE_M / 2})
        log.record("arm/state", {"phase": phase, "gripper_z_m": gripper_z, "lift_accel_m_s2": accel})
        log.record("slip", {"slip_m": slip, "relative_v_m_s": rel_v if contact else 0.0})

    for phase, duration in phases:
        if log is not None:
            log.set_time(t)
            log.event(f"phase/{phase}")
        steps = round(duration / DT)
        for i in range(steps):
            accel = 0.0
            force = 0.0
            contact = False
            if phase == "close":
                width = max(CUBE_SIZE_M, 0.06 - (0.06 - CUBE_SIZE_M) * (i + 1) / steps)
                contact = width <= CUBE_SIZE_M + 1e-9
                force = force_cmd * (i + 1) / steps if contact else 0.0
            elif phase in ("lift", "hold"):
                if phase == "lift":
                    # accelerate for the first half, decelerate for the second: a smooth 10 cm move
                    accel = p.lift_accel_m_s2 if i < steps / 2 else -p.lift_accel_m_s2
                lift_v += accel * DT
                gripper_z = min(LIFT_HEIGHT_M, gripper_z + lift_v * DT)
                if not dropped:
                    contact = True
                    force = force_cmd * (1 + rng.gauss(0, 0.02))
                    capacity = 2 * mu * force
                    needed = p.mass_kg * (G + accel)
                    if needed > capacity:
                        if slip_onset is None:
                            slip_onset = t
                            if log is not None:
                                log.set_time(t)
                                log.event("slip_onset", needed_n=needed, capacity_n=capacity)
                        # the cube accelerates down relative to the jaws by the force friction can't supply
                        rel_v += (needed - capacity) / p.mass_kg * DT
                        slip += rel_v * DT
                    else:
                        rel_v = 0.0  # static friction holds again
                    cube_v = lift_v - rel_v
                    max_slip = max(max_slip, slip)
                    cube_z = max(0.0, gripper_z - slip)
                    if slip > DROP_SLIP_M:
                        dropped = True
                        drop_t = t
                        if log is not None:
                            log.set_time(t)
                            log.event("object_dropped", height_m=cube_z)
                else:
                    cube_v -= G * DT
                    cube_z = max(0.0, cube_z + cube_v * DT)
                    if cube_z == 0.0:
                        cube_v = 0.0
            if i % 3 == 0:
                emit(phase, force, contact, accel)
            t += DT

    held = not dropped and cube_z > LIFT_HEIGHT_M * 0.8
    if log is not None:
        log.set_time(t)
        log.event("result", held=held, final_height_m=cube_z)
    return GraspResult(
        held=held,
        final_height_m=cube_z,
        max_slip_m=max_slip,
        slip_onset_s=slip_onset,
        drop_s=drop_t,
        grip_margin=margin,
    )


def params_dict(p: GraspParams) -> dict:
    return asdict(p)
