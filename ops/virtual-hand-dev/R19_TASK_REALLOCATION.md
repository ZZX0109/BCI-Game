# R19、第二阶段与持续任务重分配

证据截止：2026-12-02 15:53 +08。控制面操作前快照为 Blackboard v1353；实时状态见 [blackboard.md](blackboard.md)。

## 1. 实际核验结论

| 对象 | 实际证据 | 裁决 |
|---|---|---|
| R18 生产基线 | `codex/virtual-hand-cycle01-r18-integration@4a3b32180585f18728c2e25b9f7431be3dfe665c`，远端一致 | 保持生产基线 |
| R19 隔离物理抓握 | `codex/virtual-hand-physical-grasp-r19@7f20dc4b0a6f21b429d3d7a3f2ec8a5825788f7a`；提交证据 23/23 | 隔离候选通过，尚未统一准入 |
| R19 H08 差分 | CODEX-H08-003 `23c34f5f9c019699c9bff5ad1f1a7d23e6408813`；12/12 比较器测试；对 12 条已提交轨迹审计发现 3 个 `missing_contact_mirror`，命令退出 1 | 差分工具验收，R19 已提交轨迹未过 H08 |
| R19 脏修复 | Contact 定向 12/12；生产场景 PlayMode 1/2，MassFrictionComparison 三流未闭合；工作树仍有未提交修改 | 不接纳、不覆盖，等待原会话形成干净提交并修复失败 |
| 第二阶段主动掌内操作 | 未发现独立 commit、场景、固定腕主动平移/旋转、换指/重抓轨迹或测试回执 | `UNVERIFIED`，登记 `EXT-R19-STAGE2-INHAND` 为 IN_PROGRESS，不提前验收 |
| FreeHandSandbox | 尚无实现；用户已由同一外部模型路线负责 | 登记 `EXT-FREE-HAND-SANDBOX` P0/BLOCKED，禁止重复启动会话 |

R19 已有旋转由 `REPLAY` 腕旋转驱动，不能作为“手腕基本固定、由手指主动驱动物体旋转”的证据。所有轨迹必须同时标明命令源与物理执行源。

## 2. 新的准入顺序

1. 外部模型完成 `EXT-R19-STAGE2-INHAND`，提交固定腕主动平移、手指驱动旋转、指间传递、换指、重抓、失败恢复和来源标记。
2. `CODEX-H08-003` 已验收差分工具；R19 修复提交必须重新通过接触镜像差分。
3. `CODEX-H09-001`、`CODEX-H10-001`、`CODEX-H11-001` 分别验证物理抓握、主动掌内运动归因和双手交接/所有权。
4. `CODEX-R19-INTEGRATION-001` 仅在全部门通过后形成统一集成 SHA；旧实验场景和原始证据保留。
5. `EXT-FREE-HAND-SANDBOX` 再进入执行，复用唯一 Host/Router/Rig/Contact/Grasp/Physics 所有权。

## 3. GLM 队列

- 当前主项：`GLM-H12-102`。
- 高优先级返工顺序：`GLM-H12-101` → `GLM-H12-105` → `GLM-H08-022` → `GLM-H07-103` → `GLM-H10-102` → `GLM-H17-102`。
- READY 储备：`GLM-H17-101`、`GLM-H17-103`、`GLM-H17-104`、`GLM-H17-105`、`GLM-H16-102`。
- 重点：键盘/钢琴必须走生产输入与接触闭环；运动验收看实际骨骼轴及串扰；不得修改 R19 物理层或建立第二套 Router/Host。

## 4. DeepSeek 队列

- READY 主项：`DS-H10-021`；可基于已验收 R19 数据开发接触模式规划与固定语料，但对主动掌内效果的最终评价等待 Stage 2 真轨迹。
- 返工重点：`DS-H12-101`、`DS-H07-101`、`DS-H14-023`、`DS-H15-023`、`DS-H14-101`、`DS-H18-101`、`DS-H16-101`。
- 只交付算法、语料、实验、Unity 移植说明和独立审查；不重复 Unity 物理执行层。

## 5. Codex 队列

- 已完成：`CODEX-H08-003` 差分门。
- 已释放：`CODEX-H09-001`、`CODEX-H11-001`；使用从 R19 干净 SHA 创建的隔离 worktree。
- 阻塞：`CODEX-H10-001` 等待 Stage 2 干净提交；`CODEX-R19-INTEGRATION-001` 等待 H08/H09/H10/H11 全部通过。
- 其他 READY：`CODEX-H18-026`、`CODEX-H18-028`、`CODEX-H05-002`、`CODEX-H07-002`、`CODEX-H12-002`、`CODEX-H18-027`。

## 6. 周期和权限

- 正式周期仍为 `2026-11-30 10:51:17 +08` 至 `2026-12-03 10:51:17 +08`，不重置、不延长，新增预算为 0。
- 每个会话一个主任务；遇阻后保存状态并领取另一个合法 READY，不得自行释放 TODO。
- 所有状态通过 `bin/blackboardctl.py` 及角色网关修改；已验收历史不改写，重合任务使用版本化规格和依赖替代关系。
