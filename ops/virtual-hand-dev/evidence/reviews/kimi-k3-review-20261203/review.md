# kimi-k3 独立验收审查（第二轮，代 Codex）— 2026-12-03 08:20–08:50 +08

- 审查人：kimi-k3，受用户明确委托代行 Codex 审核职责（第一轮于 2026-12-02 完成 12 项裁决，12 项现均已 ACCEPTED）。
- 范围：当前 REVIEW_PENDING 5 项（GLM×3、DeepSeek×2）。
- 方法：快照考古提取每任务最近打回原文（v1903/v1906/v1910/v1916）→ 三路独立静态审查（逐行 diff + 反例走查 + 回执对拍，备忘录见本目录）→ 独立重跑：Unity 2022.3.62f3c1 batchmode EditMode（MediaPipeJointSourceTests 24/24、UltraleapJointSourceTests 19/19、GLMH08022Tests 43/43，全 EXIT=0）+ Python unittest（DS-H04-020 39 tests OK、DS-H12-101 58 tests OK，均 exit 0，命令与日志见 commands.txt）。提交方测试计数全部如实。
- 正式周期 2026-11-30T10:51:17 至 2026-12-03T10:51:17+08，本轮裁决在截止前完成。

## 裁决：5 项全部 REWORK（附逐条依据与修复路径）

### GLM-H03-021 v13 @c96ef5b → REWORK + 仲裁裁决
- v1910 五点中三点 VERIFIED：变换后溢出 finite 门（MediaPipeJointSource.cs:289-296）、双侧时钟水门（:473-478）、空身份构造拒绝（:145-150）。
- ④ SyntheticEcho 标签半闭环：IdentityProvenance 全管线从不被读取，rich 路径传 null 照样服务；R4_CompatPath 测试的 captured 变量声明未用，无断言验证标签。
- ⑤ 核心要求未实现：AttachProvenance 仍是逐字被拒的原代码（:493-497 返回原数组、仅写 clone 到可变属性 LastProvenance）；:463-465 新增"mask rides ON the consumed frame contract"虚假注释（v1910 明令禁止的那类声称）。
- **仲裁（答 MSG-GLM-H03-021-BOUNDARY）：前提驳回**。规格 targets.files 为 PLANNED 任务自有文件，无禁止新增类型的冻结清单；GLM 本就在许可文件内新增了 4 个类型（MappedLandmarks 等）；v1910 要求的是"新增类型化不可变 provider-frame 读取面 + ITrackedJointSource 降级为显式有损兼容视图"，零共享缝改动即可达成（git diff 证实缝文件本未被触碰）。裁决：选项 (a) 无必要，选项 (b) 与打回原文直接冲突。要求：在 MediaPipeJointSource.cs 内新增 MediaPipeProviderFrame（Samples + 26 provenance 槽 + observed side/confidence/id/time 同源同行，构造防御拷贝、调用方不可变）与 TryGetProviderFrame；TryGetJoints 委托之并在注释声明有损；删除虚假注释。
- 新缺陷：F4 状态在时钟水门前已发布（被拒帧仍写 LastProvenance/LastHandedness 且 out samples 非空）；F5 拒绝路径 Remove(side) 抹整侧账本 → 陈旧重放 t=3 在已接受 t=5 后被放行；F6 `_timestamp!=0` 哨兵泄漏（clock 0→-1 发布后退）。

### GLM-H03-022 v13 @9c73bdf → REWORK
- 映射表 VERIFIED：leapOrderToJointId（UltraleapJointSource.cs:219-229）与官方枚举（HandJointRetargeter.cs:30-61）逐行全对（thumb 4/5/6、index 8..11、middle 13..16、ring 18..21、little 23..26；缺失槽恰 {3,7,12,17,22}）；全表测试 21 产出 + 5 缺失具名断言 + validCount==21。r3/r1 修复（post-transform finite、mm-to-m、FrameId/同侧水门、生命周期、空身份）俱在。
- FAILED：v1903 另一条硬要求未做——全局 Timestamp 跨双侧单调。水门仍是逐侧 `_hasFrameId[idx] && now < _lastGrantedTime[idx]`（:342-346），原反例逐步可复现：Left@clock=50 接受 → 首个 Right@clock=1 短路水门 → Timestamp 50→1 回退发布。无跨侧测试，亦无批准的逐侧契约记录。
- 次要：false 返回时 out samples 非空（:321 早于时钟门）；Stop 不重置 _timestamp；波段内 source 次序仅拇指 Tip 有位置钉住（建议补逐槽位置断言）。

### GLM-H08-022 v40 @f512a6b → REWORK（生产修复真实，测试与回执失真）
- v1906 两点生产侧 VERIFIED：每手 _consumedSwitchTimes 账本边沿触发消费一次（VirtualHandHost.cs:323-344），第二拍粘滞帧落新鲜度闸不重推不涨序号；采样循环 min 三长度限界（:284-285）。R8 抽查：双侧账本/序号分离未回退、provenance 不重标、镜像/provenance/非有限闸在位。
- 但两个 R12 回归测试均为幻象：R12_StickySwitchReason 唯一预言机是 Snapshot[0].Timestamp==1.0——在被打回的 r11 代码上走查三条断言照样全绿（判别预言机应为 FrameSequence 不变）；R12_ShortValidityArray 从未构造短 validity 数组（数据必经 BuildFrame 恒造 26/26）。回执 review_points_addressed 却记为修复覆盖证明——失真。
- 次要：账本仅以时间戳为键（A@100→B@1.0 消费→B@2.0→合法 C@1.0 切换帧被拒，C 段锁至 t>2.0；HashSet 会话内只增）；注入 logger 重绑丢失（FrameContactHostConsumer.cs:101-103 传 _ownedLogger）且无注入存活测试；_lastPushedSequence[] 只写不读（信息）。
- 修复：测试加 FrameSequence 不变断言、真实注入短 validity 数组（反射或 internal 接缝）、更正回执；账本改 (sourceIdentity,timestamp) 复合键或按段清理；保留生产侧 r12 修复不动。

### DS-H04-020 v4 @f357f14 → REWORK（首审；许可门/对齐/引用/确定性扎实）
- VERIFIED：Horn 4×4 N 矩阵 + Jacobi 最大特征值 + 四元数→旋转矩阵正确；许可门先于评估、无默认放行、4 件受限资产全拒且理由在案；引用三处一致 locally_verified=false；JSON sha256 前缀一致；16 用例全 matched；确定性 digest；diff 仅 4 文本文件无下载痕迹；独立重跑 39 tests OK。
- F1（中）MPJPE 名不副实：_mpjpe（:373-379）算 RMSE（sqrt(Σ‖err‖²/N)）而非逐关节欧氏距离均值；JSON 自证（P03 单关节 10.3923mm，observed 2.2678=10.3923/√21，标准 MPJPE=0.4949），且金标界 root_mpjpe_min=1.0 在标准定义下会失败——金标按错误定义校准；root/PA/temporal 三指标同犯，基准数字与已发表文献不可比。
- F2（中）"已声明尺度失配被换算"无实现：scale_mismatch_declared 只跳过拒绝（:410-416），无任何预测侧换算；同名测试两侧单位都设 metres，构不成 mismatch。
- F3（轻-中）：预测缺 wrist 时 :461 抛未捕获 KeyError（逃出类型化拒绝契约）；预测侧缺关节静默缩小分母；truth 侧未知关节静默忽略；预测时间戳不校验。
- F4-F6：报告骨骼数 4+3×4=19≠20；资产 id freihat_dataset 拼写；UNIT/MALFORMED/EMPTY 三拒绝无专项测试。
- 修复：按领域标准定义改三指标并重校准金标界（或改名 RMSE 并声明不可与文献 MPJPE 比）；实现预测侧声明尺度换算并补真 mismatch 测试；预测缺 wrist 纳入类型化拒绝；补三项拒绝专项测试；更正骨骼计数与资产 id。

### DS-H12-101 v13 @bb63426+562a155 → REWORK（差一行）
- 三点原反例全部转为解析期 INVALID_THRESHOLD_DECLARATION 类型化拒绝（命名 trial+字段），合法对照仍 true_positive=1；ghost/duplicate 已正确标注结构不变量（independently_measured=False + 说明 note）；历史修复无回退；58 tests 独立重跑 OK；两提交只动任务文件。
- G1（中）depth_m=0 仍被接受：R3 明示 "finite and positive"，实现写的是 `< 0.0`；而 :378 `deep_enough = z <= -depth_m` 在 0 时退化为"触面即深"——正是本轮要消灭的 always-deep 静默退化。应 `<= 0.0`。
- G2（轻）新拒绝码未入 ALL_REFUSALS 注册表（:74-77），refusal_codes 不对外宣告。
- G3（轻）R3 点名的 zero（velocity_min=0 合法边界）与 extreme-finite 用例未补测试。
- 裁量项：velocity_min==velocity_max 被拒（空能带）偏离消息版 `>=` 字面——方向更安全但请对齐消息语义（点能带合法）或在报告中显式记录偏差理由。
- 其自报诚实门修复：仓库侧前提（不变量标签存在且有测试钉住）属实，予以记录。

## 备注
- 全部 5 项提交方测试计数经独立重跑逐项复现，无虚报；REWORK 理由均为语义/覆盖/契约层缺陷。
- 建议 Codex 在下一轮 READY 放行时关注：H03-021/H03-022 双侧时钟同族问题可合并为一条明确的跨侧契约；H08-022 的幻象测试模式（预言机不判别被打回代码）值得加入审查清单。

## 追加：DS-H12-102 v7 @2af3a32 → BLOCKED（外部门禁，非 DS 缺陷）
- 审查期间新到送审。独立复核其全部可核验声称：钉住提交 6e06a088 确为 glm-h12-102 分支 HEAD 祖先（merge-base exit 0）；TenFingerInputArbiter.cs 34378 字节、KeyboardContactIngress.cs 10005 字节与声称逐字节一致；evidence/GLM-H12-102-targeted-r12.xml 确在仓内；trace_search.locations_checked 七处检索位置可重审。
- DS 已诚实纠正上轮"Unity 提交/类型缺席"的错误结论（此前错搜 BCI-Game 研究仓），并明确不声称核心验收——纪律合规，予以记录。
- 阻断实质：Unity H12 生产类型（TenFingerInputArbiter/KeyboardContactIngress）无任何 trace/export/JSON 序列发射能力（全文件检索零命中），仓内无逐事件序列制品；规格要求的"≥6 条相同 Unity/Python 受控输入逐事件比较"在当前无输入可消费，属 Unity 侧外部门禁，非 DS 代码缺陷。
- 解封条件：一个具名 Unity 侧交付（建议 Codex 登记 GLM 任务）——从 TenFingerInputArbiter/KeyboardContactIngress 导出冻结逐事件序列 trace（raw contact / software-admitted events / emitted text / HID 分轨，JSON/TSV，含 fixture 哈希，覆盖规格六场景族），DS 随后只读消费并闭合 parity。建议 DS 在 results JSON 附上所需 trace schema，使解封任务可直接执行。

## READY 放行批次（用户指示，08:42）
- 放行前队列真空：READY=0、IN_PROGRESS=0。按协议前置逐一对活板核验：56 个 TODO 中 16 个全部显式任务依赖均 ACCEPTED，予以放行；其余 40 个依赖未闭合（TODO/REWORK 链）保持 TODO。
- GLM×14：GLM-H02-101/102/104/105（P0）、GLM-H03-101、GLM-H05-101、GLM-H06-101、GLM-H18-101（P0）、GLM-H01-103、GLM-H12-103、GLM-H13-020、GLM-H17-111（P1）、GLM-H14-102、GLM-H16-103（P2）。Codex×2：CODEX-H18-102/103（P0）。DeepSeek：2 个 TODO 依赖未闭合，无放行。
- 冻结公式沿用 v714 先例：基线 R17 fc52eed 或后续 Codex 集成后代；PLANNED-FREEZE 文件名即任务自有新文件；共享生产文件只读（无显式 seam 授权）；模块内顺序执行；仅软件/合成测试；禁 push/merge/包安装/Unity 升级。
- 已写 GLM 总消息 MSG-KIMI-K3-READY-BATCH-20261203：领取顺序 IN_PROGRESS→REWORK→READY、每模型一个主任务、H02 四任务按 id 序；当前 REWORK（H03-021/H03-022/H08-022）优先于新 READY；10:51 截止不自动续期。
