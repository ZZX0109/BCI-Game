#!/usr/bin/env python3
"""Create verifiable receipts for user-mediated task dispatches."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "logs" / "dispatch"
REGISTRY = ROOT / "state" / "manual_dispatches.json"
LOCK = ROOT / "state" / "manual_dispatch.lock"

class DispatchError(RuntimeError): pass

def set_root(root: str | Path) -> None:
    global ROOT, STORE, REGISTRY, LOCK
    ROOT = Path(root).resolve(); STORE = ROOT / "logs" / "dispatch"
    REGISTRY = ROOT / "state" / "manual_dispatches.json"; LOCK = ROOT / "state" / "manual_dispatch.lock"

def now() -> str: return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

@contextmanager
def exclusive_lock(timeout: float = 10.0):
    LOCK.parent.mkdir(parents=True, exist_ok=True); deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.close(fd); break
        except FileExistsError:
            if time.monotonic() >= deadline: raise DispatchError("manual dispatch lock timeout")
            time.sleep(.03)
    try: yield
    finally: LOCK.unlink(missing_ok=True)

def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True); handle.write("\n"); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass

def load_registry() -> dict[str, Any]:
    return json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.exists() else {"schema": 1, "receipts": {}}

def evidence_ref(value: str) -> dict[str, str]:
    path = Path(value).resolve()
    if not path.is_file(): raise DispatchError(f"dispatch evidence file does not exist: {path}")
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

def cmd_record(args: argparse.Namespace) -> dict[str, Any]:
    task_path = Path(args.task_file).resolve()
    if not task_path.is_file(): raise DispatchError("task file does not exist")
    task = json.loads(task_path.read_text(encoding="utf-8"))
    if task.get("id") != args.task_id or task.get("owner") != args.role: raise DispatchError("task id/owner does not match receipt")
    noncompliance_reason = getattr(args, "noncompliance_reason", None)
    receipt_id = args.receipt_id or f"dispatch-{uuid.uuid4().hex}"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", receipt_id): raise DispatchError("invalid receipt id")
    receipt = {"schema": 1, "receipt_id": receipt_id, "task_id": args.task_id, "role": args.role,
               "dispatcher": "user-proxy", "session_id": args.session_id, "new_session": args.new_session,
               "sent_at": args.sent_at or now(), "transport": args.transport,
               "status": "DISPATCHED_POLICY_NONCOMPLIANT" if noncompliance_reason else "DISPATCHED",
               "compliance": {"status": "POLICY_NONCOMPLIANT", "reason": noncompliance_reason}
                    if noncompliance_reason else {"status": "COMPLIANT"},
               "task": {"path": str(task_path), "sha256": hashlib.sha256(task_path.read_bytes()).hexdigest()},
               "evidence": evidence_ref(args.evidence_file), "registered_at": now()}
    with exclusive_lock():
        state = load_registry()
        if receipt_id in state["receipts"]: raise DispatchError("duplicate receipt id")
        state["receipts"][receipt_id] = receipt
        atomic_json(REGISTRY, state); atomic_json(STORE / f"{receipt_id}.json", receipt)
    return receipt

def cmd_status(args: argparse.Namespace) -> dict[str, Any]:
    state = load_registry(); receipt = state["receipts"].get(args.receipt_id)
    if not receipt: raise DispatchError("unknown receipt")
    valid = all(Path(receipt[key]["path"]).is_file() and hashlib.sha256(Path(receipt[key]["path"]).read_bytes()).hexdigest() == receipt[key]["sha256"] for key in ("task", "evidence"))
    registered = "REGISTERED_NONCOMPLIANT" if receipt.get("status") == "DISPATCHED_POLICY_NONCOMPLIANT" else "REGISTERED"
    return {"receipt_id": args.receipt_id, "task_id": receipt["task_id"], "status": registered if valid else "TAMPERED", "valid": valid,
            "compliance": receipt.get("compliance", {"status": "UNKNOWN"})}

def build_parser():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--root", default=str(ROOT)); sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("record"); r.add_argument("--receipt-id"); r.add_argument("--task-id", required=True); r.add_argument("--task-file", required=True)
    r.add_argument("--role", required=True, choices=("codex", "glm", "deepseek", "chrome")); r.add_argument("--session-id", required=True)
    r.add_argument("--new-session", action="store_true"); r.add_argument("--sent-at"); r.add_argument("--transport", required=True); r.add_argument("--evidence-file", required=True); r.set_defaults(func=cmd_record, noncompliance_reason=None)
    h = sub.add_parser("record-noncompliant", help="retain a historical dispatch that must not satisfy the policy gate")
    h.add_argument("--receipt-id"); h.add_argument("--task-id", required=True); h.add_argument("--task-file", required=True)
    h.add_argument("--role", required=True, choices=("codex", "glm", "deepseek", "chrome")); h.add_argument("--session-id", required=True)
    h.add_argument("--new-session", action="store_true"); h.add_argument("--sent-at"); h.add_argument("--transport", required=True); h.add_argument("--evidence-file", required=True)
    h.add_argument("--noncompliance-reason", required=True); h.set_defaults(func=cmd_record)
    s = sub.add_parser("status"); s.add_argument("--receipt-id", required=True); s.set_defaults(func=cmd_status); return p

def main(argv=None):
    args = build_parser().parse_args(argv)
    try: set_root(args.root); print(json.dumps(args.func(args), ensure_ascii=False, indent=2)); return 0
    except (DispatchError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status":"ERROR", "error":str(exc)}, ensure_ascii=False), file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())
