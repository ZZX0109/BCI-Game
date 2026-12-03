# Neuralife 功能交付视图

本轮以实际源码、SHA、Unity 回执和独立复算裁决。每行关联现有任务，统一状态见 [Blackboard](blackboard.md)。PASS 为本栏门禁通过。PARTIAL 为部分已实现或有范围限制。FAIL 为本栏验证失败。UNVERIFIED 为证据不足。N/A 为本阶段无真机验证要求。

| 功能 | 关联任务 | 独立实现 | 软件测试 | 统一集成 | 自由交互 | 人工验收 | 真机验证 | 当前门禁 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F01 高自由度运动与人体骨架 | GLM-H01-151、GLM-H01-102、GLM-H02-011/021/107/151、GLM-H05-020 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | Elena 左右各 20 通道及实际绑定复算已验收，同一资产来源明确。现有场景 30 屈伸路径及双侧 10 个有符号观测通过。DIP 缺测推断保留独立反例与骨骼覆盖返工。 |
| F02 自由物理抓握 | EXT-R19-PHYSICAL-GRASP、CODEX-H08-003、CODEX-H09-001、CODEX-H11-001 | PASS（R19 隔离） | PASS（隔离候选 H09） | BLOCKED | PARTIAL | UNVERIFIED | N/A | 抓握、搬运、放开和双向交接有软件物理证据。H08/H11 在隔离 R19 通过，H09 在 fb6cae52 候选两次 12/12。统一接入等待 Stage 2 和单 SHA 复跑。 |
| F03 主动掌内操作 | EXT-R19-STAGE2-INHAND、GLM-H10-102、DS-H10-021、CODEX-H10-001 | PARTIAL | PARTIAL（新 SHA 14 场景轨迹通过；同一步门未闭合） | BLOCKED | UNVERIFIED | UNVERIFIED | N/A | fb6cae52 四流完整，软件证据含 16.23 mm 圆柱平移、0.536 rad 球体旋转、换指、重抓和失效恢复。609115b 新增四流证据，执行器 blob 相同，同一物理步目标累加缺口继续返工。 |
| F04 统一自由交互环境 | EXT-FREE-HAND-SANDBOX、CODEX-H15-003、CODEX-R19-INTEGRATION-001 | UNVERIFIED | UNVERIFIED | BLOCKED | UNVERIFIED | UNVERIFIED | UNVERIFIED | P0，复用用户现有外部执行者。待统一 SHA 与实际授权输入接线。终验使用未预先编排的合法输入、位姿与顺序 |
| F05 十指虚拟键盘 | GLM-H12-101/102/103/104/151、DS-H12-101/102、CODEX-H12-002 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | H12-102 独立十路仲裁器 30/30 已验收。H12-101 修复票据碰撞，仍需要真实双手接线及旧票据防重放。虚拟/视觉/HID、Python 候选与生产终态分别验证。 |
| F06 虚拟钢琴 | GLM-H12-105、GLM-H12-022 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | N/A | 实场景 Host 定向 15/15，当前探针仍需接既有获准 Elena 指尖及共享 FSM。保持独立琴键算法，接入统一 Host 后验收和弦、复按与反馈。 |
| F07 VR 空间交互 | H03/H04/H07/H13、GLM-H07-103、GLM-H08-022 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 默认场景已连接短独立遮挡样例。原始观测与长回放仍待真实导出。逐指接触桥缺获准 Host 批次与共享 FSM。 |
| F08 双手装配与复杂工具 | CODEX-H11-001、EXT-R19-STAGE3-BIMANUAL、EXT-R19-STAGE4-TOOLS、EXT-R19-STAGE5-DAILY、GLM-H11-103 | PARTIAL | PARTIAL | BLOCKED | UNVERIFIED | UNVERIFIED | N/A | R19 双向交接通过，装配与可动结构依赖同一自由场。GLM 适配训练任务与反馈 |
| F09 多模态感知及智能控制 | DS-H14-023、DS-H15-023、CODEX-H15-002/003、EXT-R19-STAGE6-DEXTERITY | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 现有贡献拆分与限位模块部分验收。确认 Composer 实际消费，核验来源、限位、拒绝与反事实 |
| F10 康复任务和游戏适配 | H16/H17、GLM-H11-103、GLM-H17-101/102/103/104/105/115/117 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 汉诺塔既有定向回放及 pointer/target、pointer/pursuit 软件适配已验收。独立验证 1000×700 和 1280×720 目标误差均为 0 px。GLM-H17-117 已冻结四条真实 QML 停留连续性及时间反例。设备标定独立验收。其他 Qt 游戏继续各自真实入口返工。 |
| F11 真实设备及系统部署 | H03/H04/H07/H13/H18 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 经核验的来源、路由、协议和部署材料作为软件证据。真机需另有设备、权限、版本和实际运行回执 |

生产 R18 `4a3b32180585f18728c2e25b9f7431be3dfe665c`。R19 隔离物理 `885f5a78d4a706ed5f7273a0da03e4af5cdc6223`。Stage 2 候选 `d4b1692f6227ad1652f54a9b680d492a0d0d2cc8`（REVIEW_PENDING，五项标准管理员源码核验通过，待 Codex 独立复跑）。授权手动输入候选 `32812d3ad552767ff13f8b916481b81e3508098b`（CODEX-H15-003 ACCEPTED，候选登记）。键盘候选 `327fe92f5003da5306728db7865bc01c87e9e633`。关联 [功能与任务索引](state/functional_task_mapping.csv)、[阶段原始审查](evidence/reviews/post-stage2-20261202/review.md) 和 [22:19 复核](evidence/reviews/hb-20261202-2219.md)。

## 里程碑（cycle02）

| 里程碑 | 定义 | 状态 |
| --- | --- | --- |
| M1 Stage 2 技术闭合 | EXT-R19-STAGE2-INHAND 由 Codex 复跑后 ACCEPTED | REVIEW_PENDING |
| M2 授权手动入口闭合 | 32812d3 补全 XML/左右手/手腕/epoch/revoke 证据后 ACCEPTED | 候选登记完成 |
| M3 R20 统一代码集成 | codex/virtual-hand-r20-demo-integration 单一 SHA 含 R19+Stage2+手动入口 | READY（工作区已登记；当前SAFE_STOP，未启动模型） |
| M4 统一技术 Demo | NeuralifeDemoHub 在统一 SHA 上可运行 | 依赖 M3 |
| M5 FreeHandSandbox | 自由交互沙箱（≠M4，需要 H08/H09/H10/H11 同 SHA 通过） | BLOCKED/P0 |
| M6 简化键盘输入 | 授权入口上的单指简化键盘 | PARTIAL |
| M7 完整十指键盘 | GLM-H12-101 逐指独立 Down/Hold/Up | P0 开发中 |
| M8 真机验证 | 真实设备全链路 | 未开始 |

## 2026-12-03 腕部与无袖展示增量

| 能力 | 任务与实际状态 | 本轮判定 |
|---|---|---|
| F01 高自由度运动与人体骨架 | GLM-H06-101 已验收的软件ROM/来源模型不等于实时控制；GLM-H06-110 READY（双侧空间腕位姿、保存/恢复、腕指帧保持）；GLM-H06-111 TODO（校准四元数解剖映射） | R20已有逐侧授权帧/Router，但DemoController状态共享并且手指帧会丢腕位；尚无双侧六自由度产品验收 |
| F04 统一自由交互环境 | EXT-FREE-HAND-SANDBOX v4 仍 BLOCKED | 加入双侧腕位/解剖控制、无袖正式显示、同场景验收；区分腕带物体整体移动与固定腕位的主动掌内运动 |
| F10 康复任务和游戏适配 | GLM-H06-121 TODO | 依赖统一Sandbox；记录软件目标/输出、ROM、时间、平滑度、重复、辅助比例和双侧差异，不冒充人体测量或临床疗效 |
| F11 真实设备及系统部署 | 本轮无设备验证 | 授权手动输入保持MANUAL软件来源；真机能力未测 |
| 正式展示去袖 | GLM-H06-120 READY（生成器默认无袖口）；CODEX-H06-120 TODO（正式Prefab更新） | R20生成器无条件重建袖口，正式Prefab有两个活动袖口节点；骨骼、蒙皮、碰撞、接触和授权保持不变 |

### GLM任务槽与任务依赖

| 槽位 | 当前任务顺序 |
|---|---|
| GLM-01 | GLM-H06-110 READY → GLM-H06-111 TODO（仅在前项验收后） |
| GLM-02 | GLM-H12-106 REWORK → H12冻结依赖；键盘/钢琴不中断 |
| GLM-03 | GLM-H06-120 READY → GLM-H06-121 TODO（须等Sandbox验收） |
| Codex | CODEX-R19-INTEGRATION-001；随后 CODEX-H06-120 正式Prefab去袖与统一验收 |
| Luna | 一次性 gpt-5.6-luna/max 只读坐标/算法复核已记录；没有真实周期自动化证据 |

### 调度核验

Blackboard v2116显示周期 `SAFE_STOP`，原截止 `2026-12-03 10:51:17 +08:00` 已到；本轮未续期、未启动新周期、未触发GLM/DeepSeek调用。可验证的本地Codex自动化为每小时检查；Blackboard scheduler配置仅有单个GLM每60分钟任务路由，未证实用户要求的三路GLM每30分钟及Luna每60分钟自动化。因此READY表示规格/工作区已准备，不表示模型已启动。

## 2026-12-03 通用能力补充与未闭合门

| 用户提出能力 | 已有能力/不重复范围 | 新登记或升版任务 | 当前判定 |
|---|---|---|---|
| 逐指对掌、连续协同、逐关节微调 | H02-101/103/105/106/107已验收部分；拇指H02-104返工；已有R20 Synergy decoder/provider | GLM-H05-102 v2；GLM-H15-102 v3；CODEX-H02-110 v2；GLM-H17-120 v4 | decoder/provider已有；IK与三模式UI仍待验收；掌弓/外展只按实骨和既有通道开放 |
| 指腹/指侧/各指节/掌面接触 | ElenaSkinContactSampler从蒙皮读取但当前按指只有远端采样点 | GLM-H08-101 v2、CODEX-H08-112、GLM-H08-103 v2 | 区域sidecar/契约/overlay TODO，区域估计不等于真实接触真值 |
| 按压、拨触、推、滑、拉 | 现有抓握执行器不承担no-grasp动作 | GLM-H08-110/111、CODEX-H08-110 | H08-110 READY；其余依赖未验收 |
| tip/pad/lateral/hook/cylindrical/spherical/palm-support | Coordinator有Pinch/Tripod/Power/FingerCage；现行策略只看指集合 | GLM-H09-110、CODEX-H09-110 | 几何候选和同一Coordinator集成均未完成 |
| 复合形状/铰链/滑轨/螺旋/插入 | PhysicalGraspBody支持Collider[]；GraspGeometryTarget解析4类几何；单一执行器已存在 | GLM-H10-110；EXT-R19-STAGE4-TOOLS v2 | profile与真实可动任务尚未验收 |
| 抛掷与接取 | 复用现有物权、正常Up/Cancel区分和刚体；尚无真实自由投掷/接取链 | GLM-H09-111 | TODO；正常Up允许有界软件刚体投掷，Cancel/失追冲量为0；接取走现有Coordinator |
| 基础手部练习目标 | 逐关节、Synergy与目标IK入口已存在或在建；没有可复用的连续训练模板 | GLM-H17-120 v4 | TODO；七类目标为参数化练习目标，经同一授权输入链驱动，不用预录动画冒充主动动作 |
| ROM、自然耦合、动作练习/辅助 | GLM-H02-106和GLM-H15-101已接受；H01-103蒙皮返工 | CODEX-H01-110、GLM-H17-120 v4 | 自碰撞门、可配置连续手部练习及通用剂量记录待做；不输出临床结论 |
| 自由交互Sandbox | 统一Sandbox仍为BLOCKED；Stage2为REVIEW_PENDING | EXT-FREE-HAND-SANDBOX v5 | 增加这些任务门后仍需同SHA集成和未预设操作验收 |

当前正式周期`SAFE_STOP`；本轮没有模型调用或Unity测试。`audit_active_workspaces.py` 发现另外8项历史READY任务没有工作区（见ACTIVE_WORKSPACES.md）；新建的GLM-H08-110工作区为OK_CLEAN。
