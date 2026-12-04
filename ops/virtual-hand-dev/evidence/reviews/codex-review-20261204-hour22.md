# 2026-12-04 22 时审核｜虚拟手全部待审清单

## 基线与范围

- 22:14 +08 开始。Blackboard v2483，247 项，153 ACCEPTED、9 REVIEW_PENDING、6 READY、1 IN_PROGRESS、10 BLOCKED，正式调度 `SAFE_STOP`。BCI-Game 远端 `codex/virtual-hand` 为 `fef8a0538845d11000488106039d4f0560c3fcf0`。逐项按当前任务规格、隔离 worktree 的 HEAD、源码和测试收据审核；本轮未启动外部模型。下列是本轮起始的**全部 9 项**，包括因 Codex 作者不能自审而保留的三项。

| ID | 本轮核查与结论 |
| --- | --- |
| `GLM-H05-101` | `ceffb99`，工作区 clean；EditMode 9/9、PlayMode 5/5 XML 存在。新增黄金常量，但 PlayMode 仍由测试自身 `indexBone.localRotation = rt.LocalRotation(indexId)` 写入，并把 index 值手动写入 middle 作为负例；没有让真实生产骨骼映射/Driver 执行错误映射。实际生产映射错绑仍可能被此测试漏检。**REWORK**：将负例注入实际映射消费路径，并证明左右手各自资产路径/骨骼映射的独立检查；不能仅测试手工 Transform 写入。 |
| `GLM-H06-111` | `681bc06`，工作区 clean，改动仅 mapper、测试及证据；EditMode `AnatomicalWristMotionMapperTests` 13/13、退出码 0。独立源码审查确认 residual 在中立位去除后的同一参考系比较，零/显著非单位 quaternion 会被拒绝；非恒等中立位用例覆盖。无发现的禁改文件。**ACCEPTED（软件参考数学门）**；这不等于真实人体腕部或设备验收，也不声明已接入统一 Demo。 |
| `GLM-H08-101` | `898cd84`，工作区 clean，测试 1/1。独立打开左掌、背、拇指和右掌 PNG：大面积亮绿色片面遮挡手部，可见棕色手部局部；无法视觉辨认 Tip/Pad/Side/Palm 各区域。更严重的是提交**删除** `left/right-overlay-receipt.json`，而测试代码声称写入并以 `views` map 记录 SHA；现有提交不存在该侧车收据。源码 `viewReceipts` 在最后一项后仍加逗号，若写出会产生无效 JSON。`>500` 非背景像素只证明有渲染内容，不能证明区域叠加正确。**REWORK**：修复 mesh/镜头配准与遮挡，使左右手三区域可见；提交可解析 JSON 收据并逐图校验 SHA/颜色区域；保留真实资产。 |
| `GLM-H10-110` | `713c497`，工作区 clean，EditMode 14/14；五类 profile 的基本配置测试存在。新 `TryObservedGripForce`/`TryObservedSlipProxy` 仅由测试调用，生产没有把 `PhysicalGraspExecutor` 的观测量接入。前者接受调用方任意牛顿值并按配置上限归一，后者接受任意米数；不能凭函数名称宣布已复用现有物理执行数据。模拟指标对 force/torque/slip 配置不变的反例已如实揭示。**REWORK**：明确与现有执行记录的消费接口及来源/时间/单位，无法观测实际力则返回 `UNAVAILABLE`；现有 `SlipM` 是约束目标位置误差代理，不能标成真实皮肤滑移。 |
| `GLM-H12-106` | `5e1403f`，工作区 clean，EditMode 31/31。Shift+L/Backspace 的新增用例通过，但 `FingertipFrameIngress.TickFunctionKeys()` 仅调用 `functionKeys.Tick(nowSeconds)`，不更新新增 `finalText`；长按 Space/Backspace 的自动重复会改变功能键 ledger 而公开 `Text` 不变。`finalText` 是第三份手工维护缓冲区，并非事件唯一消费状态。**REWORK**：加入真实函数键长按重复的公开文本反例；让 Down、repeat、Backspace、Space 在单一最终事件归并点更新，保留已验收底层来源记录。 |
| `DS-H04-020` | 历史 owner DeepSeek、executor Luna；原待审提交 `2e2e659` 后已有 `be092c9` 等 Codex 作者后续提交，工作区 clean。检查提交链与规格，当前无非作者的独立审核回执。**保留 REVIEW_PENDING**，责任：独立 Luna/指定非作者审查者；解除条件：固定新 HEAD、核对单位拒绝、49/49 与 24/24 证据并复验。Codex 不自验。 |
| `DS-H07-101` | 历史 owner DeepSeek、executor Luna；原 `f8d60bb` 后已有 `bfca5d0` 等 Codex 作者提交，工作区 clean。**保留 REVIEW_PENDING**，责任：独立非作者；解除条件：冻结新 HEAD，反例验证 off-grid 缺口边界、时间戳对齐、路由归因及原始指标。Codex 不自验。 |
| `DS-H18-101` | 历史 owner DeepSeek、executor Luna；原 `865f1c3` 后已有 `f4e26cb` 等 Codex 作者研究/证据提交，工作区 clean。**保留 REVIEW_PENDING**，责任：独立非作者；解除条件：冻结新 HEAD，抽检新增论文卡原文位置、ID 对账、OPEN 分区及 64/64 结果。Codex 不自验。 |
| `EXT-R19-STAGE2-INHAND` | `d4b1692`，隔离工作区仍有 87 个未提交文件（物理轨迹等），不能冻结重现实验输入或最终 SHA；规格要求一物体一步一次提交、20 revisions 限幅、两物体、交接/重抓失效及 EditMode/PlayMode/14 场景。**保留 REVIEW_PENDING**，责任：独立集成审查；解除条件：作者先清理或明确封存 87 项，冻结源码+轨迹 SHA，独立复跑全套专项目标。不得用旧提交代替当前工作区。 |

## 队列与调度

- READY 6：Luna executor 的 `DS-H02-110`、`DS-H06-110`、`DS-H09-110`、`DS-H11-110`、`DS-H16-101`，GLM 的 `GLM-H15-102`。READY 是规划状态，未发现本轮 Luna 的真实领取或运行证据。DS 历史 owner 不代表当前仍交给 DeepSeek。GLM-H01-103 已 IN_PROGRESS，避免为同一会话再领公共文件。
- 本轮重大交付尚未解除 H08/H10/H12 等下游依赖，不以凑数量新增 READY。要先解决真实演示链路、测试与集成门。正式调度 SAFE_STOP，运行授权已截止，不调用模型或延长周期。
- 本轮 GLM 五项有清晰源码结论：H06-111 ACCEPTED，其余四项 REWORK；Codex 作者三项和 Stage2 各有明确独立审查门。未把文档/报告更新误作实际功能集成。

## 收尾复核｜22:18 +08:00

- 全部 9 项逐项结论已写在上表。经 `codex-blackboard.ps1` 受控转换及 GLM 交互区 5 条反馈后，Blackboard v2493 投影一致：154 ACCEPTED、4 REWORK、4 REVIEW_PENDING、6 READY。此轮起始待审 9、新增 0、验收 1、返工 4、阻塞转换 0、仍待审 4；留下的四项均已列出证据、责任人和解除条件。
- Luna 接替分层：已迁移 executor_role 的 DS 项中 5 READY、3 PAUSED、3 REVIEW_PENDING、1 TODO；实际 Luna 模型领取/运行 0，本轮未验证底层精确路由，不能把 READY 误报成已执行。历史 owner 仍为 DeepSeek。
- 当前远端 SHA 待本轮受控提交后再次以 `ls-remote` 核对；不推统一 Unity 或其他脏工作区。
