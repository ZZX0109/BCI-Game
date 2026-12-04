"""The four research views must project the canonical tasks exactly once."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import blackboardctl as ctl
import render_program_boards as views


class ProgramBoardTests(unittest.TestCase):
    def test_user_paused_directions_cannot_be_released_or_claimed(self):
        for module in ("B01", "B21", "C01", "C18"):
            for state in ("READY", "IN_PROGRESS"):
                with self.assertRaises(ctl.BlackboardError):
                    ctl.enforce_program_admission(module, state, ROOT)
            ctl.enforce_program_admission(module, "PAUSED", ROOT)
        ctl.enforce_program_admission("H02", "READY", ROOT)
        ctl.enforce_program_admission("S01", "READY", ROOT)

    def test_module_gate_accepts_four_directions_and_rejects_out_of_range(self):
        sample = json.loads(next((ROOT / "task_batches" / "program-init-20261204").glob("*.json")).read_text(encoding="utf-8"))
        for module in ("H18", "S12", "A18", "B21", "C18"):
            spec = {**sample, "h_module": module}
            ctl.validate_task_spec(spec)
        for module in ("S13", "A19", "B22", "C19", "H19"):
            with self.assertRaises(ctl.BlackboardError):
                ctl.validate_task_spec({**sample, "h_module": module})

    def test_canonical_tasks_are_partitioned_once_and_staleness_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "boards").mkdir()
            (root / "boards" / "catalog.json").write_bytes((ROOT / "boards" / "catalog.json").read_bytes())
            meta = '<!-- BLACKBOARD_META {"version":7} -->'
            task_h = '<!-- TASK {"id":"GLM-H02-001","h_module":"H02","state":"ACCEPTED","owner":"glm","priority":"P0","spec_version":1,"spec_path":"x"} -->'
            task_b = '<!-- TASK {"id":"GLM-B01-001","h_module":"B01","state":"TODO","owner":"glm","priority":"P0","spec_version":1,"spec_path":"y"} -->'
            board = "\n".join((meta, task_h, task_b))
            manifest = views.render(root, board)
            self.assertEqual(manifest["task_count"], 2)
            self.assertEqual(manifest["tasks_by_board"], {"S": 0, "A": 1, "B": 1, "C": 0})
            self.assertEqual(views.check(root, board)["status"], "CURRENT")
            self.assertEqual(views.check(root, board + "\n")["status"], "STALE")
            a = (root / "boards" / "A_BLACKBOARD.md").read_text(encoding="utf-8")
            b = (root / "boards" / "B_BLACKBOARD.md").read_text(encoding="utf-8")
            self.assertIn("GLM-H02-001", a)
            self.assertNotIn("GLM-H02-001", b)
            self.assertIn("GLM-B01-001", b)


if __name__ == "__main__":
    unittest.main()
