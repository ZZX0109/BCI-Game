# Neuralife 高自由度虚拟手协作系统当前规范

规范版本：`S0.4.0`  
生效日期：2026-11-30  
当前机制阶段：`CYCLE-01_RUNNING`  
人工隔离开发：`AUTHORIZED`  
正式 72 小时周期：`RUNNING`（2026-11-30 10:51:17 至 2026-12-03 10:51:17，Asia/Shanghai；到期不自动续期）  

## 1. 唯一有效目标

建立可持续演进的 Neuralife 高自由度虚拟人体手部感知、运动重建与通用交互底座，同时支持十指输入、精细抓握、手内操作、双手协作、VR/MR、康复训练、EEG/EMG 控制以及未来机器人接口。所有应用复用统一的关节、运动、接触、意图与证据数据层；不得用任务专用动画、镜像、键序列或脚本冒充通用能力。

26 键输入只是首周期的高精度验收工装，用于检验手指身份、接触状态、双手并发、失追恢复和连续事件链，不是项目终点或架构边界。

## 2. 当前授权范围

用户已明确授权本专项进入人工隔离开发准备与执行。当前允许：

- 创建位于主仓外的独立 worktree 与任务分支；
- 按通过 schema 校验的任务规格修改其明确列出的源码/测试/证据路径；
- 运行只读检查、Unity EditMode、算法单元测试和临时目录实验；
- 在任务分支创建可审查的本地 commit；
- 使用已核验精确路由的 ZCode GLM 与 DeepSeek Harness 人工派发任务。

首个 72 小时周期现已获用户明确授权。当前执行拓扑为：ZCode 原生 60 分钟自动化负责 GLM，DeepSeek Harness 原生 90 分钟自动化负责 DeepSeek，Codex App heartbeat 负责 60 分钟监督和 120 分钟完整审查/Chrome 交换；Windows 外部调度器仅负责持久心跳、截止、预算和执行台账，不冒充模型执行器。

当前仍不允许：

- 启动第二个并行周期、重复计时器、自动续期或任何正成本调用；
- 修改 dirty 主工作树、升级 Unity、安装依赖；
- push、merge、覆盖未提交文件、删除正式源码；
- 开展人体/临床实验或宣称未实测能力；
- 将不可用模型替换为其他供应商后继续冒充原角色。

## 3. 机制阶段与冻结的工程阶段

### M0：机制初始化（人工开发门已通过）

控制面测试 37/37 通过，严格角色令牌已配置，GLM 与 DeepSeek 精确路由及隔离 worktree 已通过真实任务验收。`GLM-H01-001@4bd39bc` 与 `DS-H05-001@5d18001` 均为 `ACCEPTED`。因此人工隔离开发可继续；Codex 路由、自动生产 handler、预算门等尚未闭合的项目只阻止自动周期，不再错误阻止人工任务。

### CYCLE-01：首个 72 小时连续周期（运行中）

这是时间盒，不是新的 P 阶段。周期已于 2026-11-30 10:51:17 启动。其任务必须映射到下列既有 P0–P7，并遵守依赖。首周期目标为标准化双手数据链、独立关节/逐指/手腕控制、骨骼与腕臂连接修复、逐指 Contact/Down/Held/Up、实际事件驱动 A–Z 与连续文本、VR 空间键盘或裸手链路，以及无回归证据。到期停止新派发并安全收尾，不自动续期。

### P0–P7：既有工程阶段（不得重定义）

- P0：版本、设备与真机基线；冻结 Unity/SDK/provider/设备并报告字段、延迟、抖动、失追与帧率。
- P1：统一数据契约与确定性回放；冻结 schema、来源标签、双时间戳和 checksum。
- P2：双手骨架、蒙皮、腕臂、重定向与显示；验证骨长、ROM、腕对齐、左右手身份与第一人称遮挡。
- P3：接触、抓握与物理交互；验证状态机、穿透、逐指接触混淆、掉落与滑移。
- P4：实体键盘/HID 真值；验证单键、组合键、连续文本真值和逐指映射。
- P5：虚拟键盘与纯视觉输入；必须以 P4 为标定基线，验证 CER/WPM/KSPC/延迟与接触门禁。
- P6：11 个功能入口/14 个物理工程入口的全范式适配与共享控制；验证逐入口契约、回放、authority 和反馈剂量。
- P7：纯视觉、BCI/EMG、机器人与产品化拓展；要求优于冻结基线且许可与外部验证闭合。

R0–R4 研究阶段与 P0–P7 并行，但不能代替工程门禁。阶段编号不能替代 H01–H18 的独立 L0–L6 成熟度。

## 4. 数据真实性契约

所有数据记录必须分开标注：

- `RAW_SENSOR`：原始传感器量；
- `DEVICE_ESTIMATE`：设备姿态估计；
- `FILTERED`：滤波结果；
- `MODEL_PREDICTION`：模型预测；
- `MIRRORED`：镜像生成；
- `PRESET`：预设动画；
- `KINEMATIC_INFERENCE`：运动学推断；
- `ASSISTANCE_COMMAND`：辅助控制；
- `FINAL_OUTPUT`：仲裁后的最终输出。

每条手部样本至少含：会话/参与者匿名 ID、左右手、关节 ID、父关节、局部或世界坐标系、位置单位、旋转表示、单调时间戳、来源、置信度、跟踪状态、用户主动性、辅助等级、许可/隐私标签。接触事件另含对象 ID、接触点/法向、Contact/Down/Held/Up/Cancel、真值等级与触发来源。

不可混淆的边界：追踪关节数量不等于独立自由度；镜像不等于真实双手；HID 键码不证明实际手指；Unity 碰撞不证明真实力/握力；EEG 预测不等于真实关节运动；游戏/量表分数不等于临床疗效。

### 4.1 H18 公共双手帧 v1（已冻结）

`CODEX-H18-001@5b2b105` 已冻结 `neuralife.virtual-hand.joint-frame/1.0.0`。权威 schema、语义 validator、fixtures、adapter 和算法说明位于该提交的 `contracts/virtual_hand/`、`tools/virtual_hand/` 与 `tests/virtual_hand/`；本节仅列下游不得擅改的门：

- 公共 payload 为官方 XR Hands 1.4.3 的 26 个真实关节、ID `1..26`、索引 `id-1`；0 与 27 永不序列化。旧 enum-indexed 27 槽表必须走显式 26↔27 adapter。
- 两手共享 canonical origin、右手固定轴 `+X right/+Y up/+Z backward`；关节位置/旋转为该原点下绝对 pose，位置米、四元数 `xyzw`。
- measurement、active_user、assistance、final 四通道独立；每个关节独立记录 `has_pose`、`valid`、`measured`、confidence 与 provenance，`NO_POSE` 不得冒充设备观测。
- canonical clock/timestamp 与 source clock/timestamp 分栏；同 session 内 layout、坐标、clock/origin、source 和 source-to-canonical transform 不得静默切换。
- source convention basis `C` 允许 `det ±1`，source-origin proper pose 为 `Q,t`：`p_c=R_Q(Cp_s)+t`，`R_c=R_Q(CR_sC^-1)`。
- checksum 使用 Neuralife Semantic Canonical Encoding v1；所有 number 有限且 `abs<=2^53-1`，以 typed binary64 字节编码并有跨语言 golden vectors；checksum mismatch 必须拒绝。

该冻结只验收 Python 公共契约，不代表 Unity 已接入。`GLM-H18-012` 必须消费上述字段和 golden vectors，实现 C# immutable copy、validator、26↔27 bridge 与保守 provenance 映射；不得由 `IsValid` 猜测 measured，也不得把缺失 pose 伪造为零姿态。

## 5. 首周期非键盘专用门禁

键盘必须只是通用接触事件的消费者。底层禁止出现字母专用姿势、固定键序列、文本回放或按键脚本。A–Z 验收后必须用至少一个非键盘对象完成相同的手指身份、接触状态与失追恢复验证，才能证明数据层具有最低泛化性。

## 6. 角色与预期路由

| 角色 | 预期 provider/model | 主要职责 | 最终验收权 |
|---|---|---|---|
| Codex | `sol5.6` / medium | 规格冻结、派发、集成、修复、证据检查、验收 | 有 |
| ZCode/GLM | `new-provider/glm-5.3-flash` / max | Unity、Qt、VR、模型、骨骼、交互和实时工程 | 无 |
| DeepSeek Harness | `tencent-tokenhub/deepseek-v4.1-flash` | 算法、数据、实验、科学复核与工程一致性审查 | 无 |
HY4、Luna 或其他未指定模型不参与本专项。Chrome GPT 仅作为每 120 分钟一次的外部技术顾问，不拥有代码或 Blackboard 写权限；每次必须记录界面可见模型/思考档、真实发送、真实回复和 Codex 采纳/拒绝理由，没有回执时标记阻塞，不得冒充。GLM 与 DeepSeek 的表中路由已经过真实会话核验；每个新任务仍须记录实际 provider/model、时间、会话证据和结果，不匹配时进入 `BLOCKED`。

## 7. 状态与验收原则

任务主链：`TODO -> IN_PROGRESS -> REVIEW_PENDING -> ACCEPTED`。旁路：`BLOCKED`、`REWORK`、`FAILED`、`CANCELLED`、`PAUSED`。只有 Codex 能写 `ACCEPTED`。问题链：`OPEN -> ACKNOWLEDGED -> RESOLVED -> VERIFIED`。

任何任务在缺少具体交付、实现步骤、测试和可量化验收时不得进入 `IN_PROGRESS`。研究证据、模拟、离线、真机和临床验证必须分别标注，不能互相继承 PASS。

允许执行模型继续使用既有会话，也允许执行器按需新建会话。会话新旧不是任务验收条件；验收只要求实际 provider/model、任务范围、提交、测试和证据可核验。不得仅因复用旧会话把技术成果判为 REWORK、BLOCKED 或不合格。

## 8. 变更控制

本文件由 Codex 单写。规格变化提升版本并在 Blackboard 记录原因、影响任务、迁移和回退。用户的新明确指令优先；历史报告、网页建议和模型输出均不能自行扩大授权。

