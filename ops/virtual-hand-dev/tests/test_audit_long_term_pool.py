from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "audit_long_term_pool.py"


class AuditLongTermPoolTests(unittest.TestCase):
    def test_machine_only_indexes_external_and_integration_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            specs = root / "state" / "task_specs"
            specs.mkdir(parents=True)

            external = {
                "id": "EXT-R19-PHYSICAL-GRASP",
                "owner": "codex",
                "parent_task_id": "NONE",
                "dependencies": [],
            }
            integration = {
                "id": "CODEX-R19-INTEGRATION-001",
                "owner": "codex",
                "parent_task_id": "EXT-R19-PHYSICAL-GRASP",
                "dependencies": ["EXT-R19-PHYSICAL-GRASP REVIEW_PENDING or ACCEPTED"],
            }
            frozen = {
                "id": "DS-H12-101",
                "owner": "deepseek",
                "parent_task_id": "NONE",
                "dependencies": [],
                "current_code": "PLANNED-FREEZE: replace through a versioned record",
            }
            for value in (external, integration, frozen):
                (specs / f"{value['id']}.v1.json").write_text(
                    json.dumps(value), encoding="utf-8"
                )

            freeze_path = root / "evidence" / "task-freezes" / "DS-H12-101-r19-v1.md"
            freeze_path.parent.mkdir(parents=True)
            freeze_path.write_text("# frozen\n", encoding="utf-8")

            tasks = [
                {
                    "id": "EXT-R19-PHYSICAL-GRASP",
                    "owner": "codex",
                    "state": "IN_PROGRESS",
                    "version": 3,
                    "spec_version": 1,
                    "h_module": "H09",
                    "priority": "P0",
                    "spec_path": "state/task_specs/EXT-R19-PHYSICAL-GRASP.v1.json",
                },
                {
                    "id": "CODEX-R19-INTEGRATION-001",
                    "owner": "codex",
                    "state": "TODO",
                    "version": 1,
                    "spec_version": 1,
                    "h_module": "H18",
                    "priority": "P0",
                    "spec_path": "state/task_specs/CODEX-R19-INTEGRATION-001.v1.json",
                },
                {
                    "id": "DS-H12-101",
                    "owner": "deepseek",
                    "state": "READY",
                    "version": 2,
                    "spec_version": 1,
                    "h_module": "H12",
                    "priority": "P0",
                    "spec_path": "state/task_specs/DS-H12-101.v1.json",
                    "evidence": "scope frozen in evidence/task-freezes/DS-H12-101-r19-v1.md",
                },
            ]
            meta = {"version": 1216}
            board = [f"<!-- BLACKBOARD_META {json.dumps(meta, separators=(',', ':'))} -->"]
            board.extend(
                f"<!-- TASK {json.dumps(task, separators=(',', ':'))} -->"
                for task in tasks
            )
            (root / "blackboard.md").write_text("\n".join(board) + "\n", encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--machine-only"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            index = json.loads((root / "state" / "long_term_task_index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["schema"], 2)
            self.assertEqual(index["task_count"], 3)
            self.assertEqual(index["generated_from"]["board_version"], 1216)
            indexed = {record["id"]: record for record in index["records"]}
            self.assertEqual(
                indexed["CODEX-R19-INTEGRATION-001"]["dependencies"],
                ["EXT-R19-PHYSICAL-GRASP"],
            )
            self.assertEqual(
                indexed["CODEX-R19-INTEGRATION-001"]["unaccepted_dependencies"],
                ["EXT-R19-PHYSICAL-GRASP"],
            )
            self.assertFalse(indexed["DS-H12-101"]["source_freeze_required"])
            self.assertEqual(
                indexed["DS-H12-101"]["source_freeze_record"],
                "evidence/task-freezes/DS-H12-101-r19-v1.md",
            )

            with (root / "state" / "long_term_dependency_edges.csv").open(
                encoding="utf-8-sig", newline=""
            ) as handle:
                edges = list(csv.DictReader(handle))
            self.assertEqual(len(edges), 1)
            self.assertEqual(edges[0]["dependency_id"], "EXT-R19-PHYSICAL-GRASP")
            self.assertEqual(edges[0]["dependency_state"], "IN_PROGRESS")
            self.assertFalse((root / "CURRENT_READY_QUEUE.md").exists())
            self.assertFalse((root / "LONG_TERM_ROADMAP_V112.md").exists())


if __name__ == "__main__":
    unittest.main()
