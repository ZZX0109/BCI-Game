# READY 波次 5 · 2026-12-01

四项新规格均已通过 Blackboard 鉴权登记，状态为 READY。另将现有 CODEX-H05-002 转为 READY；它使用已冻结的 Python 语料和已验收的 Unity 输出。

| 执行者 | 新任务 | 独立验收 |
| --- | --- | --- |
| GLM | GLM-H10-151 掌内平移 | 实际姿态读回覆盖手和物体同时移动、出发后回原点 |
| GLM | GLM-H10-152 掌内旋转 | 旋转读回覆盖掌与物体共同转动、物体单独旋转与错误目标 |
| DeepSeek | DS-H10-151 掌相对动作参考 | 自建已知答案并比对两项 Unity 工件 |
| DeepSeek | DS-H09-152 抓握支撑几何 | 计算投影边距，拒绝退化和错误输入，保留合成数据标记 |

GLM 的 PlayMode 定向命令以本机 Unity 2022.3.62f3c1 执行。PowerShell 从各自隔离工作树根目录运行，`$unityExe` 为本机既有二进制。使用独立测试 XML 与日志路径。选择对应任务的 fixture 名称。

```powershell
& $unityExe -batchmode -projectPath (Get-Location).Path -runTests -testPlatform PlayMode -testFilter PalmTranslationLabTests -testResults "$env:TEMP/PalmTranslationLabTests.xml" -logFile "$env:TEMP/PalmTranslationLabTests.log"
& $unityExe -batchmode -projectPath (Get-Location).Path -runTests -testPlatform PlayMode -testFilter PalmRotationLabTests -testResults "$env:TEMP/PalmRotationLabTests.xml" -logFile "$env:TEMP/PalmRotationLabTests.log"
```

轮询继续按 IN_PROGRESS、REWORK、READY 选取一个主任务。父任务状态保持原样，子任务的离线证据可用于后续集成。没有修改正式源码、重新起算 72 小时或新增预算。

