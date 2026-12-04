# Codex 每小时审核｜2026-12-05 04:11–04:15 +08

## 起始状态和全部待审

- `codex-blackboard.ps1 status`：canonical Blackboard v2555、247 项、159 ACCEPTED、5 REVIEW_PENDING、5 READY、投影一致；正式周期 `SAFE_STOP`。起始五项：`EXT-R19-STAGE2-INHAND`、`GLM-H01-103`、`DS-H04-020`、`DS-H07-101`、`DS-H18-101`。本轮新增待审 0。
- 本轮开始时 GitHub `codex/virtual-hand` 为 `ada63b916ee52862b2621b1e8d37eb2e7639ae09`。所有候选工作树只读检查；未修改别人的 Unity 源码。

## 逐项证据与裁决

| 任务 | 本轮核查 | 结论和解除条件 |
| --- | --- | --- |
| `GLM-H01-103` | 隔离工作树 `agent/glm-h01-103@9756090b825256120afb86de906804287c3fb10d` 干净。检查 `GLMH01103StretchPreviewTool.cs` 的前后 span 实现、预览测试、16/16 EditMode XML、实际 testFilter、四姿态 receipt、八张 PNG 哈希并打开抓握前后图。16/16 和哈希均成立；新指标四姿态仅下降约 0.09–0.13%，绝对降幅约 0.00007–0.00012 m。测试只断言 after<before。代码取任何正权重的 parent-bone 顶点全域投影最大 span，并以 `lossyScale.x` 处理任意轴；其结果不能直接证明局部网格畸变改善。receipt 的 metric 描述仍称 world segment length DistortionRms，与实现不符。没有无操作、整体缩小、非均匀缩放、双过伸与非目标区域反例，也未覆盖左手和掌腕接缝。 | **REWORK**。通过网关 v2555→v2556，并在 GLM 交互区写入 `MSG-CODEX-H01-103-REWORK-HOUR04-20261205`。冻结独立局部几何参考；同姿态真实 BakeMesh 对应顶点比较；加入可使假改善失败的反例和保真门；保留旧原始回执。不可只用微小 `after<before` 自验。 |
| `EXT-R19-STAGE2-INHAND` | 隔离工作树仍 `codex/virtual-hand-stage2-inhand-r19@d4b1692f6227ad1652f54a9b680d492a0d0d2cc8`，87 项修改，主要是 acceptance NDJSON；查看 v4 规格、HEAD 修改清单和 `evidence/R19-stage2/Results.md`（报告称 EditMode 26/26、Stage2 PlayMode 12/12、R19 回归 7/7 与 2/2、14 场景/56 流）。本轮没有新的干净提交或重新冻结的哈希树。 | 保留 **REVIEW_PENDING**。由 Codex 作为非提交作者审查；需执行者先冻结全部 87 个变化、提交实际源码/证据的干净 SHA 和哈希，再独立复算单步提交、两物体、转移/释放和实际 Rigidbody/固定腕位轨迹。不能把既有自述或脏证据验收。 |
| `DS-H04-020` | 干净 `agent/deepseek-h04-020@be092c90748acec33833c571e374710fc386e014`；查看 v1 规格、`reconstruction_benchmark.py` 相关提交清单、source-freeze 与 test-report。报告明示本次修复由 Codex 编写、51 项测试与 26 合成用例；实际 MANO/FreiHAND 数据与指定模型路由未核验。 | 保留 **REVIEW_PENDING**。Codex 是作者，不能自审自接收；交由非作者审查者核对源代码、复跑测试、许可/来源及范围，再裁决。 |
| `DS-H07-101` | 干净 `agent/deepseek-h07-101-r19@bfca5d0771431781077b5d6e8fa2d5ed5e9e19aa`；查看 v1 规格、源冻结及报告。报告含 0.486 s 断点例、71/71 测试和 16/16 确定性结果；报告及 source-freeze 明示 Codex 作者、v1 仍有 `PLANNED-FREEZE`。 | 保留 **REVIEW_PENDING**。先用受控网关冻结正式规格和当前 SHA，再由非作者审查重采样断点、源索引/时间戳、指标时间对齐并复跑；不可自验。 |
| `DS-H18-101` | 干净 `agent/deepseek-h18-101-r19@f4e26cbb9042a7ed45a876e7419cf636910baf79`；查看 v1 规格、source-freeze、test-report。报告列 64 项测试、30 来源卡与 CSV 回填，三个出版社直开受阻，期刊分区全 OPEN；增量由 Codex 编写。 | 保留 **REVIEW_PENDING**。非作者审查者须复核卡片与原文来源、OPEN 字段、去重和回填，不得把报告自述或 synthetic/declared 记录视为全文核验。 |

## READY 和 Luna 交接

- 现有五项 READY 全是保留 DS 历史 ID、`executor_role=luna`：`DS-H02-110`、`DS-H06-110`、`DS-H09-110`、`DS-H11-110`、`DS-H16-101`。逐项读取当前规格；列示前置任务在机器台账均为 ACCEPTED。对应干净工作树 HEAD 分别为 `53385a7`、`7f5bf79`、`bb8f19c`、`f74b128`、`2c93457`。这些已有本地候选代码和过去的 Codex 报告，但 Blackboard 尚无 Luna 实际领取或交付。`luna-blackboard.ps1 status` 成功、凭据投影一致；`models.json` 配置为 `gpt-5.6-luna/max` 且 provider=null，`workers.json` 的 Luna bridge 为 disabled。**已迁移**：五项委派/规格/干净工作树；**待迁移**：真实模型路由、会话与新周期授权；**实际运行**：本轮可核验的 Luna 领取/调用为 0。
- 正式 `SAFE_STOP` 已过 2026-12-03 10:51:17 +08 截止，不擅自启动 Luna 或其他模型，也不因 READY 数量目标绕过权限。当前五项是储备；本轮没有新解锁任务。

## 轮末核对

- 网关写回后 Blackboard v2557、投影一致：初始待审 5、新增 0、ACCEPTED 0、REWORK 1、BLOCKED 0、仍 REVIEW_PENDING 4。四项保留者均有本轮审核结论和解除条件。`GLM-H01-103` 当前 REWORK；未把 Codex 作者工作自验。
- 本轮只做独立审查、任务裁决和审计记录；没有生产源码修改、依赖安装、Unity 全量回归或新周期模型调用。
