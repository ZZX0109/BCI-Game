"""Adversarial tests for the DS-H08-022 contact eligibility / episode oracle.

Run with either of::

    python -m unittest research.virtual_hand.test_ds_h08_022 -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

What makes this suite non-vacuous
---------------------------------
* the accepted grammar validator is itself attacked with hand-planted
  violations, so a clean result on the oracle's own output means something;
* the stricter reason/kind validator is shown to catch cases the accepted
  validator passes (an ``Up`` carrying a non-release reason);
* both baselines are shown to *fail* metrics the candidate holds, so those
  metrics are demonstrably able to fail;
* the mutation corpus is shown to detect every mutation it contains, and the
  corpus is shown to be built only from frames where the fault can matter;
* every ablation is shown to change the matrix, so no design switch is inert;
* the committed results JSON is regenerated and compared byte for byte, so the
  artifact cannot go stale.

Every test is deterministic: fixed seeds, an injected clock, no wall clock, no
network, no third-party package.
"""

import dataclasses
import inspect
import json
import math
import os
import random
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import contact_eligibility_oracle as ceo  # noqa: E402
from research.virtual_hand import contact_oracle as co  # noqa: E402

DT = 1.0 / 60.0
IDX = ("right", "Index")
LEFT = ("left", "Index")
INSIDE = 0.006
OUT = 0.020
BAND = 0.011
MASK = ceo.JointMask.of(1, 2)


# ------------------------------------------------------------------ helpers ---


def smp(distance, **kwargs):
    return ceo.EligibilitySample(distance_m=distance, **kwargs)


def frame(timestamp_s, channels):
    return (timestamp_s, channels)


def make_oracle(config=None, masks=None, clock=None):
    config = config or ceo.Config()
    oracle = ceo.ContactEligibilityOracle(config=config, clock=clock)
    for channel, mask in (masks or {IDX: MASK}).items():
        oracle.set_joint_mask(channel[0], channel[1], mask)
    return oracle


def feed(oracle, specs, target=IDX, start_index=0, object_id="table"):
    """Feed one channel a sequence of distances; return every event."""
    events = []
    for offset, spec in enumerate(specs):
        timestamp_s = (start_index + offset) * DT
        if spec is None:
            samples = {}
        else:
            sample = spec if isinstance(spec, ceo.EligibilitySample) \
                else smp(spec, object_id=object_id)
            samples = {target: sample}
        events.extend(oracle.advance(timestamp_s, samples).events)
    return events


def to_trace(specs, target=IDX, object_id="table"):
    """Turn a distance sequence into a trace accepted by ``run_trace``."""
    entries = []
    for offset, spec in enumerate(specs):
        if spec is None:
            entries.append(frame(offset * DT, {}))
        else:
            sample = spec if isinstance(spec, ceo.EligibilitySample) \
                else smp(spec, object_id=object_id)
            entries.append(frame(offset * DT, {target: sample}))
    return entries


def edges(events):
    return [e for e in events if e.is_edge]


def kinds(events):
    return [e.kind for e in edges(events)]


def reasons(events):
    return [e.reason for e in edges(events) if e.is_terminal]


def scenario(case_id):
    for entry in ceo.scenario_matrix():
        if entry["case_id"] == case_id:
            return entry
    raise KeyError(case_id)


def metrics_for(trace, masks=None, config=None, target=IDX):
    config = config or ceo.Config()
    masks = masks or {target: MASK}
    result = ceo.run_trace(make_oracle(config, masks), trace, config)
    return result, ceo.run_metrics(result, trace, masks, config)


def contract_event(kind, sequence, reason=None, object_id="table",
                   timestamp_s=0.0, hand="right", finger="Index"):
    return co.ContactEvent(kind=kind, hand=hand, finger=finger,
                           object_id=object_id, timestamp_s=timestamp_s,
                           sequence=sequence, distance_m=0.005,
                           normal_velocity_mps=None,
                           truth_grade=co.TRUTH_SYNTHETIC, reason=reason)


# --------------------------------------------------------------- vocabulary ---


class VocabularyTests(unittest.TestCase):
    def test_only_a_confirmed_release_maps_to_up(self):
        for reason in ceo.ALL_TERMINAL_REASONS:
            kind = ceo.terminal_kind_for_reason(reason)
            if reason == ceo.TERMINAL_RELEASE_CONFIRMED:
                self.assertEqual(kind, co.EVENT_UP)
            else:
                self.assertEqual(kind, co.EVENT_CANCEL, reason)

    def test_unknown_terminal_reason_is_refused_not_defaulted(self):
        with self.assertRaises(ValueError):
            ceo.terminal_kind_for_reason("SEPARATION_LOST")
        with self.assertRaises(ValueError):
            ceo.terminal_kind_for_reason("")

    def test_display_and_geometry_vocabularies_are_distinct(self):
        self.assertEqual(len(set(ceo.ALL_DISPLAY_STATES)),
                         len(ceo.ALL_DISPLAY_STATES))
        self.assertIn(ceo.DISPLAY_UNMODELLED, ceo.ALL_DISPLAY_STATES)
        self.assertEqual(len(set(ceo.ALL_GEOMETRY)), len(ceo.ALL_GEOMETRY))

    def test_no_force_pressure_or_stiffness_field_exists(self):
        for record in (ceo.EligibilitySample, ceo.EligibilityDecision,
                       co.ContactEvent):
            names = {f.name for f in dataclasses.fields(record)}
            for banned in ("force", "pressure", "stiffness", "damping",
                           "contact_area", "torque"):
                self.assertNotIn(banned, names, record.__name__)

    def test_module_reads_no_wall_clock(self):
        source = inspect.getsource(ceo)
        self.assertNotIn("import time", source)
        self.assertNotIn("import datetime", source)
        self.assertNotIn("time.time", source)
        self.assertNotIn("datetime.now", source)


# --------------------------------------------------------------- joint mask ---


class JointMaskTests(unittest.TestCase):
    def test_empty_mask_is_refused(self):
        with self.assertRaises(ValueError):
            ceo.JointMask(())

    def test_duplicate_joint_is_refused(self):
        with self.assertRaises(ValueError):
            ceo.JointMask((1, 1))

    def test_out_of_range_and_non_integer_are_refused(self):
        with self.assertRaises(ValueError):
            ceo.JointMask((ceo.JOINT_ID_MAX + 1,))
        with self.assertRaises(ValueError):
            ceo.JointMask((-1,))
        with self.assertRaises(TypeError):
            ceo.JointMask((1.5,))
        with self.assertRaises(TypeError):
            ceo.JointMask((True,))

    def test_mask_normalises_order_and_reports_missing_joints(self):
        mask = ceo.JointMask((2, 1))
        self.assertEqual(mask.required_joints, (1, 2))
        self.assertEqual(mask.size, 2)
        self.assertTrue(mask.covers((0, 1, 2, 3)))
        self.assertFalse(mask.covers((0, 1)))
        self.assertEqual(mask.missing((0, 1)), (2,))
        self.assertEqual(mask.union(ceo.JointMask((3,))).required_joints,
                         (1, 2, 3))

    def test_bitmask_round_trips(self):
        mask = ceo.JointMask((0, 3))
        self.assertEqual(mask.as_bitmask(), 0b1001)

    def test_covers_is_false_for_unusable_input(self):
        mask = ceo.JointMask((1,))
        self.assertFalse(mask.covers(None))
        self.assertFalse(mask.covers(("a",)))


# ------------------------------------------------------------ injected clock ---


class InjectedClockTests(unittest.TestCase):
    def test_ticks_are_deterministic_and_monotonic(self):
        clock = ceo.InjectedClock(start_s=1.0, step_s=0.5)
        self.assertEqual(clock.now_s(), 1.0)
        self.assertEqual(clock.tick(), 1.5)
        self.assertEqual(clock.tick(0.25), 1.75)
        self.assertEqual(clock.ticks, 2)

    def test_clock_rejects_invalid_parameters(self):
        with self.assertRaises(ValueError):
            ceo.InjectedClock(start_s=float("nan"))
        with self.assertRaises(ValueError):
            ceo.InjectedClock(step_s=0.0)
        clock = ceo.InjectedClock()
        with self.assertRaises(ValueError):
            clock.tick(-1.0)

    def test_jump_to_can_inject_a_reset_and_reset_restores_start(self):
        clock = ceo.InjectedClock(start_s=0.0)
        clock.tick()
        clock.jump_to(-5.0)
        self.assertEqual(clock.now_s(), -5.0)
        clock.reset()
        self.assertEqual(clock.now_s(), 0.0)
        self.assertEqual(clock.ticks, 0)

    def test_advance_uses_the_injected_clock_not_a_wall_clock(self):
        clock = ceo.InjectedClock(start_s=0.0, step_s=DT)
        oracle = make_oracle(clock=clock)
        stamps = []
        for __ in range(4):
            stamps.append(oracle.advance(samples={IDX: smp(OUT)}).timestamp_s)
        self.assertEqual(stamps, [DT, 2 * DT, 3 * DT, 4 * DT])
        self.assertEqual(clock.ticks, 4)

    def test_advance_without_timestamp_or_clock_is_refused(self):
        oracle = make_oracle()
        with self.assertRaises(ValueError):
            oracle.advance(samples={IDX: smp(OUT)})


# -------------------------------------------------------------- eligibility ---


class EligibilityTests(unittest.TestCase):
    def test_geometry_bands_follow_the_configured_thresholds(self):
        config = ceo.Config()
        self.assertEqual(config.geometry_of(INSIDE), ceo.GEOMETRY_INSIDE)
        self.assertEqual(config.geometry_of(BAND), ceo.GEOMETRY_HYSTERESIS)
        self.assertEqual(config.geometry_of(OUT), ceo.GEOMETRY_OUTSIDE)
        self.assertEqual(config.geometry_of(None), ceo.GEOMETRY_UNKNOWN)

    def test_configuration_is_validated(self):
        with self.assertRaises(ValueError):
            ceo.Config(down_distance_m=0.02, up_distance_m=0.01)
        with self.assertRaises(ValueError):
            ceo.Config(down_debounce_frames=0)
        with self.assertRaises(ValueError):
            ceo.Config(separation_frames=0)
        with self.assertRaises(ValueError):
            ceo.Config(no_callback_timeout_s=0.0)

    def test_a_valid_sample_with_the_mask_held_is_eligible(self):
        oracle = make_oracle()
        decision = oracle.decide(*IDX, smp(INSIDE, object_id="table"), 0.0)
        self.assertTrue(decision.eligible)
        self.assertIsNone(decision.reason)
        self.assertTrue(decision.mask_satisfied)
        self.assertEqual(decision.geometry, ceo.GEOMETRY_INSIDE)
        self.assertEqual(decision.display, ceo.DISPLAY_LIVE)

    def test_missing_required_joint_makes_the_contact_ineligible(self):
        oracle = make_oracle()
        decision = oracle.decide(*IDX,
                                 smp(INSIDE, object_id="table",
                                     valid_joints=(3, 4)), 0.0)
        self.assertFalse(decision.eligible)
        self.assertEqual(decision.reason, ceo.REASON_REQUIRED_JOINT_INVALID)
        self.assertFalse(decision.mask_satisfied)
        # There is no earlier trustworthy pose to hold, so the display reports
        # NONE rather than pretending to hold something it never had.
        self.assertEqual(decision.display, ceo.DISPLAY_NONE)

    def test_an_untrustworthy_pose_holds_the_last_trustworthy_one(self):
        oracle = make_oracle()
        oracle.advance(0.0, {IDX: smp(INSIDE, object_id="table")})
        decision = oracle.decide(*IDX,
                                 smp(INSIDE, object_id="table",
                                     valid_joints=(3, 4)), DT)
        self.assertFalse(decision.eligible)
        self.assertEqual(decision.display, ceo.DISPLAY_HELD)
        # the held pose is the last trustworthy one, still inside the target
        self.assertEqual(decision.display_distance_m, INSIDE)

    def test_missing_sample_times_out_and_holds_the_display(self):
        oracle = make_oracle()
        oracle.advance(0.0, {IDX: smp(INSIDE, object_id="table")})
        outcome = oracle.advance(DT, {})
        decision = outcome.eligibility["right/Index"]
        self.assertFalse(decision.eligible)
        self.assertEqual(decision.reason, ceo.REASON_NO_CALLBACK_TIMEOUT)
        self.assertTrue(decision.timed_out)
        self.assertEqual(decision.display, ceo.DISPLAY_HELD)
        self.assertEqual(decision.display_distance_m, INSIDE)

    def test_arrival_age_can_time_out_a_frame_that_carries_a_sample(self):
        oracle = make_oracle()
        oracle.advance(0.0, {IDX: smp(OUT, object_id="table")})
        stale = smp(INSIDE, object_id="table", arrival_timestamp_s=-1.0)
        decision = oracle.decide(*IDX, stale, DT)
        self.assertFalse(decision.eligible)
        self.assertEqual(decision.reason, ceo.REASON_NO_CALLBACK_TIMEOUT)
        self.assertTrue(decision.timed_out)

    def test_invalid_sample_is_typed_differently_from_a_missing_one(self):
        oracle = make_oracle()
        decision = oracle.decide(*IDX, smp(INSIDE, object_id="table",
                                           valid=False), 0.0)
        self.assertEqual(decision.reason, ceo.REASON_INVALID_SAMPLE)

    def test_identity_is_required_to_open_and_the_switch_check_needs_an_open_contact(self):
        oracle = make_oracle()
        oracle.advance(0.0, {IDX: smp(OUT, object_id="table")})
        # A contact must be able to name what it is on, so an unidentified frame
        # can never open one, even though no contact is currently open.
        unidentified = oracle.decide(*IDX, smp(INSIDE, object_id=None), DT)
        self.assertFalse(unidentified.eligible)
        self.assertEqual(unidentified.reason, ceo.REASON_OBJECT_IDENTITY_LOST)
        # Changing the object id while NOTHING is open is not a switch: there is
        # no open contact whose identity could be contradicted.
        renamed = oracle.decide(*IDX, smp(INSIDE, object_id="other"), 2 * DT)
        self.assertTrue(renamed.eligible)
        self.assertIsNone(renamed.reason)

    def test_geometry_is_not_ineligibility(self):
        oracle = make_oracle()
        for distance in (OUT, BAND):
            decision = oracle.decide(*IDX, smp(distance, object_id="table"), 0.0)
            self.assertTrue(decision.eligible, distance)
            self.assertIsNotNone(decision.geometry)

    def test_boolean_eligible_helper_matches_decide(self):
        oracle = make_oracle()
        sample = smp(INSIDE, object_id="table")
        self.assertTrue(ceo.eligible(oracle, *IDX, sample, 0.0))
        self.assertTrue(oracle.eligible(*IDX, sample, 0.0))

    def test_module_level_advance_delegates(self):
        oracle = make_oracle()
        outcome = ceo.advance(oracle, 0.0, {IDX: smp(INSIDE, object_id="table")})
        self.assertEqual(outcome.frame_status, co.FRAME_ACCEPTED)

    def test_non_finite_distance_is_refused(self):
        with self.assertRaises(ValueError):
            smp(float("nan"))
        with self.assertRaises(ValueError):
            smp(float("inf"))

    def test_non_finite_timestamp_and_bad_keys_are_refused(self):
        oracle = make_oracle()
        with self.assertRaises(ValueError):
            oracle.advance(float("nan"), {})
        with self.assertRaises(ValueError):
            oracle.advance(0.0, {"right/Index": smp(INSIDE)})
        with self.assertRaises(TypeError):
            oracle.advance(0.0, {IDX: "not a sample"})
        with self.assertRaises(ValueError):
            oracle.advance(0.0, {("middle", "Index"): smp(INSIDE)})
        with self.assertRaises(ValueError):
            oracle.advance(0.0, {("right", "Pinky"): smp(INSIDE)})

    def test_a_malformed_frame_moves_nothing_not_even_the_clock(self):
        clock = ceo.InjectedClock(start_s=0.0, step_s=DT)
        oracle = make_oracle(clock=clock)
        oracle.advance(samples={IDX: smp(INSIDE, object_id="table")})
        before_ticks = clock.ticks
        before_trace = len(oracle.recorded_trace())
        before_events = len(oracle.recorded_events())
        corrupted = ceo._corrupt(smp(INSIDE, object_id="table"),
                                 distance_m=float("nan"))
        with self.assertRaises(ValueError):
            oracle.advance(samples={IDX: corrupted})
        self.assertEqual(clock.ticks, before_ticks)
        self.assertEqual(len(oracle.recorded_trace()), before_trace)
        self.assertEqual(len(oracle.recorded_events()), before_events)
        # and the clock is still exactly where the next frame should be
        outcome = oracle.advance(samples={IDX: smp(INSIDE, object_id="table")})
        self.assertEqual(outcome.frame_status, co.FRAME_ACCEPTED)
        self.assertEqual(outcome.timestamp_s, 2 * DT)


# ------------------------------------------------------------ episode grammar ---


class EpisodeGrammarTests(unittest.TestCase):
    def test_nominal_episode_has_one_terminal_and_a_confirmed_release(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, INSIDE, OUT, OUT, OUT])
        # Down on the second inside frame, Held while inside and during the
        # first (still undebounced) outside frame, then exactly one Up.
        self.assertEqual(kinds(events),
                         [co.EVENT_DOWN, co.EVENT_HELD, co.EVENT_HELD,
                          co.EVENT_UP])
        self.assertEqual(reasons(events), [ceo.TERMINAL_RELEASE_CONFIRMED])
        self.assertEqual(co.validate_event_stream(events), [])
        self.assertEqual(ceo.validate_eligibility_stream(events), [])

    def test_debounce_boundary_before_and_at_the_threshold(self):
        below = make_oracle()
        events = feed(below, [OUT, INSIDE, OUT, OUT])
        self.assertEqual(kinds(events), [])
        self.assertEqual(below.episode.events, [])

        at = make_oracle()
        events = feed(at, [OUT, INSIDE, INSIDE, OUT, OUT])
        self.assertEqual(kinds(events)[0], co.EVENT_DOWN)

    def test_exactly_one_terminal_per_down_across_a_contested_trace(self):
        specs = [OUT, INSIDE, INSIDE, INSIDE, OUT, OUT, INSIDE, INSIDE, OUT,
                 OUT, INSIDE, INSIDE, OUT, OUT]
        _result, metrics = metrics_for(to_trace(specs))
        self.assertLessEqual(metrics["max_terminals_per_down"], 1)
        self.assertEqual(metrics["duplicate_down"], 0)
        self.assertEqual(metrics["terminals_without_down"], 0)
        self.assertEqual(metrics["accepted_validator_violations"], 0)
        self.assertEqual(metrics["strict_validator_violations"], 0)

    def test_hysteresis_band_holds_the_episode_without_a_new_terminal(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, BAND, BAND, OUT, OUT])
        self.assertEqual([e.kind for e in events if e.is_terminal],
                         [co.EVENT_UP])
        # the two band frames keep the episode held and emit no terminal
        band_edges = [e for e in edges(events) if e.distance_m == BAND]
        self.assertEqual([e.kind for e in band_edges],
                         [co.EVENT_HELD, co.EVENT_HELD])
        self.assertEqual(reasons(events), [ceo.TERMINAL_RELEASE_CONFIRMED])

    def test_reversed_frame_is_typed_and_changes_nothing(self):
        oracle = make_oracle()
        feed(oracle, [OUT, INSIDE, INSIDE])
        events_before = list(oracle.episode.events)
        outcome = oracle.advance(0.0, {IDX: smp(INSIDE, object_id="table")})
        self.assertEqual(outcome.frame_status, co.FRAME_REVERSED)
        self.assertEqual(outcome.events, [])
        self.assertEqual(oracle.episode.events, events_before)

    def test_equal_timestamp_frames_are_accepted_but_cannot_duplicate_a_down(self):
        _result, metrics = metrics_for(
            to_trace([OUT, INSIDE, INSIDE, INSIDE, OUT, OUT]))
        self.assertEqual(metrics["duplicate_down"], 0)
        trace = [frame(0.0, {IDX: smp(OUT, object_id="table")}),
                 frame(DT, {IDX: smp(INSIDE, object_id="table")}),
                 frame(DT, {IDX: smp(INSIDE, object_id="table")}),
                 frame(2 * DT, {IDX: smp(INSIDE, object_id="table")}),
                 frame(3 * DT, {IDX: smp(OUT, object_id="table")}),
                 frame(4 * DT, {IDX: smp(OUT, object_id="table")})]
        _result, metrics = metrics_for(trace)
        self.assertEqual(metrics["event_counts"][co.EVENT_DOWN], 1)
        self.assertEqual(metrics["duplicate_down"], 0)

    def test_contact_mirror_can_be_switched_off(self):
        config = ceo.Config(emit_contact_mirror=False)
        oracle = ceo.ContactEligibilityOracle(config=config)
        oracle.set_joint_mask(*IDX, MASK)
        events = feed(oracle, [OUT, INSIDE, INSIDE])
        self.assertNotIn(co.EVENT_CONTACT, kinds(events))

    def test_event_sequence_numbers_strictly_increase(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, OUT, OUT])
        numbers = [e.sequence for e in events]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual(len(set(numbers)), len(numbers))


# ------------------------------------------------------- loss and recovery ---


class LossAndRecoveryTests(unittest.TestCase):
    def test_display_holds_an_inside_pose_after_nodrive_with_one_cancel(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, None, None, None])
        self.assertEqual([(e.kind, e.reason) for e in events if e.is_terminal],
                         [(co.EVENT_CANCEL, ceo.TERMINAL_NO_CALLBACK_TIMEOUT)])
        self.assertEqual(kinds(events).count(co.EVENT_CANCEL), 1)
        outcome = oracle.advance(20 * DT, {})
        decision = outcome.eligibility["right/Index"]
        self.assertEqual(decision.display, ceo.DISPLAY_HELD)
        # the held pose is still inside the target, yet contact is not eligible
        self.assertLessEqual(decision.display_distance_m,
                             oracle.config.down_distance_m)
        self.assertFalse(decision.eligible)

    def test_no_chain_continues_after_the_frozen_loss_cancellation(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, None, None, None])
        cancel_index = next(i for i, e in enumerate(events)
                            if e.kind == co.EVENT_CANCEL)
        after = events[cancel_index + 1:]
        self.assertEqual([e for e in after
                          if e.kind in (co.EVENT_HELD, co.EVENT_CONTACT)], [])
        self.assertEqual([e for e in after if e.kind == co.EVENT_UP], [])
        self.assertEqual([e for e in after if e.kind == co.EVENT_DOWN], [])
        self.assertEqual(oracle.active_channels(), {})

    def test_recovery_inside_the_target_does_not_auto_continue(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, None, INSIDE, INSIDE,
                               INSIDE])
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 1)
        self.assertEqual(kinds(events).count(co.EVENT_CANCEL), 1)
        self.assertEqual(oracle.active_channels(), {})

    def test_confirmed_separation_re_arms_the_channel(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, None, INSIDE, INSIDE,
                               OUT, OUT, INSIDE, INSIDE, OUT, OUT])
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 2)
        self.assertEqual(reasons(events),
                         [ceo.TERMINAL_NO_CALLBACK_TIMEOUT,
                          ceo.TERMINAL_RELEASE_CONFIRMED])
        _result, metrics = metrics_for(
            to_trace([OUT, INSIDE, INSIDE, None, INSIDE, INSIDE, OUT, OUT,
                      INSIDE, INSIDE, OUT, OUT]))
        self.assertEqual(metrics["auto_continuations"], 0)

    def test_switching_the_separation_precondition_off_reintroduces_continuation(self):
        config = ceo.Config(require_confirmed_separation=False)
        oracle = make_oracle(config=config)
        events = feed(oracle, [OUT, INSIDE, INSIDE, None, INSIDE, INSIDE])
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 2)
        self.assertGreater(oracle.episode.down_without_separation, 0)

    def test_one_hand_loss_does_not_disturb_the_other_hand(self):
        oracle = make_oracle(masks={IDX: MASK, LEFT: MASK})
        right = [OUT, INSIDE, INSIDE, None, None]
        left = [OUT, OUT, INSIDE, INSIDE, INSIDE]
        events = []
        for offset in range(5):
            samples = {}
            if right[offset] is not None:
                samples[IDX] = smp(right[offset], object_id="table")
            if left[offset] is not None:
                samples[LEFT] = smp(left[offset], object_id="table")
            events.extend(oracle.advance(offset * DT, samples).events)
        right_events = [e for e in events if (e.hand, e.finger) == IDX]
        left_events = [e for e in events if (e.hand, e.finger) == LEFT]
        self.assertEqual(reasons(right_events),
                         [ceo.TERMINAL_NO_CALLBACK_TIMEOUT])
        self.assertEqual(kinds(left_events).count(co.EVENT_UP), 0)
        self.assertEqual(kinds(left_events).count(co.EVENT_DOWN), 1)
        self.assertIn(co.EVENT_HELD, kinds(left_events))
        self.assertNotIn(co.EVENT_CANCEL, kinds(left_events))


# ------------------------------------------------------------------ identity ---


class IdentityTests(unittest.TestCase):
    def test_implicit_object_replacement_never_becomes_an_up(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE,
                               smp(INSIDE, object_id="shelf"),
                               smp(INSIDE, object_id="shelf")])
        self.assertEqual(reasons(events), [ceo.TERMINAL_OBJECT_SWITCH_UNKNOWN])
        self.assertEqual(kinds(events).count(co.EVENT_UP), 0)
        terminal = [e for e in events if e.is_terminal][0]
        # the terminal still names the object the Down was on
        self.assertEqual(terminal.object_id, "table")

    def test_a_confirmed_release_then_a_new_object_is_two_clean_episodes(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE, OUT, OUT,
                               smp(INSIDE, object_id="shelf"),
                               smp(INSIDE, object_id="shelf"),
                               smp(OUT, object_id="shelf"),
                               smp(OUT, object_id="shelf")])
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 2)
        self.assertEqual(reasons(events),
                         [ceo.TERMINAL_RELEASE_CONFIRMED,
                          ceo.TERMINAL_RELEASE_CONFIRMED])
        downs = [e for e in events if e.kind == co.EVENT_DOWN]
        self.assertEqual([e.object_id for e in downs], ["table", "shelf"])

    def test_losing_the_object_identity_is_typed_separately(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE,
                               smp(INSIDE, object_id=None)])
        self.assertEqual(reasons(events), [ceo.TERMINAL_OBJECT_IDENTITY_LOST])
        self.assertEqual(kinds(events).count(co.EVENT_UP), 0)

    def test_ignoring_identity_loses_both_typed_terminals(self):
        config = ceo.Config(identity_aware=False)
        for specs, expected in (([OUT, INSIDE, INSIDE,
                                  smp(INSIDE, object_id="shelf")],
                                 ceo.TERMINAL_OBJECT_SWITCH_UNKNOWN),
                                ([OUT, INSIDE, INSIDE,
                                  smp(INSIDE, object_id=None)],
                                 ceo.TERMINAL_OBJECT_IDENTITY_LOST)):
            _result, metrics = metrics_for(to_trace(specs), config=config)
            self.assertEqual(metrics["terminal_reasons"], {},
                             "identity_aware=False should drop {}".format(expected))


# ------------------------------------------------------------------ segment ---


class SegmentTests(unittest.TestCase):
    def test_segment_change_terminates_once_and_requires_separation_again(self):
        oracle = make_oracle()
        events = feed(oracle, [smp(OUT, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=1),
                               smp(INSIDE, object_id="table", segment_id=1),
                               smp(INSIDE, object_id="table", segment_id=1)])
        self.assertEqual(reasons(events), [ceo.TERMINAL_SEGMENT_RESET])
        self.assertEqual(kinds(events).count(co.EVENT_CANCEL), 1)
        # A segment reset is not a release: the channel must observe a fresh
        # separation before it may re-arm, so recovery inside cannot continue.
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 1)
        self.assertEqual(oracle.active_channels(), {})

    def test_segment_reset_followed_by_separation_re_arms(self):
        oracle = make_oracle()
        events = feed(oracle, [smp(OUT, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=0),
                               smp(INSIDE, object_id="table", segment_id=1),
                               smp(OUT, object_id="table", segment_id=1),
                               smp(OUT, object_id="table", segment_id=1),
                               smp(INSIDE, object_id="table", segment_id=1),
                               smp(INSIDE, object_id="table", segment_id=1),
                               smp(OUT, object_id="table", segment_id=1),
                               smp(OUT, object_id="table", segment_id=1)])
        self.assertEqual(kinds(events).count(co.EVENT_DOWN), 2)
        self.assertEqual(reasons(events),
                         [ceo.TERMINAL_SEGMENT_RESET,
                          ceo.TERMINAL_RELEASE_CONFIRMED])


# ------------------------------------------------------- validator adversary ---


class ValidatorAdversaryTests(unittest.TestCase):
    def test_accepted_validator_catches_planted_grammar_violations(self):
        duplicate_down = [contract_event(co.EVENT_DOWN, 1),
                          contract_event(co.EVENT_DOWN, 2)]
        self.assertTrue(co.validate_event_stream(duplicate_down))
        terminal_alone = [contract_event(co.EVENT_UP, 1,
                                         reason=ceo.TERMINAL_RELEASE_CONFIRMED)]
        self.assertTrue(co.validate_event_stream(terminal_alone))
        held_alone = [contract_event(co.EVENT_HELD, 1)]
        self.assertTrue(co.validate_event_stream(held_alone))
        never_terminated = [contract_event(co.EVENT_DOWN, 1)]
        self.assertTrue(co.validate_event_stream(never_terminated))
        ghost_mirror = [contract_event(co.EVENT_CONTACT, 1)]
        self.assertTrue(co.validate_event_stream(ghost_mirror))
        backwards = [contract_event(co.EVENT_DOWN, 2, timestamp_s=1.0),
                     contract_event(co.EVENT_UP, 1, timestamp_s=0.0,
                                    reason=ceo.TERMINAL_RELEASE_CONFIRMED)]
        self.assertTrue(co.validate_event_stream(backwards))

    def test_a_clean_planted_stream_has_no_violations(self):
        stream = [contract_event(co.EVENT_DOWN, 1),
                  contract_event(co.EVENT_HELD, 2),
                  contract_event(co.EVENT_UP, 3, timestamp_s=1.0,
                                 reason=ceo.TERMINAL_RELEASE_CONFIRMED)]
        self.assertEqual(co.validate_event_stream(stream), [])
        self.assertEqual(ceo.validate_eligibility_stream(stream), [])

    def test_strict_validator_catches_what_the_accepted_one_misses(self):
        unknown_reason = [contract_event(co.EVENT_DOWN, 1),
                          contract_event(co.EVENT_UP, 2,
                                         reason="SEPARATION_LOST")]
        self.assertEqual(co.validate_event_stream(unknown_reason), [])
        self.assertTrue(ceo.validate_eligibility_stream(unknown_reason))

        wrong_kind = [contract_event(co.EVENT_DOWN, 1),
                      contract_event(co.EVENT_UP, 2,
                                     reason=ceo.TERMINAL_OBJECT_SWITCH_UNKNOWN)]
        self.assertEqual(co.validate_event_stream(wrong_kind), [])
        self.assertTrue(ceo.validate_eligibility_stream(wrong_kind))

    def test_strict_validator_rejects_a_transient_terminal(self):
        stream = [contract_event(co.EVENT_DOWN, 1),
                  contract_event(co.EVENT_UP, 2, reason=None)]
        problems = ceo.validate_eligibility_stream(stream)
        self.assertTrue(problems)

    def test_expectation_checker_refuses_unknown_keys(self):
        _result, metrics = metrics_for(to_trace([OUT, INSIDE, INSIDE]))
        problems = ceo.check_expectation(metrics, {"display_held_frames": 1})
        self.assertTrue(any("unknown expectation key" in p for p in problems))
        self.assertIn("held_display_frames", ceo.KNOWN_EXPECTATION_KEYS)

    def test_every_scenario_expectation_key_is_known(self):
        for entry in ceo.scenario_matrix():
            for key in entry["expectation"]:
                self.assertIn(key, ceo.KNOWN_EXPECTATION_KEYS,
                              "{} uses {}".format(entry["case_id"], key))


# ----------------------------------------------------------------- baselines ---


class BaselineTests(unittest.TestCase):
    def test_naive_baseline_turns_a_lost_sample_into_an_ordinary_up(self):
        trace = to_trace([OUT, INSIDE, INSIDE, None, None])
        engine = ceo.NaiveThresholdBaseline(ceo.Config())
        result = ceo.run_trace(engine, trace, ceo.Config())
        _result, metrics = metrics_for(trace)
        naive = ceo.run_metrics(result, trace, {IDX: MASK}, ceo.Config())
        self.assertGreater(naive["up_without_release_evidence"], 0)
        self.assertEqual(metrics["up_without_release_evidence"], 0)

    def test_accepted_baseline_auto_continues_where_the_candidate_does_not(self):
        trace = to_trace([OUT, INSIDE, INSIDE, None, INSIDE, INSIDE])
        config = ceo.Config()
        accepted = ceo.run_trace(ceo.AcceptedOracleBaseline(config), trace, config)
        accepted_metrics = ceo.run_metrics(accepted, trace, {IDX: MASK}, config)
        _result, candidate_metrics = metrics_for(trace)
        self.assertGreater(accepted_metrics["auto_continuations"], 0)
        self.assertEqual(candidate_metrics["auto_continuations"], 0)
        self.assertGreater(accepted_metrics["event_counts"][co.EVENT_DOWN],
                           candidate_metrics["event_counts"][co.EVENT_DOWN])

    def test_accepted_baseline_leaves_a_contact_open_with_an_invalid_joint(self):
        trace = to_trace([OUT, INSIDE, INSIDE,
                          smp(INSIDE, valid_joints=(3, 4), object_id="table"),
                          smp(INSIDE, valid_joints=(3, 4), object_id="table")])
        config = ceo.Config()
        accepted = ceo.run_trace(ceo.AcceptedOracleBaseline(config), trace, config)
        accepted_metrics = ceo.run_metrics(accepted, trace, {IDX: MASK}, config)
        _result, candidate_metrics = metrics_for(trace)
        self.assertGreater(accepted_metrics["mask_violations"], 0)
        self.assertEqual(candidate_metrics["mask_violations"], 0)

    def test_baselines_declare_their_capabilities_honestly(self):
        self.assertFalse(ceo.AcceptedOracleBaseline.display_separation)
        self.assertFalse(ceo.AcceptedOracleBaseline.mask_aware)
        self.assertFalse(ceo.AcceptedOracleBaseline.timeout_aware)
        self.assertFalse(ceo.NaiveThresholdBaseline.separation_rearm)
        self.assertTrue(ceo.Config().mask_aware)

    def test_naive_baseline_display_is_live_whenever_a_sample_arrives(self):
        trace = to_trace([OUT, smp(INSIDE, valid_joints=(3, 4),
                                   object_id="table")])
        engine = ceo.NaiveThresholdBaseline(ceo.Config())
        result = ceo.run_trace(engine, trace, ceo.Config())
        self.assertEqual(result.per_frame[1]["channels"]["right/Index"]["display"],
                         ceo.DISPLAY_LIVE)


# ------------------------------------------------------------ mutation corpus ---


class MutationCorpusTests(unittest.TestCase):
    def setUp(self):
        self.scenario = scenario("nominal_release")
        self.trace = self.scenario["trace"]
        self.masks = self.scenario["masks"]
        self.config = ceo.Config()

    def test_inject_fault_refuses_an_unknown_family(self):
        with self.assertRaises(ValueError):
            ceo.inject_fault(self.trace, "TELEPORT")

    def test_inject_fault_never_mutates_the_input_trace(self):
        before = [list(f.keys()) for _t, f in self.trace]
        before_distances = [None if f.get(IDX) is None else f[IDX].distance_m
                            for _t, f in self.trace]
        ceo.inject_fault(self.trace, "NON_FINITE_DISTANCE", frame_index=2,
                         value=float("nan"))
        ceo.inject_fault(self.trace, "DROP_SAMPLE", frame_index=2)
        ceo.inject_fault(self.trace, "OBJECT_SWITCH_UNKNOWN", frame_index=3,
                         object_id="other")
        after = [list(f.keys()) for _t, f in self.trace]
        after_distances = [None if f.get(IDX) is None else f[IDX].distance_m
                           for _t, f in self.trace]
        self.assertEqual(before, after)
        self.assertEqual(before_distances, after_distances)

    def test_every_fault_family_is_represented_in_the_corpus(self):
        corpus = ceo.mutation_corpus(self.trace, masks=self.masks,
                                     config=self.config, count=128)
        families = {entry["family"] for entry in corpus}
        self.assertEqual(families, set(ceo.FAULT_FAMILIES))
        self.assertEqual(len(corpus), 128)

    def test_corpus_is_deterministic_and_detects_every_mutation(self):
        config = ceo.Config()
        first = ceo.evaluate_mutation_corpus(self.trace, self.masks, config,
                                            count=128, seed=ceo.DEFAULT_SEED)
        second = ceo.evaluate_mutation_corpus(self.trace, self.masks, config,
                                             count=128, seed=ceo.DEFAULT_SEED)
        self.assertEqual(first, second)
        self.assertGreaterEqual(first["total"], 128)
        self.assertGreaterEqual(first["detected"], 100)
        self.assertEqual(first["undetected"], [],
                         "undetected mutations would make the metric weak")
        self.assertEqual(first["detected"], first["total"])
        self.assertTrue(first["baseline_observable_sha256"])

    def test_every_family_detects_all_of_its_mutations(self):
        corpus = ceo.evaluate_mutation_corpus(self.trace, self.masks,
                                              ceo.Config(), count=128)
        for family, counts in corpus["by_family"].items():
            self.assertGreater(counts["total"], 0, family)
            self.assertEqual(counts["detected"], counts["total"], family)

    def test_a_different_seed_changes_the_corpus_but_not_the_verdict(self):
        config = ceo.Config()
        first = ceo.evaluate_mutation_corpus(self.trace, self.masks, config,
                                            count=128, seed=1)
        second = ceo.evaluate_mutation_corpus(self.trace, self.masks, config,
                                             count=128, seed=2)
        self.assertEqual(first["detected"], first["total"])
        self.assertEqual(second["detected"], second["total"])
        corpus_first = ceo.mutation_corpus(self.trace, masks=self.masks,
                                          config=config, count=128, seed=1)
        corpus_second = ceo.mutation_corpus(self.trace, masks=self.masks,
                                           config=config, count=128, seed=2)
        self.assertNotEqual([(e["family"], e["frame_index"]) for e in corpus_first],
                            [(e["family"], e["frame_index"]) for e in corpus_second])

    def test_a_non_finite_injection_is_detected_by_refusal(self):
        mutated = ceo.inject_fault(self.trace, "NON_FINITE_DISTANCE",
                                   frame_index=2, value=float("-inf"))
        with self.assertRaises(ValueError):
            ceo.run_trace(make_oracle(self.config, self.masks), mutated,
                          self.config)

    def test_mutations_are_restricted_to_consequential_frames(self):
        candidates = ceo._family_candidates(self.trace, self.masks,
                                           self.config, IDX)
        # frame 0 has no predecessor, so it can never host a reversal
        self.assertNotIn(0, candidates["REVERSED_TIMESTAMP"])
        # frames 3 and 4 are the ones with a contact already open
        self.assertTrue(all(index >= 2
                            for index in candidates["OBJECT_SWITCH_UNKNOWN"]))
        self.assertTrue(candidates["OBJECT_SWITCH_UNKNOWN"])


# ------------------------------------------------------------------ ablation ---


class AblationTests(unittest.TestCase):
    def setUp(self):
        self.scenarios = ceo.scenario_matrix()
        self.masks = self.scenarios[0]["masks"]
        self.ablations = ceo.ablation_matrix(self.scenarios, self.masks)

    def test_full_configuration_passes_every_scenario(self):
        self.assertEqual(self.ablations["full"]["totals"]["expectation_failures"], 0)

    def test_every_single_switch_ablation_changes_the_matrix(self):
        for name, entry in self.ablations["switches"].items():
            self.assertTrue(entry["meaningful"], name)
            self.assertTrue(entry["failing_cases"]
                            or entry["terminal_reason_delta"]
                            or any(entry["delta_vs_full"].values()), name)

    def test_specific_ablations_break_specific_scenarios(self):
        switches = self.ablations["switches"]
        self.assertIn("required_joint_invalid",
                      switches["mask_aware"]["failing_cases"])
        self.assertIn("object_switch_unknown",
                      switches["identity_aware"]["failing_cases"])
        self.assertIn("segment_reset",
                      switches["segment_aware"]["failing_cases"])
        self.assertIn("no_callback_timeout",
                      switches["timeout_aware"]["failing_cases"])
        self.assertIn("recover_inside_no_separation",
                      switches["require_confirmed_separation"]["failing_cases"])
        self.assertIn("required_joint_invalid",
                      switches["display_separation"]["failing_cases"])

    def test_mask_ablation_increases_mask_violations(self):
        self.assertGreater(
            self.ablations["switches"]["mask_aware"]["delta_vs_full"][
                "mask_violations"], 0)

    def test_separation_ablation_increases_auto_continuations(self):
        self.assertGreater(
            self.ablations["switches"]["require_confirmed_separation"][
                "delta_vs_full"]["auto_continuations"], 0)

    def test_ablation_configurations_are_one_switch_apart(self):
        full = dataclasses.asdict(ceo.Config())
        for name in self.ablations["switches"]:
            ablated = dataclasses.asdict(dataclasses.replace(ceo.Config(),
                                                            **{name: False}))
            differences = [key for key in full
                           if full[key] != ablated[key]]
            self.assertEqual(differences, [name])


# --------------------------------------------------- determinism invariance ---


class DeterminismAndInvarianceTests(unittest.TestCase):
    def test_two_runs_produce_identical_digests_and_bytes(self):
        first = ceo.build_summary()
        second = ceo.build_summary()
        self.assertEqual(ceo.canonical_json(first), ceo.canonical_json(second))

    def test_channel_insertion_order_does_not_change_the_stream(self):
        trace_a = [frame(0.0, {IDX: smp(OUT, object_id="table"),
                               LEFT: smp(OUT, object_id="table")}),
                   frame(DT, {IDX: smp(INSIDE, object_id="table"),
                              LEFT: smp(INSIDE, object_id="table")}),
                   frame(2 * DT, {IDX: smp(INSIDE, object_id="table"),
                                  LEFT: smp(INSIDE, object_id="table")}),
                   frame(3 * DT, {IDX: smp(OUT, object_id="table"),
                                  LEFT: smp(OUT, object_id="table")}),
                   frame(4 * DT, {IDX: smp(OUT, object_id="table"),
                                  LEFT: smp(OUT, object_id="table")})]
        trace_b = [(t, {key: value for key, value in reversed(list(f.items()))})
                   for t, f in trace_a]
        config = ceo.Config()
        masks = {IDX: MASK, LEFT: MASK}
        result_a = ceo.run_trace(make_oracle(config, masks), trace_a, config)
        result_b = ceo.run_trace(make_oracle(config, masks), trace_b, config)
        self.assertEqual(ceo.observable_digest(result_a),
                         ceo.observable_digest(result_b))
        self.assertEqual([e.sequence for e in result_a.events],
                         [e.sequence for e in result_b.events])
        self.assertEqual([(e.hand, e.finger) for e in result_a.events],
                         [(e.hand, e.finger) for e in result_b.events])
        # HANDS is ("left", "right"), so the left channel is always reported first
        self.assertEqual(result_a.events[0].hand, "left")

    def test_normal_velocity_is_recorded_but_never_changes_a_decision(self):
        config = ceo.Config()
        slow = [frame(t, {IDX: smp(d, object_id="table",
                                   normal_velocity_mps=0.0)})
                for t, d in zip((0.0, DT, 2 * DT, 3 * DT, 4 * DT, 5 * DT),
                                (OUT, INSIDE, INSIDE, OUT, OUT, OUT))]
        fast = [frame(t, {IDX: smp(d, object_id="table",
                                   normal_velocity_mps=99.0)})
                for t, d in zip((0.0, DT, 2 * DT, 3 * DT, 4 * DT, 5 * DT),
                                (OUT, INSIDE, INSIDE, OUT, OUT, OUT))]
        result_slow = ceo.run_trace(make_oracle(config), slow, config)
        result_fast = ceo.run_trace(make_oracle(config), fast, config)
        self.assertEqual(ceo.observable_digest(result_slow),
                         ceo.observable_digest(result_fast))
        self.assertEqual(result_slow.events[0].normal_velocity_mps, 0.0)
        self.assertEqual(result_fast.events[0].normal_velocity_mps, 99.0)

    def test_recorded_trace_round_trips_through_a_fresh_oracle(self):
        oracle = make_oracle()
        feed(oracle, [OUT, INSIDE, INSIDE, OUT, OUT])
        trace = oracle.recorded_trace()
        replay = ceo.run_trace(make_oracle(), trace, ceo.Config())
        self.assertEqual(ceo.event_stream_digest(replay.events),
                         ceo.event_stream_digest(oracle.recorded_events()))

    def test_reset_clears_events_and_recovers_the_first_sample_path(self):
        oracle = make_oracle()
        first = feed(oracle, [OUT, INSIDE, INSIDE, OUT, OUT])
        oracle.reset()
        self.assertEqual(oracle.recorded_events(), [])
        self.assertEqual(oracle.active_channels(), {})
        second = feed(oracle, [OUT, INSIDE, INSIDE, OUT, OUT])
        self.assertEqual(ceo.event_stream_digest(first),
                         ceo.event_stream_digest(second))

    def test_canonical_json_is_stable_and_ordered(self):
        payload = {"b": 1, "a": [2, 1]}
        self.assertEqual(ceo.canonical_json(payload),
                         ceo.canonical_json({"a": [2, 1], "b": 1}))
        self.assertTrue(ceo.canonical_json(payload).endswith("\n"))
        self.assertEqual(ceo.sha256_text("abc"),
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_rounding_refuses_non_finite_values(self):
        with self.assertRaises(ValueError):
            ceo._round(float("inf"))


# ---------------------------------------------------------------- provenance ---


class ProvenanceTests(unittest.TestCase):
    def test_measured_contact_stays_measured_when_it_ends_badly(self):
        oracle = make_oracle()
        events = feed(oracle, [smp(OUT, object_id="table",
                                   truth_grade=co.TRUTH_MEASURED),
                               smp(INSIDE, object_id="table",
                                   truth_grade=co.TRUTH_MEASURED),
                               smp(INSIDE, object_id="table",
                                   truth_grade=co.TRUTH_MEASURED),
                               None])
        downs = [e for e in events if e.kind == co.EVENT_DOWN]
        terminals = [e for e in events if e.is_terminal]
        self.assertEqual(downs[0].truth_grade, co.TRUTH_MEASURED)
        self.assertEqual(terminals[0].reason, ceo.TERMINAL_NO_CALLBACK_TIMEOUT)
        self.assertEqual(terminals[0].truth_grade, co.TRUTH_MEASURED)

    def test_unknown_truth_grade_is_refused(self):
        with self.assertRaises(ValueError):
            smp(INSIDE, truth_grade="PROBABLY_REAL")

    def test_down_always_names_its_object(self):
        oracle = make_oracle()
        events = feed(oracle, [OUT, INSIDE, INSIDE])
        down = [e for e in events if e.kind == co.EVENT_DOWN][0]
        self.assertIsNotNone(down.object_id)

    def test_sample_validation_covers_types_and_ranges(self):
        with self.assertRaises(TypeError):
            smp(INSIDE, segment_id=1.5)
        with self.assertRaises(ValueError):
            smp(INSIDE, segment_id=-1)
        with self.assertRaises(TypeError):
            smp(INSIDE, object_id=5)
        with self.assertRaises(ValueError):
            smp(INSIDE, object_id="")
        with self.assertRaises(TypeError):
            smp(INSIDE, valid_joints=[1, 2])
        with self.assertRaises(TypeError):
            smp(INSIDE, valid="yes")


# ------------------------------------------------------------ scenario matrix ---


class ScenarioMatrixTests(unittest.TestCase):
    def test_every_scenario_passes_with_clean_validators(self):
        for entry in ceo.scenario_matrix():
            run = ceo.run_scenario(entry)
            self.assertTrue(run["passed"], (entry["case_id"], run["problems"]))
            metrics = run["metrics"]
            self.assertEqual(metrics["accepted_validator_violations"], 0,
                             entry["case_id"])
            self.assertEqual(metrics["strict_validator_violations"], 0,
                             entry["case_id"])
            self.assertLessEqual(metrics["max_terminals_per_down"], 1,
                                 entry["case_id"])
            self.assertEqual(metrics["up_without_release_evidence"], 0,
                             entry["case_id"])
            self.assertEqual(metrics["auto_continuations"], 0,
                             entry["case_id"])

    def test_scenario_matrix_covers_the_required_review_tags(self):
        tags = set()
        for entry in ceo.scenario_matrix():
            tags.update(entry["tags"])
        for required in ("nominal", "loss", "timeout", "recovery",
                         "no_auto_continuation", "identity", "switch",
                         "unknown_release", "segment", "mask", "clock",
                         "invariance", "display_held", "debounce"):
            self.assertIn(required, tags)

    def test_scenario_ids_are_unique_and_traces_are_declared(self):
        matrix = ceo.scenario_matrix()
        ids = [entry["case_id"] for entry in matrix]
        self.assertEqual(len(ids), len(set(ids)))
        for entry in matrix:
            self.assertTrue(entry["trace"])
            self.assertTrue(entry["expectation"])
            self.assertTrue(entry["tags"])

    def test_every_scenario_trace_has_a_consequential_channel(self):
        for entry in ceo.scenario_matrix():
            channels = set()
            for _t, frame_map in entry["trace"]:
                channels.update(frame_map)
            self.assertTrue(channels, entry["case_id"])


# ------------------------------------------------------------ results artifact ---


class ResultsArtifactTests(unittest.TestCase):
    @property
    def path(self):
        return os.path.join(os.path.dirname(os.path.abspath(ceo.__file__)),
                            "results", "DS-H08-022.json")

    def test_committed_results_match_a_fresh_run_byte_for_byte(self):
        self.assertTrue(os.path.isfile(self.path),
                        "results artifact is missing: {}".format(self.path))
        with open(self.path, "r", encoding="utf-8") as handle:
            committed = handle.read()
        self.assertEqual(committed, ceo.canonical_json(ceo.build_summary()))

    def test_committed_results_declare_a_passing_gate(self):
        with open(self.path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["schema"], ceo.RESULTS_SCHEMA)
        self.assertEqual(payload["task"], "DS-H08-022")
        self.assertEqual(payload["gate"]["status"], "PASS")
        self.assertEqual(payload["mutation_corpus"]["detected"],
                         payload["mutation_corpus"]["total"])
        self.assertGreaterEqual(payload["mutation_corpus"]["detected"], 100)
        for check in payload["gate"]["checks"]:
            self.assertEqual(check["status"], "PASS", check["check"])

    def test_results_invariants_agree_with_the_gate(self):
        payload = ceo.build_summary()
        invariants = payload["invariants"]
        self.assertEqual(invariants["up_without_release_evidence"], 0)
        self.assertEqual(invariants["auto_continuations"], 0)
        self.assertEqual(invariants["mask_violations"], 0)
        self.assertEqual(invariants["display_contact_separation_violations"], 0)
        self.assertEqual(invariants["duplicate_down"], 0)
        self.assertLessEqual(invariants["max_terminals_per_down"], 1)

    def test_named_baselines_are_reported_with_capabilities(self):
        payload = ceo.build_summary()
        names = {entry["name"] for entry in payload["baselines"]}
        self.assertEqual(names, {"accepted_ds_h08_001", "naive_threshold"})
        for entry in payload["baselines"]:
            self.assertIn("capabilities", entry)
            self.assertIn("totals", entry)
            self.assertIn("per_case", entry)

    def test_module_hash_in_the_artifact_matches_the_module(self):
        payload = ceo.build_summary()
        self.assertEqual(payload["module_sha256"], ceo._module_sha256())
        self.assertRegex(payload["module_sha256"], r"^[0-9a-f]{64}$")

    def test_route_and_scope_statements_are_present_and_honest(self):
        payload = ceo.build_summary()
        self.assertEqual(payload["route"], "tencent-tokenhub/deepseek-v4.1-flash")
        self.assertIn("not H18 public ids", payload["units"]["joint_ids"])
        self.assertIn("no_callback_timeout_channel_frames",
                      payload["metric_definitions"])


# ------------------------------------------------------------------ cli ---


class CommandLineTests(unittest.TestCase):
    def test_cli_writes_the_artifact_deterministically(self):
        import shutil
        payload = ceo.build_summary()
        scratch = os.path.join(_REPO_ROOT, "_ds022_cli_scratch")
        try:
            target = os.path.join(scratch, "nested", "DS-H08-022.json")
            self.assertEqual(ceo.main(["--out", target, "--quiet"]), 0)
            with open(target, "r", encoding="utf-8") as handle:
                written = handle.read()
            self.assertEqual(written, ceo.canonical_json(payload))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def test_cli_returns_non_zero_when_the_gate_fails(self):
        original = ceo.build_summary

        def failing(seed=ceo.DEFAULT_SEED):
            payload = original(seed=seed)
            payload["gate"] = {"status": "FAIL", "checks": []}
            return payload

        ceo.build_summary = failing
        try:
            self.assertEqual(ceo.main(["--quiet"]), 1)
        finally:
            ceo.build_summary = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
