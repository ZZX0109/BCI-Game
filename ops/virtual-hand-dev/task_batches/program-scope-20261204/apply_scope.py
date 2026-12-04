#!/usr/bin/env python3
"""Record the user's 2026-12-04 S/A/B/C scope decision through the Codex gateway."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))
import blackboardctl as board


OP_ID = "codex-sabc-scope-hold-20261204"
HEADING = "## 2026-12-04 四方向范围收束"
NOTE = """## 2026-12-04 四方向范围收束
- 当前开发聚焦 A 虚拟人体：以既有虚拟手为基线，继续完善双侧腕手、上肢运动、接触、自由抓握和康复交互。虚拟轮椅与机械臂是后续可对接的虚拟系统目标；A 仅保留人体动作、目标和控制接口的兼容规划，不把 B 的设备本体开发算作 A 已交付。
- S 仅承担 A 当前所需的公共契约支持；S01/S06 的初始规格仍为 TODO，不因本次建板自动派发。
- B 辅助设备与 C 眼动视觉按用户最新指示暂停开放。B01/B02/C01/C02 四项已登记规格保留历史并置 PAUSED；catalog admission=PAUSED_BY_USER，控制器拒绝 B/C READY 登记或领取。未来恢复须有新的用户范围指令并重新核对源码、依赖、基线和权限。
- 正式周期仍为 SAFE_STOP；本次范围调整没有启动模型、真机、人体实验或新的预算周期。
"""


def main() -> int:
    board.set_root(ROOT)
    gateway = ROOT / "bin" / "role_blackboard.py"
    for _ in range(4):
        current = board.read_board()
        if HEADING in current:
            print("scope note already present")
            return 0
        version = board.parse_meta(current)["version"]
        start, end = board.region_bounds(current, "00")
        body = current[start:end].strip() + "\n\n" + NOTE
        with tempfile.TemporaryDirectory(prefix="neuralife-scope-") as temp:
            path = Path(temp) / "region00.md"
            path.write_text(body, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(gateway), "--root", str(ROOT), "--role", "codex",
                 "update-region", "--op-id", OP_ID, "--expected-version", str(version),
                 "--region", "00", "--content-file", str(path)],
                capture_output=True, text=True, check=False,
            )
        if proc.returncode == 0:
            print(proc.stdout)
            return 0
        if "version conflict" not in proc.stderr:
            raise RuntimeError(proc.stderr or proc.stdout)
    raise RuntimeError("shared Blackboard kept changing during scope update")


if __name__ == "__main__":
    raise SystemExit(main())
