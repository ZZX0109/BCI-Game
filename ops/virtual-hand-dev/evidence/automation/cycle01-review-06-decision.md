# Chrome 第六轮 · 本地证据裁决

## 采纳与任务边界

1. 优先闭合 GLM-H02-021、GLM-H07-013 和 GLM-H13-021 的同源回放，沿用三项原任务。H02 拥有显式 ID 验证和唯一 26→27 转换，H07 拥有逐手滤波、每样本一次消费和真实 Rig 输出，H13 拥有控制权、来源和租约仲裁。H07 可以用模拟时钟和现有 H03 注入先完成自身验收。公共帧字段保持现有冻结版本，序号和流段留在运行时边车，按手侧和来源分别验证。先按冻结回放的既定顺序、丢样策略和源切换执行，用消费账本检测重复或未记录的丢弃。
2. GLM-H05-020 采用三类标记产物。样例 FK 的读回位姿和独立 oracle 比较。Production Controls 保存实际 20 值与逻辑时点。实际 Rig 只报告原生骨架上真实可寻址的骨骼，采用冻结绑定和渲染器路径，先核验中立和非对称单关节的 Before/After 本地变换。存在骨骼未映射时用明确缺项表示。保留冻结数学语料容差，阈值示例需要在首个可复算 Rig 样例上验证后再冻结。CODEX-H05-002 的生产产物语义门和集成基线门保持。
3. DS-H07-022 在共享写锁恢复后继续原计划，通过固定种子覆盖采样间隔、重复/乱序、丢样、null 和 source epoch，记录观察到达、接受与显示的参考时间以及基线滤波结果。可将影响矩阵准备纳入既有 H02 后续依赖链，最终使用 GLM 实测 trace，不提前领取尚未冻结的集成工作。
4. 维持现有诊断场景 READY 队列。Chrome 所述底座约束用于生产集成。独立抓握几何、关节 lab、虚拟键盘几何和骨架清单继续作为脱离生产权限和接触的隔离任务。

## 已核对的一手技术参考

- Unity 的双精度系统计时可能在相邻帧返回同值。采样身份要独立于 Unity tick 和系统时钟值。 [Unity 2022.3 Time.realtimeSinceStartupAsDouble](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Time-realtimeSinceStartupAsDouble.html)
- 成对读取与写入操作以父坐标系为参考。Rig 导出需依照本项目规范区分父局部、手根局部和世界结果。 [Unity 2022.3 GetLocalPositionAndRotation](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Transform.GetLocalPositionAndRotation.html) · [Unity 2022.3 SetLocalPositionAndRotation](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Transform.SetLocalPositionAndRotation.html)
- Slerp 是两姿态之间的四元数插值。滤波时钟与是否更新状态由项目控制。 [Unity 2022.3 Quaternion.Slerp](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Quaternion.Slerp.html)

上述执行约束来自本地审查和技术推断。网页回复及 Unity 文档无法独立证明 Neuralife 生产接线或硬件性能。
