# Neuralife 长期任务索引

当前机器事实源：`state/long_term_task_index.json`（schema 2，Blackboard v1234）。该索引覆盖全部209项任务及其209份活动不可变规格；旧规格版本继续保留但不重复计数。校验结果为缺失规格0、缺失依赖0、依赖环0、非终态任务引用CANCELLED依赖0。当前状态为ACCEPTED 87、READY 17、REWORK 4、REVIEW_PENDING 3、IN_PROGRESS 1、BLOCKED 1、CANCELLED 8、TODO 88。

R19新增 `EXT-R19-PHYSICAL-GRASP` 与 `CODEX-R19-INTEGRATION-001`；七项被外部物理专项完全覆盖的旧GLM任务保留历史并标记CANCELLED。`CODEX-H09/H10/H11-001`、R19最终集成门以及受影响的 `GLM-H11-103/H12-022/H17-115/H18-105` 均已升级到spec v2，机器依赖不再指向这些取消任务。当前可执行顺序见 `CURRENT_READY_QUEUE.md`，R19映射见 `R19_TASK_REALLOCATION.md`，全部依赖边见 `state/long_term_dependency_edges.csv`。

下列正文保留原v112扩展的86项远期候选人类可读清单；它不是当前完整状态投影，也不得覆盖上述209项机器索引。

## v112扩展候选（历史保留）

- 来源 SHA-256：`1facafb0d045e4444e376a1bdba9f9aea4ec2e1cce9ca1a6366805708b043784`
- 新增候选：86（GLM 75 / DeepSeek 7 / Codex 4）
- 全部以 TODO/PROPOSED 登记；进入 READY 前必须消除 `PLANNED-FREEZE`。

## H01

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H01-101 | glm | P0 | GLM-H01-021 | 导出Elena及独立手部真实骨架、bind pose、局部轴、左右侧、缩放和资产清单 |
| GLM-H01-102 | glm | P0 | NONE | 实现左右手独立骨骼映射及轴向校正配置 |
| GLM-H01-103 | glm | P1 | NONE | 修复手指蒙皮、掌腕接缝和异常网格拉伸 |
| GLM-H01-104 | glm | P1 | NONE | 手长、掌宽、指长及骨段个体标定与持久化 |

## H02

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H02-101 | glm | P0 | GLM-H02-011 | 四指MCP屈伸与外展内收独立驱动 |
| GLM-H02-102 | glm | P0 | GLM-H02-011 | 四指PIP独立屈伸驱动 |
| GLM-H02-103 | glm | P0 | GLM-H02-011 | 四指DIP独立屈伸及可配置耦合回退 |
| GLM-H02-104 | glm | P0 | GLM-H02-011 | 拇指CMC/MCP/IP、对掌、复位及拇指到四指触达 |
| GLM-H02-105 | glm | P0 | NONE | 全手高维关节姿态驱动通道；20D仅作为兼容输入 |
| GLM-H02-106 | glm | P1 | NONE | 个体ROM、自然耦合、速度/加速度限制和不可达诊断 |
| GLM-H02-107 | glm | P0 | NONE | Hand Joint Lab：每关节滑条、实时角度/轴向、逐指动作测试 |

## H03

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H03-101 | glm | P0 | GLM-H03-020 | PICO/OpenXR实际子系统、权限、SDK及包版本接通 |
| GLM-H03-102 | glm | P0 | NONE | 双手真机采集与关节支持率、频率、失追、侧别诊断 |
| GLM-H03-103 | glm | P1 | NONE | 设备重定位、暂停恢复、手交叉及Provider重新连接 |

## H04

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H04-101 | glm | P1 | NONE | 合规轻量视觉姿态模型的实时推理适配和运行时降级 |
| GLM-H04-102 | glm | P1 | NONE | 遮挡重建结果接入显示层，保留关节级不确定性 |
| DS-H04-101 | deepseek | P1 | NONE | 真实双手、逐指、手物数据候选及合规转换脚本 |

## H05

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H05-101 | glm | P0 | NONE | 基于真实骨架的关节旋转重定向，绑定姿态与局部轴补偿 |
| GLM-H05-102 | glm | P1 | NONE | 多指尖IK实时移植、固定骨长及不可达回退 |
| GLM-H05-103 | glm | P1 | NONE | 不同手型和人体骨架的可配置重定向测试 |

## H06

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H06-101 | glm | P0 | GLM-H06-020 | 腕位姿、腕屈伸/桡尺偏与前臂旋前旋后分离 |
| GLM-H06-102 | glm | P0 | GLM-H06-020 | 肩肘腕固定段长、肘极向量及可达范围 |
| GLM-H06-103 | glm | P1 | NONE | Game03长臂、腕错位及坐站/镜像回归 |
| GLM-H06-104 | glm | P1 | NONE | 第一人称完整身体、袖口和身体/相机穿插修复 |

## H07

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H07-101 | glm | P1 | NONE | Unity实时One Euro/Kalman候选滤波及参数调试 |
| GLM-H07-102 | glm | P0 | NONE | 失追取消、恢复门控、冻结时间及事件重置 |
| GLM-H07-103 | glm | P1 | NONE | Tracking Lab：交叉遮挡、高速运动和长时稳定性 |
| DS-H07-101 | deepseek | P1 | NONE | Kalman基线及滤波参数跨采样率对照 |

## H08

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H08-101 | glm | P0 | GLM-H08-021 | 指尖、指腹、手掌及分指碰撞代理的几何标定 |
| GLM-H08-102 | glm | P0 | GLM-H08-021 | 十指接触的空间/时间迟滞、多指并发和相邻指误触处理 |
| GLM-H08-103 | glm | P1 | NONE | Contact Lab：不同形状、穿透、粘滞、弹飞及释放 |

## H09

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H09-101 | glm | P1 | GLM-H09-022 | 实现拇食/多指捏取、三指、侧捏和圆柱/球形/钩状抓握场景 |
| GLM-H09-102 | glm | P1 | GLM-H09-021 | 抓握时约束、摩擦、惯性、滑移和掉落的仿真处理 |
| GLM-H09-103 | glm | P1 | NONE | 动态抓握切换、工具握持、杠杆与旋钮交互 |

## H10

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H10-101 | glm | P2 | GLM-H10-020 | 指尖与掌之间平移、指间传递 |
| GLM-H10-102 | glm | P2 | GLM-H10-020 | 单手球体/圆柱旋转和翻转 |
| GLM-H10-103 | glm | P2 | GLM-H10-021 | 换指、finger gaiting、重抓和失败恢复 |

## H11

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H11-101 | glm | P1 | GLM-H11-021 | 双手交接、稳定手/操作手分账 |
| GLM-H11-102 | glm | P1 | NONE | 双手共同搬运、对称/反对称及交替运动 |
| GLM-H11-103 | glm | P2 | NONE | 开盖、拼装、插接及双手角色切换场景 |

## H12

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H12-101 | glm | P0 | GLM-H12-020 | Keyboard Lab：A–Z键位几何、指尖位置映射及文本组件 |
| GLM-H12-102 | glm | P0 | GLM-H12-020 | 十指输入覆盖、同手/双手连续按压、多指冲突处理 |
| GLM-H12-103 | glm | P1 | NONE | 空格、退格、Shift、Enter、长按和组合键 |
| GLM-H12-104 | glm | P1 | NONE | HID同步与独立触键指标签采集工具 |
| GLM-H12-105 | glm | P1 | NONE | 钢琴与多指和弦、节律连续敲击 |
| DS-H12-101 | deepseek | P0 | NONE | 悬空按键候选算法：指尖速度/方向/深度、个体阈值、邻键混淆 |

## H13

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H13-101 | glm | P0 | NONE | VR空间键盘定位、尺寸、倾角与个人校准 |
| GLM-H13-102 | glm | P0 | NONE | 无实体支撑的悬空键盘按压方向、深度、抬起与防穿越 |
| GLM-H13-103 | glm | P1 | NONE | VR裸手端的真机A–Z、连续文本、手掌漂移和遮挡验收 |
| GLM-H13-104 | glm | P1 | NONE | 近场抓取、拖动、旋转、UI点按与远场输入模式切换 |

## H14

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H14-101 | glm | P1 | NONE | 接入已验收离线EEG/EMG解码器及低维意图显示 |
| GLM-H14-102 | glm | P2 | NONE | 可用IMU、手套和视觉输入适配及多流失联降级 |
| DS-H14-101 | deepseek | P1 | NONE | 已有EEG数据真实复跑及EMG回归；置换、CI、跨会话/被试 |

## H15

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H15-101 | glm | P1 | NONE | 用户自主/按需辅助/全辅助模式及停止和否决 |
| GLM-H15-102 | glm | P2 | NONE | 低维意图生成动作接入，显示和事件权限独立 |

## H16

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H16-101 | glm | P1 | NONE | 视觉和声音反馈、延迟/抖动/空间偏移实验参数 |
| GLM-H16-102 | glm | P2 | NONE | 镜像、推断、实测及不同辅助条件的具身测试场 |
| GLM-H16-103 | glm | P2 | NONE | 可用触觉设备适配、空接收端及FES接口安全隔离 |
| DS-H16-101 | deepseek | P2 | NONE | 2021/2025具身问卷及中文量表、临床证据专项补证 |

## H17

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H17-101 | glm | P1 | NONE | Qt hanoi抓取抬升放置、双手协作与事件日志 |
| GLM-H17-102 | glm | P1 | NONE | Qt sokoban方向/推动映射、推箱事件及来源 |
| GLM-H17-103 | glm | P1 | NONE | Qt pointer指尖指向、悬停与目标选择 |
| GLM-H17-104 | glm | P1 | NONE | Qt claw手部开合、二维移动与夹取 |
| GLM-H17-105 | glm | P1 | NONE | Qt traffic判断、按压、方向控制及反应时记录 |
| GLM-H17-106 | glm | P2 | NONE | Qt luban双手旋转、稳定、对位与插接 |
| GLM-H17-107 | glm | P1 | NONE | Qt rhythm逐指敲击、双手节律及音频时钟对齐 |
| GLM-H17-108 | glm | P1 | NONE | Unity Game01-Sokoban手部推进/指向及适配器 |
| GLM-H17-109 | glm | P1 | NONE | Unity Game02-ClawMachine腕部连续轴、开合抓放 |
| GLM-H17-110 | glm | P1 | NONE | Unity Game03-StreetCrossing手部操作与判断/移动解耦 |
| GLM-H17-111 | glm | P1 | NONE | Game01-Integration同步公共适配器并单独构建回归 |
| GLM-H17-112 | glm | P1 | NONE | Game03-Integration同步手部及事件接口并回归 |
| GLM-H17-113 | glm | P1 | NONE | Game03-Repair差异审计、选择性同步及视觉回归 |
| GLM-H17-114 | glm | P0 | NONE | Game04整合Hand Joint/Contact/Keyboard等标准能力场景 |
| GLM-H17-115 | glm | P2 | NONE | 日常功能范式：开盖、旋钮、工具、魔方及物品整理 |

## H18

| ID | 负责人 | 优先级 | 父任务 | 内容 |
|---|---|---|---|---|
| GLM-H18-101 | glm | P0 | NONE | Unity录制/回放工具与来源/authority/错误可视化 |
| GLM-H18-102 | glm | P1 | NONE | 跨进程Qt/Unity数据桥接、乱序重连与安全降级 |
| GLM-H18-103 | glm | P1 | NONE | 桌面、PCVR、PICO APK的构建矩阵及版本记录 |
| GLM-H18-104 | glm | P1 | NONE | CPU/GPU/GC、帧率、端到端延迟及长时压力监测 |
| GLM-H18-105 | glm | P2 | NONE | 手物轨迹、接触、物体状态及来源导出接口 |
| GLM-H18-106 | glm | P2 | NONE | 机器人灵巧手仿真重定向接口与安全限位 |
| DS-H18-101 | deepseek | P1 | NONE | R3核心论文30张全文卡与数据库回填、DOI/分区/证据核对 |
| DS-H18-102 | deepseek | P2 | NONE | 人体手到灵巧手仿真重定向、接触及轨迹导出基准 |
| CODEX-H18-101 | codex | P0 | NONE | 修复中央调度器真实调用、心跳、原生任务去重与崩溃恢复 |
| CODEX-H18-102 | codex | P0 | NONE | Blackboard区域权限、状态一致性、DS独立消息及并发写入复验 |
| CODEX-H18-103 | codex | P0 | NONE | Chrome高思考交互实际闭环、指定模型路由及下一任务派发 |
| CODEX-H18-104 | codex | P0 | NONE | 全量任务依赖消环、父子统计与真实能力验收规范修订 |

## R19 增量索引 · 2026-12-02

> v112原86项索引保持不可变历史。本节只登记R19新增控制面任务与对旧任务的替代关系；实时状态以Blackboard为准。

| ID | 控制面 owner | 优先级 | 父任务 | 当前范围 | 依赖/关系 |
|---|---|---|---|---|---|
| EXT-R19-PHYSICAL-GRASP | codex（代管外部执行者） | P0 | NONE | 唯一Rigidbody抓握、搬运、旋转、释放/掉落、交接、失追撤销及PhysicalGraspLab | R18@4a3b321和已验收H08–H11基础；实际模型/会话UNVERIFIED |
| CODEX-R19-INTEGRATION-001 | codex | P0 | EXT-R19-PHYSICAL-GRASP | commit准入、共享文件裁决、端到端和回归验收 | EXT-R19 REVIEW_PENDING/ACCEPTED、CODEX-H08-003 ACCEPTED |

替代关系：EXT-R19取代但不“完成”`GLM-H09-021/022/103`、`GLM-H10-020/021`、`GLM-H11-021/102`；这些历史项已CANCELLED。`CODEX-H09-001/H10-001/H11-001`保留为细分验收门。完整映射见 `R19_TASK_REALLOCATION.md`，功能视图见 `FUNCTION_DELIVERY_VIEW.md`。
