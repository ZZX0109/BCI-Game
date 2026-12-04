# 2026-12-04 虚拟手提交审查与 READY 门

本记录仅核对源码、规格和已有测试收据；未把模型自报通过数当作独立 Unity 回归。

## GLM-H08-101 — REWORK

- 任务 v9 / 规格 v3；提交 `30d83448480b01f982e8d9ba80d8b73adae0b24c`，工作区 `VH72-dev-20261204/glm-h08-101-contact-regions` 干净。
- `ElenaSkinContactSampler` 当前按主导蒙皮骨权重分类为 tip、middle_phalanx、proximal_phalanx、palm；交付的 `coverage.md` 明确承认 pad/side 尚未实现。
- 规格 v3 还要求每个候选点/法线、Mesh GUID、骨骼路径及置信度/状态。现有按区域列出顶点索引的 sidecar 不满足这些字段，不能据此验收完整手部接触区域。
- 返工：从真实 Elena 左右网格和姿态计算 Tip/Pad/Side/Distal/Middle/Proximal/Palm 分区，保存可复算点、法线、骨路径、GUID、索引和状态；补左右手区域覆盖与重复导出检查。保留已有真实蒙皮权重成果。

## GLM-H06-110 — REWORK

- 任务 v9 / 规格 v1；提交 `05bc2c70e2735961bc7b4ea85a10be456b40a843`，PlayMode 收据 10/10，工作区干净。r3 已修复复位/恢复时指控丢失。
- `NeuralifeDemoController.SubmitWrist` 在 `_host.TrySubmitAuthorizedInput` 前改写 `_wristPositions`、`_wristRotations`、`_wristSetPerSide`、`_revision` 和 `_lastSubmitFrame`。Host/Router 对无效四元数、非有限值或过期输入会拒绝，拒绝之后控制器可能保留未被授权的目标并污染下一帧。
- 返工：先验证完整腕部输入及序号，或者在 Host 接受后再提交内部状态；拒绝必须保持此前已接受的左右腕位姿与 20 指控原样。增加 NaN/零四元数、过期时间、单侧拒绝和下一帧恢复测试。

## GLM-H17-021 — REWORK

- 任务 v11 / 规格 v2；提交 `9b6f016b1e1b2c0911e3003504b33c8d53b76b73`，自报 Python 测试 18/18。
- `run_paradigm_conformance.py` 的 `_execution_receipt` 将 evidence/artifacts 下任意非空 `.md/.txt/.json/.log/.xml` 视作执行收据。独立复现：仅放内容为 `not a test receipt` 的 `evidence/fake.md`，对应项目即被判 PASS。文件存在不能证明命令退出码或断言通过。
- 返工：收据应解析明确执行命令、版本、开始/结束、退出码、测试数量及实际结果；无法核实时保持 OPEN。新增伪造/失败/空收据反例测试，重新生成 25 入口矩阵。

## READY 门

`GLM-H15-102` 的 v3 规格已具体限定模型预测 provider；依赖 H15-101、DS-H15-023、CODEX-H15-003 均已 ACCEPTED。需把实际干净 R20 工作区写入下一版规格后开放。`GLM-H17-111` 需冻结 Game01-Integration 真实源码与独立工作区后开放。`GLM-H12-022` 的 H08-022、H12-021 分居不同分支，当前没有同时包含两项的干净基线，暂留 TODO，避免重复实现键盘消费者。

正式周期目前为 SAFE_STOP。READY 仅表示下一次获授权周期可以领取，不表示本轮自动启动模型。
