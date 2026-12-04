# Neuralife 多智能体协作机制

本目录是高自由度虚拟手项目的协作控制面。它管理任务、证据、调度、模型路由和交接，不占用既有 P0–P7 工程阶段，也不包含正式游戏源码。首个经用户授权的 72 小时周期已于 2026-11-30 10:51:17（Asia/Shanghai）启动，截止后不自动续期。

## 单一事实源

- `CURRENT_SPEC.md`：当前唯一有效的机制与技术边界。
- `blackboard.md`：所有执行者共享阅读的当前状态投影；禁止手工编辑，必须通过 `bin/blackboardctl.py`。
- `boards/`：S 公共技术、A 虚拟人体、B 辅助设备、C 眼动视觉的独立只读视图；同一任务池与原子控制面，详见 `boards/README.md`。
- `CAPABILITY_MATRIX.md`：H01–H18 长期能力、依赖与成熟度。
- `AGENT_PROTOCOL.md`：角色、权限、状态机、证据与交接规则。
- `TASK_TEMPLATE.md`：任务进入执行前必须填满的规格。
- `INITIALIZATION_ACCEPTANCE.md`：M0 的逐项真实验收结果。

## 关键安全边界

1. `config/scheduler.json` 当前只承担首个授权周期的 watchdog/ledger；GLM 与 DeepSeek 分别由已核验的 ZCode/DeepSeek Harness 原生自动化执行，禁止再建重复计时器。
2. 当前权限是统一写入接口的应用层权限，不是 Windows 账户级强隔离。
3. Chrome 只能通过脱敏交换包提供建议，不能写代码或 Blackboard。
4. 路由不匹配时阻塞，不得静默替换模型。
5. 已获授权的任务可以在指定隔离 worktree 创建本地提交；仍禁止污染 dirty 主工作树、push、向主分支 merge、安装依赖、升级 Unity、删除正式源码或覆盖用户未提交内容。
6. 文档、任务数、模型调用数和代码行数都不能提升 H01–H18 的成熟度。
7. Blackboard 写操作默认严格认证；`state/role_auth.json` 未配置前保持阻塞，仓库只保存带随机盐的 PBKDF2 哈希，不保存明文令牌。

## 最小操作

```powershell
python .\bin\blackboardctl.py --root . init
python .\bin\blackboardctl.py --root . status
python .\bin\routecheck.py --root . check
python .\bin\scheduler.py --root . status
python -m unittest discover -s .\tests -v
```

人工授权的新任务批次使用 `register-batch` 一次提交；该操作在一个 Blackboard 版本内登记全部规格，并以 `manual_codex_user_dispatch` 标记来源。任务状态和交互消息的机器记录会自动重建 00 区域摘要及 01–03 区域的可读“待办 / 正在做 / 已完成 / 交互”投影；不要手工维护这些投影。

首次接入各 Harness 时，由用户/适配器在进程环境中设置 `NEURALIFE_CODEX_TOKEN`、`NEURALIFE_GLM_TOKEN`、`NEURALIFE_DEEPSEEK_TOKEN`、`NEURALIFE_CHROME_TOKEN`（各至少 16 字符），再运行 `python .\bin\blackboardctl.py --root . provision-auth`。不要把真实令牌写入命令历史、文档、仓库或日志；示例见 `config/role_tokens.example.json`。

启动、暂停、恢复和停止的完整流程见 `RUNBOOK.md`。当前只允许执行 `state/start_gate.json` 所记录的首个 72 小时周期；任何续期、预算扩张或执行器替换都需要新的用户明确授权。

