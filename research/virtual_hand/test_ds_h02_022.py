#!/usr/bin/env python3
"""Targeted tests for DS-H02-022, contract ``independence-stress/v1``.

Closed-form, invariant, refusal and mutation coverage. The point of the task is
that a rigid wrist motion must NOT look like finger coupling, so the tests pin the
separation between the deliberately leaky baseline and the two candidates rather
than only asserting that some number exists.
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

import independence_stress as ib


def case(case_id):
    for entry in ib.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class ClosedFormTests(unittest.TestCase):
    def test_the_known_coupling_is_recovered(self):
        document, declared = ib.known_coupling_document(strength=0.8)
        result = ib.evaluate(document)
        error = result["metrics"]["partial_correlation"]["error_vs_declared"]
        self.assertLessEqual(error, 1e-6)
        self.assertAlmostEqual(declared[0][1], declared[1][0], places=12)

    def test_the_declared_coupling_is_what_the_samples_carry(self):
        document, declared = ib.known_coupling_document(strength=0.7)
        rows = {trace["finger"]: [sample["value"] for sample in trace["samples"]]
                for trace in document["traces"]}
        first, second = rows["index"], rows["middle"]
        mean_a = sum(first) / len(first)
        mean_b = sum(second) / len(second)
        numerator = sum((a - mean_a) * (b - mean_b) for a, b in zip(first, second))
        denominator = math.sqrt(sum((a - mean_a) ** 2 for a in first)
                                * sum((b - mean_b) ** 2 for b in second))
        self.assertAlmostEqual(declared[0][1], numerator / denominator, places=12)

    def test_for_two_fingers_the_partial_correlation_is_the_correlation(self):
        matrix = [[0.0, 1.0, 2.0, 3.0, 4.0], [0.0, 2.0, 4.0, 6.0, 8.0]]
        coupling = ib.partial_correlation(matrix)
        self.assertAlmostEqual(coupling[0][1], 1.0, places=6)

    def test_partial_correlation_removes_a_mediated_coupling(self):
        # x drives z which drives y: the marginal correlation is high while the
        # partial correlation, which conditions on the mediator, collapses
        x = [math.sin(0.4 * i) for i in range(40)]
        z = [0.9 * value for value in x]
        y = [0.9 * value + 0.05 * math.cos(1.7 * i) for i, value in enumerate(z)]
        matrix = [x, y, z]
        marginal = ib._cosine_coupling(matrix)
        partial = ib.partial_correlation(matrix)
        self.assertGreater(abs(marginal[0][1]), 0.9)
        self.assertLess(abs(partial[0][1]), abs(marginal[0][1]) - 0.5)


class SeparationTests(unittest.TestCase):
    def test_pure_rigid_motion_does_not_look_like_coupling(self):
        rigid = case("I3_pure_wrist_rigid_spillover_near_zero")["document"]
        result = ib.evaluate(rigid)
        baseline = result["ablations"]["without_rigid_removal"]["residual_max_abs_coupling"]
        derigid = result["ablations"]["with_rigid_removal"]["residual_max_abs_coupling"]
        self.assertGreater(baseline, 0.99)
        self.assertLessEqual(derigid, ib.SPILLOVER_TOLERANCE)
        self.assertTrue(result["decisions"]["rigid_wrist_spillover_near_zero"])

    def test_the_baseline_is_labelled_as_the_baseline(self):
        result = ib.evaluate(ib.known_coupling_document()[0])
        self.assertEqual(result["metrics"]["baseline_raw_cosine"]["label"], "baseline")
        self.assertEqual(result["metrics"]["normalized_energy"]["label"], "candidate")
        self.assertEqual(result["metrics"]["partial_correlation"]["label"], "candidate")
        self.assertEqual(result["metrics_compared"],
                         ["baseline_raw_cosine", "normalized_energy", "partial_correlation"])

    def test_the_ablation_table_holds_both_arms(self):
        result = ib.evaluate(case("I15_ablation_table_is_present")["document"])
        ablations = result["ablations"]
        self.assertIn("without_rigid_removal", ablations)
        self.assertIn("with_rigid_removal", ablations)
        self.assertGreater(ablations["without_rigid_removal"]["residual_max_abs_coupling"],
                           ablations["with_rigid_removal"]["residual_max_abs_coupling"])

    def test_a_slot_swap_is_detected(self):
        result = ib.evaluate(case("I5_slot_swap_is_detected")["document"])
        self.assertTrue(result["decisions"]["hand_swap_detected"])
        self.assertIn(ib.FINDING_SLOT_SWAP, result["finding_codes"])

    def test_natural_synergy_survives_the_partial_correlation(self):
        result = ib.evaluate(case("I4_natural_synergy_is_kept")["document"])
        self.assertIn(ib.FINDING_SYNERGY_KEPT, result["finding_codes"])

    def test_missing_samples_are_masked_and_never_filled_with_zero(self):
        result = ib.evaluate(case("I6_missing_finger_samples_are_masked")["document"])
        self.assertGreaterEqual(result["ablations"]["missingness"]["masked_samples"], 1)
        self.assertIn(ib.FINDING_MISSING_MASKED, result["finding_codes"])
        document = case("I6_missing_finger_samples_are_masked")["document"]
        fingers = [trace["finger"] for trace in document["traces"]]
        grid = ib._grid({trace["finger"]: trace for trace in document["traces"]},
                        sorted(fingers), None)
        matrix, masked, _ = ib._aligned_matrix(
            {trace["finger"]: trace for trace in document["traces"]}, sorted(fingers), grid)
        self.assertGreater(masked, 0)
        self.assertIn(None, [value for row in matrix for value in row])

    def test_unequal_sampling_is_resampled_onto_the_declared_grid(self):
        result = ib.evaluate(case("I7_unequal_sampling_is_resampled")["document"])
        self.assertIn(ib.FINDING_RESAMPLED, result["finding_codes"])
        self.assertEqual(result["ablations"]["resampling"]["grid_step_s"], 0.05)

    def test_provenance_kinds_stay_distinct(self):
        result = ib.evaluate(case("I14_provenance_kinds_stay_distinct")["document"])
        self.assertEqual(result["provenance_by_finger"],
                         {"index": "measured", "middle": "predicted", "ring": "final_output"})
        self.assertTrue(result["provenance_distinct"])


class RefusalTests(unittest.TestCase):
    def test_an_undeclared_frame_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I8_undeclared_frame_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_UNDECLARED_FRAME)

    def test_a_duplicate_finger_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I9_duplicate_finger_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_DUPLICATE_FINGER)

    def test_an_unknown_provenance_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I10_unknown_provenance_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_UNKNOWN_ENUM)

    def test_a_finger_with_no_observation_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I11_all_missing_finger_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_FINGER_ALL_MISSING)

    def test_one_finger_is_not_a_coupling_matrix(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I12_too_few_fingers_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_TOO_FEW_FINGERS)

    def test_a_non_finite_sample_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(case("I13_non_finite_refused")["document"])
        self.assertEqual(caught.exception.code, ib.REFUSAL_NON_FINITE)

    def test_a_backwards_clock_is_refused(self):
        document = ib._document([
            ib._trace("index", samples=[{"t_s": 0.0, "value": 0.1},
                                        {"t_s": 1.0, "value": 0.2}]),
            ib._trace("middle", samples=[{"t_s": 0.0, "value": 0.1},
                                         {"t_s": 1.0, "value": 0.2}])])
        document["traces"][0]["samples"] = [{"t_s": 0.0, "value": 0.1},
                                            {"t_s": -0.5, "value": 0.2}]
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(document)
        self.assertEqual(caught.exception.code, ib.REFUSAL_TIME_NOT_MONOTONE)

    def test_an_empty_trace_set_is_refused(self):
        with self.assertRaises(ib.IndependenceRefusal) as caught:
            ib.evaluate(ib._document([]))
        self.assertEqual(caught.exception.code, ib.REFUSAL_EMPTY)

    def test_the_refusal_vocabulary_is_unique(self):
        self.assertEqual(len(ib.ALL_REFUSALS), len(set(ib.ALL_REFUSALS)))
        self.assertEqual(len(ib.ALL_FINDINGS), len(set(ib.ALL_FINDINGS)))


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = ib.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_the_three_declared_metrics_hold(self):
        summary = ib.build_summary()
        self.assertTrue(summary["known_coupling_recovered"])
        self.assertTrue(summary["rigid_wrist_spillover_near_zero"])
        self.assertTrue(summary["hand_swap_detected_in_every_fixture"])

    def test_determinism_and_permutation(self):
        summary = ib.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = ib.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_no_device_or_clinical_claim(self):
        claim = ib.build_summary()["claim"]
        self.assertIn("no patient", claim)
        self.assertIn("synthetic", claim)

    def test_the_units_are_declared(self):
        result = ib.evaluate(ib.known_coupling_document()[0])
        self.assertEqual(result["units"]["time"], "seconds")
        self.assertEqual(result["units"]["coupling"], "dimensionless")

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(ib.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H02-022")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(ib.known_coupling_document()[0], handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(ib.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], ib.RESULT_SCHEMA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
