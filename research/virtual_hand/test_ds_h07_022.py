"""Tests for the DS-H07-022 causal jitter/lag/error Pareto benchmark.

Run with any of:

    python -m unittest research.virtual_hand.test_ds_h07_022 -v
    python -m unittest discover -s research/virtual_hand -p "test_ds_h07_022.py" -v

The suite is adversarial in five specific ways.

1. **The causality check is proven falsifiable.** It is worthless to assert that
   the four real filters are causal if the verifier would accept anything, so two
   deliberately forward-looking runners must be *detected*, and the comparison is
   asserted to be exact rather than tolerant (a one-ULP perturbation is caught).
2. **The stability guard is a regression, not a comment.** Before the gain bound
   and the small-step guard existed, the acceleration model diverged to 1e30 m on
   a timestamp-noise grid cell. That exact configuration is asserted to be
   refused at construction, and the surviving configuration is asserted finite
   over the worst cell.
3. **The no-relabelling guarantee is checked twice.** Once against the filter's
   own labels and once against the trace: a frame whose input sample was dropped
   may never be reported measured, whatever the filter claims.
4. **The Pareto helper is tested against a hand-computed front**, including ties,
   a dominated point, and a mutation that changes the front.
5. **The frozen dependencies are hash-checked.** This benchmark imports the
   accepted One Euro filter and stability oracle; editing either would invalidate
   the comparison instead of winning it.

Only the standard library is used: fixed seeds, no clock, no network, no numeric
library. Every expected value is asserted, not snapshotted.
"""

import hashlib
import json
import math
import os
import subprocess
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_HERE))
for _candidate in (_HERE, _REPO_ROOT):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import causal_filter_benchmark as cfb  # noqa: E402
import one_euro_filter as oef  # noqa: E402
import tracking_stability as ts  # noqa: E402

#: The commit where DS-H07-021 was submitted and later ACCEPTED: the dependency
#: head this task was baselined on.
BASELINE_COMMIT = "4849338090b6af2437bccb8aeb45a36db9e53eaa"

#: SHA-256 of the accepted modules this benchmark imports read-only. If a change
#: here is not accompanied by a re-baseline, the comparison is compromised.
FROZEN_DEPENDENCY_SHA256 = {
    "one_euro_filter.py":
        "0ba95a31f3c0fe8ec74a0871e3e2ba0661f37a566524dfc14b6e4edb1f025f71",
    "tracking_stability.py":
        "2a18b4c480feb2c862d6fee1410a429cd000735d9c3be3e0129fdaa9d5b0c82b",
    "benchmark_tracking_filters.py":
        "72abca13025a1e326f64bcc55ac0325b741ddcac5151846d48a7be9855a0ea81",
    "reference_kinematics.py":
        "29f39390fb3fa2c815fe5b94e66e3931291f0ea44023bc02bf3ca06334ac4ce5",
}

RESULTS_DIR = os.path.join(_HERE, "results")
RESULTS_PATH = os.path.join(RESULTS_DIR, "DS-H07-022.json")

#: The full grid is rebuilt once per test process; it takes a couple of seconds.
_SUMMARY = None


def full_summary():
    global _SUMMARY
    if _SUMMARY is None:
        _SUMMARY = cfb.build_summary("full")
    return _SUMMARY


def sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def const_vec(value, frames):
    return [(value, value, value)] * frames


# --------------------------------------------------------------- filter maths ---

class FilterMathTests(unittest.TestCase):
    def test_alpha_beta_is_exact_on_constant_velocity_when_seeded_exactly(self):
        """With zero residual the update must be a no-op, not a slow drift."""
        dt = 1.0 / 60.0
        velocity = (0.15, -0.10, 0.05)
        start = (0.05, 0.10, -0.02)
        filt = cfb.AlphaBetaFilter()
        first = filt.process(0.0, start)
        self.assertEqual(first.status, cfb.STATUS_FIRST_SAMPLE)
        # Seed the tracker's own velocity so the model matches the truth.
        filt._v = velocity
        worst = 0.0
        for i in range(1, 120):
            t = i * dt
            truth = tuple(s + v * t for s, v in zip(start, velocity))
            out = filt.process(t, truth)
            self.assertTrue(out.valid)
            worst = max(worst, max(abs(a - b) for a, b in zip(out.value, truth)))
        self.assertLess(worst, 1e-9)

    def test_alpha_beta_gamma_is_exact_on_constant_acceleration_when_seeded(self):
        dt = 1.0 / 60.0
        start = (0.05, 0.10, -0.02)
        velocity = (0.15, -0.10, 0.05)
        accel = (0.30, 0.10, -0.20)
        filt = cfb.AlphaBetaGammaFilter()
        filt.process(0.0, start)
        filt._v = velocity
        filt._a = accel
        worst = 0.0
        for i in range(1, 120):
            t = i * dt
            truth = tuple(s + v * t + 0.5 * a * t * t
                          for s, v, a in zip(start, velocity, accel))
            out = filt.process(t, truth)
            worst = max(worst, max(abs(a - b) for a, b in zip(out.value, truth)))
        self.assertLess(worst, 1e-6)

    def test_gamma_zero_reduces_exactly_to_alpha_beta(self):
        """The ablation must be an exact reduction, or the contrast is noise."""
        cfg = cfb.TraceConfig(frequency_hz=1.5, rate_hz=60, frames=120, seed=3,
                              noise_sigma_m=0.004, dropout_probability=0.05)
        trace = cfb.make_trace(cfg)
        ab = cfb.run_filter(lambda: cfb.AlphaBetaFilter(alpha=0.35, beta=0.08), trace)
        abg = cfb.run_filter(
            lambda: cfb.AlphaBetaGammaFilter(alpha=0.35, beta=0.08, gamma=0.0), trace)
        for left, right in zip(ab, abg):
            self.assertEqual(left.value, right.value)
            self.assertEqual(left.provenance, right.provenance)
            self.assertEqual(left.valid, right.valid)

    def test_beta_zero_is_a_closed_form_first_order_step_response(self):
        """``p_n - x = (1 - alpha)^n (p_0 - x)`` on a constant signal."""
        alpha = 0.25
        target = 0.4
        filt = cfb.AlphaBetaFilter(alpha=alpha, beta=0.0)
        filt.process(0.0, (0.0, 0.0, 0.0))
        filt._v = (0.0, 0.0, 0.0)
        dt = 0.01
        for n in range(1, 40):
            out = filt.process(n * dt, (target, target, target))
            expected = (1.0 - alpha) ** n * (0.0 - target) + target
            self.assertAlmostEqual(out.value[0], expected, places=12)

    def test_gains_are_validated(self):
        for kwargs in ({"alpha": 0.0}, {"alpha": 1.5}, {"beta": -0.1},
                       {"beta": 5.0, "alpha": 0.2}, {"alpha": float("nan")}):
            with self.assertRaises(ValueError):
                cfb.AlphaBetaFilter(**kwargs)
        for kwargs in ({"alpha": 0.0}, {"beta": -0.1}, {"gamma": -0.1},
                       {"max_gap_s": 0.0}, {"min_dt_s": 0.0},
                       {"min_dt_s": 1.0, "max_gap_s": 0.5}):
            with self.assertRaises(ValueError):
                cfb.AlphaBetaGammaFilter(**kwargs)

    def test_acceleration_gain_bound_is_refused_with_a_reason(self):
        """The exact gains that diverged to 1e30 m must be refused, not run."""
        with self.assertRaises(ValueError) as caught:
            cfb.AlphaBetaGammaFilter(alpha=0.5, beta=0.2, gamma=0.05)
        self.assertIn("admission bound", str(caught.exception))
        # Just inside the bound is accepted; just outside is not.
        cfb.AlphaBetaGammaFilter(alpha=0.5, beta=0.2, gamma=0.025)
        with self.assertRaises(ValueError):
            cfb.AlphaBetaGammaFilter(alpha=0.5, beta=0.2, gamma=0.0251)
        # beta == 0 leaves no room for any acceleration gain.
        with self.assertRaises(ValueError):
            cfb.AlphaBetaGammaFilter(alpha=0.5, beta=0.0, gamma=0.001)
        cfb.AlphaBetaGammaFilter(alpha=0.5, beta=0.0, gamma=0.0)

    def test_candidate_defaults_are_stable_on_the_worst_grid_cell(self):
        """Regression for the measured divergence: finite and inside the bound."""
        cfg = cfb.TraceConfig(frequency_hz=3.0, rate_hz=120, frames=360, seed=1,
                              noise_sigma_m=0.004, timestamp_sigma_s=0.003,
                              dropout_probability=0.05)
        trace = cfb.make_trace(cfg)
        frames = cfb.run_filter(cfb.AlphaBetaGammaFilter, trace)
        worst = max((abs(c) for f in frames if f.value for c in f.value), default=0.0)
        self.assertLess(worst, cfb.STABILITY_BOUND_M)
        self.assertTrue(all(f.value is None
                            or all(math.isfinite(c) for c in f.value)
                            for f in frames))

    def test_small_time_step_is_refused_rather_than_amplified(self):
        filt = cfb.AlphaBetaFilter(min_dt_s=0.002)
        filt.process(0.0, (0.0, 0.0, 0.0))
        out = filt.process(0.0005, (0.5, 0.5, 0.5))
        self.assertEqual(out.status, cfb.STATUS_UNRELIABLE_STEP)
        self.assertFalse(out.valid)
        self.assertEqual(out.provenance, cfb.PROV_HELD)
        # The state did not move towards the implausible sample.
        self.assertEqual(out.value, (0.0, 0.0, 0.0))

    def test_timestamp_going_backwards_is_refused(self):
        filt = cfb.AlphaBetaFilter()
        filt.process(1.0, (0.0, 0.0, 0.0))
        out = filt.process(0.9, (1.0, 1.0, 1.0))
        self.assertEqual(out.status, cfb.STATUS_REORDERED_TIMESTAMP)
        self.assertFalse(out.valid)

    def test_duplicate_timestamp_produces_no_new_estimate(self):
        filt = cfb.AlphaBetaFilter()
        filt.process(1.0, (0.0, 0.0, 0.0))
        out = filt.process(1.0, (0.25, 0.25, 0.25))
        self.assertEqual(out.status, cfb.STATUS_DUPLICATE_TIMESTAMP)
        self.assertFalse(out.valid)
        self.assertEqual(out.value, (0.0, 0.0, 0.0))

    def test_long_gap_reseeds_and_reports_reacquired(self):
        filt = cfb.AlphaBetaFilter(max_gap_s=0.5)
        filt.process(0.0, (0.0, 0.0, 0.0))
        out = filt.process(1.0, (0.4, 0.0, 0.0))
        self.assertEqual(out.status, cfb.STATUS_REACQUIRED)
        self.assertTrue(out.valid)
        self.assertEqual(out.value, (0.4, 0.0, 0.0))

    def test_prediction_is_bounded_by_the_prediction_window(self):
        filt = cfb.AlphaBetaGammaFilter(max_prediction_s=0.05)
        filt.process(0.0, (0.0, 0.0, 0.0))
        filt._v = (1.0, 0.0, 0.0)
        # Inside the window: extrapolated.
        inside = filt.process(0.01, None)
        self.assertEqual(inside.provenance, cfb.PROV_PREDICTED)
        self.assertFalse(inside.valid)
        # Past the window: frozen, not extrapolated further.
        outside = filt.process(0.20, None)
        self.assertEqual(outside.provenance, cfb.PROV_HELD)
        self.assertAlmostEqual(outside.value[0], inside.value[0], places=12)

    def test_prediction_can_be_disabled_entirely(self):
        filt = cfb.AlphaBetaGammaFilter(predict_on_loss=False)
        filt.process(0.0, (0.0, 0.0, 0.0))
        filt._v = (1.0, 0.0, 0.0)
        out = filt.process(0.01, None)
        self.assertEqual(out.provenance, cfb.PROV_HELD)
        self.assertEqual(out.value, (0.0, 0.0, 0.0))

    def test_pass_through_holds_and_never_invents_motion(self):
        raw = cfb.RawFilter()
        raw.process(0.0, (0.1, 0.0, 0.0))
        out = raw.process(0.01, None)
        self.assertEqual(out.value, (0.1, 0.0, 0.0))
        self.assertFalse(out.valid)
        self.assertEqual(out.provenance, cfb.PROV_HELD)

    def test_frame_guard_rejects_a_measured_label_on_an_unmeasured_value(self):
        with self.assertRaises(ValueError):
            cfb._frame(0.0, (0.0, 0.0, 0.0), True, cfb.PROV_PREDICTED,
                       cfb.STATUS_PREDICTED)
        with self.assertRaises(ValueError):
            cfb._frame(0.0, (0.0, 0.0, 0.0), False, cfb.PROV_MEASURED,
                       cfb.STATUS_MEASURED)
        with self.assertRaises(ValueError):
            cfb._frame(0.0, (0.0, 0.0, 0.0), True, cfb.PROV_MEASURED, "NOPE")

    def test_non_finite_inputs_are_refused(self):
        filt = cfb.AlphaBetaFilter()
        for bad in ((float("nan"), 0.0, 0.0), (0.0, float("inf"), 0.0)):
            with self.assertRaises(ValueError):
                filt.process(0.0, bad)
        with self.assertRaises(ValueError):
            filt.process(float("nan"), (0.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            filt.process(0.0, (0.0, 0.0))


# ----------------------------------------------------------------- provenance ---

class ProvenanceTests(unittest.TestCase):
    def test_valid_implies_measured_for_every_method_in_every_cell(self):
        for cell in full_summary()["grid"]["cells"]:
            for name, method in cell["methods"].items():
                self.assertEqual(method["provenance_of_valid"], cfb.PROV_MEASURED,
                                 msg="{}/{}".format(name, cell["frequency_hz"]))

    def test_no_frame_with_a_dropped_sample_is_reported_measured(self):
        total = full_summary()["invariants"]["measured_on_dropout_frame_total"]
        self.assertEqual(total, 0)

    def test_nothing_is_ever_relabelled_as_measured(self):
        summary = full_summary()
        self.assertEqual(summary["invariants"]["relabelled_as_measured_total"], 0)
        for name, aggregate in summary["grid"]["aggregates"].items():
            self.assertEqual(aggregate["total_relabelled_as_measured"], 0,
                             msg=name)
            self.assertEqual(aggregate["total_measured_on_dropout_frame"], 0,
                             msg=name)

    def test_the_three_provenances_are_distinct(self):
        self.assertEqual(len(set(cfb.ALL_PROVENANCE)), 3)
        self.assertNotEqual(cfb.PROV_MEASURED, cfb.PROV_PREDICTED)
        self.assertNotEqual(cfb.PROV_PREDICTED, cfb.PROV_HELD)

    def test_a_status_is_never_used_that_is_not_declared(self):
        trace = cfb.make_trace(cfb.TraceConfig(frames=60, dropout_probability=0.2,
                                               dropout_burst=4, duplicate_frames=2,
                                               timestamp_sigma_s=0.004,
                                               impulse_frame=20, impulse_m=0.2))
        for _name, factory in cfb.DEFAULT_FILTERS:
            for frame in cfb.run_filter(factory, trace):
                self.assertIn(frame.status, cfb.ALL_STATUSES)
                self.assertIn(frame.provenance, cfb.ALL_PROVENANCE)

    def test_held_and_predicted_frames_are_never_valid(self):
        trace = cfb.make_trace(cfb.TraceConfig(frames=90, dropout_probability=0.15,
                                               dropout_burst=6))
        for _name, factory in cfb.DEFAULT_FILTERS:
            for frame in cfb.run_filter(factory, trace):
                if frame.provenance in (cfb.PROV_HELD, cfb.PROV_PREDICTED):
                    self.assertFalse(frame.valid)
                if frame.valid:
                    self.assertEqual(frame.provenance, cfb.PROV_MEASURED)


# ---------------------------------------------------------------------- traces ---

class TraceTests(unittest.TestCase):
    def test_identical_configs_produce_identical_traces(self):
        cfg = cfb.TraceConfig(frequency_hz=2.0, rate_hz=90, frames=100, seed=11,
                              timestamp_sigma_s=0.004, dropout_probability=0.1)
        first = cfb.make_trace(cfg)
        # Bypass the cache to prove generation, not caching, is deterministic.
        cfb._TRACE_CACHE.clear()
        second = cfb.make_trace(cfg)
        self.assertEqual(first.timestamps, second.timestamps)
        self.assertEqual(first.samples, second.samples)
        self.assertEqual(first.truth, second.truth)

    def test_cached_trace_is_the_same_object(self):
        cfg = cfb.TraceConfig(frames=40, seed=2)
        self.assertIs(cfb.make_trace(cfg), cfb.make_trace(cfg))

    def test_burst_dropout_flags_are_exact(self):
        cfg = cfb.TraceConfig(frames=100, dropout_burst=7, seed=5)
        trace = cfb.make_trace(cfg)
        self.assertEqual(trace.flags["dropped_frames"], 7)
        start = trace.frames // 2
        self.assertTrue(all(trace.samples[i] is None
                            for i in range(start, start + 7)))
        self.assertIsNotNone(trace.samples[start - 1])
        self.assertIsNotNone(trace.samples[start + 7])

    def test_duplicate_frames_repeat_the_previous_instant(self):
        cfg = cfb.TraceConfig(frames=90, duplicate_frames=3, seed=5)
        trace = cfb.make_trace(cfg)
        self.assertEqual(trace.flags["duplicate_timestamps"], 3)
        self.assertEqual(trace.flags["non_monotonic_timestamps"], 3)

    def test_clock_reset_is_a_backwards_jump(self):
        cfg = cfb.TraceConfig(frames=100, clock_reset_frame=60, clock_reset_s=0.5,
                              seed=5)
        trace = cfb.make_trace(cfg)
        # The jump itself is the only non-monotonic step: after it, times
        # advance normally again, so the filter sees one discontinuity and then
        # a regular stream. Anything else would mean the reset leaked forward.
        self.assertLess(trace.timestamps[60], trace.timestamps[59])
        self.assertEqual(trace.flags["non_monotonic_timestamps"], 1)
        self.assertGreater(trace.timestamps[61], trace.timestamps[60])

    def test_timestamp_noise_can_reorder_frames_and_is_not_sorted(self):
        cfg = cfb.TraceConfig(frames=180, rate_hz=60, timestamp_sigma_s=0.005,
                              seed=5)
        trace = cfb.make_trace(cfg)
        self.assertGreaterEqual(trace.flags["non_monotonic_timestamps"], 1)
        # The trace must reach the filter unsorted, or the reorder path is never
        # exercised and the fault family would be vacuous.
        self.assertNotEqual(trace.timestamps, sorted(trace.timestamps))

    def test_config_validation_refuses_impossible_traces(self):
        for kwargs in ({"frames": 2}, {"rate_hz": 0}, {"frequency_hz": -1.0},
                       {"frequency_hz": float("nan")}, {"dropout_probability": 1.5},
                       {"dropout_burst": -1}, {"duplicate_frames": -1},
                       {"noise_sigma_m": -0.001}):
            with self.assertRaises(ValueError):
                cfb.TraceConfig(**kwargs)

    def test_impulse_only_perturbs_the_named_frame(self):
        base = cfb.TraceConfig(frames=60, seed=9)
        spike = cfb.TraceConfig(frames=60, seed=9, impulse_frame=30, impulse_m=0.5)
        self.assertEqual(cfb.make_trace(base).samples[:30],
                         cfb.make_trace(spike).samples[:30])
        self.assertNotEqual(cfb.make_trace(base).samples[30],
                            cfb.make_trace(spike).samples[30])


# --------------------------------------------------------------------- pareto ---

class ParetoTests(unittest.TestCase):
    @staticmethod
    def record(jitter, lag, error):
        return {"jitter_reduction": jitter, "lag": lag, "error": error}

    OBJECTIVES = (("jitter_reduction", "+"), ("lag", "-"), ("error", "-"))

    def test_hand_computed_front(self):
        records = [
            self.record(0.9, 10.0, 0.05),   # 0: best jitter, worst lag and error
            self.record(0.2, 0.0, 0.01),    # 1: best lag and error
            self.record(0.1, 20.0, 0.06),   # 2: dominated by 0 and by 1
        ]
        self.assertEqual(cfb.pareto_front(records, self.OBJECTIVES), [0, 1])

    def test_a_trade_off_is_not_dominated(self):
        """A point that wins one axis and loses another must survive."""
        records = [self.record(0.9, 10.0, 0.05), self.record(0.5, 5.0, 0.03)]
        self.assertEqual(cfb.pareto_front(records, self.OBJECTIVES), [0, 1])

    def test_a_dominated_point_is_never_admitted(self):
        records = [self.record(0.9, 10.0, 0.05), self.record(0.2, 0.0, 0.01),
                   self.record(0.1, 20.0, 0.06)]
        front = cfb.pareto_front(records, self.OBJECTIVES)
        self.assertNotIn(2, front)

    def test_adding_a_dominated_point_does_not_change_the_front(self):
        records = [self.record(0.9, 10.0, 0.05), self.record(0.2, 0.0, 0.01)]
        before = cfb.pareto_front(records, self.OBJECTIVES)
        after = cfb.pareto_front(records + [self.record(0.1, 20.0, 0.9)],
                                 self.OBJECTIVES)
        self.assertEqual(before, after)

    def test_ties_on_every_objective_both_survive(self):
        records = [self.record(0.5, 1.0, 0.02), self.record(0.5, 1.0, 0.02)]
        self.assertEqual(cfb.pareto_front(records, self.OBJECTIVES), [0, 1])

    def test_a_mutation_that_dominates_everything_empties_the_rest(self):
        records = [self.record(0.9, 10.0, 0.05), self.record(0.2, 0.0, 0.01)]
        self.assertEqual(cfb.pareto_front(records, self.OBJECTIVES), [0, 1])
        records.append(self.record(0.99, 0.0, 0.001))
        self.assertEqual(cfb.pareto_front(records, self.OBJECTIVES), [2])

    def test_sense_direction_matters(self):
        records = [self.record(0.9, 10.0, 0.05), self.record(0.2, 0.0, 0.01)]
        maximising_error = (("jitter_reduction", "+"), ("lag", "-"),
                            ("error", "+"))
        self.assertIn(0, cfb.pareto_front(records, maximising_error))

    def test_objectives_are_validated(self):
        records = [self.record(0.9, 1.0, 0.05)]
        with self.assertRaises(ValueError):
            cfb.pareto_front(records, (("jitter_reduction", "?"),))
        with self.assertRaises(ValueError):
            cfb.pareto_front(records, ())
        with self.assertRaises(ValueError):
            cfb.pareto_front(records, (("missing", "-"),))
        with self.assertRaises(ValueError):
            cfb.pareto_front([], self.OBJECTIVES)
        with self.assertRaises(ValueError):
            cfb.pareto_front([self.record(float("nan"), 1.0, 0.05)],
                             self.OBJECTIVES)

    def test_the_class_exposes_the_specified_interface(self):
        for name in ("run_grid", "pareto_front", "verify_causality"):
            self.assertTrue(callable(getattr(cfb.CausalFilterBenchmark, name, None)),
                            msg=name)

    def test_the_global_front_is_reproducible_and_non_trivial(self):
        first = full_summary()["grid"]["global_pareto"]
        second = cfb.build_summary("full")["grid"]["global_pareto"]
        self.assertEqual(first["front"], second["front"])
        self.assertEqual(first["points"], second["points"])
        self.assertGreaterEqual(len(first["front"]), 2)

    def test_recommendation_respects_the_frozen_gate(self):
        below = [{"jitter_reduction": 0.1, "lag": 0.0, "error": 0.01}]
        self.assertIsNone(cfb.CausalFilterBenchmark._recommend(below))
        at_gate = [{"jitter_reduction": cfb.GATE_MIN_JITTER_REDUCTION, "lag": 3.0,
                    "error": 0.01},
                   {"jitter_reduction": 0.5, "lag": 1.0, "error": 0.02}]
        # Smallest lag that still meets the gate.
        self.assertEqual(cfb.CausalFilterBenchmark._recommend(at_gate)["lag"], 1.0)


# ------------------------------------------------------------------ causality ---

class CausalityTests(unittest.TestCase):
    def hostile_trace(self):
        return cfb.make_trace(cfb.TraceConfig(
            frequency_hz=2.0, rate_hz=60, frames=180, seed=13,
            noise_sigma_m=0.004, timestamp_sigma_s=0.004,
            dropout_probability=0.1, dropout_burst=5, duplicate_frames=2,
            impulse_frame=90, impulse_m=0.5,
            clock_reset_frame=140, clock_reset_s=0.3))

    def test_every_real_filter_passes_on_the_full_and_hostile_grid(self):
        report = full_summary()["causality"]
        self.assertTrue(report["all_methods_causal"])
        for name, method in report["methods"].items():
            self.assertTrue(method["causal"], msg=name)
            self.assertEqual(method["violation_count"], 0, msg=name)
            self.assertGreater(method["checked_prefix_frames"], 0, msg=name)

    def test_every_real_filter_passes_on_a_maximally_hostile_trace(self):
        trace = self.hostile_trace()
        for name, factory in cfb.DEFAULT_FILTERS:
            report = cfb.verify_causality(cfb.make_streaming_runner(factory), trace)
            self.assertTrue(report["causal"], msg=name)
            self.assertEqual(report["violation_count"], 0, msg=name)

    def test_the_verifier_detects_both_lookahead_controls(self):
        """If these passed, a 'causal' verdict for the real filters would be empty."""
        trace = self.hostile_trace()
        for name, runner in cfb.NON_CAUSAL_REFERENCE_RUNNERS:
            report = cfb.verify_causality(runner, trace)
            self.assertFalse(report["causal"], msg=name)
            self.assertGreater(report["violation_count"], 0, msg=name)
            self.assertIsNotNone(report["first_violation"], msg=name)

    def test_the_comparison_is_exact_and_not_tolerant(self):
        """A ~1e-15 future leak must still be caught: no tolerance is applied.

        The leak is only visible when the *next* sample changes, so a systematic
        per-index perturbation would not prove anything -- it would cancel
        between the two runs. This runner genuinely reads one frame ahead.
        """
        trace = cfb.make_trace(cfb.TraceConfig(frames=60, seed=4))

        def tiny_lookahead(timestamps, samples):
            frames = cfb.run_pipeline(cfb.AlphaBetaFilter, timestamps, samples)
            for i in range(len(frames) - 1):
                nxt = samples[i + 1]
                if nxt is None or frames[i].value is None:
                    continue
                value = list(frames[i].value)
                value[0] = value[0] + 1e-15 * nxt[0]
                frames[i] = cfb.FilterFrame(
                    timestamp_s=frames[i].timestamp_s, value=tuple(value),
                    valid=frames[i].valid, provenance=frames[i].provenance,
                    status=frames[i].status)
            return frames

        report = cfb.verify_causality(tiny_lookahead, trace)
        self.assertFalse(report["causal"])
        self.assertTrue(any(v["value_mismatch"] for v in report["violations"]))

    def test_a_label_only_future_leak_is_also_caught(self):
        trace = cfb.make_trace(cfb.TraceConfig(frames=60, seed=4))

        def label_lookahead(timestamps, samples):
            frames = cfb.run_pipeline(cfb.AlphaBetaFilter, timestamps, samples)
            for i in range(len(frames) - 1):
                nxt = samples[i + 1]
                if nxt is None or nxt[0] <= 0.0:
                    continue
                frames[i] = cfb.FilterFrame(
                    timestamp_s=frames[i].timestamp_s, value=frames[i].value,
                    valid=False, provenance=cfb.PROV_HELD,
                    status=cfb.STATUS_HELD)
            return frames

        report = cfb.verify_causality(label_lookahead, trace)
        self.assertFalse(report["causal"])
        self.assertTrue(any(v["label_mismatch"] for v in report["violations"]))

    def test_frame_mismatch_is_exact_at_one_ulp(self):
        base = cfb._frame(0.0, (0.1, 0.2, 0.3), True, cfb.PROV_MEASURED,
                          cfb.STATUS_MEASURED)
        nudged = cfb._frame(0.0, (math.nextafter(0.1, math.inf), 0.2, 0.3), True,
                            cfb.PROV_MEASURED, cfb.STATUS_MEASURED)
        self.assertEqual(cfb._frame_mismatch(base, base), (False, False))
        self.assertEqual(cfb._frame_mismatch(base, nudged), (True, False))
        missing = cfb._frame(0.0, None, False, cfb.PROV_HELD,
                             cfb.STATUS_NO_MEASUREMENT)
        self.assertEqual(cfb._frame_mismatch(base, missing), (True, True))

    def test_a_runner_of_the_wrong_length_is_refused(self):
        trace = cfb.make_trace(cfb.TraceConfig(frames=60, seed=4))
        with self.assertRaises(ValueError):
            cfb.verify_causality(lambda t, s: [], trace)
        with self.assertRaises(TypeError):
            cfb.verify_causality(cfb.make_streaming_runner(cfb.RawFilter), "nope")

    def test_the_reported_limits_are_stated(self):
        report = full_summary()["causality"]
        self.assertIn("not a proof", report["limitation"])
        self.assertTrue(report["negative_controls_detected"])


# ---------------------------------------------------------------------- faults ---

class FaultTests(unittest.TestCase):
    def test_every_fault_family_passes(self):
        families = full_summary()["faults"]
        self.assertEqual(len(families), 5)
        for family in families:
            self.assertTrue(family["passed"], msg=family["family"])

    def test_all_five_named_families_are_present(self):
        names = {row["family"] for row in full_summary()["faults"]}
        self.assertEqual(names, {"F1_TIMESTAMP_NOISE", "F2_DROPOUT",
                                 "F3_CLOCK_RESET", "F4_MOTION_IMPULSE",
                                 "F5_PARAMETER_EXTREME"})

    def test_dropout_never_produces_a_measured_frame(self):
        family = next(f for f in full_summary()["faults"]
                      if f["family"] == "F2_DROPOUT")
        for row in family["rows"]:
            self.assertTrue(row["no_relabelling"], msg=row["gap_frames"])
            for name, method in row["methods"].items():
                self.assertEqual(method["measured_inside_gap"], 0,
                                 msg="{}/{}".format(name, row["gap_frames"]))

    def test_clock_reset_yields_no_non_finite_value(self):
        family = next(f for f in full_summary()["faults"]
                      if f["family"] == "F3_CLOCK_RESET")
        for name, method in family["rows"][0]["methods"].items():
            self.assertEqual(method["non_finite_values"], 0, msg=name)
            self.assertEqual(method["relabelled_as_measured"], 0, msg=name)

    def test_timestamp_noise_is_refused_not_absorbed(self):
        family = next(f for f in full_summary()["faults"]
                      if f["family"] == "F1_TIMESTAMP_NOISE")
        for row in family["rows"]:
            expected = row["trace_flags"]["non_monotonic_timestamps"]
            for name, method in row["methods"].items():
                self.assertEqual(method["refused_frames"], expected,
                                 msg="{}/{}".format(name, row["trace_flags"]))
        # The small-step guard is engaged only by the trackers, whose gains are
        # reciprocal in dt; the One Euro filter has no such gain.
        worst = [row for row in family["rows"]
                 if row["timestamp_sigma_s"] == 0.005][0]
        self.assertGreater(worst["methods"]["ACCEL_MODEL"]
                           ["unreliable_step_refused"], 0)
        self.assertGreater(worst["methods"]["ALPHA_BETA"]
                           ["unreliable_step_refused"], 0)
        self.assertEqual(worst["methods"]["ONE_EURO"]["unreliable_step_refused"], 0)

    def test_parameter_extremes_stay_finite_and_illegal_ones_are_refused(self):
        family = next(f for f in full_summary()["faults"]
                      if f["family"] == "F5_PARAMETER_EXTREME")
        for row in family["rows"]:
            self.assertTrue(row["all_values_finite"], msg=row["case"])
        self.assertGreaterEqual(len(family["refusal_rows"]), 5)
        for row in family["refusal_rows"]:
            self.assertTrue(row["raised"], msg=row["case"])

    def test_impulse_moves_every_method_and_is_reported_honestly(self):
        family = next(f for f in full_summary()["faults"]
                      if f["family"] == "F4_MOTION_IMPULSE")
        for row in family["rows"]:
            for name, method in row["methods"].items():
                self.assertGreater(method["peak_error_after_impulse_m"], 0.0,
                                   msg="{}/{}".format(name, row["impulse_m"]))
                self.assertEqual(method["relabelled_as_measured"], 0, msg=name)

    def test_synthetic_scope_is_not_dressed_up_as_device_evidence(self):
        text = cfb.__doc__
        self.assertIn("Synthetic traces only", text)
        for family in full_summary()["faults"]:
            self.assertIn("purpose", family)


# ------------------------------------------------------------------- ablations ---

class AblationTests(unittest.TestCase):
    def test_three_ablations_with_one_changed_decision_each(self):
        ablations = full_summary()["ablations"]
        self.assertEqual(len(ablations["contrasts"]), 3)
        for contrast in ablations["contrasts"]:
            self.assertIn(contrast["with"], ablations["scores"])
            self.assertIn(contrast["without"], ablations["scores"])
            self.assertIn("jitter_reduction_delta", contrast)
            self.assertIn("error_delta", contrast)

    def test_removing_prediction_costs_jitter_reduction(self):
        """A bounded extrapolation must beat an immediate freeze on a dropout."""
        ablations = full_summary()["ablations"]
        contrast = next(c for c in ablations["contrasts"]
                        if c["with"] == "A1_ACCEL_MODEL"
                        and c["without"] == "A3_PREDICTION_REMOVED")
        self.assertGreater(contrast["jitter_reduction_delta"], 0.0)

    def test_the_acceleration_term_effect_is_measured_not_claimed(self):
        """Whatever it is, it must be reported; this task claims no winner."""
        ablations = full_summary()["ablations"]
        contrast = next(c for c in ablations["contrasts"]
                        if c["without"] == "A2_ACCEL_TERM_REMOVED")
        self.assertLess(abs(contrast["jitter_reduction_delta"]), 0.2)

    def test_the_raw_ablation_has_zero_jitter_reduction_by_definition(self):
        scores = full_summary()["ablations"]["scores"]
        self.assertEqual(scores["A0_RAW"]["mean_jitter_reduction"], 0.0)


# -------------------------------------------------------------------- the grid ---

class GridTests(unittest.TestCase):
    def test_cell_count_matches_the_grid_product(self):
        summary = full_summary()
        grid = summary["grid"]["grid"]
        expected = (len(grid["frequencies_hz"]) * len(grid["rates_hz"])
                    * len(grid["timestamp_sigmas_s"])
                    * len(grid["dropout_probabilities"]) * len(grid["seeds"]))
        self.assertEqual(summary["grid"]["cell_count"], expected)
        self.assertEqual(len(summary["grid"]["cells"]), expected)
        self.assertGreaterEqual(expected, 24)

    def test_every_axis_of_the_specification_is_swept(self):
        grid = full_summary()["grid"]["grid"]
        for key in ("frequencies_hz", "rates_hz", "timestamp_sigmas_s",
                    "dropout_probabilities", "seeds"):
            self.assertGreaterEqual(len(grid[key]), 2, msg=key)

    def test_two_meaningful_baselines_and_a_candidate_are_declared(self):
        summary = full_summary()
        self.assertEqual(summary["baselines"], ["ALPHA_BETA", "ONE_EURO"])
        self.assertNotIn("RAW", summary["baselines"])
        self.assertEqual(summary["candidate_method"], "ACCEL_MODEL")
        for name in summary["baselines"] + [summary["candidate_method"], "RAW"]:
            self.assertIn(name, summary["methods"])

    def test_every_cell_reports_all_methods_and_a_trace(self):
        for cell in full_summary()["grid"]["cells"]:
            self.assertEqual(set(cell["methods"]),
                             {"RAW", "ALPHA_BETA", "ONE_EURO", "ACCEL_MODEL"})
            self.assertEqual(cell["frames"], cell["trace_flags"]["frames"])
            for method in cell["methods"].values():
                self.assertGreaterEqual(method["scored_frames"], 1)
                self.assertTrue(math.isfinite(method["rms_error_vs_truth"]))

    def test_no_method_is_unstable_inside_its_admission_bound(self):
        aggregates = full_summary()["grid"]["aggregates"]
        for name, aggregate in aggregates.items():
            self.assertEqual(aggregate["unstable_cells"], 0, msg=name)
            self.assertLessEqual(aggregate["max_abs_output_m"],
                                 cfb.STABILITY_BOUND_M, msg=name)

    def test_jitter_reduction_of_a_pure_hold_is_measured_not_assumed(self):
        """RAW is the reference, so its reduction is exactly zero everywhere."""
        for cell in full_summary()["grid"]["cells"]:
            self.assertEqual(cell["methods"]["RAW"]["jitter_reduction_vs_raw"], 0.0)

    def test_parameter_sweep_reports_screens_and_a_rule(self):
        sweep = full_summary()["parameter_sweep"]
        self.assertIn("recommendation_rule", sweep)
        self.assertGreater(sweep["one_euro"]["evaluated"], 0)
        self.assertGreater(sweep["accel_model"]["evaluated"], 0)
        # The gain bound really refuses points inside the declared range.
        self.assertGreater(sweep["accel_model"]["refused_at_construction"], 0)
        self.assertTrue(all(p["stable"] for p in sweep["accel_model"]["front"]))
        self.assertTrue(all(p["stable"] for p in sweep["one_euro"]["front"]))
        for label in ("one_euro", "accel_model"):
            for point in sweep[label]["front"]:
                self.assertIn("parameters", point)


# ------------------------------------------------------------------- artifacts ---

class ArtifactTests(unittest.TestCase):
    def test_the_committed_results_match_a_fresh_build_byte_for_byte(self):
        self.assertTrue(os.path.isfile(RESULTS_PATH),
                        "results JSON is missing: {}".format(RESULTS_PATH))
        payload = cfb.canonical_json(full_summary())
        with open(RESULTS_PATH, "r", encoding="utf-8", newline="") as handle:
            on_disk = handle.read()
        self.assertEqual(on_disk, payload)

    def test_two_builds_are_byte_identical(self):
        first = cfb.canonical_json(cfb.build_summary("quick"))
        second = cfb.canonical_json(cfb.build_summary("quick"))
        self.assertEqual(first, second)
        self.assertEqual(hashlib.sha256(first.encode("utf-8")).hexdigest(),
                         hashlib.sha256(second.encode("utf-8")).hexdigest())

    def test_the_canonical_json_has_lf_endings_and_sorted_keys(self):
        payload = cfb.canonical_json({"b": 1, "a": 2})
        self.assertTrue(payload.endswith("\n"))
        self.assertNotIn("\r", payload)
        self.assertLess(payload.index('"a"'), payload.index('"b"'))

    def test_the_frozen_dependencies_are_unmodified(self):
        for name, expected in FROZEN_DEPENDENCY_SHA256.items():
            path = os.path.join(_HERE, name)
            self.assertTrue(os.path.isfile(path), msg=name)
            self.assertEqual(sha256_file(path), expected,
                             msg="{} was modified; a re-baseline is required".format(name))

    def test_the_module_uses_only_the_standard_library(self):
        path = os.path.join(_HERE, "causal_filter_benchmark.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)

    def test_schema_and_version_are_declared(self):
        summary = full_summary()
        self.assertEqual(summary["schema"], cfb.SCHEMA)
        self.assertEqual(summary["version"], cfb.VERSION)
        self.assertEqual(summary["units"], {"length": "m", "time": "s",
                                            "rate": "Hz"})

    def test_the_cli_writes_the_same_document(self):
        # A probe file beside the committed results, removed in a finally block.
        # A TemporaryDirectory is avoided deliberately: under the DSH workspace
        # sandbox its cleanup chmod is denied and the test would fail for a
        # reason that has nothing to do with the CLI.
        out = os.path.join(RESULTS_DIR, "_cli_probe.json")
        try:
            result = subprocess.run(
                [sys.executable, "-m", "research.virtual_hand.causal_filter_benchmark",
                 "--profile", "quick", "--output", out],
                cwd=_REPO_ROOT, capture_output=True)
            self.assertEqual(result.returncode, 0, msg=result.stderr.decode(
                "utf-8", "replace")[-800:])
            with open(out, "r", encoding="utf-8") as handle:
                written = handle.read()
        finally:
            if os.path.exists(out):
                os.remove(out)
        self.assertEqual(written, cfb.canonical_json(cfb.build_summary("quick")))

    def test_the_reproduce_command_named_by_the_specification_exists(self):
        self.assertTrue(os.path.isfile(os.path.abspath(__file__)))
        self.assertEqual(os.path.basename(__file__), "test_ds_h07_022.py")
        self.assertEqual(os.path.basename(os.path.dirname(os.path.abspath(__file__))),
                         "virtual_hand")

    def test_the_accepted_oracle_is_imported_read_only_not_reimplemented(self):
        """The benchmark must score the accepted oracle, not a private copy."""
        source = open(os.path.join(_HERE, "causal_filter_benchmark.py"),
                      encoding="utf-8").read()
        self.assertIn("import tracking_stability as ts", source)
        self.assertIn("import one_euro_filter as oef", source)
        self.assertIn("benchmark_tracking_filters import", source)
        # The metrics really are the accepted module's functions.
        self.assertIs(ts.rms_jitter, cfb.ts.rms_jitter)
        self.assertIs(ts.rms_error, cfb.ts.rms_error)

    def test_the_dependency_head_is_recorded(self):
        self.assertEqual(len(BASELINE_COMMIT), 40)
        self.assertTrue(all(c in "0123456789abcdef" for c in BASELINE_COMMIT))

    def test_rounding_is_stable_and_zero_is_canonical(self):
        self.assertEqual(cfb._round(-0.0), 0.0)
        self.assertEqual(cfb._round(1.0 / 3.0), round(1.0 / 3.0, 12))
        with self.assertRaises(ValueError):
            cfb._round(float("nan"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
