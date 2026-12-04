#!/usr/bin/env python3
"""Atomic, role-aware controller for the Neuralife shared blackboard.

The Markdown file is the only shared human/agent reading surface.  Internal
metadata is embedded in comments so that every mutation can be performed from
one locked, versioned source without a second canonical state file.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
import secrets
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "blackboard.md"
LOCK = ROOT / "state" / "blackboard.lock"
AUDIT = ROOT / "logs" / "audit" / "blackboard.jsonl"
SNAPSHOTS = ROOT / "snapshots"
ROLE_AUTH = ROOT / "state" / "role_auth.json"
TASK_SPECS = ROOT / "state" / "task_specs"
TRANSACTIONS = ROOT / "state" / "blackboard_transactions"
HISTORY = ROOT / "history"


def set_root(root: str | Path) -> None:
    """Point all artifacts at a deployment or isolated test root."""
    global ROOT, BOARD, LOCK, AUDIT, SNAPSHOTS, ROLE_AUTH, TASK_SPECS, TRANSACTIONS, HISTORY
    ROOT = Path(root).resolve()
    BOARD = ROOT / "blackboard.md"
    LOCK = ROOT / "state" / "blackboard.lock"
    AUDIT = ROOT / "logs" / "audit" / "blackboard.jsonl"
    SNAPSHOTS = ROOT / "snapshots"
    ROLE_AUTH = ROOT / "state" / "role_auth.json"
    TASK_SPECS = ROOT / "state" / "task_specs"
    TRANSACTIONS = ROOT / "state" / "blackboard_transactions"
    HISTORY = ROOT / "history"


META_RE = re.compile(r"<!-- BLACKBOARD_META (\{.*?\}) -->")
TASK_RE = re.compile(r"<!-- TASK (\{.*?\}) -->")
MESSAGE_RE = re.compile(r"<!-- MESSAGE (\{.*?\}) -->")
REGION_RE = re.compile(r"<!-- REGION:(00|01|02|03) (START|END) -->")
VIEW_RE = re.compile(r"<!-- BOARD_VIEW:(00|01|02|03) START -->.*?<!-- BOARD_VIEW:\1 END -->", re.DOTALL)

ROLE_REGION = {"codex": {"00", "01"}, "glm": {"02"}, "deepseek": {"03"}, "luna": {"03"}, "chrome": set()}
OWNER_REGION = {"codex": "01", "glm": "02", "deepseek": "03", "luna": "03"}
TOKEN_ENV = {
    "codex": "NEURALIFE_CODEX_TOKEN",
    "glm": "NEURALIFE_GLM_TOKEN",
    "deepseek": "NEURALIFE_DEEPSEEK_TOKEN",
    "luna": "NEURALIFE_LUNA_TOKEN",
    "chrome": "NEURALIFE_CHROME_TOKEN",
}
PRIMARY_FLOW = {
    "TODO": {"READY", "BLOCKED", "CANCELLED", "PAUSED"},
    "READY": {"IN_PROGRESS", "TODO", "BLOCKED", "CANCELLED", "PAUSED"},
    "IN_PROGRESS": {"REVIEW_PENDING", "BLOCKED", "FAILED", "PAUSED", "CANCELLED"},
    "REVIEW_PENDING": {"ACCEPTED", "REWORK", "BLOCKED", "CANCELLED"},
    "REWORK": {"IN_PROGRESS", "BLOCKED", "FAILED", "PAUSED", "CANCELLED"},
    "BLOCKED": {"READY", "IN_PROGRESS", "REWORK", "CANCELLED", "PAUSED"},
    "PAUSED": {"READY", "IN_PROGRESS", "CANCELLED"},
    "FAILED": {"REWORK", "CANCELLED"},
    "ACCEPTED": set(),
    "CANCELLED": set(),
}
TERMINAL_TASK_STATES = {"ACCEPTED", "CANCELLED"}
ACTIVE_TASK_STATES = {"IN_PROGRESS", "REVIEW_PENDING", "REWORK", "BLOCKED", "PAUSED", "FAILED"}
DISPATCH_SOURCES = {"manual_codex_user_dispatch", "scheduler", "migration", "test"}


class BlackboardError(RuntimeError):
    pass


def token_digest(token: str, salt_hex: str, iterations: int = 200_000) -> str:
    return hashlib.pbkdf2_hmac("sha256", token.encode("utf-8"), bytes.fromhex(salt_hex), iterations).hex()


def authenticate(actor: str) -> None:
    if not ROLE_AUTH.exists():
        raise BlackboardError("strict role authentication is not provisioned; run provision-auth first")
    state = json.loads(ROLE_AUTH.read_text(encoding="utf-8"))
    entry = state.get("roles", {}).get(actor)
    if not entry:
        raise BlackboardError(f"no authentication record for role: {actor}")
    token = os.environ.get(TOKEN_ENV[actor], "")
    if not token:
        raise BlackboardError(f"missing role token environment variable: {TOKEN_ENV[actor]}")
    actual = token_digest(token, entry["salt"], entry["iterations"])
    if not hmac.compare_digest(actual, entry["digest"]):
        raise BlackboardError(f"role authentication failed for {actor}")


def cmd_provision_auth(args: argparse.Namespace) -> dict[str, Any]:
    """One-time local provisioning. Plaintext tokens remain only in env vars."""
    if ROLE_AUTH.exists() and not args.force:
        raise BlackboardError("role authentication already provisioned")
    if ROLE_AUTH.exists() and args.force:
        authenticate("codex")
    roles: dict[str, Any] = {}
    for role, env_name in TOKEN_ENV.items():
        token = os.environ.get(env_name, "")
        if len(token) < 16:
            raise BlackboardError(f"{env_name} must contain at least 16 characters")
        salt = secrets.token_hex(16)
        iterations = 200_000
        roles[role] = {"env": env_name, "salt": salt, "iterations": iterations, "digest": token_digest(token, salt, iterations)}
    payload = {"schema": 1, "created_at": now(), "roles": roles, "plaintext_stored": False}
    atomic_write(ROLE_AUTH, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return {"status": "AUTH_PROVISIONED", "path": str(ROLE_AUTH), "roles": sorted(roles), "plaintext_stored": False}


def cmd_enroll_luna(args: argparse.Namespace) -> dict[str, Any]:
    """Enroll a distinct Luna writer token in the existing current-user DPAPI vault."""
    if args.actor != "codex":
        raise BlackboardError("only codex may enroll Luna")
    authenticate("codex")
    vault_path = ROOT / "state" / "role_tokens.dpapi.json"
    if not vault_path.is_file():
        raise BlackboardError("DPAPI role token vault is missing")
    state = json.loads(ROLE_AUTH.read_text(encoding="utf-8"))
    vault = json.loads(vault_path.read_text(encoding="utf-8"))
    existing_cipher = str(vault.get("LUNA", ""))
    if ("luna" in state.get("roles", {}) and len(existing_cipher) % 2 == 0
            and len(existing_cipher) >= 32
            and all(ch in "0123456789abcdefABCDEF" for ch in existing_cipher)):
        return {"status": "ALREADY_ENROLLED", "role": "luna", "plaintext_stored": False}
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise BlackboardError("PowerShell unavailable for DPAPI enrollment")
    token = secrets.token_urlsafe(48)
    script = (
        "$ErrorActionPreference='Stop';Add-Type -AssemblyName System.Security;"
        "$s=[Console]::In.ReadToEnd();$b=[Text.Encoding]::Unicode.GetBytes($s);"
        "try{$p=[Security.Cryptography.ProtectedData]::Protect($b,$null,"
        "[Security.Cryptography.DataProtectionScope]::CurrentUser);"
        "[Console]::Out.Write([Convert]::ToBase64String($p))}"
        "finally{[Array]::Clear($b,0,$b.Length)}"
    )
    proc = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
        input=token, text=True, encoding="utf-8", capture_output=True, check=False,
    )
    if proc.returncode or not proc.stdout.strip():
        raise BlackboardError("Luna DPAPI encryption failed; no role record written")
    salt = secrets.token_hex(16)
    vault["LUNA"] = base64.b64decode(proc.stdout.strip(), validate=True).hex()
    atomic_write(vault_path, json.dumps(vault, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    state.setdefault("roles", {})["luna"] = {
        "env": TOKEN_ENV["luna"], "salt": salt, "iterations": 200_000,
        "digest": token_digest(token, salt, 200_000),
    }
    atomic_write(ROLE_AUTH, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    token = ""
    return {"status": "ENROLLED", "role": "luna", "plaintext_stored": False}


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def json_compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_dirs() -> None:
    for path in (LOCK.parent, AUDIT.parent, SNAPSHOTS, TASK_SPECS, TRANSACTIONS, HISTORY):
        path.mkdir(parents=True, exist_ok=True)


@contextmanager
def exclusive_lock(timeout: float = 10.0, stale_seconds: float = 120.0):
    """Portable exclusive-create lock with stale-owner recovery."""
    ensure_dirs()
    deadline = time.monotonic() + timeout
    payload = json_compact({"pid": os.getpid(), "created_at": now()})
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            break
        except FileExistsError:
            try:
                age = time.time() - LOCK.stat().st_mtime
                if age > stale_seconds:
                    LOCK.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise BlackboardError(f"lock timeout: {LOCK}")
            time.sleep(0.03)
    try:
        yield
    finally:
        LOCK.unlink(missing_ok=True)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def append_audit(record: dict[str, Any]) -> None:
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json_compact(record) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    if "to_version" in record and (ROOT / "boards" / "catalog.json").is_file():
        try:
            from render_program_boards import render
            render(ROOT, read_board())
        except Exception as exc:
            # The canonical write has already committed. Keep the task result truthful
            # and leave a repairable trace if a derived view cannot be refreshed.
            failed = ROOT / "logs" / "audit" / "program_view_refresh_failures.jsonl"
            failed.parent.mkdir(parents=True, exist_ok=True)
            with failed.open("a", encoding="utf-8") as stream:
                stream.write(json_compact({"timestamp": now(), "op_id": record.get("op_id"),
                                          "to_version": record["to_version"], "error": str(exc)}) + "\n")


def recover_prepared_transactions() -> list[str]:
    """Finish or roll back abandoned batch transactions while holding LOCK."""
    recovered: list[str] = []
    if not TRANSACTIONS.exists():
        return recovered
    raw_board = BOARD.read_text(encoding="utf-8") if BOARD.exists() else ""
    board_hash = sha256_text(raw_board)
    try:
        validate_board(raw_board)
        board_task_ids = {task["id"] for _match, task in task_objects(raw_board)}
    except (BlackboardError, json.JSONDecodeError):
        return recovered
    for path in sorted(TRANSACTIONS.glob("*.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("status") != "PREPARED":
            continue
        op_id = manifest.get("op_id", path.stem)
        if manifest.get("board_sha256") == board_hash:
            audit_already_present = False
            if AUDIT.exists():
                audit_already_present = any(
                    json.loads(line).get("op_id") == op_id
                    for line in AUDIT.read_text(encoding="utf-8").splitlines() if line.strip()
                )
            if not audit_already_present:
                append_audit({
                    "timestamp": now(), "actor": "codex", "op_id": op_id,
                    "action": "recover_batch_commit", "recovery": "audit_after_commit",
                    "to_version": manifest.get("to_version"), "task_ids": manifest.get("task_ids", []),
                })
            manifest.update(status="COMMITTED_RECOVERED", recovered_at=now())
        else:
            for spec_path in manifest.get("spec_paths", []):
                candidate = (ROOT / spec_path).resolve()
                if TASK_SPECS.resolve() not in candidate.parents:
                    continue
                task_id = Path(spec_path).name.split(".v", 1)[0]
                if task_id not in board_task_ids:
                    candidate.unlink(missing_ok=True)
            append_audit({
                "timestamp": now(), "actor": "codex", "op_id": op_id,
                "action": "recover_batch_rollback", "recovery": "removed_uncommitted_specs",
                "from_version": manifest.get("from_version"), "task_ids": manifest.get("task_ids", []),
            })
            manifest.update(status="ROLLED_BACK_RECOVERED", recovered_at=now())
        atomic_write(path, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        recovered.append(op_id)
    return recovered


def initial_board() -> str:
    meta = {
        "schema": 1,
        "version": 1,
        "created_at": now(),
        "updated_at": now(),
        "last_actor": "codex",
        "last_op_id": "init",
        "applied_ops": ["init"],
    }
    return f"""# Neuralife 高自由度虚拟手协作黑板

> 状态：`M0_INIT_PARTIAL/BLOCKED_ON_EXTERNAL_ACCEPTANCE`；外部模型、Chrome 与真实工作区链路尚未完成验收。
> 本文件是唯一共享阅读面。禁止直接编辑，所有写入必须经过 `bin/blackboardctl.py`。

<!-- BLACKBOARD_META {json_compact(meta)} -->

<!-- REGION:00 START -->
## 00 总目标与计划（仅 Codex 可写）

- 长期目标：建立可接入 VR、Unity、Qt、BCI、EMG 与未来机器人系统的高自由度虚拟手通用底座。
- H01 解剖与人体模型；H02 高自由度控制；H03 真实手追踪；H04 三维姿态与运动重建。
- H05 重定向/FK/IK；H06 腕臂与全身协同；H07 稳定性/遮挡恢复；H08 精确物理接触。
- H09 抓握与灵巧操作；H10 手内操作；H11 双手协作；H12 精细输入与十指打字。
- H13 VR/MR 交互；H14 BCI/EMG 多模态解码；H15 共享控制与高自由度生成。
- H16 具身感与多模态反馈；H17 游戏/康复范式；H18 系统工程、机器人与扩展。
- 成熟度：L0–L6，调研/文档不自动提升工程成熟度，L6 不自动等于临床有效。
- 初始化阶段 M0 独立于并且不占用冻结的工程阶段 P0–P7；正式开发阶段映射必须另行验收。
- 当前门禁：`M0_INIT_PARTIAL/BLOCKED_ON_EXTERNAL_ACCEPTANCE`；不得启动正式 72 小时周期。
- 详细路线图：`CAPABILITY_MATRIX.md`；唯一当前规范：`CURRENT_SPEC.md`。
<!-- REGION:00 END -->

<!-- REGION:01 START -->
## 01 Codex

### 目标
- 建立、审核和维护协作机制；负责最终验收与集成。

### 正在做
- 机制初始化验收。

### 已完成
- 尚无正式开发任务。

### 交互
- 初始化记录见审计日志。
<!-- REGION:01 END -->

<!-- REGION:02 START -->
## 02 GLM

### 目标
- 等待 Codex 派发工程与应用任务。

### 正在做
- 无。

### 已完成
- 无。

### 交互
- 无。
<!-- REGION:02 END -->

<!-- REGION:03 START -->
## 03 DeepSeek

### 目标
- 等待 Codex 派发算法、科学研究与独立审查任务。

### 正在做
- 无。

### 已完成
- 无。

### 交互
- 无。
<!-- REGION:03 END -->
"""


def parse_meta(text: str) -> dict[str, Any]:
    match = META_RE.search(text)
    if not match:
        raise BlackboardError("missing BLACKBOARD_META")
    try:
        meta = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise BlackboardError(f"invalid BLACKBOARD_META: {exc}") from exc
    if not isinstance(meta.get("version"), int):
        raise BlackboardError("metadata version must be an integer")
    return meta


def validate_board(text: str) -> None:
    parse_meta(text)
    markers = REGION_RE.findall(text)
    expected = [(r, e) for r in ("00", "01", "02", "03") for e in ("START", "END")]
    if markers != expected:
        raise BlackboardError(f"region markers invalid or reordered: {markers}")
    for match in TASK_RE.finditer(text):
        task = json.loads(match.group(1))
        required = {"id", "owner", "state", "version", "spec_version"}
        if not required.issubset(task):
            raise BlackboardError(f"task missing fields: {required - set(task)}")
    for match in MESSAGE_RE.finditer(text):
        json.loads(match.group(1))


def read_board() -> str:
    if not BOARD.exists():
        raise BlackboardError("blackboard not initialized; run init")
    text = BOARD.read_text(encoding="utf-8")
    validate_board(text)
    return text


def replace_meta(text: str, meta: dict[str, Any]) -> str:
    return META_RE.sub(f"<!-- BLACKBOARD_META {json_compact(meta)} -->", text, count=1)


def region_bounds(text: str, region: str) -> tuple[int, int]:
    start_marker = f"<!-- REGION:{region} START -->"
    end_marker = f"<!-- REGION:{region} END -->"
    start = text.index(start_marker) + len(start_marker)
    end = text.index(end_marker, start)
    return start, end


def replace_region(text: str, region: str, body: str) -> str:
    if REGION_RE.search(body) or META_RE.search(body):
        raise BlackboardError("region content may not contain control markers")
    start, end = region_bounds(text, region)
    old_body = text[start:end]
    old_tasks = [m.group(0) for m in TASK_RE.finditer(old_body)]
    new_tasks = [m.group(0) for m in TASK_RE.finditer(body)]
    old_messages = [m.group(0) for m in MESSAGE_RE.finditer(old_body)]
    new_messages = [m.group(0) for m in MESSAGE_RE.finditer(body)]
    if old_tasks != new_tasks or old_messages != new_messages:
        raise BlackboardError("region replacement may not add, delete, reorder, or modify structured TASK/MESSAGE history")
    clean = "\n" + body.strip() + "\n"
    return text[:start] + clean + text[end:]


def append_to_region(text: str, region: str, line: str) -> str:
    _start, end = region_bounds(text, region)
    return text[:end].rstrip() + "\n\n" + line.strip() + "\n" + text[end:]


def _task_line(task: dict[str, Any]) -> str:
    checked = "x" if task["state"] in TERMINAL_TASK_STATES else " "
    source = task.get("source", "legacy")
    return (
        f'- [{checked}] `{task["id"]}` — **{task["state"]}**; '
        f'task v{task["version"]}; spec v{task["spec_version"]}; '
        f'owner `{task["owner"]}`; executor `{task.get("executor_role", task["owner"])}`; source `{source}`'
    )


def _message_line(message: dict[str, Any]) -> str:
    return (
        f'- `{message["id"]}` **{message["state"]}** {message["from"]} → {message["to"]}; '
        f'task `{message["task_id"]}`; {message["severity"]}; {message.get("recommendation", "")}'
    )


def render_view(region: str, tasks: list[dict[str, Any]], messages: list[dict[str, Any]]) -> str:
    if region == "00":
        state_counts = {state: sum(task["state"] == state for task in tasks) for state in sorted({task["state"] for task in tasks})}
        state_text = ", ".join(f"{state}={count}" for state, count in state_counts.items()) or "无任务"
        dispatch_count = sum(task.get("source") == "manual_codex_user_dispatch" for task in tasks)
        return f"""<!-- BOARD_VIEW:00 START -->
### 全局台账摘要（由机器状态自动同步）

- 任务总数：{len(tasks)}；人工 Codex/用户派发：{dispatch_count}；交互消息：{len(messages)}。
- 状态计数：{state_text}。
<!-- BOARD_VIEW:00 END -->"""
    owned = [task for task in tasks if OWNER_REGION.get(task.get("owner")) == region]
    region_messages = [message for message in messages if OWNER_REGION.get(message.get("from")) == region]
    ready = [task for task in owned if task["state"] == "READY"]
    todo = [task for task in owned if task["state"] == "TODO"]
    active = [task for task in owned if task["state"] in ACTIVE_TASK_STATES]
    done = [task for task in owned if task["state"] in TERMINAL_TASK_STATES]

    def lines(values: list[dict[str, Any]]) -> str:
        return "\n".join(_task_line(value) for value in values) if values else "- （无）"

    message_lines = "\n".join(_message_line(value) for value in region_messages) if region_messages else "- （无）"
    return f"""<!-- BOARD_VIEW:{region} START -->
### 任务台账（由机器状态自动同步）

#### 可立即执行（READY）
{lines(ready)}

#### 待办
{lines(todo)}

#### 正在做 / 待处理
{lines(active)}

#### 已完成 / 已关闭
{lines(done)}

### 交互（由机器状态自动同步）
{message_lines}
<!-- BOARD_VIEW:{region} END -->"""


def sync_human_views(text: str) -> str:
    """Regenerate human-readable role views from structured records."""
    tasks = [task for _match, task in task_objects(text)]
    messages = [json.loads(match.group(1)) for match in MESSAGE_RE.finditer(text)]
    for region in ("00", "01", "02", "03"):
        view = render_view(region, tasks, messages)
        start, end = region_bounds(text, region)
        body = text[start:end]
        pattern = rf"<!-- BOARD_VIEW:{region} START -->.*?<!-- BOARD_VIEW:{region} END -->"
        if re.search(pattern, body, re.DOTALL):
            body = re.sub(pattern, view, body, count=1, flags=re.DOTALL)
            text = text[:start] + body + text[end:]
        else:
            text = text[:end].rstrip() + "\n\n" + view + "\n" + text[end:]
    return text


def human_views_consistent(text: str) -> bool:
    tasks = [task for _match, task in task_objects(text)]
    messages = [json.loads(match.group(1)) for match in MESSAGE_RE.finditer(text)]
    return all(render_view(region, tasks, messages) in text for region in ("00", "01", "02", "03"))


def make_snapshot(text: str, prefix: str = "blackboard") -> Path:
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    meta = parse_meta(text)
    prefix = re.sub(r"[^A-Za-z0-9_.-]", "_", prefix).strip(".") or "snapshot"
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S.%f")
    path = SNAPSHOTS / f"{prefix}.v{meta['version']}.{stamp}.{uuid.uuid4().hex[:8]}.md"
    atomic_write(path, text)
    return path


def commit_mutation(
    *,
    actor: str,
    op_id: str,
    action: str,
    expected_version: int | None,
    transform: Callable[[str, dict[str, Any]], str],
    retry_conflicts: int = 0,
    audit_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if actor not in ROLE_REGION:
        raise BlackboardError(f"unknown actor: {actor}")
    authenticate(actor)
    attempts = 0
    while True:
        with exclusive_lock():
            recover_prepared_transactions()
            old = read_board()
            old_meta = parse_meta(old)
            if op_id in old_meta.get("applied_ops", []):
                return {"status": "IDEMPOTENT_REPLAY", "version": old_meta["version"], "op_id": op_id}
            if expected_version is not None and old_meta["version"] != expected_version:
                if attempts < retry_conflicts:
                    expected_version = old_meta["version"]
                    attempts += 1
                    continue
                raise BlackboardError(
                    f"version conflict: expected {expected_version}, actual {old_meta['version']}"
                )
            changed = transform(old, old_meta)
            if changed == old:
                raise BlackboardError("mutation produced no change")
            changed = sync_human_views(changed)
            applied = list(old_meta.get("applied_ops", []))[-999:] + [op_id]
            new_meta = dict(old_meta)
            new_meta.update(
                version=old_meta["version"] + 1,
                updated_at=now(),
                last_actor=actor,
                last_op_id=op_id,
                applied_ops=applied,
            )
            changed = replace_meta(changed, new_meta)
            validate_board(changed)
            snapshot = make_snapshot(old)
            atomic_write(BOARD, changed)
            record = {
                "timestamp": now(),
                "actor": actor,
                "op_id": op_id,
                "action": action,
                "from_version": old_meta["version"],
                "to_version": new_meta["version"],
                "before_sha256": sha256_text(old),
                "after_sha256": sha256_text(changed),
                "snapshot": str(snapshot.relative_to(ROOT)),
            }
            if audit_extra:
                record.update(audit_extra)
            append_audit(record)
            return {"status": "APPLIED", "version": new_meta["version"], "op_id": op_id, "snapshot": str(snapshot)}


def cmd_init(args: argparse.Namespace) -> dict[str, Any]:
    ensure_dirs()
    with exclusive_lock():
        if BOARD.exists():
            authenticate("codex")
        if BOARD.exists() and not args.force:
            text = read_board()
            return {"status": "ALREADY_INITIALIZED", "version": parse_meta(text)["version"]}
        if BOARD.exists():
            make_snapshot(BOARD.read_text(encoding="utf-8"), prefix="pre_force_init")
        text = sync_human_views(initial_board())
        validate_board(text)
        atomic_write(BOARD, text)
        append_audit({"timestamp": now(), "actor": "codex", "op_id": "init", "action": "init", "to_version": 1, "sha256": sha256_text(text)})
        return {"status": "INITIALIZED", "version": 1, "path": str(BOARD)}


def cmd_status(_args: argparse.Namespace) -> dict[str, Any]:
    text = read_board()
    meta = parse_meta(text)
    tasks = [json.loads(m.group(1)) for m in TASK_RE.finditer(text)]
    messages = [json.loads(m.group(1)) for m in MESSAGE_RE.finditer(text)]
    scheduler_path = ROOT / "state" / "scheduler.json"
    scheduler = None
    if scheduler_path.exists():
        try:
            runtime = json.loads(scheduler_path.read_text(encoding="utf-8"))
            scheduler = {
                "status": runtime.get("status", "UNKNOWN"),
                "started_at": runtime.get("formal_cycle_started_at"),
                "deadline": runtime.get("formal_cycle_deadline"),
                "usage": runtime.get("usage", {}),
            }
        except (OSError, json.JSONDecodeError) as exc:
            scheduler = {"status": "ERROR", "error": str(exc)}
    formal_state = "NOT_STARTED"
    if scheduler and scheduler.get("started_at"):
        formal_state = scheduler.get("status", "UNKNOWN")
    return {
        "status": "OK",
        "path": str(BOARD),
        "version": meta["version"],
        "sha256": sha256_text(text),
        "human_projection_consistent": human_views_consistent(text),
        "tasks": len(tasks),
        "batch_tasks": sum(t.get("source") == "manual_codex_user_dispatch" for t in tasks),
        "messages": len(messages),
        "task_states": {state: sum(t["state"] == state for t in tasks) for state in sorted({t["state"] for t in tasks})},
        "formal_cycle": {"state": formal_state, "scheduler": scheduler or {"status": "NOT_INITIALIZED"}},
        "strict_auth": "PROVISIONED" if ROLE_AUTH.exists() else "BLOCKED_NOT_PROVISIONED",
    }


def cmd_update_region(args: argparse.Namespace) -> dict[str, Any]:
    if args.region not in ROLE_REGION.get(args.actor, set()):
        raise BlackboardError(f"actor {args.actor} may not update region {args.region}")
    body = Path(args.content_file).read_text(encoding="utf-8") if args.content_file else args.content
    if not body:
        raise BlackboardError("empty region content")
    return commit_mutation(
        actor=args.actor,
        op_id=args.op_id,
        action="update_region",
        expected_version=args.expected_version,
        retry_conflicts=args.retry_conflicts,
        transform=lambda text, _meta: replace_region(text, args.region, body),
        audit_extra={"region": args.region},
    )


def task_objects(text: str) -> list[tuple[re.Match[str], dict[str, Any]]]:
    return [(m, json.loads(m.group(1))) for m in TASK_RE.finditer(text)]


TASK_REQUIRED_PATHS = (
    "id", "h_module", "phase", "owner", "spec_version", "priority", "problem", "current_code",
    "dependencies", "workdir", "git_baseline", "targets.files", "targets.classes", "targets.functions",
    "change_plan.add", "change_plan.modify", "change_plan.preserve", "algorithm.method", "algorithm.rationale",
    "io.inputs", "io.outputs", "data_contract.coordinates", "data_contract.units", "data_contract.provenance",
    "data_contract.permissions", "steps", "edge_cases", "experiments", "tests.unit", "tests.integration",
    "tests.visual", "metrics", "reproduce_commands", "artifacts", "deliverables", "acceptance",
    "downstream_dependencies", "rollback", "forbidden_scope",
)

TASK_STRING_PATHS = {
    "id", "h_module", "phase", "owner", "priority", "problem", "current_code", "workdir", "git_baseline",
    "algorithm.method", "algorithm.rationale",
}
TASK_ARRAY_PATHS = set(TASK_REQUIRED_PATHS) - TASK_STRING_PATHS - {"spec_version"}


def nested_value(value: dict[str, Any], dotted: str) -> Any:
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(dotted)
        current = current[part]
    return current


def validate_task_spec(spec: dict[str, Any]) -> None:
    failures = []
    for path in TASK_REQUIRED_PATHS:
        try:
            value = nested_value(spec, path)
        except KeyError:
            failures.append(f"{path}: missing")
            continue
        if value is None or value == "" or value == [] or value == {}:
            failures.append(f"{path}: empty")
            continue
        if path in TASK_STRING_PATHS and not isinstance(value, str):
            failures.append(f"{path}: must be string")
        if path in TASK_ARRAY_PATHS and not isinstance(value, list):
            failures.append(f"{path}: must be non-empty array")
    if not isinstance(spec.get("spec_version"), int) or spec.get("spec_version", 0) < 1:
        failures.append("spec_version: must be integer >= 1")
    if spec.get("owner") not in OWNER_REGION:
        failures.append("owner: must be codex, glm, or deepseek")
    if not re.fullmatch(r"(?:H(0[1-9]|1[0-8])|S(0[1-9]|1[0-2])|A(0[1-9]|1[0-8])|B(0[1-9]|1[0-9]|2[01])|C(0[1-9]|1[0-8]))", str(spec.get("h_module", ""))):
        failures.append("h_module: must be H01..H18, S01..S12, A01..A18, B01..B21, or C01..C18")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", str(spec.get("id", ""))):
        failures.append("id: use only A-Z, a-z, 0-9, dot, underscore, hyphen")
    if failures:
        raise BlackboardError("task specification gate failed: " + "; ".join(failures))


def enforce_program_admission(module: str, target_state: str, root: Path | None = None) -> None:
    """Fail closed when a user-paused direction is being opened for execution."""
    if target_state not in {"READY", "IN_PROGRESS"} or not module.startswith(("B", "C")):
        return
    catalog_path = (root or ROOT) / "boards" / "catalog.json"
    if not catalog_path.is_file():
        return  # Legacy/temp deployments without the four-board catalog.
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    direction = catalog.get("boards", {}).get(module[0], {})
    if direction.get("admission") != "CURRENT_DEVELOPMENT_FOCUS":
        raise BlackboardError(f"{module[0]} direction is not open for task execution: {direction.get('admission', 'UNSPECIFIED')}")


def cmd_add_task(args: argparse.Namespace) -> dict[str, Any]:
    if args.actor != "codex":
        raise BlackboardError("only codex may dispatch tasks")
    if args.owner not in OWNER_REGION:
        raise BlackboardError("task owner must be codex, glm, or deepseek")
    spec_source = Path(args.spec_file)
    spec_bytes = spec_source.read_bytes()
    spec = json.loads(spec_bytes.decode("utf-8"))
    validate_task_spec(spec)
    if spec["owner"] != args.owner or spec["id"] != args.task_id:
        raise BlackboardError("CLI owner/task-id must match specification")
    return cmd_register_batch(
        argparse.Namespace(
            actor=args.actor, op_id=args.op_id, expected_version=args.expected_version,
            retry_conflicts=getattr(args, "retry_conflicts", 0), tasks_dir=str(spec_source.parent),
            pattern=spec_source.name, skip_existing=False,
            source=getattr(args, "source", "manual_codex_user_dispatch"),
        )
    )


def _load_registration_spec(path: Path, source: str) -> tuple[dict[str, Any], bytes, Path, dict[str, Any]]:
    spec_bytes = path.read_bytes()
    spec = json.loads(spec_bytes.decode("utf-8"))
    validate_task_spec(spec)
    spec_rel = Path("state") / "task_specs" / f"{spec['id']}.v{spec['spec_version']}.json"
    initial_state = str(spec.get("initial_state", "TODO"))
    if initial_state not in {"READY", "TODO", "BLOCKED"}:
        raise BlackboardError(f"unsupported initial_state for {spec['id']}: {initial_state}")
    enforce_program_admission(spec["h_module"], initial_state)
    task = {
        "id": spec["id"], "owner": spec["owner"], "state": initial_state, "version": 1,
        "spec_version": spec["spec_version"], "h_module": spec["h_module"], "phase": spec["phase"],
        "priority": spec["priority"], "spec_path": spec_rel.as_posix(),
        "spec_sha256": hashlib.sha256(spec_bytes).hexdigest(), "updated_at": now(), "source": source,
    }
    return spec, spec_bytes, spec_rel, task


def cmd_register_batch(args: argparse.Namespace) -> dict[str, Any]:
    """Register a set of task specs with the board replacement as commit point."""
    if args.actor != "codex":
        raise BlackboardError("only codex may register a task batch")
    if args.source not in DISPATCH_SOURCES:
        raise BlackboardError(f"unsupported dispatch source: {args.source}")
    authenticate(args.actor)
    source_dir = Path(args.tasks_dir).resolve()
    if not source_dir.is_dir():
        raise BlackboardError(f"tasks directory not found: {source_dir}")
    paths = sorted(source_dir.glob(args.pattern))
    if not paths:
        raise BlackboardError("batch contains no task specifications")
    loaded = [_load_registration_spec(path, args.source) for path in paths]
    ids = [task["id"] for _spec, _data, _rel, task in loaded]
    if len(ids) != len(set(ids)):
        raise BlackboardError("batch contains duplicate task ids")

    with exclusive_lock():
        recover_prepared_transactions()
        old = read_board()
        old_meta = parse_meta(old)
        if args.op_id in old_meta.get("applied_ops", []):
            return {"status": "IDEMPOTENT_REPLAY", "version": old_meta["version"], "op_id": args.op_id}
        if old_meta["version"] != args.expected_version:
            raise BlackboardError(f"version conflict: expected {args.expected_version}, actual {old_meta['version']}")
        existing_tasks = {task["id"]: task for _match, task in task_objects(old)}
        overlap = sorted(set(existing_tasks).intersection(ids))
        if overlap:
            if not getattr(args, "skip_existing", False):
                raise BlackboardError("task ids already registered: " + ", ".join(overlap))
            by_id = {task["id"]: item for item in loaded for task in (item[3],)}
            for task_id in overlap:
                _spec, data, rel, _task = by_id[task_id]
                registered = existing_tasks[task_id]
                if registered.get("spec_path") != rel.as_posix() or registered.get("spec_sha256") != hashlib.sha256(data).hexdigest():
                    raise BlackboardError(f"existing task differs from batch specification: {task_id}")
            loaded = [item for item in loaded if item[3]["id"] not in existing_tasks]
            ids = [task["id"] for _spec, _data, _rel, task in loaded]
            if not loaded:
                return {"status": "NO_NEW_TASKS", "version": old_meta["version"], "op_id": args.op_id, "task_count": 0, "skipped": overlap}
        for _spec, data, rel, _task in loaded:
            target = ROOT / rel
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
                raise BlackboardError(f"immutable task specification conflict: {rel.as_posix()}")

        changed = old
        for _spec, _data, _rel, task in loaded:
            changed = append_to_region(changed, OWNER_REGION[task["owner"]], f"<!-- TASK {json_compact(task)} -->")
        changed = sync_human_views(changed)
        new_meta = dict(old_meta)
        new_meta.update(
            version=old_meta["version"] + 1, updated_at=now(), last_actor=args.actor,
            last_op_id=args.op_id, applied_ops=list(old_meta.get("applied_ops", []))[-999:] + [args.op_id],
        )
        changed = replace_meta(changed, new_meta)
        validate_board(changed)

        transaction = TRANSACTIONS / f"{args.op_id}.json"
        manifest = {
            "schema": 1, "status": "PREPARED", "op_id": args.op_id, "created_at": now(),
            "from_version": old_meta["version"], "to_version": new_meta["version"], "task_ids": ids,
            "board_sha256": sha256_text(changed),
            "spec_paths": [rel.as_posix() for _spec, _data, rel, _task in loaded],
        }
        atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        snapshot = make_snapshot(old)
        created: list[Path] = []
        try:
            for _spec, data, rel, _task in loaded:
                target = ROOT / rel
                if not target.exists():
                    atomic_write(target, data.decode("utf-8"))
                    try:
                        target.chmod(0o444)
                    except OSError:
                        pass
                    created.append(target)
            atomic_write(BOARD, changed)
            append_audit({
                "timestamp": now(), "actor": args.actor, "op_id": args.op_id, "action": "register_batch",
                "source": args.source, "task_ids": ids, "task_count": len(ids),
                "from_version": old_meta["version"], "to_version": new_meta["version"],
                "before_sha256": sha256_text(old), "after_sha256": sha256_text(changed),
                "snapshot": str(snapshot.relative_to(ROOT)),
            })
            manifest.update(status="COMMITTED", committed_at=now())
            atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        except Exception:
            if BOARD.exists() and BOARD.read_text(encoding="utf-8") == old:
                for target in created:
                    target.unlink(missing_ok=True)
                manifest.update(status="ROLLED_BACK", rolled_back_at=now())
                atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            raise
        return {"status": "APPLIED", "version": new_meta["version"], "op_id": args.op_id, "task_count": len(ids), "task_ids": ids, "source": args.source}


def cmd_version_task_spec(args: argparse.Namespace) -> dict[str, Any]:
    """Atomically point a non-terminal task at its next immutable spec."""
    if args.actor != "codex":
        raise BlackboardError("only codex may version task specifications")
    if not args.evidence.strip():
        raise BlackboardError("version-task-spec requires non-empty evidence")
    spec_source = Path(args.spec_file)
    spec_bytes = spec_source.read_bytes()
    spec = json.loads(spec_bytes.decode("utf-8"))
    validate_task_spec(spec)
    authenticate(args.actor)

    with exclusive_lock():
        recover_prepared_transactions()
        old = read_board()
        old_meta = parse_meta(old)
        if args.op_id in old_meta.get("applied_ops", []):
            return {"status": "IDEMPOTENT_REPLAY", "version": old_meta["version"], "op_id": args.op_id}
        if old_meta["version"] != args.expected_version:
            raise BlackboardError(f"version conflict: expected {args.expected_version}, actual {old_meta['version']}")

        hits = [(match, task) for match, task in task_objects(old) if task["id"] == args.task_id]
        if len(hits) != 1:
            raise BlackboardError(f"expected exactly one task {args.task_id}, found {len(hits)}")
        match, current = hits[0]
        if current["version"] != args.expected_task_version:
            raise BlackboardError(
                f"task version conflict for {args.task_id}: expected {args.expected_task_version}, actual {current['version']}"
            )
        if current["state"] not in {"TODO", "BLOCKED", "REWORK", "PAUSED"}:
            raise BlackboardError(
                f"task specification may only be versioned in TODO, BLOCKED or REWORK; actual {current['state']}"
            )
        if spec["id"] != current["id"] or spec["owner"] != current["owner"]:
            raise BlackboardError("versioned specification must preserve task id and owner")
        if spec["h_module"] != current["h_module"]:
            raise BlackboardError("versioned specification must preserve h_module")
        expected_spec_version = current["spec_version"] + 1
        if spec["spec_version"] != expected_spec_version:
            raise BlackboardError(
                f"spec_version must advance exactly once: expected {expected_spec_version}, actual {spec['spec_version']}"
            )

        old_spec_path = (ROOT / current["spec_path"]).resolve()
        if ROOT.resolve() not in old_spec_path.parents or not old_spec_path.exists():
            raise BlackboardError(f"immutable task specification missing or outside root: {current['spec_path']}")
        old_spec_bytes = old_spec_path.read_bytes()
        if hashlib.sha256(old_spec_bytes).hexdigest() != current.get("spec_sha256"):
            raise BlackboardError(f"immutable task specification hash mismatch for {args.task_id}")
        validate_task_spec(json.loads(old_spec_bytes.decode("utf-8")))

        spec_rel = Path("state") / "task_specs" / f"{spec['id']}.v{spec['spec_version']}.json"
        target = ROOT / spec_rel
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(spec_bytes).hexdigest():
            raise BlackboardError(f"immutable task specification conflict: {spec_rel.as_posix()}")

        updated = dict(current)
        updated.update(
            spec_version=spec["spec_version"],
            spec_path=spec_rel.as_posix(),
            spec_sha256=hashlib.sha256(spec_bytes).hexdigest(),
            phase=spec["phase"],
            priority=spec["priority"],
            version=current["version"] + 1,
            updated_at=now(),
            last_actor=args.actor,
            evidence=args.evidence,
        )
        changed = old[:match.start()] + f"<!-- TASK {json_compact(updated)} -->" + old[match.end():]
        changed = sync_human_views(changed)
        new_meta = dict(old_meta)
        new_meta.update(
            version=old_meta["version"] + 1,
            updated_at=now(),
            last_actor=args.actor,
            last_op_id=args.op_id,
            applied_ops=list(old_meta.get("applied_ops", []))[-999:] + [args.op_id],
        )
        changed = replace_meta(changed, new_meta)
        validate_board(changed)

        transaction = TRANSACTIONS / f"{args.op_id}.json"
        manifest = {
            "schema": 1,
            "status": "PREPARED",
            "op_id": args.op_id,
            "created_at": now(),
            "from_version": old_meta["version"],
            "to_version": new_meta["version"],
            "task_id": args.task_id,
            "from_spec_version": current["spec_version"],
            "to_spec_version": spec["spec_version"],
            "board_sha256": sha256_text(changed),
            "spec_path": spec_rel.as_posix(),
        }
        atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        snapshot = make_snapshot(old)
        created = False
        try:
            if not target.exists():
                atomic_write(target, spec_bytes.decode("utf-8"))
                try:
                    target.chmod(0o444)
                except OSError:
                    pass
                created = True
            atomic_write(BOARD, changed)
            append_audit({
                "timestamp": now(), "actor": args.actor, "op_id": args.op_id,
                "action": "version_task_spec", "task_id": args.task_id,
                "from_task_version": current["version"], "to_task_version": updated["version"],
                "from_spec_version": current["spec_version"], "to_spec_version": spec["spec_version"],
                "from_version": old_meta["version"], "to_version": new_meta["version"],
                "before_sha256": sha256_text(old), "after_sha256": sha256_text(changed),
                "snapshot": str(snapshot.relative_to(ROOT)), "evidence": args.evidence,
            })
            manifest.update(status="COMMITTED", committed_at=now())
            atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        except Exception:
            if BOARD.exists() and BOARD.read_text(encoding="utf-8") == old:
                if created:
                    target.unlink(missing_ok=True)
                manifest.update(status="ROLLED_BACK", rolled_back_at=now())
                atomic_write(transaction, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            raise
        return {
            "status": "APPLIED", "version": new_meta["version"], "op_id": args.op_id,
            "task_id": args.task_id, "task_version": updated["version"],
            "spec_version": spec["spec_version"], "spec_path": spec_rel.as_posix(),
            "snapshot": str(snapshot),
        }


def cmd_delegate_task(args: argparse.Namespace) -> dict[str, Any]:
    """Assign an executor without rewriting the historical task owner or spec."""
    if args.actor != "codex":
        raise BlackboardError("only codex may delegate a task")
    if not args.evidence.strip():
        raise BlackboardError("delegation requires evidence")

    def transform(text: str, _meta: dict[str, Any]) -> str:
        hits = [(m, task) for m, task in task_objects(text) if task["id"] == args.task_id]
        if len(hits) != 1:
            raise BlackboardError(f"expected exactly one task {args.task_id}, found {len(hits)}")
        match, task = hits[0]
        if task["version"] != args.expected_task_version:
            raise BlackboardError(f"task version conflict: expected {args.expected_task_version}, actual {task['version']}")
        if task["owner"] != "deepseek" or task["state"] in TERMINAL_TASK_STATES:
            raise BlackboardError("only nonterminal historical DeepSeek tasks may be delegated to Luna")
        spec_path = (ROOT / task["spec_path"]).resolve()
        if ROOT.resolve() not in spec_path.parents or not spec_path.is_file():
            raise BlackboardError("immutable task specification missing or outside root")
        spec_bytes = spec_path.read_bytes()
        if hashlib.sha256(spec_bytes).hexdigest() != task.get("spec_sha256"):
            raise BlackboardError("immutable task specification hash mismatch")
        validate_task_spec(json.loads(spec_bytes.decode("utf-8")))
        task["executor_role"] = "luna"
        task["delegation_evidence"] = args.evidence
        task["version"] += 1
        task["updated_at"] = now()
        task["last_actor"] = "codex"
        return text[:match.start()] + f"<!-- TASK {json_compact(task)} -->" + text[match.end():]

    return commit_mutation(
        actor=args.actor, op_id=args.op_id, action="delegate_task",
        expected_version=args.expected_version, retry_conflicts=args.retry_conflicts,
        transform=transform, audit_extra={"task_id": args.task_id, "executor_role": "luna"},
    )


def cmd_transition_task(args: argparse.Namespace) -> dict[str, Any]:
    if args.to_state not in PRIMARY_FLOW:
        raise BlackboardError(f"unknown state: {args.to_state}")

    def transform(text: str, _meta: dict[str, Any]) -> str:
        hits = [(m, task) for m, task in task_objects(text) if task["id"] == args.task_id]
        if len(hits) != 1:
            raise BlackboardError(f"expected exactly one task {args.task_id}, found {len(hits)}")
        match, task = hits[0]
        spec_path = (ROOT / task["spec_path"]).resolve()
        if ROOT.resolve() not in spec_path.parents or not spec_path.exists():
            raise BlackboardError(f"immutable task specification missing or outside root: {task['spec_path']}")
        spec_bytes = spec_path.read_bytes()
        actual_spec_hash = hashlib.sha256(spec_bytes).hexdigest()
        if actual_spec_hash != task.get("spec_sha256"):
            raise BlackboardError(f"immutable task specification hash mismatch for {args.task_id}")
        validate_task_spec(json.loads(spec_bytes.decode("utf-8")))
        enforce_program_admission(task["h_module"], args.to_state)
        executor = task.get("executor_role", task["owner"])
        if args.actor != "codex" and executor != args.actor:
            raise BlackboardError(f"actor {args.actor} is not the delegated executor for {args.task_id}")
        if args.actor == "luna" and task["state"] == "PAUSED":
            raise BlackboardError("Luna cannot claim a PAUSED task; codex must release it under an authorized cycle")
        if args.to_state == "READY" and task["state"] == "TODO" and args.actor != "codex":
            raise BlackboardError("only codex may release TODO to READY")
        if args.to_state == "ACCEPTED" and args.actor != "codex":
            raise BlackboardError("only codex may mark ACCEPTED")
        if args.to_state == "ACCEPTED" and not args.evidence.strip():
            raise BlackboardError("ACCEPTED requires non-empty acceptance evidence")
        if args.to_state == "CANCELLED" and args.actor != "codex":
            raise BlackboardError("only codex may mark CANCELLED")
        if task["version"] != args.expected_task_version:
            raise BlackboardError(
                f"task version conflict: expected {args.expected_task_version}, actual {task['version']}"
            )
        if args.to_state not in PRIMARY_FLOW.get(task["state"], set()):
            raise BlackboardError(f"invalid transition: {task['state']} -> {args.to_state}")
        task["state"] = args.to_state
        task["version"] += 1
        task["updated_at"] = now()
        task["last_actor"] = args.actor
        if args.evidence:
            task["evidence"] = args.evidence
        return text[: match.start()] + f"<!-- TASK {json_compact(task)} -->" + text[match.end() :]

    return commit_mutation(
        actor=args.actor,
        op_id=args.op_id,
        action="transition_task",
        expected_version=args.expected_version,
        retry_conflicts=args.retry_conflicts,
        transform=transform,
        audit_extra={"task_id": args.task_id, "to_state": args.to_state},
    )


def cmd_append_message(args: argparse.Namespace) -> dict[str, Any]:
    if args.actor == "chrome":
        raise BlackboardError("Chrome is read-only and may not write the blackboard")
    message = {
        "id": args.message_id,
        "from": args.actor,
        "to": args.to,
        "task_id": args.task_id,
        "h_module": args.h_module,
        "timestamp": now(),
        "version": 1,
        "severity": args.severity,
        "evidence": args.evidence,
        "recommendation": args.recommendation,
        "state": "OPEN",
    }

    def transform(text: str, _meta: dict[str, Any]) -> str:
        existing = [json.loads(m.group(1))["id"] for m in MESSAGE_RE.finditer(text)]
        if args.message_id in existing:
            raise BlackboardError(f"duplicate message id: {args.message_id}")
        return append_to_region(text, OWNER_REGION[args.actor], f"<!-- MESSAGE {json_compact(message)} -->")

    return commit_mutation(
        actor=args.actor,
        op_id=args.op_id,
        action="append_message",
        expected_version=args.expected_version,
        retry_conflicts=args.retry_conflicts,
        transform=transform,
        audit_extra={"message_id": args.message_id, "to": args.to},
    )


def cmd_transition_message(args: argparse.Namespace) -> dict[str, Any]:
    allowed = {
        "OPEN": {"ACKNOWLEDGED"},
        "ACKNOWLEDGED": {"RESOLVED"},
        "RESOLVED": {"VERIFIED"},
        "VERIFIED": set(),
    }
    if args.to_state not in allowed:
        raise BlackboardError(f"unknown message state: {args.to_state}")

    def transform(text: str, _meta: dict[str, Any]) -> str:
        hits = []
        for match in MESSAGE_RE.finditer(text):
            message = json.loads(match.group(1))
            if message["id"] == args.message_id:
                hits.append((match, message))
        if len(hits) != 1:
            raise BlackboardError(f"expected exactly one message {args.message_id}, found {len(hits)}")
        match, message = hits[0]
        if args.actor == "chrome":
            raise BlackboardError("Chrome is read-only and may not write the blackboard")
        if message["state"] == "OPEN" and args.actor != message["to"]:
            raise BlackboardError("only the recipient may acknowledge an open message")
        if message["state"] == "ACKNOWLEDGED" and args.actor not in {message["from"], message["to"], "codex"}:
            raise BlackboardError("sender, recipient, or Codex must resolve the message")
        if message["state"] == "RESOLVED" and args.actor != "codex":
            raise BlackboardError("only Codex may verify a resolved message")
        if args.to_state not in allowed[message["state"]]:
            raise BlackboardError(f"invalid message transition: {message['state']} -> {args.to_state}")
        message["state"] = args.to_state
        message["version"] += 1
        message["updated_at"] = now()
        message["last_actor"] = args.actor
        if args.evidence:
            message["transition_evidence"] = args.evidence
        return text[: match.start()] + f"<!-- MESSAGE {json_compact(message)} -->" + text[match.end() :]

    return commit_mutation(
        actor=args.actor,
        op_id=args.op_id,
        action="transition_message",
        expected_version=args.expected_version,
        retry_conflicts=args.retry_conflicts,
        transform=transform,
        audit_extra={"message_id": args.message_id, "to_state": args.to_state},
    )


def cmd_supersede_terminal_messages(args: argparse.Namespace) -> dict[str, Any]:
    """Close stale OPEN instructions attached to terminal tasks without faking recipient acknowledgement."""
    if args.actor != "codex":
        raise BlackboardError("only codex may administratively supersede terminal-task messages")
    if not args.evidence.strip():
        raise BlackboardError("superseding terminal-task messages requires non-empty evidence")
    changed_ids: list[str] = []

    def transform(text: str, _meta: dict[str, Any]) -> str:
        changed_ids.clear()
        terminal_ids = {
            task["id"]
            for _match, task in task_objects(text)
            if task["state"] in TERMINAL_TASK_STATES
        }

        def replace(match: re.Match[str]) -> str:
            message = json.loads(match.group(1))
            if message["state"] != "OPEN" or message.get("task_id") not in terminal_ids:
                return match.group(0)
            message["state"] = "SUPERSEDED"
            message["version"] += 1
            message["updated_at"] = now()
            message["last_actor"] = "codex"
            message["transition_evidence"] = args.evidence
            changed_ids.append(message["id"])
            return f"<!-- MESSAGE {json_compact(message)} -->"

        updated = MESSAGE_RE.sub(replace, text)
        if not changed_ids:
            raise BlackboardError("no OPEN messages are attached to terminal tasks")
        return updated

    result = commit_mutation(
        actor=args.actor,
        op_id=args.op_id,
        action="supersede_terminal_messages",
        expected_version=args.expected_version,
        retry_conflicts=args.retry_conflicts,
        transform=transform,
        audit_extra={"to_state": "SUPERSEDED", "scope": "terminal_tasks"},
    )
    result["message_count"] = len(changed_ids)
    result["message_ids"] = list(changed_ids)
    return result


def cmd_snapshot(args: argparse.Namespace) -> dict[str, Any]:
    if args.actor != "codex":
        raise BlackboardError("only codex may create manual snapshots")
    authenticate(args.actor)
    with exclusive_lock():
        text = read_board()
        path = make_snapshot(text, prefix=args.label)
        append_audit({"timestamp": now(), "actor": args.actor, "op_id": args.op_id, "action": "snapshot", "version": parse_meta(text)["version"], "snapshot": str(path.relative_to(ROOT))})
        return {"status": "SNAPSHOT_CREATED", "path": str(path), "version": parse_meta(text)["version"]}


def cmd_recover(args: argparse.Namespace) -> dict[str, Any]:
    if args.actor != "codex":
        raise BlackboardError("only codex may recover the blackboard")
    source_path = Path(args.snapshot).resolve()
    if SNAPSHOTS.resolve() not in source_path.parents:
        raise BlackboardError("recovery source must be inside snapshots/")
    source = source_path.read_text(encoding="utf-8")
    validate_board(source)
    authenticate(args.actor)
    with exclusive_lock():
        recover_prepared_transactions()
        raw = BOARD.read_text(encoding="utf-8") if BOARD.exists() else ""
        corrupt_path = None
        try:
            validate_board(raw)
            current_meta = parse_meta(raw)
            if current_meta["version"] != args.expected_version:
                raise BlackboardError(f"version conflict: expected {args.expected_version}, actual {current_meta['version']}")
            snapshot = make_snapshot(raw)
            current_version = current_meta["version"]
        except BlackboardError as exc:
            if "version conflict" in str(exc):
                raise
            current_version = args.expected_version
            stamp = datetime.now().strftime("%Y%m%dT%H%M%S.%f")
            corrupt_path = HISTORY / f"corrupt-blackboard.{stamp}.{uuid.uuid4().hex[:8]}.md"
            atomic_write(corrupt_path, raw)
            snapshot = None
        restored_meta = parse_meta(source)
        restored_meta.update(
            version=current_version + 1, updated_at=now(), last_actor=args.actor, last_op_id=args.op_id,
            applied_ops=list(restored_meta.get("applied_ops", []))[-999:] + [args.op_id],
        )
        restored = sync_human_views(replace_meta(source, restored_meta))
        validate_board(restored)
        atomic_write(BOARD, restored)
        append_audit({
            "timestamp": now(), "actor": args.actor, "op_id": args.op_id, "action": "recover",
            "from_version": current_version, "to_version": current_version + 1,
            "recovered_from": str(source_path.relative_to(ROOT)),
            "preserved_corrupt": str(corrupt_path.relative_to(ROOT)) if corrupt_path else None,
            "snapshot": str(snapshot.relative_to(ROOT)) if snapshot else None,
            "after_sha256": sha256_text(restored),
        })
        return {"status": "APPLIED", "version": current_version + 1, "op_id": args.op_id, "preserved_corrupt": str(corrupt_path) if corrupt_path else None}


def add_common_mutation(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, choices=sorted(ROLE_REGION))
    parser.add_argument("--op-id", required=True)
    parser.add_argument("--expected-version", required=True, type=int)
    parser.add_argument("--retry-conflicts", type=int, default=0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="agent_ops deployment root (global option, before subcommand)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("status")
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("provision-auth")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_provision_auth)
    p = sub.add_parser("enroll-luna")
    p.add_argument("--actor", required=True, choices=("codex",))
    p.set_defaults(func=cmd_enroll_luna)

    p = sub.add_parser("update-region")
    add_common_mutation(p)
    p.add_argument("--region", required=True, choices=("00", "01", "02", "03"))
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--content")
    group.add_argument("--content-file")
    p.set_defaults(func=cmd_update_region)

    p = sub.add_parser("add-task")
    add_common_mutation(p)
    p.add_argument("--task-id", required=True)
    p.add_argument("--owner", required=True, choices=sorted(OWNER_REGION))
    p.add_argument("--spec-file", required=True)
    p.add_argument("--source", default="manual_codex_user_dispatch", choices=sorted(DISPATCH_SOURCES))
    p.set_defaults(func=cmd_add_task)

    p = sub.add_parser("register-batch")
    add_common_mutation(p)
    p.add_argument("--tasks-dir", required=True)
    p.add_argument("--pattern", default="*.json")
    p.add_argument("--skip-existing", action="store_true", help="skip only byte-identical tasks already registered")
    p.add_argument("--source", default="manual_codex_user_dispatch", choices=sorted(DISPATCH_SOURCES))
    p.set_defaults(func=cmd_register_batch)

    p = sub.add_parser("version-task-spec")
    add_common_mutation(p)
    p.add_argument("--task-id", required=True)
    p.add_argument("--expected-task-version", required=True, type=int)
    p.add_argument("--spec-file", required=True)
    p.add_argument("--evidence", required=True)
    p.set_defaults(func=cmd_version_task_spec)

    p = sub.add_parser("transition-task")
    add_common_mutation(p)
    p.add_argument("--task-id", required=True)
    p.add_argument("--expected-task-version", required=True, type=int)
    p.add_argument("--to-state", required=True, choices=sorted(PRIMARY_FLOW))
    p.add_argument("--evidence", default="")
    p.set_defaults(func=cmd_transition_task)

    p = sub.add_parser("delegate-task")
    add_common_mutation(p)
    p.add_argument("--task-id", required=True)
    p.add_argument("--expected-task-version", required=True, type=int)
    p.add_argument("--evidence", required=True)
    p.set_defaults(func=cmd_delegate_task)

    p = sub.add_parser("append-message")
    add_common_mutation(p)
    p.add_argument("--message-id", required=True)
    p.add_argument("--to", required=True, choices=("codex", "glm", "deepseek", "luna", "chrome"))
    p.add_argument("--task-id", required=True)
    p.add_argument("--h-module", required=True)
    p.add_argument("--severity", default="INFO", choices=("INFO", "WARNING", "ERROR", "CRITICAL"))
    p.add_argument("--evidence", required=True)
    p.add_argument("--recommendation", required=True)
    p.set_defaults(func=cmd_append_message)

    p = sub.add_parser("transition-message")
    add_common_mutation(p)
    p.add_argument("--message-id", required=True)
    p.add_argument("--to-state", required=True, choices=("ACKNOWLEDGED", "RESOLVED", "VERIFIED"))
    p.add_argument("--evidence", default="")
    p.set_defaults(func=cmd_transition_message)

    p = sub.add_parser("supersede-terminal-messages")
    add_common_mutation(p)
    p.add_argument("--evidence", required=True)
    p.set_defaults(func=cmd_supersede_terminal_messages)

    p = sub.add_parser("snapshot")
    p.add_argument("--actor", required=True, choices=sorted(ROLE_REGION))
    p.add_argument("--op-id", required=True)
    p.add_argument("--label", default="manual")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("recover")
    add_common_mutation(p)
    p.add_argument("--snapshot", required=True)
    p.set_defaults(func=cmd_recover)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        set_root(args.root)
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (BlackboardError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
