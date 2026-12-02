## 00 总目标与计划（仅 Codex 可写）

- **长期目标不变**：在合理技术、许可、预算和安全约束下，持续提高虚拟手的逐关节自由度、运动与感知精度、物理真实性、抓握/掌内操作、双手协作、VR交互、多模态控制及全部康复范式的通用能力。26 键和首个 72 小时周期只是阶段门。
- **生产基线**：R18 `4a3b32180585f18728c2e25b9f7431be3dfe665c`。R19 隔离候选 `885f5a78d4a706ed5f7273a0da03e4af5cdc6223` 通过 H08 复算，12 条轨迹共 2,163 个事件，0 个缺口。
- **第二阶段**：`EXT-R19-STAGE2-INHAND` 代理用户已经启动的同一外部模型会话。已在 R19 修复上开发掌内目标控制和实验。固定腕主动操作、换指及重抓仍待独立提交和轨迹。
- **FreeHandSandbox**：`EXT-FREE-HAND-SANDBOX` 已登记 P0，等待 Stage 2 与 H08/H09/H10/H11/统一集成门。必须复用真实 Elena 双手、每手 20 通道、腕位姿、唯一输入/接触/物权/物理链，并保留 MANUAL/REPLAY/DEVICE/INFERENCE/ASSISTANCE 来源。
- **功能交付视图**：F01–F11 的独立实现、软件测试、统一集成、自由交互、人工验收和真机验证见 `FUNCTION_DELIVERY_VIEW.md`；它只映射原任务，不复制任务或完成率。
- **公共所有权**：唯一 `HandInputRouter`、`VirtualHandHost`、`HandRigDriver`、`FingerContactStateMachine`、`BimanualGraspCoordinator` 和物理执行所有权见 `PUBLIC_FILE_OWNERSHIP.md`。禁止为集成创建第二套基础组件。
- **GLM 主线**：先完成 H12 键盘/钢琴生产闭环和 H07/H08 追踪接触返工，再推进高自由度运动、VR 和 H17 适配；READY 储备保持，不修改 R19 物理层。
- **DeepSeek 主线**：运动重建、遮挡/滤波/预测、多指尖 IK、H10 接触模式规划、H12 触键算法、H14/H15 多模态和低维生成返工；不重复 Unity 物理层，主动掌内评价等待真实 Stage 2 轨迹。
- **Codex 主线**：H08 已对 R19 修复通过。H09/H11 使用新轨迹，H10 等 Stage 2。统一候选需在同一提交复核四个门。
- **领取规则**：每会话一个主任务，只按 IN_PROGRESS → REWORK → READY；TODO 不自动执行，阻塞时保存状态后领取另一个合法 READY。历史验收不改写，重合范围用版本化规格和依赖替代关系。
- **周期边界**：正式周期仍为 `2026-11-30 10:51:17 +08` 至 `2026-12-03 10:51:17 +08`；不重置、不延长，新增预算 0。禁止未经授权 push/merge、升级 Unity、安装依赖、人体/临床/真机实验或把模拟、手动、回放、镜像、预测、辅助冒充实测。

- **Chrome 技术复核 · 16:36–16:45 +08** 在 [检查虚拟手问题](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6b067227-bfb0-83ec-9b7c-063f4442d2be) 使用 GPT-5.6 Sol，界面 Pro 5/5，已收到 `cycle01-review-15-20261202-1613` 回复。采纳三流连接、固定腕负对照、每物体每物理步的目标幂等门。失追轨迹实测软件 epoch 为 10→11，修正回复引用。H10 v4 继续 BLOCKED，详见 `evidence/automation/cycle01-review-15-20261202-1613-decision.md`。

<!-- BOARD_VIEW:00 START -->
### 全局台账摘要（由机器状态自动同步）

- 该区由控制面在每次状态变更后自动更新。
<!-- BOARD_VIEW:00 END -->
