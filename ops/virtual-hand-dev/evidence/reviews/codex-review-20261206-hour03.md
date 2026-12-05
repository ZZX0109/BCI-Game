# Neuralife 每小时审核（2026-12-06 03:20 +08）

起点 Blackboard v2857，248 任务、12 REVIEW_PENDING、8 READY；本地与 GitHub `codex/virtual-hand` 均为 `8ec6525c4ee9c4ef8bfc388bbc879dcdddbbc7ad`。正式周期 SAFE_STOP。12 项起始待审逐一核对规格、提交、隔离树、源码及测试/外部门禁；本轮无新增待审（结束前重读再核）。

## 十二项待审结论

| ID | 实际证据与本轮结论 | 后续门/责任人 |
| --- | --- | --- |
| `GLM-H08-103` | 干净 `1cee1b6`；左右 sidecar JSON 各解析 5 指，保存场景有 16 marker，源码中 `host.DrainFingerContactEvents` 已缩至 1 处且同批分给 trace/overlay。作者 9/9 PlayMode、2/2 EditMode。Codex 独立 Unity 2022.3.62f3c1 PlayMode 9/9、退出码 0，回执 `hour03-20261206/h08-103-independent.xml` SHA256 `0b5360695fdad3bccc54e25d3686241ac083f3938a90c2865c82d0b0a69adced`。经网关 **ACCEPTED v2867**，仅限软件区域覆盖展示；不称真实触觉/接触真值。 | 下游 Game04 集成仍要单独验收，不重复造接触 FSM。 |
| `GLM-H08-111` | 干净 `561f9bd`；逐 `(hand,finger)` 保存点/法线/序号，Up/Cancel 移除成员，Push/Slide/Pull 选最新仍有效点；无 grasp owner。作者 25/25；Codex 独立 PlayMode 25/25、退出码 0，回执 `hour03-20261206/h08-111-independent.xml` SHA256 `1e5bc3e4c32d4d41c85ee1d29b2d7ea75e9c2129e3434d674dc23a32bf61ed00`。经网关 **ACCEPTED v2868**，仅限独立 processor/物理命令算法。作者全量 PlayMode 125/142，17 个 Demo BuildSettings 失败；隔离基线证明其中 9 个同类失败，故不能声称全量回归通过。 | `CODEX-H08-110` 生产入口尚等 R19 集成，不能把本验收当真实物理场景完成。 |
| `GLM-H12-022` | 干净 `b106456`，作者 4/4 PlayMode。`git ls-files *ContactTextLab.unity` 为空；`BuildLabScene` 只建当前场景层级，PlayMode 无法保存，菜单保存的是当前场景而非承诺路径。`TextDelta` 用 `EpisodeId=-1/Tip=default`，功能键每 Tick 遍历全部历史事件。 | 经网关 **REWORK v2859**，GLM 消息 v2860：提交真正可加载的保存场景与逐指来源/episode trace；功能键按增量游标记录一次。 |
| `GLM-H02-104` | 干净 `59c0cbf`，作者 5/5 PlayMode。名为 `Proposals_DriveThroughHostRouter` 的测试只是添加 Host/Router，实际仍调用 `driver.SetControls`；仅右手驱动，残差可比初始值恶化 0.05m 仍算通过，控制由相对距离启发式决定。 | 经网关 **REWORK v2861**，GLM 消息 v2862：真正从授权 Host/Router 走唯一写链，左右各四目标按实际骨响应和残差改善或 `UNSUPPORTED` 验收。 |
| `GLM-H06-121` | 干净 `5566a8d`，作者 10/10 EditMode。`WristRehabSample` 无侧别，`CrossSideSample` 无可触发路径、双侧差值结构上永远 NaN；MANUAL+MeasuredHuman 未拒绝，时间可倒退；名为 normalized jerk 的公式只求一次速度差（加速度）。 | 经网关 **REWORK v2863**，GLM 消息 v2864：补侧别/来源门和正确可复算指标，缺值继续显式 unavailable。 |
| `GLM-H05-104` | 干净 `886d408`，作者 PlayMode 4/4、EditMode 611/611；独立查看 r11 PNG 已能读 R_index/L_middle 和数字残差。但该 `TextMesh` 标签由测试 `BuildOverlay` 暂时创建，提交未改生产 runner/builder/保存场景；这张带标签截图不能证明用户直接打开场景就看到相同标签。 | 经网关 **REWORK v2865**，GLM 消息 v2866：把身份/残差/来源状态放入真实场景 HUD，以未加测试覆盖物的场景视图复核。 |
| `GLM-H17-110` | `25f5e7a`，提交 r8/r9 PlayMode 各 24/24；12 个未跟踪旧测试日志/XML 仍在，HEAD 和源码未变。 | 保留 REVIEW_PENDING；GLM 固定证据集合，Codex 独立旧 API/双手自然顺序定向验收。 |
| `GLM-H01-103` | 干净 `0f19c5a`，r18 30/30 targeted、全量作者回执及左右图/hash；HEAD 未变。 | 保留 REVIEW_PENDING；Codex 独立双侧 Elena BakeMesh/mesh-mask/hash、篡改引用和禁用 corrector 反例。 |
| `EXT-R19-STAGE2-INHAND` | `d4b1692`，87 项未提交轨迹/结果，Codex 作者；HEAD 未变。 | 保留 REVIEW_PENDING；非作者冻结/复算物理轨迹，分清固定腕主动掌内操作与腕带动物体。 |
| `DS-H04-020` | 干净 `be092c9`，51/51 合成测试、source freeze、报告；Codex 作者，HEAD 未变。 | 保留 REVIEW_PENDING；非作者核一手方法、许可和指标。 |
| `DS-H07-101` | 干净 `bfca5d0`，71/71 与官方时钟资料草案；Codex 作者，HEAD 未变。 | 保留 REVIEW_PENDING；非作者核官方 v1 时钟与跨速率边界。 |
| `DS-H18-101` | 干净 `f4e26cb`，30 卡/64 检查，Codex 作者，HEAD 未变。 | 保留 REVIEW_PENDING；非作者逐卡核 DOI、全文、样本、指标、许可，摘要资料维持 OPEN。 |

待审结算：起始 12、新增 0、ACCEPTED **2**、REWORK **4**、BLOCKED 0、保留 REVIEW_PENDING **6**；12/12 均有本轮结论。Codex 首次独立 Unity 命令误加 `-quit`，进程 0 但没产生 XML，未计测试；改用 `-runTests` 不加 `-quit` 后两项分别产生上述 9/9、25/25、退出码 0 回执。本轮没有重跑全量回归。

## 队列、Luna 与调度

最新 v2868：ACCEPTED 168、READY **8**、REVIEW_PENDING 6、REWORK 4、TODO 38、BLOCKED 9、PAUSED 7。8 READY：Codex `CODEX-H02-110`、`CODEX-H09-110`；历史 DS owner / Luna executor `DS-H16-101`、`DS-H08-110`、`DS-H02-110`、`DS-H06-110`、`DS-H09-110`、`DS-H11-110`。逐项核对 8 个工作区都存在且干净，规格中的已验收依赖满足。GLM 本轮四项返工仍可由原执行会话继续；没有为凑 READY 数量放行 H17-114（虽 H08-103 已验收，但占位源码规格和未建工作区，且键盘/游戏接线仍在返工）。H13 需 XRI 包，H03 需 PICO 真机，FreeHandSandbox/R19 仍有物理轨迹独立验收门。

Luna 已登记角色且六项历史 DS 任务委派 `executor_role=luna`，隔离工作区及依赖已就绪；本轮 `actor=luna` 黑板审计 0、精确 Luna Max 路由回执 0、实际领取 0。三项旧 DS PAUSED 未迁移/恢复。Blackboard formal_cycle 仍 SAFE_STOP，未续期、未加预算、未主动启动模型。READY 是计划资格，不是正在运行。
