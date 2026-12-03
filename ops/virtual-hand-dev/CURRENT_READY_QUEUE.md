# 当前持续执行队列

Blackboard任务总数：225；READY仅表示规格与依赖已冻结，可以执行；TODO不得自动领取。

| 负责人 | 顺序 | ID | 状态 | 优先级 | 未验收依赖 |
|---|---:|---|---|---|---|
| glm | 1 | GLM-H02-102 | REWORK | P0 | 无 |
| glm | 2 | GLM-H02-104 | REWORK | P0 | 无 |
| glm | 3 | GLM-H03-101 | REWORK | P0 | 无 |
| glm | 4 | GLM-H05-101 | REWORK | P0 | 无 |
| glm | 5 | GLM-H12-106 | REWORK | P0 | 无 |
| glm | 6 | GLM-H18-101 | REWORK | P0 | 无 |
| glm | 7 | GLM-H01-103 | REWORK | P1 | 无 |
| glm | 8 | GLM-H12-103 | REWORK | P1 | 无 |
| glm | 9 | GLM-H06-110 | READY | P0 | 无 |
| glm | 10 | GLM-H06-120 | READY | P0 | 无 |
| glm | 11 | GLM-H13-020 | READY | P1 | 无 |
| glm | 12 | GLM-H14-101 | READY | P1 | 无 |
| glm | 13 | GLM-H17-111 | READY | P1 | 无 |
| glm | 14 | GLM-H14-102 | READY | P2 | 无 |
| glm | 15 | GLM-H15-102 | READY | P2 | 无 |
| glm | 16 | GLM-H16-103 | READY | P2 | 无 |
| glm | 17 | GLM-H17-021 | READY | P2 | 无 |
| codex | 1 | CODEX-H18-102 | READY | P0 | 无 |
| codex | 2 | CODEX-H18-103 | READY | P0 | 无 |
| codex | 3 | CODEX-R19-INTEGRATION-001 | READY | P0 | EXT-R19-STAGE2-INHAND |

## 选择规则

- 每个执行模型只领取一个主任务：`IN_PROGRESS → REWORK → READY`。
- REVIEW_PENDING等待Codex；TODO等待依赖或源码冻结；BLOCKED保留外部门禁。
- 完成或阻塞后立即写Blackboard，再自动选择下一个READY；禁止从TODO绕过门禁。

## GLM槽位路由（本轮补充；未启动模型）

| 槽位 | 首要任务 | 后续 | 工作区 / 状态 |
|---|---|---|---|
| GLM-01 | GLM-H06-110 | GLM-H06-111（须前项验收） | `VH72-dev-20261203/glm-h06-110`；READY |
| GLM-02 | GLM-H12-106（原REWORK继续） | 原H12键盘/钢琴依赖队列 | 既有H12工作区；REWORK |
| GLM-03 | GLM-H06-120 | GLM-H06-121（须Sandbox验收） | `VH72-dev-20261203/glm-h06-120`；READY |

槽位是用户指定的三路开发分配，不代表三个自动化或会话已经运行。其他GLM REWORK/READY仍保留在上表，等待有序领取。

## 周期状态

Blackboard v2098；READY 12（GLM 9、Codex 3、DeepSeek 0）。正式周期 `SAFE_STOP`，截止 `2026-12-03 10:51:17 +08` 已到。本轮仅完成任务、规格、工作区及派发记录，不续期、不产生模型调用。
