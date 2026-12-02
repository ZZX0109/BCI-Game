# 活跃任务工作区审计

- Blackboard：v1234；活跃任务 25；唯一目录 24。
- 状态：{'OK_CLEAN': 24, 'OK_DIRTY': 1}。READY违规：无。
- `OK_DIRTY` 对 IN_PROGRESS 只是观测状态，不代表任务完成；REVIEW_PENDING 应提交后保持干净。

| 任务 | owner | 状态 | 工作区状态 | 分支 | HEAD | dirty | workdir |
|---|---|---|---|---|---|---:|---|
| EXT-R19-PHYSICAL-GRASP | codex | IN_PROGRESS | OK_DIRTY | codex/virtual-hand-physical-grasp-r19 | 4a3b32180585 | 14 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-physical-grasp-r19` |
| CODEX-H05-002 | codex | READY | OK_CLEAN | agent/codex-h05-parity | e62b9079645b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h05-parity` |
| CODEX-H07-002 | codex | READY | OK_CLEAN | agent/codex-h07-002-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h07-002` |
| CODEX-H08-003 | codex | READY | OK_CLEAN | agent/codex-h08-differential | e62b9079645b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h08-differential` |
| CODEX-H12-002 | codex | READY | OK_CLEAN | agent/codex-h12-acceptance-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h12-acceptance` |
| CODEX-H12-003 | codex | READY | OK_CLEAN | agent/codex-h12-003-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h12-003` |
| CODEX-H18-020 | codex | READY | OK_CLEAN | agent/codex-h18-contract | a8ce86d4babb | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-contract` |
| CODEX-H18-022 | codex | READY | OK_CLEAN | agent/codex-h18-contract | a8ce86d4babb | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-contract` |
| CODEX-H18-026 | codex | READY | OK_CLEAN | agent/codex-h18-026-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-026` |
| CODEX-H18-027 | codex | READY | OK_CLEAN | agent/codex-h18-027-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-027` |
| CODEX-H18-028 | codex | READY | OK_CLEAN | agent/codex-h18-028-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-028` |
| DS-H07-101 | deepseek | READY | OK_CLEAN | agent/deepseek-h07-101-r19 | 99382ba291ea | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h07-101` |
| DS-H12-101 | deepseek | READY | OK_CLEAN | agent/deepseek-h12-101-r19 | 99382ba291ea | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h12-101` |
| DS-H14-101 | deepseek | READY | OK_CLEAN | agent/deepseek-h14-101-r19 | 99382ba291ea | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h14-101` |
| DS-H16-101 | deepseek | READY | OK_CLEAN | agent/deepseek-h16-101-r19 | 99382ba291ea | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h16-101` |
| DS-H18-101 | deepseek | READY | OK_CLEAN | agent/deepseek-h18-101-r19 | 99382ba291ea | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h18-101` |
| DS-H10-020 | deepseek | REVIEW_PENDING | OK_CLEAN | agent/deepseek-h10-020 | 570c62701d66 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h10-inhand-oracle` |
| DS-H14-023 | deepseek | REVIEW_PENDING | OK_CLEAN | agent/deepseek-h14-023 | 08c8b3fc6383 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h14-023` |
| DS-H15-023 | deepseek | REVIEW_PENDING | OK_CLEAN | agent/deepseek-h15-023 | adb34d8d6b93 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h15-023` |
| GLM-H08-022 | glm | READY | OK_CLEAN | agent/glm-h08-022 | ef1a49650b00 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h08-022` |
| GLM-H16-102 | glm | READY | OK_CLEAN | agent/glm-h16-102 | 84ff3626d0eb | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h16-102` |
| GLM-H01-104 | glm | REWORK | OK_CLEAN | agent/glm-h01-104 | 63d8718affaf | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h01-104` |
| GLM-H10-102 | glm | REWORK | OK_CLEAN | agent/glm-h10-102 | 7f5945b8294c | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h10-102` |
| GLM-H12-101 | glm | REWORK | OK_CLEAN | agent/glm-h12-101 | 327fe92f5003 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-101` |
| GLM-H12-102 | glm | REWORK | OK_CLEAN | agent/glm-h12-102 | ab484d9e3dab | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-102` |

机器可读明细：`state/active_workspace_audit.json`。共享同一worktree的Codex验收任务必须串行执行。
