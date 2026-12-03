# Codex 独立审查：ZCode 2026-11-30 15:50–15:55 批次

审查时间：2026-11-30 15:56–16:01 +08:00

实际 ZCode 路由（依据各任务提交证据）：`new-provider/glm-5.3-flash`，最高思考。

## GLM-H02-003 — ACCEPT

- 提交：`3311ccd977ecd2963031d4e53e2b735a35411679`
- 冻结检查器：`check_joint_ids.py audit-csharp --source .../HandJointRetargeter.cs`，退出码 0，`decision=ACCEPT`，`issues=[]`。
- Codex 独立 Unity 复跑：`HandSystemModuleTests`，32/32 PASS，退出码 0；原始结果位于 `C:/Users/Ait/AppData/Local/Temp/codex-review-glm-h02-003d-20261130-160109/results.xml`。
- ZCode 全量 EditMode 凭证：153/153 PASS，退出码 0。
- 结论：官方 `BeginMarker=1/Wrist=1/Palm=2/.../LittleTip=26/EndMarker=27` 顺序、外置 `JointCount=27`、显式 legacy 转换及哨兵拒绝均符合冻结契约。

## GLM-H16-021 — REWORK

- 提交：`32339ae9425bf1d36f8bc2446402f27eb2b1a4ac`
- 自测凭证：13/13 PASS，但未覆盖以下语义缺陷：
  1. `CommandId`、`Provenance`、`DeclaredFrame` 仅用 `IsNullOrEmpty`，纯空白字符串仍会通过，违反“可追溯/可审计”约束。
  2. 三类不同错误统一返回 `UnknownBodyTarget`，调用方不能获得准确 typed refusal。
  3. 注释声称非归一化剂量会声明 SI 单位，但命令没有剂量单位字段；`DoseNormalized=false` 时任意有限上界均可通过，剂量契约不闭合。
  4. `ReplayInto` 直接调用目标 `Submit`，绕过 `Accepts`、时钟/TTL、去重及验证路径，不能作为安全回放入口。
- 返工验收：增加独立拒绝码/单位契约；空白输入拒绝；回放必须经验证分发路径或明确标为 unsafe raw copy 并禁止用于执行；补充非空洞测试。

## GLM-H01-021 — REWORK

- 提交：`6e2a3929798ceea7d9ecf7935cd68a300ebfa808`
- 自测凭证：10/10 PASS，但未覆盖以下 admission-gate 漏洞：
  1. `NaN` 骨长、皮肤权重、轴分量会穿过当前 `<=` / `>` 比较并被接受。
  2. 右手镜像仅用 `AxisX.x > 0.5` 判断，依赖世界轴方向，不能验证反射/基底手性；合法旋转后的 rig 会误判或漏判。
  3. `SkinWeightSum` 是每骨一个标量，无法验证顶点权重归一化、负权重或超范围单权重，未实现真实 skin-weight gate。
  4. 固定拓扑检查先于 cycle 检查，导致 `CYCLE` 分支实际上不可达；现有测试允许以 `TOPOLOGY/ROOT/...` 代替 `CYCLE`，不能证明循环检测实现有效。
- 返工验收：所有数值先做 finite 检查；用明确的镜像/坐标约定或矩阵 determinant 与配对参考验证；改为逐顶点 influence 数据并校验非负、上限、总和；提供真正命中每个拒绝码的非空洞测试。
