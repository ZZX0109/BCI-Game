# GLM-H01-001 Codex 独立复核

- 复核时间：2026-11-28（Asia/Shanghai）
- 代理交付：`evidence/GLM-H01-001-baseline-audit.md`、`evidence/GLM-H01-001-symbol-matrix.csv`
- 范围检查：GLM worktree 仅出现未跟踪 `evidence/`，`git diff --check` 通过；未修改生产源码。

## 纠错

GLM 报告 §6/§8 称本机没有 Unity Editor，因此把测试标为 BLOCKED。该结论错误：仓库 `docs/VIRTUAL_HAND_PLAN.md` 和 `docs/IMPLEMENTATION_BRIEF.md` 均给出真实安装路径，Codex 也直接核实了：

`D:\SoftwareManagement\Unity\2022.3.62f3c1\Editor\Unity.exe`

GLM 只检查了若干常见目录，没有检查项目文档声明的非默认安装路径。故 B-2 应从“Editor 不存在”更正为“代理发现失败；Codex 已执行测试”。

## 独立实测

命令（未与 `-quit` 同用）：

```text
Unity.exe -batchmode -nographics -projectPath <isolated-glm-worktree> -runTests -testPlatform EditMode -testResults <mechanism-log>/editmode.xml -logFile <mechanism-log>/editmode.log
```

结果：144 项，143 PASS，1 FAIL，0 skipped，XML 记录持续 0.9916654 s。

唯一失败：

`AvatarBlueOutlineRenderTests.BlueStyleRendersSceneOcclusionAndRestoresOriginalMaterial`

失败原因：后方物体基线像素不匹配；实际 `RGBA(0.804, 0.804, 0.804, 0.804)`，期望 `RGBA(1.000, 0.000, 1.000, 1.000)`，定位到 `Assets/VirtualHand/Tests/Editor/AvatarBlueOutlineRenderTests.cs:27`。

原始证据：

- `logs/runs/GLM-H01-001/editmode.xml`
- `logs/runs/GLM-H01-001/editmode.log`

另有一条 2026-11-25 启动后滞留的 Game03 Unity 批处理进程；Codex 未结束该进程，Game04 测试使用独立 worktree 和独立 Unity 实例完成。

## 复核决定

静态审计主体进入 `REVIEW_PENDING`，不直接 ACCEPTED。最终验收必须同时处理：

1. 用 Unity 官方 XR Hands 枚举纠正 GLM 对 `TrackedJoint` “1:1 镜像”的未核结论；DeepSeek 已取得一手源码证据，指出 Wrist/Palm 与 EndMarker 冲突。
2. 保留上述 143/144 实测结果，不得把本轮写成全部测试 PASS。
3. 判断唯一渲染测试失败是已知环境敏感基线、既有缺陷还是当前回归；在闭合前不得宣称视觉运行时完整通过。
