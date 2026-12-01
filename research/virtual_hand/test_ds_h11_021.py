#!/usr/bin/env python3
"""Targeted tests for DS-H11-021, contract ``bimanual-timing/v1``.

Expected values are hand-computed from the declared formulas.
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

import bimanual_timing as bt


def scenario(case_id):
    for entry in bt.build_scenarios():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class CircularFormulaTests(unittest.TestCase):
    def test_wrap_angle_maps_into_minus_pi_pi(self):
        self.assertAlmostEqual(bt.wrap_angle(0.0), 0.0, places=12)
        self.assertAlmostEqual(bt.wrap_angle(math.pi + 0.1), -math.pi + 0.1, places=12)
        self.assertAlmostEqual(bt.wrap_angle(-math.pi - 0.1), math.pi - 0.1, places=12)

    def test_a_constant_relative_phase_locks_perfectly(self):
        angles = [math.pi / 2.0] * 8
        self.assertAlmostEqual(bt.circular_mean(angles), math.pi / 2.0, places=12)
        self.assertAlmostEqual(bt.phase_locking_value(angles), 1.0, places=12)

    def test_opposite_phases_have_no_resultant(self):
        # +pi/2 and -pi/2 cancel, so the resultant length is zero and the circular
        # mean is the degenerate atan2(0, 0) = 0 rather than either input
        angles = [math.pi / 2.0, -math.pi / 2.0]
        self.assertAlmostEqual(bt.circular_mean(angles), 0.0, places=12)
        self.assertAlmostEqual(bt.phase_locking_value(angles), 0.0, places=12)

    def test_the_locking_value_never_exceeds_one(self):
        for count in (1, 3, 7):
            value = bt.phase_locking_value([0.1] * count)
            self.assertLessEqual(value, 1.0)


class KnownLagAndPhaseTests(unittest.TestCase):
    def test_the_declared_lags_are_recovered(self):
        for case_id, expected in (("S1_known_lag_0", 0.0),
                                  ("S2_known_lag_plus_20", 0.20),
                                  ("S3_known_lag_minus_20", -0.20)):
            result = bt.evaluate(scenario(case_id)["trace"])
            self.assertAlmostEqual(result["decision"]["recovered_lag_s"], expected,
                                   places=6, msg=case_id)
            self.assertGreaterEqual(result["decision"]["phase_locking_value"], 0.999)

    def test_a_constant_phase_offset_is_recovered(self):
        result = bt.evaluate(scenario("S4_known_phase_offset")["trace"])
        angle = result["decision"]["relative_phase_rad"]
        self.assertLessEqual(abs(angle - math.pi / 2.0), 0.05)

    def test_lag_and_phase_are_declared_degenerate_at_one_frequency(self):
        # a constant offset and a constant lag are the same observation here, and
        # the result says so instead of quoting the number as a lag
        result = bt.evaluate(scenario("S2_known_lag_plus_20")["trace"])
        self.assertTrue(result["decision"]["lag_phase_degenerate"])
        self.assertIn("indistinguishable", result["answers"]["phase_model"]
                      ["lag_degeneracy_note"])
        self.assertEqual(result["answers"]["phase_model"]["grid_search"]["authority"],
                         "baseline")

    def test_the_index_paired_reading_is_only_a_baseline(self):
        result = bt.evaluate(scenario("S2_known_lag_plus_20")["trace"])
        self.assertEqual(result["answers"]["raw_correlation"]["authority"], "baseline")
        self.assertEqual(result["answers"]["phase_model"]["authority"], "candidate")
        self.assertEqual(result["answers"]["raw_correlation"]["paired_by"], "index")

    def test_the_candidate_matches_the_declared_baselines_and_beats_zero_lag(self):
        result = bt.evaluate(scenario("S2_known_lag_plus_20")["trace"])
        self.assertGreaterEqual(len(result["baselines"]), 3)
        for baseline in result["baselines"]:
            self.assertIsNotNone(baseline["lag_error_s"])
        # the baselines that were HANDED a lag tie with the candidate when the lag
        # is the true one, so the result reports a tie and not a strict win
        handed = {baseline["assumed_lag_s"]: baseline for baseline in result["baselines"]}
        self.assertIn(0.20, handed)
        self.assertEqual(abs(handed[0.20]["lag_error_s"]), 0.0)
        # the decisive comparison is against the naive zero-lag reading
        zero = next(baseline for baseline in result["baselines"]
                    if baseline["baseline"] == "zero_lag_phase")
        self.assertGreater(abs(zero["lag_error_s"]), 0.0)
        self.assertEqual(result["decision"]["candidate_lag_error_s"], 0.0)
        self.assertEqual(result["decision"]["best_baseline_lag_error_s"], 0.0)
        self.assertFalse(result["decision"]["candidate_beats_baselines"])

    def test_the_ablation_table_is_present_and_detects(self):
        result = bt.evaluate(scenario("S5_clock_reset_segmented")["trace"])
        names = [row["ablation"] for row in result["ablation_table"]]
        self.assertIn("A1_no_clock_segmentation", names)
        self.assertIn("A2_linear_phase_difference", names)
        for row in result["ablation_table"]:
            self.assertIsNotNone(row["counter"])
            self.assertIn("detected", row)


class EdgeCaseTests(unittest.TestCase):
    def test_a_clock_reset_is_segmented_not_refused(self):
        result = bt.evaluate(scenario("S5_clock_reset_segmented")["trace"])
        phase = result["answers"]["phase_model"]
        self.assertGreaterEqual(max(phase["segment_count"].values()), 2)
        self.assertTrue(phase["resets"])
        self.assertIn(bt.FINDING_CLOCK_RESET, result["finding_codes"])

    def test_a_short_backwards_step_is_still_refused(self):
        series = bt._series(0.5, 0.0, 0.0, duration_s=1.0, rate_hz=20.0)
        series["left"][5]["t_s"] = series["left"][4]["t_s"] - 0.01
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(bt._trace("short", series, []))
        self.assertEqual(caught.exception.code, bt.REFUSAL_MALFORMED)

    def test_a_duplicate_terminal_is_counted(self):
        result = bt.evaluate(scenario("S7_duplicate_terminal")["trace"])
        self.assertGreaterEqual(result["answers"]["role_transfer"]["duplicate_terminals"], 1)
        self.assertIn(bt.FINDING_DUPLICATE_TERMINAL, result["finding_codes"])

    def test_handover_and_swap_are_separated_by_the_declared_window(self):
        handover = bt.evaluate(scenario("S6_hand_over")["trace"])
        swap = bt.evaluate(scenario("S11_swap_detected")["trace"])
        self.assertIn(bt.FINDING_HANDOVER, handover["finding_codes"])
        self.assertIn(bt.FINDING_HAND_SWAP, swap["finding_codes"])
        self.assertGreater(handover["answers"]["role_transfer"]["transfers"], 0)
        self.assertGreater(swap["answers"]["role_transfer"]["swaps"], 0)

    def test_asymmetric_roles_are_reported(self):
        result = bt.evaluate(scenario("S8_asymmetric_roles")["trace"])
        self.assertTrue(result["answers"]["role_transfer"]["asymmetric_roles"])
        self.assertIn(bt.FINDING_ASYMMETRIC_ROLES, result["finding_codes"])

    def test_unequal_sampling_still_pairs_samples(self):
        result = bt.evaluate(scenario("S10_unequal_sampling")["trace"])
        self.assertGreaterEqual(result["answers"]["phase_model"]["sample_pairs"], 10)


class RefusalTests(unittest.TestCase):
    def test_an_undeclared_hand_is_refused(self):
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(scenario("S12_unknown_hand_refused")["trace"])
        self.assertEqual(caught.exception.code, bt.REFUSAL_UNKNOWN_HAND)

    def test_undeclared_provenance_is_refused(self):
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(scenario("S13_undeclared_provenance_refused")["trace"])
        self.assertEqual(caught.exception.code, bt.REFUSAL_PROVENANCE)

    def test_an_unknown_event_kind_is_refused(self):
        trace = scenario("S1_known_lag_0")["trace"]
        trace = json.loads(json.dumps(trace))
        trace["events"] = [{"t_s": 0.0, "hand": "left", "kind": "Squeeze"}]
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(trace)
        self.assertEqual(caught.exception.code, bt.REFUSAL_UNKNOWN_KIND)

    def test_a_non_finite_sample_is_refused(self):
        trace = scenario("S1_known_lag_0")["trace"]
        trace = json.loads(json.dumps(trace))
        trace["series"]["left"][0]["phase_rad"] = "NaN"
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(trace)
        self.assertEqual(caught.exception.code, bt.REFUSAL_MALFORMED)
        trace = json.loads(json.dumps(scenario("S1_known_lag_0")["trace"]))
        trace["series"]["left"][0]["t_s"] = float("inf")
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate(trace)
        self.assertEqual(caught.exception.code, bt.REFUSAL_NON_FINITE)

    def test_an_empty_series_is_refused(self):
        with self.assertRaises(bt.TimingRefusal) as caught:
            bt.evaluate({"schema": bt.SCHEMA_ID, "provenance": "measured", "series": {}})
        self.assertEqual(caught.exception.code, bt.REFUSAL_EMPTY)

    def test_every_declared_refusal_code_is_unique(self):
        self.assertEqual(len(bt.ALL_REFUSALS), len(set(bt.ALL_REFUSALS)))


class CorpusAndDeterminismTests(unittest.TestCase):
    def test_every_scenario_matches(self):
        summary = bt.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["scenario_count"], 14)

    def test_the_three_declared_metrics_hold(self):
        summary = bt.build_summary()
        self.assertTrue(summary["known_lag_recovered"])
        self.assertTrue(summary["clock_resets_segmented"])
        self.assertTrue(summary["duplicate_terminal_detected"])

    def test_results_are_deterministic_and_permutation_identical(self):
        summary = bt.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_the_authority_labels_are_declared(self):
        labels = bt.build_summary()["authority_labels"]
        self.assertEqual(labels["raw_correlation"], "baseline")
        self.assertEqual(labels["phase_model"], "candidate")
        self.assertEqual(labels["aligned_order"], "candidate")
        for key, value in labels.items():
            self.assertIn(value, ("baseline", "candidate"), msg=key)

    def test_provenance_is_carried_through(self):
        predicted = bt.evaluate(scenario("S14_unpaired_provenance")["trace"])
        self.assertEqual(predicted["provenance"], "predicted")
        measured = bt.evaluate(scenario("S1_known_lag_0")["trace"])
        self.assertEqual(measured["provenance"], "measured")

    def test_no_device_or_clinical_claim(self):
        summary = bt.build_summary()
        self.assertIn("synthetic", summary["claim"])
        self.assertIn("no device", summary["claim"])
        result = bt.evaluate(scenario("S1_known_lag_0")["trace"])
        self.assertIn("no device", result["claim"])

    def test_canonical_json_is_sorted_ascii(self):
        text = bt.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_the_cli_writes_results_and_accepts_a_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(bt.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H11-021")
            trace_path = os.path.join(folder, "trace.json")
            with open(trace_path, "w", encoding="utf-8") as handle:
                json.dump(scenario("S2_known_lag_plus_20")["trace"], handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(bt.main(["--trace", trace_path, "--json"]), 0)
            payload = json.loads(stream.getvalue())
            self.assertEqual(payload["schema"], bt.RESULT_SCHEMA)
            self.assertAlmostEqual(payload["decision"]["recovered_lag_s"], 0.20, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
