# 当前持续执行队列

Blackboard v1468，217 项任务。本页使用同一张 [实时黑板](blackboard.md)。保留每个会话当前的一项主任务。同优先级先处理可执行返工。

## GLM

继续既有 IN_PROGRESS。空闲时先解决键盘权限和十路终态，再补骨架和逐关节证据。适配器分别处理时间、权限与真实游戏结果。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | IN_PROGRESS | P1 | — |
| [GLM-H17-109](state/task_specs/GLM-H17-109.v2.json) | IN_PROGRESS | P2 | — |
| [GLM-H01-102](state/task_specs/GLM-H01-102.v2.json) | REWORK | P0 | — |
| [GLM-H02-107](state/task_specs/GLM-H02-107.v2.json) | REWORK | P0 | — |
| [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | REWORK | P0 | — |
| [GLM-H12-102](state/task_specs/GLM-H12-102.v1.json) | REWORK | P0 | — |
| [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | REWORK | P1 | — |
| [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | REWORK | P1 | — |
| [GLM-H17-101](state/task_specs/GLM-H17-101.v2.json) | REWORK | P1 | — |
| [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | REWORK | P1 | — |
| [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | REWORK | P1 | — |
| [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | REWORK | P1 | — |
| [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | REWORK | P1 | — |
| [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | REWORK | P2 | — |
| [GLM-H17-108](state/task_specs/GLM-H17-108.v2.json) | REWORK | P2 | — |

READY 0，REWORK 13，待审 0，依赖满足的 READY/REWORK 共 13。

## DeepSeek

沿用固定会话。继续 H12 有界键体、终态和资格。H10 接触规划读入已冻结 R19 软件回放，H15 在自身时钟下执行速度及加速度限幅。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | IN_PROGRESS | P0 | — |
| [DS-H12-102](state/task_specs/DS-H12-102.v1.json) | READY | P0 | — |
| [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | REWORK | P1 | — |
| [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | REWORK | P1 | — |
| [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | REWORK | P1 | — |
| [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | REWORK | P1 | — |
| [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | REWORK | P2 | — |
| [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | REWORK | P2 | — |
| [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | REWORK | P2 | — |

READY 1，REWORK 7，待审 0，依赖满足的 READY/REWORK 共 8。

## Codex

H09 与 Stage 2 的验收是统一基线门。H10-102 本地独立观测已验收，发布基线缺抓握类型。H15-003 实际授权输入接线可继续。

| 任务 | 状态 | 优先级 | 未满足任务门 |
| --- | --- | --- | --- |
| [CODEX-H15-003](state/task_specs/CODEX-H15-003.v1.json) | READY | P0 | — |
| [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | READY | P0 | — |
| [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | READY | P0 | — |
| [CODEX-H09-001](state/task_specs/CODEX-H09-001.v2.json) | REWORK | P1 | — |
| [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | READY | P1 | — |
| [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | READY | P1 | — |
| [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | READY | P1 | — |
| [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | READY | P1 | — |

READY 7，REWORK 1，待审 0，依赖满足的 READY/REWORK 共 8。

## 当前外部里程碑

| 项目 | 状态 | 门 |
| --- | --- | --- |
| [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v2.json) | IN_PROGRESS | 等待干净 Stage 2 提交和同物理步幂等 |
| [CODEX-H10-001](state/task_specs/CODEX-H10-001.v4.json) | BLOCKED | 等待 H09 闭合与 Stage 2 可复算证据 |
| [CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v5.json) | BLOCKED | H08、H09、H10、H11 在同一 SHA 复跑 |
| [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v2.json) | BLOCKED | P0，等统一整合及授权接缝 |
| [EXT-R19-STAGE3-BIMANUAL](state/task_specs/EXT-R19-STAGE3-BIMANUAL.v1.json) | TODO | 等 Sandbox |
| [EXT-R19-STAGE4-TOOLS](state/task_specs/EXT-R19-STAGE4-TOOLS.v1.json) | TODO | 等 Stage 3 |
| [EXT-R19-STAGE5-DAILY](state/task_specs/EXT-R19-STAGE5-DAILY.v1.json) | TODO | 等 Stage 4 |
| [EXT-R19-STAGE6-DEXTERITY](state/task_specs/EXT-R19-STAGE6-DEXTERITY.v1.json) | TODO | 等 Stage 5 和许可 |

## 统计和证据

- ACCEPTED 96，BLOCKED 7，CANCELLED 8，IN_PROGRESS 4，READY 8，REWORK 21，TODO 73。
- 本轮新增 READY 0。候选规格、工作区及依赖解除条件见 [18:14 审核](evidence/reviews/hb-20261202-1814.md)。
- 周期截止 2026-12-03 10:51:17 +08，预算增加 0。
