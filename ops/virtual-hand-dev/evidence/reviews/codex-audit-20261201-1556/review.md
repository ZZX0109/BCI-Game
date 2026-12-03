# Codex GLM / DHS 增量审查（2026-12-01 15:56 +08:00）

## 范围与方法

- Blackboard 快照：v651，207 项；审查开始时 43 ACCEPTED、14 REVIEW_PENDING、14 READY。
- 审查边界：只审当前 14 个 `REVIEW_PENDING`；不把提交说明当作测试结果。
- Python 包：在各自隔离 worktree 中，以 `python -W error::ResourceWarning -m unittest ...` 独立复跑。
- Unity 包：Unity 2022.3.62f3c1，隔离 worktree，按任务测试类定向复跑；XML 由 Codex 本轮重新生成。
- 本轮不把定向测试冒充完整回归；集成分支在纳入多个兼容候选后再运行完整 EditMode / PlayMode。

## 决策

| 任务 | 决策 | Codex 独立证据 | 说明 |
|---|---|---|---|
| GLM-H11-020 | ACCEPT | Unity EditMode 14/14，exit 0 | 已退化为 H08 事件流的排序/终止校验器，不与 R13 的物体所有权重复；`Cancel` 绑定 ObjectId，synthetic terminal 不推进真实 watermark。 |
| GLM-H13-021 | ACCEPT（隔离能力） | Unity EditMode 38/38，exit 0 | 单手每帧单写入、stale 关闭、恢复重开均通过。其旧分支实现不直接进入 R15；生产集成仍以 R15 的 `HandInputRouter` 为唯一写入路径，禁止并入第二套 host/arbiter。 |
| GLM-H02-022 | ACCEPT | Unity EditMode 21/21，exit 0 | 非有限限位拒绝、OUT_OF_CONTRACT 真正发出、重复 source key 整组拒绝且顺序无关。 |
| GLM-H09-151 | ACCEPT | Unity EditMode 20/20，exit 0 | off-axis normal 的 inverse-transpose 与 naive TransformDirection 明确分歧，比较器不再空转。 |
| GLM-H01-151 | ACCEPT | Unity EditMode 5/5，exit 0 | Elena 左右手 bind-pose 清单可重复导出，renderer/bindpose 索引可追踪。 |
| GLM-H10-152 | ACCEPT | Unity PlayMode 18/18，exit 0 | 最短轴角、累计旋转与可观测性重新复跑通过。 |
| DS-H14-021 | ACCEPT | Python 30/30，exit 0 | 分组 subject/session 解码评估、泄漏控制与校准指标通过。 |
| DS-H11-021 | ACCEPT | Python 30/30，exit 0 | 双手相位、lead/lag 与角色转移指标通过；单频延迟退化被明确标注。 |
| DS-H12-021 | ACCEPT | Python 26/26，exit 0 | HID、虚拟接触、视觉预测三条证据链保持独立，无合并 PASS。 |
| DS-H01-151 | ACCEPT | Python 55/55，exit 0 | bind rotation 先统一比较空间；不可比时返回 typed finding 而非假 mismatch。 |
| DS-H10-151 | ACCEPT | Python 50/50，exit 0 | 声明但不可读的字段会阻断对应 gate，不再把未知值当作一致。 |
| DS-H16-020 | ACCEPT | Python 30/30，exit 0 | ownership、agency、self-location 独立，缺失真值拒绝，无人体结果声称。 |
| DS-H13-021 | ACCEPT | Python 27/27，exit 0 | XR near/far 选择吞吐、错误、延迟和不可达/遮挡拒绝通过。 |
| DS-H17-020 | REWORK | Python 26/26，但产生 2 个 `ResourceWarning: unclosed file`；Blackboard 登记 `2007442`，实际 HEAD `dddee98` | 必须用上下文管理器关闭 registry 文件、以 `-W error::ResourceWarning` 零警告复跑，并把完整前向提交链/最终 HEAD 写回证据。测试“绿”不能覆盖资源泄漏和提交指纹不一致。 |

## 集成约束

1. GLM-H13-021 只验收其隔离算法与测试，不允许把 `HandSourceAuthorityHost` / `SourceArbiterRuntimeHook` 作为第二套生产控制器并入 R15。
2. 本轮 Unity 集成优先纳入无重叠、可独立回滚的 `JointCommandComposer`、`BimanualCoordinator` 与 Grasp Lab 几何；对现有 R15 唯一写入链不做旁路。
3. 本轮新增代码完成后，统一执行一次完整 EditMode / PlayMode，避免每个小任务重复全回归。
