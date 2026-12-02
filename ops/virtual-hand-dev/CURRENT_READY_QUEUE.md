# 当前持续执行队列

Blackboard v1443，217 项。实时状态以 [Blackboard](blackboard.md) 为准。各会话先续自己的已领取任务，空闲后按优先级领取。优先级相同才先 REWORK 后 READY。保留实际依赖和文件范围。

## GLM

- 高优先级为十指键盘正式链路、骨骼配置与关节轴角、追踪接触、钢琴和 VR。H17 应用使用已支持的能力和真实游戏事件。
- H12-101 生产 Host 接线与 H12-102 逐指策略分开审查。KeyboardContactIngress、KeyboardLab 共享文件由 Codex 顺序准入。
- H10-102 v3 保留独立旋转观测。现有成握、物权、掌内或工具物理层由外部专项执行。

| 状态 | 优先级 | 任务 | 未满足的任务依赖 |
| --- | --- | --- | --- |
| IN_PROGRESS | P0 | [GLM-H02-107](state/task_specs/GLM-H02-107.v2.json) | — |
| IN_PROGRESS | P0 | [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | — |
| REWORK | P1 | [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | — |
| READY | P2 | [GLM-H17-108](state/task_specs/GLM-H17-108.v2.json) | — |
| READY | P2 | [GLM-H17-109](state/task_specs/GLM-H17-109.v2.json) | — |
| REVIEW_PENDING | P0 | [GLM-H01-102](state/task_specs/GLM-H01-102.v2.json) | — |
| REVIEW_PENDING | P0 | [GLM-H12-102](state/task_specs/GLM-H12-102.v1.json) | — |
| REVIEW_PENDING | P1 | [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | — |
| REVIEW_PENDING | P1 | [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | — |
| REVIEW_PENDING | P1 | [GLM-H17-101](state/task_specs/GLM-H17-101.v2.json) | — |
| REVIEW_PENDING | P1 | [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | — |
| REVIEW_PENDING | P1 | [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | — |
| REVIEW_PENDING | P1 | [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | — |
| REVIEW_PENDING | P1 | [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | — |
| REVIEW_PENDING | P2 | [GLM-H10-102](state/task_specs/GLM-H10-102.v3.json) | — |
| REVIEW_PENDING | P2 | [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | — |

GLM READY 2 项，REWORK 1 项，待审 11 项。

## DeepSeek

- 沿用现有固定会话。H12-101 触键算法与 H12-102 C#/Python 对拍是首要任务。运动重建、遮挡及融合继续使用可追溯语料。
- DS-H10-021 接触模式计划软件的结果待复核，后续用已接受的 Stage 2 轨迹复算。共享控制保持使用者、辅助与最终输出独立。

| 状态 | 优先级 | 任务 | 未满足的任务依赖 |
| --- | --- | --- | --- |
| REWORK | P0 | [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | — |
| READY | P0 | [DS-H12-102](state/task_specs/DS-H12-102.v1.json) | — |
| REWORK | P1 | [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | — |
| REWORK | P1 | [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | — |
| REWORK | P1 | [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | — |
| REWORK | P2 | [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | — |
| REWORK | P2 | [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | — |
| REVIEW_PENDING | P1 | [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | — |
| REVIEW_PENDING | P2 | [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | — |

DeepSeek READY 1 项，REWORK 6 项，待审 2 项。

## Codex

- 先关闭 H09 轻物体晚抓握，结合 Stage 2 固定 SHA 运行 H10。H11 已验收 R19 软件交接。优先 CODEX-H15-003 授权生产入口。
- 统一准入只在同一 SHA 上四门通过后生效。外部原会话和后续阶段由 Codex 登记和审核。

| 状态 | 优先级 | 任务 | 未满足的任务依赖 |
| --- | --- | --- | --- |
| READY | P0 | [CODEX-H15-003](state/task_specs/CODEX-H15-003.v1.json) | — |
| READY | P0 | [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | — |
| READY | P0 | [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | — |
| REWORK | P1 | [CODEX-H09-001](state/task_specs/CODEX-H09-001.v2.json) | — |
| READY | P1 | [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | — |
| READY | P1 | [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | — |
| READY | P1 | [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | — |
| READY | P1 | [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | — |

Codex READY 7 项，REWORK 1 项，待审 0 项。

## 外部专项与关键门禁

| 任务 | 状态 | 当前门禁 |
| --- | --- | --- |
| [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v2.json) | IN_PROGRESS | 开发工作区 11/11。等包含同物理步幂等的干净提交。 |
| [CODEX-H10-001](state/task_specs/CODEX-H10-001.v4.json) | BLOCKED | 依赖 Stage 2 干净证据和 H09，通过后独立验证归因。 |
| [CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v5.json) | BLOCKED | 在实际候选 SHA 复跑 H08/H09/H10/H11。 |
| [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v2.json) | BLOCKED | P0。等统一集成、授权入口和同一执行会话。 |
| [EXT-R19-STAGE3-BIMANUAL](state/task_specs/EXT-R19-STAGE3-BIMANUAL.v1.json) | TODO | 等 Sandbox。 |
| [EXT-R19-STAGE4-TOOLS](state/task_specs/EXT-R19-STAGE4-TOOLS.v1.json) | TODO | 等 Stage 3。 |
| [EXT-R19-STAGE5-DAILY](state/task_specs/EXT-R19-STAGE5-DAILY.v1.json) | TODO | 等 Stage 4。 |
| [EXT-R19-STAGE6-DEXTERITY](state/task_specs/EXT-R19-STAGE6-DEXTERITY.v1.json) | TODO | 等 Stage 5 和授权模型。 |
| [GLM-H12-103](state/task_specs/GLM-H12-103.v1.json) | TODO | 等键盘实际入口与十指身份验收。 |
| [GLM-H12-104](state/task_specs/GLM-H12-104.v1.json) | BLOCKED | 保留 HID 真值和采集门。 |
| [GLM-H11-103](state/task_specs/GLM-H11-103.v3.json) | TODO | 等独立装配执行，保留康复训练适配。 |
| [GLM-H17-115](state/task_specs/GLM-H17-115.v3.json) | TODO | 等实际日常操作与训练应用验证。 |
| [GLM-H01-101](state/task_specs/GLM-H01-101.v2.json) | BLOCKED | Elena 覆盖历史保留。第二真实资产与许可待冻结。 |

## 统计与运行边界

- ACCEPTED 95，BLOCKED 7，CANCELLED 8，IN_PROGRESS 3，READY 10，REVIEW_PENDING 13，REWORK 8，TODO 73。
- 截止 2026-12-03 10:51:17 +08，新增预算 0。当前生产基线 R18。统一候选与技术限制见 [本轮验收](evidence/reviews/post-stage2-20261202/review.md)。
