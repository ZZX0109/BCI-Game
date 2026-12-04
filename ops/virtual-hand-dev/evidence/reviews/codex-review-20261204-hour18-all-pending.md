# 2026-12-04 18:10 +08 全量待审巡检

审查起点：canonical Blackboard v2369，247 项，REVIEW_PENDING 12。`codex-blackboard.ps1 status` 显示 human projection consistent、正式调度 SAFE_STOP。远端 `codex/virtual-hand` 于审查起点为 `c8a663d`。本轮只读执行工作区核查；Unity 编辑器已有多个进程，本轮没有并发启动新的 Unity 测试。

| 任务 | 本轮精确工作区 HEAD 与检查 | 本轮结论及解除条件 |
|---|---|---|
| EXT-R19-STAGE2-INHAND | `codex-physical-grasp-r19@d4b1692`，87 项未提交轨迹；核对 v4 的独立 14 场景、单步提交及恢复门。 | 保持 REVIEW_PENDING；待原开发者冻结干净提交、轨迹哈希与同一 SHA 的独立 EditMode/PlayMode/14 场景复算。不得用旧 R19 测试代替。 |
| GLM-H17-021 | `glm-h17-021@e4b189d` 干净；审查脚本 allowlist 拒绝 `sync_to_host.py` / `package_v5.py`；本轮独立重跑 `python -B -m unittest tests.virtual_hand.test_paradigm_conformance -q` 34/34、exit 0；独立重生 25 条矩阵 PASS 0 / OPEN 21 / BLOCKED 4、exit 0。 | 可 ACCEPTED：验收的是诚实的逐入口检测器，不是 25 个入口全已运行。 |
| GLM-H02-102 | `glm-h02-102@3539539` 干净；自带 Unity XML 13/13，但 `glm-h02-102.cs` 的 `GLMH02102RigDriver` 仍对 profile 每条路径 `new GameObject(bone.name)`、`localPosition=Vector3.zero`，在重建骨链上测试。 | REWORK：与上一轮要求的**实际 Elena prefab / SkinnedMeshRenderer 骨骼 readback**不符。应在现有真实 Prefab 的 Transform 上验证四指 PIP、MCP/DIP 保持和指尖位移；不得再称重建 profile 骨链为真实生产 Elena 运动。 |
| GLM-H08-101 | `glm-h08-101-contact-regions@5085c8c` 干净；侧车 JSON、coverage 与 XML 11/11 均在；`coverage.md` 前半仍写“4 candidates、pad/side future”，后半追加 r4；未见可核对的真实姿态 overlay 图。 | 保持 REVIEW_PENDING；需冻结统一的 r4 coverage（移除前后矛盾叙述）、实际 Elena 姿态的 pad/side 叠加证据，并独立检查分类边界。 |
| GLM-H12-103 | `glm-h12-103@972962c` 干净；XML 26/26；源码可见 idle sentinel 拒绝、时间 watermark、按 actor Cancel；规格目标仍有 `PLANNED-FREEZE`。 | 保持 REVIEW_PENDING；需冻结可执行规格并独立核验原始按键、修正、最终文本分别记录及取消/重复事件反例；当前模块不等于生产功能键接线。 |
| GLM-H14-101 | `glm-h14-101@811e60c` 干净；XML 9/9；源码 `MapSeamRefusal` 映射 Schema/Provenance/Class/Time；结果 JSON 的旧设计文字仍写 `PacketInvalid`，与 r3 代码不一致。 | 保持 REVIEW_PENDING；需更新精确 r3 回执、独立确认实际 GLM 路由与四模态/类型拒绝测试，不能凭自述路由验收。 |
| GLM-H18-101（本轮新增） | 18:16 由 GLM 提交 `glm-h18-101@fe06963`，工作区干净；XML 10/10；源码 `Record/AddPayload/Replay` 含 26 槽及 Raw/Derived/Assist 分类，digest 包含 payload。`ReplayVia` 当前仅返回第一帧，不是生产消费入口。 | 保持 REVIEW_PENDING；需独立核对实际 GLM 路由、同序列摘要跨平台稳定性、篡改/无效 payload 反例及真实消费者接线边界。现有测试不能证明 Unity 手骨骼已经由回放驱动。 |
| GLM-H06-110 | `glm-h06-110@b454bd6` 干净；PlayMode XML 15/15；源码 `_draftWristPositions/_draftWristRotations` 分侧，Apply 经 `SubmitWrist`。 | 保持 REVIEW_PENDING；需核对真实 GLM 路由回执并独立验证拒绝提交后保持已接受腕指状态，以及与 R20 当前场景的合并差异。 |
| GLM-H08-110 | `glm-h08-110-press-poke@1b6d168` 干净；XML 12/12；源码使用临时 watermark 预检整批 `[8,7]`、`[8,8]`，通过后才提交，修复逻辑符合反例。 | 保持 REVIEW_PENDING；该 Unity 工作区当前有其他编辑器运行，待独立定向复跑与公共接触链调用核查后裁决。不能把局部模拟位移视为实际物理按压。 |
| GLM-H17-120 | `glm-h17-120-rehab-profiles@29bc6f2` 干净；XML 11/11；源码拒绝 NaN/Infinity 输入，但 `RehabSessionRecorder.Step(float dt)` 将任意有限 `dt` 直接累加到 float 计时器。 | REWORK：两次 `float.MaxValue`（均有限）可使计时器溢出 Infinity，违反剂量状态保持有限的目标。先预检累加结果，拒绝且状态不变；加入定向反例，再更新回执。 |
| DS-H04-020 | `ds-h04-reconstruction@4c08b29` 干净；原板提交 `2e2e659` 后已有 `4cd99f8` PA-MPJPE 修正和 `4c08b29` 冻结回执；来源注明 Codex 作者。 | 保持 REVIEW_PENDING；Codex 作者不可自审。由独立审查者核对当前冻结 SHA、49 例与指标实现。历史 owner DeepSeek 不等于本轮实际模型。 |
| DS-H07-101 | `ds-h07-101@bfca5d0` 干净；原板提交 `f8d60bb` 后已有 `0698994` 时间戳对齐修复和 `bfca5d0` 回执；规格 v1 仍含 PLANNED-FREEZE。 | 保持 REVIEW_PENDING；独立审查者按当前 SHA 核对时间轴及指标，并经网关升版规格。作者为 Codex，不能自接收。 |
| DS-H18-101 | `ds-h18-101@f4e26cb` 干净；原板提交 `865f1c3` 后增加 `27910f0` 来源卡与 `f4e26cb` 冻结回执；来源注明 Codex 作者。 | 保持 REVIEW_PENDING；独立审查者核对 30 条来源卡及可复算回填，Codex 不能自接收。 |

## 队列与路由

起点 READY 7：GLM-H15-102、GLM-H17-111、DS-H16-101、DS-H02-110、DS-H06-110、DS-H09-110、DS-H11-110。后五项规格已写 Luna 可执行路线，历史 owner 仍为 DeepSeek；隔离工作区可见本地候选提交，但未取得 Luna 实际路由、会话与领取回执，所以“已迁移规格”≠“Luna 已运行”。不从 SAFE_STOP 自动调用模型或解除暂停。GLM-H18-101 当前 IN_PROGRESS，由执行者持有，未并发读取其脏文件。

本轮没有为数量增加 READY：7 项储备已有规格；先处理两个明确返工和公共集成门。起点 12 项，期间新增 GLM-H18-101 1 项，共审查 13 项；网关验收 GLM-H17-021 1 项，退回 GLM-H02-102 与 GLM-H17-120 共 2 项，其余 10 项逐项保留 REVIEW_PENDING 和解除条件。网关迁移后 Blackboard v2377，human projection consistent；正式调度仍 SAFE_STOP。
