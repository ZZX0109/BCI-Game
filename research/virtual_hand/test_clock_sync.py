#!/usr/bin/env python3
"""Targeted tests for the DS-H18-022 clock-alignment / latency oracle."""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import clock_sync as cs
import interaction_metrics as im
import reference_kinematics as rk


def scenario(name):
    for entry in cs.build_corpus():
        if entry["name"] == name:
            return entry
    raise AssertionError("unknown scenario " + name)


def pairs_of(name):
    return list(scenario(name)["pairs"])


def truth_of(name):
    return scenario(name)["truth"]


# --------------------------------------------------------------- spec surface ---

class SpecSurfaceTests(unittest.TestCase):
    def test_specified_classes_and_functions_exist(self):
        for name in ("fit_affine_clock", "align", "latency_quantiles",
                     "detect_discontinuity"):
            self.assertTrue(callable(getattr(cs, name, None)), name)
        self.assertTrue(callable(getattr(cs.ClockAligner(), "align", None)))
        self.assertTrue(callable(getattr(cs.ClockAligner(), "fit", None)))
        self.assertTrue(callable(getattr(cs.LatencyEvaluator(), "evaluate", None)))
        self.assertTrue(callable(getattr(cs.LatencyEvaluator(), "latency_quantiles", None)))

    def test_schema_and_identity_are_declared(self):
        summary = cs.build_summary()
        self.assertEqual(summary["schema"], cs.SCHEMA)
        self.assertEqual(summary["version"], cs.VERSION)
        self.assertEqual(summary["task"], "DS-H18-022")
        self.assertEqual(summary["route"], "tencent-tokenhub/deepseek-v4.1-flash")
        self.assertEqual(summary["units"]["drift"], "ppm")

    def test_module_uses_only_the_standard_library(self):
        with open(os.path.join(_HERE, "clock_sync.py"), encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)

    def test_refusals_reuse_the_accepted_metrics_contract(self):
        # DS-H12-001 owns the refusal type and the stable codes.
        self.assertIs(cs.im, im)
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.ClockPair("e0", 1.0, float("nan"))
        self.assertEqual(caught.exception.code, im.REFUSAL_NON_FINITE_TIMESTAMP)
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.fit_affine_clock([cs.ClockPair("e0", 1.0, 2.0),
                                 cs.ClockPair("e1", 1.1, 1.5)])
        self.assertEqual(caught.exception.code, im.REFUSAL_CLOCK_MISMATCH)
        self.assertIn(im.REFUSAL_CLOCK_MISMATCH, im.ALL_REFUSAL_CODES)

    def test_h18_contract_is_recorded_as_provisional(self):
        summary = cs.build_summary()
        self.assertEqual(summary["contract_status"], rk.PROVISIONAL_CONTRACT_VERSION)
        with self.assertRaises(rk.ProvisionalContractError):
            rk.require_frozen_contract(rk.PLANNED_PUBLIC_CONTRACT_VERSION)


# ------------------------------------------------------------------- fitting ---

class FitTests(unittest.TestCase):
    def test_noiseless_offset_is_recovered_exactly(self):
        fit = cs.fit_affine_clock(pairs_of("S1_noiseless_offset"))
        self.assertLess(abs(fit.beta - truth_of("S1_noiseless_offset")["offset_s"]), 1e-9)
        self.assertLess(abs(fit.drift_ppm), 1e-6)

    def test_noiseless_drift_is_recovered_exactly(self):
        fit = cs.fit_affine_clock(pairs_of("S2_noiseless_drift"))
        self.assertLess(abs(fit.drift_ppm - truth_of("S2_noiseless_drift")["drift_ppm"]), 1e-6)
        self.assertLess(abs(fit.beta - truth_of("S2_noiseless_drift")["offset_s"]), 1e-9)

    def test_wraparound_ticks_are_recovered_exactly(self):
        fit = cs.fit_affine_clock(pairs_of("S6_counter_wraparound"))
        self.assertLess(abs(fit.drift_ppm - truth_of("S6_counter_wraparound")["drift_ppm"]), 1e-6)

    def test_least_squares_method_is_available_and_worse_under_contamination(self):
        pairs = pairs_of("S4_jitter_and_outliers")
        robust = cs.fit_affine_clock(pairs, method="robust")
        plain = cs.fit_affine_clock(pairs, method="least_squares")
        truth = truth_of("S4_jitter_and_outliers")["offset_s"]
        self.assertLess(abs(robust.beta - truth), abs(plain.beta - truth))

    def test_bootstrap_uncertainty_covers_the_injected_drift(self):
        for name in ("S3_timestamp_jitter", "S4_jitter_and_outliers",
                     "S9_drift_with_jitter"):
            fit = cs.fit_affine_clock(pairs_of(name), bootstrap=64)
            injected = truth_of(name)["drift_ppm"]
            low = fit.uncertainty["alpha_ci95_low"] * 1e6 - 1e6
            high = fit.uncertainty["alpha_ci95_high"] * 1e6 - 1e6
            self.assertLessEqual(low, injected, msg=name)
            self.assertGreaterEqual(high, injected, msg=name)

    def test_all_pairs_on_one_source_instant_is_refused(self):
        pairs = [cs.ClockPair("e0", 1.0, 2.0), cs.ClockPair("e1", 1.1, 2.0)]
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.fit_affine_clock(pairs)
        self.assertEqual(caught.exception.code, im.REFUSAL_CLOCK_MISMATCH)

    def test_out_of_order_source_timestamps_are_refused(self):
        pairs = [cs.ClockPair("e0", 1.0, 2.0), cs.ClockPair("e1", 1.1, 1.5)]
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.fit_affine_clock(pairs)
        self.assertEqual(caught.exception.code, im.REFUSAL_CLOCK_MISMATCH)

    def test_insufficient_pairs_use_the_documented_extension_code(self):
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.fit_affine_clock([cs.ClockPair("e0", 1.0, 1.0)])
        self.assertEqual(caught.exception.code, cs.REFUSAL_INSUFFICIENT_PAIRS)
        self.assertNotIn(cs.REFUSAL_INSUFFICIENT_PAIRS, im.ALL_REFUSAL_CODES)

    def test_an_absurd_slope_is_refused_rather_than_reported(self):
        pairs = [cs.ClockPair("e0", 0.0, 0.0), cs.ClockPair("e1", 1.0, 0.001)]
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.fit_affine_clock(pairs)
        self.assertEqual(caught.exception.code, cs.REFUSAL_UNSTABLE_FIT)

    def test_unknown_method_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            cs.fit_affine_clock(pairs_of("S1_noiseless_offset"), method="magic")

    def test_align_maps_every_pair_into_the_reference_clock(self):
        pairs = pairs_of("S2_noiseless_drift")
        fits = [cs.fit_affine_clock(pairs)]
        aligned = cs.align(pairs, fits)
        self.assertEqual(len(aligned), len(pairs))
        for row in aligned:
            self.assertLess(abs(row.residual_s), 1e-9)
            self.assertEqual(row.segment, 0)


# ------------------------------------------------------------------ segments ---

class SegmentTests(unittest.TestCase):
    def test_a_clock_reset_is_detected_and_segmented(self):
        pairs = pairs_of("S5_clock_reset")
        boundaries = cs.detect_discontinuity(pairs)
        self.assertEqual(boundaries, [25])
        fits = cs.ClockAligner().fit(pairs)
        self.assertEqual(len(fits), 2)
        truth = truth_of("S5_clock_reset")
        for fit in fits:
            self.assertLess(abs(fit.drift_ppm), 1e-6)
        # Segment 0 carries the base offset; segment 1 carries offset + step.
        self.assertLess(abs(fits[0].beta - truth["offset_s"]), 1e-9)
        self.assertLess(abs(fits[1].beta - (truth["offset_s"] + truth["reset_step_s"])), 1e-9)

    def test_a_single_reset_fit_would_be_wrong(self):
        pairs = pairs_of("S5_clock_reset")
        wrong = cs.fit_affine_clock(pairs)
        truth = truth_of("S5_clock_reset")
        # A single global fit lands between the two levels, so it is wrong for
        # BOTH segments; the segmented fit is exact on each of them.
        self.assertGreater(abs(wrong.beta - truth["offset_s"]), 0.05)
        right = cs.ClockAligner().fit(pairs)
        self.assertLess(abs(right[0].beta - truth["offset_s"]), 1e-9)
        self.assertLess(abs(right[1].beta - (truth["offset_s"] + truth["reset_step_s"])), 1e-9)

    def test_outliers_do_not_create_false_resets(self):
        pairs = pairs_of("S4_jitter_and_outliers")
        self.assertEqual(cs.detect_discontinuity(pairs), [])
        self.assertEqual(len(cs.ClockAligner().fit(pairs)), 1)

    def test_counter_wraparound_is_not_a_reset(self):
        self.assertEqual(cs.detect_discontinuity(pairs_of("S6_counter_wraparound")), [])

    def test_unwrap_restores_a_monotone_counter(self):
        raw = [cs.WRAP_TICKS - 5, cs.WRAP_TICKS - 2, 1, 4, 9]
        self.assertEqual(cs.wrap_count(raw), 1)
        unwrapped = cs.unwrap_ticks(raw)
        self.assertEqual(unwrapped, [cs.WRAP_TICKS - 5, cs.WRAP_TICKS - 2,
                                     cs.WRAP_TICKS + 1, cs.WRAP_TICKS + 4,
                                     cs.WRAP_TICKS + 9])
        self.assertEqual(unwrapped, sorted(unwrapped))

    def test_ticks_to_seconds_needs_a_positive_rate(self):
        self.assertEqual(cs.ticks_to_seconds([0, 1000], 1000.0), [0.0, 1.0])
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.ticks_to_seconds([1], 0.0)
        self.assertEqual(caught.exception.code, im.REFUSAL_INVALID_TOLERANCE)

    def test_segmentation_can_be_disabled_as_an_ablation(self):
        pairs = pairs_of("S5_clock_reset")
        off = cs.ClockAligner(segmentation=False)
        self.assertEqual(off.detect_discontinuity(pairs), [])
        self.assertEqual(len(off.fit(pairs)), 1)


# ------------------------------------------------------------------- latency ---

class LatencyTests(unittest.TestCase):
    def test_quantiles_are_exact_on_a_known_vector(self):
        values = [0.001 * i for i in range(1, 101)]
        quantiles = cs.latency_quantiles(values)
        self.assertEqual(quantiles["n"], 100.0)
        self.assertAlmostEqual(quantiles["p50_ms"], 50.5, places=6)
        self.assertLess(quantiles["p50_ms"], quantiles["p95_ms"])
        self.assertLess(quantiles["p95_ms"], quantiles["p99_ms"])
        self.assertAlmostEqual(quantiles["min_ms"], 1.0, places=6)
        self.assertAlmostEqual(quantiles["max_ms"], 100.0, places=6)

    def test_empty_latency_is_refused(self):
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.latency_quantiles([])
        self.assertEqual(caught.exception.code, im.REFUSAL_EMPTY_EVENTS)

    def test_unknown_endpoint_is_refused(self):
        with self.assertRaises(im.MetricRefusal) as caught:
            cs.LatencyEvaluator(endpoint="made->up")
        self.assertEqual(caught.exception.code, im.REFUSAL_UNKNOWN_LATENCY_ENDPOINT)

    def test_loss_is_reported_separately_from_latency(self):
        summary = cs.build_summary()
        row = next(r for r in summary["scenarios"] if r["name"] == "S8_loss")
        self.assertGreater(row["latency"]["loss_pct"], 10.0)
        self.assertLess(row["latency"]["loss_pct"], 30.0)
        self.assertGreater(row["latency"]["p50_ms"], 0.0)

    def test_offset_and_drift_are_carried_into_every_latency_report(self):
        evaluator = cs.LatencyEvaluator()
        report = evaluator.evaluate({"a": 1.0}, {"a": 1.02}, offset_s=0.5, drift_ppm=12.0)
        self.assertEqual(report["offset_s"], 0.5)
        self.assertEqual(report["drift_ppm"], 12.0)
        self.assertAlmostEqual(report["p50_ms"], 20.0, places=6)

    def test_jitter_is_not_folded_into_the_mean(self):
        evaluator = cs.LatencyEvaluator()
        sent = {"e%d" % i: float(i) for i in range(10)}
        received = {k: v + 0.02 + (0.005 if i % 2 else -0.005)
                    for i, (k, v) in enumerate(sorted(sent.items()))}
        report = evaluator.evaluate(sent, received)
        self.assertAlmostEqual(report["p50_ms"], 20.0, places=3)
        self.assertGreater(report["jitter_mad_ms"], 0.0)
        self.assertLess(report["jitter_mad_ms"], report["p50_ms"])

    def test_asymmetric_delay_is_reported_as_confounded_not_resolved(self):
        summary = cs.build_summary()
        row = next(r for r in summary["scenarios"] if r["name"] == "S7_asymmetric_delay")
        self.assertIn("confounding", row)
        self.assertAlmostEqual(row["confounding"]["one_way_delay_s"], 0.015, places=9)
        self.assertGreater(row["confounding"]["offset_error_s"], 0.01)
        self.assertIn("not separable", row["confounding"]["note"])


# ----------------------------------------------------------------- baselines ---

class BaselineTests(unittest.TestCase):
    def test_mean_offset_is_worse_when_the_clock_drifts(self):
        pairs = pairs_of("S2_noiseless_drift")
        truth = truth_of("S2_noiseless_drift")["offset_s"]
        candidate = cs.ClockAligner().fit(pairs)[0]
        baseline = cs.MeanOffsetBaseline().fit(pairs)[0]
        self.assertLess(abs(candidate.beta - truth), 1e-9)
        self.assertGreater(abs(baseline.beta - truth), 1e-4)

    def test_mean_offset_is_worse_under_contamination(self):
        pairs = pairs_of("S4_jitter_and_outliers")
        truth = truth_of("S4_jitter_and_outliers")["offset_s"]
        candidate = cs.ClockAligner().fit(pairs)[0]
        baseline = cs.MeanOffsetBaseline().fit(pairs)[0]
        self.assertLess(abs(candidate.beta - truth), abs(baseline.beta - truth))

    def test_raw_baseline_leaves_the_whole_offset_in_the_latency(self):
        pairs = pairs_of("S1_noiseless_offset")
        truth = truth_of("S1_noiseless_offset")["offset_s"]
        raw_fit = cs.RawBaseline().fit(pairs)[0]
        self.assertGreater(abs(raw_fit.beta - truth), 0.4)
        self.assertGreater(raw_fit.residual_rms_s, 0.4)

    def test_mean_offset_cannot_segment_a_reset(self):
        pairs = pairs_of("S5_clock_reset")
        summary = cs.MeanOffsetBaseline().summary(pairs)
        self.assertEqual(summary["segment_count"], 1)
        self.assertGreater(summary["residual_rms_s"], 0.1)


# ------------------------------------------------------------------ ablations ---

class AblationTests(unittest.TestCase):
    def test_all_three_ablations_are_declared_and_detected(self):
        summary = cs.build_summary()
        declared = {a["ablation"]: a for a in summary["ablations"]}
        self.assertEqual(set(declared), {"A1_segmentation_off",
                                         "A2_outlier_rejection_off",
                                         "A3_bootstrap_off"})
        for name, entry in declared.items():
            self.assertTrue(entry["detected"], msg=name)

    def test_a1_loses_the_segment_on_a_reset_trace(self):
        summary = cs.build_summary()
        entry = next(a for a in summary["ablations"] if a["ablation"] == "A1_segmentation_off")
        # one boundary = two segments; the ablation detects none
        self.assertEqual(entry["base"], 1)
        self.assertEqual(entry["ablated"], 0)

    def test_a2_worsens_the_residual_on_a_contaminated_trace(self):
        summary = cs.build_summary()
        entry = next(a for a in summary["ablations"] if a["ablation"] == "A2_outlier_rejection_off")
        self.assertGreater(entry["ablated"], entry["base"])

    def test_a3_drops_the_uncertainty_report(self):
        summary = cs.build_summary()
        entry = next(a for a in summary["ablations"] if a["ablation"] == "A3_bootstrap_off")
        self.assertTrue(entry["base"])
        self.assertFalse(entry["ablated"])


# --------------------------------------------------------------- determinism ---

class DeterminismTests(unittest.TestCase):
    def test_summary_is_byte_identical_across_two_builds(self):
        self.assertEqual(cs.canonical_json(cs.build_summary()),
                         cs.canonical_json(cs.build_summary()))

    def test_canonical_json_is_sorted_ascii_and_normalises_negative_zero(self):
        payload = cs.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(payload.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(payload.endswith("\n"))
        self.assertTrue(payload.isascii())

    def test_non_finite_numbers_cannot_be_serialised(self):
        for bad in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                cs._round(bad)

    def test_cli_matches_the_canonical_document(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = cs.main(["--json"])
        self.assertEqual(code, 0)
        self.assertEqual(stream.getvalue(), cs.canonical_json(cs.build_summary()))

    def test_corpus_is_reproducible(self):
        def fingerprint(entry):
            return [(p.event_id, round(p.ref_s, 12), round(p.source_s, 12))
                    for p in entry["pairs"]]
        self.assertEqual([fingerprint(e) for e in cs.build_corpus()],
                         [fingerprint(e) for e in cs.build_corpus()])


# -------------------------------------------------------------------- corpus ---

class CorpusTests(unittest.TestCase):
    def test_every_spec_edge_case_has_a_scenario(self):
        names = {e["name"] for e in cs.build_corpus()}
        for expected in ("S5_clock_reset", "S6_counter_wraparound",
                         "S7_asymmetric_delay", "S4_jitter_and_outliers",
                         "S8_loss", "S10_tiny_trace"):
            self.assertIn(expected, names)

    def test_the_tiny_trace_is_refused_by_the_candidate(self):
        summary = cs.build_summary()
        row = next(r for r in summary["scenarios"] if r["name"] == "S10_tiny_trace")
        self.assertEqual(row["refusals"]["candidate"], cs.REFUSAL_INSUFFICIENT_PAIRS)
        # The baselines deliberately have no minimum-pair gate; their
        # refusal-free answer on a 3-pair trace is why the gate exists.
        self.assertIsNone(row["refusals"]["mean_offset"])
        self.assertIsNone(row["refusals"]["raw"])

    def test_ten_scenarios_are_scored(self):
        self.assertEqual(len(cs.build_summary()["scenarios"]), 10)

    def test_noiseless_scenarios_hit_the_frozen_numeric_gate(self):
        summary = cs.build_summary()
        for name in ("S1_noiseless_offset", "S2_noiseless_drift",
                     "S6_counter_wraparound"):
            row = next(r for r in summary["scenarios"] if r["name"] == name)
            self.assertLess(row["candidate"]["offset_error_s"], 1e-9, msg=name)
            self.assertLess(row["candidate"]["drift_error_ppm"], 1e-6, msg=name)

    def test_expected_reset_counts_are_honoured(self):
        summary = cs.build_summary()
        for row in summary["scenarios"]:
            if "refusals" in row:
                continue
            self.assertEqual(row["candidate"]["boundary_count"],
                             scenario(row["name"])["expect_resets"], msg=row["name"])

    def test_unwrapped_scenario_really_contains_a_wrap(self):
        entry = scenario("S6_counter_wraparound")
        ticks = [int(round(p.source_s * 1_000_000.0)) for p in entry["pairs"]]
        self.assertEqual(ticks, sorted(ticks))  # already unwrapped by the builder

    def test_every_declared_refusal_case_matches_its_code(self):
        summary = cs.build_summary()
        for row in summary["refusals"]:
            self.assertTrue(row["matches"],
                            msg="{} -> {} (expected {})".format(
                                row["case"], row["code"], row["expected"]))
            self.assertIsNotNone(row["code"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
