# DS-H05-002 Codex 独立复核

- 复核时间：2026-11-30 11:14（Asia/Shanghai）
- 实际执行路由：`tencent-tokenhub/deepseek-v4.1-flash`（DeepSeek Harness 会话回执；无模型替换证据）
- 隔离分支：`agent/deepseek-h05-golden-fixtures`
- 基线：`5d18001c7e10d86c3a776e2e38754454031c7fa7`
- 验收提交：`7463ccd2798ad41a2e494155e4af152eeec3efb1`（基线上唯一提交，未 push、未 merge）

## 范围与边界

提交新增 `research/virtual_hand/` 下的生成器、测试、报告、schema、manifest 和 26 个合成 fixture；没有修改 Unity 生产源码，没有安装依赖，也没有引入真实设备、患者或临床结论。`git diff --check 5d18001..7463ccd` 退出码为 0，验收时工作树为空。

## Codex 独立复算

```text
python research\virtual_hand\golden_fixtures.py --check research\virtual_hand\fixtures\h05
python -m unittest discover research\virtual_hand -v
```

结果：fixture 校验 `OK`；完整套件 170/170 PASS，退出码 0。其中包含 DS-H05-001 的 108 项基线及本任务新增测试。

复核结论：

- 26 个 fixture，覆盖 12 个族和至少 25 个不同姿态，满足 `>=16` 要求。
- 每个文件记录的 SHA-256、生成器/参考实现/schema provenance hash 及 corpus hash 均由测试复算。
- 两次临时目录生成按字节一致；canonical JSON、LF、负零和非有限数均有守卫。
- 左右手、根变换、局部无效传播、关节极限与四元数 `q/-q` 均有非退化测试。
- corpus 版本为 `H05-GOLDEN-1.0.0`；规范内记录的 corpus SHA-256 为 `7db73ebce8d0e505e691237b11891b061d4ffa3e083890874f5ef518f983dbec`。

## 决定

`ACCEPTED`。任务规格中的确定性、完整性、旧测试无回归、隔离范围和单提交要求均满足。该验收只冻结合成 Python oracle corpus；Unity 跨语言一致性仍由 `CODEX-H05-002` 与后续 GLM 输出单独验证。
