# Chrome GPT 两小时咨询回执｜2026-12-05 05:21 +08

## 真实交互、原问题和版本

- 固定聊天：[脑机康复能力覆盖分析](https://chatgpt.com/g/g-p-6af13384f45c8191aaac913d8e03bac5-bci/c/6afab480-3f20-83ec-a854-5b1e14218bee)。约 05:21 +08 经 `send_message_to_thread` 实际发送，`read_thread` 最终读到完整回复且 chat 为 idle。本轮 turn ID `4dc7f83e-c98c-49d9-9932-bc8daa379086`，回复 item ID `7073348e-6bef-4f39-9e7c-ca77b1169bd2`。上一轮 03:22 的截断回复后来变为 `systemError`，本轮是独立的新发送，不补造上一轮内容。
- 原问题：①按 BCI-Game `38bb51f6987ec9ef25763db673206fd816d91bb9`、Blackboard v2563 和 Unity R20 `a0fb6473cadd44de2255b57c502783893540dea2` 的实际代码，给 H01 可否定假修复的几何指标及 H15 到真实按钮接触的最小同 SHA 验收；②实际打开此前未推荐过的 GitHub 项目，给固定 SHA、具体模块、许可证、维护证据与接入边界；③给 Dexterous Input Lab、Anatomical Hand Control、FreeHandSandbox/康复适配的依赖顺序。明确 H01 `815d81d` 是 REWORK、Stage2 有 87 项脏路径及哈希不一致、H15 仅隔离验收、Luna READY 不等于调用。
- Chrome 回复独立看到远端 BCI-Game `38bb51f` 和 R20 `a0fb647` 未变，引用了已推送的 `codex-review-20261205-hour05.md`；它没有运行本地 Unity，隔离 H01/H15 SHA 的远端查询返回 422。`read_thread`/`send_message_to_thread` 未暴露实际模型 ID 或思考档位，故“最高思考模式”**未核验**，不以聊天标题或配置文件冒充路由证据。

## 回复要点及采用裁决

1. **H01：** Chrome 建议在相同姿态、顶点对应和骨骼局部参考下冻结独立正常网格/缺陷区域，联合评估对应顶点 RMS/P95、局部边长/面积应变、自相交/穿透、非目标区域位移和腕掌接缝。禁用修复但保留注入缺陷必须失败，并保留刚体移动、非均匀缩放、混合权重和双缺陷反例。采纳这一验收方向；它直接针对本地已证实的 child-bound max-min span 对整块平移不敏感问题，**不**把 Chrome 建议当作修复通过。现有 R20 [`ElenaSkinContactSampler.cs:297`](https://github.com/ZZX0109/UnityGame-for-BCI/blob/a0fb6473cadd44de2255b57c502783893540dea2/Assets/VirtualHand/Scripts/Runtime/Interaction/Geometry/ElenaSkinContactSampler.cs#L297-L334) 的 BakeMesh 世界顶点转换已由 GitHub 连接器独立读取，但缩放语义和实际几何改善仍须 Unity 定向实测。
2. **H15：** Chrome 指向 R20 [`HandInputRouter.cs:1212`](https://github.com/ZZX0109/UnityGame-for-BCI/blob/a0fb6473cadd44de2255b57c502783893540dea2/Assets/VirtualHand/Scripts/Runtime/Input/HandInputRouter.cs#L1212-L1253) 的意图 lane、[`VirtualHandHost.cs:345`](https://github.com/ZZX0109/UnityGame-for-BCI/blob/a0fb6473cadd44de2255b57c502783893540dea2/Assets/VirtualHand/Scripts/Runtime/Integration/VirtualHandHost.cs#L345-L433) 的授权接触门，以及 [`PhysicalGraspLabDriver.cs:259`](https://github.com/ZZX0109/UnityGame-for-BCI/blob/a0fb6473cadd44de2255b57c502783893540dea2/Assets/VirtualHand/Experiments/PhysicalGrasp/PhysicalGraspLabDriver.cs#L259-L285) 的物理步。这三段固定 SHA 源码已由 GitHub 连接器独立读取。建议同一冻结 SHA 下由验收者临时改变按钮位置、手指和输入顺序，核对撤权取消和重复帧无重复按压。采纳为现有集成门的反例；不能把隔离 H15-102 的 23/23 等同生产自由接触。
3. **三线依赖：** Chrome 建议 Dexterous Input Lab 按 H12-103/106→公共事件→H12-022 唯一消费者→H12-020 自由键盘→钢琴；Anatomical Hand Control 按 H01 独立几何→H02/H05/H06/H15→对掌/IK/自碰撞；FreeHandSandbox 先软件接触权限和 H08 区域/非抓握响应，再自由按压、Stage2 和康复闭环。作为优先级参考采纳；**不**据此解除 v5 正式依赖，也不把基础场景准备标为已验收功能。

## 新开源资源：独立 GitHub 核验

| 项目与固定源码 | 已核验事实 | 采纳边界 |
| --- | --- | --- |
| [Open3D `TriangleMeshDeformation.cpp` @ `2ce4f7e`](https://github.com/isl-org/Open3D/blob/2ce4f7e0270a53694e2be651496313256e453c89/cpp/open3d/geometry/TriangleMeshDeformation.cpp#L21-L65)、[`TriangleMesh.cpp`](https://github.com/isl-org/Open3D/blob/2ce4f7e0270a53694e2be651496313256e453c89/cpp/open3d/geometry/TriangleMesh.cpp#L1396-L1455) | 固定文件分别有 ARAP 约束顶点/邻接/权重与三角面自相交枚举；[LICENSE](https://github.com/isl-org/Open3D/blob/2ce4f7e0270a53694e2be651496313256e453c89/LICENSE) 为 MIT，仓库未归档。默认 main 在核验时为此 SHA，提交日 2026-11-14，内容是输入校验安全修复。 | 可作为 H01 离线几何参考与独立质量检查。ARAP 的局部保形目标不能自动代表正常屈曲或人体皮肤真实形变；不直接移植 C++ 到 Unity 运行时，不重写已有蒙皮。 |
| [ros2_control `resource_manager.cpp` @ `25e0674`](https://github.com/ros-controls/ros2_control/blob/25e067475007ab648327dfcf4782f6ccda1fdbc3/hardware_interface/src/resource_manager.cpp#L1893-L1946) | 固定源码对已占用命令接口拒绝重复 claim，并有 release 回调；[LICENSE](https://github.com/ros-controls/ros2_control/blob/25e067475007ab648327dfcf4782f6ccda1fdbc3/LICENSE) 为 Apache-2.0，仓库未归档。默认 master 在核验时为此 SHA，2026-12-04 的最新提交仅调整 AGENTS.md，不能据此断言该运行模块最近更新。 | 借鉴显式控制权独占/释放/失败切换，补 H15 测试；保留唯一 Router，不引入 ROS 控制器或复制 C++ 实现。 |
| [Bullet `btPersistentManifold.cpp` @ `d3afe76`](https://github.com/bulletphysics/bullet3/blob/d3afe76132fc76b0f9b2359cbaef47a3766e7fbb/src/BulletCollision/NarrowPhaseCollision/btPersistentManifold.cpp#L247-L295) | 固定源码从局部接触点更新世界位置，按法向距离和切向位移剔除过期点；[LICENSE.txt](https://github.com/bulletphysics/bullet3/blob/d3afe76132fc76b0f9b2359cbaef47a3766e7fbb/LICENSE.txt) 声明 zlib，排除 Extras/部分 ThirdPartyLibs，仓库未归档。默认 master 在核验时为此 SHA；2026-10-09 最新提交只改 README。 | 参考接触点生命周期与失效反例。Unity 当前物理栈不换成 Bullet，不另建第二套接触状态机；近期算法维护未由该提交证明。 |

## 任务映射与实际阻塞

- 对 H01 整理了未注册的 [`GLM-H01-103.v2.draft.json`](../../task_batches/h01-geometry-gate-20261205/GLM-H01-103.v2.draft.json)，保留原 ID/owner 并拟冻结独立评价与反例；`validate_task_spec` 只读校验通过。**没有**把草案冒充 canonical 规格：约 05:22 GLM 经其角色网关将 H01-103 从 REWORK 领取为 IN_PROGRESS（v2564），05:28 提交新隔离 HEAD `ae80142` 并置 REVIEW_PENDING（v2565）。`version-task-spec` 不允许在 IN_PROGRESS/REVIEW_PENDING 使用。新交付须先独立审查；若再次返工，再核对草案与实际证据并合法升版。未覆盖执行者工作区。
- 当前正式调度仍 `SAFE_STOP`，而上述 GLM 领取说明另有 GLM 活动，不等于中央调度恢复或路由已核验。应在下次管理审核中对照其原生自动化和授权边界，不重启模型、不扩预算。
- 本轮没有修改 Unity 生产代码、变更 ACCEPTED 状态或把新开源资源加入依赖；外部项目仅作为已核验的参考候选。
