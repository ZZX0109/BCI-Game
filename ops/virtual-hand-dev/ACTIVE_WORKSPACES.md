# 活跃任务工作区审计

- Blackboard：v2116；活跃任务 22；唯一目录 22。
- 状态：{'MISSING': 8, 'OK_CLEAN': 13, 'OK_DIRTY': 1}。READY违规：CODEX-H18-102, CODEX-H18-103, GLM-H13-020, GLM-H17-021, GLM-H14-101, GLM-H14-102, GLM-H16-103, GLM-H17-111。
- `OK_DIRTY` 对 IN_PROGRESS 只是观测状态，不代表任务完成；REVIEW_PENDING 应提交后保持干净。

| 任务 | owner | 状态 | 工作区状态 | 分支 | HEAD | dirty | workdir |
|---|---|---|---|---|---|---:|---|
| CODEX-H18-102 | codex | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-102` |
| CODEX-H18-103 | codex | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-103` |
| CODEX-R19-INTEGRATION-001 | codex | READY | OK_CLEAN | codex/virtual-hand-integration-candidate-20261202 | fb6cae52cc4a | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-virtual-hand-integration-candidate` |
| EXT-R19-STAGE2-INHAND | codex | REVIEW_PENDING | OK_DIRTY | codex/virtual-hand-stage2-inhand-r19 | d4b1692f6227 | 87 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-physical-grasp-r19` |
| DS-H07-101 | deepseek | REVIEW_PENDING | OK_CLEAN | agent/deepseek-h07-101-r19 | f8d60bb6f741 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h07-101` |
| GLM-H06-110 | glm | READY | OK_CLEAN | agent/glm-h06-110-bilateral-wrist | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-110` |
| GLM-H06-120 | glm | READY | OK_CLEAN | agent/glm-h06-120-sleeveless-default | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-120` |
| GLM-H08-110 | glm | READY | OK_CLEAN | agent/glm-h08-110-press-poke | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h08-110-press-poke` |
| GLM-H13-020 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h13-xri` |
| GLM-H14-101 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h14-101` |
| GLM-H14-102 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h14-102` |
| GLM-H16-103 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h16-103` |
| GLM-H17-021 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h17-021` |
| GLM-H17-111 | glm | READY | MISSING | - | - | - | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-111` |
| GLM-H01-103 | glm | REWORK | OK_CLEAN | agent/glm-h01-103 | 61fd98081d95 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h01-103` |
| GLM-H02-102 | glm | REWORK | OK_CLEAN | agent/glm-h02-102 | ae32c47498ce | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h02-102` |
| GLM-H02-104 | glm | REWORK | OK_CLEAN | agent/glm-h02-104 | 01fd4acdb051 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h02-104` |
| GLM-H03-101 | glm | REWORK | OK_CLEAN | agent/glm-h03-101 | 911ea739a334 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h03-101` |
| GLM-H05-101 | glm | REWORK | OK_CLEAN | agent/glm-h05-101 | 45608eaa738a | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h05-101` |
| GLM-H12-103 | glm | REWORK | OK_CLEAN | agent/glm-h12-103 | b73e46c30b4b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-103` |
| GLM-H12-106 | glm | REWORK | OK_CLEAN | agent/glm-h12-106 | 0e8d57015b61 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-106` |
| GLM-H18-101 | glm | REWORK | OK_CLEAN | agent/glm-h18-101 | 81694f61a623 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h18-101` |

机器可读明细：`state/active_workspace_audit.json`。共享同一worktree的Codex验收任务必须串行执行。
