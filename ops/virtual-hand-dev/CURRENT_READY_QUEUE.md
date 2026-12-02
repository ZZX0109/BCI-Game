# 当前持续执行队列

Blackboard v1592，218 项任务。本页使用同一张 [实时黑板](blackboard.md)。保留每个会话当前的一项主任务。同优先级先处理可执行返工。

## GLM

保持当前会话各一个主任务。DIP 和汉诺塔按真实反例返工，待审项不被重复领取。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | IN_PROGRESS | P1 | — |
| [GLM-H02-103](state/task_specs/GLM-H02-103.v2.json) | REWORK | P0 | — |
| [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | REWORK | P1 | — |
| [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | REWORK | P1 | — |
| [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | REWORK | P1 | — |
| [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | REWORK | P1 | — |
| [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | REWORK | P2 | — |
| [GLM-H17-108](state/task_specs/GLM-H17-108.v2.json) | REWORK | P2 | — |
| [GLM-H17-109](state/task_specs/GLM-H17-109.v2.json) | REWORK | P2 | — |
| [GLM-H17-116](state/task_specs/GLM-H17-116.v1.json) | REWORK | P2 | — |
| [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | REVIEW_PENDING | P0 | — |
| [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | REVIEW_PENDING | P1 | — |
| [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | REVIEW_PENDING | P1 | — |

READY 0，REWORK 9，待审 3，依赖满足的 READY/REWORK 共 9。

## DeepSeek

沿用固定会话。H14-101 从获准源绑定试次并封闭随机划分泄漏。H07、H12、H15 按各自现有返工回执推进。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | IN_PROGRESS | P1 | — |
| [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | REWORK | P0 | — |
| [DS-H12-102](state/task_specs/DS-H12-102.v1.json) | READY | P0 | — |
| [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | REWORK | P1 | — |
| [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | REWORK | P1 | — |
| [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | REWORK | P1 | — |
| [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | REWORK | P2 | — |
| [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | REWORK | P2 | — |
| [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | REWORK | P2 | — |

READY 1，REWORK 7，待审 0，依赖满足的 READY/REWORK 共 8。

## Codex

Stage 2 v4 仍等待同一步目标门及干净提交。H15-003 可在独立工作区推进唯一授权接线。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [CODEX-H15-003](state/task_specs/CODEX-H15-003.v1.json) | READY | P0 | — |
| [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | READY | P0 | — |
| [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | READY | P0 | — |
| [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | READY | P1 | — |
| [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | READY | P1 | — |
| [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | READY | P1 | — |
| [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | READY | P1 | — |

READY 7，REWORK 1，待审 0，依赖满足的 READY/REWORK 共 7。

## 当前外部里程碑

| 项目 | 状态 | 门 |
| --- | --- | --- |
| [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v4.json) | REWORK | v4 等固定步只提交一次目标和干净候选 |
| [CODEX-H10-001](state/task_specs/CODEX-H10-001.v5.json) | BLOCKED | H09 已通过当前隔离候选，等 Stage 2 v4 |
| [CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v6.json) | BLOCKED | H08、H09、H10、H11 在同一 SHA 复跑 |
| [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v2.json) | BLOCKED | P0，等统一整合及授权接缝 |
| [EXT-R19-STAGE3-BIMANUAL](state/task_specs/EXT-R19-STAGE3-BIMANUAL.v1.json) | TODO | 等 Sandbox |
| [EXT-R19-STAGE4-TOOLS](state/task_specs/EXT-R19-STAGE4-TOOLS.v1.json) | TODO | 等 Stage 3 |
| [EXT-R19-STAGE5-DAILY](state/task_specs/EXT-R19-STAGE5-DAILY.v1.json) | TODO | 等 Stage 4 |
| [EXT-R19-STAGE6-DEXTERITY](state/task_specs/EXT-R19-STAGE6-DEXTERITY.v1.json) | TODO | 等 Stage 5 和许可 |

## 统计和证据

- ACCEPTED 101，BLOCKED 7，CANCELLED 8，IN_PROGRESS 2，READY 8，REVIEW_PENDING 3，REWORK 17，TODO 72。
- 本轮新增 READY 0。未释放规格、独立工作区与解除条件见 [21:19 审核](evidence/reviews/hb-20261202-2119.md)。
- 周期截止 2026-12-03 10:51:17 +08，预算增加 0。
