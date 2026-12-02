# 当前持续执行队列

来源为 Blackboard v1279，共 209 项任务。下表为发布快照，实时领取以 `blackboard.md` 为准。

每个执行会话一次领取一个主任务。继续原任务，再处理 REWORK、READY。不同会话各领不同任务及 worktree。

## READY

| 角色 | 任务规格 | 优先级 | 交付内容 |
| --- | --- | --- | --- |
| GLM | [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json) | P1 | Unity 十指钢琴、和弦、重复敲击 |
| GLM | [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json) | P1 | Qt 推箱子方向映射和真实关卡回放 |
| GLM | [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json) | P1 | Qt 指尖指向、停留与目标选择 |
| GLM | [GLM-H17-105](state/task_specs/GLM-H17-105.v2.json) | P1 | Qt 红绿灯入口，选择和执行分账 |
| GLM | [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json) | P2 | 具身与反馈实验矩阵 |
| DeepSeek | [DS-H07-101](state/task_specs/DS-H07-101.v1.json) | P1 | 跨采样率滤波对照 |
| DeepSeek | [DS-H14-101](state/task_specs/DS-H14-101.v1.json) | P1 | 多模态数据准入和离线复跑 |
| DeepSeek | [DS-H16-101](state/task_specs/DS-H16-101.v1.json) | P2 | 具身量表、计分与许可 |
| DeepSeek | [DS-H18-101](state/task_specs/DS-H18-101.v1.json) | P1 | 一手证据卡与机器校验 |
| Codex | [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json) | P0 | 原生模型调用回执验证 |
| Codex | [CODEX-H08-003](state/task_specs/CODEX-H08-003.v1.json) | P1 | Unity／Python 接触差分验收 |
| Codex | [CODEX-H12-003](state/task_specs/CODEX-H12-003.v1.json) | P0 | HID 实体键盘真值回放 |
| Codex | [CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json) | P1 | 统一键盘验收程序 |
| Codex | [CODEX-H18-020](state/task_specs/CODEX-H18-020.v1.json) | P0 | SDK、资产许可和版本门 |
| Codex | [CODEX-H18-022](state/task_specs/CODEX-H18-022.v1.json) | P0 | 跨引擎规范化数据一致性 |
| Codex | [CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json) | P0 | worktree 和交付证据清单 |
| Codex | [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json) | P1 | Unity／Python 运动学一致性 |
| Codex | [CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json) | P1 | 滤波和追踪稳定性差分 |
| Codex | [CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json) | P1 | 到期停派和任务恢复验证 |

## 正在做、返工和待审

| 状态 | 角色 | 任务规格 | 范围 |
| --- | --- | --- | --- |
| IN_PROGRESS | GLM | [GLM-H10-102](state/task_specs/GLM-H10-102.v1.json) | 掌内连续绝对姿态的旋转增量 |
| IN_PROGRESS | DeepSeek | [DS-H12-101](state/task_specs/DS-H12-101.v1.json) | 悬空逐指触键、邻键消歧与键盘指标 |
| IN_PROGRESS | 用户直派，Codex 代管 | [EXT-R19-PHYSICAL-GRASP](state/task_specs/EXT-R19-PHYSICAL-GRASP.v1.json) | 执行器与物理实验场景，等待可验收提交 |
| REWORK | DeepSeek | [DS-H14-023](state/task_specs/DS-H14-023.v1.json) | 修正融合因果性、门控和指标边界 |
| REWORK | DeepSeek | [DS-H15-023](state/task_specs/DS-H15-023.v1.json) | 低秩留出与逐关节时序限位 |
| REVIEW_PENDING | GLM | [GLM-H12-102](state/task_specs/GLM-H12-102.v1.json) | 双拇指独立 Space 输入及同侧并发 |
| REVIEW_PENDING | GLM | [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json) | 接触资格、帧溯源和终态对账 |
| REVIEW_PENDING | GLM | [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json) | 真实场景的逐指 A–Z 路由 |
| REVIEW_PENDING | GLM | [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json) | Unity 双手追踪、遮挡、高速运动及恢复回放 |

本轮开放 GLM-H07-103、GLM-H12-105 和 GLM-H17-102/103/105。五项各有 v2 规格和独立 worktree。快照中的 READY 分配为 GLM 5、DeepSeek 4、Codex 10。

ACCEPTED 89、READY 19、TODO 83、BLOCKED 1、IN_PROGRESS 3、CANCELLED 8、REVIEW_PENDING 4、REWORK 2。

自动化保持原周期截至 2026-12-03 10:51:17 +08。R19 按干净提交、测试和 H08／H09／H10／H11 门验收。DS-H10-021 等待冻结后的 R19 接触和操作轨迹输入。

实际工作区见 [活跃工作区](ACTIVE_WORKSPACES.md)。审查与开放依据见 [本轮证据](evidence/reviews/hb-20261202-1409.md)。
