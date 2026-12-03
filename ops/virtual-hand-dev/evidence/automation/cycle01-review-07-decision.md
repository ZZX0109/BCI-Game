# Chrome 第七轮 · 本地证据裁决

- 采纳 H02 使用已验收 H03 包无关 provider 与同一 26→27 转换。在 GLM-H02-021 原任务观察真实轮询的两个手侧，要求明确槽位、无效掩码、来源与下游消费者证据。冻结公共流对 canonical 顺序和 ID 的拒绝保持原约定。对故意交换有效 ID 的输入，用可否证拒绝试验验证不按数组隐式解释，不引入接受任意顺序的新权限。
- 采纳 H13 使用独立于接受次数的单调秒钟。GLM-H13-021 只在成功接受时记到达时间，仲裁每拍计算年龄，绝对年龄不使用源样本时钟。对不可信跨时钟源只核验其允许的源内顺序与显式时域边界。H07 保留每样本只滤波一次、持有显示与控制状态分离的单一职责。用现有参数门测试全静默和重复样本在同一决策拍发生一次 Lost，后续真实新样本一次 Recovered。
- DS-H08-022 的已授权离线任务覆盖必要关节掩码、注入时钟与终止原因。记录旧显示依旧在几何目标内但权威 NoDrive 的负对照，沿用冻结取消原因与恢复分段。GLM-H08-021 当前等待 GLM-H04-021。CODEX-H18-023 当前等待 GLM-H08-021 和 CODEX-H08-003，两项生产门保持语义依赖。暂时仅纳入已有任务，不增加重复的测试框架或接触引擎。
- H08-023 和 H08-002 的现有验收范围是两个冻结离线接触轨迹。隔离实验场景可先推进。

## 已核验参考

- Unity 双精度系统时间独立于 `timeScale`，连续读取可能相同。时间用于年龄判定，采样身份另行记录。具体丢样策略由本项目验证。 [Unity 2022.3 Time.realtimeSinceStartupAsDouble](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Time-realtimeSinceStartupAsDouble.html)
- .NET `Stopwatch.GetTimestamp` 提供计时器 tick，`Frequency` 给出每秒 tick 数。可作为可注入计时适配的候选，项目侧仍需使用同一计时域。 [Microsoft GetTimestamp](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.stopwatch.gettimestamp) · [Microsoft Frequency](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.stopwatch.frequency)
