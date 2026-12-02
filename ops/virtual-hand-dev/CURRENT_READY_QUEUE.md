# 当前持续执行队列

源：blackboard.md v1132（SHA-256 `44369277fc310c866034d1530065ba5b96224c5be10d358b9aae0eb4651dcab2`），207项任务。
状态计数：READY=10；IN_PROGRESS=2；REVIEW_PENDING=5；REWORK=1；TODO=104；ACCEPTED=83。
READY 表示任务依赖和执行范围已冻结；TODO 不得自动领取。每个执行模型保持一个主任务。

## READY

| 顺序 | 负责人 | 任务 ID | 优先级 | 任务版本 |
|---:|---|---|---|---:|
| 1 | codex | CODEX-H12-003 | P0 | 2 |
| 2 | codex | CODEX-H18-020 | P0 | 2 |
| 3 | codex | CODEX-H18-022 | P0 | 2 |
| 4 | codex | CODEX-H18-026 | P0 | 2 |
| 5 | codex | CODEX-H18-028 | P0 | 2 |
| 6 | codex | CODEX-H05-002 | P1 | 2 |
| 7 | codex | CODEX-H07-002 | P1 | 2 |
| 8 | codex | CODEX-H12-002 | P1 | 2 |
| 9 | codex | CODEX-H18-027 | P1 | 2 |
| 10 | deepseek | DS-H14-023 | P2 | 2 |

当前 GLM READY 数为 0；GLM-H12-102 仍在执行中。

## IN_PROGRESS

| 负责人 | 任务 ID | 优先级 | 任务版本 |
|---|---|---|---:|
| deepseek | DS-H15-023 | P1 | 15 |
| glm | GLM-H12-102 | P0 | 21 |

## REWORK

| 负责人 | 任务 ID | 优先级 | 任务版本 |
|---|---|---|---:|
| deepseek | DS-H10-020 | P2 | 5 |

## 选择规则

- 每个执行模型一次只执行一个主任务；完成、提交、阻塞或返工时立即更新黑板。
- REVIEW_PENDING 等待 Codex 审查；REWORK 优先于 READY；TODO 等待依赖和源代码冻结。
- 本文件是便于查看的快照；blackboard.md 是唯一共享事实源。
