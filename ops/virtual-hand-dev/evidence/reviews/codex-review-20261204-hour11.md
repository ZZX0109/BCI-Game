# 2026-12-04 11:12 +08 — 新交付审查

正式周期仍为 SAFE_STOP；本轮没有调用执行模型或 Unity。核对 Blackboard v2204 的新增交付，重点独立审查下列两项。其余新交付保持 REVIEW_PENDING，不以提交者收据代替验收。

| 任务 | 提交与复核 | 裁决依据 |
| --- | --- | --- |
| GLM-H17-021 | `9a5e320`；独立复跑规格 unittest 16/16，退出码 0；规格 CLI `--input/--output` 退出码 0，重生矩阵 25 项。 | 修复了 CLI、文件型 `source_dir` 和文字证据空值门，但 `_evidence_verdict()` 仅要求证据说明中引用**存在的源码路径**，未运行入口、检查测试回执或证明功能。测试 `test_evidence_referencing_real_path_passes` 正把一个存在的源码文件算作 PASS；矩阵仍有 8 项 PASS，不能按 v2 规格称为“有可执行证据”。提交中的 `evidence/GLM-H17-021.md` 仍写旧 10/10 和 16 PASS / 9 BLOCKED / 0 OPEN，与新矩阵 8 PASS / 13 OPEN / 4 BLOCKED 冲突。需把源码存在与执行证据分开，再重生报告。 |
| GLM-H06-110 | `26c21b8`；代码静态检查，提交者 PlayMode 8/8 收据，未独立运行 Unity。 | 分侧旋转控件和腕位数值断言已补，但 `NeuralifeDemoController.cs` 的“Reset wrist to neutral”使用 `SubmitManual(hand, OpenControls())`，直接清零当前 20 个手指控制值；`RestoreWristFor()` 在快照该侧无腕位时同样使用 `OpenControls()`，覆盖先前恢复的保存手指值。违反腕指解耦和完整姿态保存/恢复要求。新 PlayMode 用例只检查腕位和对侧手指，并未断言该侧手指在 reset/restore 后保持原值。场景文件此前超规格改动的归属仍未升版。需沿授权输入路径清腕但保留当前/保存的 20 通道，补非零手指回归测试。 |

本轮未将上述两项标记 ACCEPTED。新交付 `GLM-H12-103`、`GLM-H10-110`、`DS-H18-101` 尚待独立审查；`GLM-H12-106` 与 `GLM-H08-110` 仍在返工执行中。已验收任务不变。
