#!/usr/bin/env python3
"""Production-gated bridge from scheduler runs to the three real agent CLIs.

The bridge is deliberately dormant while the scheduler is STOPPED or
``config/scheduler.json`` is disabled.  It uses argument arrays (never a shell),
keeps stdout/stderr as hashed evidence, emits heartbeats while a child process
runs, verifies the observed route, and completes the scheduler run with usage,
commit, and test receipts.  ``doctor`` and ``dry-run`` never call a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "workers.json"
SCHEDULER = ROOT / "bin" / "scheduler.py"
ROUTECHECK = ROOT / "bin" / "routecheck.py"
EVIDENCE = ROOT / "evidence" / "workers"
BLACKBOARD = ROOT / "blackboard.md"
ROLE_TOKEN_VAULT = ROOT / "state" / "role_tokens.dpapi.json"
TASK_RE = re.compile(r"<!-- TASK (\{.*?\}) -->")
MESSAGE_RE = re.compile(r"<!-- MESSAGE (\{.*?\}) -->")
TASK_ID_RE = re.compile(r"\b(?:CODEX|GLM|DS|EXT)(?:-[A-Z0-9]+)+\b")
ELIGIBLE_TASK_STATES = {"IN_PROGRESS", "REWORK", "READY"}
TERMINAL_WORKER_STATES = {"REVIEW_PENDING", "BLOCKED", "FAILED"}
STATE_RANK = {"IN_PROGRESS": 0, "REWORK": 1, "READY": 2}
TOKEN_ENV = {
    "codex": "NEURALIFE_CODEX_TOKEN",
    "glm": "NEURALIFE_GLM_TOKEN",
    "deepseek": "NEURALIFE_DEEPSEEK_TOKEN",
    "luna": "NEURALIFE_LUNA_TOKEN",
}


class WorkerError(RuntimeError):
    pass


def set_root(root: str | Path) -> None:
    global ROOT, CONFIG, SCHEDULER, ROUTECHECK, EVIDENCE, BLACKBOARD, ROLE_TOKEN_VAULT
    ROOT = Path(root).resolve()
    CONFIG = ROOT / "config" / "workers.json"
    SCHEDULER = ROOT / "bin" / "scheduler.py"
    ROUTECHECK = ROOT / "bin" / "routecheck.py"
    EVIDENCE = ROOT / "evidence" / "workers"
    BLACKBOARD = ROOT / "blackboard.md"
    ROLE_TOKEN_VAULT = ROOT / "state" / "role_tokens.dpapi.json"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_name(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_.-]+", "_", value)
    if not result or result in {".", ".."}:
        raise WorkerError("invalid run identifier")
    return result[:160]


def executable(value: str) -> str | None:
    path = Path(value)
    if path.is_absolute():
        return str(path) if path.is_file() else None
    return shutil.which(value)


def worker_config() -> dict[str, Any]:
    cfg = load_json(CONFIG)
    if cfg.get("schema") != 1:
        raise WorkerError("unsupported workers config schema")
    for role in ("codex", "glm", "deepseek"):
        item = cfg.get("roles", {}).get(role)
        if not item or not item.get("command") or not item.get("expected"):
            raise WorkerError(f"worker configuration missing role: {role}")
    return cfg


def scheduler_state() -> tuple[dict[str, Any], dict[str, Any]]:
    return load_json(ROOT / "config" / "scheduler.json"), load_json(ROOT / "state" / "scheduler.json")


def require_production_gate() -> None:
    cfg, state = scheduler_state()
    if cfg.get("enabled") is not True or state.get("status") != "RUNNING":
        raise WorkerError("external worker is dormant: scheduler must be enabled and RUNNING")
    # The scheduler owns signature and evidence validation.  Calling its status
    # path is insufficient, so validate through its CLI without exposing a key.
    gate = ROOT / "state" / "start_gate.json"
    if not gate.is_file():
        raise WorkerError("external worker is blocked: signed formal start gate is absent")
    validated = state.get("validated_start_gate_sha256")
    if not validated or not __import__("hmac").compare_digest(validated, sha256(gate)):
        raise WorkerError("external worker is blocked: start gate was not validated by scheduler or has changed")


def read_run(run_id: str) -> dict[str, Any]:
    state = load_json(ROOT / "state" / "scheduler.json")
    run = state.get("runs", {}).get(run_id)
    if not run:
        raise WorkerError(f"unknown scheduler run: {run_id}")
    return run


def board_snapshot() -> dict[str, Any]:
    """Read the one shared Blackboard; never maintain a parallel task state."""
    if not BLACKBOARD.is_file():
        raise WorkerError(f"shared blackboard is missing: {BLACKBOARD}")
    text = BLACKBOARD.read_text(encoding="utf-8")
    tasks: dict[str, dict[str, Any]] = {}
    for match in TASK_RE.finditer(text):
        task = json.loads(match.group(1))
        task_id = task.get("id")
        if not task_id or task_id in tasks:
            raise WorkerError("shared blackboard contains a missing or duplicate task id")
        tasks[task_id] = task
    messages: dict[str, dict[str, Any]] = {}
    for match in MESSAGE_RE.finditer(text):
        message = json.loads(match.group(1))
        message_id = message.get("id")
        if message_id:
            messages[message_id] = message
    return {"tasks": tasks, "messages": messages, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def dependencies_satisfied(task: dict[str, Any], states: dict[str, dict[str, Any]]) -> bool:
    for dependency in task.get("dependencies", []):
        text = str(dependency)
        if "independent" in text.lower() or "独立" in text:
            continue
        for dependency_id in TASK_ID_RE.findall(text):
            actual = states.get(dependency_id, {}).get("state")
            expected = [state for state in ("ACCEPTED", "REVIEW_PENDING", "IN_PROGRESS") if state in text]
            if expected:
                if actual not in expected:
                    return False
            elif actual != "ACCEPTED":
                return False
    return True


def select_task(run: dict[str, Any]) -> tuple[dict[str, Any] | None, Path | None]:
    board = board_snapshot()
    states = board["tasks"]
    task_id = run.get("task_id")
    if task_id:
        board_task = states.get(task_id)
        if not board_task:
            raise WorkerError(f"task is not registered in the shared blackboard: {task_id}")
        path = ROOT / str(board_task.get("spec_path", ""))
        if not path.is_file():
            raise WorkerError(f"task specification is missing: {task_id}")
        task = load_json(path)
        executor = board_task.get("executor_role", task.get("owner"))
        if executor != run.get("role"):
            raise WorkerError(f"task executor {executor} does not match run role {run.get('role')}")
        if board_task.get("state") not in ELIGIBLE_TASK_STATES:
            raise WorkerError(f"task {task_id} is not executable from state {board_task.get('state')}")
        if not dependencies_satisfied(task, states):
            raise WorkerError(f"task dependencies are not satisfied: {task_id}")
        return task, path
    # Scheduled Codex jobs are supervisory checks, not implicit development
    # dispatches.  A Codex development task must be explicitly identified.
    if run.get("role") == "codex":
        return None, None
    candidates = []
    for board_task in states.values():
        path = ROOT / str(board_task.get("spec_path", ""))
        if not path.is_file():
            continue
        try:
            task = load_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        state = board_task.get("state")
        if (board_task.get("executor_role", task.get("owner")) == run.get("role")
                and state in ELIGIBLE_TASK_STATES
                and dependencies_satisfied(task, states)):
            candidates.append((state != "IN_PROGRESS", str(task.get("priority", "P9")),
                               STATE_RANK[state], str(task.get("id")), task, path))
    if not candidates:
        return None, None
    _, _, _, _, task, path = min(candidates, key=lambda candidate: candidate[:4])
    return task, path


def prompt_for(run: dict[str, Any], task: dict[str, Any] | None, task_path: Path | None) -> str:
    heartbeat_id = f"HB-{safe_name(run['run_id'])}"
    role = run["role"]
    board_instructions = (
        f"The single shared Blackboard is {BLACKBOARD}. Read it completely before acting. "
        f"Never edit it directly. All writes must use {ROOT / 'bin' / 'blackboardctl.py'} as actor {role}; "
        f"the {TOKEN_ENV[role]} role token is already present in your process environment. "
    )
    receipt = (
        "At the end, emit one JSON object under key neuralife_worker_result with "
        "commit, test, tokens_in, tokens_out, cost, provider, model, effort, and session_id. "
        "Do not claim success without actual command evidence."
    )
    if task is None:
        return (
            f"Neuralife scheduled job {run['job_id']} for role {run['role']}. "
            + board_instructions
            + "There is no actionable development task for this run. Perform only the job's evidence/status review; "
            "do not modify game source. Append exactly one structured Blackboard message with id "
            f"{heartbeat_id}, from {role} to codex, task_id SYSTEM-CYCLE, h_module H00, and concrete read/status evidence. "
            "For the receipt use commit=NOT_APPLICABLE_BLACKBOARD_HEARTBEAT and test="
            f"\"blackboard read and message {heartbeat_id} recorded\". "
            + receipt
        )
    return (
        f"Execute Neuralife task {task['id']} from immutable specification {task_path}.\n"
        f"Work only in: {task.get('workdir')}\n"
        f"Specification SHA256: {sha256(task_path)}\n"
        + board_instructions
        + f"Before modifying code, inspect task {task['id']} in the Blackboard. If it is TODO or REWORK, "
        "transition it to IN_PROGRESS with blackboardctl using the current board/task versions. "
        "If it is already IN_PROGRESS, continue it. At the end, transition it yourself to REVIEW_PENDING "
        "with concrete commit/test evidence, or to BLOCKED/FAILED with concrete failure evidence. "
        "Do not leave the task unchanged and do not ask Codex to write your progress for you. "
        "Obey every dependency, forbidden_scope, test, evidence, and acceptance field in the JSON. "
        "No push, merge, dependency installation, Unity upgrade, or unlisted workspace.\n"
        + json.dumps(task, ensure_ascii=False, indent=2)
        + "\n"
        + receipt
    )


def role_token(role: str) -> str:
    env_name = TOKEN_ENV[role]
    existing = os.environ.get(env_name)
    if existing:
        return existing
    if os.name != "nt" or not ROLE_TOKEN_VAULT.is_file():
        raise WorkerError(f"role token is unavailable for {role}")
    powershell = executable("powershell.exe")
    if not powershell:
        raise WorkerError("PowerShell is unavailable for DPAPI role-token decryption")
    # Only the vault path and fixed role key appear in argv.  Plaintext exists
    # solely in this parent process and the launched role process environment.
    key = role.upper()
    script = (
        "$ErrorActionPreference='Stop';"
        "Add-Type -AssemblyName System.Security;"
        f"$v=Get-Content -LiteralPath '{str(ROLE_TOKEN_VAULT).replace("'", "''")}' -Raw|ConvertFrom-Json;"
        f"$h=[string]$v.{key};$b=New-Object byte[] ($h.Length/2);"
        "for($i=0;$i -lt $b.Length;$i++){$b[$i]=[Convert]::ToByte($h.Substring($i*2,2),16)};"
        "$p=[System.Security.Cryptography.ProtectedData]::Unprotect($b,$null,[System.Security.Cryptography.DataProtectionScope]::CurrentUser);"
        "try{[Console]::Out.Write([Text.Encoding]::Unicode.GetString($p).Trim([char]0))}finally{[Array]::Clear($p,0,$p.Length)}"
    )
    proc = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                          text=True, encoding="utf-8", capture_output=True, check=False)
    token = proc.stdout
    if proc.returncode or len(token) < 16:
        detail = hashlib.sha256(proc.stderr.encode("utf-8")).hexdigest()
        raise WorkerError(f"DPAPI role-token decryption failed for {role}; stderr_sha256={detail}")
    return token


def command_for(role: str, cfg: dict[str, Any], prompt: str, workdir: Path, *, inject_token: bool = True) -> tuple[list[str], dict[str, str]]:
    item = cfg["roles"][role]
    if item.get("enabled") is False:
        raise WorkerError(f"worker bridge for {role} is disabled")
    command = executable(item["command"])
    if not command:
        raise WorkerError(f"configured executable is unavailable for {role}: {item['command']}")
    env = dict(os.environ)
    if inject_token:
        env[TOKEN_ENV[role]] = role_token(role)
    if role == "glm":
        launcher = ROOT / "bin" / "launch_zcode_glm.ps1"
        argv = [command, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(launcher),
                "-Prompt", prompt, "-Workdir", str(workdir), "-Mode", "yolo", "-Json"]
    elif role == "deepseek":
        launcher = ROOT / "bin" / "deepseek_headless.mjs"
        argv = [command, str(launcher), prompt]
        env["ELECTRON_RUN_AS_NODE"] = "1"
    elif role == "codex":
        argv = [command, "exec", "--json", "-m", str(item["expected"]["model"]),
                "-c", f'model_reasoning_effort="{item["expected"]["reasoning"]}"',
                "-s", "workspace-write", "--approve-for-me", "-C", str(workdir), prompt]
    else:
        raise WorkerError(f"unsupported worker role: {role}")
    return argv, env


def redacted_argv(argv: list[str], prompt: str) -> list[str]:
    marker = f"<PROMPT {len(prompt.encode('utf-8'))} bytes>"
    return [marker if value == prompt else value for value in argv]


def walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def parse_json_values(text: str) -> list[Any]:
    values = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            values.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return values


def first_key(values: list[Any], keys: tuple[str, ...]) -> Any:
    found = None
    for value in values:
        for obj in walk(value):
            for key in keys:
                candidate = obj.get(key)
                if candidate not in (None, ""):
                    found = candidate
    return found


def parse_receipt(stdout: str) -> dict[str, Any]:
    values = parse_json_values(stdout)
    receipt: dict[str, Any] = {}
    for value in values:
        for obj in walk(value):
            candidate = obj.get("neuralife_worker_result")
            if isinstance(candidate, dict):
                receipt.update(candidate)
    receipt.setdefault("provider", first_key(values, ("providerId", "provider_id", "provider")))
    receipt.setdefault("model", first_key(values, ("modelId", "model_id", "model")))
    receipt.setdefault("effort", first_key(values, ("reasoning_effort", "reasoning", "effort")))
    receipt.setdefault("session_id", first_key(values, ("sessionId", "session_id", "thread_id")))
    for key in ("tokens_in", "tokens_out"):
        try:
            receipt[key] = int(receipt.get(key) or 0)
        except (TypeError, ValueError):
            receipt[key] = 0
    try:
        receipt["cost"] = float(receipt.get("cost") or 0.0)
    except (TypeError, ValueError):
        receipt["cost"] = 0.0
    return receipt


def scheduler_cli(*args: str) -> dict[str, Any]:
    proc = subprocess.run([sys.executable, str(SCHEDULER), "--root", str(ROOT), *args],
                          text=True, encoding="utf-8", capture_output=True, check=False)
    if proc.returncode:
        raise WorkerError(f"scheduler {' '.join(args[:1])} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return json.loads(proc.stdout)


class Heartbeat:
    def __init__(self, run_id: str, interval: float):
        self.run_id, self.interval = run_id, interval
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self.stop.wait(self.interval):
            try:
                scheduler_cli("heartbeat", "--run-id", self.run_id)
            except Exception:
                # Completion still records the process result; stale-session
                # recovery will catch a genuinely broken heartbeat path.
                pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.stop.set()
        self.thread.join(timeout=max(1.0, self.interval))


def record_route(role: str, path: Path) -> None:
    proc = subprocess.run([sys.executable, str(ROUTECHECK), "--root", str(ROOT), "record", "--role", role,
                           "--evidence-file", str(path), "--evidence", "scheduler worker output and receipt"],
                          text=True, encoding="utf-8", capture_output=True, check=False)
    if proc.returncode:
        raise WorkerError(f"route verification failed: {proc.stderr.strip() or proc.stdout.strip()}")


def complete(run_id: str, success: bool, elapsed: float, receipt: dict[str, Any], detail: str) -> dict[str, Any]:
    argv = ["complete", "--run-id", run_id, "--success" if success else "--failure",
            "--duration-seconds", f"{elapsed:.6f}", "--tokens-in", str(receipt.get("tokens_in", 0)),
            "--tokens-out", str(receipt.get("tokens_out", 0)), "--cost", str(receipt.get("cost", 0.0)),
            "--result", detail]
    if receipt.get("commit"):
        argv.extend(["--commit", str(receipt["commit"])])
    if receipt.get("test"):
        argv.extend(["--test", str(receipt["test"])])
    return scheduler_cli(*argv)


def blackboard_write_verified(before: dict[str, Any], after: dict[str, Any], run: dict[str, Any], task: dict[str, Any] | None) -> tuple[bool, str]:
    role = run["role"]
    if task is not None:
        task_id = str(task["id"])
        old = before["tasks"].get(task_id)
        new = after["tasks"].get(task_id)
        if not old or not new:
            return False, f"task {task_id} disappeared from shared blackboard"
        if new.get("last_actor") != role:
            return False, f"task {task_id} last_actor is not {role}"
        if int(new.get("version", 0)) <= int(old.get("version", 0)):
            return False, f"task {task_id} version did not advance"
        if new.get("state") not in TERMINAL_WORKER_STATES:
            return False, f"task {task_id} ended worker run in non-review state {new.get('state')}"
        return True, f"task {task_id} -> {new.get('state')} by {role}"
    heartbeat_id = f"HB-{safe_name(run['run_id'])}"
    message = after["messages"].get(heartbeat_id)
    if heartbeat_id in before["messages"]:
        return False, f"heartbeat message already existed: {heartbeat_id}"
    if not message or message.get("from") != role:
        return False, f"role did not append required heartbeat message {heartbeat_id}"
    return True, f"heartbeat message {heartbeat_id} recorded by {role}"


def run_one(run_id: str) -> dict[str, Any]:
    require_production_gate()
    cfg = worker_config()
    run = read_run(run_id)
    if run.get("status") not in {"QUEUED", "RUNNING"}:
        raise WorkerError(f"run cannot be executed from {run.get('status')}")
    task, task_path = select_task(run)
    workdir = Path(task.get("workdir")) if task else ROOT
    if not workdir.is_dir():
        raise WorkerError(f"workdir does not exist: {workdir}")
    board_before = board_snapshot()
    prompt = prompt_for(run, task, task_path)
    argv, env = command_for(run["role"], cfg, prompt, workdir)
    if run.get("status") == "QUEUED":
        scheduler_cli("claim", "--run-id", run_id)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stem = safe_name(run_id)
    stdout_path, stderr_path = EVIDENCE / f"{stem}.stdout.jsonl", EVIDENCE / f"{stem}.stderr.log"
    started_at, started = now(), time.monotonic()
    timeout = float(cfg.get("timeout_seconds", 21600))
    try:
        with Heartbeat(run_id, float(cfg.get("heartbeat_seconds", 30))):
            proc = subprocess.run(argv, cwd=str(workdir), env=env, text=True, encoding="utf-8", errors="replace",
                                  capture_output=True, timeout=timeout, check=False)
        stdout_path.write_text(proc.stdout, encoding="utf-8")
        stderr_path.write_text(proc.stderr, encoding="utf-8")
        receipt = parse_receipt(proc.stdout)
        board_after = board_snapshot()
        board_ok, board_detail = blackboard_write_verified(board_before, board_after, run, task)
        expected = cfg["roles"][run["role"]]["expected"]
        route_ok = all(expected.get(k) is None or receipt.get("effort" if k == "reasoning" else k) == expected.get(k)
                       for k in ("provider", "model", "reasoning"))
        required = bool(receipt.get("session_id") and receipt.get("commit") and receipt.get("test"))
        status_ok = proc.returncode == 0 and route_ok and required and board_ok
        route_evidence = {
            "role": run["role"], "provider": receipt.get("provider"), "model": receipt.get("model"),
            "effort": receipt.get("effort"), "session_id": receipt.get("session_id"),
            "task_id": task.get("id") if task else run.get("task_id") or run["job_id"],
            "started_at": started_at, "ended_at": now(), "status": "SUCCEEDED" if status_ok else "FAILED",
            "failure": None if status_ok else {"exit_code": proc.returncode, "route_ok": route_ok,
                                                 "required_receipt": required, "blackboard_write_ok": board_ok,
                                                 "blackboard_detail": board_detail},
            "session_created_for_task": receipt.get("session_created_for_task"),
            "goal_reused": receipt.get("goal_reused"),
            "stdout": {"path": str(stdout_path), "sha256": sha256(stdout_path)},
            "stderr": {"path": str(stderr_path), "sha256": sha256(stderr_path)},
        }
        route_path = EVIDENCE / f"{stem}.route.json"
        route_path.write_text(json.dumps(route_evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if status_ok:
            record_route(run["role"], route_path)
        detail = json.dumps({"exit_code": proc.returncode, "route_ok": route_ok, "required_receipt": required,
                             "blackboard_write_ok": board_ok, "blackboard_detail": board_detail,
                             "route_evidence": str(route_path.relative_to(ROOT))}, ensure_ascii=False)
        result = complete(run_id, status_ok, time.monotonic() - started, receipt, detail)
        return {"status": "SUCCEEDED" if status_ok else "FAILED", "run_id": run_id,
                "route_evidence": str(route_path), "scheduler": result}
    except subprocess.TimeoutExpired as exc:
        receipt = {"tokens_in": 0, "tokens_out": 0, "cost": 0.0}
        result = complete(run_id, False, time.monotonic() - started, receipt, f"worker timeout after {timeout}s: {exc}")
        return {"status": "FAILED", "run_id": run_id, "scheduler": result}
    except Exception as exc:
        receipt = {"tokens_in": 0, "tokens_out": 0, "cost": 0.0}
        try:
            result = complete(run_id, False, time.monotonic() - started, receipt, f"{type(exc).__name__}: {exc}")
        except Exception:
            raise
        return {"status": "FAILED", "run_id": run_id, "scheduler": result, "error": str(exc)}


def cmd_doctor(_args: argparse.Namespace) -> dict[str, Any]:
    cfg = worker_config()
    roles = {}
    for role, item in cfg["roles"].items():
        status = "DISABLED" if item.get("enabled") is False else (
            "READY" if executable(item["command"]) else "MISSING")
        roles[role] = {"status": status,
                       "command": item["command"], "expected": item["expected"]}
    scheduler_cfg, scheduler_runtime = scheduler_state()
    required = scheduler_cfg.get("required_roles", [])
    optional = scheduler_cfg.get("optional_roles", [])
    enabled_optional = scheduler_cfg.get("optional_roles_enabled", [])
    profile_ok = set(required) == {"codex", "glm", "deepseek"} and "chrome" in optional
    ready = all(item["status"] in {"READY", "DISABLED"} for item in roles.values())
    return {"status": "READY_DORMANT" if ready and profile_ok else "BLOCKED", "roles": roles,
            "profile": scheduler_cfg.get("profile"), "required_roles": required, "optional_roles": optional,
            "optional_roles_enabled": enabled_optional, "profile_ok": profile_ok,
            "scheduler_enabled": scheduler_cfg.get("enabled"), "scheduler_status": scheduler_runtime.get("status"),
            "formal_gate_present": (ROOT / "state" / "start_gate.json").is_file(), "external_model_called": False}


def cmd_dry_run(args: argparse.Namespace) -> dict[str, Any]:
    cfg = worker_config()
    run = read_run(args.run_id)
    task, task_path = select_task(run)
    workdir = Path(task.get("workdir")) if task else ROOT
    prompt = prompt_for(run, task, task_path)
    argv, _ = command_for(run["role"], cfg, prompt, workdir, inject_token=False)
    return {"status": "DRY_RUN", "run_id": args.run_id, "role": run["role"],
            "task_id": task.get("id") if task else None, "argv": redacted_argv(argv, prompt),
            "external_model_called": False}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("doctor")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("dry-run")
    p.add_argument("--run-id", required=True)
    p.set_defaults(func=cmd_dry_run)
    p = sub.add_parser("run")
    p.add_argument("--run-id", required=True)
    p.set_defaults(func=lambda args: run_one(args.run_id))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        set_root(args.root)
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status") not in {"FAILED", "BLOCKED"} else 3
    except (WorkerError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
