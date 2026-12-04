# Neuralife 四方向 Blackboard

本目录承载四个长期研发方向的独立**只读任务视图**。唯一可写事实源仍是 [`../blackboard.md`](../blackboard.md)。A 继承全部 H01–H18 历史任务；S、B、C 使用新的模块编号。四方向共用同一任务 ID 注册表、状态机、审计、依赖和原子领取，不复制任务或已验收证据。

| 视图 | 开发对象 | 模块 |
| --- | --- | --- |
| [S_BLACKBOARD.md](S_BLACKBOARD.md) | 总控与公共技术 | S01–S12 |
| [A_BLACKBOARD.md](A_BLACKBOARD.md) | 虚拟人体 | A01–A18；原 H01–H18 映射显示 |
| [B_BLACKBOARD.md](B_BLACKBOARD.md) | 脑控辅助设备 | B01–B21 |
| [C_BLACKBOARD.md](C_BLACKBOARD.md) | 眼动与视觉感知 | C01–C18 |

`catalog.json` 是模块、里程碑、方向归属和跨方向应用的规划目录。`manifest.json` 记录四份视图对应的共享黑板版本与 SHA-256。控制器每次完成正式写入后刷新四个视图；刷新失败记录在 `../logs/audit/program_view_refresh_failures.jsonl`，可运行以下命令修复：

当前开放范围：A 虚拟人体为研发重点；S 仅支持 A 所需公共契约。B 辅助设备和 C 眼动视觉按用户要求暂停任务开放，已登记任务保留历史并进入 PAUSED。A 保留与未来虚拟轮椅、机械臂对接的接口目标，但 B 的设备本体开发尚未启动。控制器会拒绝 B/C 的 READY 登记和领取，直到管理员依据新的用户指令调整目录门禁。

```powershell
python ../bin/render_program_boards.py --root ..
python ../bin/render_program_boards.py --root .. --check
```

正式任务须由 Codex 经 `../bin/codex-blackboard.ps1 register-batch` 登记，所有执行者仍用原角色网关领取和更新。`task_batches/program-init-20261204` 中的六项是初始 TODO 规格；仅登记不代表进入 READY、启动模型或重启已截止的周期。新开发前须核实源码、文件归属、独立工作区、真实 Git 基线、依赖与授权，再按原状态机升版并转入 READY。

证据按软件仿真、公开数据回放、真机、人体及临床分别裁决。模块目录和里程碑本身不算开发成果。
