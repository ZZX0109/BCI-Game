# GitHub 更新 · 2026-12-01

经用户授权发布到远端工作分支，本机读取远端 refs 核对三个 SHA。

| 仓库 | GitHub 分支 | 远端 SHA | 内容 |
| --- | --- | --- | --- |
| UnityGame-for-BCI | codex/virtual-hand | 2e317d75709a1d87b862deb0d220ba71c7ee82de | 原 standalone Game04 资产、生成器、腕臂与全身模型快照，由 b7f6a04 快进 |
| UnityGame-for-BCI | codex/virtual-hand-reviewed-20261201 | d2f74a96f2166cec8c11cf79015f6d83a189f967 | 经审查的布局桥、FK、接触、骨架准入、腕臂、反馈基础和测试。独立新工作树 Unity EditMode 362/362 |
| BCI-Game | codex/virtual-hand-research-20261201 | c7c11610d700d016c75538e37550311d7448cb5e | DS/Codex 参考算法、标注、合成数值与接触真值、指标、自测和公共契约。887 项算法检查以及 86 项协议/工具检查通过 |

使用专用发布工作树整理已有验收源码和必要的可复算合成夹具。没有把原工作树的未提交内容、本地调度/权限文件、原始运行日志加入发布。未提交或仍在返工的 H07/H13 以及尚未通过合并验收的 H02 独立逐指控制组合不在本次 Unity 审查分支。历史 DS-H02-002 依赖本机旧版源码的复核资料仍在本地。正式主线未合并。

跨平台复验固定冻结 H05 的 Git 规范换行，校验和对应未修改的仓库夹具字节。Python 发布补入四份可公开随测试复现的纯合成对比轨迹与规范 LF 规则。

