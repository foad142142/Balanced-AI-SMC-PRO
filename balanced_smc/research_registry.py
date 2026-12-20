"""Persistent duplicate-run guard for research and validation jobs.

Usage:
  python -m balanced_smc.research_registry preflight manifest.json
  python -m balanced_smc.research_registry finish <experiment_id> --status PASSED --result results/run.json

The registry uses SQLite transactions so concurrent workers cannot claim the same
fingerprint. It does not run tests or backtests itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB = Path("research_runs.sqlite3")
REQUIRED = (
    "strategy", "code_commit", "market", "symbol", "timeframe",
    "data_source", "dataset_id", "date_start", "date_end",
    "parameters", "costs", "protocol", "engine_version",
)


def canonical_fingerprint(manifest: dict[str, Any]) -> str:
    missing = [key for key in REQUIRED if key not in manifest]
    if missing:
        raise ValueError("manifest missing required fields: " + ", ".join(missing))
    identity = {key: manifest[key] for key in REQUIRED}
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("""
        CREATE TABLE IF NOT EXISTS research_runs (
            experiment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN
                ('RUNNING','COMPLETED','FAILED','REJECTED','NOT_EVALUABLE')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            result_path TEXT,
            failure_note TEXT,
            fix_note TEXT
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_research_fingerprint "
               "ON research_runs(fingerprint, experiment_id DESC)")
    return db


def preflight(manifest_path: Path, db_path: Path, retry_failed: bool = False,
              fix_note: str | None = None) -> int:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fingerprint = canonical_fingerprint(manifest)
    now = datetime.now(timezone.utc).isoformat()
    db = connect(db_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT * FROM research_runs WHERE fingerprint=? "
            "ORDER BY experiment_id DESC LIMIT 1", (fingerprint,)
        ).fetchone()
        if previous and previous["status"] in ("COMPLETED", "REJECTED", "NOT_EVALUABLE"):
            db.execute("COMMIT")
            print(json.dumps({"decision": "REUSE", "experiment_id": previous["experiment_id"],
                              "status": previous["status"], "fingerprint": fingerprint,
                              "result_path": previous["result_path"]}, ensure_ascii=False))
            return 0
        if previous and previous["status"] == "RUNNING":
            db.execute("COMMIT")
            print(json.dumps({"decision": "BLOCK_DUPLICATE_RUNNING",
                              "experiment_id": previous["experiment_id"],
                              "fingerprint": fingerprint}, ensure_ascii=False))
            return 3
        if previous and previous["status"] == "FAILED":
            if not retry_failed or not fix_note or not fix_note.strip():
                db.execute("COMMIT")
                print(json.dumps({"decision": "BLOCK_FAILED_RETRY",
                                  "experiment_id": previous["experiment_id"],
                                  "fingerprint": fingerprint,
                                  "required": "--retry-failed and a non-empty --fix-note"},
                                 ensure_ascii=False))
                return 4
        cur = db.execute(
            "INSERT INTO research_runs(fingerprint,manifest_json,status,created_at,updated_at,fix_note) "
            "VALUES(?,?,'RUNNING',?,?,?)",
            (fingerprint, json.dumps(manifest, sort_keys=True, ensure_ascii=False),
             now, now, fix_note)
        )
        experiment_id = cur.lastrowid
        db.execute("COMMIT")
        print(json.dumps({"decision": "RUN_NEW", "experiment_id": experiment_id,
                          "fingerprint": fingerprint}, ensure_ascii=False))
        return 0
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()


def finish(db_path: Path, experiment_id: int, status: str,
           result_path: str | None, failure_note: str | None) -> int:
    if status not in ("COMPLETED", "FAILED", "REJECTED", "NOT_EVALUABLE"):
        raise ValueError("finish status must be COMPLETED, FAILED, REJECTED, or NOT_EVALUABLE")
    now = datetime.now(timezone.utc).isoformat()
    db = connect(db_path)
    try:
        cur = db.execute(
            "UPDATE research_runs SET status=?,updated_at=?,result_path=?,failure_note=? "
            "WHERE experiment_id=? AND status='RUNNING'",
            (status, now, result_path, failure_note, experiment_id)
        )
        if cur.rowcount != 1:
            print(json.dumps({"decision": "NOT_UPDATED", "experiment_id": experiment_id,
                              "reason": "unknown ID or run is not RUNNING"}))
            return 5
        print(json.dumps({"decision": "RECORDED", "experiment_id": experiment_id,
                          "status": status}, ensure_ascii=False))
        return 0
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deduplicate research/backtest runs.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("preflight")
    check.add_argument("manifest", type=Path)
    check.add_argument("--retry-failed", action="store_true")
    check.add_argument("--fix-note")
    done = sub.add_parser("finish")
    done.add_argument("experiment_id", type=int)
    done.add_argument("--status", required=True)
    done.add_argument("--result")
    done.add_argument("--failure-note")
    args = parser.parse_args(argv)
    if args.command == "preflight":
        return preflight(args.manifest, args.db, args.retry_failed, args.fix_note)
    return finish(args.db, args.experiment_id, args.status, args.result, args.failure_note)


if __name__ == "__main__":
    sys.exit(main())
