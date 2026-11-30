# CODEX-H18-001 独立实现与验收报告

时间：2026-11-30（Asia/Shanghai）

分支/工作树：`agent/codex-h18-contract` / `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261130/codex-h18-contract`

基线：`5d18001`

边界：未修改 Unity 正式源码，未安装依赖，未 push/merge，未宣称真机或临床能力。

## 实际路由记录

本任务初稿阶段的运行时曾显示 `gpt-6.2-sol`，最终修订、对抗审查与验收阶段显示 `gpt-5.6-sol`。因此任务级路由按“发生过运行时切换”如实记录，不把整项工作冒充为单一模型执行；所有验收只依赖可复算源码、fixture、命令和退出码。

## 交付

- Draft 2020-12 结构 schema 与无第三方依赖的语义 validator；
- 26 个真实 XR Hands 关节的公共 payload，显式区分 27 槽旧内存表；
- measurement / active_user / assistance / final 四通道；
- 逐关节 `has_pose`、`valid`、`measured`、confidence 与 provenance；
- canonical/source 双时钟、共享 canonical origin、可表达 det ±1 的 convention basis，以及独立 source-origin proper pose；
- 跨引擎 typed-binary64 canonical checksum、golden bytes/digests 与 tamper gate；
- 26↔27 显式 adapter、已验收 DS-H05 fixture 的真实 wxyz→xyzw/坐标适配器；
- 自包含有效/无效 fixtures 与对抗测试。

## 独立审查闭环

三轮只读审查实际发现并修复：整数常量类型绕过、超大数崩溃、unhashable provenance 崩溃、左右手解剖轴误作共享轴、跨时钟误比较、逐关节混合 provenance 丢失、缺少 `has_pose`、反射无法由 quaternion 表达、26/27 直传错位、Python JSON checksum 跨语言不稳定、H05 测试依赖非祖先 Git object、迁移 helper bool/int 等值绕过及污染 slot 0。每一项均新增或强化了回归测试。

## 可复算结果

| 命令 | 结果 | 退出码 |
|---|---:|---:|
| `python -m unittest discover -s tests/virtual_hand -q` | 38/38 PASS | 0 |
| `python -m unittest discover -s research/virtual_hand -q` | 108/108 PASS | 0 |
| `python -m compileall -q tools/virtual_hand tests/virtual_hand` | PASS | 0 |
| `git diff --check` | PASS | 0 |
| `python tools/virtual_hand/validate_joint_frame.py tests/virtual_hand/fixtures/valid_bimanual_frame.json --checksum` | PASS；`1938019732b357b42d2f006b92d68a72b9439ba7aca34451c5b6e3cadfd875c2` | 0 |

已验收 H05 corpus 来源：`7463ccd:research/virtual_hand/fixtures/h05/H05-001.json`。本分支 vendor 的自包含 fixture canonical JSON SHA-256：`0993b84479d2f8f141d14eadd4032442faf78e839efbaa41aab36f03ec44aca5`。

## 验收结论与后续边界

公共 Python v1 契约满足本任务验收条件。它不代表 Unity 已接入；`GLM-H18-012` 仍须在 C# 侧实现 immutable copy、public/legacy layout bridge、时钟/坐标/provenance 映射与跨语言 golden digest，并独立复测后才能提升后续工程成熟度。
