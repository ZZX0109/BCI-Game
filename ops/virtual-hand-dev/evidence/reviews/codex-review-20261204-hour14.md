# 2026-12-04 14 时虚拟手待审交付抽查

核对时 Blackboard 为 v2239。以下是 Codex 对实际工作区的源码审查和定向反例，不把模型自报测试数当作独立验收。

## GLM-H02-102 — REWORK

- 任务 v7、规格 v1，目标为四指 PIP 独立控制；规格工作区 `VH72-dev-20261130/glm-h02-102` 干净，HEAD `ae32c47498ced4c39263a68cf816f66218e62ad3`，提交内容为 `glm-h02-102.cs`、其测试和证据。
- 黑板最新交付却声称提交 `91a5c20`、分支 `agent/glm-h12-102`，具体修改 `VirtualKeyboardGeometry.Rows/RowOffsetUM`。这是 H12 键盘几何代码，与 H02 PIP 任务及规格工作区不符。
- 结论：不能按该交付验收 H02-102。GLM 应更正任务归属/交付记录，并在任务规定的独立工作区提交 PIP 功能修订、目标 MCP/DIP 保持及真实骨骼局部旋转检查。不得把 H12 键盘修复记为 H02 完成量。

## GLM-H02-104 — REWORK

- 任务 v7、规格 v1；隔离工作区干净，HEAD `6dc3072a04db0ee5b2e6a45ae2831b1150da1d72`。r2 的 40° 对掌增量与声明一致，已有 EditMode XML 为 9/9。
- `GLMH02104Runtime.NearestFinger` 直接计算四个输入点的距离，未验证有限值。首个食指目标含 NaN 时，`minimalDistanceMetres` 变为 NaN，所有后续 `<` 判断为 false，返回 `Index` 和 NaN；无效输入被当成可用的最近手指结果。`ReachDistanceTo` 已有有限值拒绝，但该入口没有复用。
- 返工：对四个目标点逐一拒绝 NaN/Infinity，保持前一姿态和来源标签不变；增加四个位置及最小距离有效性的定向测试。既有运动学成果与 r2 测试保留。

## GLM-H17-021 — REWORK

- 任务 v14、规格 v2；隔离工作区干净，HEAD `d961f4f25f101add73e23de95f02dec7154f4fed`。Codex 复跑 `python -B -m unittest tests.virtual_hand.test_paradigm_conformance -q`，18/18、退出码 0。
- `_parse_receipt` 只检查 `version`、`started_utc`、`finished_utc` 键存在，未验证值和时间顺序。定向反例把这三个字段全部设为 `null`，`command="echo fabricated"`，测试数自填 1/1，解析器仍返回 `(receipt, None)`，可使引用该文件的范式变成 PASS。
- 返工：验证非空版本、可解析且有序的时间、可复算命令及回执与当前范式/输入的绑定；失败、伪造或无法确认的回执保留 OPEN。新增上述 `null`/伪造命令/跨范式复用回执反例；25 项矩阵按新门禁重生。

## 队列

本次未把既有 `GLM-H15-102` 和 `GLM-H17-111` 的 READY 当成已运行。正式调度仍为 SAFE_STOP。其他 REVIEW_PENDING 仍待逐项独立审查，本报告不构成这些任务的验收。
