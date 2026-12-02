## 00 总目标与计划（仅 Codex 可写）

### 当前事实 · 2026-12-02 14:31 +08

- **长期目标不变**：持续提升双手虚拟手的逐关节自由度、精细操作、感知、物理真实性、双手协作、VR、多模态控制及全部康复范式能力。26键与当前72小时周期只是阶段门，不是最终目标。
- **统一集成基线**：Unity `codex/virtual-hand-cycle01-r18-integration@4a3b32180585f18728c2e25b9f7431be3dfe665c`。`6563fd3` 是该分支的先前验证提交，不再作为最新 HEAD。
- **任务池**：v1271 快照共 209 项，ACCEPTED 89、BLOCKED 1、CANCELLED 8、IN_PROGRESS 4、READY 19、REVIEW_PENDING 1、REWORK 4、TODO 83。READY 分配为 Codex 10、GLM 5、DeepSeek 4。
- **机器索引**：`bin/audit_long_term_pool.py --machine-only` 从 Blackboard 与活动规格生成任务和依赖索引。旧版本规格保留作为历史。
- **活跃工作区**：见 `ACTIVE_WORKSPACES.md` 和 `state/active_workspace_audit.json`。本轮已核对五个新 READY 的隔离目录、分支和基线。
- **执行证据层级**：独立算法、独立工程模块、统一分支、正常调用链、端到端软件验证、真实设备/人体验证六层分别记账；低层不得冒充高层。
- **任务领取**：每个执行会话一次一个主任务，按 `IN_PROGRESS → REWORK → READY` 继续。多个既有会话走同一网关，只领取不同任务及工作区。TODO 由 Codex 冻结，REVIEW_PENDING 等独立验收。

### R19 外部物理抓握专项

- Blackboard 任务：`EXT-R19-PHYSICAL-GRASP`，控制面 owner 为 Codex，仅因外部执行者不是已注册角色；**不计为 Codex、GLM 或 DeepSeek 的实际开发模型成果**。
- 授权：用户直接派发；Codex不重复启动相同会话。
- 执行者：`USER_DIRECT_EXTERNAL`；实际 provider/model/session 目前 `UNVERIFIED`。
- 工作区：`C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261202/codex-physical-grasp-r19`；分支 `codex/virtual-hand-physical-grasp-r19`；基线 `4a3b321`。
- 观测进度：已生成 `PhysicalGraspLab.unity` 和多组物理运行轨迹。核验时 HEAD 仍为 R18 的 `4a3b321`，新增执行器、测试与轨迹位于开发 worktree，等待可接纳的提交和对应测试回执。
- 边界：专项唯一负责已授权命令到 Rigidbody/Collider/约束的执行、抓取/搬运/旋转/释放掉落/双手交接/失追撤销及 PhysicalGraspLab；必须复用R18 Host、Router、Driver、采样器、接触状态机、物权协调器、命令映射及掌内观测。
- 禁令：不得成为第二套控制写入、接触状态机或物权系统；不得默认开启所有生产场景物理权限；共享接口修改先交Codex裁决。
- 最终准入：`CODEX-R19-INTEGRATION-001`，只有在R19形成干净提交并经 `CODEX-H08-003` 接触差分门后才可创建统一集成候选。

### 去重裁决

- 已验收并复用：`GLM-H09-020/101/102/151`、`GLM-H10-101/103/151/152`、`GLM-H11-020/101`。这些验收只覆盖各自软件分类、诊断、观察或协调范围，不等于物理闭环完成。
- 被R19完整取代、保留历史但停止自动派发：`GLM-H09-021/022/103`、`GLM-H10-020/021`、`GLM-H11-021/102`，均为CANCELLED；不计为ACCEPTED。
- 继续保留：`GLM-H08-101` 通用接触几何、`GLM-H10-102` 绝对姿态增量观测返工、`GLM-H11-103` 装配/复杂工具；它们不得重新实现R19物理执行层。
- `CODEX-H09-001/H10-001/H11-001` 保留为细分验收门，并已通过合法 `version-task-spec` 操作升级到v2：机器依赖改为EXT-R19及对应DS/H08门，不再指向已取消的GLM运行时。`CODEX-R19-INTEGRATION-001` v2须等待EXT-R19和H08/H09/H10/H11全部ACCEPTED。
- 全池复核发现的其余取消依赖也已版本化闭合：`GLM-H11-103`/`H17-115`/`H18-105` 改为等待R19统一准入，`GLM-H12-022` 移除与键盘无关的物权依赖并等待H08接触门；当前非终态任务引用CANCELLED依赖数为0。

### 当前队列

- **GLM**：本轮释放 `GLM-H07-103` 追踪回放、`GLM-H12-105` 十指钢琴、`GLM-H17-102/103/105` 三个 Qt 适配。五项规格已升级 v2。键盘仍以逐指输入、双拇指并发和实际场景入口的验收为先。
- **DeepSeek**：`DS-H12-101` 已领，`DS-H10-020` 算法级验收通过。H14 多模态融合和 H15 协同基比较的复核反馈已经登记。H10-021 保持等待 R19 冻结轨迹接口。
- **Codex**：优先键盘接入、接触差分验收及调度真实回执。R19 专项仍由用户指派的执行方开发。
- 当前队列和规格链接见 `CURRENT_READY_QUEUE.md`。功能交付与 R19 映射见 `FUNCTION_DELIVERY_VIEW.md` 和 `R19_TASK_REALLOCATION.md`。本轮逐任务源码与测试证据见 `evidence/reviews/hb-20261202-1409.md`。

### 文件所有权与下一次集成

- R19外部工作区：只写物理执行及实验场景；当前三个共享/既有文件的diff必须逐行审查后才可接纳。
- GLM键盘：只写逐指键盘/接触资格及冻结任务文件，不得修改R19约束执行。
- DeepSeek：只写各自 `research/virtual_hand/ds_*` 算法、测试、结果和报告，不写Unity运行时。
- Codex：唯一负责公共契约、共享接口裁决、commit准入、集成分支和最终验收。
- 下一次集成顺序：R19干净提交与身份/文件清单 → `CODEX-H08-003` 接触门 → `CODEX-H09/H10/H11-001` v2细分验收 → 共享diff裁决 → 新建隔离R19集成worktree → PhysicalGraspLab定向测试 → 接触/物权/键盘必要回归 → 形成ACCEPT/REWORK决定。不得直接合并main。

### 运行机制与边界

- 周期配置 GLM 60 分钟、DeepSeek 90 分钟、Codex 60 分钟巡检及 120 分钟 Chrome 技术复核。Windows 五分钟调度心跳退出 0。中央 `LOCAL_HANDOFF_READY` 只记为本地工件。DeepSeek 原生日程当前实际间隔为 30 分钟，最近投递至既有固定会话。
- 已签名start gate证明首个72小时周期获用户授权；`scheduler.json.last_control_reason` 的“unauthorized”是未刷新历史字段，不能覆盖签名门禁，也不能冒充真实调用闭环。该缺陷继续由 `CODEX-H18-026` 跟踪。
- 固定路由：GLM `new-provider/glm-5.3-flash max`，DeepSeek `tencent-tokenhub/deepseek-v4.1-flash`。R19 执行身份待核实。
- Chrome 技术复核使用用户最终确认的 [检查虚拟手问题](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6b067227-bfb0-83ec-9b7c-063f4442d2be)。历史交换保留原会话证据，并按交换 ID 查重。
- 正式周期仍为 `2026-11-30T10:51:17+08:00` 至 `2026-12-03T10:51:17+08:00`，新增预算0 CNY；不延时、不装依赖、不升级Unity、不扩权。
- Blackboard只能经 `bin/blackboardctl.py`/固定角色网关修改；历史原文保存在版本化快照、审计与交易记录中，当前区不再重复旧计划。
- 历史OPEN消息中254条因关联任务已ACCEPTED/CANCELLED，由Codex原子标记为 `SUPERSEDED`；原文、收发者和证据全部保留，且不伪造收件模型已ACK。本轮交付意见保留在各角色交互区。

<!-- BOARD_VIEW:00 START -->
### 全局台账摘要（由机器状态自动同步）

- 任务总数：209；人工 Codex/用户派发：206；交互消息：296。
- 状态计数：ACCEPTED=89, BLOCKED=1, CANCELLED=8, IN_PROGRESS=3, READY=19, REVIEW_PENDING=4, REWORK=2, TODO=83。
<!-- BOARD_VIEW:00 END -->
