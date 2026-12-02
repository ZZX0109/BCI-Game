# 当前持续执行队列

源：`blackboard.md` v1234；209项任务。状态以Blackboard为唯一事实源，本文件只提供可读快照。

每个执行模型一次只执行一个主任务。领取顺序为 `IN_PROGRESS → REWORK → READY`；REVIEW_PENDING等待Codex，不应被执行模型反复重跑。

## 当前执行与待审

| 负责人/执行方 | 状态 | 任务 | 优先级 | 任务版本 | 说明 |
|---|---|---|---|---:|---|
| 用户直派外部模型（Codex代管） | IN_PROGRESS | EXT-R19-PHYSICAL-GRASP | P0 | 3 | provider/model/session未核实；已生成PhysicalGraspLab及执行器/测试源码但全部未提交，无R19 commit或测试回执 |
| DeepSeek | REVIEW_PENDING | DS-H14-023 | P2 | 4 | 14:00已提交，等待Codex独立验收 |
| DeepSeek | REVIEW_PENDING | DS-H15-023 | P1 | 16 | 等Codex独立验收 |
| DeepSeek | REVIEW_PENDING | DS-H10-020 | P2 | 7 | 等Codex独立验收 |

## GLM 可执行队列（6项）

| 顺序 | 状态 | 任务 | 优先级 | 任务版本 | 当前完整功能目标 |
|---:|---|---|---|---:|---|
| 1 | REWORK | GLM-H12-101 | P0 | 26 | 逐指canonical frame与授权接触到A–Z键 |
| 2 | REWORK | GLM-H12-102 | P0 | 29 | 十指身份与双拇指Space真实ingress |
| 3 | REWORK | GLM-H01-104 | P1 | 8 | 14段确定性个体标定 |
| 4 | REWORK | GLM-H10-102 | P2 | 16 | 连续绝对姿态的旋转增量观测 |
| 5 | READY | GLM-H08-022 | P1 | 2 | 公共逐指接触资格、撤销及episode证据 |
| 6 | READY | GLM-H16-102 | P2 | 2 | 具身与反馈实验矩阵 |

`GLM-H09-021/022/103`、`GLM-H10-020/021`、`GLM-H11-021/102` 已被R19完全取代并CANCELLED，不得自动领取。

## DeepSeek READY（5项）

| 顺序 | 任务 | 优先级 | 任务版本 | 冻结基线 | 目标 |
|---:|---|---|---:|---|---|
| 1 | DS-H12-101 | P0 | 2 | 99382ba | 悬空逐指触键候选、邻键消歧及CER/WPM/KSPC |
| 2 | DS-H07-101 | P1 | 2 | 99382ba | 跨采样率Kalman/One-Euro/causal对照 |
| 3 | DS-H14-101 | P1 | 2 | 99382ba | 有授权真实数据才复跑；否则管线后BLOCK |
| 4 | DS-H18-101 | P1 | 2 | 99382ba | 30条全文证据卡及机器校验 |
| 5 | DS-H16-101 | P2 | 2 | 99382ba | 具身量表、计分、效度与许可契约 |

五项均有独立干净worktree和 `evidence/task-freezes/*-r19-v1.md`。DS-H14-023已提交待审；DeepSeek下一次真实会话可领取一个READY，优先DS-H12-101。

## Codex READY（10项）

| 顺序 | 任务 | 优先级 | 任务版本 | 目标 |
|---:|---|---|---:|---|
| 1 | CODEX-H18-026 | P0 | 2 | 原生模型真实调用回执门 |
| 2 | CODEX-H08-003 | P1 | 2 | 接触Unity/Python独立差分与R19前置门 |
| 3 | CODEX-H12-003 | P0 | 2 | HID真值回放契约 |
| 4 | CODEX-H12-002 | P1 | 2 | 统一键盘验收runner |
| 5 | CODEX-H18-020 | P0 | 2 | 资源、许可、版本门 |
| 6 | CODEX-H18-022 | P0 | 2 | 跨引擎canonical hash门 |
| 7 | CODEX-H18-028 | P0 | 2 | worktree/commit准入manifest |
| 8 | CODEX-H05-002 | P1 | 2 | Python/Unity运动学一致性 |
| 9 | CODEX-H07-002 | P1 | 2 | 稳定性差分门 |
| 10 | CODEX-H18-027 | P1 | 2 | 截止与恢复沙箱 |

`CODEX-R19-INTEGRATION-001` v2保持TODO，直到EXT-R19与 `CODEX-H08/H09/H10/H11` 四个独立门全部ACCEPTED。H09/H10/H11规格已版本化，不再依赖被取消的GLM物理运行时。

## 状态统计

| 状态 | 数量 |
|---|---:|
| ACCEPTED | 87 |
| BLOCKED | 1 |
| CANCELLED | 8 |
| IN_PROGRESS | 1 |
| READY | 17 |
| REVIEW_PENDING | 3 |
| REWORK | 4 |
| TODO | 88 |

## 门禁

- READY只表示依赖、隔离工作树和任务边界已冻结，不代表功能完成。
- 数据或设备缺失必须BLOCK，不得用合成结果冒充真实复跑。
- 外部R19未提交的diff不得进入集成；共享Host/Router/contact/ownership文件由Codex唯一裁决。
- 周期截止仍为2026-12-03 10:51:17 +08，新增预算0 CNY。
- 25项活跃任务的24个声明工作区均已实际存在；24个worktree clean，只有仍在开发的EXT-R19 dirty，READY违规0。详见 `ACTIVE_WORKSPACES.md`。
