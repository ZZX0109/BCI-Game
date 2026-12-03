# DS-H02-002 正式派发

你必须实际使用 DeepSeek Harness `tencent-tokenhub/deepseek-v4.1-flash`，不得更换模型、供应商或转交代理。

执行 `C:\Users\Ait\Desktop\Neuralife\ops\virtual-hand-dev\tasks\DS-H02-002.json`。唯一可写工作区：`C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h02-crossreview`；分支/基线：`agent/deepseek-h02-crossreview@5d18001`。GLM 工作区 `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261128\glm-h02-joint-contract` 只读。

必须核验官方 Unity `XRHandJointID` 的 BeginMarker=1/Wrist=1/Palm=2/LittleTip=26/EndMarker=27，并特别审查 GLM 报告中“官方枚举无 BeginMarker”的错误说法、EndMarker 与 JointCount 同值风险、旧 ID 26 的不可逆歧义，以及测试是否只是复述实现。输出明确 ACCEPT 或 REWORK、最小补丁要求、命令和退出码；可新增 checker/tests/review 并在本分支单一 commit。不得修改 GLM/Unity 源码、安装依赖、push 或 merge。
