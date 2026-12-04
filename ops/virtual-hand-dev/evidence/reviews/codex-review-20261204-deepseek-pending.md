# DeepSeek 所有权任务复核：DS-H04-020 / DS-H07-101

日期：2026-12-04（Asia/Shanghai）。两项最新修订均由 Codex 撰写，任务 Owner 仍为 DeepSeek；本次由同一 Codex 会话复跑，**不冒充独立作者审查或 DeepSeek 新调用**。均暂留 REVIEW_PENDING。

| 任务 | 实际提交 | Codex 本次复算 | 未闭合门禁 |
| --- | --- | --- | --- |
| DS-H04-020 | `2e2e6594c301e7a0c6729be0639ed45142bd9ffa`，隔离 worktree 干净 | `python -B -X dev -W error::ResourceWarning -m unittest research.virtual_hand.test_reconstruction_benchmark -v`：49/49，退出码 0。按报告 CLI 在临时目录重生结果：退出码 0，SHA-256 `6fb2be8af050651b97278bfc0fe072f9b2e12d3caa234cdd94813633621486e6`，与提交文件一致。 | 修订是 Codex 自己写的，规格要求的独立审查尚未形成；论文书目和具体许可范围本次没有重新在线核验。基准仅为合成数据与许可门，不能宣称真实数据集重建表现。 |
| DS-H07-101 | `f8d60bb6f74176f73d0688ce0bb21b5d007ddfc3`，隔离 worktree 干净 | `python -B -X dev -W error::ResourceWarning -m unittest research.virtual_hand.test_ds_h07_101 -v`：64/64，退出码 0。按报告 CLI 在临时目录重生结果：退出码 0，SHA-256 `a98e631fdcad58625c5afad0dd2e70fd758385ed12895acb0656ee3dd1e81ae9`，与提交文件一致。 | 当前 v1 任务规格的 workdir/targets/reproduce_commands 仍带 `PLANNED-FREEZE`，未记录进入 READY 前的真实源码基线和冻结命令。需管理员升版规格对齐实际交付、确认来源边界，再由不同审查者独立裁决。 |

两项均未调用 Unity、真实设备或患者资料。本次没有修改候选分支，也没有变更其任务状态。
