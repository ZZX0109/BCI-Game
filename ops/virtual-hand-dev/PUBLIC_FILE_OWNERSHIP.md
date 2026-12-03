# 公共文件与运行时所有权

相对路径以 UnityGame-for-BCI 的 Game04 仓为根。正式接线前以实际 Git SHA、任务规格和独立工作区三者为准。表内的下游允许读取或消费接口。多人需要修改同一路径时由 Codex 负责归口，留档后依次进入候选。

| 实际路径或范围 | 唯一生产归口 | 下游接入与审查 |
| --- | --- | --- |
| `Assets/VirtualHand/Scripts/Runtime/Input/HandInputRouter.cs` | Codex | 设备、手动、回放和意图经冻结接口路由。每侧每步的写入计数由 Codex 验收 |
| `Assets/VirtualHand/Scripts/Runtime/Integration/VirtualHandHost.cs` | Codex | Host 调度、Epoch、失追/恢复和资格判定。实验与应用接入同一 Host |
| `Assets/VirtualHand/Scripts/Runtime/HandRigDriver*.cs`、`ElenaNativeRigProfile.cs` | Codex | GLM 的骨架配置验证及 HandJointLab 诊断使用现有映射。诊断中的手动实验与生产授权路径独立 |
| `Assets/VirtualHand/Scripts/Runtime/Control/JointCommandComposer.cs`、共享控制公共契约 | Codex | 缺少实际运行调用点由 CODEX-H15-003 接线。DS 交付算法和对照，GLM 使用冻结结果消费 |
| `Assets/VirtualHand/Scripts/Runtime/Interaction/FingerContactStateMachine.cs` | Codex | 只有已授权的确认事件可进物权和应用层。GLM 消费夹层，DS 保留独立 oracle |
| `Assets/VirtualHand/Scripts/Runtime/Interaction/Grasp/BimanualGraspCoordinator.cs`、`Preview/GraspConstraintCommandMapper.cs`（同 Grasp 目录） | Codex | 现有物权状态与命令映射提供唯一授权，保持同物体和绑定代次 |
| `Assets/VirtualHand/Scripts/Runtime/Interaction/Grasp/Physics/PhysicalGraspExecutor.cs` 和同目录物理资产 | 外部专项开发，Codex 负责准入 | 既有 Stage 2 工作区拥有定向修改权。fb6cae52 在同一步接受多个不同序列，返工沿同一执行器按物体和 Host 固定物理步限一次，并保留物权及绑定代次验证 |
| `Assets/VirtualHand/Experiments/PhysicalGrasp/`、`Assets/VirtualHand/Experiments/InHandManipulation/` 与对应实验和轨迹 | 外部专项开发，Codex 负责准入 | R18 ContactGrasp 共享场景变更必须和过去证据及功能一起审查。外部工作区中现有文件变更先留存 |
| FreeHandSandbox 及后续实验路径 | 用户已有外部会话，Codex 负责目录冻结与准入 | 使用统一输入、刚体及权属。前置通过后锁定文件、scene GUID 和实际 SHA |
| `Assets/VirtualHand/Scripts/H12/` 的任务子范围与康复 Game/Qt 应用适配路径 | GLM 按任务独立拥有，Codex 负责准入 | 输入是确认的事件和明确的 endpoint。共享文件冲突通过精确规格和候选关卡处理 |
| BCI-Game `research/virtual_hand/` 下任务指定的 Python、oracle、语料和算法报告 | DeepSeek 按任务独立拥有，Codex 核验复算 | 独立对照仅消费已标注证据。无 Unity 生产物理所有权 |
| 跨引擎、协同、多源日志及预设 replay 契约，发布和证据归档 | Codex | 地面真值、设备估计、推断、辅助、软件物理和最终输出分开。只提交审核过的路径 |

来源独立记录 `MANUAL`、`REPLAY`、`DEVICE`、`INFERENCE`、`ASSISTANCE` 与最终输出。手动和合成输入声明软件来源。预测、Held Display 与镜像属于显示层，接触授权由 Host 条件判定。生产文件的改动按确切任务 ID、工作区、路径、调用点和独立回执留档。

## 2026-12-03 手部通用能力补充归口

| 范围 | 唯一归口 | 交接边界 |
|---|---|---|
| `ElenaSkinContactSampler.cs` 与区域sidecar | GLM-H08-101 | 只产几何区域估计；公共 `FingerContactEvent.cs` 字段由 CODEX-H08-112 唯一写 |
| `Runtime/Interaction/NonGrasp/` 新目标与处理器 | GLM-H08-110/111按依赖顺序 | 不写 Host/Router/FSM/Coordinator/Executor；CODEX-H08-110后续接Host |
| `BimanualGraspCoordinator.cs` | Codex / CODEX-H09-110 | GLM-H09-110只写独立几何候选策略，不取得owner |
| `ArticulatedInteractionProfile.cs` | GLM-H10-110 | 只写数据配置/校验；PhysicalGraspExecutor仍唯一物理权属执行器 |
| `NeuralifeDemoController.cs` | GLM-H06-110当前独占；后续CODEX-H02-110 | 只有H06-110验收后才开放；Joint/Synergy/IK都走既有Host/Router/HandRigDriver |
| `HandRigDriver.cs`姿态约束入口 | Codex / CODEX-H01-110 | 等H01-103、H02-102/104返工验收；仍只有一个骨写者 |
| `research/virtual_hand/contact_geometry_oracle.py` | DeepSeek / DS-H08-110 | 只作独立算法参考，不触Unity生产代码；当前周期SAFE_STOP不调用模型 |
| `Rehabilitation/RehabExerciseProfile.cs` 与 `RehabSessionRecorder.cs` | GLM-H17-120 | 只提供可组合的练习目标/控制档案/剂量记录；主动、镜像、引导、辅助、被动模式与手指控制档案分开，仍经现有控制和权限链 |

这些归口通过新增规格登记；未满足依赖前不得并发编辑公共文件。
