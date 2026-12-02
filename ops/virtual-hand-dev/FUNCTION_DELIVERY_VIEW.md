# Neuralife 功能交付视图（F01–F11）

证据截止 2026-12-02 16:24 +08。实时任务状态见 [blackboard.md](blackboard.md)。本视图使用现有任务 ID。

状态用语：`PASS`=有独立证据；`PARTIAL`=部分实现；`FAIL`=证据明确未过；`UNVERIFIED`=没有足够证据；`N/A`=当前阶段不适用。

| 功能 | 关联任务/版本 | 独立实现 | 软件测试 | 统一集成 | 自由交互 | 人工验收 | 真机验证 | 当前裁决与下一门禁 |
|---|---|---|---|---|---|---|---|---|
| F01 高自由度运动与人体骨架 | H01/H02/H03/H05；GLM-H01-151、GLM-H02-011/021、GLM-H05-020 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | Elena 双手、20 通道及部分映射已有；20 通道不能等同 20 个已证实的解剖自由度。继续逐骨骼轴响应、串扰、ROM、速度/加速度和个体化标定。 |
| F02 自由物理抓握 | EXT-R19-PHYSICAL-GRASP `885f5a7` | PASS（隔离候选） | PASS（Unity 回放） | 待准入 | PARTIAL | UNVERIFIED | N/A | 修复提交附定向 XML 34/34，H08 独立复算 2,163 个事件、0 个缺口，两组物理轨迹均闭合。H09/H11 待执行。 |
| F03 主动掌内操作 | EXT-R19-STAGE2-INHAND；GLM-H10-102；DS-H10-021；CODEX-H10-001 | 开发中 | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | N/A | 已在独立分支开发掌内目标控制。固定腕主动平移和旋转、换指及重抓仍缺提交与轨迹。R19 原旋转由回放腕位姿驱动。 |
| F04 统一自由交互环境 | EXT-FREE-HAND-SANDBOX | BLOCKED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 已登记 P0，但等待 F02/F03 和统一集成门；只复用用户现有外部模型会话，不重复启动。 |
| F05 十指虚拟键盘 | GLM-H12-101/102/104；DS-H12-101；CODEX-H12-002 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 双拇指分路和短按测试已通过。H12-101/102 返工项包括真实 Host 入口、拇指早释拒绝和取消后的状态清理。H12-104 等待 HID 证据门。 |
| F06 虚拟钢琴 | GLM-H12-105 | PARTIAL | PARTIAL（8/8 直接类测试） | FAIL | FAIL | UNVERIFIED | N/A | 驱动不是 MonoBehaviour，场景没有生产输入/接触接线、实时键态或 PlayMode，且越权修改既有 asmdef；已退回 REWORK。 |
| F07 VR 空间交互 | H04/H07/H08/H13；GLM-H07-103、GLM-H08-022 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 继续遮挡/延迟/换源、滤波、重定向、接触资格、多指尖 IK；裸手设备入口在硬件条件满足前不得宣称真机通过。 |
| F08 双手装配与复杂工具 | H09/H10/H11；CODEX-H09-001、CODEX-H11-001 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | N/A | 抓握与物权模块已有；R19 H09/H11 专项门已 READY，主动掌内和装配/工具仍待后续阶段。 |
| F09 多模态感知及智能控制 | H14/H15；DS-H14-023、DS-H15-023 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 保留用户意图、辅助、推断和最终输出分离；优先为 FreeHandSandbox 建真实消费者，避免孤立合成实验。 |
| F10 康复任务和游戏适配 | H16/H17；GLM-H17-101/102/103/104/105 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 使用统一虚拟手能力适配；底层依赖不足时明确 BLOCKED，禁止预设动作或伪成功事件绕过。 |
| F11 真实设备及系统部署 | H03/H04/H07/H13/H18 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 生产来源、Epoch、Lost/Recovered 和部署工具已有部分能力；PICO/OpenXR/XR Hands/Ultraleap 等需实际设备与兼容版本验收。 |

## 基线与门禁

- 当前生产基线：`codex/virtual-hand-cycle01-r18-integration@4a3b32180585f18728c2e25b9f7431be3dfe665c`。
- R19 隔离候选为 `codex/virtual-hand-physical-grasp-r19@885f5a78d4a706ed5f7273a0da03e4af5cdc6223`。历史候选与新旧证据见 [R19 本轮审计](evidence/reviews/hb-20261202-1613.md)。
- 第二阶段：`EXT-R19-STAGE2-INHAND` 已登记为现有外部会话的 `IN_PROGRESS` 管理代理；没有干净提交前不得验收。
- 最终准入：H08/H09/H10/H11 门全部通过后，才允许 `CODEX-R19-INTEGRATION-001` 形成新的统一 SHA。
- `MANUAL`、`REPLAY`、`DEVICE`、`INFERENCE`、`ASSISTANCE` 必须保持独立来源；手动或合成输入不得标记为设备实测。
