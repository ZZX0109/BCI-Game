# 协作控制面架构

## 控制流

```text
用户授权/停止条件
        |
        v
CURRENT_SPEC + CAPABILITY_MATRIX + TASK_TEMPLATE
        |
        v
Codex 派发与冻结版本 ----> routecheck（期望≠实际即阻塞）
        |                                  |
        v                                  v
blackboardctl <---- GLM / DeepSeek 授权区写入与结构化交互
        |
        +---- 版本锁 / op-id / 原子替换 / 快照 / 审计
        |
        v
scheduler（默认禁用）---- 角色防重 / 资源锁 / 重试 / 截止 / 暂停停止
        |
        +---- Chrome 脱敏交换包（只读建议，Codex 决策）
        |
        v
证据 -> 独立审查 -> Codex 验收 -> ACCEPTED
```

## 状态真源

- `blackboard.md` 是所有模型唯一共享阅读面，元数据、任务和消息以机器可读注释嵌入同一文件。
- `state/` 只保存锁、调度运行态和适配器状态，不作为第二份任务真源。
- `logs/` 只追加审计和外部调用事实；`snapshots/` 用于恢复。
- 大型报告、算法、数据和测试输出保存在独立目录，Blackboard 只放哈希与索引。

## 信任边界

统一工具能阻止正常接口调用越权，能检测版本冲突和重复操作，但同一 Windows 高权限用户仍可绕过工具直接修改文件。若项目需要不可绕过隔离，应把角色放入不同 OS 账户/容器，并使用文件 ACL、独立密钥与独立工作区。

## 调度边界

调度器本身不包含模型凭据。当前正式周期采用单一执行器委派：Codex/Chrome 由 Codex App heartbeat 执行，GLM 由已核验的 ZCode 原生自动化执行，DeepSeek 由已核验的 DeepSeek Harness 原生自动化执行。外部 scheduler 的四个 `builtin:*` job 均为 `ledger_only`，负责同频节拍、查活、run cap、预算账本和统一 ledger，不再次调用模型。`bin/worker.py` 仍可在显式恢复或人工派发时闭合 claim、heartbeat、route evidence 与 receipt，但不参与常规周期，防止双重执行。

生产 Worker 不维护第二份任务状态：它直接读取共享 Blackboard，按结构化状态、优先级和依赖选择 GLM/DeepSeek 任务，Codex 自动检查则不隐式领取开发任务。角色令牌由当前 Windows 用户的 DPAPI 保险库在内存中注入子进程；执行者必须通过 `blackboardctl.py` 自行更新任务或写交互消息。Worker 对任务版本、`last_actor` 和结束状态进行后验校验，未真实写回共享 Blackboard 的模型输出即使有提交和测试回执也判失败。

当前 `virtual_hand_dev` profile 的必需执行角色只有 Codex、GLM、DeepSeek；Chrome 仍是 optional，但本周期配置已显式启用，因此 start gate 也要求其真实路由证据。正式启动仍需 signed gate、所有启用角色带 task/session/时间的新鲜路由证据、配置显式启用以及 start gate 哈希与启动时验证值一致。零额外付费门允许 `limit=0, paid_calls_allowed=false`，首次正成本回执立即安全停止；72 小时内还受 GLM 72、DeepSeek 48、Codex 轻检 72、Codex 完整审查/Chrome 36 的自动 run 上限保护。签门和实际启动仍由 Codex 在最终核验后执行，模拟和 `once` 不能启动正式周期。

run-loop 与各 run 都有会话 ID 和心跳。死会话检测以最后心跳为准，审计释放租约并进入有限重试；`recover` 只恢复已经满足退避的 run，不创建或续期 72 小时周期。暂停、恢复、停止和安全停止均持久化生命周期结果。

Codex 的 60/120 分钟检查及 Chrome 交互由当前线程的 Codex App heartbeat 独占执行；GLM 60 分钟由 ZCode 原生自动化独占执行；DeepSeek 90 分钟由 DeepSeek Harness 原生自动化独占执行。外部 scheduler 的全部周期 job 采用 `ledger_only`，只记录节拍、查活和运行上限。此分工确保每个角色只有一个实际执行器。

## 证据边界

机制测试只能证明并发、权限、恢复和调度逻辑；不能证明虚拟手功能、模型可用性、设备能力、临床有效性或 72 小时开发成果。这些必须在后续授权阶段分别验收。

