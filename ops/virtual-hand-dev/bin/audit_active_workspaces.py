#!/usr/bin/env python3
"""Audit every active Blackboard task against its declared Git worktree."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any


TASK_RE = re.compile(r"<!-- TASK (\{.*?\}) -->")
META_RE = re.compile(r"<!-- BLACKBOARD_META (\{.*?\}) -->")
ACTIVE_STATES = {"IN_PROGRESS", "REWORK", "READY", "REVIEW_PENDING"}


def run_git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def inspect_workdir(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_dir(),
        "git_ok": False,
        "branch": None,
        "head": None,
        "upstream": None,
        "dirty_entry_count": None,
        "status": "MISSING",
        "error": None,
    }
    if not result["exists"]:
        return result
    inside = run_git(path, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        result.update(status="NOT_GIT", error=(inside.stderr or inside.stdout).strip())
        return result
    head = run_git(path, "rev-parse", "HEAD")
    branch = run_git(path, "branch", "--show-current")
    porcelain = run_git(path, "status", "--porcelain=v1")
    upstream = run_git(path, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if head.returncode or branch.returncode or porcelain.returncode:
        result.update(
            status="GIT_ERROR",
            error=" | ".join(
                value.strip()
                for value in (head.stderr, branch.stderr, porcelain.stderr)
                if value.strip()
            ),
        )
        return result
    dirty_entries=[line for line in porcelain.stdout.splitlines() if line.strip()]
    result.update(
        git_ok=True,
        branch=branch.stdout.strip() or "DETACHED",
        head=head.stdout.strip(),
        upstream=upstream.stdout.strip() if upstream.returncode == 0 else None,
        dirty_entry_count=len(dirty_entries),
        status="OK_CLEAN" if not dirty_entries else "OK_DIRTY",
    )
    return result


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",required=True)
    args=parser.parse_args()
    root=Path(args.root).resolve()
    board_path=root/"blackboard.md"
    board_text=board_path.read_text(encoding="utf-8")
    meta_match=META_RE.search(board_text)
    meta=json.loads(meta_match.group(1)) if meta_match else {}
    tasks=[json.loads(raw) for raw in TASK_RE.findall(board_text)]

    bindings=[]
    for task in tasks:
        if task.get("state") not in ACTIVE_STATES:
            continue
        spec_path=root/str(task.get("spec_path", ""))
        spec=json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.is_file() else {}
        path=Path(str(spec.get("workdir", "")))
        inspected=inspect_workdir(path)
        binding={
            "task_id":task["id"],
            "owner":task["owner"],
            "task_state":task["state"],
            "priority":task.get("priority"),
            "task_version":task.get("version"),
            "declared_workdir":str(path),
            "declared_baseline":spec.get("git_baseline"),
            **inspected,
        }
        binding["ready_violation"] = task["state"] == "READY" and inspected["status"] != "OK_CLEAN"
        bindings.append(binding)

    status_counts=Counter(item["status"] for item in bindings)
    violations=[item["task_id"] for item in bindings if item["ready_violation"]]
    report={
        "schema":1,
        "generated_from":{
            "board":"blackboard.md",
            "board_version":meta.get("version"),
            "board_sha256":hashlib.sha256(board_text.encode("utf-8")).hexdigest(),
        },
        "active_task_count":len(bindings),
        "unique_workdir_count":len({item["path"] for item in bindings}),
        "status_counts":dict(status_counts),
        "ready_violations":violations,
        "bindings":sorted(bindings,key=lambda item:(item["owner"],item["task_state"],item["task_id"])),
    }
    (root/"state"/"active_workspace_audit.json").write_text(
        json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"
    )

    lines=[
        "# 活跃任务工作区审计",
        "",
        f"- Blackboard：v{meta.get('version')}；活跃任务 {len(bindings)}；唯一目录 {report['unique_workdir_count']}。",
        f"- 状态：{dict(status_counts)}。READY违规：{', '.join(violations) or '无'}。",
        "- `OK_DIRTY` 对 IN_PROGRESS 只是观测状态，不代表任务完成；REVIEW_PENDING 应提交后保持干净。",
        "",
        "| 任务 | owner | 状态 | 工作区状态 | 分支 | HEAD | dirty | workdir |",
        "|---|---|---|---|---|---|---:|---|",
    ]
    for item in report["bindings"]:
        lines.append(
            "| {task_id} | {owner} | {task_state} | {status} | {branch} | {head} | {dirty} | `{path}` |".format(
                task_id=item["task_id"],
                owner=item["owner"],
                task_state=item["task_state"],
                status=item["status"],
                branch=item["branch"] or "-",
                head=(item["head"] or "-")[:12],
                dirty=item["dirty_entry_count"] if item["dirty_entry_count"] is not None else "-",
                path=item["path"].replace("|", "\\|"),
            )
        )
    lines += [
        "",
        "机器可读明细：`state/active_workspace_audit.json`。共享同一worktree的Codex验收任务必须串行执行。",
    ]
    (root/"ACTIVE_WORKSPACES.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(json.dumps({
        "status":"AUDITED",
        "board_version":meta.get("version"),
        "active_tasks":len(bindings),
        "unique_workdirs":report["unique_workdir_count"],
        "status_counts":dict(status_counts),
        "ready_violations":violations,
    },ensure_ascii=False,indent=2))
    return 0 if not violations else 2


if __name__ == "__main__":
    raise SystemExit(main())
