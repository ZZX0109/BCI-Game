# 活跃任务工作区审计

- Blackboard：v1638；活跃任务 30；唯一目录 30。
- 状态：{'OK_CLEAN': 26, 'OK_DIRTY': 4}。READY违规：无。
- `OK_DIRTY` 对 IN_PROGRESS 只是观测状态，不代表任务完成；REVIEW_PENDING 应提交后保持干净。

| 任务 | owner | 状态 | 工作区状态 | 分支 | HEAD | dirty | workdir |
|---|---|---|---|---|---|---:|---|
| CODEX-H15-003 | codex | IN_PROGRESS | OK_DIRTY | codex/virtual-hand-authorized-manual-ingress | 885f5a78d4a7 | 6 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-h15-production-ingress` |
| CODEX-H05-002 | codex | READY | OK_CLEAN | agent/codex-h05-parity | e62b9079645b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h05-parity` |
| CODEX-H07-002 | codex | READY | OK_CLEAN | agent/codex-h07-002-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h07-002` |
| CODEX-H12-002 | codex | READY | OK_CLEAN | agent/codex-h12-acceptance-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h12-acceptance` |
| CODEX-H18-026 | codex | READY | OK_CLEAN | agent/codex-h18-026-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-026` |
| CODEX-H18-027 | codex | READY | OK_CLEAN | agent/codex-h18-027-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-027` |
| CODEX-H18-028 | codex | READY | OK_CLEAN | agent/codex-h18-028-r19 | 0532913caaee | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\codex-h18-028` |
| EXT-R19-STAGE2-INHAND | codex | REWORK | OK_DIRTY | codex/virtual-hand-stage2-inhand-r19 | 609115bf5e73 | 45 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\codex-physical-grasp-r19` |
| DS-H16-101 | deepseek | IN_PROGRESS | OK_DIRTY | agent/deepseek-h16-101-r19 | 049eb5248f2d | 1 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h16-101` |
| DS-H12-102 | deepseek | READY | OK_CLEAN | agent/deepseek-h12-102-unity-parity | 186bbc7234f6 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h12-102` |
| DS-H07-101 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h07-101-r19 | b69ff8c158db | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h07-101` |
| DS-H10-021 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h10-021-r19 | 76f14e4dc755 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h10-021` |
| DS-H12-101 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h12-101-r19 | 3d9b3d275b9b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h12-101` |
| DS-H14-023 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h14-023 | 08c8b3fc6383 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h14-023` |
| DS-H14-101 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h14-101-r19 | 1058a3f1c24d | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h14-101` |
| DS-H15-023 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h15-023 | 94ff334f4370 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h15-023` |
| DS-H18-101 | deepseek | REWORK | OK_CLEAN | agent/deepseek-h18-101-r19 | bf89c19e9966 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h18-101` |
| GLM-H12-101 | glm | IN_PROGRESS | OK_DIRTY | agent/glm-h12-101 | 8641a237f04f | 3 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-101` |
| GLM-H17-117 | glm | READY | OK_CLEAN | agent/glm-h17-117-pointer-continuity | f65d09a54a9f | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261202\glm-h17-117-pointer-continuity` |
| GLM-H17-108 | glm | REVIEW_PENDING | OK_CLEAN | agent/glm-h17-108-sokoban-adapter | a71222b10bdd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-108` |
| GLM-H17-109 | glm | REVIEW_PENDING | OK_CLEAN | agent/glm-h17-109-claw-adapter | 4d50a99a43d6 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-109` |
| GLM-H02-103 | glm | REWORK | OK_CLEAN | agent/glm-h02-103-r18 | f5a73bef4281 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h02-103` |
| GLM-H07-103 | glm | REWORK | OK_CLEAN | agent/glm-h07-103-r19 | 3ded01685061 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h07-103` |
| GLM-H08-022 | glm | REWORK | OK_CLEAN | agent/glm-h08-022 | 6890bdb14a5b | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h08-022` |
| GLM-H12-105 | glm | REWORK | OK_CLEAN | agent/glm-h12-105-r19 | ff9dc513e4a2 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h12-105` |
| GLM-H16-102 | glm | REWORK | OK_CLEAN | agent/glm-h16-102 | 9ced5d48f646 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h16-102` |
| GLM-H17-102 | glm | REWORK | OK_CLEAN | agent/glm-h17-102-r19 | 5917b5458565 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-102` |
| GLM-H17-104 | glm | REWORK | OK_CLEAN | agent/glm-h17-104-r19 | ad22232dc4ce | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-104` |
| GLM-H17-105 | glm | REWORK | OK_CLEAN | agent/glm-h17-105-r19 | bb6481defd14 | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-105` |
| GLM-H17-116 | glm | REWORK | OK_CLEAN | agent/glm-h17-116-hanoi-ingress | 0423859716cd | 0 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\glm-h17-116` |

机器可读明细：`state/active_workspace_audit.json`。共享同一worktree的Codex验收任务必须串行执行。
