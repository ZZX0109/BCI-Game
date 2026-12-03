# 虚拟手开发就绪单（2026-11-28）

结论：`READY_FOR_MANUAL_DISPATCH`；正式 72 小时自动调度仍为 `NOT_STARTED / GATED`。

## 已验收基线

- `GLM-H01-001`：`agent/glm-h01-vh72@4bd39bc`，完成 Game04 源码/资产/测试基线审计；Unity EditMode 143/144，保留 1 个既有视觉基线失败。
- `DS-H05-001`：`agent/deepseek-h05-vh72@5d18001`，独立 FK/IK/约束参考实现 108/108 通过；尚未集成 Unity。
- 协作控制面：37/37 测试通过，严格角色权限 `PROVISIONED`；GLM 与 DeepSeek 精确路由均已真实核验。

## 首个开发任务

- 任务：`GLM-H02-003`（P1 关节 ID 契约修复）。
- worktree：`C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261128\glm-h02-joint-contract`
- 分支：`agent/glm-h02-joint-contract`
- 基线：`4bd39bc`
- 规格：`tasks/GLM-H02-003.json`
- 派发文本：`tasks/DISPATCH-GLM-H02-003.md`
- 目标：修复 Wrist/Palm/EndMarker 数字语义，建立官方映射和显式旧版转换，不安装 XR Hands。

## 已冻结边界

- 人工隔离开发、本地任务 commit：已授权。
- 主工作树：保持 dirty 原状，不执行 stash/clean/reset/checkout。
- 不授权：push、merge、正式源码删除、安装依赖、Unity 升级、人体/临床实验。
- 本专项模型：仅 Codex、`new-provider/glm-5.3-flash`、`tencent-tokenhub/deepseek-v4.1-flash`；不调用 HY4/Luna/其他模型。

## 已知阻塞与非阻塞项

- 非阻塞：既有蓝色轮廓渲染测试 1 个像素基线失败，单独追踪，不得掩盖或算入 H02 新回归。
- 非阻塞：XR Hands 未安装、无真机；H02 只修复无包依赖的本地数字契约。
- 阻塞自动周期：生产 handler、预算门、Codex 自动路由仍未闭合。它们不阻止人工派发。
- 根级冲突已闭合为开发任务：官方 XR Hands 1.4.3 为 Wrist=1/Palm=2/EndMarker=27，现有镜像为 Palm=1/Wrist=2/EndMarker=26。

## 启动判定

派发前仅需确认 Blackboard 中 `GLM-H02-003` 为 `TODO`、worktree 干净且 ZCode 界面实际显示精确模型。任务完成后必须由 Codex 独立复跑测试并决定 `ACCEPTED` 或 `REWORK`。
