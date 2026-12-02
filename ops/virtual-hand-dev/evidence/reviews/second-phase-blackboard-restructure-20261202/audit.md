# 第二阶段与 Blackboard 重构审计

时间：2026-12-02 15:58 +08。边界：只核验证据、更新管理控制面、建立隔离验收门；没有合并 R19 脏工作树，也没有把未提交内容标为完成。

## 证据摘要

| 检查 | 命令/来源 | 结果 |
|---|---|---|
| R18 基线 | `git rev-parse` / remote compare | `4a3b32180585f18728c2e25b9f7431be3dfe665c`，远端一致 |
| R19 隔离提交 | branch/commit/tree/evidence | `7f20dc4b0a6f21b429d3d7a3f2ec8a5825788f7a`；提交证据 23/23 |
| R19 场景与轨迹 | `PhysicalGraspLab`、12 场景、NDJSON | 抓握/搬运/释放/双向交接/滑移/掉落/追踪丢失均有软件轨迹；来源为 REPLAY + UNITY_SIMULATION |
| 接触差分 | `python -B -m unittest tests.virtual_hand.test_compare_contact_traces` | 12/12 PASS，退出 0 |
| R19 已提交轨迹审计 | `audit-r19` | 12 traces / 2055 events / 3 `missing_contact_mirror`，退出 1 |
| R19 当前修复 | 定向 XML + PlayMode XML + `git status` | Contact 12/12；场景 1/2；MassFrictionComparison 未闭合；工作树脏且未提交 |
| 第二阶段 | 分支、提交、场景、轨迹、证据全量检索 | 未发现独立交付；固定腕主动平移/旋转、换指、重抓为 UNVERIFIED |
| GLM-H12-105 | branch `1567a645...`、源码、场景、8/8 XML | 只有直接类测试；无生产场景入口/实时键态/PlayMode，且改既有 asmdef；退回 REWORK |

## 管理裁决

- `CODEX-H08-003`：IN_PROGRESS → REVIEW_PENDING → ACCEPTED；工具通过并真实发现 R19 缺陷。
- 新增 `EXT-R19-STAGE2-INHAND`：READY → IN_PROGRESS，只代理用户已启动的外部会话，不创建重复会话。
- 新增 `EXT-FREE-HAND-SANDBOX`：BLOCKED，等待 Stage 2 与统一集成通过。
- `CODEX-H10-001` 规格升至 v3 并 BLOCKED，新增主动手指归因、固定腕和负对照门。
- `CODEX-R19-INTEGRATION-001` 规格升至 v3 并 BLOCKED，等待 H08/H09/H10/H11。
- `CODEX-H09-001`、`CODEX-H11-001` 进入 READY，并各自使用从 R19 干净提交创建的隔离 worktree。
- `GLM-H12-105`：REVIEW_PENDING → REWORK，并发送精确返工消息。

## 控制面修复

`role_blackboard.py` 原先没有把控制器已支持、协议已声明的 `add-task` / `register-batch` 暴露给 Codex。已补齐白名单，并显式限制只有 Codex 角色可执行。验证：GLM 注册批次被拒绝，Codex 请求进入控制器参数校验；没有暴露或绕过角色令牌。

Stage 2 v1 把说明文字拼进 `workdir`，首次工作区审计误报 `MISSING`。控制器不允许执行中直接换规格，因此按合法链 `IN_PROGRESS → BLOCKED → spec v2 → IN_PROGRESS` 修复机器路径；两次状态转换都明确标记为控制面归一化，没有停止或复制外部会话。最终 Blackboard v1359。

## 最终机器审计

- `audit_long_term_pool.py --machine-only`：211 项；缺失依赖 0；依赖环 0；退出 0。
- `audit_active_workspaces.py`（v1360）：29 个活跃任务绑定 29 个工作区；26 `OK_CLEAN`、3 `OK_DIRTY`、0 `MISSING`、0 READY 违规；退出 0。
- 角色网关定向测试 2/2、完整机制测试 75/75 通过；新增断言证明只有 Codex 可经网关执行 `add-task` / `register-batch`。
- 三个脏工作区均处于 `IN_PROGRESS`：外部 R19/Stage 2、GLM-H12-102 和刚领取的 DS-H15-023；没有把脏工作区释放为 READY。
- 重构控制面在 v1359 完成。随后 DeepSeek 固定会话合法领取 `DS-H15-023`，形成 v1360；human projection consistent，211 tasks / 315 messages；状态为 ACCEPTED 94、BLOCKED 6、CANCELLED 8、IN_PROGRESS 3、READY 14、REWORK 12、TODO 74。该增量是预期持续开发，不是重构冲突。

## 未闭合项

1. R19 脏修复需要原会话形成干净提交并使场景测试 2/2。
2. 第二阶段必须给出独立 SHA、固定腕主动运动轨迹和失败恢复证据。
3. H09/H11 新门需要执行；H10 等 Stage 2；最终集成仍无 SHA。
4. FreeHandSandbox 只有任务登记，没有实现、人工验收或真机证据。
5. 设备、人体、临床和真实握力均未验证。
