# 2026-12-04 待审积压核查

审查基线：Blackboard v2248，16 项 `REVIEW_PENDING`。逐项核对任务规格、提交和交付源码；以下是裁决依据，不以提交者自述或测试计数替代功能验收。Unity 定向复跑 `GLM-H06-120` 的编辑器日志显示退出码 0 和编译错误 0，但未生成指定 XML，因此不记为独立测试通过。

| 任务 | 提交 | 裁决 | 主要依据和返工要求 |
|---|---|---|---|
| GLM-H01-103 | 6b86a33 | REWORK | 交付是长度/权重诊断器；未改真实 Elena 网格，也无实际蒙皮拉伸或接缝修复的资产和可视证据。需给真实资产的前后对照及保持权重、骨架的验证。 |
| GLM-H03-101 | aed941b | BLOCKED | 软件探针不能证明 PICO/OpenXR 实际设备回调、权限及 SDK 版本接通；规格明确设备缺失应记 HARDWARE-OPEN。保留软件探针成果，待真机和官方包证据。 |
| GLM-H05-101 | 03e06f1 | REWORK | 目前仅合成双关节重定向；未消费 Elena 实际骨架、绑定姿态与轴补偿。需真实资产映射和误差/串扰证据。 |
| GLM-H08-101 | ec339d3 | REWORK | 左右真实蒙皮侧车与 5/5 测试存在，但仅覆盖 tip、middle/proximal phalanx、palm；规格要求的 pad、side 等未实现，交付报告也明确承认。补分类或版本化收窄任务规格，不能按完整区域验收。 |
| GLM-H12-103 | f020af7 | REWORK | `TypeChord` 未校验 `timeSeconds` 和 `actorChannel`；非有限时间能进入事件/文本路径。补拒绝逻辑及最小回归。 |
| GLM-H14-101 | 730bc65 | REWORK | `IntentActionBridge.TryMapIntent` 对不同 `IIntentSource` 拒绝原因一律返回 `PacketInvalid`，丢失 stale/source/class 等 typed refusal 语义；按规格保留具体拒绝类型并测定向路径。 |
| GLM-H18-101 | 55ab302 | REWORK | 录制和回放只有时间、来源、权限、有效位及错误，没有关节姿态/控制量；无法回放手部运动。补可复算动作载荷及其来源区别。 |
| GLM-H12-106 | d84e823 | REWORK | `FingertipFrameIngress` 把 X/C/V 当 Backspace/Enter/Shift，妨碍 26 字母的普通输入；还改动规格未授权的共享 `KeyboardContactIngress`。恢复字母路径，另设明确功能键目标并处理共享文件所有权。 |
| GLM-H06-120 | 5fd67fb | ACCEPTED（限定范围） | 生成器默认关闭袖口、显式诊断模式可打开；未触碰正式 prefab 与原始 Mesh。提交的 4/4 EditMode XML 与源码差异一致。此次独立批处理未生成 XML，不能把它算作独立测试通过。正式 prefab/场景去袖化另走集成门。 |
| GLM-H08-110 | abc6371 | REWORK | `SimulatedPressDisplacementMeters` 是常量；处理器只作决策，没有将接触深度作用到按钮/杆或 Rigidbody。规格要求的非抓握物理响应链尚未实现。 |
| GLM-H10-110 | b3be5a2 | REWORK | 约束规范化会改写调用者的 `InteractionAxisConstraint`，拒绝路径也可能留副作用；NaN 轴绕过零轴检查。测试中存在 `... == false || true` 永真断言。修复不可变性、非有限值和有效测试。 |
| GLM-H17-120 | 5a7eb9a | REWORK | ROM、难度、时长和 `Step(dt)` 接受 NaN/Infinity，可污染训练剂量计数；补所有浮点输入的有限性和范围验证。 |
| EXT-R19-STAGE2-INHAND | d4b1692 | 保留 REVIEW_PENDING | `Results.md` 声称 26/26 EditMode、12/12 PlayMode 和 14 个场景的轨迹核验；但当前工作区有 87 项未提交轨迹变化，现有 `SHA256SUMS.txt` 不能直接代表当前磁盘状态。须先冻结干净提交及内容哈希，再独立复算固定腕主动掌内物理执行、单步目标修订和接触/物权证据。 |
| DS-H04-020 | 4cd99f8 | 保留 REVIEW_PENDING | 当前最新提交由 Codex 修复；需非作者独立审查限制资产/测试语料与实现。 |
| DS-H07-101 | c74457d | 保留 REVIEW_PENDING | 当前最新提交由 Codex 修复；需非作者独立核对源边界与回放证据。 |
| DS-H18-101 | 27910f0 | 保留 REVIEW_PENDING | 最新提交晚于黑板旧证据且由 Codex 修复；需更新提交证据并作非作者复核。 |

`ACCEPTED（限定范围）`仅指任务规格定义的生成器默认值，不表示用户可在正式场景看到完整无袖虚拟手。剩余四项保留待审均注明具体门槛，不将它们计入已验收数。
