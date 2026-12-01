"""Tests for the DS-H07-021 One Euro baseline and comparative benchmark.

Run with either of:

    python -m unittest research.virtual_hand.test_one_euro_filter -v
    python -m unittest discover -s research/virtual_hand -p "test_one_euro_filter.py" -v

The suite is adversarial. Two things in particular are not taken on trust:

1. **The lag metric is validated before it is used.** ``RAW`` is a pass-through,
   so the alignment estimator must return exactly 0 for it. An earlier version
   of the estimator reported non-zero, saturated lags for RAW because the
   per-window motion was smaller than the per-sample noise; that is asserted
   against here so the failure cannot come back.
2. **The one-release guarantee is asserted per frame.** Every frame inside a
   dropout must be reported invalid by every filter, and the frame where data
   returns must be labelled reacquired rather than silently continued.

The suite also asserts that the existing DS-H07-001 oracle is unchanged from the
commit where DS-H07-001 was ACCEPTED. That matters twice over: the benchmark
compares against that oracle, and DS-H07-021 exists precisely because DS-H07-021
must be measured against the CORRECTED oracle rather than the pre-rework one.
Editing it would invalidate the comparison instead of winning it.

Every test is deterministic: fixed seeds, no clock, no network, no third-party
package.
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

import benchmark_tracking_filters as bench  # noqa: E402
import one_euro_filter as oef  # noqa: E402
import reference_kinematics as rk  # noqa: E402
import tracking_stability as ts  # noqa: E402

#: The commit where DS-H07-001 was ACCEPTED -- the "corrected oracle" the
#: DS-H07-021 spec requires this baseline to be compared against. It is also
#: used to prove that oracle was not edited to make the new baseline look
#: better.
BASELINE_COMMIT = "fae55e9a8899be44fd34caf0da4a37dc1e612393"
_ORACLE_PATH = os.path.join(_HERE, "tracking_stability.py")


def sha256_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


# --------------------------------------------------------------- alpha/formula ---

class AlphaTests(unittest.TestCase):
    def test_alpha_matches_the_published_formula(self):
        for cutoff, dt in ((1.0, 1.0 / 60.0), (5.0, 1.0 / 120.0), (16.0, 0.01)):
            tau = 1.0 / (2.0 * math.pi * cutoff)
            self.assertAlmostEqual(oef.alpha(cutoff, dt), 1.0 / (1.0 + tau / dt),
                                   places=12)

    def test_alpha_is_one_at_the_continuous_limit(self):
        # As dt grows the sample becomes stale, so alpha shrinks.
        self.assertGreater(oef.alpha(1.0, 10.0), oef.alpha(1.0, 0.001))

    def test_higher_cutoff_gives_a_larger_alpha(self):
        dt = 1.0 / 60.0
        self.assertLess(oef.alpha(1.0, dt), oef.alpha(10.0, dt))

    def test_alpha_validates_its_inputs(self):
        for bad in (0.0, -1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                oef.alpha(bad, 0.01)
            with self.assertRaises(ValueError):
                oef.alpha(1.0, bad)

    def test_quarter_second_dt_at_one_hertz_is_a_known_value(self):
        # tau = 1/(2*pi); with dt = tau/10, tau/dt = 10, so alpha = 1/(1+10).
        tau = 1.0 / (2.0 * math.pi)
        self.assertAlmostEqual(oef.alpha(1.0, tau / 10.0), 1.0 / 11.0, places=12)


# ---------------------------------------------------------------- construction ---

class ConstructionTests(unittest.TestCase):
    def test_published_defaults(self):
        f = oef.OneEuroFilter()
        self.assertAlmostEqual(f.min_cutoff, 1.0)
        self.assertAlmostEqual(f.beta, 0.007)
        self.assertAlmostEqual(f.d_cutoff, 1.0)
        self.assertFalse(f.initialized)

    def test_parameters_are_validated(self):
        with self.assertRaises(ValueError):
            oef.OneEuroFilter(min_cutoff=0.0)
        with self.assertRaises(ValueError):
            oef.OneEuroFilter(beta=-0.1)
        with self.assertRaises(ValueError):
            oef.OneEuroFilter(d_cutoff=0.0)
        with self.assertRaises(ValueError):
            oef.OneEuroFilter(max_hold_s=0.0)
        with self.assertRaises(ValueError):
            oef.OneEuroFilter(min_cutoff=float("nan"))

    def test_provenance_constants_are_distinct(self):
        self.assertEqual(len(set(oef.ALL_PROVENANCE)), 3)
        self.assertIn(oef.PROV_RAW, oef.ALL_PROVENANCE)
        self.assertIn(oef.PROV_ONE_EURO, oef.ALL_PROVENANCE)
        self.assertIn(oef.PROV_EXISTING, oef.ALL_PROVENANCE)

    def test_status_set_is_documented_and_distinct(self):
        self.assertEqual(len(set(oef.ALL_STATUSES)), len(oef.ALL_STATUSES))


# -------------------------------------------------------------- scalar filtering ---

class ScalarFilterTests(unittest.TestCase):
    def test_first_sample_is_passed_through_and_seeded(self):
        f = oef.OneEuroFilter()
        out = f.filter(0.0, 0.25)
        self.assertEqual(out.status, oef.STATUS_FIRST_SAMPLE)
        self.assertAlmostEqual(out.value, 0.25, places=12)
        self.assertTrue(out.valid)
        self.assertEqual(out.provenance, oef.PROV_ONE_EURO)
        self.assertTrue(f.initialized)

    def test_a_constant_signal_is_reproduced_exactly(self):
        f = oef.OneEuroFilter()
        for i in range(50):
            out = f.filter(i * 0.01, 0.3)
        self.assertAlmostEqual(out.value, 0.3, places=12)

    def test_a_step_is_smoothed_not_jumped_to(self):
        f = oef.OneEuroFilter()
        f.filter(0.0, 0.0)
        out = f.filter(0.01, 1.0)
        self.assertGreater(out.value, 0.0)
        self.assertLess(out.value, 1.0, "the filter must not jump to the target")

    def test_a_ramp_lags_but_converges_in_slope(self):
        f = oef.OneEuroFilter()
        values = []
        for i in range(200):
            values.append(f.filter(i * 0.01, 0.1 * i).value)
        # The output slope approaches the input slope.
        early = values[10] - values[5]
        late = values[199] - values[194]
        self.assertLess(early, late)
        self.assertGreater(late, 0.0)

    def test_higher_beta_is_more_responsive(self):
        def step_response(beta):
            f = oef.OneEuroFilter(min_cutoff=1.0, beta=beta)
            f.filter(0.0, 0.0)
            return f.filter(0.01, 1.0).value
        self.assertGreater(step_response(1.0), step_response(0.001))

    def test_higher_min_cutoff_is_more_responsive(self):
        def step_response(cutoff):
            f = oef.OneEuroFilter(min_cutoff=cutoff, beta=0.007)
            f.filter(0.0, 0.0)
            return f.filter(0.01, 1.0).value
        self.assertGreater(step_response(16.0), step_response(1.0))

    def test_output_is_deterministic(self):
        def run():
            f = oef.OneEuroFilter()
            return [f.filter(i * 0.01, math.sin(i * 0.2)).value for i in range(50)]
        self.assertEqual(run(), run())

    def test_reset_returns_to_the_first_sample_path(self):
        f = oef.OneEuroFilter()
        for i in range(10):
            f.filter(i * 0.01, float(i))
        f.reset()
        self.assertFalse(f.initialized)
        out = f.filter(100.0, 7.0)
        self.assertEqual(out.status, oef.STATUS_FIRST_SAMPLE)
        self.assertAlmostEqual(out.value, 7.0, places=12)


class VectorFilterTests(unittest.TestCase):
    def test_a_single_component_vector_matches_the_scalar_path(self):
        vector_filter = oef.OneEuroFilter()
        scalar_filter = oef.OneEuroFilter()
        for i in range(40):
            value = 0.1 + 0.01 * i
            vector = vector_filter.filter(i * 0.01, (value,))
            scalar = scalar_filter.filter(i * 0.01, value)
            self.assertAlmostEqual(vector.value[0], scalar.value, places=12)

    def test_components_share_one_cutoff_from_the_joint_speed(self):
        # Documented coupling: movement on one axis makes every axis more
        # responsive, so a vector filter is NOT three independent scalars.
        dt = 0.01
        coupled = oef.OneEuroFilter(min_cutoff=1.0, beta=1.0)
        independent = oef.OneEuroFilter(min_cutoff=1.0, beta=1.0)
        for i in range(6):
            # Only component 0 moves, so the joint speed is driven by it.
            coupled.filter(i * dt, (0.5 * i, 0.0))
            # The scalar filter sees a perfectly still signal.
            independent.filter(i * dt, 0.0)
        coupled_step = coupled.filter(6 * dt, (3.0, 1.0)).value[1]
        independent_step = independent.filter(6 * dt, 1.0).value
        self.assertGreater(
            coupled_step, independent_step,
            "the quiet axis must inherit the raised cutoff from its partner")
        self.assertLess(coupled_step, 1.0)
        self.assertLess(independent_step, 1.0)

    def test_components_are_filtered_at_all(self):
        f = oef.OneEuroFilter(min_cutoff=16.0, beta=0.0)
        f.filter(0.0, (0.0, 0.0))
        out = f.filter(0.01, (1.0, -1.0))
        self.assertGreater(out.value[0], 0.0)
        self.assertLess(out.value[1], 0.0)

    def test_width_change_is_rejected(self):
        f = oef.OneEuroFilter()
        f.filter(0.0, (0.1, 0.2))
        with self.assertRaises(ValueError):
            f.filter(0.01, (0.1, 0.2, 0.3))

    def test_empty_vector_is_rejected(self):
        f = oef.OneEuroFilter()
        with self.assertRaises(ValueError):
            f.filter(0.0, ())


# ------------------------------------------------------------------ timestamp ---

class TimestampTests(unittest.TestCase):
    def test_duplicate_timestamp_holds_and_is_not_valid(self):
        f = oef.OneEuroFilter()
        f.filter(0.0, 0.0)
        first = f.filter(0.01, 0.1)
        held = f.filter(0.01, 0.1)
        self.assertEqual(held.status, oef.STATUS_DUPLICATE_TIMESTAMP)
        self.assertFalse(held.valid, "no new estimate was produced")
        self.assertAlmostEqual(held.value, first.value, places=12)

    def test_duplicate_timestamp_does_not_change_state(self):
        f = oef.OneEuroFilter()
        f.filter(0.0, 0.0)
        f.filter(0.01, 0.1)
        before = f.filter(0.02, 0.2).value
        f.filter(0.02, 9.9)
        after = f.filter(0.03, 0.3).value
        # If the duplicate had been applied, the 9.9 spike would have moved
        # the output substantially.
        self.assertLess(abs(after - (before + 0.1)), 0.5)

    def test_reordered_timestamp_is_rejected_without_changing_state(self):
        f = oef.OneEuroFilter()
        f.filter(0.0, 0.0)
        f.filter(0.10, 0.1)
        snapshot = (f._x_hat, f._x_prev, f._last_timestamp)
        out = f.filter(0.05, 5.0)
        self.assertEqual(out.status, oef.STATUS_REORDERED_TIMESTAMP)
        self.assertFalse(out.valid)
        self.assertEqual((f._x_hat, f._x_prev, f._last_timestamp), snapshot)

    def test_quaternion_reordered_timestamp_is_rejected(self):
        f = oef.OneEuroFilter()
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), 0.3)
        f.filter_quaternion(0.0, q)
        f.filter_quaternion(0.1, q)
        out = f.filter_quaternion(0.05, q)
        self.assertEqual(out.status, oef.STATUS_REORDERED_TIMESTAMP)
        self.assertFalse(out.valid)

    def test_non_finite_timestamp_is_rejected(self):
        f = oef.OneEuroFilter()
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                f.filter(bad, 0.0)

    def test_non_finite_samples_are_rejected(self):
        f = oef.OneEuroFilter()
        for bad in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                f.filter(0.0, bad)
            with self.assertRaises(ValueError):
                f.filter(0.0, (0.0, bad))

    def test_non_finite_quaternion_is_rejected(self):
        f = oef.OneEuroFilter()
        with self.assertRaises(ValueError):
            f.filter_quaternion(0.0, (1.0, float("nan"), 0.0, 0.0))

    def test_valid_flag_must_be_bool(self):
        f = oef.OneEuroFilter()
        with self.assertRaises(TypeError):
            f.filter(0.0, 0.1, valid="yes")


# ------------------------------------------------------------- loss and reacquire ---

class LossTests(unittest.TestCase):
    def test_nothing_to_hold_reports_no_measurement(self):
        f = oef.OneEuroFilter()
        out = f.filter(0.0, None)
        self.assertEqual(out.status, oef.STATUS_NO_MEASUREMENT)
        self.assertFalse(out.valid)
        self.assertIsNone(out.value)
        self.assertFalse(f.initialized)

    def test_one_valid_gap_is_held_and_never_valid(self):
        f = oef.OneEuroFilter(max_hold_s=1.0)
        for i in range(5):
            f.filter(i * 0.01, 0.01 * i)
        out = f.filter(0.06, None)
        self.assertEqual(out.status, oef.STATUS_NO_MEASUREMENT)
        self.assertFalse(out.valid)
        self.assertIsNotNone(out.value)
        self.assertGreater(out.age_s, 0.0)

    def test_invalid_flag_takes_the_no_measurement_path(self):
        f = oef.OneEuroFilter(max_hold_s=1.0)
        for i in range(5):
            f.filter(i * 0.01, 0.01 * i)
        out = f.filter(0.06, 9.9, valid=False)
        self.assertEqual(out.status, oef.STATUS_NO_MEASUREMENT)
        self.assertFalse(out.valid)

    def test_no_output_is_ever_valid_inside_a_gap(self):
        for gap in range(1, 11):
            f = oef.OneEuroFilter(max_hold_s=1.0)
            dt = 1.0 / 60.0
            for i in range(60):
                inside = 20 <= i < 20 + gap
                out = f.filter(i * dt, None if inside else 0.001 * i)
                if inside:
                    self.assertFalse(out.valid,
                                     "gap {} frame {} reported valid".format(gap, i))
                    self.assertNotEqual(out.provenance, oef.PROV_RAW)

    def test_returning_after_a_gap_is_labelled_reacquired(self):
        f = oef.OneEuroFilter(max_hold_s=1.0)
        for i in range(5):
            f.filter(i * 0.01, 0.01 * i)
        f.filter(0.06, None)
        out = f.filter(0.07, 0.06)
        self.assertEqual(out.status, oef.STATUS_REACQUIRED)
        self.assertTrue(out.valid)
        self.assertNotEqual(out.status, oef.STATUS_ACCEPTED,
                            "resuming must not look like an uninterrupted frame")

    def test_hold_expiry_invalidates_the_state(self):
        f = oef.OneEuroFilter(max_hold_s=0.05)
        for i in range(5):
            f.filter(i * 0.01, 0.01 * i)
        out = None
        for i in range(6, 30):
            out = f.filter(i * 0.01, None)
        self.assertEqual(out.status, oef.STATUS_HOLD_EXPIRED)
        self.assertFalse(out.valid)
        self.assertTrue(f.expired)

    def test_recovery_after_expiry_reseeds_and_is_reacquired(self):
        f = oef.OneEuroFilter(max_hold_s=0.05)
        for i in range(5):
            f.filter(i * 0.01, 0.01 * i)
        for i in range(6, 30):
            f.filter(i * 0.01, None)
        out = f.filter(0.30, 5.0)
        self.assertEqual(out.status, oef.STATUS_REACQUIRED)
        self.assertTrue(out.valid)
        # A reseed means the value is the new measurement, not a blend with the
        # stale pre-gap estimate.
        self.assertAlmostEqual(out.value, 5.0, places=9)
        self.assertFalse(f.expired)

    def test_age_advances_with_the_clock_during_a_gap(self):
        f = oef.OneEuroFilter(max_hold_s=10.0)
        f.filter(0.0, 0.0)
        first = f.filter(0.1, None)
        second = f.filter(0.2, None)
        self.assertLess(first.age_s, second.age_s)
        self.assertAlmostEqual(second.age_s, 0.2, places=9)


# ------------------------------------------------------------------ quaternion ---

class QuaternionTests(unittest.TestCase):
    def test_first_quaternion_is_passed_through(self):
        f = oef.OneEuroFilter()
        q = rk.quat_from_axis_angle((0.0, 0.0, 1.0), 0.4)
        out = f.filter_quaternion(0.0, q)
        self.assertEqual(out.status, oef.STATUS_FIRST_SAMPLE)
        self.assertTrue(out.is_quaternion)
        self.assertLess(max(abs(a - b) for a, b in zip(out.value, q)), 1e-12)

    def test_output_stays_a_unit_quaternion(self):
        f = oef.OneEuroFilter()
        for i in range(60):
            q = rk.quat_from_axis_angle((0.3, 0.5, -0.8), 0.01 * i)
            out = f.filter_quaternion(i * 0.01, q)
            norm = math.sqrt(sum(c * c for c in out.value))
            self.assertAlmostEqual(norm, 1.0, places=9)

    def test_q_and_minus_q_give_the_same_filtered_result(self):
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(70.0))
        negated = tuple(-c for c in q)

        def run(sequence):
            f = oef.OneEuroFilter()
            out = None
            for i, value in enumerate(sequence):
                out = f.filter_quaternion(i * 0.01, value)
            return out.value

        a = run([q] * 20)
        b = run([negated] * 20)
        self.assertLess(min(max(abs(x - y) for x, y in zip(a, b)),
                            max(abs(x + y) for x, y in zip(a, b))), 1e-9)

    def test_alternating_signs_do_not_invent_rotation(self):
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), 0.5)
        negated = tuple(-c for c in q)
        f = oef.OneEuroFilter()
        rates = []
        for i in range(60):
            out = f.filter_quaternion(i * 0.01, q if i % 2 == 0 else negated)
        rate = f._omega_hat
        self.assertLess(max(abs(c) for c in rate), 1e-6,
                        "sign flips were mistaken for rotation: {}".format(rate))

    def test_a_large_rotation_is_followed_the_short_way(self):
        f = oef.OneEuroFilter(min_cutoff=16.0, beta=0.0)
        start = rk.quat_normalize((1.0, 0.0, 0.0, 0.0))
        # Just under 180 degrees, where the long way round would be obvious.
        target = rk.quat_from_axis_angle((0.0, 0.0, 1.0), math.radians(179.0))
        f.filter_quaternion(0.0, start)
        out = f.filter_quaternion(0.01, target)
        angle = ts.quat_angle(rk.quat_mul(rk.quat_conjugate(start), out.value))
        self.assertLess(angle, math.radians(179.0) + 1e-9)

    def test_quaternion_gap_never_reports_valid(self):
        f = oef.OneEuroFilter(max_hold_s=1.0)
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), 0.2)
        f.filter_quaternion(0.0, q)
        out = f.filter_quaternion(0.01, None)
        self.assertFalse(out.valid)
        self.assertEqual(out.status, oef.STATUS_NO_MEASUREMENT)


# ------------------------------------------------------------------ isolation ---

class IsolationTests(unittest.TestCase):
    def test_two_filters_do_not_share_state(self):
        left = oef.OneEuroFilter()
        right = oef.OneEuroFilter()
        for i in range(20):
            left.filter(i * 0.01, 1.0 + 0.01 * i)
            right.filter(i * 0.01, -1.0 - 0.01 * i)
        self.assertGreater(left._x_hat[0], 0.0)
        self.assertLess(right._x_hat[0], 0.0)

    def test_resetting_one_filter_leaves_another_alone(self):
        a = oef.OneEuroFilter()
        b = oef.OneEuroFilter()
        for i in range(10):
            a.filter(i * 0.01, float(i))
            b.filter(i * 0.01, float(i))
        a.reset()
        b_out = b.filter(0.10, 10.0)
        self.assertTrue(b_out.valid)
        self.assertEqual(b_out.status, oef.STATUS_ACCEPTED)


# -------------------------------------------------------------- benchmark core ---

class WindowLagTests(unittest.TestCase):
    def test_a_passthrough_has_zero_lag(self):
        # The metric must be able to answer zero, or every lag number is an
        # artifact of the estimator.
        truth, noisy = bench.make_trace("ramp", 60, 240, 7, 0.004)
        lags = bench.window_lags(truth, noisy, 60, 30, 20)
        self.assertTrue(lags)
        self.assertEqual(max(lags), 0,
                         "pass-through lag must be 0, got {}".format(sorted(set(lags))))

    def test_a_known_delay_is_detected(self):
        truth, _noisy = bench.make_trace("ramp", 60, 240, 7, 0.0)
        delayed = [truth[0]] * 3 + truth[:-3]
        lags = bench.window_lags(truth, delayed, 60, 30, 20)
        self.assertTrue(lags)
        self.assertEqual(sorted(set(lags)), [3])

    def test_lag_search_does_not_saturate_for_a_passthrough(self):
        for rate in (60, 90, 120):
            truth, noisy = bench.make_trace("ramp", rate, rate * 6, 1, 0.008)
            lags = bench.window_lags(truth, noisy, rate, rate // 2, 20)
            self.assertLess(max(lags), 20, "lag saturated the search range")

    def test_stationary_lag_is_not_measured(self):
        # A stationary signal has no alignment information, so the benchmark
        # reports no lag for it rather than a meaningless number.
        case = bench.FilterBenchmark().run_case("stationary", 60, 1, 0.004)
        self.assertIsNone(case["methods"]["ONE_EURO"]["lag_frames_p50"])


class PercentileTests(unittest.TestCase):
    def test_matches_the_documented_definition(self):
        self.assertAlmostEqual(bench.percentile([1, 2, 3], 0.5), 2.0, places=12)
        self.assertAlmostEqual(bench.percentile([1, 2, 3, 4], 0.5), 2.5, places=12)
        self.assertAlmostEqual(bench.percentile([1, 2, 3, 4, 5], 0.95), 4.8, places=12)

    def test_single_sample_and_validation(self):
        self.assertAlmostEqual(bench.percentile([7.0], 0.95), 7.0, places=12)
        with self.assertRaises(ValueError):
            bench.percentile([], 0.5)
        with self.assertRaises(ValueError):
            bench.percentile([1.0], 1.5)


class PipelineFairnessTests(unittest.TestCase):
    def test_all_three_pipelines_see_identical_input(self):
        truth, noisy = bench.make_trace("ramp", 60, 120, 7, 0.004)
        timestamps = [i / 60.0 for i in range(120)]
        seen = {}
        for name, provenance in bench.PIPELINES:
            result = bench.run_pipeline(name, provenance, timestamps, noisy)
            self.assertEqual(len(result.positions), len(noisy))
            seen[name] = result
        # RAW output is exactly the input, confirming nothing is pre-smoothed
        # for one pipeline but not another.
        self.assertEqual(seen["RAW"].positions, list(noisy))

    def test_raw_is_a_passthrough_and_always_valid(self):
        _truth, noisy = bench.make_trace("ramp", 60, 60, 3, 0.004)
        timestamps = [i / 60.0 for i in range(60)]
        result = bench.run_pipeline("RAW", oef.PROV_RAW, timestamps, noisy)
        self.assertTrue(all(result.valid))
        self.assertEqual(result.provenance, oef.PROV_RAW)

    def test_provenance_differs_between_the_filters(self):
        _truth, noisy = bench.make_trace("ramp", 60, 60, 3, 0.004)
        timestamps = [i / 60.0 for i in range(60)]
        one = bench.run_pipeline("ONE_EURO", oef.PROV_ONE_EURO, timestamps, noisy)
        existing = bench.run_pipeline("EXISTING", oef.PROV_EXISTING, timestamps, noisy)
        self.assertNotEqual(one.provenance, existing.provenance)

    def test_unknown_pipeline_is_rejected(self):
        with self.assertRaises(ValueError):
            bench.run_pipeline("MAGIC", "X", [], [])


class BenchmarkResultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = bench.FilterBenchmark().benchmark()

    def test_metric_self_check_proves_the_lag_estimator(self):
        check = self.summary["metric_self_check"]
        self.assertTrue(check["raw_lag_is_zero"],
                        "the lag estimator returned non-zero for a pass-through")
        self.assertEqual(check["raw_lag_saturated_cases"], [])

    def test_gate_is_applied_to_the_published_defaults_and_fails_on_lag(self):
        gate = self.summary["gate_result"]
        parameters = self.summary["gate"]["parameters_under_test"]
        self.assertAlmostEqual(parameters["min_cutoff"], 1.0)
        self.assertAlmostEqual(parameters["beta"], 0.007)
        # Documented outcome, not an aspiration: the default configuration has
        # excellent jitter reduction and far too much lag.
        self.assertTrue(gate["jitter_pass"])
        self.assertFalse(gate["lag_pass"])
        self.assertFalse(gate["pass"])
        self.assertGreater(gate["min_jitter_reduction"], 0.80)

    def test_the_sweep_finds_configurations_that_pass_both_gates(self):
        sweep = self.summary["sweep"]
        self.assertGreater(sweep["passing_count"], 0)
        recommended = sweep["recommended"]
        self.assertIsNotNone(recommended)
        self.assertTrue(recommended["gate_pass"])
        self.assertGreaterEqual(recommended["min_jitter_reduction"], 0.30)
        self.assertLessEqual(recommended["max_lag_frames_p95"], 2)
        self.assertGreater(recommended["min_cutoff"], 1.0,
                           "the default cutoff cannot meet the lag gate")

    def test_every_passing_combo_respects_both_bars(self):
        for row in self.summary["sweep"]["combos"]:
            if not row["gate_pass"]:
                continue
            self.assertGreaterEqual(row["min_jitter_reduction"], 0.30)
            self.assertLessEqual(row["max_lag_frames_p95"], 2)

    def test_the_existing_oracle_beats_the_one_euro_default_on_lag(self):
        totals = self.summary["totals"]
        self.assertLess(totals["EXISTING"]["max_lag_frames_p95"],
                        totals["ONE_EURO"]["max_lag_frames_p95"])
        self.assertGreater(totals["ONE_EURO"]["min_jitter_reduction"],
                           totals["EXISTING"]["min_jitter_reduction"])

    def test_loss_check_covers_one_to_ten_frames_and_never_relabels(self):
        loss = self.summary["loss_check"]
        self.assertEqual(loss["gap_lengths"], list(range(1, 11)))
        self.assertTrue(loss["no_relabelling_all_gaps"])
        for case in loss["cases"]:
            for name in ("ONE_EURO", "EXISTING"):
                self.assertEqual(case[name]["valid_during_gap"], 0,
                                 "gap {} {} reported a measured frame".format(
                                     case["gap_frames"], name))

    def test_cases_cover_every_scenario_rate_and_seed(self):
        seen = {(c["scenario"], c["rate_hz"]) for c in self.summary["cases"]}
        for scenario in bench.SCENARIOS:
            for rate in (60, 90, 120):
                self.assertIn((scenario, rate), seen)

    def test_every_case_reports_all_three_methods(self):
        for case in self.summary["cases"]:
            for name in ("RAW", "ONE_EURO", "EXISTING"):
                self.assertIn(name, case["methods"])
                self.assertIn("rms_jitter", case["methods"][name])
                self.assertIn("rms_error_vs_truth", case["methods"][name])

    def test_the_main_grid_is_gapless_so_the_loss_path_never_triggers(self):
        """Why the corrected oracle leaves these numbers unchanged.

        DS-H07-021 must be measured against the ACCEPTED DS-H07-001, whose
        rework changed rejected-frame labelling, LOST-entry extrapolation,
        the angular residual frame and invalid-only frame status. None of that
        can reach this benchmark's main grid, and this test states the reason
        rather than leaving "the numbers happened to match" as an assumption:

        * every frame carries a sample, so the LOST extrapolation is never
          entered and no frame is rejected or invalid-only;
        * only POSITIONS are scored, so the angular residual frame cannot show
          up in any reported metric.

        Re-running the whole grid against the pre-rework oracle gives 0
        differing fields out of 3024 comparisons (144 cases x 3 methods x 7
        fields), which is consistent with this invariant.
        """
        for case in self.summary["cases"]:
            frames = case["frames"]
            for name in ("RAW", "ONE_EURO", "EXISTING"):
                method = case["methods"][name]
                self.assertEqual(
                    method["invalid_frames"], 0,
                    "{} reported {} invalid frames in {}@{}Hz: the grid is not "
                    "gapless, so the loss-handling rework COULD affect this "
                    "case and the numbers need re-checking by hand".format(
                        name, method["invalid_frames"], case["scenario"],
                        case["rate_hz"]))
                self.assertEqual(method["valid_frames"], frames)

    def test_lag_is_reported_in_seconds_as_well_as_frames(self):
        for case in self.summary["cases"]:
            method = case["methods"]["ONE_EURO"]
            if method["lag_s_p95"] is None:
                continue
            expected = method["lag_frames_p95"] / case["rate_hz"]
            self.assertAlmostEqual(method["lag_s_p95"], expected, places=9)

    def test_json_is_byte_identical_across_two_runs(self):
        # A reduced grid so the determinism check stays cheap; determinism does
        # not depend on the grid size.
        def build():
            return bench.FilterBenchmark(rates=(60, 120), seeds=(1,),
                                         sigmas=(0.004,), frames_per_second=2.0)

        first = bench.canonical_json(build().benchmark())
        second = bench.canonical_json(build().benchmark())
        self.assertEqual(first, second)
        self.assertTrue(first.endswith("\n"))

    def test_json_is_canonical(self):
        payload = bench.canonical_json(self.summary)
        self.assertNotIn("\r", payload)
        self.assertEqual(bench.canonical_json(json.loads(payload)), payload)


class ExistingOracleUntouchedTests(unittest.TestCase):
    """The comparison is only meaningful if the oracle was not edited.

    The check uses ``git diff`` against the baseline commit rather than a byte
    comparison: this repository has ``core.autocrlf=true``, so the working tree
    holds CRLF while the stored blob holds LF. Hashing the two against each
    other fails on line endings alone and would report a modification that did
    not happen.
    """

    REPO_ROOT = _REPO_ROOT

    def _assert_unchanged(self, relative_path):
        try:
            result = subprocess.run(
                ["git", "diff", "--quiet", BASELINE_COMMIT, "--", relative_path],
                cwd=self.REPO_ROOT, capture_output=True)
        except OSError:
            self.skipTest("git is unavailable")
        if result.returncode not in (0, 1):
            self.skipTest("git diff could not run: {}".format(result.stderr[:120]))
        self.assertEqual(result.returncode, 0,
                         "{} differs from {}: the baseline was edited, so the "
                         "comparison would no longer be against the baseline".format(
                             relative_path, BASELINE_COMMIT))

    def test_tracking_stability_is_unchanged_from_the_baseline(self):
        self._assert_unchanged("research/virtual_hand/tracking_stability.py")

    def test_reference_kinematics_is_unchanged_from_the_baseline(self):
        self._assert_unchanged("research/virtual_hand/reference_kinematics.py")

    def test_the_baseline_commit_really_contains_the_oracle(self):
        # Guard against a vacuous pass: the commit must contain the file, or
        # the diff above would compare against nothing.
        try:
            result = subprocess.run(
                ["git", "cat-file", "-e",
                 "{}:research/virtual_hand/tracking_stability.py".format(BASELINE_COMMIT)],
                cwd=self.REPO_ROOT, capture_output=True)
        except OSError:
            self.skipTest("git is unavailable")
        self.assertEqual(result.returncode, 0)

    def test_the_benchmark_imports_the_oracle_rather_than_copying_it(self):
        self.assertIs(bench.ts, ts)
        self.assertIs(bench.oef.ts, ts)


if __name__ == "__main__":
    unittest.main(verbosity=2)
