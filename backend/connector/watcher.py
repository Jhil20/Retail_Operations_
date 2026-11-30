"""Folder watcher for hub outbox. Non-destructive, idempotent reader."""

import os
import time
from pathlib import Path
from typing import Dict, Any, List

from backend.config import OUTBOX_PATH, DB_PATH
from backend.db.database import get_db
from backend.connector.validator import ReferenceCache
from backend.connector.ingestor import ingest_file

def get_file_sort_key(path: Path):
    """
    Sorts files so master/pricelists come first, then chronological order.
    Format: PRICELIST (0), TLOG (1), SHIFT (2), EOD (3), others (4).
    """
    name = path.name
    prefix = name.split("_")[0]
    priority_map = {"PRICELIST": 0, "TLOG": 1, "SHIFT": 2, "EOD": 3, "ACK": 4, "REJ": 4}
    prio = priority_map.get(prefix, 5)
    # Use file modification time or name
    mtime = path.stat().st_mtime
    return (prio, mtime, name)

def scan_outbox(outbox_dir: Path = OUTBOX_PATH, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """
    Scans the outbox folder and ingests all pending files safely without moving or modifying them.
    Returns summary stats of the run.
    """
    if not outbox_dir.exists():
        return {"error": f"Outbox directory '{outbox_dir}' does not exist", "processed": 0}

    files = [f for f in outbox_dir.iterdir() if f.is_file() and not f.name.endswith(".tmp")]
    files.sort(key=get_file_sort_key)

    stats = {
        "total_files": len(files),
        "accepted": 0,
        "duplicates_skipped": 0,
        "partially_accepted": 0,
        "quarantined": 0,
        "errors": []
    }

    with get_db(db_path) as conn:
        cache = ReferenceCache(conn)
        for f in files:
            try:
                res = ingest_file(conn, f, cache)
                status = res.get("status")
                if status == "ACCEPTED":
                    stats["accepted"] += 1
                elif status == "DUPLICATE_SKIPPED":
                    stats["duplicates_skipped"] += 1
                elif status == "PARTIALLY_ACCEPTED":
                    stats["partially_accepted"] += 1
                elif status == "QUARANTINED":
                    stats["quarantined"] += 1
            except Exception as e:
                stats["errors"].append({"file": f.name, "error": str(e)})

    return stats

if __name__ == "__main__":
    print(f"Scanning outbox at {OUTBOX_PATH}...")
    summary = scan_outbox()
    print("Scan complete:", summary)
