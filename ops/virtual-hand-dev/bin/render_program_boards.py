#!/usr/bin/env python3
"""Render S/A/B/C read-only views from the one atomic Blackboard task registry."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from pathlib import Path


TASK_RE = re.compile(r"<!-- TASK (\{.*?\}) -->")
META_RE = re.compile(r"<!-- BLACKBOARD_META (\{.*?\}) -->")
ACTIVE = ("IN_PROGRESS", "REVIEW_PENDING", "REWORK", "READY", "BLOCKED", "PAUSED", "FAILED")
BOARD_ORDER = ("S", "A", "B", "C")


def digest(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read_catalog(root: Path) -> dict:
    data = json.loads((root / "boards" / "catalog.json").read_text(encoding="utf-8"))
    if set(data["boards"]) != set(BOARD_ORDER):
        raise ValueError("catalog must contain exactly S/A/B/C")
    all_modules = [row[0] for board in data["boards"].values() for row in board["modules"]]
    if len(all_modules) != len(set(all_modules)):
        raise ValueError("duplicate module ID in catalog")
    expected_modules = {"S": 12, "A": 18, "B": 21, "C": 18}
    for board_id, board in data["boards"].items():
        if board.get("admission") not in {"SHARED_SUPPORT_ONLY", "CURRENT_DEVELOPMENT_FOCUS", "PAUSED_BY_USER"}:
            raise ValueError(f"invalid admission for {board_id}")
        expected = {f"{board_id}{i:02d}" for i in range(1, expected_modules[board_id] + 1)}
        actual = {row[0] for row in board["modules"]}
        if actual != expected:
            raise ValueError(f"incomplete or unexpected {board_id} modules: {sorted(actual ^ expected)}")
        for row in board["modules"]:
            if len(row) != 4 or not re.fullmatch(rf"{board_id}\d\d", row[0]):
                raise ValueError(f"invalid module row for {board_id}: {row}")
    legacy = data["legacy_module_map"]
    if set(legacy) != {f"H{i:02d}" for i in range(1, 19)}:
        raise ValueError("legacy H01-H18 map is incomplete")
    if any(module not in set(all_modules) or not module.startswith("A") for module in legacy.values()):
        raise ValueError("legacy H module must map to an A module")
    return data


def parse_board(board_text: str) -> tuple[dict, list[dict]]:
    match = META_RE.search(board_text)
    if not match:
        raise ValueError("canonical Blackboard has no metadata")
    meta = json.loads(match.group(1))
    tasks = [json.loads(match.group(1)) for match in TASK_RE.finditer(board_text)]
    ids = [task["id"] for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("canonical Blackboard contains duplicate task IDs")
    return meta, tasks


def primary(task: dict, catalog: dict) -> tuple[str, str]:
    module = str(task.get("h_module", ""))
    if module in catalog["legacy_module_map"]:
        return "A", catalog["legacy_module_map"][module]
    if module[:1] in BOARD_ORDER and module in {
        row[0] for row in catalog["boards"][module[0]]["modules"]
    }:
        return module[0], module
    raise ValueError(f"unmapped canonical task {task['id']} with module {module}")


def render_one(board_id: str, board: dict, board_text: str, catalog: dict,
               tasks: list[dict], version: int) -> str:
    module_by_task = {task["id"]: primary(task, catalog)[1] for task in tasks}
    here = [task for task in tasks if primary(task, catalog)[0] == board_id]
    states = Counter(task["state"] for task in here)
    by_module: dict[str, list[dict]] = defaultdict(list)
    for task in here:
        by_module[module_by_task[task["id"]]].append(task)
    lines = [
        f"# {board_id} · {board['title']} Blackboard", "",
        "> 由唯一共享任务源 ../blackboard.md 生成；本文件是只读视图。状态和领取必须通过原角色网关写入共享 Blackboard。", "",
        f"- 源版本：v{version}；源 SHA-256：`{digest(board_text)}`。",
        f"- 方向开放状态：**{board['admission']}**。PAUSED_BY_USER 禁止 READY 登记及领取；共享黑板正式周期门禁仍独立生效。",
        f"- 本方向正式任务：{len(here)}；" + ", ".join(f"{state} {states[state]}" for state in
            ("ACCEPTED", "IN_PROGRESS", "REVIEW_PENDING", "REWORK", "READY", "TODO", "BLOCKED", "PAUSED", "FAILED", "CANCELLED") if states[state]) + "。",
        "- 模块规划不是任务登记或功能验收；未进入正式任务池的模块不能自动领取。", "",
        "## 开发对象与归口", "", board["objective"], "",
        f"**代码归口：** {board['code_ownership']}", "",
        f"**算法任务：** {board['algorithm_focus']}", "",
        f"**应用场景：** {board['applications']}", "",
        "## 功能模块与正式任务", "",
        "| 模块 | 能力 | 范围 | 优先级 | 正式任务 | 已验收 | 当前可执行 |", "| --- | --- | --- | --- | ---: | ---: | ---: |",
    ]
    for module_id, name, scope, priority in board["modules"]:
        group = by_module[module_id]
        lines.append(f"| {module_id} | {name} | {scope} | {priority} | {len(group)} | "
                     f"{sum(t['state']=='ACCEPTED' for t in group)} | {sum(t['state']=='READY' for t in group)} |")
    lines += ["", "## 阶段性交付门", "", "| 里程碑 | 目标交付 | 当前裁决 |", "| --- | --- | --- |"]
    for milestone_id, label in board["milestones"]:
        lines.append(f"| {milestone_id} | {label} | 未单独验收；按任务与实际测试证据裁决 |")
    lines += ["", "## 当前任务队列", "", "| 状态 | 优先级 | 任务 ID | 模块 | 负责人 | 规格 |", "| --- | --- | --- | --- | --- | --- |"]
    queued = sorted((t for t in here if t["state"] in ACTIVE and board["admission"] != "PAUSED_BY_USER"),
                    key=lambda t: (ACTIVE.index(t["state"]), t["priority"], t["id"]))
    for task in queued:
        lines.append(f"| {task['state']} | {task['priority']} | {task['id']} | {module_by_task[task['id']]} | "
                     f"{task['owner']} | ../{task['spec_path']} |")
    if not queued:
        reason = "方向暂停；已登记 PAUSED 任务见下表" if board["admission"] == "PAUSED_BY_USER" else "尚无活跃任务；已登记 TODO 见下表"
        lines.append(f"| — | — | {reason} | — | — | — |")
    lines += ["", "## 全量正式任务索引", "", "| 任务 ID | 模块 | 负责人 | 状态 | 规格版本 |", "| --- | --- | --- | --- | ---: |"]
    for task in sorted(here, key=lambda t: t["id"]):
        lines.append(f"| {task['id']} | {module_by_task[task['id']]} | {task['owner']} | {task['state']} | {task['spec_version']} |")
    if not here:
        lines.append("| — | — | — | 尚无正式任务 | — |")
    lines += ["", "## 跨方向应用", "", "| 方向 | 应用 | 研究闭环 |", "| --- | --- | --- |"]
    for participants, name, objective in catalog["cross_board_applications"]:
        if board_id in participants:
            lines.append(f"| {participants} | {name} | {objective} |")
    lines += ["", "## 证据边界与操作", "",
              "- 同一任务 ID 只在一个方向的正式任务索引出现；其他方向只能引用依赖，不重复登记或计算完成数。",
              "- 软件仿真、数据回放、真实设备、人体与临床证据分级验收；规划和通过单元测试不等于真机或临床验证。",
              "- 原子领取与状态更新使用 ../bin/codex-blackboard.ps1、glm-blackboard.ps1 或 deepseek-blackboard.ps1；并发版本冲突必须重读重试。",
              "- 正式周期仍遵循共享 Blackboard 的 SAFE_STOP、预算、路由和用户授权边界。", ""]
    return "\n".join(lines)


def generated(root: Path, board_text: str) -> tuple[dict[str, str], str]:
    catalog = read_catalog(root)
    meta, tasks = parse_board(board_text)
    contents = {f"{board_id}_BLACKBOARD.md": render_one(board_id, catalog["boards"][board_id],
                board_text, catalog, tasks, meta["version"]) for board_id in BOARD_ORDER}
    manifest = {
        "schema": 1, "canonical_board": "../blackboard.md", "board_version": meta["version"],
        "board_sha256": digest(board_text), "task_count": len(tasks),
        "tasks_by_board": {board_id: sum(primary(task, catalog)[0] == board_id for task in tasks)
                           for board_id in BOARD_ORDER},
        "view_sha256": {name: digest(body) for name, body in contents.items()},
    }
    return contents, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def atomic_write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
        tmp = Path(stream.name)
    os.replace(tmp, path)


def render(root: Path, board_text: str) -> dict:
    contents, manifest = generated(root, board_text)
    for name, body in contents.items():
        atomic_write(root / "boards" / name, body)
    # Last write is the commit marker for this coherent four-view snapshot.
    atomic_write(root / "boards" / "manifest.json", manifest)
    return json.loads(manifest)


def check(root: Path, board_text: str) -> dict:
    contents, manifest = generated(root, board_text)
    expected = {**contents, "manifest.json": manifest}
    mismatches = [name for name, body in expected.items()
                  if not (root / "boards" / name).is_file() or
                  (root / "boards" / name).read_text(encoding="utf-8") != body]
    return {"status": "CURRENT" if not mismatches else "STALE", "mismatches": mismatches,
            "board_version": json.loads(manifest)["board_version"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    # Validate canonical projection using the existing controller before reading task objects.
    import blackboardctl
    blackboardctl.set_root(root)
    board_text = blackboardctl.read_board()
    result = check(root, board_text) if args.check else render(root, board_text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not args.check or result["status"] == "CURRENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
