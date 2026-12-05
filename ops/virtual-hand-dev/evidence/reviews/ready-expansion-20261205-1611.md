# READY 扩容与待审核对｜2026-12-05 16:11 +08

本轮从 canonical Blackboard v2629、247 项开始。五项 REVIEW_PENDING 均保留原状态；GLM-H01-103 `0f19c5a`、DS-H04-020 `be092c9`、DS-H07-101 `bfca5d0`、DS-H18-101 `f4e26cb` 的候选工作区仍干净且无新提交，具体未闭合证据见 `codex-review-20261205-hour15.md`。`EXT-R19-STAGE2-INHAND@d4b1692` 仍有 87 项未提交路径及原冻结轨迹哈希冲突，不能验收。

| 新增 READY | 实际依赖与基线 | 工作范围与门禁 |
| --- | --- | --- |
| `GLM-H05-102`，规格 v3 | `DS-H05-022`、`GLM-H05-101` 已 ACCEPTED；独立工作区 `agent/glm-h05-102-ready-20261205@4216d349` 干净，含真实 Elena 轮廓映射 | 多指尖 DLS IK、固定骨长与 ROM、不可达拒绝；仅新增 Retargeting provider 和测试，不直接写骨骼或共享 Host/Router。 |
| `GLM-H18-104`，规格 v2 | `GLM-H18-101`、`CODEX-H18-024` 已 ACCEPTED；`agent/glm-h18-104-ready-20261205@b4fb714e` 干净，含 H18 录制/回放及既有编辑器探针 | 有界 CPU/GC/帧/延迟监测、分位数和不支持计数；桌面测量不得充当头显真机结论。 |
| `CODEX-H08-112`，规格 v2 | `GLM-H08-101`、`GLM-H08-021`、`GLM-H08-022` 已 ACCEPTED；`agent/codex-h08-112-ready-20261205@a0fb6473` 干净 | 修正原规格错误的 `Runtime/Interaction/Contact` 路径为真实 `Runtime/Interaction`；只由 Codex 修改事件及状态机，区域默认 Unknown，旧 trace 与来源/序号/取消语义保持兼容。 |

文件归属表中 `FingerContactStateMachine.cs` 的路径已按 R20 源码纠正，并将 `CODEX-H08-112` 加入唯一 Codex 写入任务；`FingerContactEvent.cs` 也加入同一冻结。GLM/其他模型不得编辑这两个文件。

截至 16:11 暂不放行 `GLM-H05-103`：其已验收的 H05-101 与 H01-104 位于不同 Git 分支，当时无同时含两项实现的已验证基线；16:20 的基线闭合见下文。`GLM-H12-022` 与现有键盘接触消费者需先去重；`GLM-H13-020` 依赖未安装 XRI；`GLM-H06-103` 缺 Game03 实际复现和源冻结。未改变历史 ACCEPTED 数。

受控网关操作：`codex-20261205-h05-102-spec-v3/ready`、`codex-20261205-h18-104-spec-v2/ready`、`codex-20261205-h08-112-spec-v2/ready`，以及 `codex-20261205-glm-ready-batch-msg`。结束时 Blackboard v2636，247 项、159 ACCEPTED、8 READY、5 REVIEW_PENDING、50 TODO，投影一致。正式周期继续 SAFE_STOP；READY 是开发资格，不代表本轮调用 ZCode/Luna、重启自动化或增加预算。

## 16:20 追加：H05-103 基线闭合

`GLM-H05-103` 原来因 H01-104 与 H05-101 两条已验收实现不在同一基线而保持 TODO。本轮在独立 `agent/glm-h05-103-ready-20261205` 分支将两条已验收提交 `e4b86c2` 与 `4216d34` 无冲突合并为 `6f4293549798a02c799f093b16c9733e58e34336`；合并增量只引入 H05-101 自有源码、测试与旧证据，未改公共生产文件。Unity 2022.3.62f3c1 首次资产导入和第二次带 `-quit` 的调用均未生成测试 XML，不能计为测试通过；第三次去掉 `-quit` 后进程退出码 0，`GLMH05101RuntimeTests` 9/9 PASS，XML 存于 `h05-103-merge-targeted-20261205.xml`，SHA-256 `1819A2F13A7A74D57B1EEFE5CA334D873785A5E7FD72F9DFF6EC8D5A5EFAD147`。规格 v2 冻结为 H01 个体测量与 H05 Elena 骨架的配置化重定向，任务自有文件，不宣称已有第二套真实手型资产。网关操作 `codex-20261205-h05-103-spec-v2/ready` 将其开放 READY。

开放后的并发增量：ZCode 曾把 `GLM-H05-102` 领取为 IN_PROGRESS；其实际路由、当前周期授权和开发结果尚未核实。Blackboard 仍 SAFE_STOP，已向 GLM 写入 `MSG-CODEX-H05-102-SAFE-STOP-20261205`，要求先核实授权，不能以领取状态宣称完成。v2640 口径为 247 项、159 ACCEPTED、8 READY、1 IN_PROGRESS、5 REVIEW_PENDING、49 TODO；后续状态以 canonical 网关为准。
