"""Tests for the DS-H07-001 tracking-stability oracle.

Run with either of:

    python -m unittest research.virtual_hand.test_tracking_stability -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

The suite is adversarial rather than a restatement of the implementation.  In
particular it checks that the oracle can FAIL the acceptance metrics: the
jitter and lag tests also assert non-degeneracy, so a filter that simply
ignores its input (or passes it through untouched) cannot pass them.

Every test is deterministic: fixed seeds, no wall clock, no network, no
third-party package.
"""

import json
import math
import os
import random
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import reference_kinematics as rk  # noqa: E402
from research.virtual_hand import tracking_stability as ts  # noqa: E402

RATES_HZ = (60, 90, 120)
SEEDS = (1, 7, 42, 2026)
SIGMAS_M = (0.002, 0.004, 0.008)
SECONDS = 3.0


def dt_for(rate_hz):
    return 1.0 / float(rate_hz)


def obs(position, **kwargs):
    return ts.JointObservation(position_m=tuple(position), **kwargs)


def run_stream(oracle, hand, rate_hz, samples, joint=1, **obs_kwargs):
    """Feed a position stream at a fixed rate; return the per-frame estimates."""
    dt = dt_for(rate_hz)
    return [oracle.update(hand, i * dt, {joint: obs(s, **obs_kwargs)}).estimates[joint]
            for i, s in enumerate(samples)]


def run_stream_with_gaps(oracle, hand, rate_hz, samples, missing, joint=1):
    """Feed a stream where ``missing`` is a set of frame indices with no data."""
    dt = dt_for(rate_hz)
    out = []
    for i, sample in enumerate(samples):
        frame = {} if i in missing else {joint: obs(sample)}
        out.append(oracle.update(hand, i * dt, frame).estimates[joint])
    return out


# -------------------------------------------------------- state and provenance ---

class StateMachineTests(unittest.TestCase):
    def test_first_accepted_measurement_is_tracked_and_valid(self):
        oracle = ts.TrackingStabilityOracle()
        result = oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        estimate = result.estimates[1]
        self.assertEqual(estimate.state, ts.STATE_TRACKED)
        self.assertEqual(estimate.provenance, ts.PROV_FILTERED)
        self.assertTrue(estimate.valid)
        self.assertTrue(estimate.is_measured)
        self.assertEqual(result.frame_status, ts.FRAME_ACCEPTED)

    def test_joint_with_no_measurement_ever_is_never_valid(self):
        oracle = ts.TrackingStabilityOracle()
        result = oracle.update("right", 0.0, {})
        for joint in (0, 5, 26):
            estimate = result.estimates[joint]
            self.assertEqual(estimate.state, ts.STATE_LOST)
            self.assertFalse(estimate.valid)
            self.assertFalse(estimate.has_pose)
            self.assertFalse(estimate.is_measured)

    def test_occlusion_inside_window_is_predicted_and_not_valid(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.1)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.1, 0.0, 0.0))})
        result = oracle.update("right", dt, {})
        estimate = result.estimates[1]
        self.assertEqual(estimate.state, ts.STATE_PREDICTED)
        self.assertEqual(estimate.provenance, ts.PROV_PREDICTED)
        self.assertFalse(estimate.valid, "a predicted pose must never be valid")
        self.assertFalse(estimate.is_measured)
        self.assertTrue(estimate.has_pose, "the oracle still has a pose to report")

    def test_occlusion_past_window_is_lost_and_not_valid(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.1)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.1, 0.0, 0.0))})
        frames = int(math.ceil(0.1 / dt)) + 3
        for i in range(1, frames + 1):
            result = oracle.update("right", i * dt, {})
        estimate = result.estimates[1]
        self.assertEqual(estimate.state, ts.STATE_LOST)
        self.assertFalse(estimate.valid)

    def test_lost_pose_is_held_not_extrapolated(self):
        # Beyond the window the oracle must stop inventing motion.
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        # Build up real velocity first.
        for i in range(10):
            oracle.update("right", i * dt, {1: obs((0.02 * i, 0.0, 0.0))})
        for i in range(10, 40):
            result = oracle.update("right", i * dt, {})
        first_lost = result.estimates[1].position_m
        later = oracle.update("right", 40 * dt, {}).estimates[1].position_m
        self.assertLess(max(abs(a - b) for a, b in zip(first_lost, later)), 1e-12,
                        "a LOST pose drifted; it must be held")

    def test_reacquisition_is_marked_on_the_frame_measurements_resume(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.1)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        oracle.update("right", dt, {})
        oracle.update("right", 2 * dt, {})
        result = oracle.update("right", 3 * dt, {1: obs((0.0, 0.0, 0.0))})
        self.assertEqual(result.estimates[1].state, ts.STATE_REACQUIRED)
        self.assertTrue(result.estimates[1].valid)
        # ... and the next frame settles back to TRACKED.
        result2 = oracle.update("right", 4 * dt, {1: obs((0.0, 0.0, 0.0))})
        self.assertEqual(result2.estimates[1].state, ts.STATE_TRACKED)

    def test_reacquisition_after_loss_is_also_marked(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.02)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        for i in range(1, 10):
            oracle.update("right", i * dt, {})
        self.assertEqual(oracle.state_of("right", 1), ts.STATE_LOST)
        result = oracle.update("right", 10 * dt, {1: obs((0.0, 0.0, 0.0))})
        self.assertEqual(result.estimates[1].state, ts.STATE_REACQUIRED)

    def test_reacquired_hold_can_span_several_frames(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.1, reacquired_frames=3)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        oracle.update("right", dt, {})
        states = []
        for i in (2, 3, 4, 5):
            states.append(oracle.update(
                "right", i * dt, {1: obs((0.0, 0.0, 0.0))}).estimates[1].state)
        self.assertEqual(states, [ts.STATE_REACQUIRED, ts.STATE_REACQUIRED,
                                  ts.STATE_TRACKED, ts.STATE_TRACKED])

    def test_states_and_provenance_are_drawn_from_the_documented_sets(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        for i in range(1, 12):
            frame = {1: obs((0.001 * i, 0.0, 0.0))} if i == 8 else {}
            result = oracle.update("right", i * dt, frame)
            for estimate in result.estimates.values():
                self.assertIn(estimate.state, ts.ALL_STATES)
                self.assertIn(estimate.provenance, ts.ALL_PROVENANCE)
            self.assertIn(result.frame_status, ts.ALL_FRAME_STATUSES)

    def test_valid_implies_measured_provenance(self):
        # The central safety property: nothing extrapolated is ever valid.
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.06)
        dt = dt_for(60)
        for i in range(60):
            frame = {} if 20 <= i < 30 else {1: obs((0.001 * i, 0.0, 0.0))}
            result = oracle.update("right", i * dt, frame)
            for estimate in result.estimates.values():
                if estimate.valid:
                    self.assertIn(estimate.provenance,
                                  (ts.PROV_RAW, ts.PROV_FILTERED))
                    self.assertTrue(estimate.is_measured)


# ------------------------------------------------------------------- metrics ---

class MetricTests(unittest.TestCase):
    """The three H07 acceptance metrics, measured rather than asserted."""

    def _stream(self, rate_hz, seed, sigma, alpha=None, beta=None):
        dt = dt_for(rate_hz)
        frames = int(rate_hz * SECONDS)
        truth = ts.constant_velocity_truth(frames, dt)
        noisy = ts.add_jitter_constant_velocity(truth, sigma, seed)
        kwargs = {}
        if alpha is not None:
            kwargs["alpha"] = alpha
        if beta is not None:
            kwargs["beta"] = beta
        oracle = ts.TrackingStabilityOracle(**kwargs)
        filtered = [e.position_m for e in run_stream(oracle, "right", rate_hz, noisy)]
        return frames, truth, noisy, filtered

    def test_rms_jitter_reduction_is_at_least_thirty_percent(self):
        worst = None
        for rate_hz in RATES_HZ:
            for seed in SEEDS:
                for sigma in SIGMAS_M:
                    _f, _t, noisy, filtered = self._stream(rate_hz, seed, sigma)
                    reduction = 1.0 - ts.rms_jitter(filtered) / ts.rms_jitter(noisy)
                    self.assertGreaterEqual(
                        reduction, 0.30,
                        "rate={}Hz seed={} sigma={}: reduction {:.1%}".format(
                            rate_hz, seed, sigma, reduction))
                    if worst is None or reduction < worst:
                        worst = reduction
        self.assertIsNotNone(worst)
        # Report the achieved margin explicitly so a regression is visible.
        self.assertGreater(worst, 0.60, "margin over the 30% bar collapsed")

    def test_added_lag_is_at_most_two_frames(self):
        worst = None
        for rate_hz in RATES_HZ:
            for seed in SEEDS:
                for sigma in SIGMAS_M:
                    frames, truth, _noisy, filtered = self._stream(rate_hz, seed, sigma)
                    lag, _rms = ts.estimate_lag_frames(
                        truth[frames // 2:], filtered[frames // 2:], max_lag=8)
                    self.assertLessEqual(
                        lag, 2,
                        "rate={}Hz seed={} sigma={}: lag {} frames".format(
                            rate_hz, seed, sigma, lag))
                    if worst is None or lag > worst:
                        worst = lag
        self.assertIsNotNone(worst)

    def test_filtering_also_reduces_error_not_just_jitter(self):
        # Guards against an over-smoothing filter that wins on jitter while
        # drifting away from the truth.
        for rate_hz in RATES_HZ:
            for seed in SEEDS:
                frames, truth, noisy, filtered = self._stream(rate_hz, seed, 0.004)
                self.assertLess(
                    ts.rms_error(filtered, truth), ts.rms_error(noisy, truth),
                    "rate={}Hz seed={}: filtering made the error worse".format(
                        rate_hz, seed))

    def test_metrics_are_not_vacuous_passthrough(self):
        # A passthrough filter would score 0% reduction; a stopped filter would
        # score no lag but huge error. Assert the measured regime is strictly
        # between those degeneracies.
        frames, truth, noisy, filtered = self._stream(60, 7, 0.004)
        reduction = 1.0 - ts.rms_jitter(filtered) / ts.rms_jitter(noisy)
        self.assertGreater(reduction, 0.10, "no smoothing happened at all")
        self.assertLess(reduction, 0.999, "the output collapsed to a constant")
        self.assertGreater(
            max(max(abs(a - b) for a, b in zip(f, t)) for f, t in zip(filtered, truth)),
            1e-9, "the filtered stream is constant")

    def test_velocity_converges_to_the_true_velocity_on_clean_input(self):
        dt = dt_for(60)
        truth = ts.constant_velocity_truth(120, dt)
        oracle = ts.TrackingStabilityOracle()
        run_stream(oracle, "right", 60, truth)
        for index, expected in enumerate((0.15, -0.10, 0.05)):
            velocity = oracle._hands["right"][1].velocity[index]
            self.assertAlmostEqual(velocity, expected, places=6)

    def test_lag_metric_detects_a_known_delay(self):
        # Validate the metric itself with a synthetic delay, so a lag result of
        # 0 cannot come from a metric that always answers 0.
        dt = dt_for(60)
        truth = ts.constant_velocity_truth(200, dt)
        delayed = [truth[0]] * 3 + truth[:-3]
        lag, _ = ts.estimate_lag_frames(truth, delayed, max_lag=8)
        self.assertEqual(lag, 3)
        lag0, _ = ts.estimate_lag_frames(truth, truth, max_lag=8)
        self.assertEqual(lag0, 0)

    def test_jitter_metric_is_zero_for_a_constant_velocity_signal(self):
        dt = dt_for(60)
        truth = ts.constant_velocity_truth(50, dt)
        # A straight line has no true second difference; only floating-point
        # round-off remains, at the 1e-17 level, i.e. ~14 orders below the
        # jitter this suite actually filters.
        self.assertLess(ts.rms_jitter(truth), 1e-14)
        noisy = ts.add_jitter_constant_velocity(truth, 0.01, 3)
        self.assertGreater(ts.rms_jitter(noisy), 1e-4)
        self.assertGreater(ts.rms_jitter(noisy) / max(ts.rms_jitter(truth), 1e-300),
                           1e10, "the metric cannot separate signal from noise")


class OcclusionTests(unittest.TestCase):
    """1..10 frame dropouts at every rate."""

    def test_one_to_ten_frame_occlusions_are_handled_at_every_rate(self):
        for rate_hz in RATES_HZ:
            dt = dt_for(rate_hz)
            frames = int(rate_hz * SECONDS)
            truth = ts.constant_velocity_truth(frames, dt)
            noisy = ts.add_jitter_constant_velocity(truth, 0.004, 7)
            for length in range(1, 11):
                oracle = ts.TrackingStabilityOracle(max_prediction_s=0.1)
                start = frames // 2
                missing = set(range(start, start + length))
                estimates = run_stream_with_gaps(oracle, "right", rate_hz, noisy, missing)
                # The frame after the gap must be re-acquired.
                self.assertEqual(estimates[start + length].state, ts.STATE_REACQUIRED,
                                 "rate={}Hz gap={}: not re-acquired".format(rate_hz, length))
                self.assertTrue(estimates[start + length].valid)
                # Inside the gap nothing may be reported as measured.
                for i in missing:
                    self.assertFalse(estimates[i].valid,
                                     "rate={}Hz gap={} frame={}: predicted but valid".format(
                                         rate_hz, length, i))
                    self.assertNotEqual(estimates[i].provenance, ts.PROV_FILTERED)

    def test_no_sample_past_the_prediction_window_is_ever_valid(self):
        # The headline acceptance metric, checked across every rate, every gap
        # length and a window deliberately shorter than the gap.
        for rate_hz in RATES_HZ:
            dt = dt_for(rate_hz)
            frames = int(rate_hz * SECONDS)
            truth = ts.constant_velocity_truth(frames, dt)
            for length in range(1, 11):
                for window in (0.02, 0.05, 0.1):
                    oracle = ts.TrackingStabilityOracle(max_prediction_s=window)
                    start = frames // 2
                    missing = set(range(start, start + length))
                    estimates = run_stream_with_gaps(oracle, "right", rate_hz, truth,
                                                     missing)
                    for i in missing:
                        age = (i - start + 1) * dt
                        if age > window:
                            self.assertFalse(
                                estimates[i].valid,
                                "rate={}Hz gap={} window={}: frame {} is "
                                "{} past the window yet valid".format(
                                    rate_hz, length, window, i, age))
                            self.assertEqual(estimates[i].state, ts.STATE_LOST)
                            self.assertEqual(estimates[i].provenance,
                                             ts.PROV_PREDICTED)

    def test_marking_states_match_the_prediction_window(self):
        # The window is chosen so no frame lands exactly on the boundary: at
        # 60 Hz the frame ages are multiples of 1/60 s, which is not exactly
        # representable, so a window of 0.085 s keeps every comparison
        # unambiguous. The inclusive boundary itself is covered separately by
        # test_prediction_window_boundary_is_inclusive with exact values.
        rate_hz = 60
        dt = dt_for(rate_hz)
        window = 0.085
        oracle = ts.TrackingStabilityOracle(max_prediction_s=window)
        frames = int(rate_hz * SECONDS)
        truth = ts.constant_velocity_truth(frames, dt)
        start = 30
        missing = set(range(start, start + 10))
        estimates = run_stream_with_gaps(oracle, "right", rate_hz, truth, missing)
        for i in missing:
            age = (i - start + 1) * dt
            expected = ts.STATE_PREDICTED if age <= window else ts.STATE_LOST
            self.assertEqual(estimates[i].state, expected,
                             "frame {} age {:.6f}s".format(i, age))
        # Both regimes must actually occur, or the loop above proves nothing.
        states = {estimates[i].state for i in missing}
        self.assertEqual(states, {ts.STATE_PREDICTED, ts.STATE_LOST})

    def test_prediction_window_boundary_is_inclusive(self):
        # Exact binary timestamps: 0.25 is representable, so age == window
        # exactly and the comparison must be inclusive (<=).
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.25)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        at_boundary = oracle.update("right", 0.25, {}).estimates[1]
        self.assertEqual(at_boundary.age_s, 0.25)
        self.assertEqual(at_boundary.state, ts.STATE_PREDICTED)
        past = oracle.update("right", 0.5, {}).estimates[1]
        self.assertGreater(past.age_s, 0.25)
        self.assertEqual(past.state, ts.STATE_LOST)

    def test_all_ten_gap_lengths_are_distinguishable_from_each_other(self):
        # A gap must actually produce a gap: guard against an oracle that
        # silently ignores occlusion.
        rate_hz = 60
        dt = dt_for(rate_hz)
        window = 0.1
        frames = int(rate_hz * SECONDS)
        truth = ts.constant_velocity_truth(frames, dt)
        start = 30
        lost_counts = {}
        for length in range(1, 11):
            oracle = ts.TrackingStabilityOracle(max_prediction_s=window)
            missing = set(range(start, start + length))
            estimates = run_stream_with_gaps(oracle, "right", rate_hz, truth, missing)
            lost_counts[length] = sum(1 for i in missing
                                      if estimates[i].state == ts.STATE_LOST)
        for length in range(1, 11):
            expected = max(0, int(math.ceil(length * dt - window)) if
                           length * dt > window else 0)
            self.assertGreaterEqual(lost_counts[length], expected,
                                    "gap {} produced too few LOST frames".format(length))
        self.assertLess(lost_counts[1], lost_counts[10],
                        "longer gaps must produce more LOST frames")


# ---------------------------------------------------------------- timestamps ---

class TimestampTests(unittest.TestCase):
    def test_monotonic_stream_is_never_flagged(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        for i in range(30):
            result = oracle.update("right", i * dt, {1: obs((0.001 * i, 0.0, 0.0))})
            self.assertEqual(result.frame_status, ts.FRAME_ACCEPTED)

    def test_duplicate_timestamp_is_classified_and_does_not_break_velocity(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        oracle.update("right", dt, {1: obs((0.01, 0.0, 0.0))})
        before = tuple(oracle._hands["right"][1].velocity)
        result = oracle.update("right", dt, {1: obs((0.02, 0.0, 0.0))})
        self.assertEqual(result.frame_status, ts.FRAME_DUPLICATE)
        self.assertEqual(result.dt_s, 0.0)
        after = tuple(oracle._hands["right"][1].velocity)
        self.assertEqual(before, after, "a zero dt must not change the rate estimate")
        self.assertTrue(all(math.isfinite(c) for c in after))

    def test_reversed_timestamp_is_rejected_without_touching_state(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        for i in range(5):
            oracle.update("right", i * dt, {1: obs((0.001 * i, 0.0, 0.0))})
        tracker = oracle._hands["right"][1]
        before = (tuple(tracker.position), tuple(tracker.velocity),
                  tracker.state, tracker.last_measurement_s)
        result = oracle.update("right", 2 * dt, {1: obs((9.0, 9.0, 9.0))})
        self.assertEqual(result.frame_status, ts.FRAME_REVERSED)
        self.assertLess(result.dt_s, 0.0)
        after = (tuple(tracker.position), tuple(tracker.velocity),
                 tracker.state, tracker.last_measurement_s)
        self.assertEqual(before, after, "a reversed frame corrupted the filter")
        self.assertEqual(oracle.last_timestamp("right"), 4 * dt)

    def test_reversed_timestamp_is_reported_per_joint_without_a_jump(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0)), 2: obs((0.1, 0.0, 0.0))})
        result = oracle.update("right", -dt, {1: obs((5.0, 5.0, 5.0))})
        self.assertEqual(result.frame_status, ts.FRAME_REVERSED)
        self.assertAlmostEqual(result.estimates[1].position_m[0], 0.0)

    def test_jump_timestamp_resets_the_rate_estimate(self):
        oracle = ts.TrackingStabilityOracle(max_gap_s=0.5)
        dt = dt_for(60)
        for i in range(20):
            oracle.update("right", i * dt, {1: obs((0.01 * i, 0.0, 0.0))})
        self.assertGreater(abs(oracle._hands["right"][1].velocity[0]), 0.5)
        result = oracle.update("right", 5.0, {1: obs((1.0, 0.0, 0.0))})
        self.assertEqual(result.frame_status, ts.FRAME_JUMP)
        self.assertEqual(oracle._hands["right"][1].velocity, (0.0, 0.0, 0.0),
                         "a discontinuity must reset the rate estimate")
        self.assertEqual(result.estimates[1].position_m, (1.0, 0.0, 0.0))
        self.assertEqual(result.estimates[1].state, ts.STATE_REACQUIRED)

    def test_gap_within_max_gap_is_not_a_jump(self):
        oracle = ts.TrackingStabilityOracle(max_gap_s=0.5)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        result = oracle.update("right", 0.2, {1: obs((0.03, 0.0, 0.0))})
        self.assertEqual(result.frame_status, ts.FRAME_ACCEPTED)
        self.assertAlmostEqual(result.dt_s, 0.2)

    def test_non_finite_timestamp_is_rejected(self):
        oracle = ts.TrackingStabilityOracle()
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                oracle.update("right", bad, {1: obs((0.0, 0.0, 0.0))})

    def test_non_finite_measurement_is_rejected(self):
        oracle = ts.TrackingStabilityOracle()
        with self.assertRaises(ValueError):
            oracle.update("right", 0.0, {1: obs((float("nan"), 0.0, 0.0))})


# ------------------------------------------------------- quaternion behaviour ---

class QuaternionTests(unittest.TestCase):
    def test_slerp_does_not_take_the_long_way_for_antipodal_inputs(self):
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(70.0))
        negated = tuple(-c for c in q)
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            blended = ts.slerp(q, negated, t)
            self.assertLess(ts.quat_angle(rk.quat_mul(rk.quat_conjugate(q), blended)),
                            math.radians(1.0),
                            "slerp went the long way at t={}".format(t))

    def test_slerp_midpoint_is_half_the_rotation(self):
        q = rk.quat_from_axis_angle((0.0, 0.0, 1.0), math.radians(80.0))
        half = ts.slerp(rk.quat_normalize((1.0, 0.0, 0.0, 0.0)), q, 0.5)
        self.assertAlmostEqual(ts.quat_angle(half), math.radians(40.0), places=9)

    def test_quat_log_vector_is_sign_invariant(self):
        q = rk.quat_from_axis_angle((0.3, 0.5, -0.8), math.radians(120.0))
        negated = tuple(-c for c in q)
        a = ts.quat_log_vector(q)
        b = ts.quat_log_vector(negated)
        self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 1e-12)

    def test_quat_exp_and_log_round_trip(self):
        for angle_deg in (0.0, 1.0, 45.0, 120.0, 179.0):
            q = rk.quat_from_axis_angle((1.0, 0.0, 0.0), math.radians(angle_deg))
            rebuilt = ts.quat_exp_vector(ts.quat_log_vector(q))
            self.assertLess(
                min(max(abs(a - b) for a, b in zip(q, rebuilt)),
                    max(abs(a + b) for a, b in zip(q, rebuilt))),
                1e-9, "log/exp failed at {} deg".format(angle_deg))

    def test_feeding_q_or_minus_q_produces_the_same_tracked_orientation(self):
        dt = dt_for(60)
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(60.0))
        results = []
        for orientation in (q, tuple(-c for c in q)):
            oracle = ts.TrackingStabilityOracle()
            for i in range(40):
                oracle.update("right", i * dt,
                              {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0),
                                                      orientation_wxyz=orientation)})
            results.append(oracle._hands["right"][1].orientation)
        self.assertLess(
            min(max(abs(a - b) for a, b in zip(*results)),
                max(abs(a + b) for a, b in zip(*results))),
            1e-12, "q and -q produced different tracked orientations")

    def test_alternating_q_and_minus_q_does_not_destabilise_the_rate(self):
        dt = dt_for(60)
        q = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(45.0))
        oracle = ts.TrackingStabilityOracle()
        for i in range(60):
            orientation = q if i % 2 == 0 else tuple(-c for c in q)
            oracle.update("right", i * dt,
                          {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0),
                                                  orientation_wxyz=orientation)})
        rate = oracle._hands["right"][1].angular_velocity
        self.assertLess(max(abs(c) for c in rate), 1e-6,
                        "sign flips were mistaken for rotation: {}".format(rate))

    def test_orientation_filter_reduces_jitter(self):
        dt = dt_for(60)
        frames = 180
        rng = random.Random(11)
        base = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(30.0))
        raw, filtered = [], []
        oracle = ts.TrackingStabilityOracle()
        for i in range(frames):
            noisy = rk.quat_normalize(tuple(
                c + rng.gauss(0.0, 0.01) for c in base))
            raw.append(noisy)
            estimate = oracle.update(
                "right", i * dt,
                {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0),
                                        orientation_wxyz=noisy)}).estimates[1]
            filtered.append(estimate.orientation_wxyz)
        ref = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(30.0))
        err_raw = sum(ts.quat_angle(rk.quat_mul(rk.quat_conjugate(ref), q)) ** 2
                      for q in raw)
        err_filt = sum(ts.quat_angle(rk.quat_mul(rk.quat_conjugate(ref), q)) ** 2
                       for q in filtered)
        self.assertLess(err_filt, err_raw * 0.5,
                        "orientation filtering did not reduce angular error")


# ------------------------------------------------------- independence / resets ---

class IndependenceTests(unittest.TestCase):
    def test_hands_do_not_share_state(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(10):
            oracle.update("right", i * dt, {1: obs((0.01 * i, 0.0, 0.0))})
            oracle.update("left", i * dt, {1: obs((-0.01 * i, 0.0, 0.0))})
        # Only the right hand stops receiving data.
        for i in range(10, 30):
            oracle.update("right", i * dt, {})
            oracle.update("left", i * dt, {1: obs((-0.01 * i, 0.0, 0.0))})
        self.assertEqual(oracle.state_of("right", 1), ts.STATE_LOST)
        self.assertEqual(oracle.state_of("left", 1), ts.STATE_TRACKED)
        self.assertLess(oracle._hands["left"][1].position[0], 0.0)
        self.assertGreater(oracle._hands["right"][1].position[0], 0.0)

    def test_joints_do_not_share_state(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(10):
            oracle.update("right", i * dt, {
                1: obs((0.01 * i, 0.0, 0.0)),
                2: obs((0.0, 0.02 * i, 0.0)),
                3: obs((0.0, 0.0, 0.03 * i)),
            })
        for i in range(10, 30):
            # Joint 2 keeps reporting; joints 1 and 3 go silent.
            oracle.update("right", i * dt, {2: obs((0.0, 0.02 * i, 0.0))})
        self.assertEqual(oracle.state_of("right", 1), ts.STATE_LOST)
        self.assertEqual(oracle.state_of("right", 2), ts.STATE_TRACKED)
        self.assertEqual(oracle.state_of("right", 3), ts.STATE_LOST)
        # Joint 2 tracked a straight ramp, so it must end near the last
        # measurement. The tolerance allows the filter's steady-state lag of
        # roughly one frame, not an arbitrary drift.
        self.assertAlmostEqual(oracle._hands["right"][2].position[1], 0.02 * 29,
                               delta=0.02 * 29 * 0.005)

    def test_a_dropout_on_one_joint_does_not_move_another(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(10):
            oracle.update("right", i * dt, {1: obs((0.01 * i, 0.0, 0.0)),
                                            4: obs((0.05, 0.05, 0.05))})
        frozen = oracle._hands["right"][4].position
        for i in range(10, 40):
            oracle.update("right", i * dt, {})
        self.assertEqual(oracle._hands["right"][4].position, frozen,
                         "joint 4 moved although it received no data")

    def test_reset_of_one_hand_leaves_the_other_intact(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        for i in range(5):
            oracle.update("right", i * dt, {1: obs((0.01 * i, 0.0, 0.0))})
            oracle.update("left", i * dt, {1: obs((-0.01 * i, 0.0, 0.0))})
        oracle.reset("right")
        self.assertFalse(oracle.is_initialized("right", 1))
        self.assertIsNone(oracle.last_timestamp("right"))
        self.assertTrue(oracle.is_initialized("left", 1))
        self.assertIsNotNone(oracle.last_timestamp("left"))

    def test_reset_without_argument_clears_everything(self):
        oracle = ts.TrackingStabilityOracle()
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        oracle.update("left", 0.0, {1: obs((0.0, 0.0, 0.0))})
        oracle.reset()
        self.assertFalse(oracle.is_initialized("right", 1))
        self.assertFalse(oracle.is_initialized("left", 1))

    def test_reset_allows_a_clean_reacquisition(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        for i in range(5):
            oracle.update("right", i * dt, {1: obs((0.01 * i, 0.0, 0.0))})
        oracle.reset("right")
        result = oracle.update("right", 0.0, {1: obs((7.0, 0.0, 0.0))})
        self.assertEqual(result.estimates[1].state, ts.STATE_TRACKED)
        self.assertEqual(result.estimates[1].position_m, (7.0, 0.0, 0.0))

    def test_all_joints_are_present_in_every_frame(self):
        oracle = ts.TrackingStabilityOracle()
        result = oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        self.assertEqual(sorted(result.estimates.keys()), list(range(27)))
        counts = result.state_counts()
        self.assertEqual(counts[ts.STATE_TRACKED], 1)
        self.assertEqual(counts[ts.STATE_LOST], 26)


# -------------------------------------------------------- confidence hysteresis ---

class ConfidenceTests(unittest.TestCase):
    def test_low_confidence_never_acquires_a_joint(self):
        oracle = ts.TrackingStabilityOracle(enter_confidence=0.6, exit_confidence=0.3)
        dt = dt_for(60)
        for i in range(20):
            result = oracle.update("right", i * dt, {1: obs((0.0, 0.0, 0.0),
                                                            confidence=0.5)})
        self.assertEqual(result.estimates[1].state, ts.STATE_LOST)
        self.assertFalse(result.estimates[1].valid)
        self.assertFalse(oracle.is_initialized("right", 1))

    def test_hysteresis_band_keeps_an_already_tracked_joint_tracked(self):
        oracle = ts.TrackingStabilityOracle(enter_confidence=0.6, exit_confidence=0.3)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0), confidence=1.0)})
        # 0.5 is below the entry bar but above the exit bar.
        result = oracle.update("right", dt, {1: obs((0.001, 0.0, 0.0), confidence=0.5)})
        self.assertEqual(result.estimates[1].state, ts.STATE_TRACKED)
        self.assertTrue(result.estimates[1].valid)

    def test_confidence_below_exit_bar_drops_the_joint(self):
        oracle = ts.TrackingStabilityOracle(enter_confidence=0.6, exit_confidence=0.3,
                                            max_prediction_s=0.05)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0), confidence=1.0)})
        result = oracle.update("right", dt, {1: obs((0.001, 0.0, 0.0), confidence=0.1)})
        self.assertEqual(result.estimates[1].state, ts.STATE_PREDICTED)
        self.assertFalse(result.estimates[1].valid)

    def test_device_invalid_measurement_is_not_accepted(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0))})
        result = oracle.update("right", dt, {1: obs((5.0, 5.0, 5.0), valid=False)})
        self.assertEqual(result.estimates[1].state, ts.STATE_PREDICTED)
        self.assertFalse(result.estimates[1].valid)
        self.assertNotEqual(result.estimates[1].position_m, (5.0, 5.0, 5.0))

    def test_non_finite_confidence_is_not_accepted(self):
        oracle = ts.TrackingStabilityOracle()
        result = oracle.update("right", 0.0,
                               {1: obs((0.0, 0.0, 0.0), confidence=float("nan"))})
        self.assertFalse(result.estimates[1].valid)
        self.assertFalse(oracle.is_initialized("right", 1))

    def test_hysteresis_prevents_flapping_at_a_marginal_confidence(self):
        # A joint hovering in the band, having already acquired at high
        # confidence, must stay tracked for the whole run.
        oracle = ts.TrackingStabilityOracle(enter_confidence=0.6, exit_confidence=0.3)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: obs((0.0, 0.0, 0.0), confidence=0.9)})
        states = []
        rng = random.Random(5)
        for i in range(1, 60):
            confidence = 0.3 + 0.3 * rng.random()
            states.append(oracle.update(
                "right", i * dt,
                {1: obs((0.001 * i, 0.0, 0.0), confidence=confidence)}).estimates[1].state)
        self.assertTrue(all(s == ts.STATE_TRACKED for s in states),
                        "state flapped: {}".format(sorted(set(states))))


# ---------------------------------------------------------- parameter validation ---

class ParameterTests(unittest.TestCase):
    def test_unstable_gains_are_refused(self):
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(alpha=0.5, beta=2.0)
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(alpha=0.0)
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(alpha=1.5)
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(alpha=0.5, beta=-0.1)

    def test_inverted_confidence_thresholds_are_refused(self):
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(enter_confidence=0.2, exit_confidence=0.8)

    def test_non_positive_windows_are_refused(self):
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(max_prediction_s=0.0)
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(max_gap_s=0.0)

    def test_reacquired_frames_must_be_at_least_one(self):
        with self.assertRaises(ValueError):
            ts.TrackingStabilityOracle(reacquired_frames=0)

    def test_defaults_are_documented_and_stable(self):
        oracle = ts.TrackingStabilityOracle()
        self.assertEqual(oracle.joint_count, 27)
        self.assertAlmostEqual(oracle.alpha, 0.35)
        self.assertAlmostEqual(oracle.beta, 0.08)
        self.assertAlmostEqual(oracle.max_prediction_s, 0.1)
        self.assertAlmostEqual(oracle.enter_confidence, 0.6)
        self.assertAlmostEqual(oracle.exit_confidence, 0.3)
        # The stability condition the constructor enforces.
        self.assertLessEqual(oracle.beta, 2.0 - oracle.alpha)


# --------------------------------------------------- DS-H05 oracle integration ---

class H05IntegrationTests(unittest.TestCase):
    """Feed real DS-H05 oracle poses through the stability filter."""

    @classmethod
    def setUpClass(cls):
        cls.model = rk.HandKinematicModel()
        cls.offsets = rk.default_bone_offsets()

    def _hand_pose(self, params):
        rotations = self.model.rotations_from_params(params)
        return rk.forward_kinematics(self.model, root_position=(0.0, 0.0, 0.0),
                                     root_rotation=(1.0, 0.0, 0.0, 0.0),
                                     joint_rotations=rotations)

    def test_a_real_h05_pose_stream_is_tracked_frame_by_frame(self):
        # Animate the index finger flexion through the H05 oracle and feed the
        # resulting joint positions to the stability oracle.
        specs = self.model.dof_specs
        index = {s.name: i for i, s in enumerate(specs)}
        dt = dt_for(60)
        oracle = ts.TrackingStabilityOracle()
        frames = 60
        for i in range(frames):
            params = [0.0] * len(specs)
            params[index["IndexProximal.flex"]] = 0.9 * math.sin(2.0 * math.pi * i / frames)
            params[index["IndexIntermediate.flex"]] = 0.7 * math.sin(
                2.0 * math.pi * i / frames)
            pose = self._hand_pose(params)
            observations = {
                joint: ts.JointObservation(
                    position_m=pose.positions[joint],
                    orientation_wxyz=pose.orientations[joint])
                for joint in rk.REAL_JOINT_INDICES
            }
            result = oracle.update("right", i * dt, observations)
            self.assertEqual(result.state_counts()[ts.STATE_TRACKED], 26,
                             "frame {}: not every joint tracked".format(i))
        # The wrist does not move, so its filtered position must stay at rest.
        self.assertLess(max(abs(c) for c in oracle._hands["right"][1].position), 1e-12)

    def test_h05_validity_propagation_is_respected_by_the_filter(self):
        # Reuse the H05 validity semantics: a joint flagged invalid by the
        # oracle must not be accepted as a measurement here.
        params = [0.0] * len(self.model.dof_specs)
        pose = self._hand_pose(params)
        validity, _ = rk.propagate_validity({rk.JOINT_INDEX["IndexIntermediate"]: False})
        dt = dt_for(60)
        oracle = ts.TrackingStabilityOracle()
        for i in range(10):
            observations = {}
            for joint in rk.REAL_JOINT_INDICES:
                observations[joint] = ts.JointObservation(
                    position_m=pose.positions[joint],
                    orientation_wxyz=pose.orientations[joint],
                    valid=validity[joint])
            oracle.update("right", i * dt, observations)
        self.assertEqual(oracle.state_of("right", rk.JOINT_INDEX["IndexDistal"]),
                         ts.STATE_LOST)
        self.assertEqual(oracle.state_of("right", rk.JOINT_INDEX["MiddleTip"]),
                         ts.STATE_TRACKED)

    def test_h05_bone_scale_positions_are_filtered_without_numeric_issues(self):
        # Hand-scale motion is ~0.1 m; assert the filter is not tuned to a
        # scale where its corrections vanish into floating-point noise.
        params = [0.0] * len(self.model.dof_specs)
        base = self._hand_pose(params)
        moved = list(params)
        index = {s.name: i for i, s in enumerate(self.model.dof_specs)}
        moved[index["IndexProximal.flex"]] = 1.2
        target = self._hand_pose(moved)
        dt = dt_for(60)
        oracle = ts.TrackingStabilityOracle()
        tip = rk.JOINT_INDEX["IndexTip"]
        displacement = math.sqrt(sum(
            (a - b) ** 2 for a, b in zip(base.positions[tip], target.positions[tip])))
        self.assertGreater(displacement, 1e-3)
        for i in range(60):
            t = i / 59.0
            blended = tuple(a + t * (b - a) for a, b in
                            zip(base.positions[tip], target.positions[tip]))
            oracle.update("right", i * dt,
                          {tip: ts.JointObservation(position_m=blended)})
        error = math.sqrt(sum((a - b) ** 2 for a, b in zip(
            oracle._hands["right"][tip].position, target.positions[tip])))
        self.assertLess(error, displacement * 0.05,
                        "the filter did not follow a hand-scale motion")

    def test_golden_fixture_corpus_is_reused_when_present(self):
        # The DS-H05-002 corpus lives on another branch; when it is present,
        # every recorded joint position must be trackable.
        corpus = os.path.join(_REPO_ROOT, "research", "virtual_hand",
                              "fixtures", "h05")
        manifest_path = os.path.join(corpus, "manifest.json")
        if not os.path.isfile(manifest_path):
            self.skipTest("DS-H05-002 golden corpus not present on this branch")
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertGreaterEqual(manifest["fixture_count"], 16)
        dt = dt_for(60)
        for entry in manifest["fixtures"]:
            with open(os.path.join(corpus, entry["file"]), encoding="utf-8") as handle:
                payload = json.load(handle)
            oracle = ts.TrackingStabilityOracle()
            for i in range(20):
                observations = {
                    joint["index"]: ts.JointObservation(
                        position_m=tuple(joint["position_m"]),
                        orientation_wxyz=tuple(joint["orientation_wxyz"]),
                        valid=joint["valid"])
                    for joint in payload["expected"]["joints"]
                }
                result = oracle.update("right", i * dt, observations)
            tracked = result.state_counts()[ts.STATE_TRACKED]
            expected = sum(1 for j in payload["expected"]["joints"] if j["valid"])
            self.assertEqual(tracked, expected,
                             "{}: tracked {} of {} valid joints".format(
                                 entry["id"], tracked, expected))


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# Four contract defects were found by independent diff review despite the 167
# tests above passing. Each test below fails on the pre-rework implementation
# and pins the corrected behaviour.


class RejectedFrameTests(unittest.TestCase):
    """A frame whose timestamp was rejected measured nothing on that frame."""

    def _tracked_oracle(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        for i in range(5):
            oracle.update("right", i * dt,
                          {1: ts.JointObservation(position_m=(0.01 * i, 0.0, 0.0))})
        self.assertEqual(oracle.state_of("right", 1), ts.STATE_TRACKED)
        return oracle, dt

    def test_a_reversed_frame_is_never_reported_as_measured(self):
        # Before the fix the tracker was still TRACKED, so _frame() derived
        # measured=True and handed out a FILTERED, valid estimate for a frame
        # it had just refused to trust.
        oracle, dt = self._tracked_oracle()
        result = oracle.update("right", 2 * dt,
                               {1: ts.JointObservation(position_m=(9.0, 9.0, 9.0))})
        self.assertEqual(result.frame_status, ts.FRAME_REVERSED)
        for estimate in result.estimates.values():
            self.assertFalse(estimate.valid,
                             "joint {} was reported valid on a rejected "
                             "frame".format(estimate.joint))
            self.assertFalse(estimate.is_measured)
            self.assertNotEqual(estimate.provenance, ts.PROV_FILTERED)

    def test_a_reversed_frame_does_not_move_the_pose(self):
        oracle, dt = self._tracked_oracle()
        before = oracle._hands["right"][1].position
        result = oracle.update("right", 2 * dt,
                               {1: ts.JointObservation(position_m=(9.0, 9.0, 9.0))})
        after = result.estimates[1].position_m
        self.assertEqual(before, after)
        self.assertNotEqual(after, (9.0, 9.0, 9.0))

    def test_a_rejected_frame_on_an_unseen_hand_reports_no_pose(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", dt, {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0))})
        result = oracle.update("left", 0.0, {1: ts.JointObservation(position_m=(1.0, 0.0, 0.0))})
        # The left hand has never been seen, so this is its first frame at t=0
        # and it is legitimately accepted, not rejected.
        self.assertEqual(result.frame_status, ts.FRAME_ACCEPTED)
        # A genuinely reversed first frame on that hand is refused.
        result = oracle.update("left", -1.0, {1: ts.JointObservation(position_m=(1.0, 0.0, 0.0))})
        self.assertEqual(result.frame_status, ts.FRAME_REVERSED)
        self.assertFalse(result.estimates[1].valid)
        self.assertFalse(result.estimates[1].is_measured)


class FirstLostTests(unittest.TestCase):
    """Entering LOST must not fling the pose across the whole dropout."""

    def test_the_first_lost_frame_travels_at_most_the_prediction_window(self):
        # The tracker moves at ~0.5 m/s. With a 0.05 s window the pose may
        # advance at most ~0.025 m in that frame. Before the fix the full gap
        # was extrapolated first, so a 5 s step flung the pose ~2.5 m.
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(40):
            oracle.update("right", i * dt,
                          {1: ts.JointObservation(position_m=(0.5 * i * dt, 0.0, 0.0))})
        tracker = oracle._hands["right"][1]
        speed = abs(tracker.velocity[0])
        self.assertGreater(speed, 0.4, "the fixture did not build up real velocity")
        before = tracker.position[0]

        result = oracle.update("right", 5.0, {})
        after = result.estimates[1].position_m[0]
        travel = abs(after - before)
        self.assertLessEqual(
            travel, oracle.max_prediction_s * speed + 1e-9,
            "the first LOST frame travelled {:.4f} m, more than the {:.3f} m "
            "the prediction window allows".format(travel,
                                                  oracle.max_prediction_s * speed))
        self.assertEqual(result.estimates[1].state, ts.STATE_LOST)

    def test_a_long_gap_does_not_produce_an_invented_position(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(40):
            oracle.update("right", i * dt,
                          {1: ts.JointObservation(position_m=(0.5 * i * dt, 0.0, 0.0))})
        before = oracle._hands["right"][1].position
        result = oracle.update("right", 60.0, {})
        after = result.estimates[1].position_m
        self.assertLess(max(abs(a - b) for a, b in zip(before, after)), 0.05,
                        "a 60 s gap advanced the pose by metres")

    def test_predicted_frames_advance_and_the_boundary_frame_is_lost(self):
        oracle = ts.TrackingStabilityOracle(max_prediction_s=0.05)
        dt = dt_for(60)
        for i in range(40):
            oracle.update("right", i * dt,
                          {1: ts.JointObservation(position_m=(0.5 * i * dt, 0.0, 0.0))})
        positions = []
        states = []
        for k in range(1, 8):
            result = oracle.update("right", (40 + k) * dt, {})
            positions.append(result.estimates[1].position_m[0])
            states.append(result.estimates[1].state)
        self.assertIn(ts.STATE_PREDICTED, states)
        self.assertIn(ts.STATE_LOST, states)
        # Predicted frames move monotonically; once LOST the pose is held.
        first_lost = states.index(ts.STATE_LOST)
        for value in positions[first_lost:]:
            self.assertAlmostEqual(value, positions[first_lost], places=12)


class NonCommutingRotationTests(unittest.TestCase):
    """Angular prediction and residual must live in the same frame."""

    def test_the_rate_correction_is_taken_in_the_world_frame(self):
        # Seed a non-identity orientation so the local and world frames differ,
        # then feed a measurement that is the world-frame +Z rotation of the
        # current orientation. The rate must pick up +Z.
        #
        # The pre-rework code took conj(q_pred) * q_meas, which is the LOCAL
        # residual; for a 90-degree X seed that rotates the +Z axis onto +Y, so
        # the old code accelerated along Y instead and this assertion fails.
        rk = ts.rk
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        seed = rk.quat_from_axis_angle((1.0, 0.0, 0.0), math.radians(90.0))
        oracle.update("right", 0.0, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=seed)})
        tracker = oracle._hands["right"][1]
        tracker.angular_velocity = (0.0, 0.0, 0.0)

        measurement = rk.quat_mul(
            rk.quat_from_axis_angle((0.0, 0.0, 1.0), 0.05), tracker.orientation)
        oracle.update("right", dt, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=measurement)})

        omega = tracker.angular_velocity
        self.assertGreater(omega[2], 0.0, "no +Z rate was learned")
        self.assertAlmostEqual(omega[0], 0.0, places=9)
        self.assertAlmostEqual(omega[1], 0.0, places=9,
                               msg="the residual was taken in the local frame")

    def test_a_matching_world_frame_prediction_leaves_the_rate_alone(self):
        rk = ts.rk
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        seed = rk.quat_from_axis_angle((0.3, -0.5, 0.8), math.radians(50.0))
        oracle.update("right", 0.0, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=seed)})
        tracker = oracle._hands["right"][1]
        tracker.angular_velocity = (0.2, -0.1, 0.3)
        predicted = rk.quat_mul(
            ts.quat_exp_vector(tuple(w * dt for w in tracker.angular_velocity)),
            tracker.orientation)
        oracle.update("right", dt, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=predicted)})
        rate = tuple(tracker.angular_velocity)
        for learned, original in zip(rate, (0.2, -0.1, 0.3)):
            self.assertAlmostEqual(learned, original, places=9,
                                   msg="an exact prediction still moved the rate")

    def test_a_zero_rate_follows_a_rotation_to_the_short_way(self):
        rk = ts.rk
        oracle = ts.TrackingStabilityOracle(alpha_rot=1.0)
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=(1.0, 0.0, 0.0, 0.0))})
        target = rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(120.0))
        result = oracle.update("right", dt, {1: ts.JointObservation(
            position_m=(0.0, 0.0, 0.0), orientation_wxyz=target)})
        angle = ts.quat_angle(rk.quat_mul(
            rk.quat_conjugate(target), result.estimates[1].orientation_wxyz))
        self.assertLess(angle, math.radians(180.0) - math.radians(120.0))


class InvalidOnlyFrameTests(unittest.TestCase):
    """A frame carrying only rejected observations measured nothing."""

    def test_only_invalid_observations_yields_no_measurement(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0))})
        result = oracle.update("right", dt, {
            1: ts.JointObservation(position_m=(0.0, 0.0, 0.0), valid=False),
            2: ts.JointObservation(position_m=(0.0, 0.0, 0.0), confidence=0.0),
        })
        self.assertEqual(result.frame_status, ts.FRAME_NO_MEASUREMENT,
                         "a frame of rejected observations was reported ACCEPTED")

    def test_only_invalid_observations_produce_no_valid_estimates(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        oracle.update("right", 0.0, {1: ts.JointObservation(position_m=(0.0, 0.0, 0.0))})
        result = oracle.update("right", dt, {
            1: ts.JointObservation(position_m=(0.0, 0.0, 0.0), valid=False)})
        for estimate in result.estimates.values():
            self.assertFalse(estimate.valid)

    def test_one_accepted_observation_among_rejected_is_accepted(self):
        oracle = ts.TrackingStabilityOracle()
        dt = dt_for(60)
        result = oracle.update("right", 0.0, {
            1: ts.JointObservation(position_m=(0.0, 0.0, 0.0)),
            2: ts.JointObservation(position_m=(0.0, 0.0, 0.0), valid=False),
        })
        self.assertEqual(result.frame_status, ts.FRAME_ACCEPTED)
        self.assertTrue(result.estimates[1].valid)
        self.assertFalse(result.estimates[2].valid)

    def test_a_nan_confidence_is_not_an_accepted_observation(self):
        oracle = ts.TrackingStabilityOracle()
        result = oracle.update("right", 0.0, {
            1: ts.JointObservation(position_m=(0.0, 0.0, 0.0),
                                   confidence=float("nan"))})
        self.assertEqual(result.frame_status, ts.FRAME_NO_MEASUREMENT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
