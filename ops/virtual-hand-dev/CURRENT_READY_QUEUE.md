# 当前持续执行队列

Blackboard v1631，218 项任务。本页使用同一张 [实时黑板](blackboard.md)。保留每个会话当前的一项主任务。同优先级先处理可执行返工。

## GLM

保持各会话一个主任务。优先键盘授权票据、H08 生产接触接线及 H07/H12 真实入口。F10 指针已完成软件适配验收；其余附明确反例。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [GLM-H17-109](state/task_specs/GLM-H17-109.v2.json) | IN_PROGRESS | P2 | — |
| [GLM-H02-103](state/task_specs/GLM-H02-103.v2.json) | REWORK | P0 | — |
| [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | REWORK | P0 | — |
| [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | REWORK | P1 | — |
| [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | REWORK | P1 | — |
| [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | REWORK | P1 | — |
| [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | REWORK | P1 | — |
| [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | REWORK | P1 | — |
| [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | REWORK | P1 | — |
| [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | REWORK | P2 | — |
| [GLM-H17-116](state/task_specs/GLM-H17-116.v1.json) | REWORK | P2 | — |
| [GLM-H17-108](state/task_specs/GLM-H17-108.v2.json) | REVIEW_PENDING | P2 | — |

READY 0，REWORK 10，待审 1，依赖满足的 READY/REWORK 共 10。

## DeepSeek

沿用固定会话。接着完成 H16-101 实际工具来源，H18-101 核对真实原文卡。H12-102 仍可独立领取。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | IN_PROGRESS | P2 | — |
| [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | REWORK | P0 | — |
| [DS-H12-102](state/task_specs/DS-H12-102.v1.json) | READY | P0 | — |
| [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | REWORK | P1 | — |
| [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | REWORK | P1 | — |
| [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | REWORK | P1 | — |
| [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | REWORK | P1 | — |
| [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | REWORK | P2 | — |
| [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | REWORK | P2 | — |

READY 1，REWORK 7，待审 0，依赖满足的 READY/REWORK 共 8。

## Codex

外部 609115b 有轨迹结构增量，Stage 2 v4 仍等待同一步目标门。H15-003 已由独立工作区领取。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [CODEX-H15-003](state/task_specs/CODEX-H15-003.v1.json) | IN_PROGRESS | P0 | — |
| [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | READY | P0 | — |
| [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | READY | P0 | — |
| [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | READY | P1 | — |
| [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | READY | P1 | — |
| [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | READY | P1 | — |
| [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | READY | P1 | — |

READY 6，REWORK 1，待审 0，依赖满足的 READY/REWORK 共 6。

## 当前外部里程碑

| 项目 | 状态 | 门 |
| --- | --- | --- |
| [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v4.json) | REWORK | 609115b 已复算 14 场景，v4 等固定步目标门和干净候选 |
| [CODEX-H10-001](state/task_specs/CODEX-H10-001.v5.json) | BLOCKED | H09 已通过当前隔离候选，等 Stage 2 v4 |
| [CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v6.json) | BLOCKED | H08、H09、H10、H11 在同一 SHA 复跑 |
| [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v2.json) | BLOCKED | P0，等统一整合及授权接缝 |
| [EXT-R19-STAGE3-BIMANUAL](state/task_specs/EXT-R19-STAGE3-BIMANUAL.v1.json) | TODO | 等 Sandbox |
| [EXT-R19-STAGE4-TOOLS](state/task_specs/EXT-R19-STAGE4-TOOLS.v1.json) | TODO | 等 Stage 3 |
| [EXT-R19-STAGE5-DAILY](state/task_specs/EXT-R19-STAGE5-DAILY.v1.json) | TODO | 等 Stage 4 |
| [EXT-R19-STAGE6-DEXTERITY](state/task_specs/EXT-R19-STAGE6-DEXTERITY.v1.json) | TODO | 等 Stage 5 和许可 |

## 统计和证据

- ACCEPTED 102，BLOCKED 7，CANCELLED 8，IN_PROGRESS 3，READY 7，REVIEW_PENDING 1，REWORK 18，TODO 72。
- 本轮新增 READY 0。未释放规格、独立工作区与解除条件见 [22:19 审核](evidence/reviews/hb-20261202-2219.md)。
- 周期截止 2026-12-03 10:51:17 +08，预算增加 0。
