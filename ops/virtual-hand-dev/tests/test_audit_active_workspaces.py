from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "audit_active_workspaces.py"
SPEC = importlib.util.spec_from_file_location("audit_active_workspaces", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AuditActiveWorkspacesTests(unittest.TestCase):
    def test_missing_and_clean_git_worktree_states(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            missing=MODULE.inspect_workdir(root/"missing")
            self.assertEqual(missing["status"], "MISSING")
            self.assertFalse(missing["exists"])

            repository=root/"repository"
            repository.mkdir()
            subprocess.run(["git","init",str(repository)],check=True,capture_output=True,text=True)
            subprocess.run(["git","-C",str(repository),"config","user.name","test"],check=True)
            subprocess.run(["git","-C",str(repository),"config","user.email","test@example.invalid"],check=True)
            (repository/"tracked.txt").write_text("ok\n",encoding="utf-8")
            subprocess.run(["git","-C",str(repository),"add","tracked.txt"],check=True)
            subprocess.run(["git","-C",str(repository),"commit","-m","initial"],check=True,capture_output=True,text=True)
            clean=MODULE.inspect_workdir(repository)
            self.assertEqual(clean["status"], "OK_CLEAN")
            self.assertTrue(clean["git_ok"])
            self.assertEqual(clean["dirty_entry_count"], 0)

            (repository/"tracked.txt").write_text("changed\n",encoding="utf-8")
            dirty=MODULE.inspect_workdir(repository)
            self.assertEqual(dirty["status"], "OK_DIRTY")
            self.assertEqual(dirty["dirty_entry_count"], 1)


if __name__ == "__main__":
    unittest.main()
