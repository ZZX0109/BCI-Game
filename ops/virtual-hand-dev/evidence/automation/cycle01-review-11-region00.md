## 00 总目标与计划（仅 Codex 可写）

- **长期目标**：在合理技术、许可、预算和安全约束下，持续提高虚拟手的运动自由度、逐关节独立性、感知精度、物理真实性、抓握/手内操作、双手协作、VR交互、多模态控制及全部康复范式的通用能力。26键打字和首个72小时周期均为阶段验收，不是最终目标。
- **能力与证据层级**：H01–H18由 `LONG_TERM_ROADMAP_V112.md`、`LONG_TERM_TASK_INDEX.md`、`CAPABILITY_MATRIX.md` 双向追溯；规格/调研、独立原型、Unity/Qt集成、真机、长时/跨设备、科研/产品证据不可互相冒充。
- **任务池**：Blackboard现登记197项（原110项完整保留 + v112候选86项 + 基于真实差分冲突新增 `GLM-H08-023`）。GLM 117、DeepSeek 47、Codex 33。远期候选进入READY前必须消除 `PLANNED-FREEZE`，冻结真实文件、类、函数、基线、命令与阈值。
- **父子统计**：`parent_task_id`只表达拆分归属，不自动构成错误的串行依赖；父项完成率不得用子项数量虚增。机器依赖边见 `state/long_term_dependency_edges.csv`，全池审计见 `state/long_term_pool_audit.json`。
- **执行队列**：只按 `IN_PROGRESS → REWORK → READY` 领取；TODO严禁自动执行，REVIEW_PENDING等待Codex独立验收，BLOCKED保留外部门禁。当前精确顺序见 `CURRENT_READY_QUEUE.md`。
- **当前主链**：26关节点输入 → 逐关节控制 → 骨骼重定向 → 双手显示 → 逐指接触 → 26键/钢琴 → VR空间交互；随后推进抓握、手内操作、双手装配、多模态控制与全部入口适配。
- **角色方向**：GLM主做Unity/C#/资产/设备/Qt工程；DeepSeek主做可运行参考算法、语料、实验及GLM独立审查；Codex维护架构/规范/依赖并承担差分验证、修复和最终验收。比例是方向，不以无意义拆分凑数。
- **周期保持不变**：正式周期仍为 `2026-11-30T10:51:17+08:00` 至 `2026-12-03T10:51:17+08:00`，不因重构重算，到期不自动续期。新增付费预算上限0 CNY。
- **调度拓扑**：ZCode每60分钟、DeepSeek Harness每90分钟执行各自一个主任务；Codex App每60分钟巡检、每120分钟完整审查及真实Chrome交互。Windows中央调度已改为每5分钟可恢复的一次性巡检并有返回0证据；它负责时钟/截止/台账，不得把HANDOFF_READY冒充模型完成。
- **调度核验**：ZCode 与 DeepSeek 原生提示已经改为按 IN_PROGRESS → REWORK → READY 领取。GLM 在旧提示期间曾自行释放两项 TODO。Blackboard 现已在交易层限制 TODO → READY 只允许 Codex。中央原生调用回执统一核验仍由 CODEX-H18-026 跟踪。
- **运行边界**：允许隔离worktree、任务分支、源码/测试修改和本地commit；禁止push、merge、污染dirty主工作树、擅装依赖、升级Unity、删除正式源码、人体/临床/FES/机器人真机动作或把模拟/镜像/预测/辅助冒充实测。
- **路由**：GLM固定 `new-provider/glm-5.3-flash max`；DeepSeek固定 `tencent-tokenhub/deepseek-v4.1-flash`。任何漂移、429、会话中断或未获真实Chrome回复均如实留证。

### v112扩展派发记录 · 2026-11-30

- 来源：`C:/Users/Ait/Downloads/Neuralife_全量开发任务清单_v112扩展.md`，SHA-256 `1facafb0d045e4444e376a1bdba9f9aea4ec2e1cce9ca1a6366805708b043784`。
- 86项候选经原子批次 `register-v112-extension-86-20261130` 登记；不可变规格位于 `state/task_specs/`。
- 已独立验收：`GLM-H18-012`、`GLM-H17-020`、`GLM-H03-023`、`DS-H07-021`、`DS-H01-020`。
- Codex新增真实开发：`CODEX-H08-002` commit `e62b907`，14/14比较器测试、101/101 oracle测试和两项Unity实际追踪导出均通过；差分门真实发现Contact时序、pending-release Held及object-switch Up/Cancel冲突，因此新增并READY `GLM-H08-023`，未虚报等价。
- `CODEX-H18-101`因依赖 `CODEX-H18-026` 未验收已纠正为BLOCKED；`CODEX-H18-104`因规格仍含PLANNED-FREEZE已退回TODO；精确回执门 `CODEX-H18-026` 已READY。
- 持续队列已一次性扩充。执行与返工的实时顺序见 CURRENT_READY_QUEUE.md。每个模型同时执行一个主任务。
- 依赖审计：197/197规格存在，未登记依赖ID=0，依赖环=0；远期86项仍需逐项源码冻结。

- **Chrome 技术复核 02**：已保存真实回复并完成裁决。优先修复每只手无驱动与失追边界，再联动接触失效与逐指恢复。参考 IK 先修结果状态和钳制统计，DLS 为首选移植候选。验收分时间、身份和几何三类，规格与证据见 evidence/automation/cycle01-review-02-decision.md。

- **Chrome 技术复核 03**：接触差分先用同一份不可变输入由两端独立导出。26/27 生产入口与来源超时可先分别实现，最终使用同一接触回放边界验收。IK 压力语料在冻结共用骨架及接口后独立推进。具体任务指令和裁决见 evidence/automation/cycle01-review-03-decision.md。

- **Chrome 技术复核 04**：接触两端先比实际消费的输入账本，再比事件。来源仲裁以重复和乱序对照无新样本的 Lost 时刻，走生产 26/27 入口。腕臂分别测位置、总旋转和前臂轴向扭转，可独立验证。见 evidence/automation/cycle01-review-04-decision.md。

- **Chrome 技术复核 05**：在既有 Unity 接收和重定向调用中串接类型化桥接及滤波，导出实际返回。用标签、滤波标记和导出负对照证明生产使用。腕臂独立读取手根实际变换，验证局部扭转和整体旋转不变性。见 evidence/automation/cycle01-review-05-decision.md。

### 2026-12-01 00:49 +08 Chrome 第六轮
已在指定会话以 GPT-5.6 Sol / Pro 5/5 收到回复。采纳按样本接受、回放到真实骨架，以及数学 FK、控制输出、实测骨骼三类可复算证据。H02 承担唯一关节布局变换，H07 承担一次消费和滤波，H13 承担生产仲裁租约，H05 负责独立运动学产物。DeepSeek 恢复共享网关后继续 DS-H07-022 的固定种子故障语料。隔离实验场景继续按 READY 推进。决策证据见 evidence/automation/cycle01-review-06-decision.md。

### 2026-12-01 02:50 +08 Chrome 第七轮
已核验 GPT-5.6 Sol / Pro 5/5 实际回复。离线逐指接触的两个冻结场景已验收。下一主线为 H03 双手正常轮询经唯一 Typed 桥、每手独立的实时时钟仲裁、驱动与显示分离，随后接入生产权限。DS-H08-022 已有离线场景追加旧显示仍相交的负对照。GLM-H08-021 与 CODEX-H18-023 维持原依赖。详细裁决 evidence/automation/cycle01-review-07-decision.md。

### 2026-12-01 05:02 +08 Chrome 第八轮
已核验 GPT-5.6 Sol / Pro 5/5 实际回复。H02 先接唯一真实 H03 正常运行入口，再用同一来源链验证 H07 的一次消费与 H13 的单调秒级权限，保持接纳、待消费、授权和视觉持有分别记录。H05 保留三类证据并修正四元数全局符号及非中立骨架观测。待四项边界闭合再冻结隔离集成基线。本周期禁止合并，CODEX-INTEGRATION-001 保持 TODO。详细裁决 evidence/automation/cycle01-review-08-decision.md。

### 2026-12-01 06:58 +08 Chrome 第九轮
已核验 GPT-5.6 Sol / Pro 5/5 回复。H02、H07、H13 使用同一真实 H03 每手接受路径，来源顺序与权威主机到达时钟分离。H05 保留 manifest 原件与 1e-6 rad，整体符号裁决绑定原件哈希。DS-H07-022 的合成基准已可独立复现，作为离线探针参考，任务正式提交仍受 Git 索引与黑板写锁限制。详细裁决见 evidence/automation/cycle01-review-09-decision.md。

### 2026-12-01 09:11 +08 完整审查与 READY 批次
已验收 GLM-H05-020 的离线 FK、冻结 1e-6 rad 门与已有 Elena 配置读回，开放 CODEX-H05-002 独立一致性比对。H02、H07、H13 分别修正错误包驱动缓存、滤波后带源 ID 的主动控制路径、现有生命周期下的单次双手轮询与显示授权分离。新增 READY 为 GLM-H10-151/152、DS-H10-151、DS-H09-152，覆盖离线掌内平移/旋转与独立算法参考，详见 task_batches/cycle01-ready-wave5-20261201/README.md。审查与证据见 evidence/reviews/codex-heartbeat-review-20261201-0856.md。

### 2026-12-01 09:15 +08 Chrome 第十轮
首次提交出现消息流错误，同一 GPT-5.6 Sol Pro 5/5 重试后获得完整回复。采纳双手只采集一次、每手独立接纳、原始记录和显示不进入主动控制。只用明确换源或重置信号切段，乱序不续期。H05 独立门按原清单运行，数值边界复算否决点积示例，用相对四元数的 atan2；详见 evidence/automation/cycle01-review-10-decision.md。

### DeepSeek 固定会话与全量任务清单 · 2026-12-01
原规则已经通过 Harness 原生工具绑定现有 09:21 会话，保持指定 DeepSeek 路由、原 90 分钟周期和截止。以原定两次投递回执核对运行。已汇总全部 51 项和八个任务包，补齐九项 READY 的隔离工作树，DS-H07-022 复跑验收，DS-H08-022 继续执行。详见 DEEPSEEK_WORK_PLAN.md。

### GitHub 更新 · 2026-12-01
UnityGame-for-BCI 的 codex/virtual-hand 已快进至 2e317d7；已核验审查分支 codex/virtual-hand-reviewed-20261201@d2f74a9（Unity EditMode 362/362）。BCI-Game 的 codex/virtual-hand-research-20261201@c7c1161 已核验（算法 887、协议/工具 86 项通过）。H07/H13 仍在返工，发布范围、来源和值见 evidence/automation/github-publish-20261201.md。

### R11 离线双手集成 · 2026-12-01
GitHub Unity 分支 codex/virtual-hand-cycle01-r11@34457cc 已回读。按声明 ID 接纳双手回放，复用现有滤波、布局桥、FillControls 与 Elena 原资产。回放配置每手独占写入，明确失效和超时保留当前显示。完整 EditMode 371/371，自动更新 PlayMode 1/1；主 FirstPersonHands 的原控制器模式仍待接线。审查 DS-H08-022、DS-H11-020、DS-H18-022 已验收，GLM-H07-013/H13-021 继续返工。原始 XML/日志在 evidence/reviews/codex-r11-runtime-20261201。

### 2026-12-01 11:32 +08 · Chrome 第十一轮复核
- 11:22:12 +08 发送 R11 实际增量与三项技术问题。11:27:40 +08 在指定会话看到回答已完成。模型及思考档位以 Chrome 可见 GPT-5.6 Sol / Pro 5/5 为证，未取得后端路由记录。真实回复摘要与发送、收件凭证位于 logs/chrome/cycle01-review-11-20261201.*。
- 裁决 MODIFY，详见 evidence/automation/cycle01-review-11-decision.md。GLM-H13-021 负责常规 FirstPersonHands 唯一手指写入，保留控制器腕位回退、镜像、BeforeRender；GLM-H07-013 独立处理每手可验证流代次。二者组件写入范围隔离，综合验收使用正式 prefab 的 PlayMode 路径。
- 既有接触流程保持，在 GLM-H08-021 按其依赖接入实测与必要关节资格，推断或镜像不得产生新接触。CODEX-H18-023 纳入 Replay 冒充 Device 的负对照。光学真机需要事先授权的硬件和兼容提供者。
- 已释放 GLM-H02-022、GLM-H11-020、DS-H11-021、DS-H12-021、DS-H15-022。隔离工作树及只读跨分支引用见 evidence/automation/codex-heartbeat-ready-worktrees-20261201-1119.csv。长期能力路线不缩小到键盘，当前正式周期沿用原起止和预算。

<!-- BOARD_VIEW:00 START -->
### 全局台账摘要（由机器状态自动同步）

- 任务总数：207；人工 Codex/用户派发：204；交互消息：93。
- 状态计数：ACCEPTED=32, BLOCKED=1, CANCELLED=1, IN_PROGRESS=1, READY=35, REWORK=3, TODO=134。
<!-- BOARD_VIEW:00 END -->
