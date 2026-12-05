# Codex 18:14–18:23 审核及 READY 放行（2026-12-05 +08）

## 当前结论

Blackboard 经受控网关由 v2663 升至 v2673，投影一致。247 项中 ACCEPTED 159、READY 8、REVIEW_PENDING 5、REWORK 3、TODO 47、BLOCKED 10、PAUSED 7、CANCELLED 8。正式周期仍 `SAFE_STOP`（既有截止 2026-12-03 10:51:17 +08），本次未启动模型或扩充预算。

## 八项 REVIEW_PENDING 逐项复核

| 任务 | 精确候选 | 裁决及独立证据 |
| --- | --- | --- |
| EXT-R19-STAGE2-INHAND | `d4b1692`，87 dirty | 保持 REVIEW_PENDING。工作树仍有 87 个改动，冻结的 BoxRotation trace 与工作树不一致；Codex 作者不能自验收。 |
| GLM-H01-103 | `0f19c5a`，clean | 保持 REVIEW_PENDING。既有 30/30 定向、174/174 全量回执；尚缺审查者自有的四姿势 BakeMesh 顶点、mask、hash 及反例核验。 |
| GLM-H05-102 | `fea7326`，clean，12/12 定向、166/166 分支全量，Python FK parity 2 tip <0.001 m | **REWORK**。`FingertipIkPoseProvider.cs:426–431` 只验证输入有限值，`:556–560` 无条件复制未求解通道；对 index-only target 输入 `currentControls20[0]=2` 会输出 2，违反 v3 所有输出通道 0–1/ROM。需补越界反例与 Host/Router 提议消费证据。 |
| GLM-H05-103 | `814ae5e`，clean，7/7 定向 | **REWORK**。`glm-h05-103.cs:184–209` 已移除 accepted mapping 参数，源关节由目标骨数组 `i+1` 推断，且传入目标 openLocal 作为 source bind；配置的 14 段 source-target 对应关系不约束动作提议。左手证据是程序镜像，不是独立左资产。 |
| GLM-H18-104 | `52b658c`，clean，11/11 定向 | **REWORK**。`LongRunPerformanceMonitor.cs:274–280` 将 `GC.GetTotalMemory` 堆存量正增量记作 allocation；新增 `SampleOnce`/报告方法，但 `evidence/GLM-H18-104/` 只有测试及结果 JSON，没有真实桌面长时采样报告或 H18-101 replay。 |
| DS-H04-020 | `be092c9`，clean | 保持 REVIEW_PENDING。49/49 测试已记；仍缺非作者独立的原始资料/许可与指标复算，Codex 作者不能自验收。 |
| DS-H07-101 | `bfca5d0`，clean | 保持 REVIEW_PENDING。仍缺源冻结、0.486 s 采样缺口及跨采样率时间戳的独立核算，Codex 作者不能自验收。 |
| DS-H18-101 | `f4e26cb`，clean | 保持 REVIEW_PENDING。30 张研究卡仍需非作者的全文、DOI、样本及指标逐条核验，Codex 作者不能自验收。 |

三项 REWORK 均通过 Codex 网关发送了精确源码位置和最小修复建议，消息 ID 为 `MSG-CODEX-HOUR18-REWORK-<任务ID>-20261205`。未重复运行已有通过的 Unity 全量测试；本轮反例由源码路径直接证明。其他五项候选 HEAD、清洁状态与上一审核相比未变化。

## 新增 READY

| 任务 | 冻结工作树与来源 | 范围及放行条件 |
| --- | --- | --- |
| GLM-H06-103 v2 | `agent/glm-h06-103-ready-20261205@50a6961`，clean | Game03 的 `StreetTrackedHands`、`ElenaWristAligner`、`SeatedArmSolver` 与定向测试；先复现坐/站、左右镜像及腕错位，再做最小修复。未复现时提交 NO_REPRO，不能虚称修复。原 `integration/fullbody-game03` 有用户未提交改动，禁止修改。 |
| GLM-H06-104 v3 | `agent/glm-h06-104-ready-20261205@50a6961`，clean | `FirstPersonVisibility`、`StreetCrossingFullBodyBinding.ConfigureView`、明确的 prefab/测试路径；只处理身体/相机穿插及渲染器恢复，袖口/布料由既有 H06-120 负责。 |

两项通过 `version-task-spec` 及 `transition-task TODO→READY` 受控操作；工作树独立，同一 GLM 会话仍一次只领取一个主任务。现有 `GLM-H12-022` 与 H12-101/106 的键盘消费路径重合，且依赖分散在未统一的分支；`GLM-H13-020` 的 XRI 包未安装、兼容门未过；这些任务不计入 READY。下一批有效放行主要取决于 `CODEX-H08-112` 接触区域契约、H05-102 修复及五项待审的独立证据，不能通过绕过依赖扩大数量。

## 复核方式

`codex-blackboard.ps1 status`、逐任务 JSON 规格及实际工作树 HEAD/status、`git show` 源码差异、NUnit XML、Python parity verdict、证据目录文件清单。所有 Blackboard 写入通过 `ops/virtual-hand-dev/bin/codex-blackboard.ps1`，无直接状态编辑。
