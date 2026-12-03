# R11 新审查 · 2026-12-01

| 任务 | 提交 | 独立检查 | 裁决 |
| --- | --- | --- | --- |
| DS-H08-022 | 1df9960 | 99/99，CLI 复算 188531 B，SHA-256 `5bd668447b129423992dea7d1e79355dd6c5eb4427e0297b8133e58bb4d83ab3` | ACCEPTED。必要关节掩码、失效取消、显示与接触分离在合成指标范围内；局部关节索引不是冻结的 H18 公共编号。 |
| DS-H11-020 | 205bec0 | 53/53，CLI 19167 B，SHA-256 `a0fab28c3a50ef08dccd5e019b43c6c51107ea76614aee8daae8c40f5d3f5171` | ACCEPTED。合成双手事件次序、单对象所有权、交接基准可复算，实际 Unity 接线独立验证。 |
| DS-H18-022 | 92a8d00 | 50/50，CLI 14645 B，SHA-256 `01c71fcbe159f9610d393c1e0193f7ad3afed849b3204a76b96a496028c5fec8` | ACCEPTED。合成的仿射多时钟与分段参考；单向延迟与偏移混淆如实披露，未把时钟域互换。 |
| GLM-H07-013 | 04f1bd7 | TrackingStabilityFilterTests 44/44 | REWORK。已修复滤波输入原子性和直接手动提交的 A→B→A。实际 Provider pump 的去重仍以 reason 文本比较，普通帧不会清空 lastEpoch；同文字再次换源且时间戳回退会在抵达 AcceptFrame 前丢掉。原有 H03 seam 也未向该泵传递可区分的换源标记。请补 Provider pump 的重复原因变异和正常空标记，不重复实现滤波器。 |
| GLM-H13-021 | 9a450dc | GLM_H13_021Tests 35/35 | REWORK。补了 SetControls 拒写，但 HandInputRouter 和 ReplayController 能直接调用 UpdateControls，后者仍写骨骼。组件依然未挂接到现有 prefab 或生产装配。需要从普通场景入口证明三类写入都受同一门约束。 |

深度验证范围是各提交独立运行与离线产物。10:51:00.047 的 DeepSeek 原生投递回执明确指向迁移前的固定 09:21 会话；这是切换后第一条实际定时投递。

