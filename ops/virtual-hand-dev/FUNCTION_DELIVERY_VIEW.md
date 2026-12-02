# Neuralife 功能交付视图

本轮以实际源码、SHA、Unity 回执和独立复算裁决。每行关联现有任务，统一状态见 [Blackboard](blackboard.md)。PASS 为本栏门禁通过。PARTIAL 为部分已实现或有范围限制。FAIL 为本栏验证失败。UNVERIFIED 为证据不足。N/A 为本阶段无真机验证要求。

| 功能 | 关联任务 | 独立实现 | 软件测试 | 统一集成 | 自由交互 | 人工验收 | 真机验证 | 当前门禁 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F01 高自由度运动与人体骨架 | GLM-H01-151、GLM-H01-102、GLM-H02-011/021/107/151、GLM-H05-020 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | Elena 双手真实骨架已导出，现有 R18 HandJointLab 支持每侧 15 个屈伸滑条。现有 20 输入通道与骨的独立解剖自由度分别验收。READY 两项补双侧绑定、观测轴角和居中通道 |
| F02 自由物理抓握 | EXT-R19-PHYSICAL-GRASP、CODEX-H08-003、CODEX-H09-001、CODEX-H11-001 | PASS（R19 隔离） | PARTIAL | BLOCKED | PARTIAL | UNVERIFIED | N/A | 抓握、搬运、放开和双向交接有软件物理证据。H08/H11 通过，H09 轻物体采集窗口需修复 |
| F03 主动掌内操作 | EXT-R19-STAGE2-INHAND、GLM-H10-102、DS-H10-021、CODEX-H10-001 | PARTIAL | PARTIAL（开发工作区 11/11） | BLOCKED | UNVERIFIED | UNVERIFIED | N/A | 13.0 mm 平移和约 19°–20° 旋转有固定掌回放记录。17:41 扩展 11/11，仍需干净提交、同物理步幂等及独立复现 |
| F04 统一自由交互环境 | EXT-FREE-HAND-SANDBOX、CODEX-H15-003、CODEX-R19-INTEGRATION-001 | UNVERIFIED | UNVERIFIED | BLOCKED | UNVERIFIED | UNVERIFIED | UNVERIFIED | P0，复用用户现有外部执行者。待统一 SHA 与实际授权输入接线。终验使用未预先编排的合法输入、位姿与顺序 |
| F05 十指虚拟键盘 | GLM-H12-101/102/103/104/151、DS-H12-101/102、CODEX-H12-002 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 键盘几何已验收。GLM 生产接触入口和双拇指终态分开审查。Python/Unity 对拍已释放，HID/视觉/虚拟接触证据独立 |
| F06 虚拟钢琴 | GLM-H12-105、GLM-H12-022 | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | N/A | 已有独立琴键算法和新场景候选，实际 Host 接线、音频/可视反馈、和弦和复按待逐项验收 |
| F07 VR 空间交互 | H03/H04/H07/H13、GLM-H07-103、GLM-H08-022 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 继续源切换、遮挡、接触资格和手指重建，待真实裸手和设备实测 |
| F08 双手装配与复杂工具 | CODEX-H11-001、EXT-R19-STAGE3-BIMANUAL、EXT-R19-STAGE4-TOOLS、EXT-R19-STAGE5-DAILY、GLM-H11-103 | PARTIAL | PARTIAL | BLOCKED | UNVERIFIED | UNVERIFIED | N/A | R19 双向交接通过，装配与可动结构依赖同一自由场。GLM 适配训练任务与反馈 |
| F09 多模态感知及智能控制 | DS-H14-023、DS-H15-023、CODEX-H15-002/003、EXT-R19-STAGE6-DEXTERITY | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | UNVERIFIED | 现有贡献拆分与限位模块部分验收。确认 Composer 实际消费，核验来源、限位、拒绝与反事实 |
| F10 康复任务和游戏适配 | H16/H17、GLM-H11-103、GLM-H17-101/102/103/104/105/115 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 基于真实应用入口、语义和游戏事件。装配和日常训练消费独立专项能力，临床验收另行 |
| F11 真实设备及系统部署 | H03/H04/H07/H13/H18 | PARTIAL | PARTIAL | PARTIAL | UNVERIFIED | UNVERIFIED | UNVERIFIED | 经核验的来源、路由、协议和部署材料作为软件证据。真机需另有设备、权限、版本和实际运行回执 |

生产范围采用 R18 `4a3b32180585f18728c2e25b9f7431be3dfe665c`。隔离物理候选固定为 `885f5a78d4a706ed5f7273a0da03e4af5cdc6223`。最终统一版本待完整门禁。全量任务映射见 [功能与任务索引](state/functional_task_mapping.csv)。验收依据见 [本轮审查](evidence/reviews/post-stage2-20261202/review.md)。
