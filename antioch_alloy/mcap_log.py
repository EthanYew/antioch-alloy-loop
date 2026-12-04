"""Write robot telemetry to MCAP, the log format Alloy ingests.

Antioch records telemetry as Rerun ``.rrd`` files; Alloy reads MCAP. ``TeeLogger`` is a drop-in for
``antioch.Logger`` (same ``scalar`` / ``value`` / ``image`` calls) that also writes every call to an MCAP
file, so a scenario keeps its Antioch console view and produces an Alloy-ready recording in one pass.

Outside Antioch (offline runs, tests) ``TeeLogger`` works with no Rerun logger at all.
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any, Self

try:
    from mcap.writer import Writer
except ImportError:  # pragma: no cover - JsonlRecorder still works
    Writer = None

# Foxglove's well-known image schema: Alloy's replay and Foxglove both render it.
COMPRESSED_IMAGE_SCHEMA = {
    "type": "object",
    "title": "foxglove.CompressedImage",
    "properties": {
        "timestamp": {
            "type": "object",
            "properties": {"sec": {"type": "integer"}, "nsec": {"type": "integer"}},
        },
        "frame_id": {"type": "string"},
        "data": {"type": "string", "contentEncoding": "base64"},
        "format": {"type": "string"},
    },
}


def _schema_for(sample: dict[str, Any], title: str) -> dict[str, Any]:
    """A JSON schema inferred from the first message on a topic (numbers, strings, bools, lists)."""

    def kind(v: Any) -> dict[str, Any]:
        if isinstance(v, bool):
            return {"type": "boolean"}
        if isinstance(v, int | float):
            return {"type": "number"}
        if isinstance(v, str):
            return {"type": "string"}
        if isinstance(v, list | tuple):
            return {"type": "array", "items": kind(v[0]) if v else {}}
        if isinstance(v, dict):
            return {"type": "object", "properties": {k: kind(x) for k, x in v.items()}}
        return {}

    return {"type": "object", "title": title, "properties": {k: kind(v) for k, v in sample.items()}}


def _clean(v: Any) -> Any:
    """JSON-safe values: numpy scalars/arrays to Python, non-finite floats to None."""
    if hasattr(v, "tolist"):
        v = v.tolist()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_clean(x) for x in v]
    return v


class McapRecorder:
    """One MCAP file; one JSON channel per topic, created on first use.

    Timestamps are simulation time in seconds (``t``), stored as nanoseconds. Every message also carries
    ``t`` in its body so SQL over Alloy's tables can use it without decoding log times.
    """

    def __init__(self, path: str | Path, *, profile: str = "", library: str = "antioch-alloy-loop"):
        if Writer is None:
            raise ImportError("the mcap package is not installed")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("wb")
        self._writer = Writer(self._fh)
        self._writer.start(profile=profile, library=library)
        self._channels: dict[str, int] = {}
        self._seq: dict[str, int] = {}
        self.t = 0.0
        self.closed = False

    def set_time(self, t: float) -> None:
        self.t = float(t)

    def _channel(self, topic: str, schema: dict[str, Any]) -> int:
        if topic not in self._channels:
            schema_id = self._writer.register_schema(
                name=schema.get("title", topic), encoding="jsonschema", data=json.dumps(schema).encode()
            )
            self._channels[topic] = self._writer.register_channel(
                topic=topic, message_encoding="json", schema_id=schema_id
            )
            self._seq[topic] = 0
        return self._channels[topic]

    def write(self, topic: str, message: dict[str, Any], *, t: float | None = None) -> None:
        t = self.t if t is None else float(t)
        body = {"t": t, **_clean(message)}
        channel = self._channel(topic, _schema_for(body, topic.strip("/").replace("/", ".") or "root"))
        ns = round(t * 1e9)
        self._writer.add_message(
            channel_id=channel,
            log_time=ns,
            publish_time=ns,
            sequence=self._seq[topic],
            data=json.dumps(body, separators=(",", ":")).encode(),
        )
        self._seq[topic] += 1

    def write_jpeg(self, topic: str, jpeg: bytes, *, frame_id: str = "camera", t: float | None = None) -> None:
        import base64

        t = self.t if t is None else float(t)
        sec = int(t)
        body = {
            "timestamp": {"sec": sec, "nsec": round((t - sec) * 1e9)},
            "frame_id": frame_id,
            "data": base64.b64encode(jpeg).decode(),
            "format": "jpeg",
        }
        channel = self._channel(topic, COMPRESSED_IMAGE_SCHEMA)
        ns = round(t * 1e9)
        self._writer.add_message(
            channel_id=channel, log_time=ns, publish_time=ns, sequence=self._seq[topic],
            data=json.dumps(body).encode(),
        )
        self._seq[topic] += 1

    def close(self) -> Path:
        if not self.closed:
            self._writer.finish()
            self._fh.close()
            self.closed = True
        return self.path

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class JsonlRecorder:
    """Same interface as ``McapRecorder``, no dependencies: one JSON object per line.

    For environments where ``mcap`` can't be installed (e.g. a simulator image you can't add packages to).
    ``jsonl_to_mcap`` turns the file into MCAP afterwards; the loop does that before uploading.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("w")
        self.t = 0.0
        self.closed = False

    def set_time(self, t: float) -> None:
        self.t = float(t)

    def write(self, topic: str, message: dict[str, Any], *, t: float | None = None) -> None:
        t = self.t if t is None else float(t)
        self._fh.write(json.dumps({"topic": topic, "t": t, "msg": {"t": t, **_clean(message)}}) + "\n")

    def write_jpeg(self, topic: str, jpeg: bytes, *, frame_id: str = "camera", t: float | None = None) -> None:
        import base64

        t = self.t if t is None else float(t)
        self._fh.write(json.dumps({"topic": topic, "t": t, "jpeg": base64.b64encode(jpeg).decode(),
                                   "frame_id": frame_id}) + "\n")

    def close(self) -> Path:
        if not self.closed:
            self._fh.close()
            self.closed = True
        return self.path

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def open_recorder(folder: str | Path, stem: str = "run") -> McapRecorder | JsonlRecorder:
    """MCAP if the ``mcap`` package is importable here, else JSON lines (convert later)."""
    folder = Path(folder)
    try:
        return McapRecorder(folder / f"{stem}.mcap")
    except ImportError:  # pragma: no cover - only without the mcap package
        return JsonlRecorder(folder / f"{stem}.telemetry.jsonl")


def jsonl_to_mcap(src: str | Path, dst: str | Path | None = None) -> Path:
    """Convert a ``JsonlRecorder`` file to MCAP (topics, schemas and times preserved)."""
    import base64

    src = Path(src)
    dst = Path(dst) if dst else src.with_name(src.name.replace(".telemetry.jsonl", ".mcap"))
    with McapRecorder(dst) as rec, src.open() as fh:
        for line in fh:
            row = json.loads(line)
            if "jpeg" in row:
                rec.write_jpeg(row["topic"], base64.b64decode(row["jpeg"]), frame_id=row["frame_id"], t=row["t"])
            else:
                msg = dict(row["msg"])
                msg.pop("t", None)
                rec.write(row["topic"], msg, t=row["t"])
    return dst


def encode_jpeg(pixels: Any, quality: int = 70) -> bytes:
    """HxWx3 uint8 array to JPEG bytes (needs Pillow, present in Antioch's engine image)."""
    import numpy as np
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(np.asarray(pixels)[..., :3].astype("uint8")).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


class TeeLogger:
    """``antioch.Logger``-compatible logger that also records to MCAP.

    ``scalar("gripper/force_n", 3.2)`` becomes a message ``{"t": .., "value": 3.2}`` on topic
    ``/gripper/force_n``. Prefer ``record(topic, dict)`` for structured rows (one message per step with
    several fields), which is what makes SQL in Alloy pleasant: one table per topic, one column per field.
    """

    def __init__(self, recorder: McapRecorder | JsonlRecorder, rerun_logger: Any | None = None, prefix: str = ""):
        self.mcap = recorder
        self.rerun = rerun_logger
        self.prefix = prefix.strip("/")

    def _topic(self, path: str) -> str:
        return "/" + "/".join(p for p in (self.prefix, path.strip("/")) if p)

    def set_time(self, t: float) -> None:
        self.mcap.set_time(t)

    def scalar(self, path: str, value: float) -> None:
        if self.rerun is not None:
            self.rerun.scalar(path, value)
        self.mcap.write(self._topic(path), {"value": float(value)})

    def record(self, path: str, row: dict[str, Any]) -> None:
        """Structured row to MCAP; each numeric field is mirrored to Rerun as a scalar."""
        if self.rerun is not None:
            for k, v in row.items():
                if isinstance(v, int | float) and not isinstance(v, bool):
                    self.rerun.scalar(f"{path}/{k}", float(v))
        self.mcap.write(self._topic(path), row)

    def event(self, name: str, **fields: Any) -> None:
        """A discrete event (phase change, failure). Alloy Scenarios key off these well."""
        if self.rerun is not None and hasattr(self.rerun, "info"):
            self.rerun.info(f"{name} {fields}" if fields else name)
        self.mcap.write(self._topic("events"), {"name": name, **fields})

    def value(self, path: str, obj: Any) -> None:
        """Rerun archetypes go to Rerun only; plain dicts are also recorded."""
        if self.rerun is not None:
            self.rerun.value(path, obj)
        if isinstance(obj, dict):
            self.mcap.write(self._topic(path), obj)

    def image(self, path: str, pixels: Any, *, max_width: int = 960, jpeg_quality: int = 65) -> None:
        if self.rerun is not None:
            self.rerun.image(path, pixels, max_width=max_width, jpeg_quality=jpeg_quality)
        self.mcap.write_jpeg(self._topic(path), encode_jpeg(pixels, jpeg_quality), frame_id=path)

    def close(self) -> Path:
        return self.mcap.close()
