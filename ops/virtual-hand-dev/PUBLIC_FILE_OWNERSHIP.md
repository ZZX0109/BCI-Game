# 公共文件与运行时所有权

版本：2026-12-02。目标是避免外部专项、GLM、DeepSeek 和 Codex 同时建立或修改重复的生产基础设施。

| 公共组件/范围 | 唯一生产所有者 | 其他角色允许动作 | 禁止并发行为 |
|---|---|---|---|
| `HandInputRouter` | Codex | 只读消费、最小补丁建议 | 第二套 Router、绕过授权直接写 Rig |
| `VirtualHandHost` / 每帧调度 | Codex | 适配器通过已冻结入口接入 | 第二套 Host、重复 onBeforeRender/Update 写入 |
| `HandRigDriver` / Elena 生产驱动 | Codex | GLM 在独立分支增加映射或测试，需 Codex 准入 | 复制驱动器、绕开骨骼映射写 Transform |
| `FingerContactStateMachine` | Codex | GLM 提交接触消费者或定向修复建议；DS 做 oracle | 第二套接触状态机、将 Contact 镜像当确认 |
| `BimanualGraspCoordinator` | Codex | R19 物理层只消费已授权物权变化 | 第二套物权系统、预测/镜像获得抓握资格 |
| R19 `PhysicalGraspExecutor` / 约束执行 | 外部 R19 专项，Codex 最终准入 | GLM/DS 只读审查；Codex 门禁和必要整合 | GLM 建平行物理执行器、预设轨迹冒充执行 |
| `JointCommandComposer` / 共享控制 | Codex | DS 提供参考算法与 fixtures；GLM 只接冻结 API | 混淆 user/assistance/final/counterfactual |
| H12 键盘/钢琴应用层 | GLM | DS 算法与评价；Codex 集成验收 | 自建第二套 Router/Contact、直接调用测试类冒充场景接线 |
| Stage 2 / FreeHandSandbox 专项场景 | 用户现有外部模型会话；Codex 登记和集成 | GLM/DS 只读消费轨迹与 API | 重复启动相同开发会话、复制 Host/Router/物权/物理层 |
| Python 算法、oracle、固定语料 | DeepSeek | Codex 做跨语言一致性；GLM 按接口移植 | 修改 Unity 生产物理所有权、把合成数据标实测 |
| Qt/Unity 跨引擎协议和发布基线 | Codex | GLM 实现消费者；DS 给指标/算法 | 未经门禁改公共协议或子模块指针 |

## 来源和权限

- 生产链必须保留 `MANUAL`、`REPLAY`、`DEVICE`、`INFERENCE`、`ASSISTANCE` 和最终输出的可追溯区别。
- `Predicted`、`Held Display`、`Mirrored` 姿态没有独立接触或抓握资格。
- Epoch、Lost/Recovered、接触授权和物权变更由既有公共链处理；场景不得再建一套仲裁器。
- 公共文件发生必要修改时，先在 Blackboard 记录任务、基线、worktree、文件清单和最小变更范围；Codex 决定生产接纳。
