<!-- NEURALIFE_M0_MECHANISM_20261127 START -->

---

# M0 增量：高自由度虚拟手持续开发与多智能体协作机制

> 整合日期：2026-11-27（Asia/Shanghai）  
> 状态：`M0_INIT_PARTIAL / BLOCKED_ON_EXTERNAL_ACCEPTANCE`  
> 重要边界：本节只建立和测试协作控制面；没有启动首个 72 小时周期，没有修改正式游戏源码，没有创建 worktree、commit、push、merge、安装依赖或开展人体实验。

## 1. 结论先行

已建立一套可运行但默认安全封锁的本地控制面：唯一 Blackboard、四区权限、严格角色认证、完整任务门禁、任务/问题双状态机、原子并发写入、快照恢复、审计日志、模型路由核验、Chrome 脱敏证据链、外部前台调度、预算/72 小时安全停止、工作区隔离方案和 M0 验收表。

本轮 `py_compile` 4 个工具通过，自动测试 **37/37 PASS**；240 分钟压缩时钟产生 12 个符合 60/90/120 分钟配置的模拟触发，暂停—恢复—停止后生产配置仍 `enabled=false`、调度器 `STOPPED`。这些结果只证明机制逻辑，不证明模型、设备或虚拟手功能。

M0 仍不能标完成：本轮没有重新实调 Codex/ZCode/DeepSeek，Chrome 包尚未发送，角色令牌尚未在各 Harness 安全部署，dirty 仓的隔离 worktree 尚未获授权创建，生产 handler 尚未接入。因此 72 小时周期继续保持 `NOT_AUTHORIZED/NOT_STARTED`。

## 2. 阶段冲突裁决

机制初始化使用独立编号 `M0`，不占用也不重定义本报告已冻结的工程 P0–P7：

| 阶段 | 冻结含义 |
|---|---|
| P0 | 版本、设备、真机/provider 基线 |
| P1 | 统一数据契约与确定性回放 |
| P2 | 双手骨架、蒙皮、腕臂、重定向与显示 |
| P3 | 接触、抓握与物理交互 |
| P4 | 实体键盘/HID 真值 |
| P5 | 虚拟键盘与纯视觉输入，必须以 P4 标定 |
| P6 | 11 功能入口/14 物理工程入口全范式与共享控制 |
| P7 | 纯视觉、BCI/EMG、机器人与产品化拓展 |

首个 72 小时称 `CYCLE-01`，只是时间盒；其中每项任务仍映射到 P0–P7 和 R0–R4，不能把“三天”或“26 键”当成项目终点。

## 3. 长期能力与成熟度

Blackboard 已内嵌 H01–H18：解剖模型、高 DOF 控制、真实追踪、三维重建、FK/IK 重定向、上肢/全身协同、遮挡恢复、精确接触、抓握、手内操作、双手协作、精细输入、VR/MR、多模态解码、共享控制、具身反馈、游戏/康复以及系统工程/机器人拓展。

依赖主序：`H01/H02/H05/H06 -> H03/H04/H07 -> H08/H09 -> H10/H11/H12/H13 -> H14/H15 -> H16/H17`，H18 横贯全程。每项独立按 L0–L6 记录；文档、任务、代码行和模型调用不提升工程成熟度，L6 也不自动等于临床有效。

十指打字仅为通用手指身份、Contact/Down/Held/Up/Cancel、双手并发和失追恢复的高精度测试工装。底层禁止字母专用姿势、固定键序列、文本回放或脚本；A–Z 通过后还需非键盘对象泛化测试。

## 4. 控制面架构

控制面落盘于：`C:\Users\Ait\Desktop\Neuralife\ops\virtual-hand-dev\`。

- `CURRENT_SPEC.md`：当前唯一有效机制/技术边界。
- `blackboard.md`：四区唯一共享阅读面；大型证据只存索引和哈希。
- `CAPABILITY_MATRIX.md`：H01–H18、依赖、L0–L6 与指标。
- `AGENT_PROTOCOL.md`：角色权限、交接、日志与证据规则。
- `TASK_TEMPLATE.md`、`config/task.schema.json`、`config/TASK_SPEC_TEMPLATE.json`：人读/机读任务门禁。
- `bin/blackboardctl.py`：锁、版本、权限、幂等、原子替换、快照、恢复与审计。
- `bin/scheduler.py`：外部时钟、持久状态、防重、角色/资源锁、重试、预算/截止、暂停/恢复/停止和前台 `run-loop`。
- `bin/routecheck.py`：严格比较预期与实际 provider/model，禁止静默替换。
- `bin/chrome_exchange.py`：隐私声明、脱敏、真实发送/回复证据和 Codex 决策。
- `WORKSPACE_PLAN.md`、`RUNBOOK.md`、`INITIALIZATION_ACCEPTANCE.md`：隔离方案、操作与真实验收。

`blackboard.md` 是任务事实源；`state/` 只保存认证哈希、调度和适配器运行态，`logs/` 只追加审计事实，`snapshots/` 用于恢复。

## 5. 权限、状态机与真实性门禁

区域权限：00 总目标和 01 Codex 仅 Codex 写；02 仅 GLM；03 仅 DeepSeek；Chrome 只读。写操作不能只靠 `--actor` 自报：各 Harness 必须提供自己的环境令牌，工具只保存随机盐 PBKDF2 哈希，错误令牌/越区写失败关闭。共享 Windows 高权限账户仍可能绕过工具，因此只称应用层隔离，不宣称 OS 级强隔离。

任务主链为 `TODO -> IN_PROGRESS -> REVIEW_PENDING -> ACCEPTED`，旁路含 `BLOCKED/REWORK/FAILED/PAUSED/CANCELLED`；只有 Codex 可 `ACCEPTED/CANCELLED`，ACCEPTED 强制引用非空证据。问题链为 `OPEN -> ACKNOWLEDGED -> RESOLVED -> VERIFIED`，只有 Codex 最终 VERIFIED。

任务规格强制包含真实目录/Git 基线、代码现状、具体文件/类/函数、依赖、新增/修改/保留、算法和理由、I/O、坐标/单位/来源/权限、步骤、异常、实验、单元/集成/视觉测试、量化指标、复现命令、产物、下游、回滚和禁止范围；缺一关键门不得执行。

数据来源必须分别标记原始传感器、设备估计、滤波、模型预测、镜像、预设、运动学推断、辅助命令和最终输出；追踪关节数不等于独立 DOF，HID 不证明手指，Unity 碰撞不证明真实力，EEG 预测不等于真实关节运动，游戏分数不等于临床疗效。

## 6. 调度与启动硬门

正式周期为 GLM 60 分钟、DeepSeek 90 分钟、Codex 轻检 60 分钟、Codex 完整审查+Chrome 120 分钟；任务完成、失败、严重阻塞和中断前另做事件驱动写入。

生产启动同时要求：

1. `config/scheduler.json enabled=true`；
2. 用户明确启动授权引用与时间；
3. 正预算、币种和 `stop_on_limit=true`；
4. route、workspace、M0 acceptance 均为真实 PASS，证据位于控制面根内且 SHA-256 匹配；
5. `formal_cycle_hours=72` 与配置一致。

候选启动门还必须由已认证 Codex 用环境令牌 HMAC 签发；手工把字符串改成 PASS 不能启动。缺任一项即拒绝。前台 `run-loop` 持续检查重试、资源锁、费用和截止；Ctrl+C 转 PAUSED 并审计。空 handler 只能写 `BLOCKED_NO_HANDLER`，不会冒充模型执行。用户停止、预算上限、72 小时到期或安全风险会冻结未开始任务、清理资源/角色锁，并要求运行中任务写检查点；绝不自动续期。

## 7. M0 验收结果

| 结论 | 数量 | 内容 |
|---|---:|---|
| PASS | 15 | 本地权限/状态机、完整任务门、并发、快照恢复、路由未观测/不匹配及 401/403/429/5xx/TIMEOUT 错误审计、模拟调度、版本冲突、幂等、未破坏源码、暂停恢复停止、H01–H18/模板 |
| PARTIAL | 4 | 三模型本轮实调、三角色真实读取、GLM/DeepSeek 真实执行、worktree 隔离 |
| BLOCKED | 1 | Chrome 真发送—回复—Codex 决策链等待操作时确认 |

GLM 和 DeepSeek 仅有本日 R3 的历史同路由证据：`new-provider/glm-5.3-flash max`、`tencent-tokenhub/deepseek-v4.1-flash`；它们不冒充 M0 新调用。Codex 精确宿主路由和 Chrome `GPT-5.6 Sol max` 本轮尚未证实。路由总状态因此保持 BLOCKED，fallback=false。

## 8. 外部阻塞与闭合条件

1. 取得操作时确认后，向指定模型发送无敏感数据的最小冒烟任务，保存实际 provider/model、会话和回复证据。
2. 各 Harness 安全部署独立环境令牌并运行 `provision-auth`；禁止明文入仓。
3. 用户正式授权创建 worktree 后，重新采集当前 dirty 仓和每个 Unity repo_root 基线，完成互不覆盖哨兵测试。
4. 为四个调度 job 接入真实 handler、会话恢复和费用来源；保持无法调用时阻塞，不换模型。
5. Chrome 包 `m0-chrome-smoke-20261127` 当前为 `PREPARED_NOT_SENT`；真实链路完成前不得把 M0 或 72 小时周期标为已启动。

## 9. 最小操作入口

```powershell
Set-Location C:\Users\Ait\Desktop\Neuralife\ops\virtual-hand-dev
python .\bin\blackboardctl.py --root . status
python .\bin\routecheck.py --root . check
python .\bin\scheduler.py --root . status
python -m unittest discover -s .\tests -v
```

写权限初始化、启动门、暂停/恢复/停止与 Chrome 交换的完整命令见同目录 `RUNBOOK.md`。当前所有启动门保持关闭；只有收到用户新的明确启动指令后，才进入首个 72 小时周期。

<!-- NEURALIFE_M0_MECHANISM_20261127 END -->

