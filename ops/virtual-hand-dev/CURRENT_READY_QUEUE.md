# 当前持续执行队列

Blackboard v1573，218 项任务。本页使用同一张 [实时黑板](blackboard.md)。保留每个会话当前的一项主任务。同优先级先处理可执行返工。

## GLM

空闲时优先修复键盘及共享 Host 资格。H01/H02 实际骨骼诊断已验收，可取 P0 DIP。Qt 汉诺塔软件适配通过，H17-116 补真实 QML 拒绝事务。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | REWORK | P0 | — |
| [GLM-H02-103](state/task_specs/GLM-H02-103.v2.json) | READY | P0 | — |
| [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | REWORK | P1 | — |
| [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | REWORK | P1 | — |
| [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | REWORK | P1 | — |
| [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | REWORK | P1 | — |
| [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | REWORK | P1 | — |
| [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | REWORK | P1 | — |
| [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | REWORK | P1 | — |
| [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | REWORK | P2 | — |
| [GLM-H17-108](state/task_specs/GLM-H17-108.v2.json) | REWORK | P2 | — |
| [GLM-H17-109](state/task_specs/GLM-H17-109.v2.json) | REWORK | P2 | — |
| [GLM-H17-116](state/task_specs/GLM-H17-116.v1.json) | READY | P2 | — |

READY 2，REWORK 11，待审 0，依赖满足的 READY/REWORK 共 13。

## DeepSeek

沿用固定会话。H07-101 修复跨断点重采样与 Kalman 协方差。H14-101 新提交待审，H12-101 区分候选、授权和确认。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | IN_PROGRESS | P1 | — |
| [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | REWORK | P0 | — |
| [DS-H12-102](state/task_specs/DS-H12-102.v1.json) | READY | P0 | — |
| [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | REWORK | P1 | — |
| [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | REWORK | P1 | — |
| [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | REWORK | P1 | — |
| [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | REWORK | P2 | — |
| [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | REWORK | P2 | — |
| [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | REWORK | P2 | — |

READY 1，REWORK 7，待审 0，依赖满足的 READY/REWORK 共 8。

## Codex

H09 已通过当前 Stage 2 候选。外部专项处理同一步目标门，H15-003 并行推进唯一 Host 生产授权接线。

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
| [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v4.json) | REWORK | fb6cae52 已复核，v4 等同一步目标在既有 PhysicsStep 单次消费 |
| [CODEX-H10-001](state/task_specs/CODEX-H10-001.v5.json) | BLOCKED | H09 已通过，等待 Stage 2 同步步进门 |
| [CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v6.json) | BLOCKED | fb6cae52 为审查候选，修复后同 SHA 复跑 H08、H09、H10、H11 |
| [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v2.json) | BLOCKED | P0，等统一整合及授权接缝 |
| [EXT-R19-STAGE3-BIMANUAL](state/task_specs/EXT-R19-STAGE3-BIMANUAL.v1.json) | TODO | 等 Sandbox |
| [EXT-R19-STAGE4-TOOLS](state/task_specs/EXT-R19-STAGE4-TOOLS.v1.json) | TODO | 等 Stage 3 |
| [EXT-R19-STAGE5-DAILY](state/task_specs/EXT-R19-STAGE5-DAILY.v1.json) | TODO | 等 Stage 4 |
| [EXT-R19-STAGE6-DEXTERITY](state/task_specs/EXT-R19-STAGE6-DEXTERITY.v1.json) | TODO | 等 Stage 5 和许可 |

## 统计和证据

- ACCEPTED 101，BLOCKED 7，CANCELLED 8，IN_PROGRESS 1，READY 10，REWORK 19，TODO 72。
- 本轮新增 READY 2（GLM-H02-103、GLM-H17-116）。候选规格、工作区及依赖解除条件见 [20:20 审核](evidence/reviews/hb-20261202-2020.md)。
- 周期截止 2026-12-03 10:51:17 +08，预算增加 0。
