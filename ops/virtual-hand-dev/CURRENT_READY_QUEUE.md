# 当前持续执行队列

Blackboard任务总数：237；READY仅表示规格与依赖已冻结，可以执行；TODO不得自动领取。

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
| glm | 11 | GLM-H08-110 | READY | P0 | 无 |
| glm | 12 | GLM-H13-020 | READY | P1 | 无 |
| glm | 13 | GLM-H14-101 | READY | P1 | 无 |
| glm | 14 | GLM-H17-111 | READY | P1 | 无 |
| glm | 15 | GLM-H14-102 | READY | P2 | 无 |
| glm | 16 | GLM-H16-103 | READY | P2 | 无 |
| glm | 17 | GLM-H17-021 | READY | P2 | 无 |
| codex | 1 | CODEX-H18-102 | READY | P0 | 无 |
| codex | 2 | CODEX-H18-103 | READY | P0 | 无 |
| codex | 3 | CODEX-R19-INTEGRATION-001 | READY | P0 | EXT-R19-STAGE2-INHAND |

## 选择规则

- 每个执行模型只领取一个主任务：`IN_PROGRESS → REWORK → READY`。
- REVIEW_PENDING等待Codex；TODO等待依赖或源码冻结；BLOCKED保留外部门禁。
- 完成或阻塞后立即写Blackboard，再自动选择下一个READY；禁止从TODO绕过门禁。


## 2026-12-03 功能缺口派发与周期状态

- Blackboard v2116：237项，ACCEPTED 144、READY 12、TODO 50；任务池校验0个缺失依赖、0个循环。GLM-H08-110是本轮新增任务中唯一READY项，干净worktree已建；GLM-H09-111及其他新增项按依赖保持TODO。
- 当前正式周期SAFE_STOP，截止2026-12-03 10:51:17 +08已到；本轮未调用GLM/DeepSeek或运行Unity测试。READY表示可领取，不代表已启动模型。
- 活跃工作区审计仍有8项历史READY缺工作区：CODEX-H18-102/103、GLM-H13-020、GLM-H14-101/102、GLM-H16-103、GLM-H17-021/111；本轮未重置或覆盖这些任务。
- GLM-H15-102因旧worktree缺失由READY转TODO并升版；不得将此任务误认为可立即领取。
