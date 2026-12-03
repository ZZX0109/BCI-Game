## 00 总目标与计划（仅 Codex 可写）

- 长期目标：持续建立可接入 VR、Unity、Qt、BCI、EMG 与未来机器人系统的高自由度虚拟手通用底座；26 键打字只是一个验收场景，不是最终目标。
- H01–H18 能力与 L0–L6 成熟度由 `CAPABILITY_MATRIX.md` 管理；调研或文档不自动提升工程成熟度。
- 当前规范：`CURRENT_SPEC.md` S0.3.0；正式首个 72 小时周期已于 `2026-11-30T10:51:17+08:00` 启动，截止 `2026-12-03T10:51:17+08:00`，到期不自动续期。
- 执行拓扑：ZCode 原生 60 分钟自动化负责 GLM，DeepSeek Harness 原生 90 分钟自动化负责 DeepSeek，Codex App heartbeat 负责 60 分钟监督及 120 分钟完整审查/Chrome 交换；Windows 外部调度器只做持久心跳、截止、预算和台账监督。
- 当前开发：GLM 执行 `GLM-H03-011`；DeepSeek 已把 H02/H07/H08/H12/H15 成果提交 Codex 审查；Codex 执行 `CODEX-H18-001` 公共数据契约并独立验收待审成果。
- 任务选择顺序：`IN_PROGRESS` → `REWORK` → 依赖已满足的 `TODO`；跳过 `REVIEW_PENDING`、`ACCEPTED`、`BLOCKED`、`FAILED`。
- 会话策略：允许继续使用既有会话，也允许按执行器需要新建会话；会话新旧不是验收门。只检查实际 provider/model、任务范围、提交、测试和证据，不得因为复用旧会话否定技术成果。
- 预算门：新增付费预算上限为 0 CNY；仅允许实际回执为零成本的既有本地/免费路由，首次出现任何正成本立即 `SAFE_STOP`。自动次数上限：GLM 72、DeepSeek 48、Codex 轻检 72、完整审查 36、合计 228。
- 用户已授权隔离 worktree、任务分支、源码/测试改动和本地任务 commit；仍禁止擅自 push、merge、污染 dirty 主工作树、安装依赖、升级 Unity、删除正式源码或开展人体/临床实验。
- 本专项执行路由限定为 Codex `openai/gpt-5.6-sol medium`、GLM `new-provider/glm-5.3-flash max`、DeepSeek `tencent-tokenhub/deepseek-v4.1-flash`；禁止静默切换供应商或模型。Chrome GPT 的实际模型和回复在每次真实 120 分钟交互链中记录，不以未发送的配置冒充。
