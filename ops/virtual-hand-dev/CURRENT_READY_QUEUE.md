# 当前持续执行队列

Blackboard v1380 快照，211 项任务。实时领取依据为 [blackboard.md](blackboard.md)。每个会话同时处理一个主任务，顺序为自身 `IN_PROGRESS → REWORK → READY`；`TODO` 不可自行释放。

## GLM

当前主任务 [GLM-H17-101](state/task_specs/GLM-H17-101.v2.json)（P1，IN_PROGRESS）。

返工顺序：

1. [GLM-H12-101](state/task_specs/GLM-H12-101.v1.json)、[GLM-H12-102](state/task_specs/GLM-H12-102.v1.json)（P0）补真实 Host 的接触入口、拒绝逆序拇指终态，并清理取消后所有通道。
2. [GLM-H12-105](state/task_specs/GLM-H12-105.v2.json)（P1）补可执行钢琴场景、事件入口、视觉/音频及 PlayMode。
3. [GLM-H08-022](state/task_specs/GLM-H08-022.v1.json)（P1）在正常 Host 路径绑定必要关节和帧身份，闭合事件保留 Down 身份。
4. [GLM-H07-103](state/task_specs/GLM-H07-103.v2.json)（P1）补 TrackingLab 场景、长轨迹和可复算的恢复/串扰统计。
5. [GLM-H17-102](state/task_specs/GLM-H17-102.v2.json)（P1）补 Sokoban 带来源和时序的适配器回放。
6. [GLM-H10-102](state/task_specs/GLM-H10-102.v1.json)（P2）补实际初始姿态和摆动/扭转分离。

READY 储备：

- [GLM-H17-103](state/task_specs/GLM-H17-103.v2.json)、[GLM-H17-104](state/task_specs/GLM-H17-104.v2.json)、[GLM-H17-105](state/task_specs/GLM-H17-105.v2.json)（P1）。
- [GLM-H16-102](state/task_specs/GLM-H16-102.v1.json)（P2）。

`GLM-H12-104`、`GLM-H18-102` 保持 BLOCKED。GLM 不修改 R19 物理执行层，不创建第二套 Host、Router、Rig、Contact 或物权系统。

## DeepSeek

当前主任务：[DS-H15-023](state/task_specs/DS-H15-023.v1.json)（P1，IN_PROGRESS）— 显式低秩、多算法留出、逐关节时序约束和重复时间戳拒绝；固定会话已在 v1360 合法领取。

优先返工：

1. [DS-H12-101](state/task_specs/DS-H12-101.v1.json)（P0）— 有界键体、来源资格、终止记账和独立混淆分母。
2. [DS-H07-101](state/task_specs/DS-H07-101.v1.json)（P1）— 每轴状态/协方差、gap lineage 与有效真值。
3. [DS-H14-101](state/task_specs/DS-H14-101.v1.json)（P1）— 真实固定数据绑定及严格跨被试分组。
4. [DS-H18-101](state/task_specs/DS-H18-101.v1.json)（P1）— 拒绝重复/冲突 ID，补 30 条真实文献核对。
5. [DS-H14-023](state/task_specs/DS-H14-023.v1.json)、[DS-H16-101](state/task_specs/DS-H16-101.v1.json)（P2）。

READY 储备： [DS-H10-021](state/task_specs/DS-H10-021.v2.json)（P2）— 接触模式图、掌内平移/旋转、换指和重抓规划。可先基于 R19 已验收数据开发算法和固定语料；对主动掌内效果的最终结论必须等待 `EXT-R19-STAGE2-INHAND` 真实轨迹。

## Codex 与外部专项

- 外部现有会话： [EXT-R19-STAGE2-INHAND](state/task_specs/EXT-R19-STAGE2-INHAND.v2.json) P0/IN_PROGRESS；不重复启动。当前无可验收 Stage 2 SHA。
- FreeHandSandbox： [EXT-FREE-HAND-SANDBOX](state/task_specs/EXT-FREE-HAND-SANDBOX.v1.json) P0/BLOCKED，等待 Stage 2 与统一集成。
- READY P0： [CODEX-H18-026](state/task_specs/CODEX-H18-026.v1.json)、[CODEX-H18-028](state/task_specs/CODEX-H18-028.v1.json)。
- READY P1： [CODEX-H05-002](state/task_specs/CODEX-H05-002.v1.json)、[CODEX-H07-002](state/task_specs/CODEX-H07-002.v1.json)、[CODEX-H09-001](state/task_specs/CODEX-H09-001.v2.json)、[CODEX-H11-001](state/task_specs/CODEX-H11-001.v2.json)、[CODEX-H12-002](state/task_specs/CODEX-H12-002.v1.json)、[CODEX-H18-027](state/task_specs/CODEX-H18-027.v1.json)。
- BLOCKED： [CODEX-H10-001](state/task_specs/CODEX-H10-001.v3.json) 等 Stage 2；[CODEX-R19-INTEGRATION-001](state/task_specs/CODEX-R19-INTEGRATION-001.v4.json) 等 H08/H09/H10/H11 全部通过；`CODEX-H18-101` 等 H18-026。

## 汇总

- 状态：ACCEPTED 94、BLOCKED 6、CANCELLED 8、IN_PROGRESS 3、READY 13、REWORK 13、TODO 74。
- READY：GLM 4、DeepSeek 1、Codex 8。未释放的候选及前置门见 [16:13 巡检](evidence/reviews/hb-20261202-1613.md)。
- 当前统一生产基线为 R18 `4a3b32180585f18728c2e25b9f7431be3dfe665c`。R19 `885f5a78d4a706ed5f7273a0da03e4af5cdc6223` 为隔离候选，H08 通过。
- 正式周期截止仍为 `2026-12-03 10:51:17 +08`，不自动延长，新增预算 0。
