# 2026-12-04 17 时全量待审及 Luna 核查

轮初 canonical Blackboard v2348，`REVIEW_PENDING=9`：`EXT-R19-STAGE2-INHAND`、`GLM-H17-021`、`GLM-H02-102`、`GLM-H12-103`、`GLM-H14-101`、`GLM-H06-110`、`DS-H04-020`、`DS-H07-101`、`DS-H18-101`。本轮逐项读取当前任务、规格、实际工作树及提交。只读检查他人的代码；本轮未运行 Unity 大回归。

| 任务 | 本轮证据与裁决 |
| --- | --- |
| `EXT-R19-STAGE2-INHAND` | `codex-physical-grasp-r19` HEAD `d4b1692`，87 项已跟踪修改尚未冻结。Codex 是作者且不能自验，保留 REVIEW_PENDING。独立非作者审查者需先得到清洁提交和 trace SHA，再复核单步提交、交接和场景门禁。 |
| `GLM-H17-021` | 干净 `618eee9`，r5 解决了自声明 receipt 可直接 PASS 的旧反例，但新 `_RECOMPUTE_COMMAND_RE` (`tools/virtual_hand/run_paradigm_conformance.py:243`) 实际只限制命令语法，不是脚本 allowlist。静态探针验证 `python tools/sync_to_host.py --entry e2c` 和 `python tools/package_v5.py --entry e2c` 均匹配正则，两个仓内脚本也存在；该流程在 281 行 `subprocess.run` 重跑登记的命令。处理不可信 receipt 时可能运行与范式验证无关且有写入副作用的仓内脚本。本轮没有执行这些脚本。转 REWORK：只允许冻结的无副作用验证入口/固定命令及参数，并对非白名单脚本保持 OPEN；增加该反例。既有 25/25 测试不能覆盖这个权限边界。 |
| `GLM-H02-102` | 干净 `3761034`，提交声称真实 Elena 骨骼 PIP 驱动，但 `glm-h02-102Tests.cs:121-178` 的 `BuildFingerChain()` 用 `new GameObject` 创建临时 MCP/PIP/DIP，测试直接写 `pip.localRotation = target`；没有加载 Elena prefab/mesh，也没有调用生产 `HandRigDriver` 路径。全仓 `GLMH02102Runtime` 仅出现在该任务类和测试中。当前 10/10 只证明合成骨链数学，不证明真实资产独立 PIP 控制或生产接线。转 REWORK：复用实际 Elena prefab/导出映射，在授权生产写入路径读取四指 PIP/MCP/DIP 局部旋转和非目标串扰；若公共文件需修改，先向 Codex 提最小补丁。 |
| `GLM-H12-103` | 干净 `ac5e779`。源码 `Down` 在任何 episode/actor 状态变更前以 `Enum.IsDefined` 拒绝非法 FunctionKey，提交回归 `Rework5_UnrecognizedFunctionKeyEnum_IsATypedMiss`，XML 20/20。旧反例从源码看已闭合。但规格要求真实模型路由及 Codex 独立测试；当前 route_checks 没有 12-04 对应 ZCode 会话回执，本轮未独立启动 Unity。保留 REVIEW_PENDING；Codex 取得路由/会话与独立定向运行后裁决。 |
| `GLM-H14-101` | 干净 `811e60c`。`IntentActionBridge.MapSeamRefusal` 分别保留 schema、provenance、class、time 拒绝；提交 XML 9/9。v3 目标文件之外还包含 `Scripts/H14/glm-h14-101.cs` 和其测试，需对账历史 v1 范围及是否造成双消费者；目前无 12-04 实际模型路由回执，本轮未独立启动 Unity。保留 REVIEW_PENDING，责任 Codex 审核文件范围、回执和定向测试。 |
| `GLM-H06-110` | 干净 `b454bd6`，提交 PlayMode 15/15。前轮 Codex 源审确认草稿/已接受腕部缓存分离、拒绝输入不污染持有帧。规格要求实际 GLM 路由，当前 route_checks 最晚 11-30，无法把旧会话回执绑定本次 r5。保留 REVIEW_PENDING；责任 Codex 补会话/路由证据后裁决。 |
| `DS-H04-020` | 工作树干净 HEAD `4c08b29`，所引 Codex 作者提交 `2e2e659` 为其祖先；49/49 提交测试和来源元数据尚待独立 Luna/非作者审查。保留 REVIEW_PENDING，Codex 不能自验。 |
| `DS-H07-101` | 工作树干净 HEAD `bfca5d0`，所引 Codex 作者提交 `f8d60bb` 为其祖先；71/71 既有测试不足以取代独立作者外审及 v1 规格冻结。保留 REVIEW_PENDING。 |
| `DS-H18-101` | 工作树干净 HEAD `f4e26cb`，所引 Codex 作者提交 `865f1c3` 为其祖先；64/64 既有测试及 30 行回填，来源访问/权限等级仍待独立复核。保留 REVIEW_PENDING。 |

## 本轮新增待审

轮中 GLM 新增 `GLM-H08-101`、`GLM-H08-110`、`GLM-H17-120` 三项，均已纳入审查：

| 任务 | 本轮证据与裁决 |
| --- | --- |
| `GLM-H08-101` | 干净 `5085c8c`，左右手真实 Elena skin sidecar 各约 22k 行，提交 EditMode 11/11；新增 pad/side 的几何判定有 `unclassified` 路径，旧 coverage.md 的前段明确是 rework3 历史，后段补记 rework4。当前没有本次模型路由与 Codex 独立重跑；保留 REVIEW_PENDING，由 Codex 审阅实际 sidecar 的 mesh GUID、左右覆盖率、法线和重复导出一致性后裁决。 |
| `GLM-H08-110` | 干净 `a4803df`，提交 10/10，新增深度驱动 SIMULATED 位移。源码 `PressPokeProcessor.cs:65-95` 的 `ConsumeAuthorizedEvents` 在预验证整批时只比较每个事件与进入批次前的 `_lastSequence`，不更新临时 watermark。例如已接收序号 5，下一批目标事件序号 `[8,7]` 均大于 5，预验证通过并提交，最后 watermark 回退为 7；这违背严格递增与整批原子拒绝，后续可重复处理序号 8。现有回归只覆盖 `[6,5]`，没有覆盖两个都大于旧 watermark 的反序。转 REWORK：预验证使用临时 previous 序号并只在全批通过后提交；增加 `[8,7]` 和 `[8,8]` 反例。其 SIMULATED 深度不应被称作物理力或真实按键测量。 |
| `GLM-H17-120` | 轮中又新增待审；干净 `29bc6f2`，提交 EditMode 11/11。源码已在 profile 构造、ROM、难度请求、Step(dt) 和动作目标上加非有限拒绝；`HandExercisePattern.cs` 是同一候选中的必要修改，但在 v4 规格目标文件表之外，须由 Codex 对账文件归属及已验收基线。本轮未独立运行 Unity，也无该 ZCode 会话路由回执；保留 REVIEW_PENDING。软件训练档案不能被称作患者处方或临床效果。 |

## Luna 交接与 READY 队列

Luna 委派仍登记在 DS-* 历史 ID 的 `executor_role=luna`；正式 scheduler 是 SAFE_STOP，不能把 READY 当实际模型调用。`DS-H02-110` 独立工作树现有干净提交 `ad1e8fd`（Elena XYZW 四元数修复）；`DS-H06-110` 独立工作树现有干净提交 `3e57ab9`（腕/前臂参考、测试、结果及报告）。**这两个提交的任务报告都明确写作 Codex desktop 执行，Luna provider/session 未验证**；Git author `Neuralife Dev` 不能推翻报告中的实际执行身份。两项在 Blackboard 仍为 READY，没有 Luna 角色网关领取/提交记录。本轮记录真实代码存在，但不能计作 Luna 执行或验收，也不能据此重启预算周期。`DS-H09-110`、`DS-H11-110`、`DS-H16-101` 仍是计划 READY；交接队列已迁移到 Luna 五项，待迁移的 PAUSED/其他项保留原状态，已认证 Luna 实际执行数为 0。

GLM READY 为 `GLM-H15-102`、`GLM-H17-111`，均需在任务规格/隔离工作区与周期权限门内领取。`GLM-H08-101`、`GLM-H08-110` 正由原会话执行，工作区只读。没有为凑 READY 数量开放 H12/H05 的依赖未满足任务。

## 轮末核对

最后一次读取 canonical Blackboard v2359，人工投影一致。轮初待审 9 项；轮中新增 3 项；本轮验收 0、返工 3、阻塞转移 0；轮末待审 9 项。上述 12 项均有本轮逐项结论。三条返工转移和对应 GLM 交互消息均经 Codex 角色网关写入；待审九项保留明确的独立审查者与解除条件。七项 READY 的工作区均存在且干净，规格中写明的 ACCEPTED 依赖未见缺口。正式 scheduler 仍 SAFE_STOP，未据此启动新的模型调用。GitHub SHA 在提交后单独核对。
