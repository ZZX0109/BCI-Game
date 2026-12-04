
## cycle02 授权与周期边界（Blackboard 管理员，用户直接指令，2026-12-03）
- cycle01 已封存：2026-11-30T10:51:17+08:00 → 2026-12-03T10:51:17+08:00（预算 0，未延长，历史操作与证据全部保留于 blackboard.md 与 state/）。
- cycle02 授权来源=用户 2026-12-03 直接指令；预算 0；复用已有会话和工作区，不重启、不额外调用付费模型。
- R20 统一演示整合任务 CODEX-R19-INTEGRATION-001 保持 READY（spec v7）；公共文件冻结及唯一写入者规则继续生效。
- EXT-R19-STAGE2-INHAND 保持 REVIEW_PENDING；CODEX-H15-003 已 ACCEPTED；CODEX-H10-001、EXT-FREE-HAND-SANDBOX 仍 BLOCKED/P0。

## 2026-12-03 16:54 +08｜Blackboard v2046 状态与独立交付审查
- 当前 220 项：ACCEPTED 140、BLOCKED 7、CANCELLED 8、IN_PROGRESS 1、PAUSED 5、READY 7、REVIEW_PENDING 11、REWORK 3、TODO 38；human projection consistent。formal scheduler=SAFE_STOP，cycle01 已到期；cycle02 预算 0。
- 本轮由 Codex 做本地 Blackboard 更新及只读源码/证据审查；没有从 Codex 调用 ZCode 或 DeepSeek Harness。期间出现的 GLM 交付由现有任务记录/会话自行写入，不能据此声称本 Codex 启动了这些模型。其各自原生定时器状态未在本轮核验或控制。
- GLM-H12-103 @ b73e46c30b4b52eb886e1c574424ac8fc3dad1f2：证据 XML 记录 13/13 targeted EditMode PASS、隔离分支和 worktree 干净；Codex 源码审查发现 Shift+letter 的 TypeChord 丢弃字母且不使用 ApplyChord、不要求 Shift 已按下，因此最终文本无法获得/记录大写字符；时间及 repeat 参数缺少有效值校验，Events 也暴露可变列表。task v5 = REWORK，具体修复见 MSG-CODEX-GLM-H12-103-SHIFT-CHORD-FUNCTIONAL-REWORK-20261203。
- GLM-H18-101 @ 81694f61a62366727452ca5de0ca0691f3e0e194：记录的 5/5 targeted PASS；封存快照仍暴露可变 bool[]/List，Replay 会把内部引用交给调用方，导致内容可在 digest 生成后变化。task v5 = REWORK，见 MSG-CODEX-GLM-H18-101-IMMUTABLE-SNAPSHOT-REWORK-20261203。
- GLM-H01-103 @ 61fd98081d959721f8c6c78daaa196f1aa343ab8：记录的 4/4 synthetic targeted PASS；实现只验证/报告蒙皮问题，没有实际修复或局部畸变度量，stretch 方法没有实施 clamp，且无 Elena 姿态可视证据。task v5 = REWORK，见 MSG-CODEX-GLM-H01-103-FUNCTIONAL-GAP-REWORK-20261203。
- 上述三项均保留隔离 worktree 与 commit；Codex 未改源文件、未 push/merge，未重复跑全量测试。每项 REWORK 只要求针对性修复和定向测试。
- 当前 GLM 没有 IN_PROGRESS task。GLM READY 为 GLM-H13-020、GLM-H14-102、GLM-H16-103、GLM-H17-111；Codex READY 为 CODEX-H18-102、CODEX-H18-103、CODEX-R19-INTEGRATION-001。GLM-03 没有可核验 claim，GLM-H13-020 仅是首选候选。
- DeepSeek Harness 本轮没有启动。DS-H12-101 仍 IN_PROGRESS，但执行者是 Codex（此前用户授权继续），不是 DeepSeek，也不是已验证的 Luna Max 迁移；保留原 DS owner/history、worktree 和差异。其余可执行 DS 任务 DS-H12-102、DS-H16-101、DS-H04-020、DS-H04-021、DS-H04-101 = PAUSED；DS-H07-101、DS-H14-101、DS-H18-101 = REVIEW_PENDING，由 Codex 审查。
- Luna Max 的精确 provider/model/reasoning 和 Blackboard writer 角色尚未验证；gateway 当前不含 Luna actor。不得假迁移 DS owner 或伪报路由。Blackboard 目前也未提供 GLM executor_instance / lease 的可靠原子领取字段，不能宣称三实例领取机制已完成。

## 每小时 Codex 复核与派发
- 现有 Codex App heartbeat 已改为“Neuralife 每小时 Blackboard 审核与任务发放”，ID 保持 neuralife-luna-max-15，ACTIVE，每小时运行；通知策略为仅失败时通知。下一次计划触发为北京时间 17:15。它只做 Blackboard、交付证据及 READY 依赖管理，不启动 ZCode、DeepSeek Harness、Luna Max 或 Chrome GPT，不调用付费 API、不重启/延长周期、不改预算。
- 每轮先读最新状态再写；检查新提交、REVIEW_PENDING/REWORK、依赖和工作区冲突；有明确缺陷才 REWORK，只有证据闭合才 ACCEPTED；定向测试仅覆盖新增代码，不做重复全量回归。
- READY 只表示可领取；不得由 Codex 伪造模型 claim。只有真实执行实例以原子事务记录 instance_id、lease、worktree、branch 和 base SHA 后才能置 IN_PROGRESS。无新证据时不制造任务；dirty worktree 与历史提交不得清理或覆盖。
- DeepSeek 相关任务除已登记由 Codex 续做的 DS-H12-101 外，暂停项维持 PAUSED、已提交项等待 Codex 审查；实际接替需有独立用户授权、可核验路由和正式写入角色。


## 2026-12-03 手部通用能力增量：R20源码映射与新增队列
- 核验基线：`codex/virtual-hand-r20-demo-integration@a0fb6473cadd44de2255b57c502783893540dea2`。R20已有20通道驱动、ROM/自然耦合（GLM-H02-106 ACCEPTED）、Synergy decoder/provider/Host入口、接触FSM、唯一双手Coordinator、物理抓握执行器和解析几何目标；不重复造同一底层。
- 已有返工：GLM-H02-102/104（PIP与拇指链）、GLM-H01-103（蒙皮异常）；H05-102升至v2实现多指尖IK，依赖H05-101验收。掌弓与外展/内收由CODEX-H02-110 v2审计左右手真实骨骼和既有通道；仅在有可控结构时接入，不按20通道数量推断解剖自由度。
- H08接触区域：GLM-H08-101 v2登记Tip/Pad/Side/各指节/Palm采样sidecar；CODEX-H08-112给兼容事件增加region字段；GLM-H08-103 v2更新ContactGraspLab覆盖展示。蒙皮区域是几何估计，Unknown保留，不等于外部接触真值。
- 非抓握动作：GLM-H08-110 READY（press/poke，干净worktree `agent/glm-h08-110-press-poke@a0fb647`）；GLM-H08-111实现push/slide/受限pull；CODEX-H08-110在唯一Host集成。动作不获取grasp owner，不建立第二FSM。
- 抓握/对象：GLM-H09-110产出tip/pad/lateral/hook/cylindrical/spherical/palm-support几何候选；CODEX-H09-110接入唯一Coordinator。GLM-H10-110 v2补复合Collider、铰链/滑轨/旋转/螺旋/插入配置及SIMULATED握持/滑移代理。GLM-H09-111补物理抛掷/接取；Cancel不产生抛掷冲量。
- 自然控制/康复：CODEX-H02-110在H06-110之后，将Joint/Synergy/target-IK放在同一写链；R20 Synergy入口属于MANUAL系数输入，GLM-H15-102 v3仅接模型预测provider。GLM-H17-120 v4登记练习模式/剂量/受界难度适应，并分开选择Independent、NaturalCoupled、RestrictedActive手指控制档案；含直手、钩拳、全握拳、桌面手、单指/组合动作、拇指逐指对掌的连续目标模板，不以固定动画代替主动输入。
- 几何穿透：ROM由H02-106覆盖；CODEX-H01-110仅在H01-103与H02-102/104返工验收后处理指间/指掌自碰撞；skin deformation仍归H01-103。
- R21–R26是建议路线标签（完整手控、自然交互、精细操作、日常操作、康复平台、多模态），不是已创建Git版本或完成里程碑。
- 任务池：237项，ACCEPTED 144、READY 12、TODO 50，其他状态见机器视图；本轮新增12项，初始8项规格升版，随后CODEX-H02-110升为v2、GLM-H17-120升为v4。依赖审计无缺失/环。正式周期`SAFE_STOP`（截止2026-12-03 10:51:17 +08），没有调用GLM/DeepSeek或运行Unity测试。GLM-H08-110工作区clean；另有8项既有READY任务缺工作区，见`ACTIVE_WORKSPACES.md`。READY不代表模型已运行。

<!-- BOARD_VIEW:00 START -->
### 全局台账摘要（由机器状态自动同步）

- 任务总数：247；人工 Codex/用户派发：244；交互消息：511。
- 状态计数：ACCEPTED=145, BLOCKED=10, CANCELLED=8, IN_PROGRESS=2, PAUSED=7, READY=7, REVIEW_PENDING=8, REWORK=6, TODO=54。
<!-- BOARD_VIEW:00 END -->

## 2026-12-03 腕部自由度与无袖展示增量
- R20核验基线：`codex/virtual-hand-r20-demo-integration@a0fb6473cadd44de2255b57c502783893540dea2`。输入帧与Router已按侧支持腕位姿；NeuralifeDemoController仍共享腕目标、手指帧遗漏腕位、保存/恢复不含腕姿。完整问题与Luna只读复核见 `evidence/reviews/wrist-supplement-20261203/source-and-luna-review.md`。
- 新任务 READY：GLM-H06-110（GLM-01，双侧XYZ+四元数、腕指帧保持、独立复位及完整姿态保存/恢复）；GLM-H06-120（GLM-03，FirstPersonHandPrefabBuilder默认不再生成袖口）。二者已有独立干净worktree，均从R20 SHA建立。
- 新任务 TODO：GLM-H06-111（110验收后解剖轴映射）；GLM-H06-121（统一Sandbox后康复训练适配）；CODEX-H06-120（R20集成及GLM生成器验收后才改正式Prefab）。GLM-H06-104升v2，收窄为身体/相机穿插；袖口范围由120两项负责。
- `EXT-FREE-HAND-SANDBOX` 升为v4，仍BLOCKED；增加双侧腕姿态、FE/RU与前臂PS区分、袖口默认关闭、以及“腕驱动整体搬运”和“固定腕位下主动掌内操作”分开验收。
- GLM-01：H06-110→H06-111；GLM-02：继续H12-106返工及键盘/钢琴依赖；GLM-03：H06-120→H06-121。官方Prefab归Codex。已有R20集成任务收到文件锁消息，避免并发改DemoController与其PlayMode测试。
- 两个新增READY worktree未启动模型调用。正式周期仍SAFE_STOP，截止为2026-12-03 10:51:17 +08；本轮不续期/不扩预算。当前本地证据只有Codex每小时管理automation与一条GLM每60分钟配置，不能证明三路GLM每30分钟或Luna每60分钟自动化正在运行。

## 2026-12-04 四方向范围收束
- 当前开发聚焦 A 虚拟人体：以既有虚拟手为基线，继续完善双侧腕手、上肢运动、接触、自由抓握和康复交互。虚拟轮椅与机械臂是后续可对接的虚拟系统目标；A 仅保留人体动作、目标和控制接口的兼容规划，不把 B 的设备本体开发算作 A 已交付。
- S 仅承担 A 当前所需的公共契约支持；S01/S06 的初始规格仍为 TODO，不因本次建板自动派发。
- B 辅助设备与 C 眼动视觉按用户最新指示暂停开放。B01/B02/C01/C02 四项已登记规格保留历史并置 PAUSED；catalog admission=PAUSED_BY_USER，控制器拒绝 B/C READY 登记或领取。未来恢复须有新的用户范围指令并重新核对源码、依赖、基线和权限。
- 正式周期仍为 SAFE_STOP；本次范围调整没有启动模型、真机、人体实验或新的预算周期。

## 2026-12-04 13:17 +08｜虚拟手提交复审与可执行队列
- 机器台账 v2235：243 项，ACCEPTED 144、READY 2、REVIEW_PENDING 17、REWORK 3、TODO 54、BLOCKED 7、PAUSED 8、CANCELLED 8；总状态由 BOARD_VIEW:00 机器投影为准。
- GLM-H08-101 v9（30d8344）回到 REWORK：真实蒙皮权重区域清单仍缺 Pad/Side 和点法线、GUID、骨路径、状态等规格 v3 字段；保留已有左右手顶点导出成果。
- GLM-H06-110 v9（05bc2c7）回到 REWORK：r3 已修正复位时清空指控，但 SubmitWrist 在 Host 授权前改写目标缓存；需验证拒绝输入不污染下一帧。
- GLM-H17-021 v11（9b6f016）回到 REWORK：非空伪造 Markdown 可被误认成 PASS 收据，需核验执行命令/退出码/测试结果。
- 新开放 GLM-H15-102 v4：R20 干净隔离工作区已定位，改为复用现有 HandSynergyInputProvider 接收带版本/epoch 的模型预测帧；禁止新建第二 provider 或改公共 Router。
- 新开放 GLM-H17-111 v2：Game01-Integration 独立干净工作区已建立；从 73528d3 对账已验收后裔 662cb81 的输入/推箱门禁改动，候选分支独立构建与实际链路回归，不推进原分支。
- GLM-H12-022 暂留 TODO：H08-022 与 H12-021 的已验收源码分居两个分支，尚无同时包含二者的干净集成基线；H13 XRI、H16 辅助设备和视觉设备任务不因数量目标而开放。
- 审查依据：`evidence/reviews/codex-review-20261204-ready-wave.md`；逐项交互意见已写到 GLM 消息区。当前 formal scheduler=SAFE_STOP；READY 为计划状态，没有在本轮启动任何模型或延长预算。

## 2026-12-04 14 时｜Codex 复核与队列管理
- 基于 v2239 的新交付，Codex 源码审查 GLM-H02-102、GLM-H02-104、GLM-H17-021；后者定向 unittest 18/18、退出码 0，但独立伪收据反例仍能通过解析。三项均经合法网关退回 REWORK，证据和下一步在 `evidence/reviews/codex-review-20261204-hour14.md`，GLM 交互区已收到逐项意见。
- 当前 GLM-H08-101 是唯一 IN_PROGRESS；其指定工作区存在未提交修改，由原执行者继续，不抢占。GLM-H17-111 与 GLM-H15-102 两项 READY 工作区均干净。
- DS-H04-020、DS-H07-101、DS-H18-101 为 Codex 编写的待审交付，本轮不自我验收；PAUSED/依赖未满足项不绕门禁。
- 当前 formal scheduler 仍 SAFE_STOP；本次只审查和管理黑板，没有启动外部模型、扩预算或宣称新的 Unity 功能完成。

## 2026-12-04 Luna 接替状态纠正
- 用户指定 Luna Max 接替 DeepSeek 后续算法执行；DS-* 保留历史 ID/owner，不等于当前应调用 DeepSeek。旧答复只按 owner 统计，遗漏了计划执行者。
- DS-H12-101 已 ACCEPTED，不能重复派发。首个接替候选 DS-H12-102 仍 PAUSED，工作区 clean @ 901c6fe；DS-H16-101 亦 PAUSED。其余候选、依赖和证据见 evidence/luna-handoff-audit-20261204.md。
- Luna 目前只有 gpt-5.6-luna/max 的内部只读参考审查记录，未有已认证 Blackboard writer、实际 DS 任务领取或执行。config/models.json、workers.json 和角色网关仍使用 deepseek；正式周期 SAFE_STOP。不得把待执行候选说成已向 Luna 派发，也不得冒用 DeepSeek 身份。

## 2026-12-04 14:35 Luna 控制面与每小时 GitHub 同步
- 非终态的 8 项 DS-* 已通过受控 delegate-task 逐项写入 executor_role=luna，原 owner/task ID/历史证据保留。Luna 独立 DPAPI 角色凭据与 luna-blackboard.ps1 已就绪；临时 Blackboard 副本验证 Luna 可领取 READY、DeepSeek 不可领取已委派任务。正式 4 PAUSED/3 REVIEW_PENDING/1 TODO 未擅自变为 READY，尚无 Luna 模型实际算法运行。详见 evidence/luna-handoff-audit-20261204.md。
- 每小时 Codex automation 已补充 GitHub 远端 SHA 核对：有本轮安全变更则提交推送并核验，无变更只确认同步、不造空提交。正式周期仍 SAFE_STOP。
- 本轮待审完整核查见 evidence/reviews/codex-review-20261204-hour15.md；起始 5、新增 2 次提交、2 次 REWORK，当前 5 项均有本轮结论。

## 2026-12-04 17:06｜两个固定虚拟手专项组织视图
- 管理审计基于 v2341，H12-020 经网关升为 v2 后为 v2342；17:06 原 GLM-01 会话领取 H02-102 后为 v2343；完整映射、分工、冲突矩阵和可直接读取的执行指令见 `task_batches/specialty-labs-20261204/`。本次只改任务组织和 H12-020 规格，不改变任何历史 ACCEPTED 或候选 REVIEW_PENDING 结论。
- A Dexterous Input Lab 固定现有 ZCode GLM-02 会话（准确 session ID 待回执），独立分支 `agent/dexterous-input-lab-20261204` / worktree `VH-specialties-20261204/dexterous-input-lab` @R20 `a0fb647`；H12-022 是唯一生产文本消费者，H12-020 v2 仅为操作实验场和指标。H12-103 待审；H12-106/105/104 保持 BLOCKED，H12-020/022 TODO。
- B Anatomical Hand Control 固定现有 ZCode GLM-01 会话（准确 session ID 待回执），独立分支 `agent/anatomical-hand-control-20261204` / worktree `VH-specialties-20261204/anatomical-hand-control` @R20 `a0fb647`。H02-102 已由原 GLM-01 会话领取 IN_PROGRESS；H01-103/H05-101 保持 REWORK，H02-104 BLOCKED，H15-102 是计划 READY；GLM-01 原 H06 工作保持原归口且不得同时领第二主任务。Luna DS-H02-110/DS-H06-110 仍由 Luna 执行。
- 两个槽均使用现有 `glm` 角色网关，不冒用未注册角色；控制面尚不能按 GLM-01/02 证明会话隔离，实际模型/会话和路由需原会话回执。公共 Host/Router/Joint Frame/Driver/接触/抓握/物理/DemoController 由 Codex 单一写入；候选提交不得当已验收集成。
- 正式 scheduler 仍 `SAFE_STOP`，2026-12-03 10:51:17 +08 已截止。本协调不启动新周期、不授权新模型调用、不扩预算。
