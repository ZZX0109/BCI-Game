# Codex 21:17 审核与 READY 扩容（2026-12-05 +08）

## 边界与基线

- Canonical Blackboard：v2718 起，受控网关操作后 v2726；正式调度仍为 `SAFE_STOP`，到期时间 2026-12-03 10:51:17 +08。本轮没有以 READY 状态冒充模型调用。
- 主仓库审查前 `codex/virtual-hand@282916156ad0efc7d14da6e73545c091a6dd43ed`。所有任务状态修改经 `bin/codex-blackboard.ps1`；未直接编辑 canonical 任务标记。
- 初始九项 `REVIEW_PENDING` 全部复核；运行期间未出现新的待审任务。旧候选的独立审查缺口保留。

## 待审逐项结论

| 任务 | 候选 SHA / 证据 | 裁决与界限 |
| --- | --- | --- |
| `GLM-H05-102` | `38bc5f3`；独立 Unity EditMode `FingertipIkHostRouteTests` 1/1，XML `A0B267EBBAC81BEDFFA84250AB95D632478D54C9FEB5A0F6B446F7E3AE3676B3` | **ACCEPTED**，Blackboard v2719。实际 Elena 双指目标求解的提案在测试宿主中经现有 Router 消费；这是测试路径，尚非可操作场景或真机。原有目标测试、ROM 与 Python 对照仍按候选证据。 |
| `GLM-H05-103` | `63d1a6b`；独立 Unity EditMode `GLMH05103RetargetTests` 14/14，XML `5F36B86EB554521C7556FE2300E6D937EFF97AFB3AB6F672971420F87439AA3E` | **ACCEPTED**，v2720。逐侧实际 Elena prefab 派生几何、14 段映射及非法/缺失映射拒绝；范围为骨架重定向提案，不是设备测量或产品场景。 |
| `GLM-H06-104` | `5226290`；候选 EditMode 6/6、PlayMode 1/1，仅新增测试与日志，工作区另有未跟踪 `h06-104full.log` | **REWORK**，v2724；消息 `MSG-CODEX-HOUR21-GLM-H06-104-VISUAL` v2725。v3 要求坐姿、站姿、运动与视角切换的同相机/同姿态可视证据及明确 `NO_REPRO`；候选无图像或结构化报告。不能以 renderer 状态测试代替相机穿模/清晰度验收。 |
| `GLM-H18-104` | `457fd1c`；独立 Unity EditMode `LongRunPerformanceMonitorTests` 13/13，XML `9B3579E8ACD684E22FCEFEA251BE16F35F5723F6F7DDCCAF73E0E61F7BC56CCD` | **ACCEPTED**，v2726，仅限有界软件监测器与桌面 smoke。实际编辑器 131 帧约 2 秒；H18-101 类型合成回放 150 帧、149 个记录时钟时长，单列 `ReplaySynthetic`。GPU/CPU profiler 与端到端延迟未可用，仍为 `Unsupported`；未实测长时、头显或患者表现。 |
| `EXT-R19-STAGE2-INHAND` | `d4b1692`；候选工作区有 87 项未提交改动，冻结 BoxRotation 轨迹与结果不一致 | **REVIEW_PENDING**。Codex 作者不得自验收；需独立审核者复算真实物理轨迹、核对冻结引用和脏树来源。 |
| `GLM-H01-103` | `0f19c5a`；候选 174/174 XML 与四姿态图像 | **REVIEW_PENDING**。Codex 独立冻结的双侧 BakeMesh 原始顶点/拓扑/遮罩/hash、禁用 corrector 与篡改引用反例尚未完成；现有候选侧计算引用不能替代独立真值。 |
| `DS-H04-020` | `be092c9`；51/51 合成测试；提交作者为 Codex | **REVIEW_PENDING**。需非作者复核一手文献、许可与指标，不记为 DeepSeek/Luna 实际算法交付。 |
| `DS-H07-101` | `bfca5d0`；71/71；0.486 秒边界；提交作者为 Codex | **REVIEW_PENDING**。官方 v1 来源规范及非作者跨速率时序/边界复核未闭合。 |
| `DS-H18-101` | `f4e26cb`；30 张资料卡、64 项测试；提交作者为 Codex | **REVIEW_PENDING**。非作者全文/DOI/样本/指标/许可核验未闭合。 |

独立 XML 已复制为 `codex-hour21-h05-102-independent.xml`、`codex-hour21-h05-103-independent.xml`、`codex-hour21-h18-104-independent.xml`；上表列出 SHA-256。旧五项未重复伪造修复或验收。

## READY 扩容与去重

1. 新增 **`GLM-H05-104` READY**（v2721）。已验收 H05-102 与 H05-103 的独立分支在新 worktree `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261205/glm-h05-104` 合并为干净基线 `agent/glm-h05-104-target-lab@3bf4e7faf08e1a4e32e4f9ce825347ac9e80a713`。唯一冲突是 `Retargeting.meta` 目录 GUID，保留 H05-103 已验收 GUID；未修改算法或公共写者。任务要求实际 Elena 左右手可交互多指尖目标场景、现有 Router 路径、非预设目标及拒绝/残差证据，见 `state/task_specs/GLM-H05-104.v1.json`。合并时 `git diff --cached --check` 报原分支历史 `.meta` 和日志尾空格；与当前新增功能代码无关，尚未进行合并后 Unity 回归。
2. **`GLM-H17-110` TODO → READY**（规格 v2、v2722；状态 v2723）。独立干净 Game03 integration worktree `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261205/glm-h17-110`，`agent/glm-h17-110-hand-decision@b8fbd433c06519ba95c3847d489f25c5e634d4ac`。冻结实际 `IStreetInput`、`PedestrianPlayerController`、`StreetCrossingFullBodyBinding` 与既有 `HandInteractionRouter`；任务是可信手势边沿经既有输入边界触发标牌查看，移动和过街安全判定保持独立。原 `Unity/Game03-Integration` 工作树大量用户改动，保持只读。见 `state/task_specs/GLM-H17-110.v2.json`。
3. 当前 READY **8 项**：GLM 2（上述）、Codex 1 (`CODEX-H08-112`)、历史 DS owner / Luna 计划 executor 5 (`DS-H16-101`, `DS-H02-110`, `DS-H06-110`, `DS-H09-110`, `DS-H11-110`)。Blackboard 当前 248 项、163 ACCEPTED、5 REVIEW_PENDING、1 REWORK。任务领取须一个会话一个主任务；READY 不解除 `SAFE_STOP` 或扩大预算。
4. `GLM-H12-022` 与现有键盘消费者职责重叠；`GLM-H13-020` 缺 XRI 包兼容门；`CODEX-H02-110` 缺含全部已验收依赖的冻结集成基线；H14/H16 设备任务与用户暂缓辅助设备方向冲突。因此这些 TODO 未为了凑数伪开放。

## 路由与下一步

Luna 角色网关已注册，但本轮未发现新的 Luna 领取、真实模型路由或执行回执；三项历史 DS `PAUSED` 未恢复。两个 GLM READY 是后续合法任务储备，正式周期仍 `SAFE_STOP`。下一次授权执行时先按各自规格和工作区领取；管理员继续完成 H01 独立真值冻结和旧五项非作者审查。

提交时增量：原 GLM 执行会话在 21:32:08 经角色网关将 `GLM-H06-104` 的 REWORK 领取为 `IN_PROGRESS`，Blackboard v2727；这不等于可视缺口已经修复，也没有在本次审核中核实真实模型路由。两项新 GLM READY 仍保持 READY，正式调度状态仍 `SAFE_STOP`。
