# 当前持续执行队列

Blackboard v1340 快照，209 项任务。实时领取依据为 [blackboard.md](blackboard.md)。每个会话同时处理一个主任务，按 IN_PROGRESS → REWORK → READY 执行。

## READY

GLM 5 项、DeepSeek 1 项、Codex 6 项。GLM 和 DeepSeek 的候选共 6 项。

| 角色 | 任务规格 | 优先级 | 交付目标 |
| --- | --- | --- | --- |
| GLM | [GLM-H17-101](state/task_specs/GLM-H17-101.v2.json) | P1 | Qt 汉诺塔双手分工、取盘和放置适配 |
| GLM | [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | P1 | Qt Pointer 指尖指向、停留与目标选择的端到端回放 |
| GLM | [GLM-H17-104](state/task_specs/GLM-H17-104.v2.json) | P1 | Qt 抓娃娃机二维定位、捏合确认与状态证据 |
| GLM | [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | P1 | Qt Traffic 分离选择、手部执行和反应时间的交互回放 |
| GLM | [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | P2 | 镜像、推断、实测及不同辅助条件的具身测试场 |
| DeepSeek | [DS-H10-021](state/task_specs/DS-H10-021.v2.json) | P2 | 基于接触模式图的掌内旋转、平移、换指和重抓规划 |
| Codex | [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | P0 | Implement a redacted receipt verifier joining native model route, session, task, commit, tests, time and Blackboard transition. |
| Codex | [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | P0 | Implement a task-to-worktree commit admission manifest preventing overlapping writes and unauthorized integration. |
| Codex | [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | P1 | Build a parity runner that compares Unity outputs against DS golden fixtures with defined float tolerances. |
| Codex | [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | P1 | Implement a grouped stability checkpoint comparing Unity filtering with accepted research oracles. |
| Codex | [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | P1 | Provide one CLI that computes unified metrics and emits reproducible JSON/Markdown acceptance reports. |
| Codex | [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | P1 | Implement an isolated sandbox drill for deadline stop, lock release, checkpoint preservation and idempotent recovery. |

## 进行中、返工和待审

| 状态 | 角色 | 任务规格 | 目标 |
| --- | --- | --- | --- |
| REWORK | GLM | [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | Keyboard Lab：A–Z键位几何、指尖位置映射及文本组件 |
| REWORK | GLM | [GLM-H12-102](state/task_specs/GLM-H12-102.v1.json) | 十指输入覆盖、同手/双手连续按压、多指冲突处理 |
| REWORK | GLM | [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | Unity TrackingLab，回放双手交叉遮挡、高速切换和长序列 |
| REWORK | GLM | [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | Implement contact eligibility separation, necessary-joint masks and a replayable one-terminal-per-episode evidence log. |
| REWORK | GLM | [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | Qt Sokoban 虚拟手方向适配和真实关卡回放 |
| REWORK | GLM | [GLM-H10-102](state/task_specs/GLM-H10-102.v1.json) | 单手球体/圆柱旋转和翻转 |
| REVIEW_PENDING | GLM | [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | Unity VirtualPianoLab，十指和弦、重复敲击与逐键反馈 |
| REWORK | DeepSeek | [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | 悬空按键候选算法：指尖速度/方向/深度、个体阈值、邻键混淆 |
| REWORK | DeepSeek | [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | Kalman基线及滤波参数跨采样率对照 |
| REWORK | DeepSeek | [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | 已有EEG数据真实复跑及EMG回归；置换、CI、跨会话/被试 |
| REWORK | DeepSeek | [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | Implement deterministic PCA, NMF and linear autoregressive latent motion baselines under kinematic constraints. |
| REWORK | DeepSeek | [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | R3核心论文30张全文卡与数据库回填、DOI/分区/证据核对 |
| REWORK | DeepSeek | [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | Implement early, late and confidence-gated multimodal fusion with dropout and asynchronous latency evaluation. |
| REWORK | DeepSeek | [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | 2021/2025具身问卷及中文量表、临床证据专项补证 |
| IN_PROGRESS | Codex | [CODEX-H08-003](state/task_specs/CODEX-H08-003.v1.json) | Build an independent differential gate comparing Unity canonical-frame contact traces with the accepted DeepSeek event oracle. |

本轮接通 `GLM-H17-101` 汉诺塔、`GLM-H17-104` 抓娃娃机和 `DS-H10-021` 离线掌内重抓算法的规格与 worktree。R19 的 Unity 软件物理候选已验收，生产整合仍按独立的 H08/H09/H10/H11 及 R19 最终准入顺序。

`GLM-H12-104` 与 `GLM-H18-102` 等待 HID 和跨语言校验器修正。参见[本轮证据](evidence/reviews/hb-20261202-1517.md)与[校验器修正草案](task_batches/hb-20261202-1517/CODEX-H18-029.v1.json)。

ACCEPTED 93、BLOCKED 3、CANCELLED 8、IN_PROGRESS 1、READY 12、REVIEW_PENDING 1、REWORK 13、TODO 78。依赖环、缺失依赖、READY 工作区违规均为 0。周期截止仍为 2026-12-03 10:51:17 +08:00。
