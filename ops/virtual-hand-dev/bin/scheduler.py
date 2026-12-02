#!/usr/bin/env python3
"""Persistent external scheduler for Neuralife agent coordination.

Production configuration is intentionally disabled until the user explicitly
authorizes the first 72-hour cycle.  Simulation exercises timing and dedupe
without invoking models or modifying production intervals.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "scheduler.json"
STATE = ROOT / "state" / "scheduler.json"
EVENTS = ROOT / "logs" / "scheduler" / "events.jsonl"
LOCK = ROOT / "state" / "scheduler.lock"
START_GATE = ROOT / "state" / "start_gate.json"
ROLE_AUTH = ROOT / "state" / "role_auth.json"
RUN_LEDGER = ROOT / "logs" / "scheduler" / "run-ledger.jsonl"
WORKER = ROOT / "bin" / "worker.py"


def set_root(root: str | Path) -> None:
    global ROOT, CONFIG, STATE, EVENTS, LOCK, START_GATE, ROLE_AUTH, RUN_LEDGER, WORKER
    ROOT = Path(root).resolve()
    CONFIG = ROOT / "config" / "scheduler.json"
    STATE = ROOT / "state" / "scheduler.json"
    EVENTS = ROOT / "logs" / "scheduler" / "events.jsonl"
    LOCK = ROOT / "state" / "scheduler.lock"
    START_GATE = ROOT / "state" / "start_gate.json"
    ROLE_AUTH = ROOT / "state" / "role_auth.json"
    RUN_LEDGER = ROOT / "logs" / "scheduler" / "run-ledger.jsonl"
    WORKER = ROOT / "bin" / "worker.py"


class SchedulerError(RuntimeError):
    pass


def now_dt() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def iso(dt: datetime | None = None) -> str:
    return (dt or now_dt()).isoformat(timespec="seconds")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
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


class Lock:
    def __enter__(self):
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + 10
        while True:
            try:
                fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise SchedulerError("scheduler lock timeout")
                time.sleep(0.03)

    def __exit__(self, *_args):
        LOCK.unlink(missing_ok=True)


def load_config() -> dict[str, Any]:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    if config.get("profile") != "virtual_hand_dev":
        raise SchedulerError("scheduler profile must be virtual_hand_dev")
    if set(config.get("required_roles", ())) != {"codex", "glm", "deepseek"}:
        raise SchedulerError("required roles must be exactly codex, glm, and deepseek")
    if "chrome" not in set(config.get("optional_roles", ())):
        raise SchedulerError("Chrome must be declared optional")
    if set(config.get("optional_roles_enabled", ())) - set(config.get("optional_roles", ())):
        raise SchedulerError("optional_roles_enabled contains undeclared roles")
    ids = [j["id"] for j in config["jobs"]]
    if len(ids) != len(set(ids)):
        raise SchedulerError("duplicate job ids in configuration")
    required = {"codex-light-review", "codex-full-review-chrome", "glm-engineering", "deepseek-research-review"}
    configured = {job["id"] for job in config["jobs"]}
    if configured != required:
        raise SchedulerError(f"scheduler jobs must be exactly {sorted(required)}")
    for job in config["jobs"]:
        if not isinstance(job.get("handler"), str) or not job["handler"].strip():
            raise SchedulerError(f"job {job['id']} must have a handler")
        if job.get("execution_mode") not in {"worker", "ledger_only"}:
            raise SchedulerError(f"job {job['id']} must declare worker or ledger_only execution_mode")
        if job["role"] == "codex" and (job["execution_mode"] != "ledger_only" or job.get("delegated_to") != "codex_app_heartbeat"):
            raise SchedulerError(f"Codex job {job['id']} must be ledger-only and delegated to the app heartbeat")
        if job["role"] in {"glm", "deepseek"} and job["execution_mode"] == "ledger_only":
            expected_delegate = {
                "glm": "zcode_native_automation",
                "deepseek": "deepseek_harness_native_automation",
            }[job["role"]]
            if job.get("delegated_to") != expected_delegate:
                raise SchedulerError(
                    f"native automation job {job['id']} must delegate to {expected_delegate}"
                )
            if job["role"] == "glm" and not job.get("native_automation_id"):
                raise SchedulerError("ZCode delegation requires native_automation_id")
            if job["role"] == "deepseek" and not job.get("native_automation_name"):
                raise SchedulerError("DeepSeek delegation requires native_automation_name")
    caps = config.get("automatic_run_caps", {})
    expected_caps = {
        job["id"]: int(config["formal_cycle_hours"] * 60 / job["interval_minutes"])
        for job in config["jobs"]
    }
    if any(caps.get(job_id) != cap for job_id, cap in expected_caps.items()):
        raise SchedulerError(f"automatic run caps must match the 72-hour schedule: {expected_caps}")
    if caps.get("total") != sum(expected_caps.values()):
        raise SchedulerError("automatic run cap total must equal the per-job cap sum")
    return config


def initial_state() -> dict[str, Any]:
    return {
        "schema": 3,
        "status": "STOPPED",
        "formal_cycle_started_at": None,
        "formal_cycle_deadline": None,
        "validated_start_gate_sha256": None,
        "resume_target": None,
        "last_tick_at": None,
        "jobs": {},
        "runs": {},
        "resource_locks": {},
        "role_locks": {},
        "sessions": {},
        "loop": {"session_id": None, "heartbeat_at": None, "pid": None},
        "usage": {"runs_completed": 0, "duration_seconds": 0.0, "tokens_in": 0, "tokens_out": 0, "cost": 0.0},
        "updated_at": iso(),
    }


def load_state() -> dict[str, Any]:
    if not STATE.exists():
        state = initial_state()
        atomic_json(STATE, state)
        return state
    state = json.loads(STATE.read_text(encoding="utf-8"))
    defaults = initial_state()
    for key, value in defaults.items():
        state.setdefault(key, value)
    for key, value in defaults["usage"].items():
        state["usage"].setdefault(key, value)
    migrate_legacy_local_handoffs(state)
    state["schema"] = max(int(state.get("schema", 1)), 3)
    return state


def migrate_legacy_local_handoffs(state: dict[str, Any]) -> int:
    """Reclassify pre-v3 local artifacts that were recorded as model success."""
    migrated = 0
    usage = state.setdefault("usage", {})
    for run in state.get("runs", {}).values():
        detail = (run.get("result") or {}).get("detail")
        if (run.get("status") != "SUCCEEDED"
                or run.get("commit") != "NOT_APPLICABLE_LOCAL_HANDOFF"
                or not isinstance(detail, dict)
                or detail.get("outcome") != "LOCAL_HANDOFF_READY"):
            continue
        run_usage = run.get("usage") or {}
        for field in ("duration_seconds", "tokens_in", "tokens_out", "cost"):
            usage[field] = max(0, usage.get(field, 0) - run_usage.get(field, 0))
        usage["runs_completed"] = max(0, usage.get("runs_completed", 0) - 1)
        run["status"] = "HANDOFF_READY"
        run["result"] = detail
        run["test"] = "handoff artifact written; external model not called"
        run["legacy_handoff_migrated"] = True
        migrated += 1
    return migrated


def codex_token() -> str:
    if not ROLE_AUTH.exists():
        raise SchedulerError("Codex role authentication is not provisioned")
    auth = json.loads(ROLE_AUTH.read_text(encoding="utf-8"))
    entry = auth.get("roles", {}).get("codex")
    token = os.environ.get("NEURALIFE_CODEX_TOKEN", "")
    if not entry or not token:
        raise SchedulerError("Codex role token is unavailable")
    digest = hashlib.pbkdf2_hmac("sha256", token.encode(), bytes.fromhex(entry["salt"]), entry["iterations"]).hex()
    if not hmac.compare_digest(digest, entry["digest"]):
        raise SchedulerError("Codex role authentication failed")
    return token


def gate_payload(gate: dict[str, Any]) -> bytes:
    value = dict(gate)
    value.pop("signature", None)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def re_full_sha256(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdefABCDEF" for c in value)


def validate_gate_fields(gate: dict[str, Any], config: dict[str, Any]) -> None:
    failures = []
    if gate.get("user_authorized") is not True:
        failures.append("user_authorized must be true")
    if not gate.get("authorization_reference") or not gate.get("authorized_at"):
        failures.append("authorization reference/time missing")
    budget = gate.get("budget", {})
    limit = budget.get("limit")
    if (not isinstance(limit, (int, float)) or isinstance(limit, bool) or limit < 0
            or not budget.get("currency") or budget.get("stop_on_limit") is not True):
        failures.append("non-negative budget, currency, and stop_on_limit=true are required")
    elif limit == 0 and budget.get("paid_calls_allowed") is not False:
        failures.append("a zero budget requires paid_calls_allowed=false")
    evidence = gate.get("evidence", {})
    for field in ("route", "workspace", "m0_acceptance"):
        ref = evidence.get(field, {})
        if ref.get("status") != "PASS":
            failures.append(f"evidence.{field}.status must be PASS")
            continue
        rel_path = ref.get("path", "")
        expected_hash = ref.get("sha256", "")
        if not rel_path or not re_full_sha256(expected_hash):
            failures.append(f"evidence.{field} requires path and sha256")
            continue
        path = (ROOT / rel_path).resolve()
        if ROOT.resolve() not in path.parents or not path.is_file():
            failures.append(f"evidence.{field} path missing or outside root: {rel_path}")
            continue
        actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if not hmac.compare_digest(actual_hash, expected_hash.lower()):
            failures.append(f"evidence.{field} sha256 mismatch")
            continue
        try:
            evidence_record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            failures.append(f"evidence.{field} must be a readable JSON record")
            continue
        if evidence_record.get("status") != "PASS":
            failures.append(f"evidence.{field} content status must be PASS")
            continue
        if field == "route":
            required = set(config.get("required_roles", ()))
            optional_enabled = set(config.get("optional_roles_enabled", ()))
            declared_optional = set(config.get("optional_roles", ()))
            if optional_enabled - declared_optional:
                failures.append("optional_roles_enabled contains undeclared roles")
            if "chrome" in required:
                failures.append("Chrome must remain optional in the virtual_hand_dev profile")
            roles = evidence_record.get("roles", {})
            for role in sorted(required | optional_enabled):
                route = roles.get(role, {})
                if route.get("status") != "MATCH":
                    failures.append(f"route evidence for enabled role {role} must be MATCH")
                    continue
                for name in ("session_id", "task_id", "observed_at"):
                    if not isinstance(route.get(name), str) or not route[name].strip():
                        failures.append(f"route evidence {role}.{name} is required")
                try:
                    observed = parse_dt(route.get("observed_at", ""))
                    age = abs((now_dt() - observed).total_seconds())
                    if age > float(config.get("route_evidence_max_age_hours", 24)) * 3600:
                        failures.append(f"route evidence for {role} is stale")
                except (TypeError, ValueError):
                    failures.append(f"route evidence {role}.observed_at must be timezone-aware ISO-8601")
                session_ref = route.get("evidence", {})
                session_path = (ROOT / session_ref.get("path", "")).resolve()
                if (not session_ref.get("path") or not re_full_sha256(session_ref.get("sha256", ""))
                        or ROOT.resolve() not in session_path.parents or not session_path.is_file()
                        or hashlib.sha256(session_path.read_bytes()).hexdigest() != session_ref.get("sha256", "").lower()):
                    failures.append(f"route evidence for {role} lacks a valid local session file/hash")
    if gate.get("formal_cycle_hours") != config.get("formal_cycle_hours"):
        failures.append("formal_cycle_hours does not match scheduler config")
    if failures:
        raise SchedulerError("formal start gate failed: " + "; ".join(failures))


def validate_start_gate(config: dict[str, Any]) -> dict[str, Any]:
    if not START_GATE.exists():
        raise SchedulerError("formal start gate missing: state/start_gate.json")
    gate = json.loads(START_GATE.read_text(encoding="utf-8"))
    validate_gate_fields(gate, config)
    if gate.get("signed_by") != "codex" or not gate.get("signed_at") or not gate.get("signature"):
        raise SchedulerError("formal start gate is not signed by Codex")
    expected = hmac.new(codex_token().encode(), gate_payload(gate), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, gate["signature"]):
        raise SchedulerError("formal start gate signature mismatch")
    return gate


def cmd_sign_gate(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    token = codex_token()
    gate = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    gate.pop("signature", None)
    gate["signed_by"] = "codex"
    gate["signed_at"] = iso()
    validate_gate_fields(gate, config)
    gate["signature"] = hmac.new(token.encode(), gate_payload(gate), hashlib.sha256).hexdigest()
    atomic_json(START_GATE, gate)
    append_event({"timestamp": iso(), "action": "sign_gate", "result": {"path": str(START_GATE), "evidence": gate["evidence"]}})
    return {"status": "GATE_SIGNED", "path": str(START_GATE), "signed_at": gate["signed_at"]}


def append_event(event: dict[str, Any]) -> None:
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def append_run_ledger(run: dict[str, Any], transition: str) -> None:
    """Append a complete run snapshot; every lifecycle record has the same fields."""
    RUN_LEDGER.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "recorded_at": iso(),
        "transition": transition,
        "run_id": run.get("run_id"),
        "job_id": run.get("job_id"),
        "role": run.get("role"),
        "resource": run.get("resource"),
        "scheduled": run.get("scheduled"),
        "start": run.get("start"),
        "end": run.get("end"),
        "result": run.get("result"),
        "missed_reason": run.get("missed_reason"),
        "session": run.get("session"),
        "commit": run.get("commit"),
        "test": run.get("test"),
        "usage": run.get("usage"),
        "status": run.get("status"),
        "attempt": run.get("attempt", 0),
    }
    with RUN_LEDGER.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def new_run(job: dict[str, Any], run_id: str, scheduled_for: datetime, at: datetime, source: str, task_id: str | None = None) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "job_id": job["id"],
        "role": job["role"],
        "resource": job["resource"],
        "handler": job["handler"],
        "task_id": task_id,
        "scheduled_for": iso(scheduled_for),
        "scheduled": {"source": source, "for": iso(scheduled_for), "at": iso(at)},
        "start": None,
        "end": None,
        "result": None,
        "missed_reason": None,
        "session": None,
        "commit": None,
        "test": None,
        "usage": {"duration_seconds": 0.0, "tokens_in": 0, "tokens_out": 0, "cost": 0.0},
        "status": "QUEUED",
        "attempt": 0,
        "created_at": iso(at),
    }


def job_by_id(config: dict[str, Any], job_id: str) -> dict[str, Any]:
    for job in config["jobs"]:
        if job["id"] == job_id:
            return job
    raise SchedulerError(f"unknown job: {job_id}")


def budget_limit(state: dict[str, Any]) -> float | None:
    budget = (state.get("start_gate_evidence") or {}).get("budget", {})
    if budget.get("stop_on_limit") is True and isinstance(budget.get("limit"), (int, float)):
        return float(budget["limit"])
    return None


def budget_exceeded(state: dict[str, Any]) -> bool:
    """Return true at the paid-spend boundary.

    A zero-additional-spend cycle is allowed to run while every adapter reports
    exactly zero cost.  The first positive receipt stops it immediately.  For a
    positive budget, reaching the configured hard limit remains the stop rule.
    """
    budget = (state.get("start_gate_evidence") or {}).get("budget", {})
    if budget.get("stop_on_limit") is not True or not isinstance(budget.get("limit"), (int, float)):
        return False
    limit = float(budget["limit"])
    cost = float(state.get("usage", {}).get("cost", 0.0))
    if limit == 0 and budget.get("paid_calls_allowed") is False:
        return cost > 0
    return cost >= limit


def zero_spend_violation(state: dict[str, Any]) -> bool:
    budget = (state.get("start_gate_evidence") or {}).get("budget", {})
    return (budget.get("stop_on_limit") is True and budget.get("paid_calls_allowed") is False
            and budget.get("limit") == 0 and float(state.get("usage", {}).get("cost", 0.0)) > 0)


def automatic_run_cap_reached(state: dict[str, Any], config: dict[str, Any]) -> dict[str, Any] | None:
    caps = config.get("automatic_run_caps", {})
    counts = {job["id"]: 0 for job in config["jobs"]}
    total = 0
    for run in state.get("runs", {}).values():
        # The cap is an execution cap, not a scheduler-slot cap.  A local
        # ledger handoff never called a model and must not consume it.  Pending,
        # failed and cancelled records likewise are not completed executions.
        if run.get("source") != "automatic" or run.get("status") != "SUCCEEDED":
            continue
        job_id = run.get("job_id")
        if job_id in counts:
            counts[job_id] += 1
            total += 1
    for job_id, count in counts.items():
        if count >= int(caps.get(job_id, 0)):
            return {"job_id": job_id, "count": count, "limit": int(caps[job_id]), "total": total}
    if total >= int(caps.get("total", 0)):
        return {"job_id": "total", "count": total, "limit": int(caps["total"]), "total": total}
    return None


def acquire_run(state: dict[str, Any], run: dict[str, Any], at: datetime) -> str | None:
    if budget_exceeded(state):
        return "budget limit reached"
    resource, role = run["resource"], run["role"]
    if resource in state["resource_locks"]:
        return f"resource locked: {resource}"
    if role in state["role_locks"]:
        return f"role locked: {role}"
    state["resource_locks"][resource] = lock_value(run["run_id"], at)
    state["role_locks"][role] = lock_value(run["run_id"], at)
    return None


def mutate(action: str, transform) -> dict[str, Any]:
    with Lock():
        state = load_state()
        result = transform(state)
        state["updated_at"] = iso()
        atomic_json(STATE, state)
        append_event({"timestamp": iso(), "action": action, "result": result})
        return result


def cmd_init(_args: argparse.Namespace) -> dict[str, Any]:
    load_config()
    with Lock():
        if STATE.exists():
            return {"status": "ALREADY_INITIALIZED", "state": load_state()["status"]}
        state = initial_state()
        atomic_json(STATE, state)
        append_event({"timestamp": iso(), "action": "init", "result": "INITIALIZED"})
        return {"status": "INITIALIZED", "state": state["status"]}


def cmd_status(_args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    state = load_state()
    return {
        "status": state["status"],
        "production_enabled": config["enabled"],
        "formal_cycle_started_at": state["formal_cycle_started_at"],
        "formal_cycle_deadline": state["formal_cycle_deadline"],
        "job_count": len(config["jobs"]),
        "run_count": len(state["runs"]),
        "resource_locks": state.get("resource_locks", {}),
        "role_locks": state.get("role_locks", {}),
        "sessions": state.get("sessions", {}),
        "loop": state.get("loop", {}),
        "usage": state.get("usage", {}),
        "automatic_run_caps": config.get("automatic_run_caps", {}),
        "optional_roles_enabled": config.get("optional_roles_enabled", []),
        "note": "formal 72-hour cycle is not started" if state["formal_cycle_started_at"] is None else "formal cycle has a recorded start",
    }


def cmd_start(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    if not config["enabled"] and not args.simulation:
        raise SchedulerError("production scheduler is disabled; explicit user authorization and config enablement are required")
    gate = None if args.simulation else validate_start_gate(config)

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] in {"RUNNING", "RUNNING_SIMULATION"}:
            requested = "RUNNING_SIMULATION" if args.simulation else "RUNNING"
            if state["status"] != requested:
                raise SchedulerError(f"cannot switch active scheduler mode from {state['status']} to {requested}")
            return {"status": "IDEMPOTENT", "state": state["status"]}
        if state["status"] != "STOPPED":
            raise SchedulerError(f"start requires STOPPED state, got {state['status']}; use resume or stop explicitly")
        start = parse_dt(args.at) if args.at else now_dt()
        state["status"] = "RUNNING_SIMULATION" if args.simulation else "RUNNING"
        state["formal_cycle_started_at"] = None if args.simulation else iso(start)
        state["formal_cycle_deadline"] = None if args.simulation else iso(start + timedelta(hours=config["formal_cycle_hours"]))
        state["start_gate_evidence"] = None if args.simulation else gate
        state["validated_start_gate_sha256"] = None if args.simulation else hashlib.sha256(START_GATE.read_bytes()).hexdigest()
        for job in config["jobs"]:
            state["jobs"][job["id"]] = {"last_due_at": None, "last_run_id": None}
        return {"status": "STARTED", "state": state["status"]}

    return mutate("start", transform)


def cmd_pause(args: argparse.Namespace) -> dict[str, Any]:
    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] == "PAUSED":
            return {"status": "IDEMPOTENT", "state": "PAUSED", "resume_target": state.get("resume_target")}
        if state["status"] not in {"RUNNING", "RUNNING_SIMULATION"}:
            raise SchedulerError(f"cannot pause from {state['status']}")
        state["resume_target"] = state["status"]
        state["status"] = "PAUSED"
        state["last_control_reason"] = args.reason
        return {"status": "PAUSE", "state": "PAUSED", "resume_target": state["resume_target"], "reason": args.reason}

    return mutate("pause", transform)


def cmd_resume(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] in {"RUNNING", "RUNNING_SIMULATION"}:
            return {"status": "IDEMPOTENT", "state": state["status"]}
        if state["status"] != "PAUSED":
            raise SchedulerError(f"cannot resume from {state['status']}")
        target = state.get("resume_target")
        if target not in {"RUNNING", "RUNNING_SIMULATION"}:
            raise SchedulerError("paused state has no valid resume target")
        if target == "RUNNING":
            if not config.get("enabled"):
                raise SchedulerError("cannot resume production while scheduler config is disabled")
            validate_start_gate(config)
        state["status"] = target
        state["resume_target"] = None
        state["last_control_reason"] = args.reason
        return {"status": "RESUME", "state": target, "reason": args.reason}

    return mutate("resume", transform)


def cmd_stop(args: argparse.Namespace) -> dict[str, Any]:
    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] == "STOPPED":
            summary = apply_stop_semantics(state, "STOPPED", args.reason, now_dt())
            return {"status": "IDEMPOTENT", "state": "STOPPED", "run_summary": summary}
        if state["status"] not in {"RUNNING", "RUNNING_SIMULATION", "PAUSED", "SAFE_STOP"}:
            raise SchedulerError(f"cannot stop from {state['status']}")
        summary = apply_stop_semantics(state, "STOPPED", args.reason, now_dt())
        return {"status": "STOP", "state": "STOPPED", "reason": args.reason, "run_summary": summary}

    return mutate("stop", transform)


def due_slot(at: datetime, interval_minutes: int, anchor: datetime) -> datetime | None:
    elapsed = (at - anchor).total_seconds()
    if elapsed < interval_minutes * 60:
        return None
    slots = int(elapsed // (interval_minutes * 60))
    return anchor + timedelta(minutes=slots * interval_minutes)


def lock_value(run_id: str, at: datetime) -> dict[str, str]:
    return {"run_id": run_id, "acquired_at": iso(at)}


def lock_run_id(value: Any) -> str | None:
    if isinstance(value, dict):
        return value.get("run_id")
    if isinstance(value, str):
        return value
    return None


def apply_stop_semantics(state: dict[str, Any], target: str, reason: str, at: datetime) -> dict[str, int]:
    pending_states = {"QUEUED", "WAITING_LOCK", "RETRY_WAIT", "BLOCKED_NO_HANDLER"}
    summary = {"cancelled_or_paused": 0, "running_checkpoint_requested": 0}
    for run in state.get("runs", {}).values():
        if run.get("status") in pending_states:
            run["status"] = "PAUSED_BY_SAFE_STOP" if target == "SAFE_STOP" else "CANCELLED"
            run["stop_reason"] = reason
            run["stopped_at"] = iso(at)
            run["end"] = iso(at)
            run["result"] = {"outcome": run["status"], "reason": reason}
            run["missed_reason"] = reason
            append_run_ledger(run, "stopped")
            summary["cancelled_or_paused"] += 1
        elif run.get("status") == "RUNNING":
            run["needs_checkpoint"] = True
            run["stop_requested_at"] = iso(at)
            run["stop_reason"] = reason
            if run.get("session"):
                run["session"]["checkpoint_requested"] = True
            append_run_ledger(run, "checkpoint_requested")
            summary["running_checkpoint_requested"] += 1
    state["status"] = target
    state["resume_target"] = None
    state["resource_locks"] = {}
    state["role_locks"] = {}
    state["last_control_reason"] = reason
    state["last_stop_summary"] = summary
    state["loop"] = {"session_id": None, "heartbeat_at": None, "pid": None}
    if target == "STOPPED":
        state["validated_start_gate_sha256"] = None
    return summary


def reclaim_stale_locks(state: dict[str, Any], config: dict[str, Any], at: datetime) -> list[dict[str, Any]]:
    events = []
    stale_after = config.get("lock_stale_seconds", 1800)
    for resource, value in list(state.get("resource_locks", {}).items()):
        if not isinstance(value, dict) or not value.get("acquired_at"):
            continue
        run_id = value.get("run_id")
        run = state.get("runs", {}).get(run_id, {})
        heartbeat = (run.get("session") or {}).get("heartbeat_at")
        reference = parse_dt(heartbeat or value["acquired_at"])
        if (at - reference).total_seconds() <= stale_after:
            continue
        state["resource_locks"].pop(resource, None)
        for role, role_value in list(state.get("role_locks", {}).items()):
            if lock_run_id(role_value) == run_id:
                state["role_locks"].pop(role, None)
        if run_id in state.get("runs", {}):
            run = state["runs"][run_id]
            run["attempt"] = run.get("attempt", 0) + 1
            run["missed_reason"] = "stale lock/dead session"
            run["result"] = {"outcome": "FAILED", "reason": run["missed_reason"]}
            if run.get("session"):
                run["session"]["status"] = "DEAD"
                run["session"]["ended_at"] = iso(at)
                session_state = state.get("sessions", {}).get(run["session"]["id"])
                if session_state is not None:
                    session_state.update(status="DEAD", ended_at=iso(at))
            if run["attempt"] > config["max_retries"]:
                run["status"] = "FAILED_FINAL"
                run["end"] = iso(at)
            else:
                run["status"] = "RETRY_WAIT"
                delay = config["retry_backoff_seconds"][min(run["attempt"] - 1, len(config["retry_backoff_seconds"]) - 1)]
                run["next_retry_at"] = iso(at + timedelta(seconds=delay))
            append_run_ledger(run, "stale_recovered")
        events.append({"kind": "DEAD_SESSION_RECOVERED" if heartbeat else "STALE_LOCK_RECLAIMED", "resource": resource, "run_id": run_id, "age_seconds": int((at - reference).total_seconds())})
    return events


def schedule_tick(state: dict[str, Any], config: dict[str, Any], at: datetime, anchor: datetime, simulation: bool) -> list[dict[str, Any]]:
    if state["status"] not in {"RUNNING", "RUNNING_SIMULATION"}:
        raise SchedulerError(f"scheduler is not running: {state['status']}")
    if state["formal_cycle_deadline"] and at >= parse_dt(state["formal_cycle_deadline"]):
        summary = apply_stop_semantics(state, "SAFE_STOP", "72-hour deadline reached", at)
        return [{"kind": "SAFE_STOP", "at": iso(at), "reason": "72-hour deadline reached", "run_summary": summary}]
    gate = state.get("start_gate_evidence") or {}
    budget = gate.get("budget", {})
    if not simulation and budget_exceeded(state):
        summary = apply_stop_semantics(state, "SAFE_STOP", "budget limit reached", at)
        return [{"kind": "SAFE_STOP", "at": iso(at), "reason": "budget limit reached", "cost": state["usage"]["cost"], "limit": budget["limit"], "run_summary": summary}]
    cap = None if simulation else automatic_run_cap_reached(state, config)
    if cap:
        summary = apply_stop_semantics(state, "SAFE_STOP", "automatic run cap reached", at)
        return [{"kind": "SAFE_STOP", "at": iso(at), "reason": "automatic run cap reached", "cap": cap, "run_summary": summary}]
    emitted: list[dict[str, Any]] = reclaim_stale_locks(state, config, at)
    # Runs deferred by a shared role/resource lock are promoted before newer slots,
    # preventing coincident schedules (for example both Codex reviews) from starving.
    waiting = sorted(
        ((run_id, run) for run_id, run in state["runs"].items() if run.get("status") == "WAITING_LOCK"),
        key=lambda item: item[1]["scheduled"]["at"],
    )
    for run_id, run in waiting:
        missed = acquire_run(state, run, at)
        if missed:
            emitted.append({"kind": "LOCK_WAIT", "run_id": run_id, "reason": missed})
            continue
        run["status"] = "QUEUED"
        run["missed_reason"] = None
        append_run_ledger(run, "lock_wait_queued")
        emitted.append({"kind": "QUEUED", "run_id": run_id, "job_id": run["job_id"], "role": run["role"], "recovered_from": "WAITING_LOCK"})
    # Requeue failed runs only after their persisted backoff has elapsed.
    for run_id, run in state["runs"].items():
        if run.get("status") != "RETRY_WAIT" or parse_dt(run["next_retry_at"]) > at:
            continue
        resource = run["resource"]
        role = run["role"]
        if resource in state["resource_locks"] or role in state.get("role_locks", {}):
            emitted.append({"kind": "RETRY_BLOCKED", "run_id": run_id, "resource": resource, "role": role})
            continue
        missed = acquire_run(state, run, at)
        if missed:
            emitted.append({"kind": "RETRY_BLOCKED", "run_id": run_id, "resource": resource, "role": role, "reason": missed})
            continue
        run["status"] = "QUEUED"
        run["missed_reason"] = None
        append_run_ledger(run, "retry_queued")
        emitted.append({"kind": "RETRY_QUEUED", "run_id": run_id, "job_id": run["job_id"], "role": role})
    for job in config["jobs"]:
        slot = due_slot(at, job["interval_minutes"], anchor)
        if slot is None:
            continue
        run_id = f"{job['id']}@{iso(slot)}"
        if run_id in state["runs"]:
            continue
        resource = job["resource"]
        run = new_run(job, run_id, slot, at, "automatic")
        if simulation:
            run["status"] = "SIMULATED"
            run["end"] = iso(at)
            run["result"] = {"outcome": "SIMULATED"}
            missed = None
        else:
            missed = acquire_run(state, run, at)
            if missed:
                run["status"] = "WAITING_LOCK"
                run["missed_reason"] = missed
                run["result"] = {"outcome": "DEFERRED", "reason": missed}
        state["runs"][run_id] = run
        state["jobs"].setdefault(job["id"], {})
        state["jobs"][job["id"]].update(last_due_at=iso(slot), last_run_id=run_id)
        if not simulation:
            append_run_ledger(run, "scheduled")
        emitted.append({"kind": run["status"], "job_id": job["id"], "run_id": run_id, "role": job["role"], "missed_reason": missed})
    state["last_tick_at"] = iso(at)
    return emitted


def cmd_tick(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        at = parse_dt(args.at) if args.at else now_dt()
        if state["formal_cycle_started_at"]:
            anchor = parse_dt(state["formal_cycle_started_at"])
        elif args.anchor:
            anchor = parse_dt(args.anchor)
        else:
            raise SchedulerError("simulation tick requires --anchor")
        events = schedule_tick(state, config, at, anchor, state["status"] == "RUNNING_SIMULATION")
        return {"status": "TICKED", "at": iso(at), "events": events}

    return mutate("tick", transform)


def cmd_dispatch(args: argparse.Namespace) -> dict[str, Any]:
    """Queue one manual run through the same locks and budget ledger as automation."""
    config = load_config()

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] in {"PAUSED", "SAFE_STOP"}:
            raise SchedulerError(f"manual dispatch is disabled while scheduler is {state['status']}")
        at = parse_dt(args.at) if getattr(args, "at", None) else now_dt()
        job = job_by_id(config, args.job_id)
        run_id = getattr(args, "run_id", None) or f"manual-{job['id']}-{uuid.uuid4().hex[:12]}"
        if run_id in state["runs"]:
            return {"status": "IDEMPOTENT", "run_id": run_id, "run_status": state["runs"][run_id]["status"]}
        run = new_run(job, run_id, at, at, "manual", getattr(args, "task_id", None))
        missed = acquire_run(state, run, at)
        if missed:
            run["status"] = "MISSED"
            run["end"] = iso(at)
            run["missed_reason"] = missed
            run["result"] = {"outcome": "MISSED", "reason": missed}
        state["runs"][run_id] = run
        append_run_ledger(run, "manual_dispatched")
        return {"status": run["status"], "run_id": run_id, "missed_reason": missed}

    return mutate("dispatch", transform)


def cmd_claim(args: argparse.Namespace) -> dict[str, Any]:
    def transform(state: dict[str, Any]) -> dict[str, Any]:
        run = state["runs"].get(args.run_id)
        if not run:
            raise SchedulerError(f"unknown run: {args.run_id}")
        if run["status"] == "RUNNING":
            return {"status": "IDEMPOTENT", "run_id": args.run_id, "session_id": run["session"]["id"]}
        if run["status"] != "QUEUED":
            raise SchedulerError(f"run {args.run_id} cannot start from {run['status']}")
        at = now_dt()
        session_id = getattr(args, "session_id", None) or uuid.uuid4().hex
        session = {"id": session_id, "status": "RUNNING", "started_at": iso(at), "heartbeat_at": iso(at)}
        run["status"] = "RUNNING"
        run["start"] = iso(at)
        run["session"] = session
        state["sessions"][session_id] = {"run_id": args.run_id, **session}
        append_run_ledger(run, "started")
        return {"status": "RUNNING", "run_id": args.run_id, "session_id": session_id}

    return mutate("claim", transform)


def cmd_heartbeat(args: argparse.Namespace) -> dict[str, Any]:
    def transform(state: dict[str, Any]) -> dict[str, Any]:
        at = now_dt()
        if getattr(args, "run_id", None):
            run = state["runs"].get(args.run_id)
            if not run or run.get("status") != "RUNNING" or not run.get("session"):
                raise SchedulerError(f"run is not heartbeat-capable: {args.run_id}")
            run["session"]["heartbeat_at"] = iso(at)
            state["sessions"][run["session"]["id"]]["heartbeat_at"] = iso(at)
            return {"status": "HEARTBEAT", "run_id": args.run_id, "at": iso(at)}
        state["loop"] = {"session_id": args.session_id, "heartbeat_at": iso(at), "pid": os.getpid()}
        return {"status": "LOOP_HEARTBEAT", "session_id": args.session_id, "at": iso(at)}

    return mutate("heartbeat", transform)


def cmd_recover(args: argparse.Namespace) -> dict[str, Any]:
    """Audit dead sessions and make eligible retries durable; never starts a formal cycle."""
    config = load_config()

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        if state["status"] in {"PAUSED", "SAFE_STOP"}:
            raise SchedulerError(f"recovery is disabled while scheduler is {state['status']}")
        at = parse_dt(args.at) if getattr(args, "at", None) else now_dt()
        events = reclaim_stale_locks(state, config, at)
        recovered = []
        for run_id, run in state["runs"].items():
            if run.get("status") != "RETRY_WAIT" or parse_dt(run["next_retry_at"]) > at:
                continue
            missed = acquire_run(state, run, at)
            if missed:
                continue
            run["status"] = "QUEUED"
            run["missed_reason"] = None
            append_run_ledger(run, "recovered")
            recovered.append(run_id)
        return {"status": "RECOVERED", "runs": recovered, "events": events}

    return mutate("recover", transform)


def cmd_complete(args: argparse.Namespace) -> dict[str, Any]:
    config = load_config()
    if args.duration_seconds < 0 or args.tokens_in < 0 or args.tokens_out < 0 or args.cost < 0:
        raise SchedulerError("usage values must be non-negative")

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        run = state["runs"].get(args.run_id)
        if not run:
            raise SchedulerError(f"unknown run: {args.run_id}")
        if run["status"] in {"SUCCEEDED", "HANDOFF_READY", "CANCELLED", "FAILED_FINAL"}:
            return {"status": "IDEMPOTENT", "run_status": run["status"]}
        if run["status"] not in {"QUEUED", "RUNNING"}:
            raise SchedulerError(f"run {args.run_id} cannot complete from {run['status']}")
        state["resource_locks"].pop(run["resource"], None)
        state.setdefault("role_locks", {}).pop(run["role"], None)
        usage = state.setdefault("usage", {})
        usage["duration_seconds"] = usage.get("duration_seconds", 0.0) + args.duration_seconds
        usage["tokens_in"] = usage.get("tokens_in", 0) + args.tokens_in
        usage["tokens_out"] = usage.get("tokens_out", 0) + args.tokens_out
        usage["cost"] = usage.get("cost", 0.0) + args.cost
        run["usage"] = {"duration_seconds": args.duration_seconds, "tokens_in": args.tokens_in, "tokens_out": args.tokens_out, "cost": args.cost}
        run["end"] = iso()
        run["commit"] = getattr(args, "commit", None)
        run["test"] = getattr(args, "test", None)
        if run.get("session"):
            run["session"]["status"] = "ENDED"
            state.get("sessions", {}).get(run["session"]["id"], {}).update({"status": "ENDED", "ended_at": run["end"]})
        if args.success:
            run["status"] = "SUCCEEDED"
            run["result"] = {"outcome": "SUCCEEDED", "detail": getattr(args, "result", None)}
            usage["runs_completed"] = usage.get("runs_completed", 0) + 1
            append_run_ledger(run, "completed")
            if zero_spend_violation(state):
                summary = apply_stop_semantics(state, "SAFE_STOP", "budget limit reached", now_dt())
                return {"status": "COMPLETED_SAFE_STOP", "run_status": run["status"], "reason": "budget limit reached", "run_summary": summary}
            return {"status": "COMPLETED", "run_status": run["status"]}
        run["attempt"] += 1
        if run["attempt"] > config["max_retries"]:
            run["status"] = "FAILED_FINAL"
        else:
            run["status"] = "RETRY_WAIT"
            delay = config["retry_backoff_seconds"][min(run["attempt"] - 1, len(config["retry_backoff_seconds"]) - 1)]
            run["next_retry_at"] = iso(now_dt() + timedelta(seconds=delay))
            run["end"] = None
        run["result"] = {"outcome": "FAILED", "detail": getattr(args, "result", None)}
        run["missed_reason"] = getattr(args, "result", None) or "handler failure"
        append_run_ledger(run, "failed")
        if zero_spend_violation(state):
            summary = apply_stop_semantics(state, "SAFE_STOP", "budget limit reached", now_dt())
            return {"status": "FAILED_SAFE_STOP", "run_status": run["status"], "attempt": run["attempt"], "reason": "budget limit reached", "run_summary": summary}
        return {"status": "FAILED", "run_status": run["status"], "attempt": run["attempt"]}

    return mutate("complete", transform)


def record_local_handoff(run_id: str, duration_seconds: float,
                         result: dict[str, Any]) -> dict[str, Any]:
    """Close a ledger-only slot without claiming that a model executed.

    Handoff artifacts are watchdog evidence for an app-native executor.  They
    release scheduler locks and remain in the run ledger, but do not increment
    aggregate model usage, cost, token, or completed-run counters.
    """
    if duration_seconds < 0:
        raise SchedulerError("handoff duration must be non-negative")
    if result.get("outcome") != "LOCAL_HANDOFF_READY":
        raise SchedulerError("local handoff result must declare LOCAL_HANDOFF_READY")

    def transform(state: dict[str, Any]) -> dict[str, Any]:
        run = state["runs"].get(run_id)
        if not run:
            raise SchedulerError(f"unknown run: {run_id}")
        if run["status"] == "HANDOFF_READY":
            return {"status": "IDEMPOTENT", "run_status": "HANDOFF_READY"}
        if run["status"] not in {"QUEUED", "RUNNING"}:
            raise SchedulerError(f"run {run_id} cannot record handoff from {run['status']}")
        state["resource_locks"].pop(run["resource"], None)
        state.setdefault("role_locks", {}).pop(run["role"], None)
        run["usage"] = {
            "duration_seconds": duration_seconds,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost": 0.0,
        }
        run["end"] = iso()
        run["commit"] = "NOT_APPLICABLE_LOCAL_HANDOFF"
        run["test"] = "handoff artifact written; external model not called"
        run["status"] = "HANDOFF_READY"
        run["result"] = result
        if run.get("session"):
            run["session"]["status"] = "ENDED"
            state.get("sessions", {}).get(run["session"]["id"], {}).update({
                "status": "ENDED", "ended_at": run["end"],
            })
        append_run_ledger(run, "handoff_ready")
        return {"status": "HANDOFF_READY", "run_status": run["status"]}

    return mutate("handoff-ready", transform)


def handler_report(run: dict[str, Any], focus: str) -> dict[str, Any]:
    """Create a durable local handoff artifact. It never calls a model or edits game source."""
    tasks = []
    task_dir = ROOT / "tasks"
    if task_dir.is_dir():
        for path in sorted(task_dir.glob("*.json")):
            try:
                task = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if task.get("owner") == run["role"] or run["role"] == "codex":
                tasks.append({"id": task.get("id"), "path": str(path.relative_to(ROOT)), "priority": task.get("priority")})
    payload = {
        "schema": 1,
        "run_id": run["run_id"],
        "job_id": run["job_id"],
        "role": run["role"],
        "focus": focus,
        "task_id": run.get("task_id"),
        "candidate_tasks": tasks,
        "generated_at": iso(),
        "external_model_called": False,
        "result": "LOCAL_HANDOFF_READY",
    }
    name = hashlib.sha256(run["run_id"].encode()).hexdigest()[:20] + ".json"
    path = ROOT / "evidence" / "scheduler-handlers" / name
    atomic_json(path, payload)
    return {"outcome": "LOCAL_HANDOFF_READY", "artifact": str(path.relative_to(ROOT)), "candidate_count": len(tasks)}


def handle_codex_light(run: dict[str, Any]) -> dict[str, Any]:
    return handler_report(run, "lightweight coordination, lock, budget, and evidence review")


def handle_codex_full(run: dict[str, Any]) -> dict[str, Any]:
    return handler_report(run, "ledger-only cadence marker; Codex App heartbeat owns full integration review and Chrome transmission")


def handle_glm(run: dict[str, Any]) -> dict[str, Any]:
    return handler_report(run, "GLM engineering task handoff in an isolated worktree")


def handle_deepseek(run: dict[str, Any]) -> dict[str, Any]:
    return handler_report(run, "DeepSeek scientific review and reference implementation handoff")


HANDLERS = {
    "builtin:codex-light-review": handle_codex_light,
    "builtin:codex-full-review-chrome": handle_codex_full,
    "builtin:glm-engineering": handle_glm,
    "builtin:deepseek-research-review": handle_deepseek,
}


def execute_queued() -> list[dict[str, Any]]:
    """Execute queued jobs.

    Disabled/STOPPED deployments only produce local handoff evidence.  A real
    enabled RUNNING cycle delegates every queued run to ``worker.py``; that
    bridge owns claim, heartbeat, route proof, receipt parsing, and completion.
    """
    outcomes = []
    config = load_config()
    runtime = load_state()
    bridge = config.get("worker_bridge", {})
    production_worker_enabled = bool(config.get("enabled") and runtime.get("status") == "RUNNING" and bridge.get("enabled"))
    for run_id, snapshot in list(load_state()["runs"].items()):
        if snapshot.get("status") != "QUEUED":
            continue
        job = job_by_id(config, snapshot["job_id"])
        use_worker = production_worker_enabled and job.get("execution_mode") == "worker"
        if use_worker:
            proc = subprocess.run(
                [sys.executable, str(WORKER), "--root", str(ROOT), "run", "--run-id", run_id],
                text=True, encoding="utf-8", errors="replace", capture_output=True, check=False,
            )
            try:
                result = json.loads(proc.stdout) if proc.stdout.strip() else {}
            except json.JSONDecodeError:
                result = {"raw_stdout_sha256": hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest()}
            if proc.returncode:
                # A pre-claim bridge failure still has to release the locks and
                # enter the normal retry ledger.  Never leave a silent QUEUED
                # run holding role/resource capacity.
                current = load_state()["runs"].get(run_id, {})
                if current.get("status") == "QUEUED":
                    cmd_claim(argparse.Namespace(run_id=run_id, session_id=None))
                    current = load_state()["runs"].get(run_id, {})
                if current.get("status") == "RUNNING":
                    cmd_complete(argparse.Namespace(
                        run_id=run_id, success=False, failure=True,
                        duration_seconds=0.0, tokens_in=0, tokens_out=0, cost=0.0,
                        commit=None, test=None,
                        result=f"worker bridge exit {proc.returncode}; stderr_sha256={hashlib.sha256(proc.stderr.encode('utf-8')).hexdigest()}",
                    ))
            outcomes.append({"run_id": run_id, "worker_exit": proc.returncode, "worker": result})
            continue
        claimed = cmd_claim(argparse.Namespace(run_id=run_id, session_id=None))
        started = time.monotonic()
        try:
            result = HANDLERS[snapshot["handler"]](load_state()["runs"][run_id])
            completed = record_local_handoff(
                run_id, time.monotonic() - started, result,
            )
            outcomes.append({"run_id": run_id, "claim": claimed, "complete": completed, "result": result})
        except Exception as exc:  # handler failures must become retryable durable state
            failed = cmd_complete(argparse.Namespace(
                run_id=run_id, success=False, failure=True,
                duration_seconds=time.monotonic() - started, tokens_in=0, tokens_out=0, cost=0.0,
                commit=None, test=None, result=f"{type(exc).__name__}: {exc}",
            ))
            outcomes.append({"run_id": run_id, "claim": claimed, "complete": failed})
    return outcomes


def cmd_once(_args: argparse.Namespace) -> dict[str, Any]:
    state = load_state()
    if state["status"] in {"PAUSED", "SAFE_STOP"}:
        raise SchedulerError(f"once is disabled while scheduler is {state['status']}")
    outcomes = execute_queued()
    return {"status": "ONCE_COMPLETE", "handled": len(outcomes), "outcomes": outcomes}


def cmd_run(args: argparse.Namespace) -> dict[str, Any]:
    """Run the external clock loop. This never invokes a model directly."""
    config = load_config()
    state = load_state()
    if not config["enabled"]:
        raise SchedulerError("production scheduler is disabled")
    if state["status"] != "RUNNING":
        raise SchedulerError(f"scheduler must be RUNNING before run loop, got {state['status']}")
    ticks = 0
    emitted = 0
    loop_session = uuid.uuid4().hex
    try:
        while True:
            cmd_heartbeat(argparse.Namespace(run_id=None, session_id=loop_session))
            result = cmd_tick(argparse.Namespace(at=None, anchor=None))
            ticks += 1
            emitted += len(result["events"])
            execute_queued()
            current = load_state()["status"]
            if args.once or (args.max_ticks and ticks >= args.max_ticks) or current != "RUNNING":
                break
            time.sleep(args.poll_seconds)
        def close_loop(state: dict[str, Any]) -> dict[str, Any]:
            loop = state.get("loop", {})
            if loop.get("session_id") == loop_session:
                loop.update({"pid": None, "ended_at": iso(), "mode": "one_shot" if args.once else "foreground"})
            return {"status": "LOOP_CLOSED", "session_id": loop_session}
        mutate("run_loop_exit", close_loop)
        return {"status": "RUN_LOOP_EXITED", "ticks": ticks, "events": emitted, "scheduler_state": load_state()["status"], "session_id": loop_session}
    except KeyboardInterrupt:
        def interrupt(state: dict[str, Any]) -> dict[str, Any]:
            if state["status"] == "RUNNING":
                state["resume_target"] = "RUNNING"
                state["status"] = "PAUSED"
            state["last_control_reason"] = "foreground run-loop interrupted by operator"
            return {"status": "RUN_LOOP_INTERRUPTED", "state": state["status"]}
        result = mutate("run_loop_interrupt", interrupt)
        result.update(ticks=ticks, events=emitted)
        return result


def cmd_simulate(args: argparse.Namespace) -> dict[str, Any]:
    """Pure in-memory schedule test; production config/state remain unchanged."""
    config = load_config()
    anchor = parse_dt(args.anchor) if args.anchor else now_dt().replace(microsecond=0)
    state = initial_state()
    state["status"] = "RUNNING_SIMULATION"
    state["jobs"] = {j["id"]: {"last_due_at": None, "last_run_id": None} for j in config["jobs"]}
    events: list[dict[str, Any]] = []
    for minute in range(args.step_minutes, args.minutes + 1, args.step_minutes):
        events.extend(schedule_tick(state, config, anchor + timedelta(minutes=minute), anchor, True))
    original = json.loads(CONFIG.read_text(encoding="utf-8"))
    return {
        "status": "SIMULATION_COMPLETE",
        "minutes": args.minutes,
        "event_count": len(events),
        "events": events,
        "production_config_unchanged": original == config,
        "production_enabled": config["enabled"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="agent_ops deployment root (global option, before subcommand)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("init", cmd_init), ("status", cmd_status)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
    for name, func in (("pause", cmd_pause), ("resume", cmd_resume), ("stop", cmd_stop)):
        p = sub.add_parser(name)
        p.add_argument("--reason", required=True)
        p.set_defaults(func=func)
    p = sub.add_parser("start")
    p.add_argument("--at")
    p.add_argument("--simulation", action="store_true")
    p.set_defaults(func=cmd_start)
    p = sub.add_parser("sign-gate")
    p.add_argument("--input-file", required=True)
    p.set_defaults(func=cmd_sign_gate)
    p = sub.add_parser("tick")
    p.add_argument("--at")
    p.add_argument("--anchor")
    p.set_defaults(func=cmd_tick)
    p = sub.add_parser("dispatch")
    p.add_argument("--job-id", required=True)
    p.add_argument("--task-id")
    p.add_argument("--run-id")
    p.add_argument("--at")
    p.set_defaults(func=cmd_dispatch)
    p = sub.add_parser("claim")
    p.add_argument("--run-id", required=True)
    p.add_argument("--session-id")
    p.set_defaults(func=cmd_claim)
    p = sub.add_parser("heartbeat")
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--run-id")
    target.add_argument("--session-id")
    p.set_defaults(func=cmd_heartbeat)
    p = sub.add_parser("recover")
    p.add_argument("--at")
    p.set_defaults(func=cmd_recover)
    p = sub.add_parser("complete")
    p.add_argument("--run-id", required=True)
    outcome = p.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--success", action="store_true")
    outcome.add_argument("--failure", action="store_true")
    p.add_argument("--duration-seconds", type=float, default=0.0)
    p.add_argument("--tokens-in", type=int, default=0)
    p.add_argument("--tokens-out", type=int, default=0)
    p.add_argument("--cost", type=float, default=0.0)
    p.add_argument("--commit")
    p.add_argument("--test")
    p.add_argument("--result")
    p.set_defaults(func=cmd_complete)
    p = sub.add_parser("once")
    p.set_defaults(func=cmd_once)
    for name in ("run-loop", "run"):
        p = sub.add_parser(name)
        p.add_argument("--poll-seconds", type=float, default=30.0)
        p.add_argument("--once", action="store_true")
        p.add_argument("--max-ticks", type=int, default=0)
        p.set_defaults(func=cmd_run)
    p = sub.add_parser("simulate")
    p.add_argument("--minutes", type=int, default=240)
    p.add_argument("--step-minutes", type=int, default=30)
    p.add_argument("--anchor")
    p.set_defaults(func=cmd_simulate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        set_root(args.root)
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (SchedulerError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
