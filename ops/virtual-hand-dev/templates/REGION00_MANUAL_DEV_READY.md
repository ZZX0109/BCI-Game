## 00 总目标与计划（仅 Codex 可写）

- 长期目标：建立可接入 VR、Unity、Qt、BCI、EMG 与未来机器人系统的高自由度虚拟手通用底座。
- H01–H18 能力与 L0–L6 成熟度由 `CAPABILITY_MATRIX.md` 管理；调研/文档不自动提升工程成熟度。
- 当前规范：`CURRENT_SPEC.md` S0.2.0；控制面为 `M0_READY_FOR_MANUAL_DEVELOPMENT`。
- 用户已授权隔离 worktree、任务分支、源码/测试改动和本地任务 commit；仍禁止擅自 push、merge、污染 dirty 主工作树、安装依赖、升级 Unity、删除正式源码或开展人体/临床实验。
- `GLM-H01-001@4bd39bc` 与 `DS-H05-001@5d18001` 已验收；`GLM-H02-003` 是下一项 P0 任务，修复 XR Hands Wrist/Palm/EndMarker 数字契约。
- 人工任务可继续；正式 72 小时自动周期仍为 `NOT_STARTED/GATED`，仅受生产 handler、预算与剩余自动路由门限制。
- 本专项只使用 Codex、`new-provider/glm-5.3-flash` 和 `tencent-tokenhub/deepseek-v4.1-flash`；不调用 HY4、Luna 或其他模型。
