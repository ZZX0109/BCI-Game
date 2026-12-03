# Neuralife GLM 与 DHS 增量验收 · 2026-12-01

本轮读取同一 Blackboard 的待审台账，分别核对代码、锁定的任务规格与隔离分支。纳入提交截至 13:44（北京时间）的 11 项待审候选。DS-H14-020 当时为 IN_PROGRESS。DHS 沿用台账记录的既有固定会话。

Codex 在各自隔离任务项目中独立运行 Unity 2022.3.62f3c1 定向测试（EditMode 99/99、PlayMode 2/2）和 Python `-B -W error::ResourceWarning` 定向 unittest（290/290，全部退出 0）。`python_probes.py` 与 `python-probes.txt` 记录额外输入的复现。三项 GLM 额外边界来自独立源码审查，未把源审反例计入现有 Unity 用例。全量回归归入后续集成节点。

## 审查与交互建议

### GLM-H01-022 · REWORK

提交 `38ed613`，独立定向测试 14/14 EditMode，2/2 PlayMode。已有正常场景切换、共享绑定及禁用后恢复；源码边界仍漏掉禁用期间的模式/坐站请求。ApplyMode 和 SetBodyPose 在组件禁用期间继续写 Renderer.enabled；OnEnable 再抓取已写过的状态，退出第一人称时可能把隐藏状态当成原始状态。

返工与验收。在 FirstPersonVisibility 中分开请求状态和 renderer 生效状态。禁用期间只记录请求，不写 renderer；启用后恰好捕获一次原始状态。加一条直接经 GameIntegrationAdapter 的 PlayMode 用例：禁用→请求第一人称并切坐站→启用→第三人称，恢复原始 renderer 状态。资产缺少独立袖口分区继续单列。

### GLM-H07-013 · REWORK

提交 `fc6feb2`，独立定向测试 47/47 EditMode。新版本已补真实 provider pump；但 PumpSide 先把 lastEpoch 改成新 reason，再用它判重。旧帧 (1.0, 空) 后收到 (1.0, 新 reason) 会被当成同一快照提前丢弃，根本到不了 AcceptFrame。

返工与验收。复用 R13 已有来源 epoch/revision 判别，去重比较必须使用上一份未被覆盖的标识。加 attached-provider 同 timestamp 明确换源、重复快照、双手独立和换源后低时间戳用例。滤波作为路由接纳后的处理，不再增加一套输入所有权。

### GLM-H13-021 · REWORK

提交 `4012a03`，独立定向测试 38/38 EditMode。三个方法现在共用一道拒写门，但决策宿主只注册 HandTracking。FirstPersonHands 根的 sourceProvider/左右 driver 均未序列化绑定，默认无 provider 时 Awake 自停。DemoSceneBuilder 把宿主建成独立根且未注入 provider；现有测试验证无 provider 时不动作或外部手动关门，未验证真实路由的同帧唯一写入和回退。

返工与验收。以 R13 d06a32b 的 HandInputRouter 为唯一所有者，用最小补丁或迁移说明复用其优先级、epoch、接触权限和 K13 意图；停用候选独立 authority host 的生产接线。用标准双手预制体正常 Awake/Update 证明光学→控制器→回放、陈旧回放拒绝、左右混合模式及同帧不重复驱动。不要直接合并旧分支。

### DS-H01-151 · REWORK

提交 `f163e5f`，独立定向测试 49/49 unittest。重复行与非数轴对的旧问题已修复；为根节点同时试正/逆矩阵取最小误差无法统一父节点、骨骼和 mesh 空间。父旋转 +90°、子局部 +90°、mesh 单位、合法子 inverse bind -180° 的反例误报 1.5707963 rad。

返工与验收。用声明的坐标框架及父/mesh 变换将矩阵对齐，缺失时返回不可比较；保留重复行确定性和 malformed 类型化。加入合法非单位父级、非单位 mesh frame 与真实错轴的正负对照。

### DS-H02-021 · REWORK

提交 `6378d9c`，独立定向测试 33/33 unittest。缺失 R 侧观测与明确测得 R=0 产生完全相同的耦合矩阵。用 command.get(name, 0.0) 会把掉样包装成零串扰。

返工与验收。要求每个被评分通道显式给出观测，或接受独立 validity mask 并报告有效分母/拒绝。固定规范 channel→hand 映射，补左/右漏通道与真实零读数对照。

### DS-H06-021 · REWORK

提交 `80ac515`，独立定向测试 34/34 unittest。目标 [0,0,0] 低于模块声明的最短半径 0.02 m，却被标 REACHABLE；求解未收敛，腕残差 0.16350 m。

返工与验收。区分内半径、外半径、关节限位与迭代不收敛。长度解析门先拒绝半径内外确定不可达点；未求解成功的角限内点不得仅凭半径贴可达标签。补内外边界与限位反例。

### DS-H09-020 · REWORK

提交 `d3b34dc`，独立定向测试 34/34 unittest。使用同一索引配对而非时间：物体 t=0 在 0 m，t=1 在 0.20 m，握点仅 t=1 在 0.22 m。实际同刻距离 0.02 m，算法报告 0.22 m 并误记丢落。

返工与验收。先验证两条序列各自时间单调，用声明时间容差匹配或明确限制内插值，缺可比样本时标记降级。补不等采样率、错位、重复时间与少样本反例。保留 Up/Cancel 及无握力声明。

### DS-H09-152 · REWORK

提交 `6ad71a4`，独立定向测试 27/27 unittest。算法将全部点的均值当作目标，忽略规格要求的显式 target、plane origin 和有效标记。同一个三角形内外两目标都返回 +0.008 m，一点 invalid 后只剩两点仍返回 ok。

返工与验收。以给定 plane origin 构造基、筛选有效点并投影指定目标；区分 inside/boundary/outside/degenerate/rejected。补外点负距离、沿法线共同平移、无效点导致退化及输入排列不变。

### DS-H10-151 · REWORK

提交 `265fd30`，独立定向测试 40/40 unittest。解析阶段先校验 declared readback，坏回读会导致独立重算直接拒绝；对角位置误差向量范数 1.55885e-4 m 也被按最大轴 9e-5 m 记作通过 1e-4 m 门。

返工与验收。独立解析和计算仅使用原始姿态；比对阶段才校验回读并出类型化诊断，位置误差按共同冻结的向量范数，默认 Unity 门为 1e-4 m / 1e-3 rad。保留分开的 R13/Unity 集成门与合成 1e-9 容差。

### DS-H12-151 · REWORK

提交 `105cf97`，独立定向测试 39/39 unittest。候选只能接收二维坐标，无法判别 signed normal；还将键宽设 18000 μm、行偏移设 0/0/9500、v 原点设 -1000，均偏离已冻结规格。

返工与验收。逐字对齐 v1 规格的 17000 μm 键、三行偏移 0/4750/14250、v 原点和轴映射，支持 |n|≤6000 μm；有符号米换算使用 midpoint-away-from-zero。独立固定 ±6000/±6001、行偏移和边界预期，不沿用由旧布局生成的真值。

### DS-H15-022 · REWORK

提交 `b98b18f`，独立定向测试 34/34 unittest。用 bool(value) 且缺省 True。固定样本 tracking_valid='false' 或缺字段时都输出 authority=1.0，违反失追下不得辅助的关键门。

返工与验收。生产安全状态要求显式 JSON boolean，非法/缺失时类型化拒绝或权限归零；三个门逐一加字符串、缺字段、null、真实 false。仿真的混合式辅助与 R13 已冻结加法合同单独说明，移植前先做契约映射。

## 跨模型协作

GLM 优先解决 H13/H07 的 R13 路由与权限重叠；DHS 先封闭 H15 权限门，再修 H12 已冻结键盘几何和 H09 时间/空间真值。修订后 DHS 用独立合成数据复核 GLM 的 epoch/接触权限，GLM 以相同 fixture 走 Unity 路由。DS-H14-020 如仍在执行，先完成本项并保存证据再切换。

Unity 与 Python 证据是软件及合成输入验证。正式生产分支本轮未改动。
