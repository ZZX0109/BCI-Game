# Neuralife 虚拟手公共帧契约 v1

`neuralife.virtual-hand.joint-frame/1.0.0` 是 Qt、Unity、XR、BCI、EMG、回放和未来机器人适配器之间的引擎无关交换格式。它只允许匿名运动数据；校验器会拒绝额外的 `patient_id` 等字段，但无法从字符串内容判断真实身份，生产者仍须在写帧前完成去标识化。

## 关节布局与适配边界

公共 payload 固定使用 Unity XR Hands 1.4.3 的真实关节 ID `1..26`，`joints` 恰好包含 26 个对象并按 ID 升序排列。

| 值 | 含义 | 是否进入 payload |
|---:|---|---|
| 0 | `Invalid` / 旧表 slot 0 哨兵 | 否 |
| 1 | `BeginMarker` 的数值，同时也是 `Wrist` | 是 |
| 2 | `Palm` | 是 |
| 26 | `LittleTip` | 是 |
| 27 | `EndMarker` / `JointCount` 边界 | 否 |

公共索引公式是 `array_index = joint_id - 1`。`payload_joint_count=26`；`legacy_slot_count=27` 只描述含 slot 0 的旧内存表，不是 payload 长度。旧 `Palm=1/Wrist=2` 或按枚举值直接索引的 27 槽表只能作为适配器输入。必须显式执行 26↔27 转换，禁止把公共数组直接传给 `HandJointRetargeter` 一类按 enum 数值索引的消费者。

## 共享坐标、姿态空间与时钟

两只手共享同一个 `canonical_origin_id` 和固定右手坐标系：`+X=right`、`+Y=up`、`+Z=backward`。位置单位为米；每个关节的 `position_m` 和 `orientation_xyzw` 都是相对于该共享原点的**绝对姿态**，`parent_id` 只描述骨架拓扑，不表示局部姿态。四元数采用 `xyzw`，并使用唯一符号：先看 `w`，若为零再按 `z,y,x`，第一个非零分量必须为正。

每个通道的 `timestamp_s` 已映射到顶层 `clock_domain`，因此可以与顶层时间比较。来源时间另存为必填的 `source_timestamp_s` 与 `source_clock_domain`；两者不能直接和 canonical 时间比较。没有设备原始时钟的合成来源必须明确把 canonical clock 作为自己的 source clock，不能留下不可审计的时间空洞。

每个通道声明 `source_id`、`source_origin_id` 和 `source_to_canonical`。后者把坐标约定变换与原点刚体姿态分开：`C` 是行主序正交基矩阵（`det(C)=+1` 或 `-1`），`Q,t` 是 source origin 在 canonical frame 中的 proper rotation 与平移：

```text
p_c = R_Q (C p_s) + t
R_c = R_Q (C R_s C^-1)
```

`R_s`/`R_c` 是主动旋转矩阵，`R_Q` 来自 `origin_orientation_xyzw`。允许 `det(C)=-1`，因此 Unity 左手系、OpenXR 右手系和镜像来源都能被审计；单个旋转四元数不能表达这类反射。适配器输出的 `q_c` 必须由 `R_c` 转回 canonical `xyzw`。已有 DS-H05 参考运动学输出 `wxyz`，适配器须先按其坐标元数据构造 `R_s`，不得只交换数组后忽略轴变换，也不得对已经应用过 root transform 的 fixture 再重复应用一次。

## 四个独立通道和逐关节真实性

每只手同时包含 `measurement`、`active_user`、`assistance` 和 `final`。来源标签位于每个关节，允许同一帧中部分关节来自设备、部分来自滤波或预测：

- `measurement` 保存传感器、设备估计或其明确派生；
- `active_user` 保存由患者主动行为或意图推得的姿态，数值贡献另由 `active_contribution` 记录；`PRESET` 和 `MIRRORED` 不得冒充主动贡献；
- `assistance` 的逐关节 provenance 固定为 `ASSISTANCE_COMMAND`，控制权另由 `assistance_authority` 记录；
- `final` 的逐关节 provenance 固定为 `FINAL_OUTPUT`，表示真正交给渲染或下游控制器的姿态。

`active_contribution` 与 `assistance_authority` 均在 `[0,1]`，不强制相加为 1，因为约束、拒绝输入和安全裁剪可能改变最终结果。

三个状态量不可合并：

- `has_pose=false`：从未获得可呈现姿态，位置与旋转必须为 `null`，confidence 也为 `null`；
- `has_pose=true, valid=false`：可保留 held/predicted pose，但当前通道认为它无效；
- `measured=true`：必须同时 `has_pose=true, valid=true`，且 provenance 为 `RAW_SENSOR`、`DEVICE_ESTIMATE` 或 `FILTERED`。

`has_pose=false` 时 provenance 必须为 `NO_POSE`；它不是数据来源，而是防止 never-observed 关节伪装成设备姿态的显式哨兵。`valid` 表示该通道是否提供可用姿态，不等同于真实测量。预测、运动学推断、辅助与最终输出可以 valid，但不能 measured。`confidence` 是当前 pose 的来源置信度；无 pose 时禁止填写。

## 校验、校验和与篡改检测

JSON Schema 提供结构门禁，标准库校验器还检查精确类型、ID/父图、有限数值、单位四元数和 canonical 符号、正交/反射基、逐关节来源、数组别名、时间与 segment 连续性及未知字段。

```powershell
python tools/virtual_hand/validate_joint_frame.py tests/virtual_hand/fixtures/valid_bimanual_frame.json --checksum
python tools/virtual_hand/validate_joint_frame.py tests/virtual_hand/fixtures/valid_bimanual_frame.json --expected-checksum <sha256>
python -m unittest discover -s tests/virtual_hand -v
```

校验和采用 **Neuralife Semantic Canonical Encoding v1**，不依赖 Python、Qt 或 C# 的 JSON 数字格式：

- null/bool/string/array/object 都带类型和长度；对象键按 UTF-8 字节排序；
- 所有 JSON number 先要求有限且绝对值不超过 `2^53-1`，再编码为大端 IEEE-754 binary64；该统一范围避免同一 JSON 词法在全-double 与 int/float 分型解析器中产生不同结果；
- `10` 与 `10.0` 相同，`-0` 与 `+0` 相同；NaN、Infinity 及任何超出上述范围的 number（不只整数）都被拒绝；
- SHA-256 放在帧外传输/日志元数据中，避免自引用。

字节语法冻结如下；所有长度/计数均为 8 字节无符号大端整数，字符串为未规范化的 UTF-8：

| JSON 值 | 编码 |
|---|---|
| null | ASCII `n` |
| false / true | ASCII `f` / `t` |
| number | ASCII `d` + 8 字节 IEEE-754 binary64 大端 |
| string | ASCII `s` + UTF-8 字节长度 + UTF-8 payload |
| array | ASCII `a` + 元素数 + 各元素编码 |
| object | ASCII `o` + 成员数 + 按 key 的 UTF-8 字节升序排列的 key/value 编码 |

互操作 golden vectors：

| 输入 | canonical bytes（hex） | SHA-256 |
|---|---|---|
| `{}` | `6f0000000000000000` | `cf12b9aa38445e4bbff7e768dd4c1513951792683a39fde4bcbdb20ce9d7c1f9` |
| `{"a":1,"b":1.0,"z":-0.0}` | `6f000000000000000373000000000000000161643ff000000000000073000000000000000162643ff00000000000007300000000000000017a640000000000000000` | `b15c662311a654452c0e3d47ba4481d0add39e40854ec6686bb12e6c3a36ad52` |
| `{"手":[true,null,"é",1e-7]}` | `6f0000000000000001730000000000000003e6898b610000000000000004746e730000000000000002c3a9643e7ad7f29abcaf48` | `535b8e50d145d130ef716005c8d20beaef5da62b6b65cf9bd8fe5027a4397ef2` |

`--expected-checksum` 不匹配时退出码为 3。仓库测试固定跨语言实现可复算的 golden digest 和边界数字向量。

H05 adapter 集成测试使用仓内自包含的 `tests/virtual_hand/fixtures/h05_accepted_H05-001.json`；其来源为已验收提交 `7463ccd` 的 `H05-001.json`，canonical JSON SHA-256 为 `0993b84479d2f8f141d14eadd4032442faf78e839efbaa41aab36f03ec44aca5`。测试不依赖本地悬空 Git object。

## 连续帧和 segment 规则

传入 `previous_frame` 时，上一帧会先完整校验。同一 session 内：

- 相邻帧的 `frame_id` 不得重复；全 session 唯一性由日志索引负责；`sequence` 与顶层 canonical 时间必须严格递增；通道 canonical 时间及 source 时间不得倒退；
- layout、公共坐标、canonical clock/origin、source、source clock/origin 及 source-to-canonical 基不得静默改变；
- 设备切换、recenter、时钟重映射或坐标基变化必须开启新 session/segment；
- canonical 四元数符号门禁让单帧 checksum 唯一；跨越 180° 时 payload 仍可能发生等价符号跳变，插值消费者必须继续执行 dot-product shortest-arc 修正。

## 边界

该契约描述姿态、来源和控制权，不证明设备精度、患者主动性、真实接触力或临床疗效。GLM 当前的 `TrackedJointSample` 缺少 has-pose/measured/confidence/provenance，必须经过后续 H18 adapter 保守补齐，不能直接序列化为公共 v1；在 seam 扩展前，`IsValid=false` 只能保守映射为 `has_pose=false`。适配器必须保留原始来源，且不得由 final 输出反推患者贡献。
