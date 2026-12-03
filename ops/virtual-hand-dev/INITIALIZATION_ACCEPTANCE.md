# M0 机制初始化验收报告

报告状态：`M0_INIT_PARTIAL / BLOCKED_ON_EXTERNAL_ACCEPTANCE`  
日期：2026-11-27（Asia/Shanghai）  
范围：仅协作机制；M0 不占用 P0–P7 工程阶段；未启动正式 72 小时开发，未修改 Neuralife 游戏源码。

## 判定规则

- `PASS`：本轮实际运行并保存可复现证据。
- `PARTIAL`：机制或历史证据存在，但没有完成本轮端到端实测。
- `BLOCKED`：受模型、权限、设备或外部状态阻塞，已保存真实原因。
- `NOT_RUN`：尚未执行；不得解释为通过。
- `FAIL`：实际测试未满足要求。

## 20 项强制验收

| # | 验收项 | 状态 | 本轮证据/说明 |
|---:|---|---|---|
| 1 | 三个指定执行模型可真实调用并记录实际路由 | PARTIAL | GLM/DeepSeek 有 2026-11-27 同日 R3 历史路由证据；M0 未重新实调，Codex 精确宿主路由未证，不能继承为本轮调用 PASS |
| 2 | 三角色读取同一 Blackboard | PARTIAL | 单一 Blackboard 和读取接口已实测；未让三个指定外部执行模型在 M0 真实读取 |
| 3 | Codex 可更新总目标 | PASS | 角色认证、Region 00 写权限与版本冲突测试通过 |
| 4 | GLM/DeepSeek 不能修改总目标 | PASS | 错误角色令牌与越区写均被拒；同 Windows 身份下仍只是应用层隔离 |
| 5 | Codex 可派发完整规格任务 | PASS | 完整 JSON schema、空门禁拒绝和任务写入测试通过 |
| 6 | GLM/DeepSeek 可读取授权任务 | PARTIAL | 工具与权限测试通过；M0 未实际调用两个外部模型执行任务 |
| 7 | 执行者可更新进度并提交 REVIEW_PENDING | PASS | owner 权限、任务版本及状态机测试通过 |
| 8 | DeepSeek 可审查 GLM 并追加交互 | PASS | 结构化消息及 OPEN→ACKNOWLEDGED→RESOLVED→VERIFIED 测试通过 |
| 9 | Codex 可修复、回复并 ACCEPTED | PASS | 仅 Codex 可 ACCEPTED/CANCELLED；ACCEPTED 强制非空 evidence |
| 10 | 并发写不丢失 | PASS | 多进程并发追加保留全部消息；结构化历史禁止注入/删除/重排/篡改 |
| 11 | 中断后可恢复 | PASS | 原子替换、快照、哈希审计和 Codex 恢复测试通过 |
| 12 | 模型调用错误可记录与处理 | PASS | 未观测为 BLOCKED、路由不匹配为 FAIL；`record-error` 覆盖 401/403/429/5XX/TIMEOUT/UNAVAILABLE、尝试次数和最终失败，返回 BLOCKED_ERROR；fallback=false |
| 13 | 定时机制真实触发 | PASS（模拟层） | 前台 run-loop、240 分钟压缩时钟模拟、去重、重试、过期锁、预算/72h SAFE_STOP 均通过；生产 handler 仍未接入 |
| 14 | Chrome 交互链路实际完成一次 | BLOCKED_PENDING_CONFIRMATION | 发送消息属于对外代表性通信，需要用户在发送前确认；生成本地包不算完成 |
| 15 | 任务版本冲突可检测 | PASS | Blackboard 与任务 expected-version 冲突均拒绝 |
| 16 | 重复任务/操作不重复执行 | PASS | op-id 幂等、重复任务 ID 和相同调度 slot 防重通过 |
| 17 | 工作区不会互相覆盖 | PARTIAL | 隔离方案已写；因当前仓 dirty 且 72h 未授权，不创建 worktree，需正式启动前实测 |
| 18 | 用户项目与未提交内容不受破坏 | PASS | 只读审计后机制在独立目录构建；未改游戏源码、未执行 stash/clean/reset/checkout/delete |
| 19 | 暂停、恢复、停止功能 | PASS | 模拟态 pause→resume 保持模拟身份，stop 后为 STOPPED 且释放锁 |
| 20 | H01–H18 路线与任务模板可用 | PASS | Blackboard 内嵌路线、能力矩阵、Markdown/JSON 模板和 schema 已校验 |

本轮自动测试：`python -m py_compile` 4 个工具通过；`python -m unittest discover -s tests -v` 为 **37/37 PASS**（2026-11-27，约 9.2 秒）。这些 PASS 只证明机制逻辑，不证明外部模型、设备或虚拟手能力。

## 模型路由证据分层

历史同日证据（只作初始化输入，不冒充本轮机制调用）：

- ZCode R3：`new-provider/glm-5.3-flash`，界面记录与交付路径见原 R3 模型日志。
- DeepSeek R3：`tencent-tokenhub/deepseek-v4.1-flash`，会话选择与交付路径见原 R3 模型日志。
- Codex：当前宿主声明为 `sol5.6 medium`，但机制工具仍需保存本轮可核验记录。

Chrome `GPT-5.6 Sol max` 尚无本轮端到端回复证据。脱敏包 `m0-chrome-smoke-20261127` 已生成但状态为 `PREPARED_NOT_SENT`；预期路由只是一项配置，不是调用证明。

## 仓库与工作区证据

只读审计观察：主仓处于 `codex/virtual-hand`，观察 HEAD 为 `cd978e766fff43c7565454c8b70a430cb995ae4e`，工作树有大量已修改/未跟踪文件，Unity 还有嵌套仓/worktree。当前沙箱主进程读取 `.git` 时亦出现 `Permission denied`。因此 M0 不创建 worktree；正式启动前须在获准环境重新采集完整基线。

## 当前结论

统计：**15 PASS、4 PARTIAL、1 BLOCKED**。M0 不标记完成，即使机制文件齐备，也不能据此启动 72 小时周期。

尚需外部闭合：

1. 用户确认后，向 Codex/ZCode/DeepSeek/Chrome 发送最小无敏感数据冒烟任务，记录本轮实际路由、读取与回复。
2. 为 Codex/GLM/DeepSeek/Chrome 适配器配置独立环境令牌并运行 `provision-auth`；当前严格认证状态为 `BLOCKED_NOT_PROVISIONED`，仓库不保存明文。
3. 用户正式启动并授权创建 worktree 后，重新采集 dirty 基线并完成互不覆盖测试。
4. 为四个调度 job 接入真实 handler、会话恢复与费用来源；当前配置 `enabled=false`、scheduler `STOPPED`，不会误启动。
5. Chrome 真实发送、回复、Codex 决策链完成前，验收项 14 保持阻塞。

