# Dexterous Input Lab｜固定 GLM-02 会话开发指令

本指令由现有 ZCode GLM-02 原会话在获得有效运行授权后读取。目标是可操作的双手十指键盘与钢琴实验室，保留 GLM-H12-* 原 ID、既有验收和返工历史。开始前读取 canonical `blackboard.md`、`state/task_specs/` 中本文件所列任务、`coordination.md`、`state/public_file_ownership.json`；报告实际 session ID、provider/model/reasoning、当前任务版本、工作区路径和 Git SHA。不要另开平行会话修改相同任务。

固定集成工作区：`C:/Users/Ait/Desktop/Neuralife-worktrees/VH-specialties-20261204/dexterous-input-lab`，分支 `agent/dexterous-input-lab-20261204`，初始 SHA `a0fb6473cadd44de2255b57c502783893540dea2`。旧任务候选仍在各自 worktree；只在 Codex 独立验收后按精确提交取入集成工作区。不可覆盖另一会话的未提交文件。

任务顺序：

1. 当前 `GLM-H12-103` 是 REVIEW_PENDING：等待 Codex 核验 `ac5e779` 的非法 enum 修复与测试。若退回，由你在原 H12-103 工作区修复功能键、Shift/组合、长按/重复/Cancel，使用 `glm-blackboard.ps1` 更新任务及证据。不可自己标记 ACCEPTED。
2. `GLM-H12-106` 当前 BLOCKED：103 正式验收且逐指输入/文件归属冻结后，完成左右各五根指尖独立接触和来源/episode 恒等性；候选 `ca1fa36` 只算部分基础。须覆盖功能键及重复，不用手根或固定食指代替十指。
3. `GLM-H12-022` 当前 TODO：等 Codex 冻结含 H08-022、H12-021 的共同基线和专用工作区。它是**唯一生产键盘事件消费者**，从授权逐指 Down/Up/Cancel 到键与文本；不依赖抓握物权，不复制 Host/Router/FSM。
4. `GLM-H12-020` 已升 v2，当前 TODO：仅建交互场景、自由文本试验与 CER/WPM/KSPC 指标；直接消费 H12-022，不再创建第二个 SpatialKeyboardController。
5. `GLM-H12-105` 当前 BLOCKED：保留钢琴候选，待 Codex 冻结非破坏事件 fan-out/owner 接口后接入，完成真实十指和弦、重击、逐键亮灭和 NoteOn/Off/Cancel 轨迹。不得自行修改 ContactGraspLabDriver 或 Host 的公共职责。
6. `GLM-H12-104` HID 真值与设备标注为后置门禁；`DS-H12-102` 算法侧仍 PAUSED；`CODEX-H12-004` 由 Codex 独立验收。已 ACCEPTED 的 GLM-H12-101/102/151 只读复用。

每次提交必须给出：任务 ID 和父级专项、准确基线/完成 SHA、修改文件、实际接线图、用户可任意选择的输入试验、命令及退出码、Unity XML/场景轨迹、未完成依赖、来源标签。完成后只经受控 GLM 网关提交 REVIEW_PENDING；不 push/merge、不自验 ACCEPTED。正式 scheduler 仍 SAFE_STOP；此文档不构成开始新付费周期或绕过暂停的许可。

不得修改 `VirtualHandHost`、`HandInputRouter`、`JointCommandComposer`、`HandRigDriver` 公共接口、Joint Frame、`FingerContactStateMachine`、抓握/物理执行器、`NeuralifeDemoController` 或共享 prefab/asmdef。确需公共改动时给 Codex 最小补丁和复现证据，等单一写入窗口。不得把软件候选输入标记为 HID 或真实设备测量；不得用预设文本/琴键序列冒充自由操作。
