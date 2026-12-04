"""Push run folders into Alloy Storage, and query them back.

Uses the ``alloy-sdk`` package (``from alloy import storage, sql``), which reads ``ALLOY_API_KEY`` and
``ALLOY_DATA_URL`` from the environment. The key is made in Alloy under Storage → Data → API keys.

Without a key, ``upload`` stages the exact folder it would send and prints how to drag it into Alloy's web
upload instead, so the rest of the loop still works.

Upload rules from the SDK (0.1.5): only ``.mcap`` and ``.json/.yml/.yaml`` files are allowed (one stray file
fails the whole upload), and ``overwrite=False`` is the only mode, so each iteration gets its own path.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from antioch_alloy.sweep import OUTPUTS, iter_dir

ALLOWED = {".mcap", ".json", ".yml", ".yaml"}
REMOTE_ROOT = "antioch-alloy-loop"


def stage(loop_iter: int, root: Path = OUTPUTS) -> Path:
    """Copy only Alloy-acceptable files (keeping run folders) into ``outputs/upload/iter-N``."""
    src = iter_dir(loop_iter, root)
    for jl in src.rglob("*.telemetry.jsonl"):  # recorded without the mcap package: convert now
        if not jl.with_name(jl.name.replace(".telemetry.jsonl", ".mcap")).exists():
            from antioch_alloy.mcap_log import jsonl_to_mcap

            jsonl_to_mcap(jl)
    dst = root / "upload" / f"iter-{loop_iter}"
    if dst.exists():
        shutil.rmtree(dst)
    n_mcap = 0
    for f in sorted(src.rglob("*")):
        if f.is_file() and f.suffix.lower() in ALLOWED:
            target = dst / f.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            n_mcap += f.suffix.lower() == ".mcap"
    if n_mcap == 0:
        raise SystemExit(f"no .mcap files under {src}: did the run write its recordings?")
    return dst


def have_credentials() -> bool:
    return bool(os.environ.get("ALLOY_API_KEY") and os.environ.get("ALLOY_DATA_URL"))


def upload(loop_iter: int, *, root: Path = OUTPUTS, tag: str | None = None, dry_run: bool = False) -> str:
    folder = stage(loop_iter, root)
    remote = f"{REMOTE_ROOT}/{tag or folder.name}"
    files = sum(1 for _ in folder.rglob("*.mcap"))
    if dry_run or not have_credentials():
        why = "--dry-run" if dry_run else "ALLOY_API_KEY / ALLOY_DATA_URL not set"
        print(f"[alloy] not uploading ({why}). Staged {files} recordings in {folder}/")
        print("[alloy] to upload by hand: Alloy → Storage → Upload, and drop that folder in.")
        return str(folder)
    from alloy import storage  # imported late: optional dependency

    with storage.connect() as store:
        result = store.upload_folder(str(folder), path=remote, overwrite=False)
    prefix = getattr(result, "prefix", remote)
    print(f"[alloy] uploaded {files} recordings ({result.total_bytes / 1e6:.1f} MB) to {prefix}")
    print("[alloy] wait for 'Ingested' in Storage before SQL; Replay works as soon as files land.")
    return prefix


def sql(query: str) -> list:
    """Run read-only SQL on Alloy's lake. Table names depend on the MCAP topics: start with ``discover()``."""
    from alloy import sql as alloy_sql

    with alloy_sql.connect() as db:
        return list(db.fetch(query))


DISCOVER = """
SELECT key, count(*) AS entries
FROM alloy.mesh.file_meta
WHERE key LIKE '%antioch-alloy-loop%'
GROUP BY key ORDER BY key LIMIT 50
"""


def discover() -> list:
    """Which of our files Alloy has indexed. Use `list_mesh_tables` over MCP to see per-topic tables."""
    return sql(DISCOVER)
