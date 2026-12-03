# Chrome 第八轮 · 本地证据裁决

1. GLM-H02-021 首先完成已存在的正常运行入口，并保留唯一左右源轮询。记录源声明的 ID 和掩码，不经缓存重建。H07 使用同一个接收点和已验收桥，保持每手一个待消费状态，拒绝数据不覆盖有效 pending。决定丢样策略时记录选择理由及 overrun，过滤后的 typed 样本只执行一次合法 26→27。H13 保持唯一的来源、过期与控制权裁决，同一逻辑拍使用相同的主机单调秒和同一个源段身份。区分“本拍有新测量”和“上次有效样本目前仍在授权期内”；显示持有单独保存。没有接受新样本时不重新驱动，过期、明确失效或者源段切换按原协议处理。
2. 在现有隔离任务上复现两条失败用例。左/右哨兵经正常 Unity 生命周期函数和真骨架读取，单侧无更新、无效和重复不抢走另一侧或之前有效 pending。全静默和持续重放在等时条件下给出同一一次性 Lost/Recovered，失追后旧显示保持但不存在新的控制输出或接触。用于确认接线的测试不得直接调用替代 reducer。重复入口核查写在原任务证据，增加实际生产调用方列表及独占状态写入位置即可。
3. H05 先修全局符号门与磁盘读回，再持久化已有 rig 资产中的至少一个非中立离线驱动样例。四元数正负整体等价，局部变号仅在实际角差超冻容差时拒绝。不要把未已冻结的分量阈值直接当角度阈值；沿用 DS schema 中定义的量纲和精度。三类证据保留。真实片段应记录绑定版本、目标和未变骨骼、20 控制和变换前后。观测骨骼变异须影响独立读回比较，避免只保存初始单位四元数。单控制样例按实际绑定验证受驱动骨骼。
4. 冻结待集成范围，先让 H02、H07、H13 的唯一运行链与 H05 输出产生实证。允许在未来经授权、满足原任务门禁后，用固定 SHA 的隔离基线做一次窄范围联合验证。现周期继续遵守禁止合并，本轮没有创建或发布候选集成提交。CODEX-INTEGRATION-001 保持 TODO；正式集成基线与收据须在参与分支验收后冻结。

## 已查对的一手参考

- Unity 2022.3 的旋转角 API 以度给出两旋转的差，范围 0–180。实际冻结阈值和对浮点边界的稳定性仍使用项目本身的回归。 [Quaternion.Angle](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Quaternion.Angle.html)
- 本地 Transform 成对读回使用父坐标系。实际样例另外明确根坐标系和世界坐标。 [Transform.GetLocalPositionAndRotation](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Transform.GetLocalPositionAndRotation.html)
- Unity 双精度系统时钟可返回相同的连续读数，不替代样本身份。 [Time.realtimeSinceStartupAsDouble](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/Time-realtimeSinceStartupAsDouble.html)
