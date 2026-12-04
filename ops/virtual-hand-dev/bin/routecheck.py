#!/usr/bin/env python3
"""Record and strictly verify observed model routes; never substitute routes."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "models.json"
STATE = ROOT / "state" / "model_routes.json"
LOG = ROOT / "logs" / "model" / "route_checks.jsonl"
LOCK = ROOT / "state" / "routecheck.lock"
SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9_-]{10,}|api[_-]?key\s*[:=]\s*\S+)", re.I)
FINAL_STATUSES = {"SUCCEEDED", "FAILED", "BLOCKED", "CANCELLED"}


def set_root(root: str | Path) -> None:
    global ROOT, CONFIG, STATE, LOG, LOCK
    ROOT = Path(root).resolve()
    CONFIG = ROOT / "config" / "models.json"
    STATE = ROOT / "state" / "model_routes.json"
    LOG = ROOT / "logs" / "model" / "route_checks.jsonl"
    LOCK = ROOT / "state" / "routecheck.lock"


@contextmanager
def exclusive_lock(timeout: float = 10.0, stale_seconds: float = 120.0):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, json.dumps({"pid": os.getpid(), "created_at": now()}).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - LOCK.stat().st_mtime > stale_seconds:
                    LOCK.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise RouteError("routecheck lock timeout")
            time.sleep(0.03)
    try:
        yield
    finally:
        LOCK.unlink(missing_ok=True)


class RouteError(RuntimeError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def load_state() -> dict[str, Any]:
    if not STATE.exists():
        return {"schema": 2, "observations": {}, "session_claims": {}}
    return json.loads(STATE.read_text(encoding="utf-8"))


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def result_for(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[str, list[str]]:
    mismatches = []
    for field in ("provider", "model", "reasoning"):
        if expected.get(field) is not None and expected.get(field) != actual.get(field):
            mismatches.append(f"{field}: expected={expected.get(field)!r}, actual={actual.get(field)!r}")
    return ("MATCH" if not mismatches else "MISMATCH", mismatches)


def parse_time(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise RouteError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise RouteError(f"{field} must include a timezone")
    return parsed


def load_session_evidence(path_value: str) -> tuple[dict[str, Any], dict[str, str]]:
    path = Path(path_value).resolve()
    if not path.is_file():
        raise RouteError(f"session evidence file does not exist: {path}")
    raw = path.read_bytes()
    try:
        evidence = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RouteError("session evidence must be UTF-8 JSON") from exc
    required = {"provider", "model", "effort", "session_id", "task_id", "started_at", "ended_at", "status"}
    missing = sorted(required - evidence.keys())
    if missing:
        raise RouteError(f"session evidence missing fields: {', '.join(missing)}")
    if not all(isinstance(evidence[key], str) and evidence[key].strip() for key in required - {"effort"}):
        raise RouteError("session evidence string fields must be non-empty")
    started = parse_time(evidence["started_at"], "started_at")
    ended = parse_time(evidence["ended_at"], "ended_at")
    if ended < started:
        raise RouteError("ended_at precedes started_at")
    evidence["status"] = evidence["status"].upper()
    if evidence["status"] not in FINAL_STATUSES:
        raise RouteError(f"status must be one of {sorted(FINAL_STATUSES)}")
    if evidence["status"] != "SUCCEEDED" and not evidence.get("failure"):
        raise RouteError("non-success session evidence requires failure details")
    return evidence, {"path": str(path), "sha256": __import__("hashlib").sha256(raw).hexdigest()}


def evidence_is_current(reference: Any) -> bool:
    if not isinstance(reference, dict) or not reference.get("path") or not reference.get("sha256"):
        return False
    path = Path(reference["path"])
    return path.is_file() and __import__("hashlib").sha256(path.read_bytes()).hexdigest() == reference["sha256"]


def cmd_record(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    if args.role not in config["routes"]:
        raise RouteError(f"unknown role: {args.role}")
    evidence, evidence_ref = load_session_evidence(args.evidence_file)
    if evidence.get("role") not in (None, args.role):
        raise RouteError("session evidence role does not match requested role")
    actual = {"provider": evidence["provider"], "model": evidence["model"], "reasoning": evidence.get("effort")}
    status, mismatches = result_for(config["routes"][args.role], actual)
    if evidence["status"] != "SUCCEEDED":
        status = "BLOCKED_SESSION_FAILURE"
    observation = {
        "role": args.role,
        "actual": actual,
        "expected": config["routes"][args.role],
        "status": status,
        "mismatches": mismatches,
        "observed_at": args.observed_at or now(),
        "session": {key: evidence.get(key) for key in ("session_id", "task_id", "started_at", "ended_at", "status", "failure")},
        "evidence": evidence_ref,
        "substitution_performed": False,
    }
    with exclusive_lock():
        state = load_state()
        # Session reuse is permitted for every role.  The session/task fields
        # remain part of the immutable evidence so reviewers can trace which
        # context produced a result, but they do not change route validity.
        state["observations"][args.role] = observation
        atomic_json(STATE, state)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(observation, ensure_ascii=False, sort_keys=True) + "\n")
    return observation


def cmd_record_error(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    if args.role not in config["routes"]:
        raise RouteError(f"unknown role: {args.role}")
    error_type = args.error_type.upper()
    if error_type not in {"401", "403", "429", "5XX", "TIMEOUT", "UNAVAILABLE"}:
        raise RouteError("error type must be 401, 403, 429, 5xx, TIMEOUT, or UNAVAILABLE")
    if args.attempt < 1:
        raise RouteError("attempt must be >= 1")
    started = parse_time(args.started_at, "started_at")
    ended = parse_time(args.ended_at, "ended_at")
    if ended < started:
        raise RouteError("ended_at precedes started_at")
    evidence_path = Path(args.evidence_file).resolve()
    if not evidence_path.is_file():
        raise RouteError("error evidence file does not exist")
    evidence = {"path": str(evidence_path), "sha256": __import__("hashlib").sha256(evidence_path.read_bytes()).hexdigest()}
    observation = {
        "role": args.role,
        "expected": config["routes"][args.role],
        "status": "BLOCKED_ERROR",
        "error": {"type": error_type, "attempt": args.attempt, "final": args.final, "detail": args.failure},
        "session": {"session_id": args.session_id, "task_id": args.task_id, "started_at": args.started_at, "ended_at": args.ended_at, "status": "FAILED"},
        "observed_at": args.observed_at or now(),
        "evidence": evidence,
        "substitution_performed": False,
    }
    with exclusive_lock():
        state = load_state()
        state["observations"][args.role] = observation
        atomic_json(STATE, state)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(observation, ensure_ascii=False, sort_keys=True) + "\n")
    return observation


def cmd_check(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    with exclusive_lock():
        state = load_state()
    if args.role:
        roles = [args.role]
    else:
        # The active virtual-hand profile has three required execution roles.
        # Optional integrations (currently Chrome) are verified only when the
        # profile explicitly enables them or the operator requests that role.
        roles = list(config.get("required_roles") or config["routes"])
        for role in config.get("optional_roles_enabled", []):
            if role not in roles:
                roles.append(role)
    results = {}
    overall = "PASS"
    for role in roles:
        observation = state["observations"].get(role)
        if not observation:
            results[role] = {"status": "UNVERIFIED", "expected": config["routes"][role]}
            if overall == "PASS":
                overall = "BLOCKED"
        elif not evidence_is_current(observation.get("evidence")):
            results[role] = {"status": "EVIDENCE_INVALID", "observed_at": observation.get("observed_at"), "evidence": observation.get("evidence")}
            overall = "FAIL"
        elif observation.get("status") in {"BLOCKED_ERROR", "BLOCKED_SESSION_FAILURE"}:
            results[role] = {
                "status": observation["status"],
                "error": observation.get("error") or observation.get("session", {}).get("failure"),
                "observed_at": observation["observed_at"],
                "evidence": observation["evidence"],
            }
            if overall != "FAIL":
                overall = "BLOCKED_ERROR"
        else:
            status, mismatches = result_for(config["routes"][role], observation["actual"])
            results[role] = {"status": status, "mismatches": mismatches, "observed_at": observation["observed_at"], "evidence": observation["evidence"]}
            if status != "MATCH":
                overall = "FAIL"
    return {"status": overall, "strict": config["strict"], "fallback_allowed": config["fallback_allowed"], "roles": results}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="agent_ops deployment root (global option, before subcommand)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("record")
    p.add_argument("--role", required=True, choices=("codex", "glm", "deepseek", "luna", "chrome"))
    p.add_argument("--evidence-file", required=True, help="local UTF-8 JSON session evidence; route fields are read from this file")
    p.add_argument("--observed-at")
    p.add_argument("--evidence", required=True)
    p.set_defaults(func=cmd_record)
    p = sub.add_parser("record-error")
    p.add_argument("--role", required=True, choices=("codex", "glm", "deepseek", "luna", "chrome"))
    p.add_argument("--error-type", required=True)
    p.add_argument("--attempt", required=True, type=int)
    p.add_argument("--final", action="store_true")
    p.add_argument("--session-id", required=True)
    p.add_argument("--task-id", required=True)
    p.add_argument("--started-at", required=True)
    p.add_argument("--ended-at", required=True)
    p.add_argument("--failure", required=True)
    p.add_argument("--observed-at")
    p.add_argument("--evidence-file", required=True)
    p.set_defaults(func=cmd_record_error)
    p = sub.add_parser("check")
    p.add_argument("--role", choices=("codex", "glm", "deepseek", "luna", "chrome"))
    p.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        set_root(args.root)
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "check" and result["status"] != "PASS":
            return 3
        if args.command == "record" and result["status"] != "MATCH":
            return 3
        return 0
    except (RouteError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
