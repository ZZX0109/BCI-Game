# R19 多模型任务重分配与执行记录

证据时间：2026-12-02 14:03 +08；Blackboard `v1234`。本文是管理视图，任务状态仍以 `blackboard.md` 为唯一事实源。

## 1. 最新统计

| 项目 | 数量 |
|---|---:|
| 总任务 | 209 |
| ACCEPTED | 87 |
| BLOCKED | 1 |
| CANCELLED | 8 |
| IN_PROGRESS | 1 |
| READY | 17 |
| REVIEW_PENDING | 3 |
| REWORK | 4 |
| TODO | 88 |

| 控制面 owner | 总数 | ACCEPTED | 当前可执行/待审 |
|---|---:|---:|---:|
| Codex | 35 | 5 | 1 IN_PROGRESS、10 READY |
| GLM | 123 | 47 | 4 REWORK、2 READY |
| DeepSeek | 51 | 35 | 3 REVIEW_PENDING、5 READY |

`EXT-R19-PHYSICAL-GRASP` 因外部模型不是 Blackboard 角色而由 Codex 代管；它不代表 Codex 模型完成了开发。

## 2. 当前实际开发状态

| 执行方 | 实际路由/会话 | 当前状态 | 可核验证据 |
|---|---|---|---|
| Codex | 当前桌面会话的后端 provider/model 未写入本地文件，故记 `UNVERIFIED` | 执行任务池重分配、控制器变更、冻结和集成门 | Blackboard v1194→v1214 交易、快照和本文件 |
| ZCode / GLM | 要求路由 `new-provider/glm-5.3-flash`；本次没有新的模型调用回执 | 无 IN_PROGRESS；4项 REWORK、2项 READY | Blackboard任务证据与 `MSG-R19-GLM-REALLOCATION-20261202`；不能把配置当作本次调用 |
| DeepSeek Harness | 活跃证据为 `tencent-tokenhub/deepseek-v4.1-flash`、固定会话 `session-955fad9e-4b6e-4bc1-888c-950e24002e28` | `DS-H14-023` 已提交待审；共3项待审、5项READY | DS-H14-023 task状态回执、两项既有提交证据、5个新worktree |
| 用户直派 R19 | `USER_DIRECT_EXTERNAL`；provider/model/session `UNVERIFIED` | IN_PROGRESS；4个已修改文件及新增物理执行/实验/测试目录，仍无R19 commit/remote receipt | 已生成PhysicalGraspLab场景并看到Executor、Driver/Builder及EditMode/PlayMode测试源码；尚无测试运行回执，不得冒充GLM/DeepSeek |

## 3. R19 与原任务映射

| 原任务 | 原范围/现状 | 裁决 | R19/后续关系 |
|---|---|---|---|
| GLM-H08-101 | 通用接触几何，TODO | 保留 | 未来提供独立几何能力，不实现约束执行 |
| GLM-H09-020 | 非拥有型物理诊断，ACCEPTED | 复用 | R19读取诊断语义；验收不等于物理闭环 |
| GLM-H09-021 | 通用抓握运行时，TODO | CANCELLED/SUPERSEDED | 由 EXT-R19 唯一实现 |
| GLM-H09-022 | 抓握约束求解，TODO | CANCELLED/SUPERSEDED | 由 EXT-R19 的约束执行层覆盖 |
| GLM-H09-101 | 抓握分类基础设施，ACCEPTED | 复用 | 只作为分类/只读基础，不冒充运行时 |
| GLM-H09-102 | 软件抓握诊断，ACCEPTED | 复用 | R19消费诊断口径 |
| GLM-H09-103 | 抓握模式切换运行时，TODO | CANCELLED/SUPERSEDED | R19覆盖 pinch/tripod/power 及切换 |
| GLM-H09-151 | 抓握实验几何，ACCEPTED | 复用 | R19可复用目标几何与导出语义 |
| GLM-H10-020 | 掌内物理运行时，TODO | CANCELLED/SUPERSEDED | R19覆盖搬运/旋转/释放 |
| GLM-H10-021 | 物理操作序列器，TODO | CANCELLED/SUPERSEDED | 由R19完整闭环覆盖；算法规划仍由DS独立推进 |
| GLM-H10-101 | 掌内平移观察，ACCEPTED | 复用 | 观测数据供R19轨迹验收 |
| GLM-H10-102 | 旋转观测缺陷，REWORK | 继续 | 只修连续绝对姿态增量，不写物理运行时 |
| GLM-H10-103 | 指间传递恢复诊断，ACCEPTED | 复用 | 作为R19异常路径参考 |
| GLM-H10-151/152 | 平移/旋转实验，ACCEPTED | 复用 | 作为场景与量化参考，不等于主动物理操作 |
| GLM-H11-020 | 双手协调核心，ACCEPTED | 复用 | 保持唯一物权来源 |
| GLM-H11-021 | 第二个物权运行时，TODO | CANCELLED/SUPERSEDED | R19只能消费已有协调器，不建立第二套 |
| GLM-H11-101 | 交接诊断，ACCEPTED | 复用 | R19交接证据口径 |
| GLM-H11-102 | 双手搬运运行时，TODO | CANCELLED/SUPERSEDED | 由R19覆盖 |
| GLM-H11-103 | 装配和复杂工具，TODO | 保留 | R19完成基础交接后再冻结，范围更大 |
| CODEX-H08-003 | 接触差分门，READY | 继续 | R19集成前置门，不改R19物理代码 |
| CODEX-H09-001 | 抓握episode集成门，TODO | v2保留 | 机器依赖改为EXT-R19、DS-H09-020、H08门 |
| CODEX-H10-001 | 掌内操作差分门，TODO | v2保留 | 机器依赖改为EXT-R19、DS-H10-020、H09门 |
| CODEX-H11-001 | 双手并发门，TODO | v2保留 | 机器依赖改为EXT-R19、DS-H11-020、H08门 |
| CODEX-R19-INTEGRATION-001 | 新增统一准入门 | v2 TODO | 等EXT-R19及H08/H09/H10/H11全部验收后汇总 |

取消只表示停止重复派发；历史规格、版本与证据全部保留，完成率没有增加。

## 4. 重新安排的任务清单

### GLM：完整键盘和高自由度工程

当前可执行顺序：

1. `GLM-H12-101` REWORK：逐指canonical frame、指尖有效性和授权接触到A–Z，不得使用整手GraspStart或掌根替代。
2. `GLM-H12-102` REWORK：十指身份和双拇指Space真实ingress Down/Up/文本闭环。
3. `GLM-H01-104` REWORK：14段长度、逐值来源、确定性比例标定。
4. `GLM-H10-102` REWORK：连续绝对姿态导出有符号增量，处理q/-q；只做观察算法。
5. `GLM-H08-022` READY：接触资格、撤销和episode证据，避免R19文件冲突。
6. `GLM-H16-102` READY：具身/反馈实验矩阵，保持软件与临床证据边界。

依赖闭合后逐批冻结：`GLM-H12-020/022/103` → `H01-102/103`、`H02-101..105`、`H05-101/102`、`H06-101/103/104` → `H13-101/102/104` → `H15-102`、`H14-101/102`、`H17-101..115`。这些仍是目标队列，不因本文件自动变READY。

### DeepSeek：算法、实验和独立审查

1. Codex验收新提交的 `DS-H14-023` 以及 `DS-H15-023`、`DS-H10-020`；未验收前不释放依赖项。
3. `DS-H12-101` READY：逐指悬空触键候选和键盘指标，优先供F02闭环。
4. `DS-H07-101` READY：跨采样率Kalman/One-Euro/causal对照，输出GLM可复算格式。
5. `DS-H14-101` READY：真实数据存在才复跑；无授权数据则实现管线并BLOCK，不虚构。
6. `DS-H18-101` READY：30条全文证据卡与机器校验，不把文献工作冒充功能。
7. `DS-H16-101` READY：具身量表证据/许可/计分契约。

`DS-H10-021` 等 `DS-H10-020` ACCEPTED 且R19轨迹接口冻结后释放；`DS-H18-023` 等 `CODEX-H18-023`；`DS-H04-020/021/101` 等资源/回放准入门。DeepSeek不写Unity物理执行层。

### Codex：准入、键盘和统一集成

- READY：`CODEX-H18-026`、`H18-020/022/028/027`、`H12-002/003`、`H08-003`、`H05-002`、`H07-002`。
- 优先闭合真实调用回执 `CODEX-H18-026`，再完成接触差分 `CODEX-H08-003` 和键盘验收 `CODEX-H12-002/003`。
- `CODEX-H12-004` 等H12-101/102与现有评估门通过后释放。
- R19形成干净提交并经H08/H09/H10/H11四个独立门后执行 `CODEX-R19-INTEGRATION-001` v2，对公共文件、真实调用路径、PhysicalGraspLab和必要回归做最终准入。

## 5. READY 与依赖关系

- GLM拥有6项立即可执行容量（4 REWORK + 2 READY），因此没有绕过依赖额外释放TODO。
- DeepSeek当前无IN_PROGRESS，拥有3项REVIEW_PENDING和5项READY；五个READY worktree均为干净 `99382ba` 基线。
- Codex拥有10项READY；`CODEX-R19-INTEGRATION-001`保持TODO，直到R19 commit和H08差分门满足。
- 精确列表及版本见 `CURRENT_READY_QUEUE.md`。

## 6. 下一次统一集成计划

1. 重新读取R19工作区，核实实际模型/会话、基线、提交、文件与测试回执。
2. 拒绝未提交、混合范围或第二套Host/Router/contact/ownership实现。
3. 完成 `CODEX-H08-003` 同输入、独立实现的contact差分门。
4. 按v2规格完成 `CODEX-H09/H10/H11-001` episode、掌内和双手并发验收。
5. 冻结R19可接纳commit并创建 `codex-cycle01-r19-integration` 隔离worktree。
6. 先集成task-owned物理执行和场景，再逐个裁决当前共享/既有文件diff。
7. 运行PhysicalGraspLab定向EditMode/PlayMode；随后运行被共享接口影响的接触、物权、键盘与高DOF回归。
8. 形成ACCEPT/REWORK/REJECT，不直接合并main；有环境支持时补截图/视频。

## 7. 控制面证据

- 注册任务：Blackboard `v1194→v1196`。
- R19 READY/IN_PROGRESS、7项去重取消、5项DS READY、1项Codex READY：`v1196→v1211`。
- 总计划区清理、角色消息与R19进度：`v1211→v1216`。
- 254条终态任务历史OPEN消息经新增Codex原子控制操作标记 `SUPERSEDED`：`v1216→v1217`；没有冒用GLM/DeepSeek身份ACK。
- 机器索引同步、24个实际工作区审计和真实调度说明写回总计划：`v1217→v1218`。
- 每一步均生成 `snapshots/blackboard.v*.md`、`logs/blackboard-audit.jsonl` 和 `state/blackboard_transactions/*.json`（注册操作）。
- Blackboard status：`human_projection_consistent=true`、`strict_auth=PROVISIONED`。
- 正式周期和预算未变：截止 `2026-12-03 10:51:17 +08`，新增预算0 CNY。
- `state/long_term_task_index.json`、`long_term_pool_audit.json`、`long_term_dependency_edges.csv` 已从v1234重建：209项活动spec、缺失依赖0、依赖环0、非终态任务引用CANCELLED依赖0。
- `ACTIVE_WORKSPACES.md`/`state/active_workspace_audit.json`：25个活跃任务、24个实际worktree、24 clean、仅EXT-R19 dirty、READY违规0；此前缺失的6个Codex READY worktree已从已发布管理基线补建。
- 两个关键控制操作的原始追加式日志摘录见 `evidence/automation/r19-control-operations-20261202.md`。

## 8. 尚未闭合

- R19实际模型、会话ID、commit和远端状态仍 `UNVERIFIED`。
- R19已出现独立执行器、实验Driver/Builder、`PhysicalGraspLab.unity` 和测试源码，初步静态搜索未发现第二套Host/Router/contact/coordinator类；但仍无可接纳提交、远端发布回执和测试运行回执，当前只能登记为开发中，不能声称功能完成。
- 中央Windows调度是每5分钟一次性巡检并产生HANDOFF_READY，不等于真实模型调用；真实调用代理缺口仍由 `CODEX-H18-026` 跟踪。完整证据见 `evidence/automation/r19-scheduler-state-20261202.md`。
- 真机、人体、临床、真实握力及产品性能均未验证。
