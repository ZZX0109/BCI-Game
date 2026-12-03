# Chrome GPT 可见回复摘录 · cycle01-review-17-20261202-2219

2026-12-02 22:41:53.363 +08 从用户指定的 Chrome「检查虚拟手问题」回读。消息已结束，UI 标注思考 2m 41s。以下为实际可见答复中的摘录。页面代码块和表格的 UI 控件省略。Chrome 自报的阅读范围与 Codex 的独立源码检查分开记录。

> GLM-H17-103：维持ACCEPTED，但范围严格限定为Qt软件坐标映射与授权回放。设备标定仍是UNVERIFIED。 当前发布测试已在1000×700、1280×720两种真实QML画布上得到0 px目标中心残差，并覆盖停留、取消、换手和pursuit回放。

> Stage 2：维持REWORK。 14场景、56条轨迹流和静腕/腕驱动对照可以保留，但当前执行器仍按每次API调用执行3 mm/3°限幅；同一物理步使用新revision连续调用会累积至30 mm/45°。

> 现有Pointer适配器继续只负责画布映射、停留与模式逻辑。它不应读取设备SDK，也不应成为新的来源仲裁器。

> 在真实设备条件可用后，进行一个独立于游戏逻辑的九点标定与九点留出测试。

> 通过条件应先要求时间戳同一时钟域或有明确转换、所有延迟非负、拒绝样本不进入QML。首轮设备接入应报告中位数和P95；在没有真实设备数据前，不建议预设绝对毫秒门槛。

> 更高revision替换pending中的绝对目标；不执行额外MoveTowards/RotateTowards；低revision拒绝；同identity同payload为幂等；同identity不同payload拒绝为DuplicatePayloadConflict。

> 同一步新绑定不允许立即消费目标是建议规则，不是现有已验证行为。这样可以避免同一个物理步同时完成物权变化、reference变化和掌内执行，简化审计并消除到达顺序依赖。

> Left目标记录为invalidated；Transfer后仍只有一个Joint；Step N无相对目标写入；Right意图可被接纳，但仅在Step N+1产生1次commit；旧Left请求重放被拒绝。

> relative_target_commit只在PhysicsStep中产生，记录 physics step index、上一已提交目标、本次限速后目标、平移/旋转限幅、当前owner、epoch、generation、实际写入次数。
