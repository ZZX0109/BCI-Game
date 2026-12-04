# Dexterous Input Lab / Anatomical Hand Control 协调台账

审计基准：2026-12-04 17:06 +08，canonical Blackboard v2343；BCI-Game 管理分支 `ad48fe644fe40031f2de7808ff309250c0c0d924`；Unity R20 基线 `a0fb6473cadd44de2255b57c502783893540dea2`（本地与 origin 的 R20 分支一致）。任务状态以运行时 Blackboard 为准，本文件是组织视图，不复制底层任务或改写既有验收。正式 scheduler 为 `SAFE_STOP`，截止 2026-12-03 10:51:17 +08；本次只登记管理和准备工作，不授权新的模型调用。

## 固定执行责任和独立工作区

| 专项 | 固定执行槽 | 现有身份与会话约束 | 独立 Unity worktree / 分支 | 当前基线 |
| --- | --- | --- | --- | --- |
| A Dexterous Input Lab | 现有 ZCode `GLM-02` 会话 | 原 `glm` 角色网关；本地未取得该会话的不可变 session ID，须在下一次实际执行前由原会话提供 ID 和路由回执；不得另开同一任务的会话 | `C:/Users/Ait/Desktop/Neuralife-worktrees/VH-specialties-20261204/dexterous-input-lab` / `agent/dexterous-input-lab-20261204` | `a0fb6473cadd44de2255b57c502783893540dea2`，干净 |
| B Anatomical Hand Control | 现有 ZCode `GLM-01` 会话 | 原 `glm` 角色网关；session ID 同样待实际回执；GLM-01 原有 H06 腕/前臂工作保持原归口，不并行领取第二主任务 | `C:/Users/Ait/Desktop/Neuralife-worktrees/VH-specialties-20261204/anatomical-hand-control` / `agent/anatomical-hand-control-20261204` | 同一 R20 SHA，干净 |

两个槽是**不同固定会话**，使用现有同一 GLM provider/role，不声称为两种不同模型，也不冒用新身份。现有角色网关只校验 `glm`，尚不强制区分 `GLM-01/02`；任务槽、专用工作区、黑板任务状态和提交审查共同做并发约束。实际 session ID 与 `new-provider/glm-5.3-flash` 路由必须由各原会话交付，未核实前不能声称已自动启动或真实执行。若将来改由别的模型运行，先经 Codex 受控委派和新角色认证，再改执行槽。

既有逐任务工作区不迁移、不删除：GLM-H12-103 `ac5e779`、H12-106 `ca1fa36`、H12-105 `5d77a14`、H01-103 `6b86a33`、H02-102 `ae32c47`、H02-104 `3b89f4c`、H05-101 `03e06f1` 均为干净候选；专项长期工作区是未来集成面。候选需独立验收后才可按准确 SHA 移入专项工作区，不能以候选 HEAD 充当正式依赖。Luna `DS-H02-110` 工作区目前 HEAD `7a54292` 且有未提交文件，`DS-H06-110` HEAD `6d354f6` 也有未提交文件；这两处保持 Luna 原归口，专项 B 只消费经审查的算法结果。

## A：旧任务到唯一产品链的映射

| ID | v2341 状态 | 决定与解除条件 |
| --- | --- | --- |
| GLM-H12-101、102、151 | ACCEPTED | 原验收历史只读复用；接线后仍须在真实场景独立验证。 |
| GLM-H12-103 | REVIEW_PENDING | 功能键、Shift/组合、长按与重复；候选 `ac5e779`、20/20 提交测试，待 Codex 独立验证非法 enum 反例和实际接线，不预先 ACCEPTED。由 GLM-02 原会话负责返工。 |
| GLM-H12-106 | BLOCKED | 真正十指接触；待 103 验收及目标文件/权限冻结。现有 `ca1fa36` 只覆盖字母和拇指空格，不宣称完整十指输入。 |
| GLM-H12-022 | TODO | **唯一生产键盘事件消费者**：从授权逐指接触到 key/text。当前无可用独立工作区或同时包含 H08-022/H12-021 的已验收干净集成基线，待 Codex 冻结再执行。 |
| GLM-H12-020 | TODO，规格升 v2 | 原 v1 与 022 重复的 `SpatialKeyboardController` 生产职责已从 v2 移除；保留 ID，专做操作场景、自由文本和 CER/WPM/KSPC。依赖 103/106/022 正式验收。旧 v1 不删除。 |
| GLM-H12-105 | BLOCKED | 钢琴候选 `5d77a14` 保留。`ContactGraspLabDriver` 的破坏性 Drain 需要 Codex 冻结非破坏 fan-out 或独立 owner 接口；专项 A 不自行改 Host/抓握公共文件。 |
| GLM-H12-104 | BLOCKED | HID 真值及独立触键标注仍有设备/跨语言门禁；软件键盘实验不以它的缺口冒充 HID 验证。 |
| DS-H12-102 | PAUSED，历史 owner deepseek、计划执行者 Luna | Unity/Python 事件一致性保持算法侧原任务；解冻需权限、周期、路由和当前源码基线。专项 A 消费结果，不复制 oracle。 |
| CODEX-H12-004 | TODO | Codex 独立端到端验收；需生产消费者、场景和准确来源链。 |

**重复裁决**：H12-022 只实现单一生产消费者；H12-020 v2 只实现实验室应用和指标。H12-020 不再创建 `SpatialKeyboardController` 或第二套事件到文本逻辑。历史状态和 v1 规格保留，可追溯 v2 替代关系。

## B：旧任务到真实 Elena 运动链的映射

| ID | v2341 状态 | 决定与解除条件 |
| --- | --- | --- |
| 已验收 GLM-H01-151、GLM-H02-106 及现有 H01/H02/H05/H06/H15 组件 | ACCEPTED 的各自范围 | 只读依赖；导出、骨轴、20 通道和已有协同 provider 不重新实现；完整解剖自由度仍须真骨骼逐轴验证。 |
| GLM-H01-103 | REWORK | `6b86a33` 为蒙皮诊断，缺实际 Elena 指/掌/腕接缝修复和前后视觉/权重证据。 |
| GLM-H02-102 | IN_PROGRESS，17:06 由 GLM-01 原会话领取 | `ae32c47` PIP 候选；原任务工作区保持原执行者，按既有审查反例复核实际关节响应与非目标串扰。该领取是外部 ZCode 会话写入，不能从 SAFE_STOP 推断调度器已重启。 |
| GLM-H02-104 | BLOCKED | `3b89f4c` 的 NaN 反例已修；当前只缺 Codex 冻结合成参考 v2 规格及真实骨架触达门，不能把算法参考等同生产对掌。 |
| GLM-H05-101 | REWORK | `03e06f1` 仅合成双关节；需真实 Elena bind pose 与局部轴补偿。 |
| GLM-H05-102、103 | TODO | 多指尖约束 IK 和不同手型适配；分别待 101 与 H01-104 等依赖验收，先冻结真实源路径和工作区。 |
| GLM-H15-102 | READY | 现有 model-frame 到唯一 HandSynergyInputProvider 的小范围接入，专用干净工作区 `glm-h15-102-model-intent` @`a0fb647`；在 SAFE_STOP 下 READY 只是计划资格。 |
| CODEX-H01-110、CODEX-H02-110 | TODO，Codex 所有 | 自碰撞/穿透门及 Joint/Synergy/IK 统一入口，由管理员实现/审查公共接口；专项 B 只提交独立模块或最小补丁。 |
| DS-H02-110、DS-H06-110 | READY，executor_role=luna | Luna 原算法参考；B 消费经独立复核的真实 Elena 对掌和腕解剖结果，不派发重复算法。 |
| GLM-H06-110、111 | REVIEW_PENDING / TODO | 保持 GLM-01 原腕/前臂归口，B 只对齐腕手数据契约；不接管上肢。 |

## 文件所有权与并发冲突矩阵

| 路径或类型 | A | B | 管理员/其他归口 |
| --- | --- | --- | --- |
| `Assets/VirtualHand/Scripts/H12/**`、独立 Keyboard/Piano 实验场景 | 唯一修改者；旧候选按原任务工作区修补 | 只读 | Codex 验收 |
| Elena 骨架映射、蒙皮诊断和专用 Retargeting/IK 模块 | 只读 | 唯一修改者，既有资产保持原样直到受控集成 | Codex 审核正式 prefab/mesh 变更 |
| `VirtualHandHost`、`HandInputRouter`、`JointCommandComposer`、`HandRigDriver` 公共接口、Joint Frame、`FingerContactStateMachine`、`BimanualGraspCoordinator`、`PhysicalGraspExecutor`、`NeuralifeDemoController`、共享 asmdef/prefab | 只读，提交最小补丁建议 | 只读，提交最小补丁建议 | Codex 单一写入者，按 `state/public_file_ownership.json` 及本协调规则；公共文件每次冻结单一修改窗口 |
| H06 腕/前臂与 Upper Limb Core | 只读 | 只读接口消费 | 原 GLM-01 H06 专项和管理员 |
| Luna `DS-H02-110`、`DS-H06-110` worktree | 不接触 | 只读冻结提交后消费 | Luna 原执行者；Codex 独立审核 |

每个现有会话保持一个主任务。作业前重读 Blackboard、确认任务状态/版本、检查 worktree 干净及文件锁；主任务不能从另一会话的未提交目录抢占。历史曾发生 H12-103 跨 GLM 会话误删未跟踪文件事故，故共享旧工作区只由原任务会话操作。

## 当前队列与验收门

- **A 当前可做的管理工作**：GLM-02 提交 103 的原始 session/路由与独立重现说明；Codex 完成 REVIEW_PENDING 审核。A 没有可合法新领取的 READY 开发任务；106、105、104 仍 BLOCKED，020/022 TODO。审查通过后，按 `103 → 106 → 022 → 020 → 105 → CODEX-H12-004`；104/HID 单独后置。103 的候选测试不等于正式验收。
- **B 当前主任务**：GLM-01 已在 17:06 领取 GLM-H02-102，原任务工作区 HEAD `ae32c47`，本次只协调而不抢占。GLM-H15-102 仍是计划 READY，干净专用 worktree，须等本会话主任务释放且有有效运行授权才可领取。后续 `H05-101/真实轴 → H01-103/蒙皮 → H02-104/对掌`；H02-104 先由 Codex 解除规格冻结；随后 H05-102/103、CODEX-H01-110、CODEX-H02-110。顺序可按独立文件调换，不绕依赖。
- **实际执行门**：SAFE_STOP 未解除前，以上只是任务组织和可领取资格；不自动调用模型、不修改运行预算。两个固定会话的准确 session ID、provider/model/reasoning 回执尚待提供。首次正式执行前必须校验这些证据和现有授权。
- **产品验收 A**：自由选择未预写文本，十指身份/逐键接触与文本输出一致；组合、长按、取消、重复和并发无幽灵键；钢琴多指和弦/逐键反馈实际场景可见；区分软件虚拟触键与 HID 真值。
- **产品验收 B**：Elena 左右真实骨架局部旋转/蒙皮可见；PIP 与拇指各目标轴、非目标串扰、FK/IK 可达性和约束逐项有真资产读回；Joint/Synergy/IK 共用唯一写入链；不以合成参考、单测通过或动画预设冒充真实手能力。

执行者完整指令分别见 `DexterousInputLab.md` 和 `AnatomicalHandControl.md`。公共接口由管理员最终集成，精确集成 SHA 只在审查通过后登记，不预设版本号。
