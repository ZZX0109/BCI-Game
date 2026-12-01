#!/usr/bin/env python3
"""Targeted tests for DS-H17-020, contract ``paradigm-ontology/v1``.

Unit scope: schema, refusal and coverage. Integration scope: every entry of the
read-only local registry is represented. No patient and no clinical result is
involved.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import paradigm_ontology as po

REGISTRY = (r"C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130"
            r"\glm-h17-paradigm-map\contracts\virtual_hand\local_paradigms.json")


def case(case_id):
    for entry in po.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class SchemaTests(unittest.TestCase):
    def test_the_default_document_is_valid_and_maps_every_entry(self):
        result = po.evaluate()
        self.assertEqual(result["coverage"]["record_count"], 25)
        self.assertTrue(result["all_local_entries_mapped"])
        self.assertEqual(set(po.load_default_paradigms()["coverage"]),
                         {"functional_total", "functional_mapped",
                          "physical_total", "physical_mapped"})

    def test_the_vocabularies_are_declared_and_unique(self):
        for vocabulary in (po.PROVENANCE_CLASSES, po.EVIDENCE_GRADES, po.LATERALITY,
                           po.CONTACT_DEMAND):
            self.assertEqual(len(vocabulary), len(set(vocabulary)))
        self.assertEqual(len(po.KNOWN_CAPABILITIES), 18)
        self.assertEqual(len(po.ALL_REFUSALS), len(set(po.ALL_REFUSALS)))
        self.assertEqual(len(po.ALL_FINDINGS), len(set(po.ALL_FINDINGS)))

    def test_an_empty_document_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate({"schema": po.SCHEMA_ID, "records": []})
        self.assertEqual(caught.exception.code, po.REFUSAL_EMPTY)


class RefusalTests(unittest.TestCase):
    def test_a_clinical_grade_without_a_trial_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K7_clinical_without_trial_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_CLINICAL_WITHOUT_TRIAL)

    def test_a_clinical_pass_without_a_trial_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K8_clinical_pass_without_trial_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_CLINICAL_WITHOUT_TRIAL)

    def test_source_confusion_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K9_source_confusion_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_SOURCE_CONFUSION)

    def test_a_duplicate_entry_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K10_duplicate_entry_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_DUPLICATE_ENTRY)

    def test_an_unknown_enum_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K11_unknown_enum_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_UNKNOWN_ENUM)

    def test_an_unknown_capability_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K12_unknown_capability_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_UNKNOWN_CAPABILITY)

    def test_a_missing_source_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K13_missing_source_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_MISSING_SOURCE)

    def test_a_dose_without_declaration_is_refused(self):
        with self.assertRaises(po.OntologyRefusal) as caught:
            po.evaluate(case("K14_dose_without_declaration_refused")["document"])
        self.assertEqual(caught.exception.code, po.REFUSAL_MISSING_DOSE)


class CoverageTests(unittest.TestCase):
    def test_typing_only_coverage_is_flagged(self):
        result = po.evaluate(case("K2_typing_only")["document"])
        self.assertTrue(result["coverage"]["typing_only"])
        self.assertIn(po.FINDING_TYPING_ONLY, result["finding_codes"])

    def test_non_keyboard_coverage_is_explicit(self):
        result = po.evaluate(case("K15_non_keyboard_coverage_explicit")["document"])
        self.assertEqual(result["coverage"]["non_keyboard_coverage"], 0.5)
        self.assertIn(po.FINDING_NON_KEYBOARD_EXPLICIT, result["finding_codes"])

    def test_passive_animation_and_asymmetry_are_reported(self):
        passive = po.evaluate(case("K3_passive_animation")["document"])
        asymmetric = po.evaluate(case("K4_bilateral_asymmetry")["document"])
        self.assertIn(po.FINDING_PASSIVE, passive["finding_codes"])
        self.assertIn(po.FINDING_ASYMMETRY, asymmetric["finding_codes"])

    def test_a_missing_dose_blocks_acceptance_without_becoming_zero(self):
        result = po.evaluate(case("K5_missing_dose_is_absent")["document"])
        row = result["acceptance_matrix"][0]
        self.assertEqual(row["status"], po.STATUS_NOT_ACCEPTED)
        self.assertEqual(row["dose_state"], "absent")
        # the reason must be present: an absent dose is reported, never hidden
        self.assertIsNotNone(row["reason"])
        self.assertIn(po.FINDING_DOSE_UNDECLARED, result["finding_codes"])

    def test_a_declared_dose_is_implementation_ready(self):
        result = po.evaluate(case("K6_declared_dose_is_ready")["document"])
        self.assertEqual(result["acceptance_matrix"][0]["status"],
                         po.STATUS_IMPLEMENTATION_READY)

    def test_no_clinical_pass_is_ever_produced(self):
        result = po.evaluate()
        self.assertEqual(result["clinical_passes"], 0)
        for row in result["acceptance_matrix"]:
            self.assertFalse(row["clinical_pass"])

    def test_a_declared_absent_source_is_mapped_but_not_accepted(self):
        result = po.evaluate()
        absent = [row for row in result["acceptance_matrix"]
                  if row["status"] == po.STATUS_SOURCE_ABSENT]
        self.assertTrue(absent)
        for row in absent:
            self.assertIsNotNone(row["reason"])
            self.assertFalse(row["clinical_pass"])


class IntegrationTests(unittest.TestCase):
    def test_every_registry_entry_is_represented(self):
        if not os.path.exists(REGISTRY):
            self.skipTest("the read-only local registry is not present in this worktree")
        with open(REGISTRY, encoding="utf-8") as handle:
            registry = json.load(handle)
        functional = {entry["id"] for entry in registry["functional_entries"]}
        physical = {entry["id"] for entry in registry["physical_entries"]}
        mapped = {record["paradigm_id"] for record in po.load_default_paradigms()["records"]}
        self.assertEqual(len(functional), 11)
        self.assertEqual(len(physical), 14)
        self.assertTrue(functional <= mapped, functional - mapped)
        self.assertTrue(physical <= mapped, physical - mapped)

    def test_the_coverage_counters_agree_with_the_registry(self):
        with open(REGISTRY, encoding="utf-8") as handle:
            registry = json.load(handle)
        document = po.load_default_paradigms()
        self.assertEqual(document["coverage"]["functional_total"],
                         registry["coverage"]["functional_total"])
        self.assertEqual(document["coverage"]["physical_total"],
                         registry["coverage"]["physical_total"])


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = po.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_the_three_declared_metrics_hold(self):
        summary = po.build_summary()
        self.assertTrue(summary["all_local_entries_mapped"])
        self.assertTrue(summary["no_unsupported_clinical_pass"])
        self.assertTrue(summary["non_keyboard_coverage_explicit"])

    def test_determinism_and_permutation(self):
        summary = po.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = po.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_the_claim_excludes_clinical_assertions(self):
        claim = po.build_summary()["claim"]
        self.assertIn("no clinical PASS", claim)
        self.assertIn("no patient", claim)

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(po.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H17-020")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(case("K6_declared_dose_is_ready")["document"], handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(po.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], po.RESULT_SCHEMA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
