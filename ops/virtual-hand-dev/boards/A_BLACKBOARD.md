# A · 虚拟人体 Blackboard

> 由唯一共享任务源 ../blackboard.md 生成；本文件是只读视图。状态和领取必须通过原角色网关写入共享 Blackboard。

- 源版本：v2346；源 SHA-256：`59092f7bc425f278242ab9e4165c950f04cbed3cb9897b41bb91b034135a7278`。
- 方向开放状态：**CURRENT_DEVELOPMENT_FOCUS**。PAUSED_BY_USER 禁止 READY 登记及领取；共享黑板正式周期门禁仍独立生效。
- 本方向正式任务：241；ACCEPTED 145, IN_PROGRESS 2, REVIEW_PENDING 8, REWORK 6, READY 7, TODO 52, BLOCKED 10, PAUSED 3, CANCELLED 8。
- 模块规划不是任务登记或功能验收；未进入正式任务池的模块不能自动领取。

## 开发对象与归口

继承现有 H01–H18 全部历史任务，以虚拟手为起点完成上肢、自由抓取和康复训练；为后续虚拟轮椅和机械臂协作保留人体动作、目标与控制接口，不在 A 中重复开发设备本体。

**代码归口：** 现有 Unity/Game04-VirtualHand、Qt 游戏和研究代码按 H01–H18 原任务及 PUBLIC_FILE_OWNERSHIP.md 归口；本视图不复制任务或改写历史验收。

**算法任务：** 人体运动学、姿态重建、IK、接触、抓握、共享控制及训练评价；验证软件、设备与人体证据等级。

**应用场景：** 当前：FreeHandSandbox、十指键盘、钢琴、ADL、上肢到达抓取及康复游戏。后续对接目标：虚拟轮椅和机械臂。

## 功能模块与正式任务

| 模块 | 能力 | 范围 | 优先级 | 正式任务 | 已验收 | 当前可执行 |
| --- | --- | --- | --- | ---: | ---: | ---: |
| A01 | 人体资产 | 骨骼、蒙皮、比例、解剖轴和无袖模型 | P0 | 11 | 8 | 0 |
| A02 | 高自由度虚拟手 | 逐指、拇指对掌、协同、限位和骨骼响应 | P0 | 18 | 14 | 1 |
| A03 | 双侧手腕 | 六自由度、解剖屈伸与偏转、位姿保存 | P0 | 14 | 7 | 1 |
| A04 | 前臂 | 旋前旋后、腕臂对齐与连续旋转 | P0 | 0 | 0 | 0 |
| A05 | 肘关节 | 屈伸、可达性及运动限制 | P0 | 0 | 0 | 0 |
| A06 | 肩关节 | 多轴运动及肩肘腕协同 | P0 | 0 | 0 | 0 |
| A07 | 上肢运动规划 | 目标到达、避障及肩肘腕 IK | P0 | 8 | 5 | 0 |
| A08 | 手部接触 | 指尖、指腹、指侧、指节、掌面与穿透 | P0 | 16 | 9 | 0 |
| A09 | 抓握 | 捏取、侧捏、钩握、球形、圆柱与释放 | P0 | 17 | 9 | 1 |
| A10 | 掌内操作 | 平移、旋转、换指、重抓、滑移与恢复 | P0 | 14 | 8 | 0 |
| A11 | 双手协作 | 交接、固定与操作、装配 | P0 | 10 | 5 | 1 |
| A12 | 精细输入 | 十指键盘、钢琴、按钮与悬空输入 | P0 | 18 | 10 | 0 |
| A13 | 复杂物体交互 | 推拨按拉、旋拧、插拔和工具 | P1 | 0 | 0 | 0 |
| A14 | 下肢运动 | 髋膝踝足趾、踏步与踢腿 | P1 | 0 | 0 | 0 |
| A15 | 步态与平衡 | 步态、足底接触、重心转移 | P2 | 0 | 0 | 0 |
| A16 | 全身化身 | 头躯干骨盆与全身 IK；承接 H18 系统集成 | P2 | 28 | 16 | 0 |
| A17 | 运动重建 | PICO、视觉、IMU、动捕及重定向 | P1 | 37 | 20 | 0 |
| A18 | 康复训练 | ROM、镜像、引导、辅助、评价和应用适配 | P1 | 50 | 34 | 3 |

## 阶段性交付门

| 里程碑 | 目标交付 | 当前裁决 |
| --- | --- | --- |
| A-M1 | 完整手部及双手腕自由控制 | 未单独验收；按任务与实际测试证据裁决 |
| A-M2 | FreeHandSandbox 自由操作实验室 | 未单独验收；按任务与实际测试证据裁决 |
| A-M3 | 十指键盘、钢琴及精细抓握 | 未单独验收；按任务与实际测试证据裁决 |
| A-M4 | 完整上肢运动与到达抓取实验室 | 未单独验收；按任务与实际测试证据裁决 |
| A-M5 | ADL 日常生活操作实验室 | 未单独验收；按任务与实际测试证据裁决 |
| A-M6 | 下肢及步态实验室 | 未单独验收；按任务与实际测试证据裁决 |
| A-M7 | 全身化身及康复训练平台 | 未单独验收；按任务与实际测试证据裁决 |

## 当前任务队列

| 状态 | 优先级 | 任务 ID | 模块 | 负责人 | 规格 |
| --- | --- | --- | --- | --- | --- |
| IN_PROGRESS | P0 | GLM-H02-102 | A02 | glm | ../state/task_specs/GLM-H02-102.v1.json |
| IN_PROGRESS | P0 | GLM-H08-110 | A08 | glm | ../state/task_specs/GLM-H08-110.v1.json |
| REVIEW_PENDING | P0 | EXT-R19-STAGE2-INHAND | A10 | codex | ../state/task_specs/EXT-R19-STAGE2-INHAND.v4.json |
| REVIEW_PENDING | P0 | GLM-H06-110 | A03 | glm | ../state/task_specs/GLM-H06-110.v1.json |
| REVIEW_PENDING | P1 | DS-H04-020 | A17 | deepseek | ../state/task_specs/DS-H04-020.v1.json |
| REVIEW_PENDING | P1 | DS-H07-101 | A17 | deepseek | ../state/task_specs/DS-H07-101.v1.json |
| REVIEW_PENDING | P1 | DS-H18-101 | A16 | deepseek | ../state/task_specs/DS-H18-101.v1.json |
| REVIEW_PENDING | P1 | GLM-H12-103 | A12 | glm | ../state/task_specs/GLM-H12-103.v1.json |
| REVIEW_PENDING | P1 | GLM-H14-101 | A18 | glm | ../state/task_specs/GLM-H14-101.v3.json |
| REVIEW_PENDING | P2 | GLM-H17-021 | A18 | glm | ../state/task_specs/GLM-H17-021.v2.json |
| REWORK | P0 | GLM-H05-101 | A07 | glm | ../state/task_specs/GLM-H05-101.v1.json |
| REWORK | P0 | GLM-H08-101 | A08 | glm | ../state/task_specs/GLM-H08-101.v3.json |
| REWORK | P0 | GLM-H18-101 | A16 | glm | ../state/task_specs/GLM-H18-101.v1.json |
| REWORK | P1 | GLM-H01-103 | A01 | glm | ../state/task_specs/GLM-H01-103.v1.json |
| REWORK | P1 | GLM-H10-110 | A10 | glm | ../state/task_specs/GLM-H10-110.v2.json |
| REWORK | P1 | GLM-H17-120 | A18 | glm | ../state/task_specs/GLM-H17-120.v4.json |
| READY | P0 | DS-H02-110 | A02 | deepseek | ../state/task_specs/DS-H02-110.v1.json |
| READY | P0 | DS-H06-110 | A03 | deepseek | ../state/task_specs/DS-H06-110.v1.json |
| READY | P1 | DS-H09-110 | A09 | deepseek | ../state/task_specs/DS-H09-110.v1.json |
| READY | P1 | DS-H11-110 | A11 | deepseek | ../state/task_specs/DS-H11-110.v1.json |
| READY | P1 | GLM-H17-111 | A18 | glm | ../state/task_specs/GLM-H17-111.v2.json |
| READY | P2 | DS-H16-101 | A18 | deepseek | ../state/task_specs/DS-H16-101.v2.json |
| READY | P2 | GLM-H15-102 | A18 | glm | ../state/task_specs/GLM-H15-102.v4.json |
| BLOCKED | P0 | CODEX-H10-001 | A10 | codex | ../state/task_specs/CODEX-H10-001.v6.json |
| BLOCKED | P0 | CODEX-H18-101 | A16 | codex | ../state/task_specs/CODEX-H18-101.v1.json |
| BLOCKED | P0 | EXT-FREE-HAND-SANDBOX | A16 | codex | ../state/task_specs/EXT-FREE-HAND-SANDBOX.v5.json |
| BLOCKED | P0 | GLM-H01-101 | A01 | glm | ../state/task_specs/GLM-H01-101.v2.json |
| BLOCKED | P0 | GLM-H02-104 | A02 | glm | ../state/task_specs/GLM-H02-104.v1.json |
| BLOCKED | P0 | GLM-H03-101 | A17 | glm | ../state/task_specs/GLM-H03-101.v1.json |
| BLOCKED | P0 | GLM-H12-106 | A12 | glm | ../state/task_specs/GLM-H12-106.v1.json |
| BLOCKED | P1 | GLM-H12-104 | A12 | glm | ../state/task_specs/GLM-H12-104.v1.json |
| BLOCKED | P1 | GLM-H12-105 | A12 | glm | ../state/task_specs/GLM-H12-105.v2.json |
| BLOCKED | P1 | GLM-H18-102 | A16 | glm | ../state/task_specs/GLM-H18-102.v1.json |
| PAUSED | P0 | DS-H12-102 | A12 | deepseek | ../state/task_specs/DS-H12-102.v1.json |
| PAUSED | P1 | DS-H04-021 | A17 | deepseek | ../state/task_specs/DS-H04-021.v1.json |
| PAUSED | P1 | DS-H04-101 | A17 | deepseek | ../state/task_specs/DS-H04-101.v1.json |

## 全量正式任务索引

| 任务 ID | 模块 | 负责人 | 状态 | 规格版本 |
| --- | --- | --- | --- | ---: |
| CODEX-H01-110 | A01 | codex | TODO | 1 |
| CODEX-H02-001 | A02 | codex | ACCEPTED | 1 |
| CODEX-H02-110 | A02 | codex | TODO | 2 |
| CODEX-H04-001 | A17 | codex | TODO | 1 |
| CODEX-H05-002 | A07 | codex | ACCEPTED | 1 |
| CODEX-H06-001 | A03 | codex | ACCEPTED | 1 |
| CODEX-H06-120 | A03 | codex | TODO | 1 |
| CODEX-H07-002 | A17 | codex | ACCEPTED | 1 |
| CODEX-H08-002 | A08 | codex | ACCEPTED | 1 |
| CODEX-H08-003 | A08 | codex | ACCEPTED | 1 |
| CODEX-H08-110 | A08 | codex | TODO | 1 |
| CODEX-H08-112 | A08 | codex | TODO | 1 |
| CODEX-H09-001 | A09 | codex | ACCEPTED | 2 |
| CODEX-H09-110 | A09 | codex | TODO | 1 |
| CODEX-H10-001 | A10 | codex | BLOCKED | 6 |
| CODEX-H11-001 | A11 | codex | ACCEPTED | 2 |
| CODEX-H12-002 | A12 | codex | ACCEPTED | 1 |
| CODEX-H12-003 | A12 | codex | ACCEPTED | 1 |
| CODEX-H12-004 | A12 | codex | TODO | 1 |
| CODEX-H13-001 | A17 | codex | TODO | 1 |
| CODEX-H14-001 | A18 | codex | ACCEPTED | 1 |
| CODEX-H15-002 | A18 | codex | ACCEPTED | 1 |
| CODEX-H15-003 | A18 | codex | ACCEPTED | 1 |
| CODEX-H16-001 | A18 | codex | ACCEPTED | 1 |
| CODEX-H17-001 | A18 | codex | ACCEPTED | 1 |
| CODEX-H17-002 | A18 | codex | ACCEPTED | 1 |
| CODEX-H18-001 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-020 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-021 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-022 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-023 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-024 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-026 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-027 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-028 | A16 | codex | ACCEPTED | 1 |
| CODEX-H18-101 | A16 | codex | BLOCKED | 1 |
| CODEX-H18-102 | A16 | codex | TODO | 1 |
| CODEX-H18-103 | A16 | codex | TODO | 1 |
| CODEX-H18-104 | A16 | codex | ACCEPTED | 2 |
| CODEX-INTEGRATION-001 | A16 | codex | ACCEPTED | 1 |
| CODEX-R19-INTEGRATION-001 | A16 | codex | TODO | 7 |
| DS-H01-020 | A01 | deepseek | ACCEPTED | 1 |
| DS-H01-151 | A01 | deepseek | ACCEPTED | 1 |
| DS-H02-002 | A02 | deepseek | ACCEPTED | 1 |
| DS-H02-021 | A02 | deepseek | ACCEPTED | 1 |
| DS-H02-022 | A02 | deepseek | ACCEPTED | 1 |
| DS-H02-110 | A02 | deepseek | READY | 1 |
| DS-H03-020 | A17 | deepseek | ACCEPTED | 1 |
| DS-H04-020 | A17 | deepseek | REVIEW_PENDING | 1 |
| DS-H04-021 | A17 | deepseek | PAUSED | 1 |
| DS-H04-101 | A17 | deepseek | PAUSED | 1 |
| DS-H05-001 | A07 | deepseek | ACCEPTED | 1 |
| DS-H05-002 | A07 | deepseek | ACCEPTED | 1 |
| DS-H05-022 | A07 | deepseek | ACCEPTED | 1 |
| DS-H06-021 | A03 | deepseek | ACCEPTED | 1 |
| DS-H06-110 | A03 | deepseek | READY | 1 |
| DS-H07-001 | A17 | deepseek | ACCEPTED | 1 |
| DS-H07-020 | A17 | deepseek | CANCELLED | 1 |
| DS-H07-021 | A17 | deepseek | ACCEPTED | 1 |
| DS-H07-022 | A17 | deepseek | ACCEPTED | 1 |
| DS-H07-101 | A17 | deepseek | REVIEW_PENDING | 1 |
| DS-H08-001 | A08 | deepseek | ACCEPTED | 1 |
| DS-H08-022 | A08 | deepseek | ACCEPTED | 1 |
| DS-H08-110 | A08 | deepseek | TODO | 1 |
| DS-H09-020 | A09 | deepseek | ACCEPTED | 1 |
| DS-H09-021 | A09 | deepseek | ACCEPTED | 1 |
| DS-H09-110 | A09 | deepseek | READY | 1 |
| DS-H09-152 | A09 | deepseek | ACCEPTED | 1 |
| DS-H10-020 | A10 | deepseek | ACCEPTED | 1 |
| DS-H10-021 | A10 | deepseek | ACCEPTED | 2 |
| DS-H10-151 | A10 | deepseek | ACCEPTED | 1 |
| DS-H11-020 | A11 | deepseek | ACCEPTED | 1 |
| DS-H11-021 | A11 | deepseek | ACCEPTED | 1 |
| DS-H11-110 | A11 | deepseek | READY | 1 |
| DS-H12-001 | A12 | deepseek | ACCEPTED | 1 |
| DS-H12-021 | A12 | deepseek | ACCEPTED | 1 |
| DS-H12-101 | A12 | deepseek | ACCEPTED | 1 |
| DS-H12-102 | A12 | deepseek | PAUSED | 1 |
| DS-H12-151 | A12 | deepseek | ACCEPTED | 1 |
| DS-H13-021 | A17 | deepseek | ACCEPTED | 1 |
| DS-H13-022 | A17 | deepseek | ACCEPTED | 1 |
| DS-H14-020 | A18 | deepseek | ACCEPTED | 1 |
| DS-H14-021 | A18 | deepseek | ACCEPTED | 1 |
| DS-H14-022 | A18 | deepseek | ACCEPTED | 1 |
| DS-H14-023 | A18 | deepseek | ACCEPTED | 1 |
| DS-H14-101 | A18 | deepseek | ACCEPTED | 1 |
| DS-H15-001 | A18 | deepseek | ACCEPTED | 1 |
| DS-H15-022 | A18 | deepseek | ACCEPTED | 1 |
| DS-H15-023 | A18 | deepseek | ACCEPTED | 1 |
| DS-H16-020 | A18 | deepseek | ACCEPTED | 1 |
| DS-H16-021 | A18 | deepseek | ACCEPTED | 1 |
| DS-H16-101 | A18 | deepseek | READY | 2 |
| DS-H17-020 | A18 | deepseek | ACCEPTED | 1 |
| DS-H17-021 | A18 | deepseek | ACCEPTED | 1 |
| DS-H18-022 | A16 | deepseek | ACCEPTED | 1 |
| DS-H18-023 | A16 | deepseek | ACCEPTED | 1 |
| DS-H18-101 | A16 | deepseek | REVIEW_PENDING | 1 |
| DS-H18-102 | A16 | deepseek | ACCEPTED | 2 |
| EXT-FREE-HAND-SANDBOX | A16 | codex | BLOCKED | 5 |
| EXT-R19-PHYSICAL-GRASP | A09 | codex | ACCEPTED | 1 |
| EXT-R19-STAGE2-INHAND | A10 | codex | REVIEW_PENDING | 4 |
| EXT-R19-STAGE3-BIMANUAL | A11 | codex | TODO | 1 |
| EXT-R19-STAGE4-TOOLS | A09 | codex | TODO | 2 |
| EXT-R19-STAGE5-DAILY | A18 | codex | TODO | 1 |
| EXT-R19-STAGE6-DEXTERITY | A10 | codex | TODO | 1 |
| GLM-H01-001 | A01 | glm | ACCEPTED | 1 |
| GLM-H01-021 | A01 | glm | ACCEPTED | 1 |
| GLM-H01-022 | A01 | glm | ACCEPTED | 1 |
| GLM-H01-101 | A01 | glm | BLOCKED | 2 |
| GLM-H01-102 | A01 | glm | ACCEPTED | 2 |
| GLM-H01-103 | A01 | glm | REWORK | 1 |
| GLM-H01-104 | A01 | glm | ACCEPTED | 1 |
| GLM-H01-151 | A01 | glm | ACCEPTED | 1 |
| GLM-H02-003 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-011 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-021 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-022 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-101 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-102 | A02 | glm | IN_PROGRESS | 1 |
| GLM-H02-103 | A02 | glm | ACCEPTED | 2 |
| GLM-H02-104 | A02 | glm | BLOCKED | 1 |
| GLM-H02-105 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-106 | A02 | glm | ACCEPTED | 1 |
| GLM-H02-107 | A02 | glm | ACCEPTED | 2 |
| GLM-H02-151 | A02 | glm | ACCEPTED | 1 |
| GLM-H03-011 | A17 | glm | ACCEPTED | 1 |
| GLM-H03-020 | A17 | glm | ACCEPTED | 1 |
| GLM-H03-021 | A17 | glm | ACCEPTED | 1 |
| GLM-H03-022 | A17 | glm | ACCEPTED | 1 |
| GLM-H03-023 | A17 | glm | ACCEPTED | 1 |
| GLM-H03-101 | A17 | glm | BLOCKED | 1 |
| GLM-H03-102 | A17 | glm | TODO | 1 |
| GLM-H03-103 | A17 | glm | TODO | 1 |
| GLM-H04-021 | A17 | glm | ACCEPTED | 1 |
| GLM-H04-022 | A17 | glm | ACCEPTED | 1 |
| GLM-H04-101 | A17 | glm | TODO | 1 |
| GLM-H04-102 | A17 | glm | TODO | 1 |
| GLM-H05-020 | A07 | glm | ACCEPTED | 1 |
| GLM-H05-101 | A07 | glm | REWORK | 1 |
| GLM-H05-102 | A07 | glm | TODO | 2 |
| GLM-H05-103 | A07 | glm | TODO | 1 |
| GLM-H06-020 | A03 | glm | ACCEPTED | 1 |
| GLM-H06-021 | A03 | glm | ACCEPTED | 1 |
| GLM-H06-101 | A03 | glm | ACCEPTED | 1 |
| GLM-H06-102 | A03 | glm | ACCEPTED | 1 |
| GLM-H06-103 | A03 | glm | TODO | 1 |
| GLM-H06-104 | A03 | glm | TODO | 2 |
| GLM-H06-110 | A03 | glm | REVIEW_PENDING | 1 |
| GLM-H06-111 | A03 | glm | TODO | 1 |
| GLM-H06-120 | A03 | glm | ACCEPTED | 1 |
| GLM-H06-121 | A03 | glm | TODO | 1 |
| GLM-H07-013 | A17 | glm | ACCEPTED | 1 |
| GLM-H07-022 | A17 | glm | ACCEPTED | 1 |
| GLM-H07-101 | A17 | glm | ACCEPTED | 1 |
| GLM-H07-102 | A17 | glm | ACCEPTED | 1 |
| GLM-H07-103 | A17 | glm | ACCEPTED | 2 |
| GLM-H08-014 | A08 | glm | ACCEPTED | 1 |
| GLM-H08-021 | A08 | glm | ACCEPTED | 1 |
| GLM-H08-022 | A08 | glm | ACCEPTED | 1 |
| GLM-H08-023 | A08 | glm | ACCEPTED | 1 |
| GLM-H08-101 | A08 | glm | REWORK | 3 |
| GLM-H08-102 | A08 | glm | ACCEPTED | 1 |
| GLM-H08-103 | A08 | glm | TODO | 2 |
| GLM-H08-110 | A08 | glm | IN_PROGRESS | 1 |
| GLM-H08-111 | A08 | glm | TODO | 1 |
| GLM-H09-020 | A09 | glm | ACCEPTED | 1 |
| GLM-H09-021 | A09 | glm | CANCELLED | 1 |
| GLM-H09-022 | A09 | glm | CANCELLED | 1 |
| GLM-H09-101 | A09 | glm | ACCEPTED | 1 |
| GLM-H09-102 | A09 | glm | ACCEPTED | 1 |
| GLM-H09-103 | A09 | glm | CANCELLED | 1 |
| GLM-H09-110 | A09 | glm | TODO | 1 |
| GLM-H09-111 | A09 | glm | TODO | 1 |
| GLM-H09-151 | A09 | glm | ACCEPTED | 1 |
| GLM-H10-020 | A10 | glm | CANCELLED | 1 |
| GLM-H10-021 | A10 | glm | CANCELLED | 1 |
| GLM-H10-101 | A10 | glm | ACCEPTED | 1 |
| GLM-H10-102 | A10 | glm | ACCEPTED | 3 |
| GLM-H10-103 | A10 | glm | ACCEPTED | 1 |
| GLM-H10-110 | A10 | glm | REWORK | 2 |
| GLM-H10-151 | A10 | glm | ACCEPTED | 1 |
| GLM-H10-152 | A10 | glm | ACCEPTED | 1 |
| GLM-H11-020 | A11 | glm | ACCEPTED | 1 |
| GLM-H11-021 | A11 | glm | CANCELLED | 1 |
| GLM-H11-101 | A11 | glm | ACCEPTED | 1 |
| GLM-H11-102 | A11 | glm | CANCELLED | 1 |
| GLM-H11-103 | A11 | glm | TODO | 3 |
| GLM-H12-020 | A12 | glm | TODO | 2 |
| GLM-H12-021 | A12 | glm | ACCEPTED | 1 |
| GLM-H12-022 | A12 | glm | TODO | 2 |
| GLM-H12-101 | A12 | glm | ACCEPTED | 1 |
| GLM-H12-102 | A12 | glm | ACCEPTED | 1 |
| GLM-H12-103 | A12 | glm | REVIEW_PENDING | 1 |
| GLM-H12-104 | A12 | glm | BLOCKED | 1 |
| GLM-H12-105 | A12 | glm | BLOCKED | 2 |
| GLM-H12-106 | A12 | glm | BLOCKED | 1 |
| GLM-H12-151 | A12 | glm | ACCEPTED | 1 |
| GLM-H13-020 | A17 | glm | TODO | 1 |
| GLM-H13-021 | A17 | glm | ACCEPTED | 1 |
| GLM-H13-101 | A17 | glm | TODO | 1 |
| GLM-H13-102 | A17 | glm | TODO | 1 |
| GLM-H13-103 | A17 | glm | TODO | 1 |
| GLM-H13-104 | A17 | glm | TODO | 1 |
| GLM-H14-021 | A18 | glm | ACCEPTED | 1 |
| GLM-H14-101 | A18 | glm | REVIEW_PENDING | 3 |
| GLM-H14-102 | A18 | glm | TODO | 1 |
| GLM-H15-020 | A18 | glm | ACCEPTED | 1 |
| GLM-H15-101 | A18 | glm | ACCEPTED | 1 |
| GLM-H15-102 | A18 | glm | READY | 4 |
| GLM-H16-021 | A18 | glm | ACCEPTED | 1 |
| GLM-H16-101 | A18 | glm | ACCEPTED | 1 |
| GLM-H16-102 | A18 | glm | ACCEPTED | 1 |
| GLM-H16-103 | A18 | glm | TODO | 1 |
| GLM-H17-020 | A18 | glm | ACCEPTED | 1 |
| GLM-H17-021 | A18 | glm | REVIEW_PENDING | 2 |
| GLM-H17-101 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-102 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-103 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-104 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-105 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-106 | A18 | glm | TODO | 1 |
| GLM-H17-107 | A18 | glm | TODO | 1 |
| GLM-H17-108 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-109 | A18 | glm | ACCEPTED | 2 |
| GLM-H17-110 | A18 | glm | TODO | 1 |
| GLM-H17-111 | A18 | glm | READY | 2 |
| GLM-H17-112 | A18 | glm | TODO | 1 |
| GLM-H17-113 | A18 | glm | TODO | 1 |
| GLM-H17-114 | A18 | glm | TODO | 1 |
| GLM-H17-115 | A18 | glm | TODO | 3 |
| GLM-H17-116 | A18 | glm | ACCEPTED | 1 |
| GLM-H17-117 | A18 | glm | ACCEPTED | 1 |
| GLM-H17-120 | A18 | glm | REWORK | 4 |
| GLM-H18-012 | A16 | glm | ACCEPTED | 1 |
| GLM-H18-024 | A16 | glm | ACCEPTED | 1 |
| GLM-H18-101 | A16 | glm | REWORK | 1 |
| GLM-H18-102 | A16 | glm | BLOCKED | 1 |
| GLM-H18-103 | A16 | glm | TODO | 1 |
| GLM-H18-104 | A16 | glm | TODO | 1 |
| GLM-H18-105 | A16 | glm | TODO | 2 |
| GLM-H18-106 | A16 | glm | TODO | 1 |

## 跨方向应用

| 方向 | 应用 | 研究闭环 |
| --- | --- | --- |
| S+A | 脑控虚拟手 | EEG 意图到授权虚拟手控制 |
| A+C | 眼手协调训练 | 注视与到达、抓取轨迹关联 |
| S+A+B+C | 多模态辅助取物 | 眼动选物、EEG 确认、视觉定位、虚拟手或机械臂操作、贡献记录 |
| A+B | 人体到机器人重定向 | 人体运动学与机器人关节约束独立映射 |
| S+A+B+C | 自适应康复智能体 | 依据神经、行为及环境记录调整辅助，分离用户贡献 |

## 证据边界与操作

- 同一任务 ID 只在一个方向的正式任务索引出现；其他方向只能引用依赖，不重复登记或计算完成数。
- 软件仿真、数据回放、真实设备、人体与临床证据分级验收；规划和通过单元测试不等于真机或临床验证。
- 原子领取与状态更新使用 ../bin/codex-blackboard.ps1、glm-blackboard.ps1 或 deepseek-blackboard.ps1；并发版本冲突必须重读重试。
- 正式周期仍遵循共享 Blackboard 的 SAFE_STOP、预算、路由和用户授权边界。
