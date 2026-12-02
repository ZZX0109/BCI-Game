# 当前持续执行队列

源：blackboard.md v1189；12 项 READY。
READY 表示依赖、工作树和验收边界已冻结；blackboard.md 是唯一共享事实源。每个执行模型按优先级先处理 REWORK，再从 READY 领取一个主任务。

## READY

| 顺序 | 负责人 | 任务 ID | 优先级 | 任务版本 | 阶段 |
|---:|---|---|---|---:|---|
| 1 | codex | CODEX-H12-003 | P0 | 2 | P4-HID-TRUTH-REPLAY-CONTRACT |
| 2 | codex | CODEX-H18-020 | P0 | 2 | P1-RESOURCE-LICENSE-VERSION-GATE |
| 3 | codex | CODEX-H18-022 | P0 | 2 | P1-CROSS-ENGINE-CANONICAL-HASH-GATE |
| 4 | codex | CODEX-H18-026 | P0 | 2 | M1-NATIVE-EXECUTION-RECEIPT-GATE |
| 5 | codex | CODEX-H18-028 | P0 | 2 | M1-WORKTREE-COMMIT-ADMISSION-MANIFEST |
| 6 | codex | CODEX-H05-002 | P1 | 2 | P2-CROSS-LANGUAGE-PARITY |
| 7 | codex | CODEX-H07-002 | P1 | 2 | P2-TRACKING-STABILITY-DIFFERENTIAL-GATE |
| 8 | codex | CODEX-H12-002 | P1 | 2 | P2-UNIFIED-ACCEPTANCE-RUNNER |
| 9 | codex | CODEX-H18-027 | P1 | 2 | M1-DEADLINE-RECOVERY-SANDBOX |
| 10 | glm | GLM-H08-022 | P1 | 2 | P3-CONTACT-EPISODE-EVIDENCE-LOGGER |
| 11 | deepseek | DS-H14-023 | P2 | 2 | R3-MULTIMODAL-FUSION-MISSINGNESS |
| 12 | glm | GLM-H16-102 | P2 | 2 | LONG-TERM-V112-102 |

## 当前状态计数

| 状态 | 数量 |
|---|---:|
| ACCEPTED | 87 |
| READY | 12 |
| REVIEW_PENDING | 1 |
| REWORK | 5 |
| BLOCKED | 1 |
| CANCELLED | 1 |
| TODO | 100 |

## 选择规则

- 每个执行模型一次保持一个主任务；有 REWORK 时先处理返工。
- 依赖、冻结文件和证据格式见对应任务规格与 task-freezes。
- 此文件是快照，不替代 Blackboard。
