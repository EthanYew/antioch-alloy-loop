import json

import numpy as np
from mcap.reader import make_reader

from antioch_alloy.mcap_log import JsonlRecorder, McapRecorder, TeeLogger, jsonl_to_mcap


def read(path):
    with open(path, "rb") as fh:
        reader = make_reader(fh)
        return [(ch.topic, sch.encoding, msg.log_time, json.loads(msg.data))
                for sch, ch, msg in reader.iter_messages()]


class FakeRerun:
    def __init__(self):
        self.calls = []

    def scalar(self, path, value):
        self.calls.append(("scalar", path, value))

    def info(self, text):
        self.calls.append(("info", text))

    def image(self, path, pixels, **kw):
        self.calls.append(("image", path))


def test_tee_logger_writes_topics_with_sim_time(tmp_path):
    rerun = FakeRerun()
    log = TeeLogger(McapRecorder(tmp_path / "run.mcap"), rerun_logger=rerun)
    log.set_time(0.5)
    log.scalar("gripper/force_n", 3.0)
    log.record("object/pose", {"x": 0.1, "y": np.float64(0.2), "z": float("nan")})
    log.event("slip_onset", needed_n=2.0)
    log.image("camera/wrist", np.zeros((8, 8, 3), dtype=np.uint8))
    log.close()

    msgs = read(tmp_path / "run.mcap")
    topics = [m[0] for m in msgs]
    assert topics == ["/gripper/force_n", "/object/pose", "/events", "/camera/wrist"]
    assert all(m[1] == "jsonschema" and m[2] == 500_000_000 for m in msgs)
    assert msgs[1][3] == {"t": 0.5, "x": 0.1, "y": 0.2, "z": None}  # numpy → python, NaN → null
    assert msgs[2][3]["name"] == "slip_onset"
    assert msgs[3][3]["format"] == "jpeg" and msgs[3][3]["data"]
    # Rerun still gets everything, so the Antioch console view is unchanged
    assert ("scalar", "gripper/force_n", 3.0) in rerun.calls
    assert ("scalar", "object/pose/x", 0.1) in rerun.calls
    assert ("image", "camera/wrist") in rerun.calls


def test_jsonl_fallback_converts_to_same_mcap(tmp_path):
    rec = JsonlRecorder(tmp_path / "run.telemetry.jsonl")
    log = TeeLogger(rec)
    log.set_time(1.25)
    log.record("slip", {"slip_m": 0.004})
    log.event("object_dropped", height_m=0.01)
    log.close()
    out = jsonl_to_mcap(tmp_path / "run.telemetry.jsonl")
    assert out.name == "run.mcap"
    msgs = read(out)
    assert [(m[0], m[2]) for m in msgs] == [("/slip", 1_250_000_000), ("/events", 1_250_000_000)]
    assert msgs[0][3] == {"t": 1.25, "slip_m": 0.004}
