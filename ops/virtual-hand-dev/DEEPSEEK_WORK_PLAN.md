# DeepSeek 已做成果与完整后续清单

## 执行安排

固定复用 2026-12-01 09:21 的既有 DeepSeek 会话。先续做当前主任务 DS-H08-022，再按黑板领下一项。90 分钟提醒使用原计划，发到同一会话。以原生规则 ID、计划触发时间、黑板版本及 Git 证据识别重复，重复投递不产生重复提交。下一次新目标投递待原定 10:51，当天 12:21 为第二次。

| 阶段 | 任务包 | 验收门 |
| --- | --- | --- |
| 1 双手生产底座 | M1 输入布局和样本身份 | 双侧唯一采样，26 关节身份、重复缓存与跨手/指泄漏有独立测试。 |
| 1 双手生产底座 | M2 时钟、滤波、遮挡和恢复 | 乱序、重复、遮挡与换源分别处理。使用已验收的合成探针及实际 Unity 消费回执。 |
| 1 双手生产底座 | M3 滤波和主动授权 | 观察到有效滤波输出送到控制入口；过期显示不触发接触。 |
| 1 双手生产底座 | M4 骨架和运动学 | 分开核对 FK、驱动输入和固定资产实际 Transform，复用黄金语料和解剖约束。 |
| 1 双手生产底座 | M5 接触资格 | 当前 DS-H08-022。以必要关节掩码、失效只 Cancel 一次、另一手独立为门。 |
| 2 操作与协作 | M6 双手交接、抓握和掌内操作 | 优先 P0 双手事件，随后抓握和掌内。分别核对事件、几何、所有权与失败恢复。 |
| 3 输入与 VR | M7 HID、虚拟触碰、视觉和 VR | 三种真值来源分开统计，已有指标与公共契约继续复用。 |
| 4 科研与康复 | M8 意图、反馈与跨范式 | 先冻分组/泄漏规则与量表来源，再做基线、融合、反馈、剂量与真实数据核对。 |

DeepSeek 交付可运行参考、负对照和可复算数据。GLM 负责 Unity 实际输入、骨架、控制和接触装配。Codex 独立验证并更新依赖。没有新增重叠任务。具身和康复合成结果的边界见原规格。

## 既有研究交付与仍缺的原始证据

这 22 项是开发任务之前的专项研究，单独计数。已接受的论文核验等级沿用原台账。

| 轮次 | DeepSeek 已交付 | 本开发周期接续 |
| --- | --- | --- |
| R1 D01–D08 | 三维姿态、时序预测和失追、EEG、EMG/ECoG/皮层内边界、多模态融合、贡献分解、具身与世界模型、灵巧手迁移。 | 复用该轮方法与依赖条目，见 H04、H07、H14、H15、H16、H18 的测试与数据冻结。 |
| R2 S01–S08 | 解剖运动协同、低维生成、逐指及双手解码、具身、共享控制、闭环反馈、接触与重定向、可证伪实验方案。 | 以 H01/H02/H05/H08 附近的真实接口验证为先。研究领域继续沿用 S 系量化定义。 |
| R3 S09–S14 | 累计 30 篇全文证据达到下限。共享控制数学、解码、手物操作参考与论文路线有交付。S12 具身量表保持 PARTIAL。 | H18-101 沿用 R3 论文库与去重键；H16-101 核实 Peck 2021 题数、计分和问卷完成数；H14-101 保留 emg2pose 全文与 Liao 2014 网格核验限制；H04-101 和 H10 记录资料版本及独立复现实证。 |

- [R1 任务台账](/C:/Users/Ait/Desktop/Neuralife虚拟手专项调研_20261127/TASK_REGISTER.md)
- [R2 任务台账](/C:/Users/Ait/Desktop/Neuralife虚拟手专项调研_R2_20261127/TASK_REGISTER_R2.md)
- [R3 任务台账](/C:/Users/Ait/Desktop/Neuralife虚拟手专项调研_R3_20261127/TASK_REGISTER_R3.md)
- [R3 论文库](/C:/Users/Ait/Desktop/Neuralife虚拟手专项调研_R3_20261127/database/完整论文数据库_R3.csv)

## 全部任务及证据

核对 2026-12-01T10:00:52+08:00 的 51 项任务。11 ACCEPTED，1 IN_PROGRESS，14 READY，24 TODO，1 CANCELLED。

| 任务和原规格 | 任务包 | 状态 | 成果或验收条件 | 证据 / 依赖 |
| --- | --- | --- | --- | --- |
| [DS-H02-002](state/task_specs/DS-H02-002.v1.json) 独立审查 26/27 布局和 BeginMarker | M1 | ACCEPTED | 识别原 GLM 候选中的布局歧义；独立 35/35 定向和 143/143 全量。 | 提交 `af88a452` |
| [DS-H07-001](state/task_specs/DS-H07-001.v1.json) 按时间戳处理滤波、失追及恢复的参考 | M2 | ACCEPTED | 拒绝倒序测量、限制外推时窗、保持来源；独立 72 项通过另 1 跳过。 | 提交 `fae55e9` |
| [DS-H07-021](state/task_specs/DS-H07-021.v1.json) One Euro 参数对照 | M2 | ACCEPTED | 与原始追踪及订正后稳定性参考对照；72/72，固定输出可复现。 | 提交 `4849338` |
| [DS-H07-022](state/task_specs/DS-H07-022.v1.json) 因果滤波的抖动、延迟、误差和失追 Pareto | M3 | ACCEPTED | f364c52 独立 79/79，完整合成结果逐字节复现，待接 Unity 实际滤波消费。 | 提交 `f364c52` |
| [DS-H01-020](state/task_specs/DS-H01-020.v1.json) 解剖约束、骨长、轴、ROM 与来源验证 | M4 | ACCEPTED | 111/111 定向、219/219 全量；记录比例、左右侧和来源不确定性。 | 提交 `4b2b8aed` |
| [DS-H05-001](state/task_specs/DS-H05-001.v1.json) 双手 FK 与关节有效性独立参考 | M4 | ACCEPTED | 固定 26 关节映射、左右手和无效关节语义；独立 108/108。 | 提交 `5d18001` |
| [DS-H05-002](state/task_specs/DS-H05-002.v1.json) 冻结跨语言 golden FK 语料 | M4 | ACCEPTED | 保留 manifest/哈希和坐标定义；独立 170/170。 | 提交 `7463ccd` |
| [DS-H05-022](state/task_specs/DS-H05-022.v1.json) 受约束多指尖 IK | M4 | ACCEPTED | 独立 63/63；证书与实际几何同源，区分停滞和可证明不可达。 | 提交 `40b7b4b` |
| [DS-H08-001](state/task_specs/DS-H08-001.v1.json) 逐指接触独立状态参考 | M5 | ACCEPTED | 验证对象身份、Up/Cancel 终止与取消时钟；101/101 定向、209/209 全量。 | 提交 `ec872883` |
| [DS-H12-001](state/task_specs/DS-H12-001.v1.json) CER/WPM/KSPC、逐指混淆及配对统计 | M7 | ACCEPTED | 可执行定义、拒绝不可比较输入；136/136 定向、244/244 全量。 | 提交 `ac334de9` |
| [DS-H15-001](state/task_specs/DS-H15-001.v1.json) 低维意图与 20 控制量、辅助反事实参考 | M8 | ACCEPTED | 独立 83/83 定向及 191/191 全量；标签明确。 | 提交 `ffde0f01` |
| [DS-H08-022](state/task_specs/DS-H08-022.v1.json) 接触资格、必要关节掩码与事件收口 | M5 | IN_PROGRESS | 当前主任务。以可注入时钟、来源段、失效一次 Cancel 和另一手不受影响为验收。 | 隔离工作树 `ds-h08-022` |
| [DS-H02-021](state/task_specs/DS-H02-021.v1.json) 逐指与双手独立性/耦合参考 | M1 | READY | 用手侧错置、跨手/跨指泄漏和单通道激活的负对照。 | 隔离工作树 `ds-h02-independence` |
| [DS-H18-022](state/task_specs/DS-H18-022.v1.json) 多输入时钟对齐与延时基准 | M2 | READY | 已知偏移、漂移、抖动、丢样及重置的可复算参考；不可比时显式拒绝。 | 隔离工作树 `ds-h18-clock-sync` |
| [DS-H01-151](state/task_specs/DS-H01-151.v1.json) 独立审查真实骨架绑定工件 | M4 | READY | 合成已知答案用左右、反射、坏矩阵和空骨验证；后续核 GLM 实际资源导出。 | 隔离工作树 `ds-h01-151` |
| [DS-H06-021](state/task_specs/DS-H06-021.v1.json) 肩肘腕可达性与连续性参考 | M4 | READY | 复用已验收限位 IK；对比只动手、最小范数和限位感知解，区分连续失败、超限和不可达。 | 隔离工作树 `ds-h06-021` |
| [DS-H09-020](state/task_specs/DS-H09-020.v1.json) 抓握质量：穿透、滑移、掉落及事件身份 | M6 | READY | 用已验收接触参考和实际物体位姿分段，测量可复算并标注无真力。 | 隔离工作树 `ds-h09-grasp-metrics` |
| [DS-H09-152](state/task_specs/DS-H09-152.v1.json) 抓握点集投影支撑边距 | M6 | READY | 旋转/平移不变、退化/共线拒绝和稳定的排序。 | 隔离工作树 `ds-h09-152` |
| [DS-H10-151](state/task_specs/DS-H10-151.v1.json) 掌相对平移/旋转的独立参考 | M6 | READY | 解析实验室导出，离线验证共移、共转、回原点和姿态变异。 | 隔离工作树 `ds-h10-151` |
| [DS-H11-020](state/task_specs/DS-H11-020.v1.json) 双手事件顺序、物体所有权转移 | M6 | READY | 同时/先后与冲突时序、每手身份和掉线恢复，用独立合成真值复核。 | 隔离工作树 `ds-h11-bimanual` |
| [DS-H12-151](state/task_specs/DS-H12-151.v1.json) 键盘几何的独立边界语料 | M7 | READY | 共享几何真值，测 26 键及邻键边界，不以字符注入替代触发证据。 | 隔离工作树 `ds-h12-151` |
| [DS-H13-021](state/task_specs/DS-H13-021.v1.json) XR 近/远距交互评价 | M7 | READY | 独立目标有效宽度、选择吞吐量、延时、错误与无障碍条件。 | 隔离工作树 `ds-h13-xr-eval` |
| [DS-H14-020](state/task_specs/DS-H14-020.v1.json) MI/ME/MA/AO 合成解码与 20 控制映射 | M8 | READY | 实现模型训练与拒绝；基线对照用 H14-021 的分组规则，避免重复实现跨组审计。 | 隔离工作树 `ds-h14-bci-emg` |
| [DS-H14-021](state/task_specs/DS-H14-021.v1.json) 跨被试/会话切分、评价指标、泄漏审计 | M8 | READY | 定义 split 和评价契约、置换控制；H14-020 的训练实现消费该契约。 | 隔离工作树 `ds-h14-decoder-baseline` |
| [DS-H16-020](state/task_specs/DS-H16-020.v1.json) 具身感、代理感和时序一致性 | M8 | READY | 合成实验测反馈延时、预测错误与条件效应；问卷和临床效度另列。 | 隔离工作树 `ds-h16-embodiment` |
| [DS-H17-020](state/task_specs/DS-H17-020.v1.json) 康复范式与 H01–H18 映射 | M8 | READY | 验证玩法、动作、剂量、难度和真值的结构化覆盖。 | 隔离工作树 `ds-h17-paradigms` |
| [DS-H02-022](state/task_specs/DS-H02-022.v1.json) 掌部坐标内的逐指独立基准 | M1 | TODO | 用同一动作隔开自然协同与控制串扰；依赖独立性参考。 | 待 DS-H02-021 |
| [DS-H03-020](state/task_specs/DS-H03-020.v1.json) XR Hands 26、MediaPipe 21 和 Ultraleap 布局对照 | M1 | TODO | 用同一接口隔离缺失关节、坐标系和版本；等 Codex 来源契约。 | 待 CODEX-H18-021 |
| [DS-H04-020](state/task_specs/DS-H04-020.v1.json) 3D 重建的许可安全基准 | M2 | TODO | 先核准来源、方法和合法数据路径；保留分许可条件，按覆盖和误差比较。 | 待 CODEX-H18-020、CODEX-H18-021 |
| [DS-H04-021](state/task_specs/DS-H04-021.v1.json) 遮挡下的时序重建参考 | M2 | TODO | 按关节/手指/整手掩蔽加入真值，按时窗、遮挡强度和恢复性能统计。 | 待 DS-H04-020 |
| [DS-H04-101](state/task_specs/DS-H04-101.v1.json) 真实双手逐指和手物资料转换 | M2 | TODO | 等资源与重建基准闭合；逐数据集冻结许可证、工件、版本与采样字段。 | 待 CODEX-H18-020、DS-H04-020，待来源/工件/验收门冻结 |
| [DS-H07-101](state/task_specs/DS-H07-101.v1.json) Kalman 跨采样率对照 | M2 | TODO | 前置基准已验收；冻结与 DS-H07-022 共用的因果语料、采样率和拒绝条件，避免复刻现有方法。 | 显式依赖已满足，待来源/工件/验收门冻结 |
| [DS-H18-023](state/task_specs/DS-H18-023.v1.json) 跨流故障注入与证据回放 | M3 | TODO | 统一帧、接触、意图和日志；乱序、丢帧、换源、回卷可证伪。 | 待 DS-H18-022、DS-H08-022、CODEX-H18-023 |
| [DS-H18-102](state/task_specs/DS-H18-102.v1.json) 人体手到灵巧手仿真重定向 | M4 | TODO | 执行前冻结资产许可、仿真后端/版本和坐标/接触输出，保持纯仿真。 | 待 CODEX-H18-020，待来源/工件/验收门冻结 |
| [DS-H09-021](state/task_specs/DS-H09-021.v1.json) 捏、握等抓握分类及无力学推断几何代理 | M6 | TODO | 复用抓握度量、DS-H09-152 投影及退化拒绝。 | 待 DS-H09-020 |
| [DS-H10-020](state/task_specs/DS-H10-020.v1.json) 掌内动作阶段标签和指标 | M6 | TODO | 复用抓握事件及 DS-H10-151 几何参考，区分旋转、平移、换指、重抓及掉落。 | 待 DS-H09-020 |
| [DS-H10-021](state/task_specs/DS-H10-021.v1.json) 接触模式图与掌内动作规划 | M6 | TODO | 以切换、换指、重抓、失败恢复验证连续可执行路径。 | 待 DS-H10-020、DS-H09-021 |
| [DS-H11-021](state/task_specs/DS-H11-021.v1.json) 双手同步、领先滞后和角色转移 | M6 | TODO | 复用双手事件流与时钟映射，独立对照动作相位。 | 待 DS-H11-020、DS-H18-022 |
| [DS-H12-021](state/task_specs/DS-H12-021.v1.json) HID、虚拟接触、视觉预测三路回放 | M7 | TODO | 每路真值、误触漏触、来源与操作者参与分别记录。 | 待 DS-H08-022、DS-H11-020 |
| [DS-H12-101](state/task_specs/DS-H12-101.v1.json) 悬空按键候选检测 | M7 | TODO | 依赖接触资格，速度/方向/深度阈值、邻键混淆和个人校准测试。 | 待 DS-H08-022，待来源/工件/验收门冻结 |
| [DS-H13-022](state/task_specs/DS-H13-022.v1.json) 直接触碰、射线、停留、捏合模式仲裁 | M7 | TODO | 核验模式并存、切换回收和路径不重复消费。 | 待 DS-H13-021 |
| [DS-H14-022](state/task_specs/DS-H14-022.v1.json) EEG/EMG 特征与线性基准 | M8 | TODO | 先固化数据分组，再做校准、拒绝、标签置换和离线评价。 | 待 DS-H14-021 |
| [DS-H14-023](state/task_specs/DS-H14-023.v1.json) 多模态早期、后期和置信度融合 | M8 | TODO | 异步输入、缺模态、延迟和分组数据划分用独立负对照。 | 待 DS-H14-022、DS-H18-022 |
| [DS-H14-101](state/task_specs/DS-H14-101.v1.json) 现有真实 EEG/EMG 复跑 | M8 | TODO | 冻结数据授权、分组、时间切分与缺失策略，保存置换和置信区间。 | 待 DS-H14-022，待来源/工件/验收门冻结 |
| [DS-H15-022](state/task_specs/DS-H15-022.v1.json) 动态控制权、按需辅助和反事实 | M8 | TODO | 按接触资格门保存患者贡献与辅助命令来源，合成对照分开评分。 | 待 DS-H08-022 |
| [DS-H15-023](state/task_specs/DS-H15-023.v1.json) PCA/NMF/时序潜变量与运动学限制 | M8 | TODO | 共享固定分组和约束，分别报告分位误差与超限。 | 待 DS-H02-022 |
| [DS-H16-021](state/task_specs/DS-H16-021.v1.json) 视觉、触觉、本体感觉等反馈事件参考 | M8 | TODO | 设计可重复延时、不同步和预测误差条件；人体/FES 另行授权。 | 待 DS-H16-020、DS-H18-022 |
| [DS-H16-101](state/task_specs/DS-H16-101.v1.json) 具身问卷与中文量表证据补齐 | M8 | TODO | 先完成协议指标；核验版本、译本来源、适用维度与访问权限。 | 待 DS-H16-020，待来源/工件/验收门冻结 |
| [DS-H17-021](state/task_specs/DS-H17-021.v1.json) 跨范式剂量和有界难度适应 | M8 | TODO | 基于任务表现与能力指标回放，验证异常时的暂停和降级。 | 待 DS-H17-020、DS-H09-020 |
| [DS-H18-101](state/task_specs/DS-H18-101.v1.json) 30 张全文证据卡和数据库回填 | M8 | TODO | 冻结与既有研究数据库的去重键、合法全文入口和缺全文标记，不重复综述。 | 显式依赖已满足，待来源/工件/验收门冻结 |
| [DS-H07-020](state/task_specs/DS-H07-020.v1.json) 旧 One Euro 任务 | M2 | CANCELLED | 由 DS-H07-021 替代，沿用旧履历。 | DS-H07-021 替代并已验收 |

## 工作区和权限处理

- 按不可变规格的工作树、分支及提交工作。其他分支必要时按验收提交只读引用，集成由已登记任务负责。
- 记录沙箱拒绝、文件访问、Git 索引锁、黑板锁与版本冲突的具体区别。保留现有差异和未跟踪清单。发现其他会话已有同一任务的实现或提交时，核对状态后续跑该成果，不重做或回退。
- 24 个 TODO 中，源码冻结项还需核对确切工件、来源和许可。CODEX-H18-020/021 等前置验收仍需完成。原依赖和历史状态保留。缺少的 READY 工作树已逐项创建并验证。

[实时共享队列](CURRENT_READY_QUEUE.md) · [Chrome 裁决](evidence/automation/deepseek-continuity-chrome-20261201.md) · [九个工作树的基线与路径](evidence/automation/deepseek-ready-worktrees-20261201.csv) · [滤波基准复核](evidence/reviews/DS-H07-022-codex-20261201-0957.md)

## 2026-12-03 新增独立算法子任务

- `DS-H08-110`：基于合成点/法线/Region语料，独立实现抓握对向评分和Press/Push/Slide事件参考；为GLM-H08/H09提供逐项可复算输入输出。仅Python研究代码，不修改Unity production；当前TODO，正式周期SAFE_STOP，不启动模型。
