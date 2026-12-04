# Chrome GPT 咨询回执｜2026-12-04 19:28 +08:00

## 真实交互

- 固定聊天：[脑机康复能力覆盖分析](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6afab480-3f20-83ec-a854-5b1e14218bee)。本轮通过 `send_message_to_thread` 发送实际开发增量、远端 SHA、待审及阻塞，并要求读取 GitHub 代码提出开源参考和下一步建议。收到主回复（turn `530a16ef-04ee-441f-941e-08ad5cc632e5`）及补充回复（turn `95b1130a-b230-4247-aa69-9ee3381f9004`），均显示 completed。补充回复自述未新增检索。
- 提问时 BCI-Game `codex/virtual-hand` 为 `4af90b083b9a25f17ec5da2f8d8b9bda50e7239b`；统一 Unity R20 为 `a0fb6473cadd44de2255b57c502783893540dea2`；Blackboard v2413、247 项、151 ACCEPTED、SAFE_STOP。后续并发事务已使黑板至少到 v2414；本回执不覆盖其状态。
- 此次工具没有返回底层模型 ID 或思考档位；**实际模型路由未独立核实**，不得将聊天标题或既有设置当作本次调用证明。

## 回复及独立核验

1. **P0：授权 MANUAL/Intent 到接触观测的接线。** 回复指出 [`TryGetContactFrame`](https://github.com/ZZX0109/UnityGame-for-BCI/blob/a0fb6473cadd44de2255b57c502783893540dea2/Assets/VirtualHand/Scripts/Runtime/Integration/VirtualHandHost.cs#L345-L356) 只取 Router 的追踪帧，`IsContactAuthorized` 只认 measured 或获准 replay。管理员读取同一 R20 本地源码确认：`HandInputRouter.TryGetRoutedFrame` 需要 `trackedSource.TryGetAcceptedFrame`、相符 epoch/revision；Host 的接触准入也如述。结论限定为**现有软件授权帧没有直接进入此接触入口**；是否存在其他场景级接线仍需生产 PlayMode 反例验证。建议保留 MANUAL 来源，新增明确标为 SIMULATED 的已执行骨骼姿态接触观测，含 epoch/revision/撤销，不冒充 DEVICE/measured。
2. **P0：自由物理步。** 本地核实 R20 `PhysicalGraspLabDriver.FixedUpdate` 在 `externalExperimentControl` 时返回，初始化时关闭执行器自身 `physicsStepInFixedUpdate`。回复建议把自由手姿态、Elena 蒙皮采样、合法接触、非抓握按压与物理执行置于唯一受控 FixedUpdate 流程；保留现有 `ElenaSkinContactSampler`，以可移动按钮的真实按压及固定腕主动掌内运动为反例。此为设计建议，尚无 Unity 场景测试，不能视作已实现。
3. **P0：事件一次取流、多消费者消费。** 本地核实 `FingerContactStateMachine.DrainEvents()` 复制后清空列表；Host 内部已有抓握事件副本，不应重复消费形成第二抓握状态。建议在现有 Host 边界分发不可变批次，分别记录消费者水位、订阅生命周期及异常，验证顺序无关、重复事件幂等、epoch 切换 Cancel。现有 `CODEX-H08-112` 是**接触区域契约**，并非公共事件分发任务；`CODEX-H08-110` 是**非抓握生产接线**。公共事件分发必须在后续受控任务规划中明确归口，不可误称 H08-112 已覆盖。
4. 回复确认五项隔离成果 `H02-102@747c4e1`、`H06-110@b454bd6`、`H08-110@1b6d168`、`H14-101@811e60c`、`H17-120@73e1392` 尚未进入统一 R20；加上先前 H17-021 构成两小时六项验收增量。已有 XML 与代码审查不等于本次重跑 Unity。H12-103 仍 REWORK，H12-106 依赖未解除；H06-111 可领取。

## 开源参考核验与采用界限

- [Cysharp MessagePipe 固定源码](https://github.com/Cysharp/MessagePipe/blob/47f036c55c378a3f0ba9f89c4380a500e32a7379/src/MessagePipe.Unity/Assets/Plugins/MessagePipe/Runtime/MessageBroker.cs)：管理员核实同步 Publish 遍历订阅者但无逐订阅者异常隔离，Buffered Subscribe 会重播上条消息；[MIT 许可证](https://github.com/Cysharp/MessagePipe/blob/47f036c55c378a3f0ba9f89c4380a500e32a7379/LICENSE)。只参考同步无缓冲分发与订阅生命周期，不安装整套依赖，也不直接重播 Down/Up。
- [Trimesh `ColorVisuals`](https://github.com/mikedh/trimesh/blob/28802bd988de46663ed599de475f72f3315f5d7c/trimesh/visual/color.py)：管理员核实面/顶点着色 API 及 [MIT 许可证](https://github.com/mikedh/trimesh/blob/28802bd988de46663ed599de475f72f3315f5d7c/LICENSE.md)。可供 H08-101 离线真实网格区域可视化参考；需禁止顶点重排并核对拓扑哈希，未测 Neuralife 兼容性。
- [Blender Corrective Smooth](https://github.com/blender/blender/blob/a51f293548adba0dda086f5771401e8d8ab66227/source/blender/modifiers/intern/MOD_correctivesmooth.cc)：回复建议用 Blender 离线修正 Elena 权重/形态以支撑 H01-103；管理员本轮未独立复核此固定源码与 Elena 资产许可，暂列**待核验参考**，不拷贝其实现到 C#。
- [Ultraleap Physical Hands](https://github.com/ultraleap/UnityPlugin/tree/08ea531c78d70364ae13d3a02467bbcb6404d582)：回复将其 `ContactParent`、`HardContactHand`、`GrabHelper` 作为固定步与失追处理参考。管理员本轮未独立核实包版本/兼容性，不引入第二套手部驱动或抓握系统。

## 决策与任务对应

- 接受优先验证的最小闭环：**授权手动控制真实 Elena 指节与手腕 → 合法模拟接触 → 任意摆放的三维按钮产生物理响应 → 记录来源与撤销**。这是尚未完成的开发及验收目标，不是当前能力声明。
- 依赖与已有任务：`CODEX-H08-110` 承担非抓握生产接线；`CODEX-H08-112` 承担区域契约；`GLM-H08-101` 需真实蒙皮区域可视化；`GLM-H12-103` 返工后才能解除 `GLM-H12-106`；`GLM-H06-111` 可继续腕部解剖运动；`GLM-H01-103` 需实际网格/权重修复；Stage 2 掌内轨迹尚待冻结。
- 新的公共事件分发与软件来源接触资格应先在现有 H08/H12 规格中定位公共文件归属、设计反例及 SAFE_STOP 边界，再经受控网关登记；本轮没有冒险创建重复任务或宣称集成通过。没有新模型调用、未启动新周期、未扩大预算。
