# READY 扩容与接触契约门复核（2026-12-05 22:35 +08）

## 依据与状态

- canonical Blackboard v2734 起点：248 项，READY 6；在本轮审查及其他执行者并发状态更新后，v2751 为 READY 9、ACCEPTED 164、IN_PROGRESS 2、REVIEW_PENDING 6、TODO 42。
- 本轮通过 Codex 受控网关升版并转 READY：GLM-H08-111（v2）、GLM-H09-110（v2）、GLM-H08-103（v3）、DS-H08-110（v2）。对应网关版本 v2744–v2751，未直接修改 canonical 状态。
- 2026-11-30 开始的正式周期于 2026-12-03 10:51:17 +08 截止；调度器状态 SAFE_STOP。READY 是依赖和任务规格的可执行资格，不构成新周期或模型调用。

## 公共门与独立审查

| ID | 裁决 | 可复核依据 |
| --- | --- | --- |
| CODEX-H08-112 | ACCEPTED，范围仅为区域事件契约 | Unity 2022.3.62f3c1：新契约 7/7，既有接触状态机 20/20，差分契约 12/12；独立 worktree `agent/codex-h08-112-ready-20261205@7a4270c793e6cd42c0899bd015833cf6fee7149c`，证据见该分支 `evidence/CODEX-H08-112/`。旧事件缺 region 仍为 Unknown；对象切换及失追保留前一 episode 的区域及真值。 |
| GLM-H17-110 | REWORK | `StreetCrossingFullBodyBinding.ReadRouterEdge()` 固定返回 null；当前测试直接调用消费者，未覆盖生产接线。网关消息 `MSG-CODEX-GLM-H17-110-EMPTY-ROUTE`。 |
| GLM-H05-104 | REWORK | 场景创建 target/provider 后未把 provider 接入 Router/Host；非序列化的场景绑定在 reload 后失效。网关消息 `MSG-CODEX-GLM-H05-104-NO-LIVE-ROUTE`。 |

## 新 READY 工作区

| 任务 | 优先级 | 干净分支与 SHA | 已纳入的验收前置 |
| --- | --- | --- | --- |
| GLM-H08-111 | P0 | `agent/glm-h08-111-push-slide@0d33aeb72fb56f4f23156d0978a8038aab2aa8ef` | H08-110 press/poke + H08-112 region contract |
| GLM-H09-110 | P0 | `agent/glm-h09-110-geometric-policy@4216ff700329525085e913f9b5db356dd705746e` | H08-101/102/112 + H09-101 geometry |
| GLM-H08-103 | P1 | `agent/glm-h08-103-region-overlay@87f3b1eae76a626dca8c597aa08774caa7047bdc` | H08-101/102/112 |
| DS-H08-110 | P1 | `agent/luna-h08-110-contact-geometry@1df9960e88ee5e5016bcb22793fee48a4031c0df` | BCI-Game research worktree has DS-H08-001/022; Unity region contract is read-only comparison source |

All four worktrees were checked clean. GLM-H09-110's source branch merges accepted H08-102 and H09-101 without conflicts. Branches do not modify public control owners in this management turn. `DS-H08-110` retains DeepSeek historical ownership and Luna planned executor; there is no claimed Luna call or result.

## Remaining TODO gates

- `GLM-H06-121`: dependency string lists `CODEX-H06-120 TODO` and `EXT-FREE-HAND-SANDBOX BLOCKED` (plus accepted H06-110/111/120); not READY. Its semicolon-joined dependency field needs normalization during later spec revision.
- `CODEX-H02-110`: needs a real integrated IK provider and frozen DemoController single-writer window; H05-104 is in REWORK. Merely having earlier listed dependencies ACCEPTED is insufficient for three live control modes.
- `GLM-H12-022`: overlaps existing keyboard consumer; unique production responsibility and accepted dependency head must be chosen before release.
- `GLM-H13-020`: XRI package/source is unavailable in current project; `GLM-H18-106`: robot target and mapping not frozen.
- `GLM-H14-102` and `GLM-H16-103`: assistive-device/eye-tracking line is deferred by the user.
- `CODEX-H18-102/103` and `CODEX-S01-001`: source/permission freeze absent; S01 includes eye input, currently deferred.
- Other TODO tasks have at least one unaccepted dependency. No task was promoted merely to raise the count.

## Next execution order

GLM: H08-111, H09-110, H08-103 after current in-progress/REWORK ownership checks. Luna: existing P0 DS-H02-110/DS-H06-110, then DS-H08-110 and other already READY research tasks. Each session holds one main task; accepted dependencies do not authorize bypassing SAFE_STOP or the public file ownership gate.
