# Neuralife 高自由度虚拟手协作黑板

> 状态：`M0_INIT_PARTIAL/BLOCKED_ON_EXTERNAL_ACCEPTANCE`；外部模型、Chrome 与真实工作区链路尚未完成验收。
> 本文件是唯一共享阅读面。禁止直接编辑，所有写入必须经过 `bin/blackboardctl.py`。

<!-- BLACKBOARD_META {"applied_ops":["init","vh72-add-glm-h01-001","vh72-add-ds-h05-001","vh72-start-ds-h05-001","vh72-start-glm-h01-001","vh72-review-glm-h01-001","vh72-review-ds-h05-001","vh72-accept-ds-h05-001","vh72-accept-glm-h01-001","vh72-add-glm-h02-003"],"created_at":"2026-11-27T16:53:34+08:00","last_actor":"codex","last_op_id":"vh72-add-glm-h02-003","schema":1,"updated_at":"2026-11-28T21:00:20+08:00","version":10} -->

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

<!-- TASK {"evidence":"Accepted with Codex correction: static audit and matrix complete; Unity path error corrected; independent EditMode 143/144 with one visual baseline pixel FAIL retained; official XR Hands enum conflict linked; isolated commit 4bd39bc; no production source change/push/merge","h_module":"H01","id":"GLM-H01-001","last_actor":"codex","owner":"glm","phase":"P0-BASELINE-AUDIT","priority":"P0","spec_path":"state/task_specs/GLM-H01-001.v1.json","spec_sha256":"59fb8af9672e1da2e9820cb3a5e558b027239a730d8b3f4eb2569cdee43507e3","spec_version":1,"state":"ACCEPTED","updated_at":"2026-11-28T14:16:22+08:00","version":4} -->

<!-- TASK {"h_module":"H02","id":"GLM-H02-003","owner":"glm","phase":"P1-JOINT-ID-CONTRACT","priority":"P0","spec_path":"state/task_specs/GLM-H02-003.v1.json","spec_sha256":"529ace80f7499177dfbc86c5c9104cc72d86d13ab182828378c5eac5e4ae7aca","spec_version":1,"state":"TODO","updated_at":"2026-11-28T21:00:20+08:00","version":1} -->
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
