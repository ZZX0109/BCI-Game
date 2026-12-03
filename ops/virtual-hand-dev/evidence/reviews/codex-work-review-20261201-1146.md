# Neuralife 增量开发审核 · 2026-12-01 11:46 +08

基准黑板 v459。本轮独立复核两个 REVIEW_PENDING 提交。两份工作树初审时 clean。H07/H13 原返工提交仍为 04f1bd7 / 9a450dc，R11 为 34457cc，均没有新的候选提交。

## GLM-H01-022 · REWORK

候选 4258b45，基线 d2f74a9，路由 new-provider/glm-5.3-flash，ZCode native trace 中为 max，已观察对应会话 model-io 最后完成 11:40:41.734 +08。

Unity 2022.3.62f3c1 以 -batchmode -nographics -runTests -testPlatform EditMode -testFilter Neuralife.VirtualHand.Tests.GLM_H01_022Tests 独立重跑，13/13 PASS，退出码 0。渲染组件已能在临时对象上写 Renderer.enabled，保存并恢复接管前状态。证据见本目录 codex-work-review-20261201-1146-glm-h01-022.xml 及同名 log。

1. 生产入口仍未接线。FirstPersonFullBody.prefab:698 绑定既有 Body.FirstPersonVisibility。GameIntegrationAdapter.cs:88、:110 分别处理坐站和第一人称模式，均不调新组件的 ApplyAll。rg 在 Assets 只找到新组件源文件及 EditMode 测试引用。
2. 已有组件本身会写入同一类 Renderer.enabled。新组件的 DisallowMultipleComponent 不会阻止两种组件同时写同一 renderer；其 ApplyAll 在 :63 按部位遍历，WriteRenderers 在 :121 对实际 renderer 直接赋值。同一个 renderer 若因共享网格被分配到 Head 和 Torso，第一人称的隐藏决策可被后面的可见决策覆盖。需在绑定阶段拒绝冲突、显式解决共享网格，或以确定性顺序提交唯一的最终决定。
3. 现有测试组用程序化 EditMode 临时对象，OnDisable 走 SendMessage。缺少规格要求的 PlayMode 真实生命周期和现有场景入口证据。

### GLM-H01-022 返工范围补充

由 Codex 授权在原隔离 agent/glm-h01-022 工作树内落地现有作用域的生产接线和 PlayMode 验收，v1 原规格保持原样。本段是本次返工的文件路径与验收补充。

- 可修改现有 Assets/VirtualHand/Scripts/Runtime/Body/FirstPersonVisibility.cs 和 Assets/VirtualHand/Scripts/Runtime/Integration/GameIntegrationAdapter.cs，分别用于单一可见性写入和既有坐/站入口传递。
- 可修改现有 Assets/VirtualHand/Prefabs/FirstPersonFullBody.prefab。仅调整可见性序列化绑定，复用资产实际分区。必要时同步 Assets/VirtualHand/Scripts/Editor/FirstPersonFullBodyBuilder.cs 的相同绑定，避免重建时丢失。
- 可调整本任务既有 FirstPersonOcclusionPolicy.cs、FirstPersonVisibilityApplier.cs 及 EditMode 测试。优先在已挂载 FirstPersonVisibility 复用其所有权和生命周期；若采用新组件作为底层执行者，旧入口只能委托，任一 renderer 只有一个状态账本和实际写入者。
- 可新增 Assets/VirtualHand/Tests/PlayMode/GLM-H01-022PlayModeTests.cs 与其 .meta，复用 PlayMode asmdef。测试由现有 authored prefab 和现有模式入口发起，证明第一人称、第三人称、坐、站切换，绑定冲突不把头重新显示，外部禁用、禁用组件或卸载后的状态恢复。若对应部位实际没有独立 renderer，记录哪个部位缺分区，夹具只验证规则且单列结果。
- 不触碰 FirstPersonHands.prefab、HandInputRouter 或 ControllerHandPair，避免占用 H13；不改变 H18 和现有游戏接口。保留新增定向 XML、退出码和对照结果。

## DS-H01-151 · REWORK

候选 f4461a7a2464ebcee145396a0358e4573fd8f928，基线 4b2b8ae，5 个约定文件。DeepSeek 固定 session-955fad9e-4b6e-4bc1-888c-950e24002e28 的模型选择记录为 tencent-tokenhub/deepseek-v4.1-flash。

独立运行 python -B -m unittest research.virtual_hand.test_bind_pose_inventory_audit -q，43/43，退出码 0。独立 CLI --cases 重跑 JSON 与提交产物逐字节一致，SHA256 edb8b3d99c5a51eb6ef4032ce7db010ac0dbe38f832539625aa1636efa811c3f。以下额外用例未由现有测试覆盖。

1. bind_pose_inventory_audit.py:314、:340、:492。相同 (side, path) 的两个不同记录对调。令第一个 root 的 bind pose 是单位矩阵，第二个同键 root 在 x 上反射。两次均会报重复，但整个 JSON 和 audit_digest 不同。实测 digest 为 2de36905bcadf7bd3d873289df0203939fb07ce0f6f394ae1f38f98f5b9f82b8 与 42b6408689ce27d721e10b98b826fd4c0fc7f84a1a5ef347a4fb336c2a8feb14。现有重复 fixture 两条相同，不能抓住此缺陷。要求稳定输出并排除歧义键作为父图或轴对的任意代表。
2. :444–463。child 的 4×4 矩阵第一元素放字符串 invalid，并以 axis_pairs 显式声明对照 root 的轴 0。单骨骼校验能识别 MATRIX_NON_FINITE，轴对读取却抛 ValueError，整个审计无输出。要求复用已校验基、完整诊断并拒绝不可比较的轴对。
3. :371 直接把原始 bind 矩阵旋转与 bone.localRotation 比较。已存 Unity 源码 ElenaNativeProfileBuilder.cs:113 按 renderer mesh → bone local 使用 bind。合法合成反例：mesh frame 为单位、根局部姿态绕 Z +90°，其 inverse bind 为绕 Z −90°。候选把它报为 ROTATION_MATRIX_MISMATCH，π rad。明确框架后才比较。接收 raw Unity bind 时，用共有坐标系、父级与 renderer 变换推导同空间的基；若输入不足，明确报无法比较，禁止将原始 bind 的旋转与局部姿态直接比。加非单位父级/根的有效例和真正不匹配的负例。现有反射、奇异检测继续保留。

复现对应的三个短例记录在本目录 codex-work-review-20261201-1146-ds-probes.py。无需改 Unity 或安装依赖。
