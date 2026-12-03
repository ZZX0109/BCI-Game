# Neuralife 独立复核与 READY 批次 · 2026-12-01 08:56 +08

审查范围为当前工作树和离线工件。Unity 运行结果来自各受审分支的独立定向测试，均为退出码 0。当前 Codex 宿主为 GPT-6.2 Sol，指定正式开发路线为 GPT-5.6 Sol medium。本轮完成独立审查、调度记录和任务登记。

| 任务 | 当前裁决 | 独立证据与后续工作 |
| --- | --- | --- |
| GLM-H05-020 @97e0e52b | ACCEPTED | 冻结语料与边界各 1/1。26 组 fixture 各有 20 个控制量，四元数整体翻转误差为 0，单独翻转 w 为 2.3536 rad。原 manifest 哈希未变，门限为 <=1e-6 rad。已有 Elena 配置通过真实 HandRigDriver 写入并独立读取 69 对实际变换，41 个旋转变化；测试自行实例化骨架。该证据覆盖离线 FK 和局部驱动，实际运行场景、真机和接触保持待验证。 |
| GLM-H02-021 @0b837e5d | REWORK | 30/30。XRHandsPoseProvider.ConsumeTypedSide 已进入 Update 正常路径。新到达但格式错误的包会在清除测量控制缓存前返回。用同侧先有效再 fresh-null/short 的序列验收主动控制清除，并核对另一侧、显示保留。 |
| GLM-H07-013 @1701abc2 | REWORK | 39/39。GameIntegrationAdapter 保存并转交原始 declaredTypedPayload，控制提取绕过滤波的姿态和有效性。VirtualHandHost 的 PumpSide 在接纳前提高时间水位，正无穷可阻断后续有限样本。保留源 ID，映射同一样本的滤波后姿态和有效性。生产入口测试覆盖换源、非有限水位和过滤值真正被读入控制。 |
| GLM-H13-021 @658fef8e | REWORK | 30/30。新 host 在现有装配中未挂载；逐手 hook 各自调用 UpdateFromSource，导致共同 provider 拉取两次；禁用 driver 物体会隐藏已有显示，格式错误样本也能刷新报告时间。收敛到现有单次双手轮询，接纳后才续期，显示保留和驱动许可分开。 |
| DS-H07-022 @4849338 | READY，提交链仍受阻 | 本轮确认四项未跟踪交付和上轮可复现 SHA256 1960840f0275e6c8f6f536fa5f66fce2ec68818423f354bbdc15e46255f72dc9。上轮独立 79/79，完整输出逐字节一致。本轮未复跑。上次 Harness 记录对共享黑板写锁和 Git index.lock 拒绝，09:09 没有残留 index.lock，任务分支仍无提交。 |

复跑 XML 和 H05 读盘记录在同名子目录。H05 corpus 使用严格的通过谓词，小于或等于阈值才通过；当前测试代码还保留一个用于明显越界负对照的独立谓词。新增独立 runner 必须覆盖一切超出阈值的值。

## 新增可领取任务

| 任务 | 内容 | 工作树冻结 |
| --- | --- | --- |
| GLM-H10-151 | Unity 掌内平移练习，按实际 Transform 读回分辨随手运动与物体相对掌移动 | agent/glm-h10-151 @97e0e52b |
| GLM-H10-152 | Unity 掌内旋转与翻转练习，基于实际姿态与离轴标记 | agent/glm-h10-152 @97e0e52b |
| DS-H10-151 | 可运行的掌相对平移和旋转参考，独立合成真值及 Unity 回放比对接口 | agent/ds-h10-151 @7463ccd2 |
| DS-H09-152 | 抓握投影支撑几何参考，含退化及负对照 | agent/ds-h09-152 @ec872883 |
| CODEX-H05-002 | 现有任务解锁；独立对照冻结的 Python fixture 与已验收的 Unity 离线输出 | agent/codex-h05-parity @e62b9079 |

任务规格登记于 v387。队列审计共 207 项，36 READY、27 ACCEPTED，依赖缺失和循环均为 0。两种 Unity 练习均可在隔离项目中离线运行，后续实际抓握、接触及追踪仍有独立前置条件。

Windows 调度在 09:05:04 返回 0、累计漏跑 0。中央到期交接记录仍是本地交接，真实模型调用按原生会话登记。GLM 08:33:19.127 确认派发、08:36:23.473 完成（new-provider/glm-5.3-flash$max），随后黑板确认领取 H07 返工（IN_PROGRESS v27）。DeepSeek 原生任务 07:51 到达，07:54:08.638 最后落盘（tencent-tokenhub/deepseek-v4.1-flash）。Chrome R10 的问题在 09:05 进入 GPT-5.6 Sol 对话，网页强度 5/5，回复单独按实际观察记录。

