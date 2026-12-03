# Neuralife DHS 与 ZCode 增量审查 · 2026-12-01

审核切片为 Blackboard v539 已提交的候选。结论按独立复跑、具体提交及对抗输入判定。各自正在开发的工作树仅做状态观察。

## GLM-H11-020 · REWORK

`1a229c8`，Unity EditMode 10/10，exit 0。候选另建物权账本。CurrentAuthorityFor 只看左右手有没有 live episode，两手接触不同物体也返回 Shared；ProcessCancel 与 ProcessUp 不同，缺 ObjectId 匹配，旧对象取消可结束同手指新对象的接触。CancelHand 生成的多条终结重复使用同一 H08 Sequence。

以 R13 BimanualGraspCoordinator 为唯一物权源。本任务提取顺序/终结验证，去掉第二套物权定义。补不同 ObjectId、同手指晚到 Cancel、接收手仅单指和单手失追，凭既有授权链验证。

## DS-H14-020 · REWORK

`951bd95`，Python 34/34，exit 0。主报告按 participant-session 联合 ID 分组，独立复算 3 折的训练与测试都共享全部 6 个模拟 participant，未隔离个体偏置。测试独有类按字典序插入后，ECE 用扩展类表索引较窄的已拟合概率列，反例报告 0.5666667，按真实 top-label 手算 0.2333333。

分别报告整 participant 留出和已见 participant 的整 session 留出；主外层先按被试分组，内层保持同样防泄漏。ECE 使用训练类顺序或显式把概率列对齐到扩展类表。加入未见类和覆盖率对照。

## DS-H15-022 · REWORK

`46dad85`，Python 44/44，exit 0；15 个独立组合的模拟器自适应入口均归零。上一轮的 Adaptive+模拟器路径已修复。公开 AdaptiveAuthorityPolicy.authority 的 raw 路径未强制 bool：直接传 tracking_valid='false' 授权仍为 1.0；默认 fail_safe 模拟器中的 FixedAuthorityPolicy 对同一畸形输入仍给 0.5，与默认输入门语义矛盾。

在公共调用边界统一验证原始类型；默认 fail-safe 遇畸形字段时先归零，避免因策略类不同而绕过。真实布尔 false 的固定策略对照可独立保留为明确标记的故障实验。加法模拟标明原始辅助、加权增量及无辅助数据，未经 C# 数值验收不接入生产。

## DS-H12-151 · REWORK

`20226dd`，Python 41/41，exit 0；182 个独立半开/法向边界检查全通过。布局和显式 n 阈值已对齐。fixture 读取 probe.get('n_um',0)，CLI/API 也允许省略 n；缺失必要法向值仍可命中 Q，违反规格的显式 u/v/n，后续离线审计将把掉字段解释为板面。

正式验证入口强制显式有符号 n_um，缺失/非整数类型化拒绝。可保留另命名的仅板面查询，但不得走 Unity trace 验收。加入删除 n 字段的反例。

## DS-H09-152 · REWORK

`43eb542`，Python 38/38，exit 0；平移原点反例的内外距离已正确。指定目标和有效性已接线。屏蔽一触点后 valid 只剩 2 个，返回 rejected/INSUFFICIENT_POINTS；v1 规定不足 3 个唯一非共线有效点为 degenerate。合法输入的几何退化和坏输入拒绝需要可区分。

让不足 3 个有效点、重复坐标与共线等合法输入得到 degenerate，保留各自明细码与已排除的点。验证未声明目标、非法基和越界仍返回有类型的 rejected；现有 signed margin 均保留。

DHS 的最小反例见 `boundary_probes.py` 和 `boundary-probes.txt`。GLM H11 的额外缺陷由运行时代码的条件和构造路径直接定位。

## GLM-H01-022 · ACCEPTED

`9359ce6` 以原已审基线 `d2f74a9` 保留单一 renderer 状态记录。禁用期间收到模式与坐站请求只缓存，启用后先捕获原始 renderer 状态再应用，退出首人称恢复原值。独立 PlayMode 3/3，Unity 退出 0，包含实际预制体通过 GameIntegrationAdapter 禁用、请求、恢复的回归用例。独立 EditMode XML 已完整写出 14/14；该 Unity 进程收尾阶段持续未退出，由 Codex 在核对进程命令及 XML 后结束，进程退出码 -1 不记为正常退出。已审范围为软件可见性链路，资产中缺少独立袖口 renderer 的限制继续保留。

## 开发期间收到的补交 · Blackboard v558

- **GLM-H07-013 · ACCEPTED**（`776cd18`）。定向 EditMode XML 49/49；实际挂接 provider 的同一时戳换源通过，旧快照去重在写入水位前比较。已验收本任务隔离能力。 将 R13 适配作为独立集成，不直接用旧分支覆盖 R13 Host；只迁移旧快照身份比较和滤波接线，继续复用单一路由。
- **DS-H09-020 · ACCEPTED**（`8138e1d`）。独立 unittest 43/43 exit 0。同刻反例恢复为 0.02 m、无丢落，缺同步样本明确降级。时间对齐与有限内插范围符合单段合成合同。 验收单段合成 oracle。真实日志接入前需适配同时钟域、同物体与同 Epoch 的输入；保持几何度量与握力分开。
- **DS-H10-151 · REWORK**（`b959e0e`）。独立 unittest 47/47 exit 0。原始指标和坏回读已解耦，位置误差改为向量范数。但同一行给坏位置和正确旋转，返回 declared_field_errors 后仍同时判 agrees=True 且两个门 passed=True。 保留原始独立计算；任何已声明却不可读取的必需字段应阻止对应比对门通过。单独标记覆盖或拒绝，补一条混合好坏字段的负例。


