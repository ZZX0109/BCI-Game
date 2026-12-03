# Neuralife 高自由度虚拟手协作黑板

> 状态：`M0_INIT_PARTIAL/BLOCKED_ON_EXTERNAL_ACCEPTANCE`；外部模型、Chrome 与真实工作区链路尚未完成验收。
> 本文件是唯一共享阅读面。禁止直接编辑，所有写入必须经过 `bin/blackboardctl.py`。

<!-- BLACKBOARD_META {"applied_ops":["init","vh72-add-glm-h01-001","vh72-add-ds-h05-001","vh72-start-ds-h05-001","vh72-start-glm-h01-001","vh72-review-glm-h01-001","vh72-review-ds-h05-001","vh72-accept-ds-h05-001","vh72-accept-glm-h01-001","vh72-add-glm-h02-003","vh72-region00-manual-dev-ready","vh72-start-glm-h02-003","vh72-review-glm-h02-003"],"created_at":"2026-11-27T16:53:34+08:00","last_actor":"glm","last_op_id":"vh72-review-glm-h02-003","schema":1,"updated_at":"2026-11-30T09:15:01+08:00","version":13} -->

<!-- REGION:00 START -->
## 00 总目标与计划（仅 Codex 可写）

- 长期目标：建立可接入 VR、Unity、Qt、BCI、EMG 与未来机器人系统的高自由度虚拟手通用底座。
- H01–H18 能力与 L0–L6 成熟度由 `CAPABILITY_MATRIX.md` 管理；调研/文档不自动提升工程成熟度。
- 当前规范：`CURRENT_SPEC.md` S0.2.0；控制面为 `M0_READY_FOR_MANUAL_DEVELOPMENT`。
- 用户已授权隔离 worktree、任务分支、源码/测试改动和本地任务 commit；仍禁止擅自 push、merge、污染 dirty 主工作树、安装依赖、升级 Unity、删除正式源码或开展人体/临床实验。
- `GLM-H01-001@4bd39bc` 与 `DS-H05-001@5d18001` 已验收；`GLM-H02-003` 是下一项 P0 任务，修复 XR Hands Wrist/Palm/EndMarker 数字契约。
- 人工任务可继续；正式 72 小时自动周期仍为 `NOT_STARTED/GATED`，仅受生产 handler、预算与剩余自动路由门限制。
- 本专项只使用 Codex、`new-provider/glm-5.3-flash` 和 `tencent-tokenhub/deepseek-v4.1-flash`；不调用 HY4、Luna 或其他模型。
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

<!-- TASK {"evidence":"Accepted with Codex correction: static audit and matrix complete; Unity path error corrected; independent EditMode 143/144 with one visual baseline pixel FAIL retained; official XR Hands enum conflict linked; isolated commit 4bd39bc; no production source change/push/merge","h_module":"H01","id":"GLM-H01-001","last_actor":"codex","owner":"glm","phase":"P0-BASELINE-AUDIT","priority":"P0","spec_path":"state/task_specs/GLM-H01-001.v1.json","spec_sha256":"59fb8af9672e1da2e9820cb3a5e558b027239a730d8b3f4eb2569cdee43507e3","spec_version":1,"state":"ACCEPTED","updated_at":"2026-11-28T14:16:22+08:00","version":4} -->

<!-- TASK {"evidence":"ZCode exact route new-provider/glm-5.3-flash session sess_e56ff3c8-9f70-4042-93b0-de29d503f7ec; commit 441de465; targeted 32/32; full EditMode 152/153 with same pre-existing renderer baseline failure; clean isolated worktree.","h_module":"H02","id":"GLM-H02-003","last_actor":"glm","owner":"glm","phase":"P1-JOINT-ID-CONTRACT","priority":"P0","spec_path":"state/task_specs/GLM-H02-003.v1.json","spec_sha256":"529ace80f7499177dfbc86c5c9104cc72d86d13ab182828378c5eac5e4ae7aca","spec_version":1,"state":"REVIEW_PENDING","updated_at":"2026-11-30T09:15:01+08:00","version":3} -->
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

<!-- TASK {"evidence":"Codex acceptance: 108/108 PASS; no dependency/Unity production edit/push/merge; exact isolated commit 5d18001; mapping conflict and numerical defect transparently recorded","h_module":"H05","id":"DS-H05-001","last_actor":"codex","owner":"deepseek","phase":"R0-REFERENCE-IMPLEMENTATION","priority":"P0","spec_path":"state/task_specs/DS-H05-001.v1.json","spec_sha256":"28f84ad9b3f2e93f1d6af4a9a3f9e036f104369e8e451d3be5cc0660ad77982d","spec_version":1,"state":"ACCEPTED","updated_at":"2026-11-28T14:15:17+08:00","version":4} -->
<!-- REGION:03 END -->
