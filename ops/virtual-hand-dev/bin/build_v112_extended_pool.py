#!/usr/bin/env python3
"""Build immutable candidate task specs and long-term indexes from the v112 extension.

The Markdown input is planning evidence, not an execution authority.  New
records are therefore registered as TODO/PROPOSED.  A later Codex release to
READY must replace every PLANNED-FREEZE location/command with inspected facts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


ROW = re.compile(r"^\|\s*((?:GLM|DS|CODEX)-H\d{2}-\d+)\s*\|\s*(P\d)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$")
TASK = re.compile(r"\b(?:GLM|DS|CODEX)-H\d{2}-\d+\b")
PARENT = re.compile(r"\b((?:GLM|DS|CODEX)-H\d{2}-\d+)（子项）")


def read_candidates(path: Path) -> list[dict]:
    rows: list[dict] = []
    in_new = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## 二、新增候选任务"):
            in_new = True
            continue
        if line.startswith("## 三、"):
            break
        if not in_new:
            continue
        match = ROW.match(line)
        if not match:
            continue
        task_id, priority, content, raw_deps, acceptance = match.groups()
        owner = "deepseek" if task_id.startswith("DS-") else task_id.split("-", 1)[0].lower()
        parent_match = PARENT.search(raw_deps)
        parent = parent_match.group(1) if parent_match else None
        dependencies = []
        for dep in TASK.findall(raw_deps):
            if dep != parent and dep not in dependencies:
                dependencies.append(dep)
        rows.append({
            "id": task_id, "priority": priority, "content": content,
            "raw_dependencies": raw_deps, "acceptance_text": acceptance,
            "owner": owner, "h_module": task_id.split("-")[1],
            "parent_task_id": parent, "dependencies": dependencies,
        })
    return rows


def targets_for(row: dict) -> dict:
    module = row["h_module"]
    task_id = row["id"].lower()
    if row["owner"] == "glm":
        if module == "H17" and "Qt" in row["content"]:
            files = ["PLANNED-FREEZE:modules/<module>/Main.qml", "PLANNED-FREEZE:modules/<module>/TaskDefinition.qml"]
        else:
            files = [f"PLANNED-FREEZE:Assets/VirtualHand/Scripts/{module}/{task_id}.cs",
                     f"PLANNED-FREEZE:Assets/VirtualHand/Tests/{task_id}Tests.cs"]
        classes = [f"PLANNED-FREEZE:{row['id'].replace('-', '')}Runtime"]
        functions = ["PLANNED-FREEZE:public interface after source inspection"]
    elif row["owner"] == "deepseek":
        slug = row["id"].lower().replace("-", "_")
        files = [f"PLANNED-FREEZE:research/virtual_hand/{slug}.py",
                 f"PLANNED-FREEZE:research/virtual_hand/test_{slug}.py"]
        classes = [f"PLANNED-FREEZE:{row['id'].replace('-', '')}Reference"]
        functions = ["PLANNED-FREEZE:reference implementation and deterministic CLI"]
    else:
        slug = row["id"].lower().replace("-", "_")
        files = [f"PLANNED-FREEZE:ops/virtual-hand-dev/bin/{slug}.py",
                 "PLANNED-FREEZE:ops/virtual-hand-dev/tests/test_mechanism.py"]
        classes = ["PLANNED-FREEZE:control-plane module after inspection"]
        functions = ["PLANNED-FREEZE:audited control-plane entry point"]
    return {"files": files, "classes": classes, "functions": functions}


def make_spec(row: dict, source_sha: str) -> dict:
    dependency_text = [f"{item} ACCEPTED" for item in row["dependencies"]]
    if not dependency_text:
        dependency_text = ["NONE: candidate remains TODO until source/permission freeze"]
    slug = row["id"].lower()
    return {
        "id": row["id"],
        "parent_task_id": row["parent_task_id"] or "NONE",
        "h_module": row["h_module"],
        "phase": f"LONG-TERM-V112-{row['id'].split('-')[-1]}",
        "owner": row["owner"],
        "spec_version": 1,
        "priority": row["priority"],
        "initial_state": "TODO",
        "planning_status": "PROPOSED_SOURCE_FREEZE_REQUIRED",
        "source_document_sha256": source_sha,
        "problem": row["content"],
        "current_code": "PLANNED-FREEZE: inspect the named local repository/worktree before READY; no existing symbol or behavior is asserted by this candidate spec.",
        "dependencies": dependency_text,
        "raw_planning_dependencies": row["raw_dependencies"],
        "workdir": f"C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261130/{slug}",
        "git_baseline": "PLANNED-FREEZE: Codex must record branch@commit and clean/dirty status before READY",
        "targets": targets_for(row),
        "change_plan": {
            "add": [row["content"]],
            "modify": ["Only inspected, task-owned files frozen before READY"],
            "preserve": ["public joint-frame/1.0.0 provenance, authority, measurement and assistance separation", "legacy behavior and unrelated user changes"],
        },
        "algorithm": {
            "method": row["content"],
            "rationale": "Candidate decomposition from the user-supplied v112 extension; exact implementation must be frozen against current source before execution.",
        },
        "io": {
            "inputs": ["versioned joint/source/event data appropriate to the capability; freeze exact types and rates before READY"],
            "outputs": ["deterministic implementation or reference result plus evidence; freeze exact schema before READY"],
        },
        "data_contract": {
            "coordinates": ["neuralife.virtual-hand.joint-frame/1.0.0 or an explicitly versioned adapter"],
            "units": ["SI units/radians unless the inspected provider contract explicitly states and converts otherwise"],
            "provenance": ["raw measurement, device estimate, inference, prediction, mirror, preset, assistance and final output remain distinct"],
            "permissions": ["no new hardware, dataset, asset or human use without license/access/authorization evidence"],
        },
        "steps": [
            "Inspect current source, existing accepted dependencies and dirty state; freeze exact files/classes/functions/thresholds.",
            "Create or reuse the isolated task worktree without modifying the main checkout.",
            "Implement the smallest complete capability slice described by this task; do not satisfy it with data structures alone.",
            "Add deterministic unit/integration tests and relevant visual/device tests; distinguish synthetic, replay and real-device evidence.",
            "Run targeted tests, record exit codes and artifacts, create one local commit, then transition to REVIEW_PENDING.",
        ],
        "edge_cases": ["missing/invalid/stale input cancels safely without ghost events", "left/right hand and crossed-hand identity remain explicit", "predicted or assisted motion never becomes measured user motion", "blocked hardware/license/ethics paths remain BLOCKED rather than simulated as passed"],
        "experiments": ["baseline vs new method on the same versioned input", "failure injection appropriate to the capability", "ablation only where it answers an implementation decision"],
        "tests": {
            "unit": [row["acceptance_text"]],
            "integration": ["task-owned input-to-output path with deterministic replay and source/authority assertions"],
            "visual": ["capture only when geometry/interaction is visible; label desktop, replay, simulator and real device separately"],
        },
        "metrics": [row["acceptance_text"], "all event counts use explicit denominators; zero ghost/duplicate terminal events"],
        "reproduce_commands": ["PLANNED-FREEZE: exact command, tool version, test filter and output path must replace this marker before READY"],
        "artifacts": [f"evidence/{row['id']}-test-report.md", f"evidence/{row['id']}-results.json"],
        "deliverables": [row["content"], row["acceptance_text"], "source-freeze record and local commit/test receipts"],
        "acceptance": [row["acceptance_text"], "Codex independent review confirms exact files, route, commit, tests and no forbidden-scope change"],
        "failure_handling": ["Preserve worktree and evidence, transition BLOCKED for external gates or REWORK for code/test defects, then select another READY task."],
        "downstream_dependencies": [row["parent_task_id"] + " parent acceptance" if row["parent_task_id"] else "LONG-TERM-INDEX: capability closure and later integration"],
        "rollback": ["revert the isolated local commit; do not reset, delete user files, or rewrite accepted history"],
        "forbidden_scope": ["no push or merge", "no dependency installation or Unity upgrade", "no main-worktree overwrite", "no human/FES/clinical/robot-hardware action without separate authorization", "no simulated result presented as real measurement"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    source = Path(args.input).resolve()
    root = Path(args.root).resolve()
    rows = read_candidates(source)
    counts = Counter(row["owner"] for row in rows)
    if len(rows) != 86 or counts != Counter({"glm": 75, "deepseek": 7, "codex": 4}):
        raise SystemExit(f"candidate count mismatch: {len(rows)} {dict(counts)}")
    source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    batch = root / "task_batches" / "v112-extension-20261130"
    batch.mkdir(parents=True, exist_ok=True)
    for old in batch.glob("*.json"):
        old.unlink()
    specs = [make_spec(row, source_sha) for row in rows]
    for spec in specs:
        (batch / f"{spec['id']}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    index = {
        "schema": 1, "source": str(source), "source_sha256": source_sha,
        "candidate_count": len(specs), "counts_by_owner": dict(counts),
        "records": [{"id": s["id"], "parent_task_id": s["parent_task_id"], "owner": s["owner"], "h_module": s["h_module"], "priority": s["priority"], "initial_state": s["initial_state"], "dependencies": s["dependencies"]} for s in specs],
    }
    (root / "state" / "long_term_task_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# v112扩展长期任务索引", "", f"- 来源 SHA-256：`{source_sha}`", f"- 新增候选：{len(specs)}（GLM 75 / DeepSeek 7 / Codex 4）", "- 全部以 TODO/PROPOSED 登记；进入 READY 前必须消除 `PLANNED-FREEZE`。", ""]
    for module in [f"H{i:02d}" for i in range(1, 19)]:
        subset = [s for s in specs if s["h_module"] == module]
        if subset:
            lines += [f"## {module}", "", "| ID | 负责人 | 优先级 | 父任务 | 内容 |", "|---|---|---|---|---|"]
            for s in subset:
                lines.append(f"| {s['id']} | {s['owner']} | {s['priority']} | {s['parent_task_id']} | {s['problem']} |")
            lines.append("")
    (root / "LONG_TERM_TASK_INDEX.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status": "BUILT", "batch": str(batch), "counts": dict(counts), "source_sha256": source_sha}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
