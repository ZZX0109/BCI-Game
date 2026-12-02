#!/usr/bin/env python3
"""Audit the shared Blackboard task pool and emit decision-oriented views."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

TASK_RE = re.compile(r"<!-- TASK (\{.*?\}) -->")
META_RE = re.compile(r"<!-- BLACKBOARD_META (\{.*?\}) -->")
# Task IDs are immutable board keys, not a fixed list of role-specific shapes.
# R19 adds both an external registry ID and a Codex integration ID, so dependency
# extraction must not silently drop them from the machine graph.
ID_RE = re.compile(r"\b(?:CODEX|GLM|DS|EXT)(?:-[A-Z0-9]+)+\b")
FREEZE_RE = re.compile(r"(?:(?:ops/virtual-hand-dev)/)?(evidence/task-freezes/[A-Za-z0-9_.-]+\.md)")
CAPABILITIES = {
    "H01":"解剖与人体模型", "H02":"高自由度逐关节控制", "H03":"真实手追踪与Provider",
    "H04":"三维姿态与运动重建", "H05":"重定向与FK/IK", "H06":"腕臂与上肢协同",
    "H07":"滤波、遮挡与恢复", "H08":"逐指接触与物理事件", "H09":"抓握与工具交互",
    "H10":"手内操作", "H11":"双手协作", "H12":"精细输入、键盘与钢琴",
    "H13":"VR/MR裸手交互", "H14":"EEG/EMG及多模态解码", "H15":"共享控制与高DOF生成",
    "H16":"具身与多模态反馈", "H17":"游戏与康复范式适配", "H18":"系统工程、协议、回放与性能",
}


def load(root: Path):
    text=(root/"blackboard.md").read_text(encoding="utf-8")
    meta_match=META_RE.search(text)
    meta=json.loads(meta_match.group(1)) if meta_match else {}
    tasks=[json.loads(x) for x in TASK_RE.findall(text)]
    by_id={t["id"]:t for t in tasks}
    specs={}
    for t in tasks:
        p=root/str(t.get("spec_path",""))
        if p.is_file():
            specs[t["id"]]=json.loads(p.read_text(encoding="utf-8"))
    return text,meta,tasks,by_id,specs


def dep_ids(spec: dict) -> list[str]:
    values=[]
    for raw in spec.get("dependencies",[]):
        for tid in ID_RE.findall(str(raw)):
            if tid not in values: values.append(tid)
    return values


def unsatisfied_dep_ids(spec: dict, by_id: dict[str, dict]) -> list[str]:
    """Mirror worker dependency semantics, including explicit intermediate gates."""
    result=[]
    for raw in spec.get("dependencies", []):
        text=str(raw)
        expected=[state for state in ("ACCEPTED", "REVIEW_PENDING", "IN_PROGRESS")
                  if state in text]
        for tid in ID_RE.findall(text):
            actual=by_id.get(tid, {}).get("state")
            satisfied=actual in expected if expected else actual == "ACCEPTED"
            if not satisfied and tid not in result:
                result.append(tid)
    return result


def source_freeze_state(root: Path, task: dict, spec: dict) -> tuple[bool, str | None]:
    """Resolve immutable PLANNED-FREEZE specs through a versioned Codex freeze record."""
    has_marker = "PLANNED-FREEZE" in json.dumps(spec, ensure_ascii=False)
    if not has_marker:
        return False, None
    for match in FREEZE_RE.finditer(str(task.get("evidence", ""))):
        relative = match.group(1)
        if (root / relative).is_file():
            return False, relative
    return True, None


def cycles(graph: dict[str,list[str]]) -> list[list[str]]:
    found=[]; visiting=set(); visited=set(); stack=[]
    def visit(node):
        if node in visiting:
            i=stack.index(node); cycle=stack[i:]+[node]
            if cycle not in found: found.append(cycle)
            return
        if node in visited: return
        visiting.add(node); stack.append(node)
        for nxt in graph.get(node,[]): visit(nxt)
        stack.pop(); visiting.remove(node); visited.add(node)
    for node in graph: visit(node)
    return found


def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",required=True)
    ap.add_argument(
        "--machine-only",
        action="store_true",
        help="refresh derived JSON/CSV state without replacing curated Markdown views",
    )
    args=ap.parse_args()
    root=Path(args.root).resolve(); board_text,board_meta,tasks,by_id,specs=load(root)
    graph={tid:[d for d in dep_ids(spec) if d in by_id] for tid,spec in specs.items()}
    missing=sorted({d for spec in specs.values() for d in dep_ids(spec) if d not in by_id})
    cyc=cycles(graph)
    state_counts=Counter(t["state"] for t in tasks); owner_counts=Counter(t["owner"] for t in tasks)
    owner_state=defaultdict(Counter)
    for t in tasks: owner_state[t["owner"]][t["state"]]+=1
    ready=[]
    for t in tasks:
        spec=specs.get(t["id"],{})
        deps=dep_ids(spec)
        freeze_required,freeze_record=source_freeze_state(root,t,spec)
        ready.append({
            "id":t["id"],"owner":t["owner"],"module":t.get("h_module"),"priority":t.get("priority"),"state":t["state"],
            "parent":spec.get("parent_task_id","NONE"),"dependencies":deps,
            "unaccepted_dependencies":unsatisfied_dep_ids(spec, by_id),
            "spec_path":t.get("spec_path"),"source_freeze_required":freeze_required,
            "source_freeze_record":freeze_record,
        })
    planned=[item["id"] for item in ready if item["source_freeze_required"]]
    resolved_freezes=[item["id"] for item in ready if item["source_freeze_record"]]
    report={
        "schema":2,"generated_from":{"board":"blackboard.md","board_version":board_meta.get("version"),"board_sha256":hashlib.sha256(board_text.encode("utf-8")).hexdigest()},
        "task_count":len(tasks),"spec_count":len(specs),"counts_by_state":dict(state_counts),
        "counts_by_owner":dict(owner_counts),"counts_by_owner_and_state":{k:dict(v) for k,v in owner_state.items()},
        "missing_specs":sorted(set(by_id)-set(specs)),"missing_dependency_ids":missing,"dependency_cycles":cyc,
        "planned_freeze_count":len(planned),"planned_freeze_ids":sorted(planned),
        "resolved_source_freeze_count":len(resolved_freezes),"resolved_source_freeze_ids":sorted(resolved_freezes),"tasks":ready,
    }
    (root/"state"/"long_term_pool_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

    index={
        "schema":2,
        "generated_from":report["generated_from"],
        "task_count":len(tasks),
        "spec_count":len(specs),
        "counts_by_owner":dict(owner_counts),
        "counts_by_state":dict(state_counts),
        "records":[
            {
                "id":item["id"],
                "owner":item["owner"],
                "h_module":item["module"],
                "priority":item["priority"],
                "state":item["state"],
                "task_version":by_id[item["id"]].get("version"),
                "spec_version":by_id[item["id"]].get("spec_version"),
                "spec_path":item["spec_path"],
                "parent_task_id":item["parent"],
                "dependencies":item["dependencies"],
                "unaccepted_dependencies":item["unaccepted_dependencies"],
                "source_freeze_required":item["source_freeze_required"],
                "source_freeze_record":item["source_freeze_record"],
            }
            for item in sorted(ready,key=lambda value:value["id"])
        ],
    }
    (root/"state"/"long_term_task_index.json").write_text(json.dumps(index,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

    with (root/"state"/"long_term_dependency_edges.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["task_id","dependency_id","dependency_state","task_state","parent_task_id"])
        for item in ready:
            for dep in item["dependencies"]:
                w.writerow([item["id"],dep,by_id.get(dep,{}).get("state","MISSING"),item["state"],item["parent"]])

    if args.machine_only:
        print(json.dumps({"status":"AUDITED","tasks":len(tasks),"states":dict(state_counts),"cycles":len(cyc),"missing_dependencies":len(missing),"index_records":len(index["records"]),"machine_only":True},ensure_ascii=False,indent=2))
        return 0

    queue=[x for x in ready if x["state"] in {"IN_PROGRESS","REWORK","READY"}]
    rank={"IN_PROGRESS":0,"REWORK":1,"READY":2}
    queue.sort(key=lambda x:(x["owner"],rank[x["state"]],x["priority"],x["id"]))
    qlines=["# 当前持续执行队列","",f"Blackboard任务总数：{len(tasks)}；READY仅表示规格与依赖已冻结，可以执行；TODO不得自动领取。","","| 负责人 | 顺序 | ID | 状态 | 优先级 | 未验收依赖 |","|---|---:|---|---|---|---|"]
    by_owner=defaultdict(list)
    for x in queue: by_owner[x["owner"]].append(x)
    for owner in ("glm","deepseek","codex"):
        for i,x in enumerate(by_owner[owner],1):
            qlines.append(f"| {owner} | {i} | {x['id']} | {x['state']} | {x['priority']} | {', '.join(x['unaccepted_dependencies']) or '无'} |")
    qlines += ["","## 选择规则","","- 每个执行模型只领取一个主任务：`IN_PROGRESS → REWORK → READY`。","- REVIEW_PENDING等待Codex；TODO等待依赖或源码冻结；BLOCKED保留外部门禁。","- 完成或阻塞后立即写Blackboard，再自动选择下一个READY；禁止从TODO绕过门禁。"]
    (root/"CURRENT_READY_QUEUE.md").write_text("\n".join(qlines)+"\n",encoding="utf-8")

    rlines=["# Neuralife H01–H18长期能力路线图（v112扩展派发版）","",f"- 共享任务总数：{len(tasks)}（GLM {owner_counts['glm']} / DeepSeek {owner_counts['deepseek']} / Codex {owner_counts['codex']}）",f"- 状态：{dict(state_counts)}",f"- 规格缺失：{len(report['missing_specs'])}；依赖图环：{len(cyc)}；外部/未登记依赖ID：{len(missing)}。","- 长期终点是高自由度、真实感知、物理交互、双手协作、VR及全范式通用能力；26键与首72小时只是阶段门。","- 成熟度证据层级：规格/研究 → 独立原型 → Unity/Qt集成 → 真机 → 长时/跨设备 → 科研或产品验收；层级不可互相冒充。",""]
    for module,name in CAPABILITIES.items():
        items=[x for x in ready if x["module"]==module]
        accepted=[x["id"] for x in items if x["state"]=="ACCEPTED"]
        active=[x["id"]+":"+x["state"] for x in items if x["state"] in {"IN_PROGRESS","REWORK","READY","REVIEW_PENDING"}]
        glm=[x["id"] for x in items if x["owner"]=="glm" and x["state"] not in {"ACCEPTED","CANCELLED"}]
        ds=[x["id"] for x in items if x["owner"]=="deepseek" and x["state"] not in {"ACCEPTED","CANCELLED"}]
        codex=[x["id"] for x in items if x["owner"]=="codex" and x["state"] not in {"ACCEPTED","CANCELLED"}]
        rlines += [f"## {module} {name}","",f"- 当前已验收：{', '.join(accepted) or '无'}。",f"- 当前执行/审查门：{', '.join(active) or '无'}。",f"- GLM工程链：{', '.join(glm) or '无'}。",f"- DeepSeek算法/实验链：{', '.join(ds) or '无'}。",f"- Codex集成/验收链：{', '.join(codex) or '无'}。",f"- 最终验收：对应任务必须从可复现算法/单测推进到集成；涉及设备、人体、临床、FES、受限数据或机器人时必须另有真实授权与证据。",""]
    (root/"LONG_TERM_ROADMAP_V112.md").write_text("\n".join(rlines)+"\n",encoding="utf-8")
    print(json.dumps({"status":"AUDITED","tasks":len(tasks),"states":dict(state_counts),"cycles":len(cyc),"missing_dependencies":len(missing),"ready_queue":len(queue),"index_records":len(index["records"]),"machine_only":False},ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__": raise SystemExit(main())
