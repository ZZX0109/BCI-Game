# kimi-k3 独立验收审查 — 2026-12-02 09:20–10:20 +08

- 审查人：kimi-k3（DeepSeek Harness 会话，worktree kimi-k3-control-audit），受用户明确委托对 REVIEW_PENDING 队列执行核查放行。
- 范围：12 项 REVIEW_PENDING 任务（11 项 12-01 晚提交 + GLM-H08-021 09:29 提交），全部 owner=glm。
- 方法：① 打回要求考古（黑板快照 v849–v1088 提取每任务最近 REWORK 证据）；② 六个独立静态审查（提交结构、逐行 diff 对照打回要求、新缺陷狩猎、回执 sha256 对拍，备忘录见本目录 `GLM-*.md`）；③ 14 组 Unity 2022.3.62f3c1 batchmode 独立重跑（各 GLM 工作树，结果与日志在 `C:/Users/Ait/AppData/Local/Temp/kimi-review-20261202/`，命令与退出码见 `commands.txt`）。
- 独立重跑结果：GLMH02106Tests 18/18、GLMH07101Tests 14/14、GLMH07102Tests 24/24、GLMH08102Tests 10/10、GLMH09101R17Tests 5/5、GLMH10101Tests 9/9、GLMH10102Tests 9/9、GLMH10103Tests 10/10、GLMH11101Tests 8/8、KeyboardLabTests 17/17、TenFingerInputArbiterTests 11/11、FrameContactAdapterTests 22/22、FrameContactDifferentialTraceTests 2/2、GenericContactFixturePlayModeTests(PlayMode) 2/2 —— 全部 EXIT=0，与 GLM 声称计数逐项一致。
- 边界：未 push/merge/安装依赖/升级 Unity；两个 12-01 遗留 Unity 进程未动；审查只读 + 黑板事务写入经 codex-blackboard 网关，op-id 前缀 `kimi-k3-review-`。

## 裁决总览：ACCEPT 6 / REWORK 6

### ACCEPTED

1. **GLM-H02-106 v13 @0fe26e7** — 三模式写边界（seed 逐字/NaN 哨兵掩码/显式 zeroFillUnowned）真实实现：NaN seed 在任何复制前抛 ArgumentException（glm-h02-106.cs:205-214）；无 seed 默认全通道 NaN 哨兵、仅有效拥有通道被写（:223-234），下游 ValidateWrite 对 NaN 类型化拒绝，哨兵无法误写回；无效目标在 seeded/masked 两模式均保持原值（:256-259）。单一公共入口无绕过重载。独立重跑 18/18。遗留卫生项：顶层 evidence/GLM-H02-106-results.json 仍 r1 12/12（非伪造，未随 r3 刷新），建议后续顺手刷新。既有观察（非本轮引入）：DiagnoseReachability 在合法零限值配置下 tMin=NaN 误判 Reached，留档。
2. **GLM-H07-101 v10 @f802824**（代码 905332a）— 严格递增闸在一切突变前（glm-h07-101.cs:120-123，首帧/Reset 后首帧不误抛）；Kalman 首样本初始化 _tPrev 且 double 化（:174/:194/:177）；One Euro double 差分（:147/:160）；Reset 清簿记（:199-201，代码核实兜底）；参照治具时钟已修，灵敏性有 beta 偏移测试。三轮回执 sha256 全部与 Logs 实物对拍一致。独立重跑 14/14。
3. **GLM-H08-102 v16 @cec02c9** — 构造函数强制 Host 状态机（glm-h08-102.cs:92-114，无默认构造/无内部 new，全文件 grep 零命中）；单一提交路径（Supervise 每条返回路径至多内部 step 一次，旧"调用方再 Step"文档已删）；回执对拍一致（定向 84c69566…7c08、全量 9c3969ba…0aa2d，426/426 计数与用例名逐一吻合）。独立重跑 10/10。轻微观察（不阻断）：Refused 注释与实际喂机不符（:23 vs :154/:167）；过滤器与 Host 机器参数无一致性校验，留档。
4. **GLM-H09-101 v12 @c0192b4** — 选择打回允许的第二条路（显式 PARTIAL 可复用基础设施）：ecb5865..c0192b4 仅文档改写+方法改名+新回执，零逻辑变化；PlayableCase 源码零残留；PARTIAL 范围切出声明明确（GripShapeClassifier.cs:43-52，接线/Host 策略/coordinator 所有权归唯一集成 owner，符合 MSG-HB2301-R17-HOST-SCOPE）。r3 XML sha256 对拍一致。独立重跑 5/5。
5. **GLM-H10-103 v7 @98c3bc4**（代码 e446ada）— 普通 Up 经 OnUp 以 normal_release 闭合（glm-h10-103.cs:190-202，(finger,object) 全匹配才终结）；OnDown 双守卫（:104/:112）与恢复路径对象匹配、异对象 Cancel no-op（:172-173）均有实现与测试；四类日志区分。独立重跑 10/10。非阻断观察：:104/:112 两守卫无回归测试；四类断言打错日志行（Log[0] vs Log[1]）；fresh carry 复用 "switch"、可恢复 loss 与终局 drop 共用 "dropped"——建议下轮补测试与细分类，已写入 GLM 消息。
6. **GLM-H11-101 v7 @2d48292**（代码 0b85363）— HandoverCompleted 用前 owner 自有贡献记 Stable（glm-h11-101.cs:156，贡献只写接收槽 :120）；OnReleased 遍历双手按确切 object id 失效（:186-198），R2 测试即"前 owner 假活"反例。独立重跑 8/8。新轻微缺陷另案跟进（不在本轮打回范围）：OnHandoverAborted 不清接收手 _object/_contacts，可致幽灵 released 行，已写入 GLM 消息。保留观察：R2_StableHold 测试数据巧合削弱钉扎力。

### REWORK

7. **GLM-H07-102 v19 @05923e2 → REWORK** — 打回 7 点中 6 点已核实（权威 epoch 携带与唯一绑定点 :212-213、Submit 只比较且在校验后 :322-330、丢失/过期不重绑、恢复后旧 epoch 首达测试存在）。**阻断性新缺陷**：epoch 拒绝回滚只覆盖 Down——Up/Cancel 在 switch（:315-316）先 `_activeEpisodes.Remove(e.Finger)`，epoch 比较（:322）后才拒绝，而回滚条件（:326）限 `e.Type == Down`。最小反例：开门绑定 epoch 0 → Down(Index,101,1.1) epoch0 存活 → Up(Index,101,1.2) epoch7 被拒（RefusedNotNewerTime）→ ActiveEpisodes 已为 0，合法 epoch0 后续 Held 被孤儿拒绝。被拒事件腐蚀账本。修复：比较移到突变之前，或回滚恢复 `_activeEpisodes[e.Finger]`，并补 Up/Cancel 用例。独立重跑 24/24（现有用例全绿，测不出此洞）。
8. **GLM-H10-101 v9 @faa410b → REWORK** — (finger,object) 身份绑定与四入口校验已核实（:76/:149-153/:170-171/:178-179/:199）。**未复用 R17 类型**：自定义平行 TransferPoseSample（:45-51）而非 R17 PalmRelativePoseSample，违反 MSG-CODEX-R17-ASTRA-READY-DELTA"不得另起几何/记录器"；根因是分支基线 8c053ab 早于 R17 259ea61（merge-base 否），须先换含 R17 的基线再改。**单调时间无代码保证**：FeedTranslation 时间为调用者裸传无校验，Down t=1.0 后 feed t=0.5 得静默非单调轨迹。**新缺陷**：锚点样本把 caller-declared frame 的 e.Point 错标 PalmLocalPosition（:141）。独立重跑 9/9。
9. **GLM-H10-102 v9 @c12d5b7 → REWORK** — BeginRotate 校验 GraspTransition 类型/对象 id（:96-99）已核实。**门只验形状不验来源**：GraspTransition 为全 public 裸 struct，捏造 `new GraspTransition{Type=GraspAcquired,...}` 即可无授权接触标记 held（测试帮手正是如此构造）——须消费权威流本身而非 caller 传值。**四元数样本入账但从不使用**：CumulativeRotation 仍由裸 float deltaRadians 唯一驱动（:126），账本与状态可撕裂。**球体 UNOBSERVABLE 仅注释不可机读**（调用方拿 0f 与完美完成不可区分）。**接触阶段进入完成度报告整项缺失**。独立重跑 9/9。
10. **GLM-H12-101 v19 @9e6250e → REWORK（半交付）** — 事务化前置已核实（KeyboardLab.cs:195 Down 返 bool；KeyboardContactIngress.cs:97-102 门槛、:103-105 落账；被拒 Down typed no-op，Up 身份不毒化回归存在）。**"connect a scene to Host-confirmed events"未交付**：ab60ab5..HEAD 零 .unity/.prefab/.asset 改动；KeyboardContactIngress GUID 在全部序列化资产 0 引用；类注释引用的 VirtualKeyboardLabSceneBuilder 全树不存在（幻影类型）；与上轮打回时状态相同。另：evidence report.md 严重过期（18mm/Aim-Confirm/10-10 vs 实现 19mm episode 17/17）。独立重跑 17/17。
11. **GLM-H12-102 v19 @3bf382e → REWORK** — 规范几何三方同源（VirtualKeyboardGeometry blob 与 h12-101/glm-h12-151 逐字相同，19mm v1）、共享类型 blob 一致、admission 计数传播（TenFingerInputArbiter.cs:296/318）与 11/11 均核实。**新缺陷（主要）**：桥接复现 commit-before-acceptance——L313 `typedEpisodes.Add(episodeId)` 先于 L316 `ingress.HandleContactDown(...)` 且返回值被丢弃；桥接从不转发 Up。最小反例：同指连打两次后经桥 TypeGrantedPresses({ep1,ep2})，ep2 被 ingress 事务化拒绝却已被标 typed，此后任何重试被 "replayed" 静默跳过——"FF" 永远打不出，同手连续按压（任务标题场景）被永久黑洞。修复：接纳成功后再 Add + 桥接转发 Up。次要：InvalidTerminalTime 同计数落不同分母；report.md 过期；"十指"字面不成立（共享 Finger 枚举 8 指，继承自 101）。独立重跑 11/11。
12. **GLM-H08-021 v19 @790a555 → REWORK（轻量，实现不动）** — 两项实质交付真实有效：460fe47..790a555 实现零变化；export_oracle_trace.py 真实加载 ec87288 冻结 ContactOracle；TSV/JSON fixture 冻结入库且与 oracle 事件流逐项一致；差分测试有序逐事件比对；PlayMode 纯 cube/button 无键盘引用、驱动真实状态机、对象切换以 Cancel 终结与状态机实际一致。独立重跑 22/22 + 2/2 + 2/2。**证据链缺陷**：① `evidence/logs/h08-021-r2-*` 6 个日志未入库（.gitignore `[Ll]ogs/` 排除，git ls-tree 为空），"净化后入库"声称不成立；② 日志未净化（含 LicenseClient-Ait 用户标识与完整本机路径）；③ results.json rework_r2.commits 引用无关任务 GLM-H15-020 的 0ed1236（非本分支祖先）；④ 差分域排除理由失实（注释称 oracle 不产生 Held，但其自冻结 fixture 内含 9 个 Held）；⑤ 差分矩阵缺 MSG-H08-CONFIRMED-SWITCH-PARITY 点名的 Down(A)→切 B 轨迹（切换目前仅 PlayMode 覆盖；本仓状态机语义已与 oracle 一致，补入预期可通过）。修复路径：改注释/results.json、`git add -f` 净化后日志、差分矩阵补切换轨迹，实现与测试逻辑无需改动。

## 后续建议

- H07-102/H10-101/H10-102/H12-101/H12-102/H08-021 返工要点已逐项写入 GLM 黑板消息。
- H10-101/H10-102 的 R17 基线问题：建议 Codex 在放行 READY 时冻结含 R17 259ea61 的任务基线，避免 GLM 在过期基线上返工。
- H11-101 的 OnHandoverAborted 缺陷、H10-103 的未测守卫与日志分类、H02-106 的 DiagnoseReachability NaN 边界、H08-102 的 Refused 注释/参数一致性：均已留档于 GLM 消息，建议作为后续候选任务而非阻断项。
