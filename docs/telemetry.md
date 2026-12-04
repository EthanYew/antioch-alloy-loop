# Telemetry: what each recording contains

Every run writes `run.mcap` with JSON messages (schema encoding `jsonschema`). Log time = simulation time.
Each message also has a `t` field (seconds), so SQL can use it directly. Both backends (offline model and
the Isaac scenario) write the same topics, so an Alloy Scenario written against one applies to the other.

| Topic | Fields | Rate |
|---|---|---|
| `/events` | `name` (see below), plus event-specific fields | when they happen |
| `/gripper` | offline: `width_m, force_n, force_cmd_n, contact`; Isaac: `position_rad, max_effort_nm, force_cmd_n` | 20–30 Hz |
| `/object/pose` | `x, y, z` (m, world) | 20–30 Hz |
| `/arm/state` | `phase` (approach/close/lift/hold), `gripper_z_m`, `lift_accel_m_s2` | 20–30 Hz |
| `/slip` | `slip_m` (cube's drop relative to the jaws since the lift began), offline also `relative_v_m_s` | 20–30 Hz |
| `/joint_states` | Isaac only: `name[]`, `position_rad[]`, `target_rad[]` | 30 Hz |
| `/camera/overview` | Isaac only: `foxglove.CompressedImage` JPEG | 2 Hz |

Events: `phase/approach`, `phase/close`, `phase/lift`, `phase/hold`, `slip_onset` (offline: `needed_n`,
`capacity_n`; Isaac: `slip_m`), `object_dropped` (`height_m`), `result` (`held`, `final_height_m`).

## Suggested Alloy Scenario (plain English, paste into Alloy)

> Flag any run where an `object_dropped` event occurs on `/events` after `phase/lift`, or where `/slip`
> `slip_m` exceeds 0.02 m while `/arm/state` phase is lift or hold. Report the run's friction and mass from
> its metadata.

## Sidecar (`metadata.json`, one per run folder)

`robot`, `location`, `release` (= `loop-iter-N`), `mission`, `source`, `scenario`, `run_id`, `loop_iter`,
`outcome`, `params{friction, mass_kg, grip_force_n, lift_accel_m_s2, loop_iter, ...}`, `created_utc`.
