# 当前持续执行队列（cycle02）

更新：2026-12-03 10:14 ｜ Blackboard 版本 1998（任务 220，消息 424）｜ 周期 cycle02（预算 0，授权来源=用户 2026-12-03 直接指令）

READY 仅表示规格与依赖已冻结，可执行；TODO 不得自动领取。

## Codex（验收与整合 · P0 优先序）

| 顺序 | ID | 状态 | 内容 |
|---|---:|---|---|
| 1 | EXT-R19-STAGE2-INHAND | REVIEW_PENDING | 独立复跑 d4b1692 五项标准（同 Host 物理步单提交、20 修订单次限速、duplicate no-op、Transfer/Rebase/Composition/Release 清 pending、新持有者新物理步）后裁决 |
| 2 | CODEX-H15-003 | ACCEPTED→候选登记 | 独立验收 32812d3（补 EditMode/PlayMode XML、左右手/手腕控制、source/epoch/revision/timestamp、revoke/loss/recovery、DEVICE 抢占、单写入、软件输入不伪装 DEVICE） |
| 3 | CODEX-R19-INTEGRATION-001 | READY | 审查 R20 整合分支 codex/virtual-hand-r20-demo-integration（独立整合模型执行；基线 d4b1692；合并 32812d3，可选 327fe92） |
| 4 | CODEX-H08-001 系列 | 按 SHA 触发 | 最终统一 SHA 上运行 H08 |
| 5 | CODEX-H09-001 / CODEX-H11-001 | 按 SHA 触发 | H09、H11 |
| 6 | CODEX-H10-001 | BLOCKED | H10（Stage 2 ACCEPTED 后解锁） |
| 7 | 单 Host/Router/FSM/Coordinator/Executor 审计 | — | R20 整合审计 |
| 8 | NeuralifeDemoHub 验收 → 解锁 EXT-FREE-HAND-SANDBOX | BLOCKED/P0 | FreeHandSandbox 保持 BLOCKED，不得因 DemoHub 出现即标完成 |

## GLM（持续开发 · 冻结公共运行时只读）

| 顺序 | ID | 状态 | 内容 |
|---|---:|---|---|
| 1 | GLM-H12-101 | P0 | 真正逐指键盘：十根独立指尖、独立 finger identity、逐指 Down/Hold/Up、多指并发、左右拇指空格、旧 epoch/ticket 拒绝；经冻结消费者接口输出，不改 Host/Router |
| 2 | GLM-H12-105 | P1 | 钢琴：使用同一逐指输入接口 |
| 3 | GLM-H07-103 / GLM-H08-022 | P1 | 追踪与接触：不建立第二套 FSM |
| 4 | H17 系列 | P1/P2 | Qt 游戏与应用真实入口返工；需改公共文件时标 HOLD 等待 Codex 接口 |

## DeepSeek（独立算法与评价）

| 顺序 | 内容 |
|---:|---|
| 1 | 独立复算 Stage 2 同一步 commit 数量 |
| 2 | 掌内平移、旋转、滑移与换指评价 |
| 3 | Unity/Python 一致性 |
| 4 | 键盘误触、漏触和邻键消歧 |
| 5 | 多模态和共享控制算法；故障注入；R20 最终轨迹独立验证 |

DeepSeek 不直接修改 Unity 公共运行时或物理执行器。

## 统计

{"ACCEPTED": 134, "BLOCKED": 9, "CANCELLED": 8, "IN_PROGRESS": 2, "READY": 15, "REVIEW_PENDING": 10, "REWORK": 2, "TODO": 40}
