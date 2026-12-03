# 工作区与 Git 隔离方案

状态：`PROVISIONED / MANUAL_DEVELOPMENT_READY`

## 已知基线与已创建隔离区（更新于 2026-11-28）

- 主仓：`C:\Users\Ait\Desktop\Neuralife`
- 观察分支：`codex/virtual-hand`
- 观察 HEAD：`cd978e766fff43c7565454c8b70a430cb995ae4e`
- 工作树存在大量已修改和未跟踪内容；Unity 下还有嵌套仓/共享 worktree 拓扑。
- 现有自动化 `bci-vr-2` 是暂停的另一条只调研流程，含旧模型约束；不得复用或恢复为本机制。

主工作树仍为 dirty，继续原样保留，不执行 stash/clean/reset/checkout。已验收隔离区如下：

| 任务 | worktree | 分支 | 已验收提交 |
|---|---|---|---|
| GLM-H01-001 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-pending-20261128\glm-game04` | `agent/glm-h01-vh72` | `4bd39bc` |
| DS-H05-001 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-pending-20261128\deepseek-algorithm` | `agent/deepseek-h05-vh72` | `5d18001` |

下一工程任务 `GLM-H02-003` 使用独立 worktree：`C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261128\glm-h02-joint-contract`，分支 `agent/glm-h02-joint-contract`，基线为 `4bd39bc`。

## 计划布局

控制面位于主仓 `ops/virtual-hand-dev/`，实际开发 worktree 位于主仓外的明确目录，避免污染当前 dirty tree：

```text
Neuralife/ops/virtual-hand-dev/      # 控制面，只由工具写 Blackboard
Neuralife-worktrees/
  VH72-pending-20261128/       # 已验收基线任务
  VH72-dev-20261128/           # 后续人工开发任务
```

每个任务另记录其真实 `repo_root`；嵌套 Unity 仓不得继承外层锁。锁键至少为规范化绝对 `repo_root + resource`。

## 新任务 worktree 的硬门禁

1. 用户已授权人工隔离开发；自动 72 小时周期仍须独立通过生产 handler、预算与路由门。
2. 对每个 repo root 保存 `status --porcelain=v2 --branch`、HEAD、上游、worktree list、submodule status、未跟踪文件。
3. 确认新目录不存在或为空；禁止覆盖既有目录。
4. 为每个角色冻结基分支、目标分支、允许路径、禁止路径和公共协议单写者。
5. 验证 worktree 目录互不嵌套、`.git` 指向不同工作树，并做哨兵文件隔离测试。
6. 任何 dirty 文件都不执行 stash/clean/reset/checkout/delete。

## 分支命名

- `agent/glm-<task>-<scope>`
- `agent/deepseek-<task>-<scope>`
- `codex/vh-<run-id>-integration`（仅在需要集成且另行确认基线时创建）

任务分支和本地 commit 已授权；正式 main 合并、远端 push 或发布仍需用户明确授权。

## 文件所有权

- Codex 单写：公共数据契约、Blackboard 00/01、验收矩阵、集成配置。
- GLM：其任务明确列出的 Unity/Qt/工程文件；不得改 DeepSeek 参考目录。
- DeepSeek：参考实现、标准样例、算法/实验报告；不得改正式 Unity/Qt 实现。
- 共享接口变更先发消息并升任务版本；未确认前各自保持旧接口。

## 集成流程

`DeepSeek 标准样例 -> Codex 接口/科学审查 -> GLM 工程实现 -> DeepSeek 一致性复核 -> Codex 集成与验收`。冲突由 Codex 基于 CURRENT_SPEC、用户授权、测试和证据裁决，不以模型投票决定。


## 2026-12-03 wrist supplement workspaces

Blackboard assignment created from the verified R20 candidate `a0fb6473cadd44de2255b57c502783893540dea2`. Formal cycle remains SAFE_STOP and has not been extended.

| Task / slot | Worktree | Branch | Exact base | State / boundary |
|---|---|---|---|---|
| GLM-H06-110 / GLM-01 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-110` | `agent/glm-h06-110-bilateral-wrist` | `a0fb6473cadd44de2255b57c502783893540dea2` | clean provisioned worktree; READY; controller + R20 PlayMode tests only |
| GLM-H06-120 / GLM-03 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h06-120` | `agent/glm-h06-120-sleeveless-default` | same | clean provisioned worktree; READY; generator + temporary Editor tests only |
| GLM-H06-111 / GLM-01 | reuse `glm-h06-110` after acceptance | same | accepted H06-110 commit | TODO; sequential anatomy mapper |
| GLM-H06-121 / GLM-03 | reuse `glm-h06-120` after dependencies | same | accepted generator/sandbox | TODO; no duplicate scene |
| CODEX-H06-120 | planned isolated Codex worktree | `codex/h06-120-sleeveless-prefab` | accepted unified R20 SHA | TODO; Prefab edit only after R20 + builder accepted |

The existing R20 integration worktree at `VH72-dev-20261201\r20-demo-integration` contains two untracked diagnostics files. They were not copied to either new worktree. A Blackboard message reserves `NeuralifeDemoController.cs` and `R20DemoIntegrationPlayModeTests.cs` for GLM-H06-110 so R20 integration will not edit them concurrently. Official Prefabs remain Codex-owned.

GLM-02 remains on the existing H12-106/H12 keyboard and piano queue. Slots label task routing only; this pass did not start or schedule model calls. Current local automation evidence does not verify three GLM 30-minute automations or a Luna 60-minute automation.

## 2026-12-03 通用能力增量工作区

本轮执行 `audit_active_workspaces.py`：22项活跃任务对应22个目录，13 clean、1 dirty、8 missing；8个既有READY缺目录任务为 CODEX-H18-102/103、GLM-H13-020、GLM-H14-101/102、GLM-H16-103、GLM-H17-021/111。它们不属于本次新增，需在后续单独补建工作区或调整状态。

| Task | Workspace/branch | Base | State | Ownership |
|---|---|---|---|---|
| GLM-H08-110 | `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261203\glm-h08-110-press-poke` / `agent/glm-h08-110-press-poke` | R20 `a0fb6473cadd44de2255b57c502783893540dea2` | clean provisioned, READY; not running | only new NonGrasp target/processor and task tests |
| GLM-H08-111 | provision only after H08-110 accepted | accepted H08-110 | TODO | push/slide/pull processor; no physics executor/owner |
| GLM-H09-110 | provision after H08 region contract accepted | accepted R20 integration head | TODO | geometric policy only; coordinator Codex-owned |
| CODEX-H09-110 | after H09 policy accepted | unified R20 head | TODO | sole BimanualGraspCoordinator |
| CODEX-H02-110 | after H06-110/H05-102/H15-102 accepted | unified R20 head | TODO | Demo mode UI after GLM releases controller |

Other new tasks remain TODO without worktrees until dependencies and a formal execution window are available. Current cycle SAFE_STOP; this table records preparation only.


## H17 generalized rehabilitation profile refinement

GLM-H17-120 v4 remains TODO; no active worktree was prepared in this SAFE_STOP management pass. Its profile configuration covers training mode, independent/natural-coupled/restricted-active finger control, and continuous exercise targets without replacing the production input path.
