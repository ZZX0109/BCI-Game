#!/usr/bin/env python3
"""Targeted tests for DS-H09-021, contract ``grasp-geometry/v1``.

Closed-form, invariant, refusal and mutation coverage. Two invariants carry the
task: a degenerate contact set may never receive a stability verdict, and no field
of the result may read as a force, because a geometric proxy presented as grip
force is exactly the overclaim the task forbids.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import grasp_geometry_oracle as gg


def case(case_id):
    for entry in gg.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class TaxonomyTests(unittest.TestCase):
    def test_a_four_contact_box_wrap_is_a_power_grasp(self):
        result = gg.evaluate(case("G1_power_box_is_ok")["document"])
        self.assertEqual(result["grade"], gg.GRADE_OK)
        self.assertEqual(result["taxonomy"]["predicted"], "power")
        self.assertTrue(result["stability_proxy"]["proxy_stable"])
        self.assertEqual(result["taxonomy"]["declared"], "power")

    def test_a_three_contact_sphere_grasp_is_precision(self):
        result = gg.evaluate(case("G2_precision_sphere_classified")["document"])
        self.assertEqual(result["taxonomy"]["predicted"], "precision")

    def test_an_antipodal_cylinder_grasp_shows_opposition(self):
        result = gg.evaluate(case("G3_cylinder_antipodal")["document"])
        opposition = result["geometry"]["normal_opposition_deg"]
        self.assertIsNotNone(opposition, "every cylinder contact declares a normal")
        self.assertGreaterEqual(opposition, 170.0)
        # a fully balanced antipodal grasp has no single grasp plane, so the span
        # containment is UNDETERMINED and must be reported as null, not guessed
        self.assertIsNone(result["geometry"]["convex_span_contains_com"])
        self.assertIn(gg.FINDING_SPAN_AXIS_DEGENERATE, result["finding_codes"])
        self.assertFalse(result["stability_proxy"]["proxy_stable"])
        self.assertEqual(result["grade"], gg.GRADE_OK)

    def test_the_scores_are_declared_and_bounded(self):
        result = gg.evaluate(case("G1_power_box_is_ok")["document"])
        scores = result["taxonomy"]["scores"]
        self.assertEqual(sorted(scores), sorted(gg.TAXONOMY))
        for value in scores.values():
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)

    def test_the_classifier_beats_the_contact_count_baseline(self):
        summary = gg.build_summary()
        self.assertGreater(summary["taxonomy_accuracy"],
                           summary["baseline_accuracy_contact_count_only"])
        self.assertEqual(summary["baseline_label"], "contact count alone")

    def test_the_confusion_matrix_covers_every_labelled_fixture(self):
        matrix = gg.build_summary()["taxonomy_confusion_matrix"]
        self.assertIn("power", matrix)
        self.assertIn("precision", matrix)
        total = sum(sum(row.values()) for row in matrix.values())
        labelled = 0
        for entry in gg.build_cases():
            if "declared_taxonomy" not in entry["document"]:
                continue
            try:
                gg.evaluate(entry["document"])
            except gg.GraspRefusal:
                continue
            labelled += 1
        self.assertEqual(total, labelled)
        self.assertGreaterEqual(labelled, 4)


class GradeTests(unittest.TestCase):
    def test_a_missing_normal_refuses_a_verdict(self):
        result = gg.evaluate(case("G4_missing_normal_grades_insufficient")["document"])
        self.assertEqual(result["grade"], gg.GRADE_INSUFFICIENT)
        self.assertIsNone(result["stability_proxy"])
        self.assertIn(gg.FINDING_NORMAL_MISSING, result["finding_codes"])

    def test_an_unknown_friction_is_not_guessed(self):
        result = gg.evaluate(case("G5_unknown_friction_grades_insufficient")["document"])
        self.assertEqual(result["grade"], gg.GRADE_INSUFFICIENT)
        self.assertIsNone(result["stability_proxy"])
        self.assertIn(gg.FINDING_FRICTION_UNKNOWN, result["finding_codes"])

    def test_collinear_contacts_are_degenerate(self):
        result = gg.evaluate(case("G6_collinear_contacts_are_degenerate")["document"])
        self.assertEqual(result["grade"], gg.GRADE_DEGENERATE)
        self.assertIsNone(result["stability_proxy"])

    def test_coincident_contacts_are_degenerate(self):
        result = gg.evaluate(case("G7_coincident_contacts_are_degenerate")["document"])
        self.assertEqual(result["grade"], gg.GRADE_DEGENERATE)

    def test_slip_is_graded_slip(self):
        result = gg.evaluate(case("G8_slip_is_detected")["document"])
        self.assertEqual(result["grade"], gg.GRADE_SLIP)
        self.assertIn(gg.FINDING_SLIP, result["finding_codes"])
        self.assertIsNone(result["stability_proxy"])

    def test_teleport_outranks_slip(self):
        result = gg.evaluate(case("G9_teleport_is_detected")["document"])
        self.assertEqual(result["grade"], gg.GRADE_TELEPORT)
        self.assertIn(gg.FINDING_TELEPORT, result["finding_codes"])

    def test_only_the_ok_grade_yields_a_stability_verdict(self):
        for entry in gg.build_cases():
            try:
                result = gg.evaluate(entry["document"])
            except gg.GraspRefusal:
                continue
            if result["grade"] == gg.GRADE_OK:
                self.assertIsNotNone(result["stability_proxy"])
            else:
                self.assertIsNone(result["stability_proxy"])


class RefusalTests(unittest.TestCase):
    def test_an_undeclared_frame_is_refused(self):
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(case("G10_undeclared_frame_refused")["document"])
        self.assertEqual(caught.exception.code, gg.REFUSAL_UNDECLARED_FRAME)

    def test_an_unknown_shape_is_refused(self):
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(case("G11_unknown_shape_refused")["document"])
        self.assertEqual(caught.exception.code, gg.REFUSAL_UNKNOWN_SHAPE)

    def test_a_duplicate_contact_is_refused(self):
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(case("G12_duplicate_contact_refused")["document"])
        self.assertEqual(caught.exception.code, gg.REFUSAL_DUPLICATE_CONTACT)

    def test_an_unknown_provenance_is_refused(self):
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(case("G13_missing_provenance_refused")["document"])
        self.assertEqual(caught.exception.code, gg.REFUSAL_UNKNOWN_ENUM)

    def test_an_empty_contact_set_is_refused(self):
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(case("G14_empty_contacts_refused")["document"])
        self.assertEqual(caught.exception.code, gg.REFUSAL_EMPTY)

    def test_a_non_finite_point_is_refused(self):
        document = case("G1_power_box_is_ok")["document"]
        document["contacts"][0]["point_m"] = [float("nan"), 0.0, 0.0]
        with self.assertRaises(gg.GraspRefusal) as caught:
            gg.evaluate(document)
        self.assertEqual(caught.exception.code, gg.REFUSAL_NON_FINITE)


class MutationTests(unittest.TestCase):
    def test_stripping_a_normal_degrades_the_grade(self):
        document = json.loads(json.dumps(case("G1_power_box_is_ok")["document"]))
        document["contacts"][0]["normal"] = None
        result = gg.evaluate(document)
        self.assertEqual(result["grade"], gg.GRADE_INSUFFICIENT)
        self.assertIsNone(result["stability_proxy"])

    def test_flattening_the_normals_breaks_the_opposition(self):
        document = json.loads(json.dumps(case("G1_power_box_is_ok")["document"]))
        for contact in document["contacts"]:
            contact["normal"] = [0.0, 0.0, 1.0]
        result = gg.evaluate(document)
        self.assertFalse(result["stability_proxy"]["normal_opposition_at_least_deg"])
        self.assertFalse(result["stability_proxy"]["proxy_stable"])

    def test_moving_a_contact_off_the_span_drops_com_containment(self):
        document = json.loads(json.dumps(case("G1_power_box_is_ok")["document"]))
        document["contacts"] = document["contacts"][:2]
        result = gg.evaluate(document)
        self.assertFalse(result["stability_proxy"]["convex_span_contains_com"])

    def test_the_fifteen_declared_cases_all_match(self):
        summary = gg.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_degenerate_cases_are_rejected(self):
        self.assertTrue(gg.build_summary()["degenerate_cases_rejected"])


class ProxyWordingTests(unittest.TestCase):
    def test_no_result_key_reads_as_a_force(self):
        result = gg.evaluate(case("G1_power_box_is_ok")["document"])
        found = gg._forbidden_keys(result)
        self.assertEqual(found, [])
        self.assertTrue(result["geometric_proxy_only"])
        self.assertIn("no force", result["claim"])
        self.assertIn("grip force", result["claim"])

    def test_the_summary_keeps_the_proxy_flag(self):
        summary = gg.build_summary()
        self.assertTrue(summary["proxy_never_presented_as_grip_force"])
        self.assertEqual(summary["forbidden_keys_found"], [])

    def test_no_clinical_or_device_claim(self):
        claim = gg.build_summary()["claim"]
        self.assertIn("no device", claim)
        self.assertIn("patient", claim)


class DeterminismTests(unittest.TestCase):
    def test_determinism_and_permutation(self):
        summary = gg.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = gg.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_the_thresholds_are_echoed(self):
        result = gg.evaluate(case("G1_power_box_is_ok")["document"])
        self.assertEqual(result["thresholds"]["min_contacts"], gg.MIN_CONTACTS)
        self.assertEqual(result["thresholds"]["teleport_step_m"], gg.TELEPORT_STEP_M)

    def test_provenance_stays_per_contact(self):
        result = gg.evaluate(case("G1_power_box_is_ok")["document"])
        self.assertEqual(result["provenance_by_contact"]["c1"], "measured")

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(gg.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H09-021")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(case("G1_power_box_is_ok")["document"], handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(gg.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], gg.RESULT_SCHEMA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
