"""GLM-H17-020: unit tests for the local paradigm registry.

Run from the repo root:
    python -m unittest tests.virtual_hand.test_local_paradigms -v
"""
import copy
import json
import os
import unittest

from tools.virtual_hand.check_local_paradigms import (
    FUNCTIONAL_EXPECTED,
    PHYSICAL_EXPECTED,
    load_registry,
    validate,
)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
REGISTRY_PATH = os.path.join(
    REPO_ROOT, "contracts", "virtual_hand", "local_paradigms.json")


class LocalParadigmsRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry(REGISTRY_PATH)

    def test_registry_completeness(self):
        self.assertEqual(FUNCTIONAL_EXPECTED,
                         len(self.registry["functional_entries"]))
        self.assertEqual(PHYSICAL_EXPECTED,
                         len(self.registry["physical_entries"]))

    def test_registry_validates_cleanly(self):
        self.assertEqual([], validate(self.registry))

    def test_functional_paths_exist_in_repo(self):
        for entry in self.registry["functional_entries"]:
            for field in ("task_definition", "entry_point"):
                rel = entry.get(field)
                self.assertTrue(
                    os.path.exists(os.path.join(REPO_ROOT, rel)),
                    "{}: {} missing on disk".format(entry["id"], rel))

    def test_qml_module_ids_match_task_definitions(self):
        for entry in self.registry["functional_entries"]:
            if entry.get("kind") != "qt-qml-module":
                continue
            with open(os.path.join(REPO_ROOT, entry["task_definition"]),
                      encoding="utf-8") as handle:
                text = handle.read()
            self.assertIn(entry["module_id"], text,
                          "{}: moduleId not found in TaskDefinition".format(
                              entry["id"]))

    def test_duplicate_id_is_rejected(self):
        mutated = copy.deepcopy(self.registry)
        mutated["functional_entries"].append(
            copy.deepcopy(mutated["functional_entries"][0]))
        issues = validate(mutated)
        self.assertTrue(any("duplicate entry id" in i for i in issues))

    def test_missing_entry_is_rejected(self):
        mutated = copy.deepcopy(self.registry)
        mutated["functional_entries"].pop()
        issues = validate(mutated)
        self.assertTrue(any("functional entries" in i for i in issues))

    def test_missing_evidence_is_rejected(self):
        mutated = copy.deepcopy(self.registry)
        del mutated["physical_entries"][0]["evidence"]
        issues = validate(mutated)
        self.assertTrue(any("missing evidence" in i for i in issues))

    def test_coverage_counts_must_match(self):
        mutated = copy.deepcopy(self.registry)
        mutated["coverage"]["physical_listed"] = 99
        issues = validate(mutated)
        self.assertTrue(any("physical_listed" in i for i in issues))

    def test_submodule_gap_is_declared(self):
        findings = self.registry["missing_or_blocked"]
        self.assertTrue(
            any("submodule" in f["finding"] for f in findings),
            "uninitialized submodules must stay explicit, never hidden")

    def test_qt_and_unity_crosscheck(self):
        """Every Qt module dir cited by the registry also has Main.qml."""
        for entry in self.registry["functional_entries"]:
            if entry.get("kind") == "qt-qml-module":
                self.assertTrue(os.path.exists(
                    os.path.join(REPO_ROOT, entry["source_dir"], "Main.qml")))


if __name__ == "__main__":
    unittest.main()
