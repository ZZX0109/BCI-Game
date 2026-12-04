# 活跃任务工作区审计

- Blackboard：v2139；活跃任务 19；唯一目录 19。
- 状态：{'OK_DIRTY': 4, 'OK_CLEAN': 15}。READY违规：无。
- `OK_DIRTY` 对 IN_PROGRESS 只是观测状态，不代表任务完成；REVIEW_PENDING 应提交后保持干净。

| 任务 | owner | 状态 | 工作区状态 | 分支 | HEAD | dirty | workdir |
|---|---|---|---|---|---|---:|---|
| EXT-R19-STAGE2-INHAND | codex | REVIEW_PENDING | OK_DIRTY | codex/virtual-hand-stage2-inhand-r19 | d4b1692f6227 | 87 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-physical-grasp-r19` |
| DS-H04-020 | deepseek | IN_PROGRESS | OK_DIRTY | agent/deepseek-h04-020 | f357f14c8d79 | 4 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h04-reconstruction` |
| DS-H07-101 | deepseek | REVIEW_PENDING | OK_CLEAN | agent/deepseek-h07-101-r19 | f8d60bb6f741 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h07-101` |
| GLM-H06-110 | glm | IN_PROGRESS | OK_DIRTY | agent/glm-h06-110-bilateral-wrist | a0fb6473cadd | 10 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-110` |
| GLM-H18-101 | glm | IN_PROGRESS | OK_DIRTY | agent/glm-h18-101 | 81694f61a623 | 3 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h18-101` |
| GLM-H06-120 | glm | READY | OK_CLEAN | agent/glm-h06-120-sleeveless-default | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-120` |
| GLM-H08-101 | glm | READY | OK_CLEAN | agent/glm-h08-101-contact-regions | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261204\glm-h08-101-contact-regions` |
| GLM-H08-110 | glm | READY | OK_CLEAN | agent/glm-h08-110-press-poke | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h08-110-press-poke` |
| GLM-H10-110 | glm | READY | OK_CLEAN | agent/glm-h10-110-object-profiles | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h10-110-object-profiles` |
| GLM-H14-101 | glm | READY | OK_CLEAN | agent/glm-h14-101 | 40546ec6879f | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h14-101` |
| GLM-H17-021 | glm | READY | OK_CLEAN | agent/glm-h17-021-dispatch | f2bf95cc0273 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h17-021` |
| GLM-H17-120 | glm | READY | OK_CLEAN | agent/glm-h17-120-rehab-profiles | a0fb6473cadd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h17-120-rehab-profiles` |
| GLM-H01-103 | glm | REWORK | OK_CLEAN | agent/glm-h01-103 | 61fd98081d95 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h01-103` |
| GLM-H02-102 | glm | REWORK | OK_CLEAN | agent/glm-h02-102 | ae32c47498ce | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h02-102` |
| GLM-H02-104 | glm | REWORK | OK_CLEAN | agent/glm-h02-104 | 01fd4acdb051 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h02-104` |
| GLM-H03-101 | glm | REWORK | OK_CLEAN | agent/glm-h03-101 | 911ea739a334 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h03-101` |
| GLM-H05-101 | glm | REWORK | OK_CLEAN | agent/glm-h05-101 | 45608eaa738a | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h05-101` |
| GLM-H12-103 | glm | REWORK | OK_CLEAN | agent/glm-h12-103 | b73e46c30b4b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-103` |
| GLM-H12-106 | glm | REWORK | OK_CLEAN | agent/glm-h12-106 | 24aa7f927206 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-106` |

机器可读明细：`state/active_workspace_audit.json`。共享同一worktree的Codex验收任务必须串行执行。
