from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


OPS = Path(__file__).resolve().parents[1]
BIN = OPS / "bin"


def load_module(name: str):
    spec = importlib.util.spec_from_file_location(name, BIN / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    return module


bb = load_module("blackboardctl")
scheduler = load_module("scheduler")
routes = load_module("routecheck")
chrome = load_module("chrome_exchange")
dispatch = load_module("manual_dispatch")
worker = load_module("worker")
sys.modules.setdefault("worker", worker)
role_gateway = load_module("role_blackboard")

TEST_TOKENS = {
    "codex": "codex-test-token-0001",
    "glm": "glm-test-token-0000002",
    "deepseek": "deepseek-test-token-03",
    "luna": "luna-test-token-00005",
    "chrome": "chrome-test-token-0004",
}


def provision_auth(root: Path):
    bb.set_root(root)
    for role, token in TEST_TOKENS.items():
        os.environ[bb.TOKEN_ENV[role]] = token
    return bb.cmd_provision_auth(argparse.Namespace(force=False))


class TempRoot(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()


class BlackboardTests(TempRoot):
    def setUp(self):
        super().setUp()
        bb.set_root(self.root)
        self.tokens = TEST_TOKENS
        provision_auth(self.root)
        bb.cmd_init(argparse.Namespace(force=False))

    def version(self):
        return bb.parse_meta(bb.read_board())["version"]

    def test_role_permissions_and_version_conflict(self):
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="bad", expected_version=1, retry_conflicts=0, region="00", content="forbidden", content_file=None))
        bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="ok", expected_version=1, retry_conflicts=0, region="02", content="## GLM own region", content_file=None))
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="deepseek", op_id="stale", expected_version=1, retry_conflicts=0, region="03", content="stale", content_file=None))

    def test_idempotent_op_id(self):
        args = argparse.Namespace(actor="glm", op_id="same-op", expected_version=1, retry_conflicts=0, region="02", content="first", content_file=None)
        first = bb.cmd_update_region(args)
        replay = bb.cmd_update_region(args)
        self.assertEqual(first["status"], "APPLIED")
        self.assertEqual(replay["status"], "IDEMPOTENT_REPLAY")
        self.assertEqual(first["version"], replay["version"])

    def add_task(self, task_id="T-H02-001", owner="glm"):
        spec = {
            "id": task_id,
            "h_module": "H02",
            "phase": "P0",
            "owner": owner,
            "spec_version": 1,
            "priority": "P0",
            "problem": "verified problem",
            "current_code": "inspected:file:line",
            "dependencies": ["NONE: verified"],
            "workdir": "C:/planned/worktree",
            "git_baseline": "branch@abcdef; clean",
            "targets": {"files": ["PLANNED:file"], "classes": ["PLANNED:class"], "functions": ["PLANNED:function"]},
            "change_plan": {"add": ["add"], "modify": ["modify"], "preserve": ["preserve"]},
            "algorithm": {"method": "method", "rationale": "rationale"},
            "io": {"inputs": ["input"], "outputs": ["output"]},
            "data_contract": {"coordinates": ["right-handed"], "units": ["metres"], "provenance": ["sensor"], "permissions": ["authorized"]},
            "deliverables": ["evidence/file"],
            "steps": ["inspect", "implement", "test"],
            "acceptance": ["command exits 0"],
            "edge_cases": ["occlusion"],
            "experiments": ["baseline"],
            "tests": {"unit": ["unit"], "integration": ["integration"], "visual": ["visual"]},
            "metrics": ["error <= threshold"],
            "reproduce_commands": ["python test.py"],
            "artifacts": ["evidence/result.json"],
            "downstream_dependencies": ["NONE: verified"],
            "rollback": ["revert isolated commit"],
            "forbidden_scope": ["no formal source overwrite"],
        }
        path = self.root / "task.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        return bb.cmd_add_task(argparse.Namespace(actor="codex", op_id=f"add-{task_id}", expected_version=self.version(), retry_conflicts=0, task_id=task_id, owner=owner, spec_file=str(path)))

    def transition(self, actor, task_id, task_version, state, op):
        return bb.cmd_transition_task(argparse.Namespace(actor=actor, op_id=op, expected_version=self.version(), retry_conflicts=0, task_id=task_id, expected_task_version=task_version, to_state=state, evidence=f"evidence:{op}"))

    def test_task_state_machine_and_codex_only_acceptance(self):
        self.add_task()
        board = bb.read_board()
        self.assertIn("`T-H02-001` — **TODO**", board)
        self.assertIn("#### 待办", board)
        self.assertIn("任务总数：1", board)
        with self.assertRaisesRegex(bb.BlackboardError, "only codex may release TODO"):
            self.transition("glm", "T-H02-001", 1, "READY", "self-release")
        self.transition("codex", "T-H02-001", 1, "READY", "release")
        self.transition("glm", "T-H02-001", 2, "IN_PROGRESS", "begin")
        board = bb.read_board()
        self.assertIn("`T-H02-001` — **IN_PROGRESS**", board)
        self.transition("glm", "T-H02-001", 3, "REVIEW_PENDING", "submit")
        with self.assertRaises(bb.BlackboardError):
            self.transition("glm", "T-H02-001", 4, "ACCEPTED", "self-accept")
        accepted = self.transition("codex", "T-H02-001", 4, "ACCEPTED", "accept")
        self.assertEqual(accepted["status"], "APPLIED")
        board = bb.read_board()
        self.assertIn('- [x] `T-H02-001` — **ACCEPTED**', board)
        completed = board.split("#### 已完成 / 已关闭", 1)[1]
        self.assertIn("T-H02-001", completed)

    def test_codex_versions_nonterminal_task_spec_atomically(self):
        self.add_task(task_id="CODEX-H09-001", owner="codex")
        old_path = self.root / "state" / "task_specs" / "CODEX-H09-001.v1.json"
        old_bytes = old_path.read_bytes()
        candidate = json.loads(old_bytes.decode("utf-8"))
        candidate["spec_version"] = 2
        candidate["dependencies"] = ["EXT-R19-PHYSICAL-GRASP ACCEPTED"]
        candidate_path = self.root / "candidate-v2.json"
        candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

        result = bb.cmd_version_task_spec(argparse.Namespace(
            actor="codex",
            op_id="version-codex-h09",
            expected_version=self.version(),
            retry_conflicts=0,
            task_id="CODEX-H09-001",
            expected_task_version=1,
            spec_file=str(candidate_path),
            evidence="R19 replaces the cancelled legacy runtime dependency",
        ))
        self.assertEqual(result["spec_version"], 2)
        self.assertEqual(old_path.read_bytes(), old_bytes)
        new_path = self.root / "state" / "task_specs" / "CODEX-H09-001.v2.json"
        self.assertTrue(new_path.exists())
        task = next(task for _match, task in bb.task_objects(bb.read_board()) if task["id"] == "CODEX-H09-001")
        self.assertEqual(task["state"], "TODO")
        self.assertEqual(task["version"], 2)
        self.assertEqual(task["spec_version"], 2)
        self.assertEqual(task["spec_path"], "state/task_specs/CODEX-H09-001.v2.json")

        with self.assertRaisesRegex(bb.BlackboardError, "advance exactly once"):
            bb.cmd_version_task_spec(argparse.Namespace(
                actor="codex",
                op_id="repeat-version-codex-h09",
                expected_version=self.version(),
                retry_conflicts=0,
                task_id="CODEX-H09-001",
                expected_task_version=2,
                spec_file=str(candidate_path),
                evidence="must reject a repeated spec version",
            ))

    def test_paused_task_can_be_respecified_without_resuming(self):
        self.add_task(task_id="DS-H16-101", owner="deepseek")
        self.transition("codex", "DS-H16-101", 1, "PAUSED", "pause-for-handoff")
        old_path = self.root / "state" / "task_specs" / "DS-H16-101.v1.json"
        candidate = json.loads(old_path.read_text(encoding="utf-8"))
        candidate["spec_version"] = 2
        candidate["planning_status"] = "LUNA_REVIEW_READY"
        candidate_path = self.root / "paused-candidate-v2.json"
        candidate_path.write_text(json.dumps(candidate), encoding="utf-8")

        result = bb.cmd_version_task_spec(argparse.Namespace(
            actor="codex", op_id="version-paused-h16", expected_version=self.version(),
            retry_conflicts=0, task_id="DS-H16-101", expected_task_version=2,
            spec_file=str(candidate_path), evidence="freeze review scope while paused",
        ))
        self.assertEqual(result["spec_version"], 2)
        task = next(task for _match, task in bb.task_objects(bb.read_board()) if task["id"] == "DS-H16-101")
        self.assertEqual(task["state"], "PAUSED")
        self.assertEqual(task["spec_version"], 2)

    def test_acceptance_requires_evidence_and_cancel_is_codex_only(self):
        self.add_task(task_id="T-H02-ACCEPT", owner="glm")
        self.transition("codex", "T-H02-ACCEPT", 1, "READY", "release-a")
        self.transition("glm", "T-H02-ACCEPT", 2, "IN_PROGRESS", "begin-a")
        self.transition("glm", "T-H02-ACCEPT", 3, "REVIEW_PENDING", "submit-a")
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_transition_task(argparse.Namespace(actor="codex", op_id="empty-accept", expected_version=self.version(), retry_conflicts=0, task_id="T-H02-ACCEPT", expected_task_version=4, to_state="ACCEPTED", evidence=""))
        self.add_task(task_id="T-H02-CANCEL", owner="glm")
        with self.assertRaises(bb.BlackboardError):
            self.transition("glm", "T-H02-CANCEL", 1, "CANCELLED", "self-cancel")
        result = self.transition("codex", "T-H02-CANCEL", 1, "CANCELLED", "user-directed")
        self.assertEqual(result["status"], "APPLIED")

    def test_todo_can_be_blocked_with_evidence(self):
        self.add_task(task_id="T-H03-BLOCK", owner="deepseek")
        result = self.transition("deepseek", "T-H03-BLOCK", 1, "BLOCKED", "missing-device")
        self.assertEqual(result["status"], "APPLIED")

    def test_message_state_machine(self):
        bb.cmd_append_message(argparse.Namespace(actor="glm", op_id="msg-add", expected_version=self.version(), retry_conflicts=0, message_id="M-001", to="deepseek", task_id="T-1", h_module="H02", severity="WARNING", evidence="e1", recommendation="review"))
        def move(actor, state, op):
            return bb.cmd_transition_message(argparse.Namespace(actor=actor, op_id=op, expected_version=self.version(), retry_conflicts=0, message_id="M-001", to_state=state, evidence=op))
        move("deepseek", "ACKNOWLEDGED", "ack")
        move("glm", "RESOLVED", "resolve")
        with self.assertRaises(bb.BlackboardError):
            move("deepseek", "VERIFIED", "bad-verify")
        move("codex", "VERIFIED", "verify")
        message = json.loads(next(bb.MESSAGE_RE.finditer(bb.read_board())).group(1))
        self.assertEqual(message["state"], "VERIFIED")
        self.assertIn("`M-001` **VERIFIED** glm → deepseek", bb.read_board())

    def test_codex_atomically_supersedes_only_open_messages_on_terminal_tasks(self):
        self.add_task(task_id="T-H02-DONE", owner="glm")
        self.add_task(task_id="T-H02-ACTIVE", owner="glm")
        bb.cmd_append_message(argparse.Namespace(
            actor="codex", op_id="msg-done", expected_version=self.version(), retry_conflicts=0,
            message_id="M-DONE", to="glm", task_id="T-H02-DONE", h_module="H02",
            severity="INFO", evidence="old", recommendation="obsolete instruction",
        ))
        bb.cmd_append_message(argparse.Namespace(
            actor="codex", op_id="msg-active", expected_version=self.version(), retry_conflicts=0,
            message_id="M-ACTIVE", to="glm", task_id="T-H02-ACTIVE", h_module="H02",
            severity="INFO", evidence="current", recommendation="keep open",
        ))
        self.transition("codex", "T-H02-DONE", 1, "CANCELLED", "superseded-task")
        with self.assertRaisesRegex(bb.BlackboardError, "only codex"):
            bb.cmd_supersede_terminal_messages(argparse.Namespace(
                actor="glm", op_id="bad-supersede", expected_version=self.version(), retry_conflicts=0,
                evidence="not permitted",
            ))
        result=bb.cmd_supersede_terminal_messages(argparse.Namespace(
            actor="codex", op_id="supersede-terminal", expected_version=self.version(), retry_conflicts=0,
            evidence="terminal task history retained; instruction no longer executable",
        ))
        self.assertEqual(result["message_count"], 1)
        messages={json.loads(match.group(1))["id"]:json.loads(match.group(1)) for match in bb.MESSAGE_RE.finditer(bb.read_board())}
        self.assertEqual(messages["M-DONE"]["state"], "SUPERSEDED")
        self.assertEqual(messages["M-ACTIVE"]["state"], "OPEN")
        self.assertEqual(messages["M-DONE"]["recommendation"], "obsolete instruction")
        self.assertIn("terminal task history retained", messages["M-DONE"]["transition_evidence"])

    def test_batch_registration_is_one_version_and_records_dispatch_source(self):
        batch_dir = self.root / "tasks"
        batch_dir.mkdir()
        template = json.loads((OPS / "config" / "TASK_SPEC_TEMPLATE.json").read_text(encoding="utf-8"))
        for task_id, owner in (("BATCH-GLM-001", "glm"), ("BATCH-DS-001", "deepseek")):
            spec = dict(template)
            spec["id"] = task_id
            spec["owner"] = owner
            (batch_dir / f"{task_id}.json").write_text(json.dumps(spec), encoding="utf-8")
        result = bb.cmd_register_batch(argparse.Namespace(
            actor="codex", op_id="batch-1", expected_version=1, retry_conflicts=0,
            tasks_dir=str(batch_dir), pattern="*.json", source="manual_codex_user_dispatch",
        ))
        self.assertEqual(result["task_count"], 2)
        self.assertEqual(result["version"], 2)
        tasks = [json.loads(match.group(1)) for match in bb.TASK_RE.finditer(bb.read_board())]
        self.assertEqual({task["source"] for task in tasks}, {"manual_codex_user_dispatch"})
        self.assertTrue((self.root / "state" / "task_specs" / "BATCH-GLM-001.v1.json").exists())
        audit = [json.loads(line) for line in (self.root / "logs" / "audit" / "blackboard.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(audit[-1]["task_count"], 2)
        manifest = json.loads((self.root / "state" / "blackboard_transactions" / "batch-1.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "COMMITTED")

    def test_batch_version_conflict_does_not_install_specs(self):
        batch_dir = self.root / "tasks"
        batch_dir.mkdir()
        spec = json.loads((OPS / "config" / "TASK_SPEC_TEMPLATE.json").read_text(encoding="utf-8"))
        spec["id"] = "BATCH-CONFLICT"
        (batch_dir / "BATCH-CONFLICT.json").write_text(json.dumps(spec), encoding="utf-8")
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_register_batch(argparse.Namespace(
                actor="codex", op_id="batch-conflict", expected_version=99, retry_conflicts=0,
                tasks_dir=str(batch_dir), pattern="*.json", source="manual_codex_user_dispatch",
            ))
        self.assertFalse((self.root / "state" / "task_specs" / "BATCH-CONFLICT.v1.json").exists())

    def test_next_mutation_rolls_back_abandoned_prepared_batch(self):
        orphan = self.root / "state" / "task_specs" / "ORPHAN.v1.json"
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_text("{}", encoding="utf-8")
        transactions = self.root / "state" / "blackboard_transactions"
        transactions.mkdir(parents=True, exist_ok=True)
        manifest_path = transactions / "abandoned.json"
        manifest_path.write_text(json.dumps({
            "schema": 1, "status": "PREPARED", "op_id": "abandoned",
            "from_version": 1, "to_version": 2, "task_ids": ["ORPHAN"],
            "spec_paths": ["state/task_specs/ORPHAN.v1.json"], "board_sha256": "not-the-current-board",
        }), encoding="utf-8")
        bb.cmd_update_region(argparse.Namespace(
            actor="glm", op_id="after-crash", expected_version=1, retry_conflicts=0,
            region="02", content="recovered transaction", content_file=None,
        ))
        self.assertFalse(orphan.exists())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "ROLLED_BACK_RECOVERED")

    def test_20261130_inventory_registers_seventeen_new_specs(self):
        for task_id in ("GLM-H01-001", "GLM-H02-003", "DS-H05-001"):
            spec = json.loads((OPS / "tasks" / f"{task_id}.json").read_text(encoding="utf-8"))
            bb.cmd_add_task(argparse.Namespace(
                actor="codex", op_id=f"seed-{task_id}", expected_version=self.version(), retry_conflicts=0,
                task_id=task_id, owner=spec["owner"], spec_file=str(OPS / "tasks" / f"{task_id}.json"),
                source="migration",
            ))
        result = bb.cmd_register_batch(argparse.Namespace(
            actor="codex", op_id="batch-20261130", expected_version=self.version(), retry_conflicts=0,
            tasks_dir=str(OPS / "tasks"), pattern="*.json", skip_existing=True,
            source="manual_codex_user_dispatch",
        ))
        self.assertEqual(result["task_count"], 17)
        self.assertEqual(len(list(bb.TASK_RE.finditer(bb.read_board()))), 20)

    def test_region_update_cannot_delete_structured_history(self):
        self.add_task()
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="erase", expected_version=self.version(), retry_conflicts=0, region="02", content="history removed", content_file=None))
        text = bb.read_board()
        start, end = bb.region_bounds(text, "02")
        body = text[start:end]
        tampered = body.replace('"state":"TODO"', '"state":"FAILED"')
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="tamper", expected_version=self.version(), retry_conflicts=0, region="02", content=tampered, content_file=None))
        injected = body + '\n<!-- TASK {"id":"INJECTED"} -->\n'
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="inject", expected_version=self.version(), retry_conflicts=0, region="02", content=injected, content_file=None))

    def test_strict_role_auth_rejects_wrong_token(self):
        os.environ[bb.TOKEN_ENV["glm"]] = "wrong-token-value-000"
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="wrong-auth", expected_version=1, retry_conflicts=0, region="02", content="not allowed", content_file=None))
        os.environ[bb.TOKEN_ENV["glm"]] = self.tokens["glm"]

    def test_each_role_token_hash_verifies(self):
        for role in ("codex", "glm", "deepseek", "chrome"):
            bb.authenticate(role)

    def test_task_schema_rejects_empty_gate(self):
        template = json.loads((OPS / "config" / "TASK_SPEC_TEMPLATE.json").read_text(encoding="utf-8"))
        template["id"] = "T-H01-BAD"
        template["metrics"] = []
        path = self.root / "bad-task.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_add_task(argparse.Namespace(actor="codex", op_id="bad-spec", expected_version=1, retry_conflicts=0, task_id="T-H01-BAD", owner="glm", spec_file=str(path)))

    def test_task_schema_rejects_wrong_type_and_transition_rechecks_immutable_hash(self):
        template = json.loads((OPS / "config" / "TASK_SPEC_TEMPLATE.json").read_text(encoding="utf-8"))
        template["id"] = "T-H01-TYPE"
        template["metrics"] = "not-an-array"
        path = self.root / "bad-type.json"
        path.write_text(json.dumps(template), encoding="utf-8")
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_add_task(argparse.Namespace(actor="codex", op_id="bad-type", expected_version=1, retry_conflicts=0, task_id="T-H01-TYPE", owner="glm", spec_file=str(path)))
        self.add_task(task_id="T-H02-IMMUTABLE", owner="glm")
        task = json.loads(next(m.group(1) for m in bb.TASK_RE.finditer(bb.read_board()) if json.loads(m.group(1))["id"] == "T-H02-IMMUTABLE"))
        immutable = self.root / task["spec_path"]
        immutable.chmod(0o666)
        immutable.write_text("{}", encoding="utf-8")
        with self.assertRaises(bb.BlackboardError):
            self.transition("glm", "T-H02-IMMUTABLE", 1, "IN_PROGRESS", "tampered-spec")

    def test_force_init_requires_codex_auth(self):
        os.environ[bb.TOKEN_ENV["codex"]] = "wrong-codex-token-000"
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_init(argparse.Namespace(force=True))
        os.environ[bb.TOKEN_ENV["codex"]] = self.tokens["codex"]

    def test_status_reads_scheduler_runtime_instead_of_hardcoding(self):
        scheduler_state = self.root / "state" / "scheduler.json"
        scheduler_state.write_text(json.dumps({"status": "RUNNING", "formal_cycle_started_at": "2026-11-27T00:00:00+08:00", "formal_cycle_deadline": "2026-11-30T00:00:00+08:00", "usage": {"cost": 1}}), encoding="utf-8")
        status = bb.cmd_status(argparse.Namespace())
        self.assertEqual(status["formal_cycle"]["state"], "RUNNING")

    def test_chrome_cannot_write(self):
        with self.assertRaises(bb.BlackboardError):
            bb.cmd_append_message(argparse.Namespace(actor="chrome", op_id="chrome-write", expected_version=1, retry_conflicts=0, message_id="M-C", to="codex", task_id="T", h_module="H01", severity="INFO", evidence="x", recommendation="x"))

    def test_concurrent_updates_preserve_both_messages(self):
        script = str(BIN / "blackboardctl.py")
        base = [sys.executable, script, "--root", str(self.root), "append-message"]
        commands = []
        for actor, target, msg in (("glm", "deepseek", "M-G"), ("deepseek", "glm", "M-D")):
            commands.append(base + ["--actor", actor, "--op-id", f"op-{msg}", "--expected-version", "1", "--retry-conflicts", "5", "--message-id", msg, "--to", target, "--task-id", "T-C", "--h-module", "H11", "--severity", "INFO", "--evidence", "concurrency-test", "--recommendation", "retain"])
        procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for cmd in commands]
        results = [p.communicate(timeout=15) + (p.returncode,) for p in procs]
        self.assertTrue(all(rc == 0 for _out, _err, rc in results), results)
        messages = [json.loads(m.group(1))["id"] for m in bb.MESSAGE_RE.finditer(bb.read_board())]
        self.assertCountEqual(messages, ["M-G", "M-D"])

    def test_snapshot_and_recovery(self):
        snap = bb.cmd_snapshot(argparse.Namespace(actor="codex", op_id="manual-snap", label="test"))
        bb.cmd_update_region(argparse.Namespace(actor="glm", op_id="change", expected_version=1, retry_conflicts=0, region="02", content="changed", content_file=None))
        recovered = bb.cmd_recover(argparse.Namespace(actor="codex", op_id="recover", expected_version=2, retry_conflicts=0, snapshot=snap["path"]))
        self.assertEqual(recovered["version"], 3)
        self.assertNotIn("changed", bb.read_board())

    def test_corrupt_board_recovery_preserves_bad_copy(self):
        snap = bb.cmd_snapshot(argparse.Namespace(actor="codex", op_id="before-corrupt", label="recovery"))
        (self.root / "blackboard.md").write_text("corrupt board bytes", encoding="utf-8")
        recovered = bb.cmd_recover(argparse.Namespace(
            actor="codex", op_id="recover-corrupt", expected_version=1, retry_conflicts=0, snapshot=snap["path"],
        ))
        self.assertEqual(recovered["version"], 2)
        preserved = Path(recovered["preserved_corrupt"])
        self.assertTrue(preserved.exists())
        self.assertEqual(preserved.read_text(encoding="utf-8"), "corrupt board bytes")


class SchedulerTests(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "config").mkdir()
        shutil.copy2(OPS / "config" / "scheduler.json", self.root / "config" / "scheduler.json")
        cfg_path = self.root / "config" / "scheduler.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["enabled"] = False
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        scheduler.set_root(self.root)
        provision_auth(self.root)

    def enable_production(self, budget=None):
        cfg_path = self.root / "config" / "scheduler.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["enabled"] = True
        cfg["jobs"][0]["handler"] = "mock-handler"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        (self.root / "state").mkdir(exist_ok=True)
        evidence_dir = self.root / "evidence"
        evidence_dir.mkdir()
        evidence = {}
        for key in ("route", "workspace", "m0_acceptance"):
            evidence_path = evidence_dir / f"{key}.json"
            record = {"status": "PASS", "kind": key}
            if key == "route":
                record["roles"] = {}
                observed = datetime.now(timezone.utc).astimezone().isoformat()
                route_roles = ["codex", "glm", "deepseek"] + list(cfg.get("optional_roles_enabled", []))
                for role in route_roles:
                    session_path = evidence_dir / f"route-{role}-session.json"
                    session_path.write_text(json.dumps({"role": role, "session": f"{role}-test-session"}), encoding="utf-8")
                    record["roles"][role] = {
                        "status": "MATCH", "session_id": f"{role}-test-session", "task_id": f"{role}-test-task",
                        "observed_at": observed,
                        "evidence": {"path": f"evidence/{session_path.name}",
                                     "sha256": hashlib.sha256(session_path.read_bytes()).hexdigest()},
                    }
            evidence_path.write_text(json.dumps(record), encoding="utf-8")
            evidence[key] = {"status": "PASS", "path": f"evidence/{key}.json", "sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest()}
        gate = {
            "schema": 1,
            "user_authorized": True,
            "authorization_reference": "test-only authorization fixture",
            "authorized_at": "2026-11-27T00:00:00+08:00",
            "budget": budget or {"limit": 1, "currency": "CNY", "stop_on_limit": True},
            "evidence": evidence,
            "formal_cycle_hours": 72,
        }
        candidate = self.root / "gate-candidate.json"
        candidate.write_text(json.dumps(gate), encoding="utf-8")
        scheduler.cmd_sign_gate(argparse.Namespace(input_file=str(candidate)))

    def test_production_disabled_and_simulation_keeps_config(self):
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.cmd_start(argparse.Namespace(at=None, simulation=False))
        result = scheduler.cmd_simulate(argparse.Namespace(minutes=240, step_minutes=30, anchor="2026-11-27T00:00:00+08:00"))
        self.assertFalse(result["production_enabled"])
        self.assertTrue(result["production_config_unchanged"])
        self.assertEqual(result["event_count"], 12)

    def test_simulation_pause_resume_does_not_become_production(self):
        scheduler.cmd_start(argparse.Namespace(at="2026-11-27T00:00:00+08:00", simulation=True))
        paused = scheduler.cmd_pause(argparse.Namespace(reason="test-pause"))
        self.assertEqual(paused["resume_target"], "RUNNING_SIMULATION")
        resumed = scheduler.cmd_resume(argparse.Namespace(reason="test-resume"))
        self.assertEqual(resumed["state"], "RUNNING_SIMULATION")
        stopped = scheduler.cmd_stop(argparse.Namespace(reason="test-stop"))
        self.assertEqual(stopped["state"], "STOPPED")

    def test_tick_deduplicates_same_schedule_slot(self):
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=True))
        args = argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=anchor)
        first = scheduler.cmd_tick(args)
        second = scheduler.cmd_tick(args)
        self.assertEqual(len(first["events"]), 2)
        self.assertEqual(second["events"], [])

    def test_deadline_safe_stop_and_retry_state(self):
        self.enable_production()
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        tick = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=None))
        queued = next(e for e in tick["events"] if e["job_id"] == "codex-light-review")
        failed = scheduler.cmd_complete(argparse.Namespace(run_id=queued["run_id"], success=False, failure=True, duration_seconds=1.0, tokens_in=0, tokens_out=0, cost=0.0))
        self.assertEqual(failed["run_status"], "RETRY_WAIT")
        deadline = scheduler.cmd_tick(argparse.Namespace(at="2026-11-30T00:00:00+08:00", anchor=None))
        self.assertEqual(deadline["events"][0]["kind"], "SAFE_STOP")
        self.assertEqual(scheduler.load_state()["status"], "SAFE_STOP")
        stopped_run = scheduler.load_state()["runs"][queued["run_id"]]
        self.assertEqual(stopped_run["status"], "PAUSED_BY_SAFE_STOP")
        self.assertEqual(scheduler.load_state()["resource_locks"], {})

    def test_formal_start_requires_complete_gate(self):
        cfg_path = self.root / "config" / "scheduler.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["enabled"] = True
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.cmd_start(argparse.Namespace(at=None, simulation=False))

    def test_stale_lock_is_audited_and_reclaimed(self):
        self.enable_production()
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        first = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=None))
        self.assertTrue(any(e["kind"] == "QUEUED" for e in first["events"]))
        state = scheduler.load_state()
        for lock_map in (state["resource_locks"], state["role_locks"]):
            for value in lock_map.values():
                value["acquired_at"] = anchor
        scheduler.atomic_json(scheduler.STATE, state)
        second = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:31:00+08:00", anchor=None))
        self.assertTrue(any(e["kind"] == "STALE_LOCK_RECLAIMED" for e in second["events"]))

    def test_foreground_run_loop_uses_external_clock_and_exits_bounded(self):
        self.enable_production()
        scheduler.cmd_start(argparse.Namespace(at=None, simulation=False))
        result = scheduler.cmd_run(argparse.Namespace(poll_seconds=0.01, once=False, max_ticks=3))
        self.assertEqual(result["status"], "RUN_LOOP_EXITED")
        self.assertEqual(result["ticks"], 3)
        self.assertEqual(result["scheduler_state"], "RUNNING")

    def test_recorded_cost_triggers_budget_safe_stop(self):
        self.enable_production()
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        tick = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=None))
        queued = next(e for e in tick["events"] if e["kind"] == "QUEUED")
        scheduler.cmd_complete(argparse.Namespace(run_id=queued["run_id"], success=True, failure=False, duration_seconds=5.0, tokens_in=10, tokens_out=20, cost=1.0))
        stopped = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:01:00+08:00", anchor=None))
        self.assertEqual(stopped["events"][0]["reason"], "budget limit reached")
        self.assertEqual(scheduler.load_state()["status"], "SAFE_STOP")

    def test_zero_additional_spend_allows_free_run_and_stops_on_first_positive_cost(self):
        self.enable_production({"limit": 0, "currency": "CNY", "stop_on_limit": True, "paid_calls_allowed": False})
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        tick = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=None))
        queued = next(event for event in tick["events"] if event["kind"] == "QUEUED")
        scheduler.cmd_complete(argparse.Namespace(run_id=queued["run_id"], success=True, failure=False,
            duration_seconds=1.0, tokens_in=1, tokens_out=1, cost=0.01, commit="abc", test="pass", result="paid receipt"))
        self.assertEqual(scheduler.load_state()["status"], "SAFE_STOP")
        self.assertEqual(scheduler.load_state()["usage"]["cost"], 0.01)

    def test_zero_budget_requires_explicit_no_paid_calls_policy(self):
        cfg_path = self.root / "config" / "scheduler.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")); cfg["enabled"] = True
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.validate_gate_fields({
                "user_authorized": True, "authorization_reference": "test", "authorized_at": "2026-11-30T00:00:00+08:00",
                "budget": {"limit": 0, "currency": "CNY", "stop_on_limit": True},
                "evidence": {}, "formal_cycle_hours": 72,
            }, scheduler.load_config())

    def test_automatic_run_caps_match_72_hour_theoretical_counts(self):
        cfg = scheduler.load_config()
        self.assertEqual(cfg["automatic_run_caps"], {
            "codex-light-review": 72, "codex-full-review-chrome": 36,
            "glm-engineering": 72, "deepseek-research-review": 48, "total": 228,
        })
        state = scheduler.initial_state()
        for index in range(72):
            state["runs"][f"glm-{index}"] = {"source": "automatic", "job_id": "glm-engineering", "status": "SUCCEEDED"}
        cap = scheduler.automatic_run_cap_reached(state, cfg)
        self.assertEqual(cap["job_id"], "glm-engineering")
        self.assertEqual(cap["count"], 72)

    def test_usage_values_cannot_be_negative(self):
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.cmd_complete(argparse.Namespace(run_id="none", success=True, failure=False, duration_seconds=-1, tokens_in=0, tokens_out=0, cost=0))

    def test_stop_cancels_unstarted_runs_and_clears_locks(self):
        self.enable_production()
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        tick = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T01:00:00+08:00", anchor=None))
        queued = next(e for e in tick["events"] if e["kind"] == "QUEUED")
        scheduler.cmd_stop(argparse.Namespace(reason="operator stop"))
        state = scheduler.load_state()
        self.assertEqual(state["runs"][queued["run_id"]]["status"], "CANCELLED")
        self.assertEqual(state["resource_locks"], {})
        self.assertEqual(state["role_locks"], {})

    def test_safe_stop_requests_checkpoint_for_running_work(self):
        state = scheduler.initial_state()
        state["runs"]["run-1"] = {"status": "RUNNING", "resource": "unity", "role": "glm"}
        state["resource_locks"]["unity"] = {"run_id": "run-1", "acquired_at": "2026-11-27T00:00:00+08:00"}
        state["role_locks"]["glm"] = {"run_id": "run-1", "acquired_at": "2026-11-27T00:00:00+08:00"}
        summary = scheduler.apply_stop_semantics(state, "SAFE_STOP", "deadline", datetime.now(timezone.utc).astimezone())
        self.assertEqual(summary["running_checkpoint_requested"], 1)
        self.assertEqual(state["runs"]["run-1"]["status"], "RUNNING")
        self.assertTrue(state["runs"]["run-1"]["needs_checkpoint"])
        self.assertEqual(state["resource_locks"], {})

    def test_all_four_jobs_have_real_builtin_handlers(self):
        cfg = scheduler.load_config()
        self.assertEqual(len(cfg["jobs"]), 4)
        self.assertTrue(all(job["handler"].startswith("builtin:") for job in cfg["jobs"]))
        self.assertTrue(all(job["handler"] in scheduler.HANDLERS for job in cfg["jobs"]))

    def test_all_periodic_jobs_have_one_authoritative_executor(self):
        cfg = scheduler.load_config()
        by_id = {job["id"]: job for job in cfg["jobs"]}
        for job_id in ("codex-light-review", "codex-full-review-chrome"):
            self.assertEqual(by_id[job_id]["execution_mode"], "ledger_only")
            self.assertEqual(by_id[job_id]["delegated_to"], "codex_app_heartbeat")
        self.assertEqual(by_id["glm-engineering"]["execution_mode"], "ledger_only")
        self.assertEqual(by_id["glm-engineering"]["delegated_to"], "zcode_native_automation")
        self.assertEqual(
            by_id["glm-engineering"]["native_automation_id"],
            "automation-73c3fc22-5950-4905-a42b-e77d5ecdfef8",
        )
        self.assertEqual(by_id["deepseek-research-review"]["execution_mode"], "ledger_only")
        self.assertEqual(
            by_id["deepseek-research-review"]["delegated_to"],
            "deepseek_harness_native_automation",
        )
        self.assertEqual(
            by_id["deepseek-research-review"]["native_automation_name"],
            "Neuralife-DeepSeek-90m",
        )

    def test_running_codex_ledger_job_never_calls_worker_bridge(self):
        self.enable_production()
        cfg_path = self.root / "config" / "scheduler.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["jobs"][0]["handler"] = "builtin:codex-light-review"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        scheduler.cmd_start(argparse.Namespace(at="2026-11-27T00:00:00+08:00", simulation=False))
        queued = scheduler.cmd_dispatch(argparse.Namespace(job_id="codex-light-review", task_id=None,
            run_id="codex-ledger-only-test", at="2026-11-27T00:01:00+08:00"))
        self.assertEqual(queued["status"], "QUEUED")
        result = scheduler.cmd_once(argparse.Namespace())
        self.assertEqual(result["outcomes"][0]["result"]["outcome"], "LOCAL_HANDOFF_READY")
        self.assertEqual(result["outcomes"][0]["complete"]["status"], "HANDOFF_READY")
        run = scheduler.load_state()["runs"]["codex-ledger-only-test"]
        self.assertEqual(run["status"], "HANDOFF_READY")
        self.assertEqual(run["result"]["outcome"], "LOCAL_HANDOFF_READY")
        self.assertEqual(run["commit"], "NOT_APPLICABLE_LOCAL_HANDOFF")
        usage = scheduler.load_state()["usage"]
        self.assertEqual(usage["runs_completed"], 0)
        self.assertEqual(usage["duration_seconds"], 0.0)
        self.assertEqual(usage["tokens_in"], 0)
        self.assertEqual(usage["tokens_out"], 0)
        self.assertEqual(usage["cost"], 0.0)

    def test_manual_and_automatic_paths_share_role_and_resource_locks(self):
        first = scheduler.cmd_dispatch(argparse.Namespace(job_id="codex-light-review", task_id="T-1", run_id="manual-1", at=None))
        second = scheduler.cmd_dispatch(argparse.Namespace(job_id="codex-full-review-chrome", task_id="T-2", run_id="manual-2", at=None))
        self.assertEqual(first["status"], "QUEUED")
        self.assertEqual(second["status"], "MISSED")
        self.assertIn("role locked", second["missed_reason"])
        state = scheduler.load_state()
        self.assertEqual(state["role_locks"]["codex"]["run_id"], "manual-1")

    def test_coincident_automatic_role_jobs_are_deferred_not_starved(self):
        self.enable_production()
        anchor = "2026-11-27T00:00:00+08:00"
        scheduler.cmd_start(argparse.Namespace(at=anchor, simulation=False))
        first = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T02:00:00+08:00", anchor=None))
        light = next(event for event in first["events"] if event["job_id"] == "codex-light-review")
        full = next(event for event in first["events"] if event["job_id"] == "codex-full-review-chrome")
        self.assertEqual(full["kind"], "WAITING_LOCK")
        scheduler.cmd_complete(argparse.Namespace(run_id=light["run_id"], success=True, failure=False, duration_seconds=0, tokens_in=0, tokens_out=0, cost=0))
        second = scheduler.cmd_tick(argparse.Namespace(at="2026-11-27T02:01:00+08:00", anchor=None))
        self.assertTrue(any(event.get("run_id") == full["run_id"] and event["kind"] == "QUEUED" for event in second["events"]))

    def test_once_runs_local_handler_and_writes_uniform_ledger(self):
        scheduler.cmd_dispatch(argparse.Namespace(job_id="glm-engineering", task_id="GLM-T", run_id="manual-glm", at=None))
        result = scheduler.cmd_once(argparse.Namespace())
        self.assertEqual(result["handled"], 1)
        run = scheduler.load_state()["runs"]["manual-glm"]
        self.assertEqual(run["status"], "HANDOFF_READY")
        self.assertEqual(run["result"]["outcome"], "LOCAL_HANDOFF_READY")
        self.assertEqual(run["usage"]["tokens_in"], 0)
        self.assertEqual(scheduler.load_state()["usage"]["runs_completed"], 0)
        lines = [json.loads(line) for line in scheduler.RUN_LEDGER.read_text(encoding="utf-8").splitlines()]
        last = lines[-1]
        for field in ("scheduled", "start", "end", "result", "missed_reason", "session", "commit", "test", "usage"):
            self.assertIn(field, last)
        artifact = run["result"]["artifact"]
        self.assertTrue((self.root / artifact).is_file())

    def test_local_handoff_does_not_consume_automatic_execution_cap(self):
        cfg = scheduler.load_config()
        state = scheduler.initial_state()
        state["runs"]["handoff"] = {
            "source": "automatic",
            "job_id": "glm-engineering",
            "status": "HANDOFF_READY",
        }
        self.assertIsNone(scheduler.automatic_run_cap_reached(state, cfg))
        state["runs"]["handoff"]["status"] = "SUCCEEDED"
        cfg["automatic_run_caps"]["glm-engineering"] = 1
        self.assertEqual(
            scheduler.automatic_run_cap_reached(state, cfg)["job_id"],
            "glm-engineering",
        )

    def test_legacy_false_success_handoff_is_migrated_out_of_usage(self):
        state = scheduler.initial_state()
        state["schema"] = 2
        state["usage"] = {
            "runs_completed": 2, "duration_seconds": 3.5,
            "tokens_in": 4, "tokens_out": 5, "cost": 0.25,
        }
        state["runs"]["legacy-handoff"] = {
            "status": "SUCCEEDED",
            "commit": "NOT_APPLICABLE_LOCAL_HANDOFF",
            "test": "handler artifact written",
            "usage": {
                "duration_seconds": 0.5, "tokens_in": 0,
                "tokens_out": 0, "cost": 0.0,
            },
            "result": {
                "outcome": "SUCCEEDED",
                "detail": {
                    "outcome": "LOCAL_HANDOFF_READY",
                    "artifact": "evidence/handoff.json",
                },
            },
        }
        self.assertEqual(scheduler.migrate_legacy_local_handoffs(state), 1)
        run = state["runs"]["legacy-handoff"]
        self.assertEqual(run["status"], "HANDOFF_READY")
        self.assertEqual(run["result"]["outcome"], "LOCAL_HANDOFF_READY")
        self.assertTrue(run["legacy_handoff_migrated"])
        self.assertEqual(state["usage"]["runs_completed"], 1)
        self.assertEqual(state["usage"]["duration_seconds"], 3.0)
        self.assertEqual(state["usage"]["tokens_in"], 4)
        self.assertEqual(state["usage"]["tokens_out"], 5)
        self.assertEqual(state["usage"]["cost"], 0.25)
        self.assertEqual(scheduler.migrate_legacy_local_handoffs(state), 0)

    def test_dead_session_is_retried_and_explicitly_recovered(self):
        scheduler.cmd_dispatch(argparse.Namespace(job_id="deepseek-research-review", task_id=None, run_id="dead-run", at="2026-11-27T00:00:00+08:00"))
        scheduler.cmd_claim(argparse.Namespace(run_id="dead-run", session_id="session-dead"))
        state = scheduler.load_state()
        state["runs"]["dead-run"]["session"]["heartbeat_at"] = "2026-11-27T00:00:00+08:00"
        state["resource_locks"]["algorithm"]["acquired_at"] = "2026-11-27T00:00:00+08:00"
        scheduler.atomic_json(scheduler.STATE, state)
        first = scheduler.cmd_recover(argparse.Namespace(at="2026-11-27T00:31:00+08:00"))
        self.assertEqual(first["events"][0]["kind"], "DEAD_SESSION_RECOVERED")
        self.assertEqual(scheduler.load_state()["runs"]["dead-run"]["status"], "RETRY_WAIT")
        second = scheduler.cmd_recover(argparse.Namespace(at="2026-11-27T00:32:01+08:00"))
        self.assertEqual(second["runs"], ["dead-run"])
        self.assertEqual(scheduler.load_state()["runs"]["dead-run"]["status"], "QUEUED")

    def test_signed_gate_detects_evidence_tampering(self):
        self.enable_production()
        (self.root / "evidence" / "route.json").write_text(json.dumps({"status": "FAIL"}), encoding="utf-8")
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.cmd_start(argparse.Namespace(at=None, simulation=False))

    def test_start_gate_rejects_stale_or_sessionless_required_route(self):
        self.enable_production()
        gate = json.loads(scheduler.START_GATE.read_text(encoding="utf-8"))
        route_path = self.root / gate["evidence"]["route"]["path"]
        route = json.loads(route_path.read_text(encoding="utf-8"))
        route["roles"]["codex"]["observed_at"] = "2020-01-01T00:00:00+00:00"
        route["roles"]["glm"]["session_id"] = ""
        route_path.write_text(json.dumps(route), encoding="utf-8")
        gate["evidence"]["route"]["sha256"] = hashlib.sha256(route_path.read_bytes()).hexdigest()
        for key in ("signature", "signed_at", "signed_by"):
            gate.pop(key, None)
        candidate = self.root / "stale-route-gate.json"
        candidate.write_text(json.dumps(gate), encoding="utf-8")
        with self.assertRaises(scheduler.SchedulerError):
            scheduler.cmd_sign_gate(argparse.Namespace(input_file=str(candidate)))


class RouteTests(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "config").mkdir()
        shutil.copy2(OPS / "config" / "models.json", self.root / "config" / "models.json")
        routes.set_root(self.root)

    def evidence(self, role, provider, model, effort, session="session-1", task="TASK-1", status="SUCCEEDED", **extra):
        path = self.root / f"{role}-{session}-{task}.json"
        value = {"role": role, "provider": provider, "model": model, "effort": effort, "session_id": session, "task_id": task,
                 "started_at": "2026-11-30T01:00:00+08:00", "ended_at": "2026-11-30T01:01:00+08:00", "status": status}
        value.update(extra)
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def test_missing_is_blocked_and_mismatch_is_fail(self):
        self.assertEqual(routes.cmd_check(argparse.Namespace(role="glm"))["status"], "BLOCKED")
        recorded = routes.cmd_record(argparse.Namespace(role="glm", observed_at=None, evidence_file=self.evidence("glm", "wrong", "glm-5.3-flash", "max")))
        self.assertEqual(recorded["status"], "MISMATCH")
        self.assertEqual(routes.cmd_check(argparse.Namespace(role="glm"))["status"], "FAIL")

    def test_exact_route_matches_without_substitution(self):
        recorded = routes.cmd_record(argparse.Namespace(role="deepseek", observed_at=None, evidence_file=self.evidence("deepseek", "tencent-tokenhub", "deepseek-v4.1-flash", None, session_created_for_task=True, goal_reused=False)))
        self.assertEqual(recorded["status"], "MATCH")
        self.assertFalse(recorded["substitution_performed"])

    def test_all_four_roles_are_verified_from_local_session_files(self):
        expected = {
            "codex": ("openai", "gpt-5.6-sol", "medium"),
            "glm": ("new-provider", "glm-5.3-flash", "max"),
            "deepseek": ("tencent-tokenhub", "deepseek-v4.1-flash", None),
            "chrome": ("chatgpt-web", "GPT-5.6 Sol", "max"),
        }
        for role, (provider, model, effort) in expected.items():
            extras = {"session_created_for_task": True, "goal_reused": False} if role == "deepseek" else {}
            evidence = self.evidence(role, provider, model, effort, session=f"{role}-session", task=f"{role}-task", **extras)
            self.assertEqual(routes.cmd_record(argparse.Namespace(role=role, observed_at=None, evidence_file=evidence))["status"], "MATCH")
        self.assertEqual(routes.cmd_check(argparse.Namespace(role=None))["status"], "PASS")

    def test_optional_chrome_does_not_block_three_role_profile(self):
        expected = {
            "codex": ("openai", "gpt-5.6-sol", "medium"),
            "glm": ("new-provider", "glm-5.3-flash", "max"),
            "deepseek": ("tencent-tokenhub", "deepseek-v4.1-flash", None),
        }
        for role, (provider, model, effort) in expected.items():
            extras = {"session_created_for_task": True, "goal_reused": False} if role == "deepseek" else {}
            routes.cmd_record(argparse.Namespace(role=role, observed_at=None,
                evidence_file=self.evidence(role, provider, model, effort, session=f"{role}-fresh", task=f"{role}-task", **extras)))
        checked = routes.cmd_check(argparse.Namespace(role=None))
        self.assertEqual(checked["status"], "PASS")
        self.assertNotIn("chrome", checked["roles"])

    def test_recorded_provider_error_returns_blocked_error(self):
        proof = self.root / "glm-429.txt"; proof.write_text("HTTP 429 redacted", encoding="utf-8")
        recorded = routes.cmd_record_error(argparse.Namespace(role="glm", error_type="429", attempt=3, final=True, session_id="glm-fail-1", task_id="GLM-1",
            started_at="2026-11-30T01:00:00+08:00", ended_at="2026-11-30T01:01:00+08:00", failure="rate limited", observed_at=None, evidence_file=str(proof)))
        self.assertEqual(recorded["status"], "BLOCKED_ERROR")
        checked = routes.cmd_check(argparse.Namespace(role="glm"))
        self.assertEqual(checked["status"], "BLOCKED_ERROR")
        self.assertTrue(checked["roles"]["glm"]["error"]["final"])

    def test_concurrent_route_records_preserve_both_roles(self):
        def record(role, provider, model, reasoning):
            extras = {"session_created_for_task": True, "goal_reused": False} if role == "deepseek" else {}
            return routes.cmd_record(argparse.Namespace(role=role, observed_at=None, evidence_file=self.evidence(role, provider, model, reasoning, session=f"session-{role}", task=f"TASK-{role}", **extras)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(record, "glm", "new-provider", "glm-5.3-flash", "max"),
                pool.submit(record, "deepseek", "tencent-tokenhub", "deepseek-v4.1-flash", None),
            ]
            [future.result() for future in futures]
        state = routes.load_state()["observations"]
        self.assertIn("glm", state)
        self.assertIn("deepseek", state)

    def test_record_and_error_competition_preserves_state_and_log(self):
        def successful():
            return routes.cmd_record(argparse.Namespace(role="codex", observed_at=None, evidence_file=self.evidence("codex", "openai", "gpt-5.6-sol", "medium")))
        def failed():
            proof = self.root / "chrome-timeout.txt"; proof.write_text("timeout", encoding="utf-8")
            return routes.cmd_record_error(argparse.Namespace(role="chrome", error_type="TIMEOUT", attempt=1, final=False, session_id="chrome-fail-1", task_id="CHROME-1",
                started_at="2026-11-30T01:00:00+08:00", ended_at="2026-11-30T01:01:00+08:00", failure="timeout", observed_at=None, evidence_file=str(proof)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            [future.result() for future in (pool.submit(successful), pool.submit(failed))]
        state = routes.load_state()["observations"]
        self.assertEqual(state["codex"]["status"], "MATCH")
        self.assertEqual(state["chrome"]["status"], "BLOCKED_ERROR")
        lines = [json.loads(line) for line in routes.LOG.read_text(encoding="utf-8").splitlines()]
        self.assertEqual({line["role"] for line in lines}, {"codex", "chrome"})

    def test_failed_session_is_blocked_and_preserves_failure(self):
        evidence = self.evidence("codex", "openai", "gpt-5.6-sol", "medium", status="FAILED", failure={"type":"TOOL", "message":"local harness failed"})
        recorded = routes.cmd_record(argparse.Namespace(role="codex", observed_at=None, evidence_file=evidence))
        self.assertEqual(recorded["status"], "BLOCKED_SESSION_FAILURE")
        self.assertEqual(routes.cmd_check(argparse.Namespace(role="codex"))["status"], "BLOCKED_ERROR")

    def test_route_check_rejects_changed_local_evidence(self):
        evidence = self.evidence("codex", "openai", "gpt-5.6-sol", "medium")
        routes.cmd_record(argparse.Namespace(role="codex", observed_at=None, evidence_file=evidence))
        Path(evidence).write_text("{}", encoding="utf-8")
        checked = routes.cmd_check(argparse.Namespace(role="codex"))
        self.assertEqual(checked["status"], "FAIL")
        self.assertEqual(checked["roles"]["codex"]["status"], "EVIDENCE_INVALID")

    def test_deepseek_allows_old_goal_and_cross_task_session(self):
        old = self.evidence("deepseek", "tencent-tokenhub", "deepseek-v4.1-flash", None, session="ds-old", task="DS-1", session_created_for_task=False, goal_reused=True)
        self.assertEqual(routes.cmd_record(argparse.Namespace(role="deepseek", observed_at=None, evidence_file=old))["status"], "MATCH")
        second = self.evidence("deepseek", "tencent-tokenhub", "deepseek-v4.1-flash", None, session="ds-old", task="DS-2", session_created_for_task=False, goal_reused=True)
        recorded = routes.cmd_record(argparse.Namespace(role="deepseek", observed_at=None, evidence_file=second))
        self.assertEqual(recorded["status"], "MATCH")
        self.assertEqual(recorded["session"]["task_id"], "DS-2")


class ChromeTests(TempRoot):
    def setUp(self):
        super().setUp()
        chrome.set_root(self.root)
        provision_auth(self.root)

    def prepare(self, source, exchange_id):
        return chrome.cmd_prepare(argparse.Namespace(input_file=str(source), exchange_id=exchange_id, task_id="CODEX-120", interval_minutes=120, privacy_attested=True))

    def proof(self, name, text="observed UI proof"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_prepared_packet_is_not_a_completed_chain(self):
        source = self.root / "packet.md"
        source.write_text("progress; api_key=TOPSECRET0123456789", encoding="utf-8")
        prepared = self.prepare(source, "X-001")
        self.assertEqual(prepared["status"], "PREPARED_NOT_SENT")
        self.assertGreater(prepared["redaction_count"], 0)
        status = chrome.cmd_status(argparse.Namespace(exchange_id="X-001"))
        self.assertFalse(status["chain_complete"])
        validation = chrome.cmd_validate_120(argparse.Namespace(exchange_id="X-001"))
        self.assertEqual(validation["status"], "BLOCKED")
        self.assertFalse(validation["checks"]["transmission"])
        self.assertFalse(validation["checks"]["reply"])
        record = chrome.load("X-001")
        self.assertNotIn("TOPSECRET", record["packet"])

    def test_prepare_requires_privacy_attestation(self):
        source = self.root / "packet.md"
        source.write_text("content", encoding="utf-8")
        with self.assertRaises(chrome.ExchangeError):
            chrome.cmd_prepare(argparse.Namespace(input_file=str(source), exchange_id="X-PRIVATE", task_id="CODEX-120", interval_minutes=120, privacy_attested=False))

    def test_reply_and_codex_decision_require_truth_chain(self):
        source = self.root / "packet.md"
        source.write_text("verified progress", encoding="utf-8")
        self.prepare(source, "X-002")
        reply = self.root / "reply.md"
        reply.write_text("advice", encoding="utf-8")
        with self.assertRaises(chrome.ExchangeError):
            chrome.cmd_record_reply(argparse.Namespace(exchange_id="X-002", reply_file=str(reply), received_at=None, evidence_file=self.proof("premature.txt")))
        chrome.cmd_mark_sent(argparse.Namespace(exchange_id="X-002", sent_at=None, evidence_file=self.proof("sent.txt"), actual_model_display="GPT-5.6 Sol / max"))
        pending = chrome.cmd_validate_120(argparse.Namespace(exchange_id="X-002"))
        self.assertEqual(pending["status"], "BLOCKED")
        self.assertTrue(pending["checks"]["transmission"])
        self.assertFalse(pending["checks"]["reply"])
        chrome.cmd_record_reply(argparse.Namespace(exchange_id="X-002", reply_file=str(reply), received_at=None, evidence_file=self.proof("reply-proof.txt")))
        with self.assertRaises(chrome.ExchangeError):
            chrome.cmd_decide(argparse.Namespace(exchange_id="X-002", actor="glm", outcome="ADOPT", rationale="not allowed"))
        os.environ[bb.TOKEN_ENV["codex"]] = "wrong-codex-token-000"
        with self.assertRaises(chrome.ExchangeError):
            chrome.cmd_decide(argparse.Namespace(exchange_id="X-002", actor="codex", outcome="ADOPT", rationale="bad auth"))
        os.environ[bb.TOKEN_ENV["codex"]] = TEST_TOKENS["codex"]
        decision = chrome.cmd_decide(argparse.Namespace(exchange_id="X-002", actor="codex", outcome="MODIFY", rationale="local evidence requires narrower scope"))
        self.assertEqual(decision["status"], "DECIDED")
        self.assertTrue(chrome.cmd_status(argparse.Namespace(exchange_id="X-002"))["chain_complete"])
        self.assertEqual(chrome.cmd_validate_120(argparse.Namespace(exchange_id="X-002"))["status"], "PASS")
        with self.assertRaises(chrome.ExchangeError):
            chrome.cmd_mark_sent(argparse.Namespace(exchange_id="X-002", sent_at=None, evidence_file=self.proof("reset.txt"), actual_model_display="GPT-5.6 Sol / max"))

    def test_concurrent_mark_sent_allows_exactly_one_transition(self):
        source = self.root / "packet.md"
        source.write_text("concurrency packet", encoding="utf-8")
        self.prepare(source, "X-CON")
        def attempt(number):
            try:
                chrome.cmd_mark_sent(argparse.Namespace(exchange_id="X-CON", sent_at=None, evidence_file=self.proof(f"shot-{number}.txt"), actual_model_display="GPT-5.6 Sol / max"))
                return "OK"
            except chrome.ExchangeError:
                return "REJECTED"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, (1, 2)))
        self.assertCountEqual(outcomes, ["OK", "REJECTED"])

    def test_mock_transport_exercises_chain_but_never_claims_real_success(self):
        source = self.root / "packet.md"; source.write_text("mock packet", encoding="utf-8")
        self.prepare(source, "X-MOCK")
        record = chrome.load("X-MOCK")
        receipt = self.root / "mock.json"
        receipt.write_text(json.dumps({"packet_sha256":record["packet_sha256"], "transmitted":True}), encoding="utf-8")
        chrome.cmd_mock_transmit(argparse.Namespace(exchange_id="X-MOCK", receipt_file=str(receipt)))
        reply = self.root / "mock-reply.md"; reply.write_text("mock advice", encoding="utf-8")
        chrome.cmd_record_reply(argparse.Namespace(exchange_id="X-MOCK", reply_file=str(reply), received_at=None, evidence_file=self.proof("mock-reply-proof.txt")))
        chrome.cmd_decide(argparse.Namespace(exchange_id="X-MOCK", actor="codex", outcome="REJECT", rationale="test only"))
        status = chrome.cmd_status(argparse.Namespace(exchange_id="X-MOCK"))
        self.assertFalse(status["chain_complete"]); self.assertTrue(status["test_chain_complete"])
        self.assertEqual(chrome.cmd_validate_120(argparse.Namespace(exchange_id="X-MOCK"))["status"], "BLOCKED")


class ManualDispatchTests(TempRoot):
    def setUp(self):
        super().setUp(); dispatch.set_root(self.root)

    def test_user_proxy_receipt_is_registered_and_tamper_evident(self):
        task = self.root / "DS-1.json"; task.write_text(json.dumps({"id":"DS-1", "owner":"deepseek"}), encoding="utf-8")
        proof = self.root / "proof.txt"; proof.write_text("user transmitted task and observed new session", encoding="utf-8")
        receipt = dispatch.cmd_record(argparse.Namespace(receipt_id="R-1", task_id="DS-1", task_file=str(task), role="deepseek",
            session_id="ds-session-1", new_session=True, sent_at=None, transport="user-mediated", evidence_file=str(proof)))
        self.assertEqual(receipt["status"], "DISPATCHED")
        self.assertEqual(dispatch.cmd_status(argparse.Namespace(receipt_id="R-1"))["status"], "REGISTERED")
        proof.write_text("changed", encoding="utf-8")
        self.assertEqual(dispatch.cmd_status(argparse.Namespace(receipt_id="R-1"))["status"], "TAMPERED")

    def test_deepseek_receipt_allows_session_reuse(self):
        proof = self.root / "proof.txt"; proof.write_text("proof", encoding="utf-8")
        for task_id in ("DS-1", "DS-2"):
            (self.root / f"{task_id}.json").write_text(json.dumps({"id":task_id, "owner":"deepseek"}), encoding="utf-8")
        dispatch.cmd_record(argparse.Namespace(receipt_id="R-1", task_id="DS-1", task_file=str(self.root/"DS-1.json"), role="deepseek", session_id="shared", new_session=True, sent_at=None, transport="user", evidence_file=str(proof)))
        second = dispatch.cmd_record(argparse.Namespace(receipt_id="R-2", task_id="DS-2", task_file=str(self.root/"DS-2.json"), role="deepseek", session_id="shared", new_session=False, sent_at=None, transport="user", evidence_file=str(proof)))
        self.assertEqual(second["status"], "DISPATCHED")
        self.assertFalse(second["new_session"])

    def test_explicit_noncompliant_receipt_is_retained_but_never_marked_compliant(self):
        task = self.root / "DS-OLD.json"; task.write_text(json.dumps({"id":"DS-OLD", "owner":"deepseek"}), encoding="utf-8")
        proof = self.root / "old-proof.json"; proof.write_text(json.dumps({"goal_reused": True}), encoding="utf-8")
        receipt = dispatch.cmd_record(argparse.Namespace(
            receipt_id="R-OLD", task_id="DS-OLD", task_file=str(task), role="deepseek",
            session_id="old-shared-session", new_session=False, sent_at=None, transport="user-mediated",
            evidence_file=str(proof), noncompliance_reason="historical route evidence missing"))
        self.assertEqual(receipt["status"], "DISPATCHED_POLICY_NONCOMPLIANT")
        status = dispatch.cmd_status(argparse.Namespace(receipt_id="R-OLD"))
        self.assertEqual(status["status"], "REGISTERED_NONCOMPLIANT")
        self.assertEqual(status["compliance"]["status"], "POLICY_NONCOMPLIANT")


class DeepSeekLauncherTests(unittest.TestCase):
    def test_launcher_forces_headless_json_and_allows_session_reuse(self):
        text = (BIN / "deepseek_headless.mjs").read_text(encoding="utf-8")
        self.assertIn('"--profile", "headless"', text)
        self.assertIn('"--json"', text)
        self.assertNotIn('session reuse refused', text.lower())
        self.assertNotIn('requested.includes("--session-id")', text)
        self.assertNotIn('await module.runDesktopCli(runtimePath,', text)


class RoleBlackboardGatewayTests(TempRoot):
    def setUp(self):
        super().setUp()
        (self.root / "bin").mkdir()
        (self.root / "bin" / "blackboardctl.py").write_text("# fixture", encoding="utf-8")

    def test_gateway_injects_fixed_actor_and_rejects_override(self):
        argv = role_gateway.controller_argv(self.root, "glm", ["transition-task", "--task-id", "GLM-X-1"])
        self.assertIn("--actor", argv)
        self.assertEqual(argv[argv.index("--actor") + 1], "glm")
        with self.assertRaises(role_gateway.GatewayError):
            role_gateway.controller_argv(self.root, "glm", ["transition-task", "--actor", "codex"])
        codex_argv = role_gateway.controller_argv(self.root, "codex", ["transition-task", "--task-id", "CODEX-X-1"])
        self.assertEqual(codex_argv[codex_argv.index("--actor") + 1], "codex")
        supersede_argv = role_gateway.controller_argv(self.root, "codex", ["supersede-terminal-messages", "--evidence", "done"])
        self.assertEqual(supersede_argv[supersede_argv.index("--actor") + 1], "codex")
        register_argv = role_gateway.controller_argv(self.root, "codex", ["register-batch", "--tasks-dir", "batch"])
        self.assertEqual(register_argv[register_argv.index("--actor") + 1], "codex")
        add_argv = role_gateway.controller_argv(self.root, "codex", ["add-task", "--task-id", "CODEX-X-2"])
        self.assertEqual(add_argv[add_argv.index("--actor") + 1], "codex")
        with self.assertRaises(role_gateway.GatewayError):
            role_gateway.controller_argv(self.root, "glm", ["register-batch", "--tasks-dir", "batch"])
        with self.assertRaises(role_gateway.GatewayError):
            role_gateway.controller_argv(self.root, "deepseek", ["add-task", "--task-id", "DS-X-1"])
        with self.assertRaises(role_gateway.GatewayError):
            role_gateway.controller_argv(self.root, "chrome", ["status"])

    def test_fixed_role_launchers_do_not_accept_an_actor_parameter(self):
        glm_launcher = (BIN / "glm-blackboard.ps1").read_text(encoding="utf-8")
        ds_launcher = (BIN / "deepseek-blackboard.ps1").read_text(encoding="utf-8")
        codex_launcher = (BIN / "codex-blackboard.ps1").read_text(encoding="utf-8")
        self.assertIn("--role glm", glm_launcher)
        self.assertIn("--role deepseek", ds_launcher)
        self.assertIn("--role codex", codex_launcher)
        self.assertNotIn("[string]$Actor", glm_launcher + ds_launcher + codex_launcher)


class WorkerBridgeTests(TempRoot):
    def setUp(self):
        super().setUp()
        self.old_glm_token = os.environ.get("NEURALIFE_GLM_TOKEN")
        os.environ["NEURALIFE_GLM_TOKEN"] = "glm-worker-test-token-0001"
        for directory in ("bin", "config", "state", "state/task_specs", "tasks", "evidence"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        for name in ("scheduler.py", "routecheck.py", "worker.py"):
            shutil.copy2(BIN / name, self.root / "bin" / name)
        for name in ("scheduler.json", "models.json", "workers.json"):
            shutil.copy2(OPS / "config" / name, self.root / "config" / name)
        shutil.copy2(BIN / "deepseek_headless.mjs", self.root / "bin" / "deepseek_headless.mjs")
        fake_zcode = r'''param(
    [string]$Prompt,
    [string]$PromptFile,
    [string]$Workdir,
    [string]$Mode,
    [switch]$Json
)
$board = '__BOARD__'
$text = Get-Content -LiteralPath $board -Raw
$text = $text.Replace('"state":"READY"', '"state":"REVIEW_PENDING"')
$text = $text.Replace('"version":1', '"last_actor":"glm","version":2')
Set-Content -LiteralPath $board -Value $text -Encoding utf8
$receipt = @{
    providerId = 'new-provider'
    modelId = 'glm-5.3-flash'
    reasoning_effort = 'max'
    sessionId = 'fake-new-glm-session'
    neuralife_worker_result = @{
        commit = '0123456789abcdef0123456789abcdef01234567'
        test = '3/3 PASS'
        tokens_in = 12
        tokens_out = 7
        cost = 0.25
        provider = 'new-provider'
        model = 'glm-5.3-flash'
        effort = 'max'
        session_id = 'fake-new-glm-session'
    }
}
$receipt | ConvertTo-Json -Compress -Depth 5
'''.replace('__BOARD__', str(self.root / "blackboard.md"))
        (self.root / "bin" / "launch_zcode_glm.ps1").write_text(fake_zcode, encoding="utf-8")
        cfg = json.loads((self.root / "config" / "scheduler.json").read_text(encoding="utf-8"))
        cfg["enabled"] = True
        (self.root / "config" / "scheduler.json").write_text(json.dumps(cfg), encoding="utf-8")
        (self.root / "state" / "start_gate.json").write_text("{}", encoding="utf-8")
        self.workdir = self.root / "worktree"; self.workdir.mkdir()
        task = {"id": "GLM-FAKE-1", "owner": "glm", "workdir": str(self.workdir), "priority": "P0",
                "forbidden_scope": ["no external network"]}
        spec_path = self.root / "state" / "task_specs" / "GLM-FAKE-1.v1.json"
        spec_path.write_text(json.dumps(task), encoding="utf-8")
        board_task = {"id": "GLM-FAKE-1", "owner": "glm", "priority": "P0", "state": "READY", "version": 1,
                      "spec_path": "state/task_specs/GLM-FAKE-1.v1.json"}
        (self.root / "blackboard.md").write_text(
            "<!-- REGION:00 START -->\n<!-- REGION:00 END -->\n"
            "<!-- REGION:02 START -->\n<!-- TASK " + json.dumps(board_task, separators=(",", ":")) + " -->\n<!-- REGION:02 END -->\n",
            encoding="utf-8",
        )
        scheduler.set_root(self.root)
        scheduler.atomic_json(scheduler.STATE, scheduler.initial_state())
        scheduler.cmd_dispatch(argparse.Namespace(job_id="glm-engineering", task_id="GLM-FAKE-1",
                                                  run_id="fake-worker-run", at=None))
        state = scheduler.load_state(); state["status"] = "RUNNING"
        state["validated_start_gate_sha256"] = hashlib.sha256((self.root / "state" / "start_gate.json").read_bytes()).hexdigest()
        scheduler.atomic_json(scheduler.STATE, state)
        worker.set_root(self.root)

    def tearDown(self):
        scheduler.set_root(OPS); worker.set_root(OPS)
        if self.old_glm_token is None:
            os.environ.pop("NEURALIFE_GLM_TOKEN", None)
        else:
            os.environ["NEURALIFE_GLM_TOKEN"] = self.old_glm_token
        super().tearDown()

    def test_fake_launcher_closes_claim_heartbeat_route_and_completion(self):
        result = worker.run_one("fake-worker-run")
        self.assertEqual(result["status"], "SUCCEEDED")
        state = json.loads((self.root / "state" / "scheduler.json").read_text(encoding="utf-8"))
        run = state["runs"]["fake-worker-run"]
        self.assertEqual(run["status"], "SUCCEEDED")
        self.assertEqual(run["commit"], "0123456789abcdef0123456789abcdef01234567")
        self.assertEqual(run["test"], "3/3 PASS")
        self.assertEqual(run["usage"]["tokens_in"], 12)
        routes_state = json.loads((self.root / "state" / "model_routes.json").read_text(encoding="utf-8"))
        self.assertEqual(routes_state["observations"]["glm"]["status"], "MATCH")
        ledger = (self.root / "logs" / "scheduler" / "run-ledger.jsonl").read_text(encoding="utf-8")
        self.assertIn('"transition": "started"', ledger)
        self.assertIn('"transition": "completed"', ledger)

    def test_dormant_gate_blocks_before_claim_or_model_call(self):
        cfg = json.loads((self.root / "config" / "scheduler.json").read_text(encoding="utf-8"))
        cfg["enabled"] = False
        (self.root / "config" / "scheduler.json").write_text(json.dumps(cfg), encoding="utf-8")
        with self.assertRaises(worker.WorkerError):
            worker.run_one("fake-worker-run")
        state = json.loads((self.root / "state" / "scheduler.json").read_text(encoding="utf-8"))
        self.assertEqual(state["runs"]["fake-worker-run"]["status"], "QUEUED")

    def test_dry_run_redacts_prompt_and_does_not_claim(self):
        token = os.environ.pop("NEURALIFE_GLM_TOKEN")
        try:
            result = worker.cmd_dry_run(argparse.Namespace(run_id="fake-worker-run"))
        finally:
            os.environ["NEURALIFE_GLM_TOKEN"] = token
        self.assertEqual(result["status"], "DRY_RUN")
        self.assertTrue(any(str(value).startswith("<PROMPT ") for value in result["argv"]))
        self.assertNotIn(token, json.dumps(result))
        state = json.loads((self.root / "state" / "scheduler.json").read_text(encoding="utf-8"))
        self.assertEqual(state["runs"]["fake-worker-run"]["status"], "QUEUED")

    def test_automatic_selection_uses_shared_state_and_skips_unmet_dependencies(self):
        tasks = [
            {"id":"GLM-A-001", "owner":"glm", "priority":"P0", "workdir":str(self.workdir), "dependencies":[]},
            {"id":"GLM-B-001", "owner":"glm", "priority":"P0", "workdir":str(self.workdir), "dependencies":["DS-X-001 ACCEPTED"]},
            {"id":"GLM-C-001", "owner":"glm", "priority":"P1", "workdir":str(self.workdir), "dependencies":[]},
            {"id":"DS-X-001", "owner":"deepseek", "priority":"P0", "workdir":str(self.workdir), "dependencies":[]},
        ]
        for task in tasks:
            (self.root / "state" / "task_specs" / f"{task['id']}.v1.json").write_text(json.dumps(task), encoding="utf-8")
        board_tasks = [
            {"id":"GLM-FAKE-1", "owner":"glm", "priority":"P0", "state":"REVIEW_PENDING", "version":2, "spec_path":"state/task_specs/GLM-FAKE-1.v1.json"},
            {"id":"GLM-A-001", "owner":"glm", "priority":"P0", "state":"READY", "version":1, "spec_path":"state/task_specs/GLM-A-001.v1.json"},
            {"id":"GLM-B-001", "owner":"glm", "priority":"P0", "state":"REWORK", "version":2, "spec_path":"state/task_specs/GLM-B-001.v1.json"},
            {"id":"GLM-C-001", "owner":"glm", "priority":"P1", "state":"IN_PROGRESS", "version":2, "spec_path":"state/task_specs/GLM-C-001.v1.json"},
            {"id":"DS-X-001", "owner":"deepseek", "priority":"P0", "state":"REVIEW_PENDING", "version":2, "spec_path":"state/task_specs/DS-X-001.v1.json"},
        ]
        body = "\n".join("<!-- TASK " + json.dumps(item, separators=(",", ":")) + " -->" for item in board_tasks)
        (self.root / "blackboard.md").write_text(f"<!-- REGION:02 START -->\n{body}\n<!-- REGION:02 END -->\n", encoding="utf-8")
        selected, _ = worker.select_task({"role":"glm", "job_id":"glm-engineering", "task_id":None})
        self.assertEqual(selected["id"], "GLM-C-001")

    def test_priority_before_rework_rank_and_external_dependencies(self):
        specs = [
            {"id": "GLM-H02-101", "owner": "glm", "priority": "P0", "dependencies": []},
            {"id": "GLM-H11-103", "owner": "glm", "priority": "P0",
             "dependencies": ["EXT-R19-STAGE3-BIMANUAL ACCEPTED"]},
            {"id": "GLM-H17-105", "owner": "glm", "priority": "P2", "dependencies": []},
        ]
        board_tasks = {}
        for spec, state in zip(specs, ("READY", "READY", "REWORK")):
            relative = Path("state/task_specs") / f"{spec['id']}.v1.json"
            (self.root / relative).write_text(json.dumps(spec), encoding="utf-8")
            board_tasks[spec["id"]] = {"state": state, "spec_path": relative.as_posix()}
        board_tasks["EXT-R19-STAGE3-BIMANUAL"] = {"state": "IN_PROGRESS"}
        self.assertFalse(worker.dependencies_satisfied(specs[1], board_tasks))
        with mock.patch.object(worker, "board_snapshot", return_value={"tasks": board_tasks}):
            selected, _ = worker.select_task({"role": "glm", "task_id": None})
        self.assertEqual(selected["id"], "GLM-H02-101")

    def test_automatic_codex_review_does_not_implicitly_take_development_task(self):
        task, path = worker.select_task({"role":"codex", "job_id":"codex-light-review", "task_id":None})
        self.assertIsNone(task)
        self.assertIsNone(path)

    def test_blackboard_write_gate_rejects_unchanged_task(self):
        before = worker.board_snapshot()
        ok, detail = worker.blackboard_write_verified(before, before, {"role":"glm", "run_id":"R", "job_id":"glm-engineering"},
                                                       {"id":"GLM-FAKE-1"})
        self.assertFalse(ok)
        self.assertIn("last_actor", detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
