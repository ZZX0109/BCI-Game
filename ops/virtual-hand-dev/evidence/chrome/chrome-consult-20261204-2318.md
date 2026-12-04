# Chrome GPT 咨询回执｜2026-12-04 23:18 +08:00

## 实际发送与收到回复

- 固定聊天：[脑机康复能力覆盖分析](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6afab480-3f20-83ec-a854-5b1e14218bee)。本轮 `send_message_to_thread` 成功向该聊天发送实际进度与三组问题；`read_thread` 收到 turn `b6aa515d-df2f-465c-aae8-6bb6e4043fc2` 的真实回复。发送约 23:18、回复持续更新至约 23:22 +08。聊天在回复期间拒绝额外跟进消息并提示 `already responding`，没有另开对话或冒充补充回复。接口不暴露底层模型 ID/思考档位，**本轮实际路由未核实**。
- 发送时：BCI-Game `codex/virtual-hand` 远端 `45682adfe6b01efbe669ac7ac2083b8d6fac1152`；Blackboard v2521、247 任务、158 ACCEPTED、4 REVIEW_PENDING、2 REWORK、5 READY、`SAFE_STOP`；统一 Unity R20 `a0fb6473cadd44de2255b57c502783893540dea2`。本轮有四项新隔离验收（H05-101、H08-101、H10-110、H12-106），R20 无新集成提交；H01-103 与 H15-102 返工，Stage2 工作区 87 项未提交。问题原文要求准确功能链、Github 新资源及许可证维护情况、三条产品线的依赖顺序，并区分源码事实/推断/未实测。

## 回复要点与本地裁决

1. **实际功能链。** 回复正确指出 H05/H08/H10/H12 成果处于隔离分支，R20 尚无自由运动→合法模拟接触→物理响应→记录回放的同一 SHA 闭环。建议优先修复 H15-102 连续模型帧路由、H01-103 多骨蒙皮，再做可移动三维按钮的自由按压反例。与本机 23 时审查一致，采纳为已有返工/集成验收的设计输入，不额外创建重复任务、不称软件建议为实测。
2. **H15-102 反例。** 接受模型 epoch 2 后回放 epoch 1 应拒绝；同一 epoch 的连续两帧必须使 Provider、Router 及真实 Elena 骨骼各自更新，非法帧不得改变最后合法姿态。回复指出 Router 用公开 epoch/revision 判定新数据，而候选只更新私有 `ModelSequence`。该缺陷已有 `GLM-H15-102` REWORK/GLM 交互反馈；不解锁相关生产模型源。
3. **H01-103 反例。** 混合骨权重顶点要按全部影响骨骼及 bindpose 计算，同一姿态在整体平移/旋转后局部修复效果应不变；两处拉伸与 BakeMesh 前后要有真正可测改善。候选仍 REWORK。Three.js 仅作为独立蒙皮计算参考，非现成修复器。
4. **集成顺序。** 回复建议 I1 运动底座同一 SHA（H02/H05/H06，修复后 H15），I2 接触与应用（H08、H12、合法模拟接触与事件分发），I3 物理与康复（修复后 H01、H10、冻结 Stage2、训练记录）。作为管理参考；不能跳过现有任务规格的13条 FreeHandSandbox 前置及资产/设备门，不直接并入待审/脏分支。
5. **派生视图版本。** Chrome 读取远端 `45682ad` 时发现 boards/manifest 与 A_BLACKBOARD 仍是 v2471，确为那个远端 SHA 的过期读视图。本机随后经其他受控操作已经生成 canonical 与派生视图 v2522，`blackboardctl status` 投影一致；此时不是持续缺陷。本回执随 v2522 视图同步上 GitHub，不再另造 Blackboard 状态事务。

## 新开源来源的独立复核

| 来源与许可 | 本轮实际核实 | 应用边界 |
| --- | --- | --- |
| [.NET Reactive `Switch.cs` @ `c40dcaa`](https://github.com/dotnet/reactive/blob/c40dcaaa7c1f365cbc261345cfb5120e5f1fdcd0/Rx.NET/Source/src/System.Reactive/Linq/Observable/Switch.cs)；[MIT](https://github.com/dotnet/reactive/blob/c40dcaaa7c1f365cbc261345cfb5120e5f1fdcd0/LICENSE) | 固定源码可读，`_latest` 在新源订阅时递增，旧观察者只在 ID 相符时转发；许可原文可读。未复验 Chrome 所说维护时间或 Unity 2022.3 包兼容。 | H15 只借鉴旧会话迟到帧作废；同 epoch 序号仍独立检查。无需安装 Rx。 |
| [ROS `realtime_buffer.hpp` @ `ffaaa4b`](https://github.com/ros-controls/realtime_tools/blob/ffaaa4b665903cf2068e37c7e01ca160859f072f/realtime_tools/include/realtime_tools/realtime_buffer.hpp)；[BSD 三条款](https://github.com/ros-controls/realtime_tools/blob/ffaaa4b665903cf2068e37c7e01ca160859f072f/LICENSE) | 固定源码可读，`readFromRT` 在锁内交换完整缓冲指针，`writeFromNonRT` 写另一份并标新数据；许可三条款可读。未复验当前维护节奏或 Unity 兼容。 | 借鉴一份完整意图快照原子发布的概念，不移植 ROS/C++、不声称硬实时；离散接触事件不可覆盖。 |
| [Three.js `SkinnedMesh.js` @ `d90ed02`](https://github.com/mrdoob/three.js/blob/d90ed02ba03857df0d87bf6101ad74f14aa70d4e/src/objects/SkinnedMesh.js)；[MIT](https://github.com/mrdoob/three.js/blob/d90ed02ba03857df0d87bf6101ad74f14aa70d4e/LICENSE) | 固定源码 `applyBoneTransform` 明确逐顶点读取 boneIndex/weight，并对各骨的当前矩阵×inverse bind 矩阵求加权结果；许可原文可读。未复验最近维护状态、Elena GLTF 导入顶点对应或 Unity 一致性。 | H01 离线多骨蒙皮正向参考；不能把 Three.js 单独当作蒙皮**修复**算法，更不能不核对坐标/权重就当 Unity 黄金真值。 |

本轮未修改 canonical Blackboard、未新建任务、未安装依赖、未运行 Unity。三个来源只进入审查参考；正式调度继续 `SAFE_STOP`。
