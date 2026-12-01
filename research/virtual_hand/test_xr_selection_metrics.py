#!/usr/bin/env python3
"""Targeted tests for DS-H13-021, contract ``xr-selection-metrics/v1``.

Unit scope: closed-form throughput and refusals. Integration scope: the H12
pairing semantics, where an event that cannot be paired is refused instead of
being given a made-up partner. No participant and no human result is involved.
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

import xr_selection_metrics as xm


def case(case_id):
    for entry in xm.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class ClosedFormTests(unittest.TestCase):
    def test_the_closed_form_throughput_is_recovered_exactly(self):
        document, known = xm.known_throughput_document(distance=0.5, width=0.05,
                                                       movement_time=0.5)
        expected = math.log(0.5 / 0.05 + 1.0, 2.0) / 0.5
        self.assertAlmostEqual(known, expected, places=12)
        result = xm.evaluate(document)
        self.assertAlmostEqual(result["throughput"]["aggregate_bits_per_s"], expected,
                               places=12)
        self.assertAlmostEqual(result["throughput"]["per_trial_mean_bits_per_s"], expected,
                               places=12)

    def test_the_index_of_difficulty_uses_the_declared_formula(self):
        result = xm.evaluate(xm._document([xm._trial("i1", distance=0.5, width=0.05)]))
        row = result["trial_outcomes"][0]
        self.assertAlmostEqual(row["index_of_difficulty_bits"], math.log(11.0, 2.0),
                               places=12)

    def test_the_effective_width_uses_the_iso_factor_on_the_endpoints(self):
        endpoints = [0.0, 0.1, -0.1, 0.0]
        mean = sum(endpoints) / len(endpoints)
        variance = sum((value - mean) ** 2 for value in endpoints) / (len(endpoints) - 1)
        expected = xm.EFFECTIVE_WIDTH_FACTOR * math.sqrt(variance)
        measured, basis = xm.effective_width({"endpoints_m": endpoints}, 0.05)
        self.assertEqual(basis, "endpoint_spread")
        self.assertAlmostEqual(measured, expected, places=12)

    def test_the_declared_width_is_the_fallback(self):
        measured, basis = xm.effective_width({"endpoints_m": None}, 0.07)
        self.assertEqual(basis, "declared_width")
        self.assertAlmostEqual(measured, 0.07, places=12)

    def test_the_quantiles_are_nearest_rank_samples(self):
        samples = [0.1 * (index + 1) for index in range(10)]
        self.assertAlmostEqual(xm.nearest_rank(samples, 50), 0.5, places=12)
        self.assertAlmostEqual(xm.nearest_rank(samples, 95), 1.0, places=12)
        self.assertIsNone(xm.nearest_rank([], 50))


class RefusalTests(unittest.TestCase):
    def test_a_zero_effective_width_is_refused(self):
        result = xm.evaluate(case("X2_zero_width_refused")["document"])
        self.assertEqual(result["refusals"][0]["refusal_code"], xm.REFUSAL_ZERO_WIDTH)
        self.assertEqual(result["throughput"]["usable_trials"], 0)

    def test_a_miss_stays_in_the_error_rate_and_out_of_throughput(self):
        result = xm.evaluate(case("X3_miss_only_refused_but_counted")["document"])
        self.assertEqual(result["refusals"][0]["refusal_code"], xm.REFUSAL_MISS_ONLY)
        self.assertTrue(result["refusals"][0]["counts_as_error"])
        self.assertAlmostEqual(result["error"]["miss_rate"], 1.0, places=12)
        self.assertEqual(result["throughput"]["usable_trials"], 0)

    def test_an_unreachable_target_is_not_a_miss(self):
        result = xm.evaluate(case("X4_unreachable_is_not_a_miss")["document"])
        self.assertEqual(result["refusals"][0]["refusal_code"], xm.REFUSAL_UNREACHABLE)
        self.assertFalse(result["refusals"][0]["counts_as_error"])
        self.assertAlmostEqual(result["error"]["miss_rate"], 0.0, places=12)
        self.assertEqual(result["error"]["unreachable"], 1)

    def test_an_occluded_target_is_refused(self):
        result = xm.evaluate(case("X5_occluded_refused")["document"])
        self.assertEqual(result["refusals"][0]["refusal_code"], xm.REFUSAL_OCCLUDED)
        self.assertFalse(result["refusals"][0]["counts_as_error"])

    def test_an_unpaired_event_is_refused_rather_than_paired(self):
        # the H12 pairing semantics: no partner is invented for a missing event
        result = xm.evaluate(case("X6_unpaired_event_refused")["document"])
        self.assertEqual(result["refusals"][0]["refusal_code"], xm.REFUSAL_UNPAIRED)

    def test_a_selection_before_its_start_is_refused(self):
        document = xm._document([dict(xm._trial("b1"), movement_start_s=1.0,
                                      selection_s=0.5)])
        with self.assertRaises(xm.SelectionRefusal) as caught:
            xm.evaluate(document)
        self.assertEqual(caught.exception.code, xm.REFUSAL_UNPAIRED)

    def test_both_frames_are_required(self):
        with self.assertRaises(xm.SelectionRefusal) as caught:
            xm.evaluate(case("X7_undeclared_frames_refused")["document"])
        self.assertEqual(caught.exception.code, xm.REFUSAL_FRAMES)

    def test_every_trial_declares_its_provenance(self):
        with self.assertRaises(xm.SelectionRefusal) as caught:
            xm.evaluate(case("X8_missing_provenance_refused")["document"])
        self.assertEqual(caught.exception.code, xm.REFUSAL_MIXED_PROVENANCE)

    def test_an_empty_trial_set_is_refused(self):
        with self.assertRaises(xm.SelectionRefusal) as caught:
            xm.evaluate(case("X14_empty_trials_refused")["document"])
        self.assertEqual(caught.exception.code, xm.REFUSAL_EMPTY)

    def test_a_non_finite_sample_is_refused(self):
        document = xm._document([xm._trial("n1", distance=float("inf"))])
        with self.assertRaises(xm.SelectionRefusal) as caught:
            xm.evaluate(document)
        self.assertEqual(caught.exception.code, xm.REFUSAL_NON_FINITE)

    def test_every_invalid_trial_is_refused_with_a_code(self):
        result = xm.evaluate(case("X12_all_invalid_refused")["document"])
        self.assertTrue(result["all_invalid_trials_refused"])
        for row in result["refusals"]:
            self.assertIn(row["refusal_code"], xm.ALL_REFUSALS)
        self.assertEqual(result["throughput"]["usable_trials"], 1)

    def test_the_refusal_vocabulary_is_unique(self):
        self.assertEqual(len(xm.ALL_REFUSALS), len(set(xm.ALL_REFUSALS)))
        self.assertEqual(len(xm.ALL_FINDINGS), len(set(xm.ALL_FINDINGS)))


class ReportingTests(unittest.TestCase):
    def test_near_and_far_field_are_reported_separately(self):
        result = xm.evaluate(case("X10_near_far_reported_separately")["document"])
        self.assertEqual(sorted(result["throughput"]["by_field"]), ["far", "near"])
        self.assertIn(xm.FINDING_NEAR_FAR_SPLIT, result["finding_codes"])

    def test_simulation_hid_and_video_stay_separate(self):
        result = xm.evaluate(case("X11_provenance_blocks_separate")["document"])
        self.assertEqual(result["provenance_blocks"], ["hid", "simulation", "video"])
        self.assertTrue(result["provenance_separated"])

    def test_clock_drift_is_reported_from_the_declared_clock(self):
        result = xm.evaluate(case("X15_clock_drift_reported")["document"])
        self.assertIn(xm.FINDING_CLOCK_DRIFT, result["finding_codes"])

    def test_the_conventions_are_echoed_with_the_result(self):
        result = xm.evaluate(case("X1_known_throughput_recovered")["document"])
        conventions = result["conventions"]
        self.assertEqual(conventions["effective_width_factor"], 4.133)
        self.assertIn("log2", conventions["index_of_difficulty"])
        self.assertEqual(conventions["quantiles"], "nearest rank, no interpolation")

    def test_no_human_result_is_claimed(self):
        result = xm.evaluate(case("X1_known_throughput_recovered")["document"])
        self.assertIn("no participant", result["claim"])
        self.assertIn("synthetic", result["claim"])


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = xm.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_the_three_declared_metrics_hold(self):
        summary = xm.build_summary()
        self.assertTrue(summary["known_throughput_recovered"])
        self.assertTrue(summary["all_invalid_trials_refused"])
        self.assertTrue(summary["latency_quantiles_deterministic"])

    def test_determinism_and_permutation(self):
        summary = xm.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = xm.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(xm.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H13-021")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(case("X1_known_throughput_recovered")["document"], handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(xm.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], xm.RESULT_SCHEMA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
