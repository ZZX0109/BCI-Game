# Chrome GPT 咨询回执｜2026-12-04 21:21 +08:00

## 真实交互与基线

- 固定聊天：[脑机康复能力覆盖分析](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6afab480-3f20-83ec-a854-5b1e14218bee)。本轮用 `send_message_to_thread` 实际发送源码和验收增量、瓶颈及三组问题；`read_thread` 收到 completed 回复，turn `3c8efd85-f7d4-4af2-8618-2cf57376ea5c`。提问与回复均发生于约 21:21–21:25 +08:00。
- 发送时 BCI-Game 远端 `codex/virtual-hand` 为 `c174c60ddcbc0d3625e2c0d8c86faa9f32b3066f`；统一 Unity R20 为 `a0fb6473cadd44de2255b57c502783893540dea2`；Blackboard v2471、247 项、153 ACCEPTED、6 READY、4 REVIEW_PENDING、6 REWORK、`SAFE_STOP`。并发操作随后已产生至少 v2472，本回执不覆盖新状态。
- Chrome 回复自述核对 GitHub 上述 SHA、Blackboard 和审查文件；但它对隔离候选提交的 GitHub 访问遇到 422，因此相关缺陷意见来自审查报告，不属于它对候选源码的直接核验。本轮工具未暴露底层模型 ID 或思考档位，**实际模型路由未核实**，不得仅凭聊天设置声称使用了指定模型。

## 建议、独立核验与裁决

1. **最小真实功能链：**授权的单指主动运动 → 可任意摆放的三维按钮 → 合法接触和物理位移 → 来源清楚的记录与回放。此链路与 19:28 咨询的 MANUAL 接触及事件分发问题一致；本轮增量建议是复用已隔离验收的 `H18-101` 记录回放能力。统一 R20 本次未新增提交，也没有 PlayMode 运行，故仅列为待实现/待集成，不能称正式 FreeHandSandbox v5 已交付。
2. **五个返工反例：**`H05-101` 左右骨轴交换后对照冻结姿态；`H12-106` 以 `a`、Shift+B、Backspace 验证公开文本缓冲区依次为 `a`、`aB`、`a`；`H06-111` 以非单位中立四元数/35° Y 旋转往返验证零残差及拒绝零四元数；`H10-110` 固定命令而改变力矩/滑移阈值，验证物理结果变化或明确 `UNAVAILABLE`；`H08-101` 六张左右掌背/拇指截图检查非空和区域标注；另指出 `H01-103` 需世界平移/旋转下局部修复不变。均属可用于原返工任务的验收反例，不新增重复任务。
3. **物理量命名：**本地查阅 R20 `PhysicalGraspExecutor.cs`：物理步中 `SlipM = PositionErrorM`，即目标相对位置与 Rigidbody 位置的残差，并以 `maxSlipM` 判定掉落；另一处用抓握模式及摩擦配置缩放 `maxForceN/maxTorqueNm`，作为 Unity `JointDrive.maximumForce`。因此 `H10-110` 应消费已有实际执行输出；`SlipM` 只能称约束目标位移代理，不能称皮肤真实滑移或患者握力。
4. **依赖顺序：**输入专项先单一文本状态与公开事件，再单一键盘消费者、自由键盘及钢琴；解剖专项先轴映射/腕部返工与蒙皮，再拇指、IK、三模式；自由交互先合法模拟接触和公共扇出，再真实物理响应与掌内阶段冻结；康复专项先统一数据记录，再手指与接触练习。与现有依赖门一致，保持 `SAFE_STOP`，不以咨询回复解除任务门。

## 固定版本开源参考

| 参考 | 独立核验 | 用途与边界 |
| --- | --- | --- |
| [Dear ImGui `imgui_widgets.cpp` @ `9b0df6c`](https://github.com/ocornut/imgui/blob/9b0df6c9b64b125db21dc9276cb502eae8fd7302/imgui_widgets.cpp)；[MIT 许可](https://github.com/ocornut/imgui/blob/9b0df6c9b64b125db21dc9276cb502eae8fd7302/LICENSE.txt) | 固定文件和许可可访问；GitHub 大文件渲染未呈现 `InputTextEx` 函数，细节**未独立核实**。 | 仅借鉴单一文本编辑状态的设计；不导入 C++ UI 框架。 |
| [SciPy Rotation @ `fcf6e75`](https://github.com/scipy/scipy/blob/fcf6e75c2f0e5ca45b2729184587a55bf355c9a4/scipy/spatial/transform/_rotation.py)；[BSD 三条款许可](https://github.com/scipy/scipy/blob/fcf6e75c2f0e5ca45b2729184587a55bf355c9a4/LICENSE.txt) | 固定源码中的 `from_quat` 与许可三条款已读取；Neuralife 兼容性未实测。 | 可生成离线黄金旋转参考；先自行验证输入，不能让 SciPy 自动规范化掩盖非法四元数；不引入 Unity 运行时依赖。 |
| [Pillow `ImageChops.py` @ `f5fbe13`](https://github.com/python-pillow/Pillow/blob/f5fbe13299e772d1af2612364faced99b01e5e22/src/PIL/ImageChops.py)；[MIT-CMU 许可](https://github.com/python-pillow/Pillow/blob/f5fbe13299e772d1af2612364faced99b01e5e22/LICENSE) | 固定源码中的 `difference` 和许可已读取；未运行 Neuralife 图像。 | 供 H08 离线截图差异与空白检测，不作为视觉验收的唯一证据。 |
| [MuJoCo `mujoco.h` @ `16ac394`](https://github.com/google-deepmind/mujoco/blob/16ac394cd124c8f64b74879c6511e96b07f17a44/include/mujoco/mujoco.h)；[Apache 2.0 许可](https://github.com/google-deepmind/mujoco/blob/16ac394cd124c8f64b74879c6511e96b07f17a44/LICENSE) | 固定源码中的 `mj_contactForce` 声明与许可已读取；未验证与 Unity 物理量等价。 | 只借鉴接触力与约束状态分离的数据定义；不引入第二套物理引擎。 |

## 管理结果

- 既有任务和 19:28 回执已覆盖这些建议。本轮没有可信的新验收或依赖解除，不修改 canonical Blackboard、不新建任务、不改变 READY 数量。
- 未在本轮启动新开发周期、调用 GLM/Luna/DeepSeek、安装依赖或重跑 Unity。下一步在已授权开发/审查时按原任务规格核实接线与反例，保持 `SAFE_STOP` 预算边界。
