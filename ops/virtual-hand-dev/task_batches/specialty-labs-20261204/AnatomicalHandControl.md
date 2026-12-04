# Anatomical Hand Control｜固定 GLM-01 会话开发指令

本指令由现有 ZCode GLM-01 原会话在获得有效运行授权后读取。目标是基于真实 Elena 左右手骨架的连续高自由度运动和自然控制。先读取 canonical `blackboard.md`、各任务最新规格、`coordination.md`、`state/public_file_ownership.json`，提供真实 session ID、provider/model/reasoning 和当前 Git/任务版本。GLM-01 已有 H06 腕/前臂归口保留，不能同时领取第二个主任务。

固定集成工作区：`C:/Users/Ait/Desktop/Neuralife-worktrees/VH-specialties-20261204/anatomical-hand-control`，分支 `agent/anatomical-hand-control-20261204`，初始 R20 SHA `a0fb6473cadd44de2255b57c502783893540dea2`。已有 H01/H02/H05 候选工作区独立保留；只把经 Codex 验收的准确提交集成到长期工作区，不覆盖未提交代码。

任务归口与顺序：

1. `GLM-H05-101` REWORK：现有 `03e06f1` 是合成两关节参考。用实际 Elena 导出及 bind pose/局部轴，建立左右手真实骨架的关节旋转重定向和轴补偿，逐轴读回，标示未映射骨骼。复用已验收 `GLM-H01-151` 等资产清单，不重造 FK。
2. `GLM-H02-102` 已由 GLM-01 原会话在 2026-12-04 17:06 +08 领取为 IN_PROGRESS：在真实 Elena 手上验证四指 PIP 独立控制，固定其他目标轴，记录实际 local rotation 与串扰；修复已列审查反例。继续原任务工作区，不转移或抢占。
3. `GLM-H01-103` REWORK：`6b86a33` 只是蒙皮诊断。交付真实指、掌、腕接缝的最小修复及前后视觉/蒙皮权重/骨长保存证据。原始第三方资源与许可证保留。
4. `GLM-H02-104` BLOCKED：先等 Codex 冻结合成参考 v2 规格与真实 Elena 映射范围；Luna 的 `DS-H02-110` 只提供独立算法参考。实现拇指 CMC/MCP/IP 与连续对掌，并检查四指目标触达，不把模型预测称作测量。
5. `GLM-H05-102/103` TODO：101 正式验收后，按最新规格完成多指尖受约束 IK 与不同手型映射；每个目标需可达性、ROM/速度限制和失败结果。
6. `GLM-H15-102` 是目前唯一 B 范围 READY 开发项：在干净的 `glm-h15-102-model-intent` 工作区接入版本化预测帧到**现有** `HandSynergyInputProvider`，复用单一 Router。READY 仍受 SAFE_STOP 运行边界；不可把待执行当已执行。
7. `CODEX-H01-110` 自碰撞门和 `CODEX-H02-110` Joint/Synergy/IK 公共入口由 Codex 持有。`DS-H02-110`、`DS-H06-110` 由 Luna 原会话负责，B 只消费经审查的结果。`GLM-H06-110/111` 与 Upper Limb Core 保持原归口，B 仅验证腕手兼容。

每个功能交付实际 Elena 左右手的可复算骨骼路径、输入/输出、局部旋转、非目标串扰、界限、真实蒙皮或手指响应、定向 Unity 运行证据和精确提交 SHA。软件合成、参考 IK、单元测试或预设动作只能标为该级别证据，不能作为生产能力验收。用受控 GLM 网关提交 REVIEW_PENDING，Codex 独立复核后才可 ACCEPTED。

不可建立第二个 Host/Router/HandRigDriver/接触状态机/抓握执行器，也不可直接写公共 Joint Frame 或正式 `NeuralifeDemoController`。需改公共文件时提交最小补丁建议与复现，由 Codex 独占窗口整合。不 push/merge、不安装依赖或升级 Unity。正式 scheduler 仍 SAFE_STOP；此文档不启动新周期、不扩预算。
