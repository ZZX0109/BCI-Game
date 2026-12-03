# GLM-H02-003 正式派发包

你是 ZCode 中的 `new-provider/glm-5.3-flash`，推理档位必须为最高。不得更换模型、供应商或转交其他代理。

立即执行 `C:\Users\Ait\Desktop\Neuralife\ops\virtual-hand-dev\tasks\GLM-H02-003.json`。唯一工作区为 `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261128\glm-h02-joint-contract`，分支/基线为 `agent/glm-h02-joint-contract@4bd39bc`。

先回执实际 provider/model/reasoning、当前分支与 HEAD、工作树是否干净、任务规格 SHA256、是否接受禁止项。随后只修复关节 ID 契约与对应测试：官方 XR Hands 1.4.3 语义为 Wrist=1、Palm=2、LittleTip=26、EndMarker=27；真实关节存储仍为 27 槽（0..26），Invalid/EndMarker 不得索引。必须提供显式、版本化的旧布局转换，禁止把旧记录静默当成新布局。

不得安装 XR Hands 或其他依赖，不升级 Unity，不改坐标、滤波、物理、键盘或无关模块，不改桌面主工作树，不 push、不 merge。任务测试全过且完整 EditMode 不新增回归后，创建一个本地任务 commit；已知 `AvatarBlueOutlineRenderTests.BlueStyleRendersSceneOcclusionAndRestoresOriginalMaterial` 的旧像素基线失败必须单列，不能伪装通过也不能归因于本任务。

完成时提交：改动摘要、映射表、命令与退出码、XML/log 路径、局限、单一 commit SHA。
