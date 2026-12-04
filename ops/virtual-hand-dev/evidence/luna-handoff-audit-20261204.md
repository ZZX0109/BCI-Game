# Luna 接替 DeepSeek：待执行状态核对（2026-12-04）

用户指定 Luna Max 接替 DeepSeek 后续算法工作；`DS-*` 是历史任务 ID，不等于当前应调用 DeepSeek Harness。此前按 `owner=deepseek` 直接回答“没有给 DeepSeek 新任务”，遗漏了计划执行者 Luna，现予纠正。

## 当前事实

- Blackboard v2264：DeepSeek 历史归属 53 项，44 ACCEPTED、3 REVIEW_PENDING、4 PAUSED、1 TODO、1 CANCELLED；没有该 owner 的 READY/IN_PROGRESS。
- `DS-H12-101` 已于 2026-12-03 转为 ACCEPTED，旧交接计划中“优先续做 DS-H12-101”已失效，不应重复领取。
- Luna 已有一次内部 `gpt-5.6-luna`、max 的只读腕部参考审查（`evidence/reviews/wrist-supplement-20261203/source-and-luna-review.md`）；这不是 DS 任务执行，也没有可报告的外部 provider/gateway 路由或写入凭据。
- `config/models.json`、`config/workers.json`、`bin/blackboardctl.py`、`bin/role_blackboard.py`、`bin/worker.py` 仍只将 `deepseek` 作为算法执行角色。未发现 Luna 的已认证 Blackboard writer、领取记录或独立自动化。正式周期为 SAFE_STOP，已于 2026-12-03 10:51:17 +08 到期。

## Luna 接替候选顺序（尚非 READY 或已派发）

| 任务 | 当前状态 | 核对结果 |
| --- | --- | --- |
| DS-H12-102 | PAUSED | P0 键盘 Unity/Python parity；隔离工作区存在且干净，HEAD `901c6fe`。Luna 可优先接续，但须先冻结前一执行者的证据、规格和新路由。 |
| DS-H16-101 | PAUSED | 隔离工作区存在且干净，HEAD `6d31995`；作为后续候选。 |
| DS-H04-021、DS-H04-101 | PAUSED | 规格指向的隔离工作区尚不存在；进入执行队列前先核对源码与基线。 |
| DS-H04-020、DS-H07-101、DS-H18-101 | REVIEW_PENDING | 当前提交含 Codex 续做，先由非作者独立复核；若需返工再交 Luna，不能假称 Luna 已完成。 |
| DS-H08-110 | TODO | 前置 `GLM-H08-101` 为 REWORK、`CODEX-H08-112` 为 TODO；暂不能 READY。 |

## 解除交接阻塞的顺序

1. 在受控代码和凭据层建立 Luna 独立角色，不借用 DeepSeek 身份令牌；核验实际 provider/model/reasoning。保留原 DS 任务 ID、历史提交和审计链。
2. 对可接续任务生成下一版规格，记录原 owner 与 Luna 执行者、准确 worktree/HEAD、前一执行证据和文件所有权；通过受控事务迁移，不直接改 canonical Blackboard。
3. 只有在有效运行授权、预算、真实模型会话和写入门禁齐备后，才将候选从 PAUSED 转为可领取并记录 Luna 的实际领取与交付。不得把本审计或自动化配置算作模型调用。

## 2026-12-04 14:32 控制面更新

- 保留原 DS 任务 ID、`owner=deepseek` 和已验收历史；经 `codex-blackboard.ps1 delegate-task` 为全部 8 项非终态 DS 任务写入 `executor_role=luna`，每项版本递增并留审计日志。3 项仍 REVIEW_PENDING、4 项仍 PAUSED、1 项仍 TODO；没有伪造 Luna 领取或交付。
- 为 Luna 建立独立的 `NEURALIFE_LUNA_TOKEN` 角色记录及当前用户 DPAPI 凭据，`luna-blackboard.ps1 status` 已成功读取一致的共享黑板。Luna 不能领取 PAUSED 任务；原 DeepSeek 对委派任务不能再执行状态迁移。角色和任务 ID 保持分离。
- 更新 `blackboardctl.py`、角色网关和 worker 的任务选择逻辑：按 `executor_role` 选执行者，历史 owner 仅作归属。模型配置登记 `gpt-5.6-luna/max`，provider 暂未核验（`null`），不将内部模型标签写成外部网关事实。
- 正式调度仍 SAFE_STOP；本更新只建立领取权限和审核可见性。没有启动 Luna 模型、没有延长周期、没有新增调用预算；旧 DeepSeek 调度器也未被重新启动。
- 在隔离的临时 Blackboard 副本中，已验证委派任务 `DS-H12-102` 从 READY 领取：Luna 独立凭据成功将其置为 IN_PROGRESS，原 DeepSeek 凭据被拒绝；临时目录销毁，正式任务仍 PAUSED。另验证 worker 选任务按 `executor_role` 而非历史 owner。此为控制面测试，不是 Luna 模型任务执行。
- `config/workers.json` 中 DeepSeek worker bridge 已禁用，防止旧调度误调用；Luna bridge 也保持禁用，待新的正式周期和实际路由验证。`worker.py doctor` 返回 `READY_DORMANT`，两者状态均为 `DISABLED`、调度为 `SAFE_STOP`；Luna 的独立手动 Blackboard 网关可读且在临时副本可领取。
