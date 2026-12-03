# EXT-R19-PHYSICAL-GRASP Codex 独立准入审查

- 日期：2026-12-02（Asia/Shanghai）
- 候选分支：`codex/virtual-hand-physical-grasp-r19`
- 候选提交：`7f20dc4b0a6f21b429d3d7a3f2ec8a5825788f7a`
- 基线：`codex/virtual-hand-cycle01-r18-integration` @ `4a3b32180585f18728c2e25b9f7431be3dfe665c`
- GitHub：PR #2，head/base 与上述提交一致，`open`、`mergeable=true`，未合入 `main`
- 结论：**ACCEPTED（Unity 软件物理与确定性回放范围）**

## 独立核对

1. 候选工作树干净，本地 HEAD、远端分支和 PR head 均为 `7f20dc4`；提交是 R18 基线之上的单提交，包含 87 个变更文件。
2. 唯一性静态检查通过：仓库中 `HandInputRouter`、`VirtualHandHost`、`FingerContactStateMachine`、`BimanualGraspCoordinator`、`PhysicalGraspExecutor` 均只有一个类定义；R19 runtime physics 目录无 `Transform.SetParent`；生成场景不序列化 `ConfigurableJoint`，约束只能由授权 Attach 在运行时建立。
3. 授权链保持为：Elena/26-joint replay → Host/Router → existing contact FSM → existing bimanual coordinator → existing mapper → one physical executor。R19 不从碰撞、手势或诊断指标创建第二物权。
4. 物理实现对每个 object 至多维护一个 joint，校验 object/owner/source epoch/revision/command/transition 顺序；tracking loss、旧来源、非有限值、超滑移和失效物理状态均失败关闭。
5. 12 个场景均提交 main/contact/executor 三流证据（12/12/12）。最终 `expectation_failures=0`；receiver-failure single-tip、双向 handover、独立对象、失追恢复、陈旧事件、释放后独立、接触不足和质量/摩擦对照均有场景与行为断言。
6. 证据清单 `evidence/R19/SHA256SUMS.txt` 覆盖 46 项，逐项复算 0 mismatch；清单自身 SHA-256 为 `2c42c9649c5f0c6e425c661034faf767e5b301a16c746ed123f3615c3820bf38`。
7. 证据未出现 `DEVICE`/`REAL_DEVICE` 标签；均声明 `REPLAY`、`UNITY_SIMULATION` 与软 ConfigurableJoint 近似。

## 定向结果

| 门禁 | 结果 |
| --- | --- |
| R19 EditMode API/lifecycle/scene | 13/13 PASS |
| R19 isolated physics PlayMode | 7/7 PASS |
| R19 production scene / 12 scenarios | 2/2 PASS |
| R18 ContactGrasp seam regression | 1/1 PASS |
| 合计 | 23/23 PASS |

XML 与日志均在候选提交的 `evidence/R19/tests/`；测试结果、场景轨迹和 manifest 已相互对拍。本审查不把报告文本替代为代码/运行证据。

## 规格差异与限制

- 用户最终目录指令采用 `Assets/VirtualHand/Experiments/PhysicalGrasp/PhysicalGraspLab.unity`；早期 task spec 的通配名写成 `PhysicalGraspLab/**`。实际 scene、builder、runtime、tests 和 evidence 均齐全，此命名差异不改变职责或调用链。
- 可视截图/录屏为环境可用时的可选证据，本次使用可复算 XML、日志和 NDJSON；无图像证据不用于扩大结论。
- 物体旋转是 wrist/palm 授权锚点带动的刚体旋转，不是手指主动掌内旋转。主动 finger-driven manipulation 必须另设阶段与对照实验，不能由本任务宣称。
- provider/model/session 仍为 `UNVERIFIED`，不归因于 GLM、DeepSeek 或真实设备。
- Unity PhysX 瞬态可能随平台和 fixed-step 配置变化；准入依据是冻结参数下的语义门禁和显式误差/滑移阈值，不把模拟力解释为人体握力。

## 裁决

候选满足 EXT-R19 的软件物理抓握、搬运、wrist rotation、release/drop、tracking-loss cancel、双向 handover、receiver failure 和冗余约束。准入范围仅为 R19 独立候选；最终生产集成仍须依次通过 CODEX-H08-003、H09-001、H10-001、H11-001 与 CODEX-R19-INTEGRATION-001，不自动合并 `main`。
