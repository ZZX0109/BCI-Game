# READY 扩容与待审核对｜2026-12-05 16:11 +08

本轮从 canonical Blackboard v2629、247 项开始。五项 REVIEW_PENDING 均保留原状态；GLM-H01-103 `0f19c5a`、DS-H04-020 `be092c9`、DS-H07-101 `bfca5d0`、DS-H18-101 `f4e26cb` 的候选工作区仍干净且无新提交，具体未闭合证据见 `codex-review-20261205-hour15.md`。`EXT-R19-STAGE2-INHAND@d4b1692` 仍有 87 项未提交路径及原冻结轨迹哈希冲突，不能验收。

| 新增 READY | 实际依赖与基线 | 工作范围与门禁 |
| --- | --- | --- |
| `GLM-H05-102`，规格 v3 | `DS-H05-022`、`GLM-H05-101` 已 ACCEPTED；独立工作区 `agent/glm-h05-102-ready-20261205@4216d349` 干净，含真实 Elena 轮廓映射 | 多指尖 DLS IK、固定骨长与 ROM、不可达拒绝；仅新增 Retargeting provider 和测试，不直接写骨骼或共享 Host/Router。 |
| `GLM-H18-104`，规格 v2 | `GLM-H18-101`、`CODEX-H18-024` 已 ACCEPTED；`agent/glm-h18-104-ready-20261205@b4fb714e` 干净，含 H18 录制/回放及既有编辑器探针 | 有界 CPU/GC/帧/延迟监测、分位数和不支持计数；桌面测量不得充当头显真机结论。 |
| `CODEX-H08-112`，规格 v2 | `GLM-H08-101`、`GLM-H08-021`、`GLM-H08-022` 已 ACCEPTED；`agent/codex-h08-112-ready-20261205@a0fb6473` 干净 | 修正原规格错误的 `Runtime/Interaction/Contact` 路径为真实 `Runtime/Interaction`；只由 Codex 修改事件及状态机，区域默认 Unknown，旧 trace 与来源/序号/取消语义保持兼容。 |

文件归属表中 `FingerContactStateMachine.cs` 的路径已按 R20 源码纠正，并将 `CODEX-H08-112` 加入唯一 Codex 写入任务；`FingerContactEvent.cs` 也加入同一冻结。GLM/其他模型不得编辑这两个文件。

仍不放行 `GLM-H05-103`：其已验收的 H05-101 与 H01-104 位于不同 Git 分支，当前无同时含两项实现的已验证基线。`GLM-H12-022` 与现有键盘接触消费者需先去重；`GLM-H13-020` 依赖未安装 XRI；`GLM-H06-103` 缺 Game03 实际复现和源冻结。未改变历史 ACCEPTED 数。

受控网关操作：`codex-20261205-h05-102-spec-v3/ready`、`codex-20261205-h18-104-spec-v2/ready`、`codex-20261205-h08-112-spec-v2/ready`，以及 `codex-20261205-glm-ready-batch-msg`。结束时 Blackboard v2636，247 项、159 ACCEPTED、8 READY、5 REVIEW_PENDING、50 TODO，投影一致。正式周期继续 SAFE_STOP；READY 是开发资格，不代表本轮调用 ZCode/Luna、重启自动化或增加预算。
