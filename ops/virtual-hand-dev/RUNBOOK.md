# M0 与首周期操作手册

## 1. 初始化/状态检查

```powershell
Set-Location <agent_ops>
python .\bin\blackboardctl.py --root . init
python .\bin\blackboardctl.py --root . status
python .\bin\routecheck.py --root . check
python .\bin\scheduler.py --root . status
python -m unittest discover -s .\tests -v
```

`init` 必须幂等；已存在的 Blackboard 不得被无条件重置。测试使用临时目录，不得修改正式状态。

Blackboard 读取不要求令牌，写入默认严格认证。首次接入角色时，由用户/适配器安全地向各自进程注入四个 `NEURALIFE_*_TOKEN`，再运行：

```powershell
python .\bin\blackboardctl.py --root . provision-auth
```

工具只落盘随机盐与 PBKDF2 哈希；真实令牌不得写入命令、仓库、报告或日志。同一 Windows 账户仍可绕过应用工具，因此这不是 OS 级隔离。

## 2. 正式启动前检查表

以下全部满足前，禁止启用调度：

- 用户明确说“启动首个 72 小时周期”，并确认开始时间/时区；
- 冻结预算、调用上限、允许操作、设备、网络、数据/隐私和停止条件；
- 三个执行角色实际路由核验通过；本周期已启用 Chrome 可选顾问，因此其真实路由和交互证据也必须通过；
- 仓库 dirty 基线、嵌套 repo/worktree 拓扑和回滚点已保存；
- 独立工作区隔离测试通过；
- CYCLE-01 任务已分别映射到冻结的 P0–P7，完整规格已填满且依赖满足；
- GPU、Unity 构建和 VR 设备资源锁已定义；
- 用户原始未提交文件不在任何任务写范围；
- M0 关键验收无未裁决 FAIL，并且所有启动硬门有可核验记录。

## 3. 路由记录

每个模型的实际调用结果由适配器或人工证据输入路由工具。只记录界面/API 实际显示，不根据角色名推断。预期与实际不一致时保持阻塞，不替换模型。

```powershell
python .\bin\routecheck.py --root . check
# `record` 只接受本地 UTF-8 JSON 会话证据文件；必须含 provider/model/effort、session_id、task_id、
# started_at/ended_at、最终 status，失败时还必须含 failure。会话可以新建或复用；
# session_id/task_id 只用于追溯实际上下文，不作为验收或路由门禁。
python .\bin\routecheck.py --root . record --role glm --evidence-file <local-session-evidence.json>
```

## 4. 启动（完成真实门证据后执行）

正式授权后才可：

1. 创建 run ID 与不可变启动清单；
2. 创建隔离 worktree；
3. 将批准任务写入 Blackboard；
4. 重新核验模型路由；
5. 根据真实证据建立三份位于控制面根内的 PASS JSON（route/workspace/M0），在候选门文件中写相对路径和 SHA-256；必须含用户授权引用/时间、预算及硬停止、72 小时一致。首周期可使用 `limit=0, paid_calls_allowed=false` 的“零额外付费”门；此模式只允许适配器报告零成本，首次正成本回执立即 `SAFE_STOP`；
6. 由已认证 Codex 运行 `python .\bin\scheduler.py --root . sign-gate --input-file <candidate.json>`，使用 Codex 环境令牌 HMAC 签发 `state/start_gate.json`；手写 PASS、外部路径或哈希漂移均拒绝；
7. 经用户确认后把 `config/scheduler.json` 的 `enabled` 改为 `true`，显式 `start`，再以前台 `run-loop` 驱动；
8. 保存启动时间、72 小时截止、预算和授权证据。

```powershell
python .\bin\scheduler.py --root . start
python .\bin\scheduler.py --root . run-loop --once --poll-seconds 1
```

任何启动门缺失都会拒绝。四个 job 均绑定 `builtin:*` 本地 handler；handler 只生成持久化交接清单和证据，不调用模型、不修改游戏源码，也不冒充外部角色已经完成工程任务。外部适配器必须通过 `claim / heartbeat / complete` 报告真实会话。

每个 run 在 `logs/scheduler/run-ledger.jsonl` 以统一结构记录 `scheduled/start/end/result/missed_reason/session/commit/test/usage`。自动触发和下列人工派发共用角色锁、资源锁与预算账本：

```powershell
python .\bin\scheduler.py --root . dispatch --job-id glm-engineering --task-id <task-id> --run-id <stable-id>
python .\bin\scheduler.py --root . once
```

生产桌面使用 `scheduler-service.ps1 -Action InstallRecurring` 安装每5分钟一次的短生命周期巡检。每次执行 `run-loop --once`，正常退出；中断不会把调度误判成长期存活，下一次触发会自动恢复。`once` 只处理已经排队的本地 handler，不重新启动或延长72小时周期。

调度周期固定为 GLM 60 分钟、DeepSeek 90 分钟、Codex 轻检 60 分钟、Codex 完整审查+Chrome 120 分钟。短周期只允许在临时测试配置中使用。

为避免双重调用，Codex App heartbeat 是 Codex 检查和 Chrome 传输的唯一实际执行器；ZCode 原生自动化 `automation-73c3fc22-5950-4905-a42b-e77d5ecdfef8` 是 GLM 60 分钟任务的唯一周期执行器；DeepSeek Harness 原生自动化 `Neuralife-DeepSeek-90m` 是 DeepSeek 90 分钟任务的唯一周期执行器。外部 scheduler 的四个 job 均为 `ledger_only`，只保留同频时间槽、run cap、查活与审计证据，不重复调用模型。`worker.py` 仅保留给显式恢复或人工派发。

首个 72 小时周期还有独立的自动 run 硬上限：GLM 72、DeepSeek 48、Codex 轻检 72、Codex 完整审查/Chrome 36，总计 228。到达任一上限即安全停止；人工派发不伪装成自动周期次数。

## 5. 暂停

暂停停止新派发，不杀死正在执行的安全保存步骤：

```powershell
python .\bin\scheduler.py --root . pause --reason "<reason>"
```

各角色写检查点、释放资源锁、记录未提交内容和恢复动作。暂停不等于完成或授权续期。

## 6. 恢复

恢复前重新检查用户授权、路由、预算、截止时间、资源锁、仓库基线漂移和任务版本：

```powershell
python .\bin\scheduler.py --root . resume --reason "<reason>"
```

过期租约不得直接重跑；先确认原进程已终止，并从最后安全检查点恢复。相同操作 ID/任务尝试号必须幂等。

会话运行期间按租约发送心跳；恢复命令会把超过 `lock_stale_seconds` 的会话标为死亡、释放角色/资源锁，并按持久退避进入重试：

```powershell
python .\bin\scheduler.py --root . heartbeat --run-id <run-id>
python .\bin\scheduler.py --root . recover
```

## 7. 停止

用户停止、预算上限、安全风险、不可恢复损坏或 72 小时到期时：

```powershell
python .\bin\scheduler.py --root . stop --reason "<reason>"
```

停止后：不派发新任务；保存 Blackboard/快照/审计/证据；结束或取消外部调用；释放资源；列出未完成、未测、dirty 内容和下一次恢复条件。不得自动续期。

## 8. Blackboard 操作原则

```powershell
python .\bin\blackboardctl.py --help
```

每次写入携带 role、op-id 和 expected-version。遇到版本冲突先重读再重放业务意图，禁止盲目覆盖。恢复快照仅 Codex 可执行；恢复前后都保存哈希和审计事件。

## 9. Chrome 交换

工具先在 `--privacy-attested` 门禁下生成本地脱敏 outbound packet，并记录 task ID 与 120 分钟间隔；默认不发送。人工或受控浏览器真实传输必须提交本地 transmission 证据文件，随后以回复文件及本地 reply 证据登记回复。Codex 再标记 `ADOPT / MODIFY / REJECT` 及理由，最后用 `validate-120` 核验 transmission + reply + decision 均真实、证据未漂移且决策已落盘。`PREPARED_NOT_SENT` 永不算成功。`mock-transmit` 只测试状态机，最终状态为 `DECIDED_TEST_ONLY`，不能通过真实链路门禁。

用户代为向本地 Harness 派发时，使用 `bin/manual_dispatch.py record` 登记正式回执。回执绑定任务文件哈希、角色、会话、发送时间、transport 和本地证据哈希并写入 `state/manual_dispatches.json`，主流程可用 `status` 验证后登记。DeepSeek 可使用新会话或复用既有会话；会话 ID 只用于追溯，不作为验收门槛，也不禁止跨任务复用。

DeepSeek 自动适配器为 `bin/deepseek_headless.mjs`。它通过已安装的 `DeepSeek Harness.exe` 加载 packaged CLI，固定注入 `--profile headless --json`，每个进程处理一个受控任务；允许使用 `--session-id` 复用既有会话，但拒绝 profile 覆盖。可用下述命令只验证装配而不发送任务：

```powershell
$env:ELECTRON_RUN_AS_NODE='1'
& "$env:LOCALAPPDATA\Programs\DeepSeek Harness\DeepSeek Harness.exe" .\bin\deepseek_headless.mjs --help
```

## 10. 故障分级

- 路由错误/无权限/401：阻塞该角色，保存原始错误；
- 429/5xx/临时网络：有限重试+退避，超过上限阻塞；
- Blackboard 格式或哈希损坏：停止写入，Codex 从已校验快照恢复；
- worktree/dirty 冲突：停止相关写任务，不清理用户文件；
- 资源锁陈旧：先证明原持有者失效，再由 Codex 审计回收；
- 敏感信息风险：停止外传并对交换包重新脱敏。

## 11. Windows 持久服务（安全安装）

安装脚本只注册一个**禁用状态**的 Windows 计划任务，不会启动任务，也不会修改 `config/scheduler.json` 的 `enabled=false`。正式启用仍必须另行满足 signed gate 并获得用户明确授权。

```powershell
.\bin\scheduler-service.ps1 -Action Status
.\bin\scheduler-service.ps1 -Action InstallDisabled -WhatIf
.\bin\scheduler-service.ps1 -Action InstallDisabled
Get-ScheduledTask -TaskName Neuralife-VirtualHand-Scheduler
```

只有用户明确要求移除服务注册时才执行：

```powershell
.\bin\scheduler-service.ps1 -Action Uninstall
```

## 12. 三角色生产 Worker（默认休眠）

`config/workers.json` 与 `bin/worker.py` 是显式恢复和人工派发到真实 CLI 的受控桥：Codex
使用 `codex exec`，GLM 使用固定 `new-provider/glm-5.3-flash` 的 ZCode 启动器，DeepSeek
使用允许新建或复用会话的 packaged headless Harness。常规周期不经过该桥，而由三套已经核验的
原生自动化执行；Chrome 仍是独立证据链，不是 GLM/DeepSeek 启动门槛。

```powershell
python .\bin\worker.py --root . doctor
python .\bin\worker.py --root . dry-run --run-id <queued-run-id>
```

`doctor` 和 `dry-run` 不调用模型。只有显式恢复/人工派发、`enabled=true`、运行态为
`RUNNING`、三角色路由证据包含任务/会话/时间且未过期、start gate 已由调度器验证且文件
哈希未变化时，才允许把指定队列交给 Worker。Worker 以参数数组启动子进程，周期心跳，保存并哈希
stdout/stderr，严格核对 provider/model/effort，并把 commit、test、token、cost 和完成
状态写入统一 run ledger。缺任一回执字段即失败并进入既有重试/恢复流程，不做模型替换。

Worker 每次都以正式 `blackboard.md` 为唯一任务状态源：自动 GLM/DeepSeek run 只选择
`IN_PROGRESS`、`REWORK` 或 `READY`，`TODO` 由 Codex 按依赖审查后释放。跳过待审、已验收、阻塞与依赖未闭合
任务；自动 Codex 检查不会暗中领取 Codex 开发任务。执行进程从 DPAPI 保险库只在内存中
取得自身角色令牌，必须先读 Blackboard，再通过 `blackboardctl.py` 自己写状态或交互消息。
有任务时，run 只有在任务版本递增、`last_actor` 等于实际角色且落到
`REVIEW_PENDING/BLOCKED/FAILED` 后才成功；无可执行任务时，也必须写入本轮唯一心跳消息。
令牌不进入命令参数、stdout/stderr、路由证据或 run ledger。

首轮由用户在现有界面代发时，模型仍不得直接改 `blackboard.md`，也不需要用户粘贴令牌。
ZCode GLM 只调用固定角色包装器 `bin/glm-blackboard.ps1`，DeepSeek 只调用
`bin/deepseek-blackboard.ps1`；例如：

```powershell
.\bin\glm-blackboard.ps1 status
.\bin\glm-blackboard.ps1 transition-task --op-id <唯一ID> --expected-version <板版本> --task-id <任务ID> --expected-task-version <任务版本> --to-state IN_PROGRESS --evidence <证据>
.\bin\deepseek-blackboard.ps1 append-message --op-id <唯一ID> --expected-version <板版本> --message-id <唯一ID> --to codex --task-id <任务ID> --h-module <H编号> --evidence <证据> --recommendation <动作>
```

两个 PowerShell 入口把 actor 固定为各自角色；底层 `role_blackboard.py` 拒绝任何
`--actor/--root` 转发覆盖，只开放状态、任务状态、交互消息和本角色区域更新命令。它从
当前用户 DPAPI 保险库解密相应令牌到 `blackboardctl.py` 子进程环境，明文不写文件、不进
参数、不打印。该保护属于同一 Windows 账户内的应用层门禁，不能替代不同 OS 账户隔离。

