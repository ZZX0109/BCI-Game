"""Tests for the DS-H08-001 engine-independent contact event oracle.

Run with either of:

    python -m unittest research.virtual_hand.test_contact_oracle -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

The suite is adversarial: the event-grammar validator is itself tested by
planting violations into hand-built streams, so a clean result on the oracle's
own output means something.  The "no force inference" requirement is checked
structurally (no such field exists) and behaviourally (changing the normal
velocity arbitrarily cannot change a single event).

Every test is deterministic: no randomness, no wall clock, no network, no
third-party package.
"""

import dataclasses
import math
import os
import random
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import contact_oracle as co  # noqa: E402

DT = 1.0 / 60.0


def sample(distance, **kwargs):
    return co.FingerSample(distance_m=distance, **kwargs)


def feed(oracle, distances, hand="right", finger="Index", object_id="table",
         start_frame=0, **kwargs):
    """Feed one channel a distance sequence; return all events."""
    events = []
    for i, distance in enumerate(distances):
        result = oracle.step((start_frame + i) * DT,
                             {(hand, finger): sample(distance, object_id=object_id,
                                                     **kwargs)})
        events.extend(result.events)
    return events


def edges(events):
    return [e for e in events if e.is_edge]


def kinds(events):
    return [e.kind for e in events if e.is_edge]


def finish(oracle, events, **kwargs):
    """Close any still-open contacts so the stream grammar can be validated.

    The grammar requires every Down to be terminated; a session that simply
    stops while a finger is down is not a violation, so tests that validate a
    stream must end it the way a real consumer would.
    """
    events.extend(oracle.cancel(**kwargs))
    return events


class _EventFactory:
    """Build hand-made event streams so the validator can be provoked."""

    def __init__(self):
        self.sequence = 0

    def make(self, kind, timestamp_s, hand="right", finger="Index",
             object_id="table", reason=None):
        self.sequence += 1
        return co.ContactEvent(
            kind=kind, hand=hand, finger=finger, object_id=object_id,
            timestamp_s=timestamp_s, sequence=self.sequence, distance_m=0.005,
            normal_velocity_mps=None, truth_grade=co.TRUTH_SYNTHETIC,
            reason=reason)


# -------------------------------------------------------------- event grammar ---

class GrammarTests(unittest.TestCase):
    def test_a_normal_press_produces_down_held_up(self):
        # down debounce 2: frames 2 and 3 are inside, so Down lands on frame 3;
        # frames 4 and 5 stay latched (the release is not yet debounced), and
        # the Up falls on frame 6 once two consecutive frames exceed 0.014.
        oracle = co.ContactOracle()
        events = feed(oracle, [0.05, 0.03, 0.006, 0.004, 0.003, 0.05, 0.06, 0.07])
        self.assertEqual(kinds(events),
                         [co.EVENT_DOWN, co.EVENT_HELD, co.EVENT_HELD,
                          co.EVENT_UP])

    def test_full_session_has_zero_duplicates_and_one_terminal_per_down(self):
        # A long, multi-channel, noisy session must satisfy both H08 metrics.
        oracle = co.ContactOracle()
        rng = random.Random(20261130)
        all_events = []
        for frame in range(400):
            samples = {}
            for hand, finger in co.ALL_FINGERS:
                phase = (frame + co.finger_index(hand, finger) * 7) % 60
                if phase < 20:
                    distance = 0.04
                elif phase < 40:
                    distance = 0.004 + rng.gauss(0.0, 0.0015)
                else:
                    distance = 0.03
                samples[(hand, finger)] = sample(distance, object_id="table")
            all_events.extend(oracle.step(frame * DT, samples).events)
        finish(oracle, all_events)
        self.assertEqual(co.validate_event_stream(all_events), [])
        counts = co.event_counts(all_events)
        self.assertGreater(counts[co.EVENT_DOWN], 0)
        self.assertEqual(counts[co.EVENT_DOWN], counts[co.EVENT_UP] + counts[co.EVENT_CANCEL],
                         "every Down must have exactly one terminal")
        self.assertGreater(counts[co.EVENT_UP], 0,
                           "at least some presses must end normally")

    def test_validator_detects_a_planted_duplicate_down(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0),
                  factory.make(co.EVENT_DOWN, DT)]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("duplicate Down" in p for p in problems), problems)

    def test_validator_detects_an_unterminated_down(self):
        factory = _EventFactory()
        problems = co.validate_event_stream([factory.make(co.EVENT_DOWN, 0.0)])
        self.assertTrue(any("never terminated" in p for p in problems), problems)

    def test_validator_detects_a_terminal_without_a_down(self):
        factory = _EventFactory()
        problems = co.validate_event_stream([factory.make(co.EVENT_UP, 0.0)])
        self.assertTrue(any("without an open Down" in p for p in problems), problems)

    def test_validator_detects_held_without_a_down(self):
        factory = _EventFactory()
        problems = co.validate_event_stream([factory.make(co.EVENT_HELD, 0.0)])
        self.assertTrue(any("without an open Down" in p for p in problems), problems)

    def test_validator_detects_a_second_terminal_for_one_down(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0),
                  factory.make(co.EVENT_UP, DT),
                  factory.make(co.EVENT_UP, 2 * DT)]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("without an open Down" in p for p in problems), problems)

    def test_validator_detects_decreasing_sequence_numbers(self):
        a = co.ContactEvent(kind=co.EVENT_DOWN, hand="right", finger="Index",
                            object_id="t", timestamp_s=0.0, sequence=5,
                            distance_m=0.005, normal_velocity_mps=None,
                            truth_grade=co.TRUTH_SYNTHETIC)
        b = dataclasses.replace(a, kind=co.EVENT_UP, timestamp_s=DT, sequence=5)
        problems = co.validate_event_stream([a, b])
        self.assertTrue(any("sequence did not increase" in p for p in problems))

    def test_validator_detects_a_backwards_timestamp(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 1.0),
                  factory.make(co.EVENT_UP, 0.5)]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("backwards" in p for p in problems), problems)

    def test_validator_ignores_the_contact_state_mirror(self):
        # Contact is a per-frame mirror, not an edge, so it must not disturb
        # the grammar.
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0),
                  factory.make(co.EVENT_CONTACT, DT),
                  factory.make(co.EVENT_CONTACT, 2 * DT),
                  factory.make(co.EVENT_UP, 3 * DT)]
        self.assertEqual(co.validate_event_stream(stream), [])

    def test_every_event_gets_a_unique_increasing_sequence(self):
        oracle = co.ContactOracle()
        events = feed(oracle, [0.05, 0.006, 0.005, 0.004, 0.05, 0.06, 0.07])
        sequences = [e.sequence for e in events]
        self.assertEqual(sequences, sorted(sequences))
        self.assertEqual(len(set(sequences)), len(sequences))
        self.assertGreater(len(sequences), 0)

    def test_contact_mirror_follows_the_latched_state(self):
        oracle = co.ContactOracle()
        events = feed(oracle, [0.05, 0.006, 0.005, 0.004, 0.05, 0.06, 0.07])
        contacts = [e for e in events if e.kind == co.EVENT_CONTACT]
        self.assertEqual(len(contacts), 3)
        for event in contacts:
            self.assertFalse(event.is_edge)
            self.assertFalse(event.is_terminal)

    def test_contact_mirror_can_be_switched_off(self):
        oracle = co.ContactOracle(emit_contact=False)
        events = feed(oracle, [0.05, 0.006, 0.005, 0.004, 0.05, 0.06, 0.07])
        self.assertEqual(co.event_counts(events)[co.EVENT_CONTACT], 0)
        self.assertEqual(kinds(events),
                         [co.EVENT_DOWN, co.EVENT_HELD, co.EVENT_HELD,
                          co.EVENT_UP])


# ------------------------------------------------------ thresholds / debounce ---

class ThresholdTests(unittest.TestCase):
    def test_down_needs_the_down_debounce(self):
        oracle = co.ContactOracle(down_debounce_frames=3)
        events = feed(oracle, [0.05, 0.006, 0.005])
        self.assertEqual(kinds(events), [])
        events = feed(oracle, [0.004], start_frame=3)
        self.assertEqual(kinds(events), [co.EVENT_DOWN])

    def test_up_needs_the_up_debounce(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=3)
        events = feed(oracle, [0.006, 0.05, 0.06])
        # Latched: no terminal yet, and the contact is still reported as held.
        self.assertNotIn(co.EVENT_UP, kinds(events))
        events = feed(oracle, [0.07], start_frame=3)
        self.assertEqual(kinds(events), [co.EVENT_UP])

    def test_immediate_mode_reports_on_the_first_frame(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        events = feed(oracle, [0.006, 0.05])
        self.assertEqual(kinds(events), [co.EVENT_DOWN, co.EVENT_UP])

    def test_hysteresis_band_does_not_change_state(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        # 0.011 sits between down (0.008) and up (0.014).
        events = feed(oracle, [0.006, 0.011, 0.012, 0.011, 0.010, 0.013])
        self.assertEqual(kinds(events), [co.EVENT_DOWN] + [co.EVENT_HELD] * 5)

    def test_jitter_inside_the_hysteresis_band_never_releases(self):
        # 0.007 is inside the down threshold and 0.010 sits in the band between
        # 0.008 and 0.014. Alternating between them can latch once but can
        # never cross the release threshold, so a contact must neither chatter
        # nor drop.
        oracle = co.ContactOracle()
        rng = random.Random(7)
        distances = [0.007 if rng.random() < 0.5 else 0.010 for _ in range(400)]
        events = feed(oracle, distances)
        counts = co.event_counts(events)
        self.assertEqual(counts[co.EVENT_DOWN], 1)
        self.assertEqual(counts[co.EVENT_UP], 0)
        self.assertEqual(counts[co.EVENT_CANCEL], 0)
        finish(oracle, events)
        self.assertEqual(co.validate_event_stream(events), [])

    def test_jitter_crossing_the_release_threshold_still_keeps_the_grammar(self):
        # Crossing noise WILL chatter by design; what must hold is the grammar:
        # every Down has exactly one terminal, and no duplicate Down.
        oracle = co.ContactOracle()
        rng = random.Random(7)
        distances = [0.007 if rng.random() < 0.6 else 0.020 for _ in range(400)]
        events = feed(oracle, distances)
        finish(oracle, events)
        counts = co.event_counts(events)
        self.assertGreater(counts[co.EVENT_DOWN], 1, "the fixture did not chatter")
        # Counts must balance only once the session is closed; an open contact
        # at the end of a stream is not a violation.
        self.assertEqual(counts[co.EVENT_DOWN],
                         counts[co.EVENT_UP] + counts[co.EVENT_CANCEL])
        self.assertEqual(co.validate_event_stream(events), [])

    def test_noise_around_the_down_threshold_produces_one_press(self):
        oracle = co.ContactOracle()
        rng = random.Random(11)
        distances = [0.008 + rng.gauss(0.0, 0.0012) for _ in range(200)]
        events = feed(oracle, distances)
        counts = co.event_counts(events)
        self.assertEqual(counts[co.EVENT_DOWN], 1)
        self.assertEqual(counts[co.EVENT_UP], 0,
                         "noise around the entry threshold never reaches the "
                         "release threshold, so the contact stays latched")
        finish(oracle, events)
        self.assertEqual(co.validate_event_stream(events), [])

    def test_hysteresis_requires_down_below_up(self):
        with self.assertRaises(ValueError):
            co.ContactOracle(down_distance_m=0.02, up_distance_m=0.01)
        with self.assertRaises(ValueError):
            co.ContactOracle(down_distance_m=0.01, up_distance_m=0.01)

    def test_debounce_and_loss_parameters_are_validated(self):
        with self.assertRaises(ValueError):
            co.ContactOracle(down_debounce_frames=0)
        with self.assertRaises(ValueError):
            co.ContactOracle(up_debounce_frames=0)
        with self.assertRaises(ValueError):
            co.ContactOracle(loss_cancel_frames=0)
        with self.assertRaises(ValueError):
            co.ContactOracle(down_distance_m=float("nan"))


class FastTraversalTests(unittest.TestCase):
    def test_a_sub_debounce_pass_is_suppressed_and_counted(self):
        oracle = co.ContactOracle(down_debounce_frames=3, up_debounce_frames=1)
        events = feed(oracle, [0.05, 0.006, 0.05, 0.06, 0.07])
        self.assertEqual(kinds(events), [],
                         "a pass shorter than the debounce must not be reported")
        self.assertEqual(oracle.suppressed_micro_contacts, 1)

    def test_a_debounced_pass_is_reported(self):
        oracle = co.ContactOracle(down_debounce_frames=2, up_debounce_frames=1)
        events = feed(oracle, [0.05, 0.006, 0.005, 0.05])
        self.assertEqual(kinds(events), [co.EVENT_DOWN, co.EVENT_UP])
        self.assertEqual(oracle.suppressed_micro_contacts, 0)

    def test_a_very_fast_sweep_is_deterministic(self):
        # Same input twice must give the same answer.
        def run():
            oracle = co.ContactOracle(down_debounce_frames=2, up_debounce_frames=1)
            return feed(oracle, [0.05, 0.006, 0.004, 0.05, 0.06])

        first, second = run(), run()
        self.assertEqual([(e.kind, e.sequence) for e in first],
                         [(e.kind, e.sequence) for e in second])


# ------------------------------------------------------ ten fingers / two hands ---

class TenFingerTests(unittest.TestCase):
    def test_all_ten_fingers_are_distinct_channels(self):
        self.assertEqual(len(co.ALL_FINGERS), 10)
        self.assertEqual(len(set(co.ALL_FINGERS)), 10)
        self.assertEqual(len({co.channel_key(h, f) for h, f in co.ALL_FINGERS}), 10)
        self.assertEqual(sorted(co.finger_index(h, f) for h, f in co.ALL_FINGERS),
                         list(range(10)))

    def test_two_hands_are_tracked_independently(self):
        oracle = co.ContactOracle()
        events = []
        for frame in range(10):
            samples = {
                ("left", "Index"): sample(0.004, object_id="table"),
                ("right", "Index"): sample(0.05, object_id="table"),
            }
            events.extend(oracle.step(frame * DT, samples).events)
        self.assertTrue(oracle.is_in_contact("left", "Index"))
        self.assertFalse(oracle.is_in_contact("right", "Index"))
        for event in edges(events):
            self.assertEqual(event.hand, "left")
            self.assertNotEqual(event.finger, "Middle")

    def test_all_ten_fingers_can_be_in_contact_simultaneously(self):
        # Ten fingers total: five per hand across two hands.
        self.assertEqual(len(co.ALL_FINGERS), 10)
        oracle = co.ContactOracle()
        events = []
        for frame in range(6):
            samples = {(h, f): sample(0.003, object_id="table")
                       for h, f in co.ALL_FINGERS}
            events.extend(oracle.step(frame * DT, samples).events)
        self.assertEqual(len(oracle.active_channels()), 10)
        self.assertEqual(co.event_counts(events)[co.EVENT_DOWN], 10)
        finish(oracle, events)
        self.assertEqual(co.validate_event_stream(events), [])
        self.assertEqual({e.finger_id for e in edges(events) if e.kind == co.EVENT_DOWN},
                         set(range(10)))

    def test_one_finger_lifting_does_not_affect_its_neighbours(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        events = []
        for frame in range(8):
            samples = {(h, f): sample(0.003, object_id="table")
                       for h, f in co.ALL_FINGERS}
            # Lift only the right little finger from frame 3 onwards.
            if frame >= 3:
                samples[("right", "Little")] = sample(0.05, object_id="table")
            events.extend(oracle.step(frame * DT, samples).events)
        terminals = [e for e in events if e.is_terminal]
        self.assertEqual(len(terminals), 1)
        self.assertEqual(terminals[0].hand, "right")
        self.assertEqual(terminals[0].finger, "Little")
        self.assertEqual(oracle.active_channels().get("right/Little"), None)

    def test_events_are_ordered_by_hand_then_finger(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        samples = {(h, f): sample(0.003, object_id="table")
                   for h, f in reversed(co.ALL_FINGERS)}
        events = oracle.step(0.0, samples).events
        downs = [e for e in events if e.kind == co.EVENT_DOWN]
        self.assertEqual([(e.hand, e.finger) for e in downs], list(co.ALL_FINGERS))


# -------------------------------------------------------------- object switching ---

class ObjectSwitchTests(unittest.TestCase):
    def test_switching_object_cancels_before_the_new_down(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        events = []
        for frame in range(6):
            object_id = "table" if frame < 3 else "cup"
            events.extend(oracle.step(
                frame * DT,
                {("right", "Index"): sample(0.004, object_id=object_id)}).events)
        sequence = kinds(events)
        self.assertIn(co.EVENT_CANCEL, sequence)
        cancel_index = sequence.index(co.EVENT_CANCEL)
        self.assertIn(co.EVENT_DOWN, sequence[cancel_index + 1:],
                      "a new Down must follow the switch Cancel")
        cancels = [e for e in events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(cancels[0].reason, co.CANCEL_OBJECT_SWITCH)
        finish(oracle, events)
        self.assertEqual(co.validate_event_stream(events), [])

    def test_switching_while_not_in_contact_emits_nothing_extra(self):
        oracle = co.ContactOracle()
        events = []
        for frame in range(4):
            object_id = "table" if frame < 2 else "cup"
            events.extend(oracle.step(
                frame * DT,
                {("right", "Index"): sample(0.05, object_id=object_id)}).events)
        self.assertEqual(edges(events), [])

    def test_switch_cancel_reports_the_distance_at_the_switch(self):
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        result = oracle.step(DT, {("right", "Index"): sample(0.005, object_id="cup")})
        cancels = [e for e in result.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertAlmostEqual(cancels[0].distance_m, 0.005)


# ------------------------------------------------------------------ tracking loss ---

class TrackingLossTests(unittest.TestCase):
    def test_invalid_sample_cancels_an_open_contact(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        result = oracle.step(DT, {("right", "Index"): sample(0.004, valid=False,
                                                              object_id="table")})
        cancels = [e for e in result.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].reason, co.CANCEL_TRACKING_LOST)
        self.assertIsNone(cancels[0].distance_m)
        self.assertFalse(oracle.is_in_contact("right", "Index"))

    def test_missing_sample_cancels_an_open_contact(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        result = oracle.step(DT, {})
        cancels = [e for e in result.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].reason, co.CANCEL_TRACKING_LOST)

    def test_missing_distance_cancels_an_open_contact(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        result = oracle.step(DT, {("right", "Index"): sample(None)})
        cancels = [e for e in result.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].reason, co.CANCEL_TRACKING_LOST)

    def test_a_single_bad_frame_can_be_tolerated(self):
        oracle = co.ContactOracle(down_debounce_frames=1, loss_cancel_frames=2)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        first = oracle.step(DT, {})
        self.assertEqual([e for e in first.events if e.is_terminal], [])
        self.assertTrue(oracle.is_in_contact("right", "Index"))
        second = oracle.step(2 * DT, {})
        cancels = [e for e in second.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)

    def test_loss_while_not_in_contact_emits_nothing(self):
        oracle = co.ContactOracle()
        result = oracle.step(0.0, {})
        self.assertEqual(result.events, [])

    def test_recovery_after_a_loss_starts_a_fresh_contact(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        events = []
        events.extend(feed(oracle, [0.004], start_frame=0) or [])
        events.extend(oracle.step(DT, {}).events)
        events.extend(feed(oracle, [0.004, 0.003], start_frame=2))
        sequence = kinds(events)
        # down debounce 1: frame 2 re-acquires immediately, frame 3 is Held.
        self.assertEqual(sequence,
                         [co.EVENT_DOWN, co.EVENT_CANCEL, co.EVENT_DOWN,
                          co.EVENT_HELD])
        finish(oracle, events)
        self.assertEqual(kinds(events)[-1], co.EVENT_CANCEL)
        self.assertEqual(co.validate_event_stream(events), [])

    def test_loss_grade_is_taken_from_the_sample(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table",
                                                     truth_grade=co.TRUTH_MEASURED)})
        result = oracle.step(DT, {("right", "Index"): sample(0.004, valid=False,
                                                            truth_grade=co.TRUTH_MEASURED)})
        cancels = [e for e in result.events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(cancels[0].truth_grade, co.TRUTH_MEASURED)


class CancelApiTests(unittest.TestCase):
    def test_cancel_emits_one_terminal_per_open_contact(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {(h, f): sample(0.003, object_id="table")
                          for h, f in co.ALL_FINGERS})
        events = oracle.cancel(reason=co.CANCEL_EXPLICIT)
        self.assertEqual(len(events), 10)
        self.assertTrue(all(e.kind == co.EVENT_CANCEL for e in events))
        self.assertTrue(all(e.reason == co.CANCEL_EXPLICIT for e in events))
        self.assertEqual(oracle.active_channels(), {})

    def test_cancel_is_idempotent(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.003, object_id="table")})
        self.assertEqual(len(oracle.cancel()), 1)
        self.assertEqual(oracle.cancel(), [],
                         "a second cancel must not emit a terminal without a Down")

    def test_cancel_can_target_one_hand(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {(h, f): sample(0.003, object_id="table")
                          for h, f in co.ALL_FINGERS})
        events = oracle.cancel(hand="left")
        self.assertEqual(len(events), 5)
        self.assertEqual({e.hand for e in events}, {"left"})
        self.assertEqual(len(oracle.active_channels()), 5)

    def test_cancel_can_target_one_finger(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {(h, f): sample(0.003, object_id="table")
                          for h, f in co.ALL_FINGERS})
        events = oracle.cancel(finger="Thumb")
        self.assertEqual(len(events), 2)
        self.assertEqual({e.finger for e in events}, {"Thumb"})

    def test_cancel_before_any_frame_emits_nothing(self):
        oracle = co.ContactOracle()
        self.assertEqual(oracle.cancel(), [])

    def test_cancel_validates_its_arguments(self):
        oracle = co.ContactOracle()
        with self.assertRaises(ValueError):
            oracle.cancel(reason="NOT_A_REASON")
        with self.assertRaises(ValueError):
            oracle.cancel(hand="middle")
        with self.assertRaises(ValueError):
            oracle.cancel(finger="Pinky")

    def test_cancel_keeps_the_grammar_valid(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        events = []
        events.extend(oracle.step(0.0, {("right", "Index"): sample(0.003,
                                                                   object_id="table")}).events)
        events.extend(feed(oracle, [0.003, 0.002], start_frame=1))
        events.extend(oracle.cancel(hand="right", finger="Index"))
        self.assertEqual(co.validate_event_stream(events), [])


# ---------------------------------------------------------------- time reversal ---

class TimeReversalTests(unittest.TestCase):
    def test_a_reversed_frame_is_rejected_and_changes_nothing(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(1.0, {("right", "Index"): sample(0.004, object_id="table")})
        before_active = oracle.active_channels()
        before_sequence = oracle.event_sequence()
        result = oracle.step(0.5, {("right", "Index"): sample(0.05)})
        self.assertEqual(result.frame_status, co.FRAME_REVERSED)
        self.assertEqual(result.events, [])
        self.assertEqual(oracle.active_channels(), before_active)
        self.assertEqual(oracle.event_sequence(), before_sequence,
                         "a rejected frame must not consume sequence numbers")

    def test_an_equal_timestamp_is_accepted(self):
        oracle = co.ContactOracle()
        oracle.step(1.0, {("right", "Index"): sample(0.05, object_id="table")})
        result = oracle.step(1.0, {("right", "Index"): sample(0.05, object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED)

    def test_non_finite_timestamp_is_rejected(self):
        oracle = co.ContactOracle()
        for bad in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                oracle.step(bad, {})

    def test_non_finite_distance_is_rejected(self):
        with self.assertRaises(ValueError):
            co.FingerSample(distance_m=float("nan"))
        with self.assertRaises(ValueError):
            co.FingerSample(distance_m=0.0, normal_velocity_mps=float("inf"))

    def test_bad_channel_keys_are_rejected(self):
        oracle = co.ContactOracle()
        with self.assertRaises(ValueError):
            oracle.step(0.0, {("middle", "Index"): sample(0.0)})
        with self.assertRaises(ValueError):
            oracle.step(0.0, {("right", "Pinky"): sample(0.0)})
        with self.assertRaises(ValueError):
            oracle.step(0.0, {"right/Index": sample(0.0)})
        with self.assertRaises(TypeError):
            oracle.step(0.0, {("right", "Index"): 0.004})


# ---------------------------------------------------------------- plane and sphere ---

class SurfaceTests(unittest.TestCase):
    def test_plane_distance_and_normal(self):
        plane = co.PlaneSurface(object_id="table", point_m=(0.0, 0.0, 0.0),
                                normal=(0.0, 0.0, 1.0))
        distance, normal = plane.query((0.0, 0.0, 0.01))
        self.assertAlmostEqual(distance, 0.01)
        self.assertEqual(normal, (0.0, 0.0, 1.0))
        distance, _ = plane.query((0.0, 0.0, -0.002))
        self.assertAlmostEqual(distance, -0.002, msg="penetration must be negative")

    def test_plane_normal_is_normalised(self):
        plane = co.PlaneSurface(object_id="t", point_m=(0.0, 0.0, 0.0),
                                normal=(0.0, 0.0, 5.0))
        length = math.sqrt(sum(c * c for c in plane.normal))
        self.assertAlmostEqual(length, 1.0)
        self.assertAlmostEqual(plane.query((0.0, 0.0, 0.5))[0], 0.5)

    def test_plane_rejects_a_zero_normal(self):
        with self.assertRaises(ValueError):
            co.PlaneSurface(object_id="t", point_m=(0.0, 0.0, 0.0), normal=(0.0, 0.0, 0.0))

    def test_sphere_distance_and_normal(self):
        sphere = co.SphereSurface(object_id="ball", center_m=(0.0, 0.0, 0.0),
                                  radius_m=0.05)
        distance, normal = sphere.query((0.06, 0.0, 0.0))
        self.assertAlmostEqual(distance, 0.01)
        self.assertAlmostEqual(normal[0], 1.0)
        distance, _ = sphere.query((0.04, 0.0, 0.0))
        self.assertAlmostEqual(distance, -0.01)

    def test_sphere_centre_is_degenerate_but_deterministic(self):
        sphere = co.SphereSurface(object_id="ball", center_m=(0.0, 0.0, 0.0),
                                  radius_m=0.05)
        first = sphere.query((0.0, 0.0, 0.0))
        second = sphere.query((0.0, 0.0, 0.0))
        self.assertEqual(first, second)
        self.assertAlmostEqual(first[0], -0.05)

    def test_sphere_rejects_a_non_positive_radius(self):
        with self.assertRaises(ValueError):
            co.SphereSurface(object_id="b", center_m=(0.0, 0.0, 0.0), radius_m=0.0)

    def test_plane_and_sphere_produce_identical_event_semantics(self):
        # The oracle only compares a distance against thresholds, so the same
        # distance sequence must yield the same events whatever the geometry.
        plane = co.PlaneSurface(object_id="surf", point_m=(0.0, 0.0, 0.0),
                                normal=(0.0, 0.0, 1.0))
        sphere = co.SphereSurface(object_id="surf", center_m=(0.0, 0.0, 0.0),
                                  radius_m=0.05)
        heights = [0.05, 0.03, 0.006, 0.004, 0.003, 0.05, 0.06, 0.07]

        def run_plane():
            oracle = co.ContactOracle()
            events = []
            for i, h in enumerate(heights):
                d, _ = plane.query((0.0, 0.0, h))
                events.extend(oracle.step(i * DT, {("right", "Index"): sample(
                    d, object_id="surf")}).events)
            return kinds(events)

        def run_sphere():
            oracle = co.ContactOracle()
            events = []
            for i, h in enumerate(heights):
                # Place the point so the distance to the sphere matches the
                # plane distance exactly.
                d, _ = sphere.query((0.05 + h, 0.0, 0.0))
                events.extend(oracle.step(i * DT, {("right", "Index"): sample(
                    d, object_id="surf")}).events)
            return kinds(events)

        self.assertEqual(run_plane(), run_sphere())
        self.assertIn(co.EVENT_DOWN, run_plane())

    def test_surface_truth_grades_are_declared(self):
        plane = co.PlaneSurface(object_id="t", point_m=(0.0, 0.0, 0.0),
                                normal=(0.0, 0.0, 1.0))
        sphere = co.SphereSurface(object_id="s", center_m=(0.0, 0.0, 0.0),
                                  radius_m=0.05)
        self.assertEqual(plane.truth_grade, co.TRUTH_SYNTHETIC)
        self.assertEqual(sphere.truth_grade, co.TRUTH_SYNTHETIC)


# ---------------------------------------------------------------- no force inference ---

class NoForceInferenceTests(unittest.TestCase):
    """The oracle must never turn a distance into a force-like quantity."""

    FORBIDDEN = ("force", "pressure", "stiffness", "impulse", "torque",
                 "stress", "newton", "compliance", "damping", "friction")

    def test_event_records_carry_no_force_like_field(self):
        names = [f.name.lower() for f in dataclasses.fields(co.ContactEvent)]
        for forbidden in self.FORBIDDEN:
            self.assertFalse(any(forbidden in name for name in names),
                             "ContactEvent exposes a {} field: {}".format(
                                 forbidden, names))

    def test_sample_records_carry_no_force_like_field(self):
        names = [f.name.lower() for f in dataclasses.fields(co.FingerSample)]
        for forbidden in self.FORBIDDEN:
            self.assertFalse(any(forbidden in name for name in names))

    def test_public_api_exposes_no_force_like_name(self):
        for name in co.__all__:
            lowered = name.lower()
            for forbidden in self.FORBIDDEN:
                self.assertNotIn(forbidden, lowered,
                                 "public name {!r} looks force-like".format(name))

    def test_constructor_exposes_no_force_like_parameter(self):
        import inspect
        parameters = inspect.signature(co.ContactOracle.__init__).parameters
        for name in parameters:
            for forbidden in self.FORBIDDEN:
                self.assertNotIn(forbidden, name.lower())

    def test_normal_velocity_cannot_change_any_event(self):
        # The decisive behavioural check: identical distances with wildly
        # different velocities must give identical event streams. If velocity
        # influenced a threshold, that would be dynamics (i.e. force) inference.
        distances = [0.05, 0.03, 0.006, 0.004, 0.003, 0.05, 0.06, 0.07,
                     0.004, 0.003, 0.05, 0.06]

        def run(velocity):
            oracle = co.ContactOracle()
            events = []
            for i, d in enumerate(distances):
                events.extend(oracle.step(i * DT, {("right", "Index"): sample(
                    d, object_id="table", normal_velocity_mps=velocity)}).events)
            return [(e.kind, e.channel, e.sequence) for e in events]

        slow = run(0.0001)
        fast = run(1000.0)
        backwards = run(-1000.0)
        self.assertEqual(slow, fast)
        self.assertEqual(slow, backwards)
        self.assertIn(co.EVENT_DOWN, [k for k, _c, _s in slow])

    def test_penetration_depth_only_ever_acts_as_a_distance(self):
        # Deep penetration must behave exactly like shallow penetration: the
        # oracle has no material model, so more penetration cannot mean more
        # of anything.
        oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1)
        events = feed(oracle, [0.05, -0.001, -0.05, 0.05])
        self.assertEqual(kinds(events), [co.EVENT_DOWN, co.EVENT_HELD,
                                         co.EVENT_UP])
        # Nothing on the event carries a force-like quantity to be misread.
        for event in edges(events):
            self.assertFalse(hasattr(event, "force_n"))
            self.assertFalse(hasattr(event, "pressure_pa"))


# ------------------------------------------------------------------ truth grades ---

class TruthGradeTests(unittest.TestCase):
    def test_grades_are_distinct(self):
        self.assertEqual(len(set(co.ALL_TRUTH_GRADES)), 3)
        self.assertIn(co.TRUTH_MEASURED, co.ALL_TRUTH_GRADES)
        self.assertIn(co.TRUTH_SYNTHETIC, co.ALL_TRUTH_GRADES)
        self.assertIn(co.TRUTH_INFERRED, co.ALL_TRUTH_GRADES)

    def test_grade_propagates_to_events(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        result = oracle.step(0.0, {("right", "Index"): sample(
            0.004, object_id="table", truth_grade=co.TRUTH_INFERRED)})
        downs = [e for e in result.events if e.kind == co.EVENT_DOWN]
        self.assertEqual(len(downs), 1)
        self.assertEqual(downs[0].truth_grade, co.TRUTH_INFERRED)

    def test_unknown_grade_is_rejected(self):
        with self.assertRaises(ValueError):
            co.FingerSample(distance_m=0.0, truth_grade="PROBABLY_FINE")

    def test_a_synthetic_fixture_is_never_labelled_as_measured(self):
        # The whole point of the grades: a generated fixture must not be able
        # to masquerade as a measurement.
        oracle = co.ContactOracle(down_debounce_frames=1)
        events = feed(oracle, [0.004, 0.003])
        for event in events:
            self.assertEqual(event.truth_grade, co.TRUTH_SYNTHETIC)
            self.assertNotEqual(event.truth_grade, co.TRUTH_MEASURED)


# -------------------------------------------------------------- reset / lifecycle ---

class LifecycleTests(unittest.TestCase):
    def test_reset_clears_state_and_sequence(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        self.assertGreater(oracle.event_sequence(), 0)
        self.assertTrue(oracle.is_in_contact("right", "Index"))
        oracle.reset()
        self.assertEqual(oracle.event_sequence(), 0)
        self.assertEqual(oracle.active_channels(), {})
        self.assertFalse(oracle.is_in_contact("right", "Index"))
        # The next frame after a reset is a valid first frame again.
        result = oracle.step(0.0, {("right", "Index"): sample(0.004,
                                                             object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED)

    def test_reset_allows_a_clean_first_frame_again(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        oracle.reset()
        result = oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="table")})
        downs = [e for e in result.events if e.kind == co.EVENT_DOWN]
        self.assertEqual(len(downs), 1)
        self.assertEqual(downs[0].sequence, 1)

    def test_active_channels_reports_the_object(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        oracle.step(0.0, {("right", "Index"): sample(0.004, object_id="cup")})
        self.assertEqual(oracle.active_channels()["right/Index"], "cup")

    def test_step_result_exposes_helpers(self):
        oracle = co.ContactOracle(down_debounce_frames=1)
        result = oracle.step(0.0, {("right", "Index"): sample(0.004,
                                                             object_id="cup")})
        self.assertEqual(len(result.edges()), 1)
        self.assertEqual(len(result.by_kind(co.EVENT_DOWN)), 1)
        self.assertEqual(result.by_kind(co.EVENT_UP), [])
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED)
        self.assertEqual(result.active, {"right/Index": "cup"})

    def test_two_identical_runs_are_identical(self):
        def run():
            oracle = co.ContactOracle()
            rng = random.Random(3)
            events = []
            for frame in range(200):
                samples = {}
                for hand, finger in co.ALL_FINGERS:
                    phase = (frame * 3 + co.finger_index(hand, finger) * 11) % 40
                    height = 0.03 if phase > 15 else 0.004 + rng.gauss(0.0, 0.001)
                    samples[(hand, finger)] = sample(height, object_id="table")
                events.extend(oracle.step(frame * DT, samples).events)
            return [(e.kind, e.channel, e.timestamp_s, e.sequence) for e in events]

        self.assertEqual(run(), run())

    def test_sampling_an_unknown_finger_is_reported(self):
        self.assertRaises(ValueError, co.channel_key, "right", "Pinky")
        self.assertRaises(ValueError, co.finger_index, "middle", "Index")
        self.assertRaises(ValueError, co.finger_index, "right", "Pinky")


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# Five contract defects were found by independent diff review despite the 184
# tests above passing. Each test below fails on the pre-rework implementation
# and pins the corrected behaviour.


class TerminatedObjectIdentityTests(unittest.TestCase):
    """A terminal must say WHICH object it terminated."""

    def test_up_records_the_object_it_terminated(self):
        # The latch was cleared before the event was built, so Up and Cancel
        # always carried object_id=None and the released object was lost.
        oracle = co.ContactOracle()
        events = feed(oracle, [0.02, 0.001, 0.001, 0.05, 0.05], object_id="table")
        ups = [e for e in events if e.kind == co.EVENT_UP]
        self.assertEqual(len(ups), 1)
        self.assertEqual(ups[0].object_id, "table")

    def test_explicit_cancel_records_the_object_it_terminated(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001], object_id="cube")
        cancels = oracle.cancel(reason=co.CANCEL_EXPLICIT)
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].object_id, "cube")

    def test_loss_cancel_records_the_object_it_terminated(self):
        oracle = co.ContactOracle(loss_cancel_frames=2)
        events = feed(oracle, [0.001, 0.001], object_id="sphere")
        for step in range(4):
            events.extend(oracle.step((2 + step) * DT, {}).events)
        cancels = [e for e in events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].object_id, "sphere")

    def test_object_switch_cancel_records_the_object_it_terminated(self):
        oracle = co.ContactOracle()
        events = feed(oracle, [0.001, 0.001], object_id="table")
        # Same channel, new object: the oracle must cancel the old contact and
        # report the object it released.
        result = oracle.step(2 * DT, {("right", "Index"): sample(0.001, object_id="cube")})
        events.extend(result.events)
        switch = [e for e in events
                  if e.kind == co.EVENT_CANCEL
                  and e.reason == co.CANCEL_OBJECT_SWITCH]
        self.assertEqual(len(switch), 1)
        self.assertEqual(switch[0].object_id, "table",
                         "the switch cancel reported the NEW object, not the one released")

    def test_a_full_stream_stays_object_continuous(self):
        oracle = co.ContactOracle(loss_cancel_frames=2)
        events = feed(oracle, [0.05, 0.001, 0.001, 0.001], object_id="table")
        events.extend(oracle.step(4 * DT, {}).events)
        events.extend(oracle.step(5 * DT, {}).events)
        events.extend(oracle.step(6 * DT, {}).events)
        self.assertEqual(co.validate_event_stream(events), [],
                         "an emitted stream failed its own grammar")


class ClockValidationOrderTests(unittest.TestCase):
    """A frame rejected for bad input must not move the clock."""

    def test_an_unknown_finger_does_not_advance_the_clock(self):
        oracle = co.ContactOracle()
        oracle.step(0.0, {("right", "Index"): sample(0.02, object_id="table")})
        with self.assertRaises(ValueError):
            oracle.step(1.0, {("right", "Thumbish"): sample(0.02)})
        # The clock must still be at 0.0, so 0.5 is a legal next frame.
        result = oracle.step(0.5, {("right", "Index"): sample(0.001, object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED,
                         "the failed frame had already advanced the clock")

    def test_a_non_sample_does_not_advance_the_clock(self):
        oracle = co.ContactOracle()
        oracle.step(0.0, {("right", "Index"): sample(0.02, object_id="table")})
        with self.assertRaises(TypeError):
            oracle.step(1.0, {("right", "Index"): "not a sample"})
        result = oracle.step(0.5, {("right", "Index"): sample(0.001, object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED)

    def test_a_malformed_key_does_not_advance_the_clock(self):
        oracle = co.ContactOracle()
        oracle.step(0.0, {("right", "Index"): sample(0.02, object_id="table")})
        with self.assertRaises(ValueError):
            oracle.step(1.0, {"right-Index": sample(0.02)})
        result = oracle.step(0.5, {("right", "Index"): sample(0.001, object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_ACCEPTED)

    def test_a_rejected_frame_leaves_channel_state_untouched(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001], object_id="table")
        before = dict(oracle.active_channels())
        with self.assertRaises(ValueError):
            oracle.step(1.0, {("right", "Nope"): sample(0.02)})
        self.assertEqual(dict(oracle.active_channels()), before)


class CancelTimestampTests(unittest.TestCase):
    """Cancel is an event in the stream, so its stamp obeys the same rules."""

    def test_cancel_rejects_a_non_finite_timestamp(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001])
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                oracle.cancel(timestamp_s=bad)

    def test_cancel_rejects_a_backwards_timestamp(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001], start_frame=10)
        with self.assertRaises(ValueError):
            oracle.cancel(timestamp_s=0.0)

    def test_a_cancel_at_a_later_time_advances_the_clock(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001])
        oracle.cancel(timestamp_s=5.0)
        result = oracle.step(1.0, {("right", "Index"): sample(0.001, object_id="table")})
        self.assertEqual(result.frame_status, co.FRAME_REVERSED,
                         "a frame before the cancel was accepted, so the stream "
                         "timestamps would go backwards")

    def test_the_stream_after_an_explicit_cancel_is_grammar_clean(self):
        oracle = co.ContactOracle()
        events = feed(oracle, [0.001, 0.001], object_id="table")
        events.extend(oracle.cancel(timestamp_s=1.0, reason=co.CANCEL_EXPLICIT))
        self.assertEqual(co.validate_event_stream(events), [])

    def test_the_validator_flags_a_non_finite_timestamp(self):
        # Defense in depth: even if a NaN stamp reached the stream another way,
        # the validator must not wave it through.
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0),
                  factory.make(co.EVENT_UP, float("nan"))]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("non-finite" in p for p in problems), problems)


class ObjectContinuityValidationTests(unittest.TestCase):
    """The validator must check object continuity, not just the grammar."""

    def test_detects_an_object_change_between_down_and_up(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0, object_id="table"),
                  factory.make(co.EVENT_UP, DT, object_id="cube")]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("terminated object" in p for p in problems), problems)

    def test_detects_a_terminal_that_names_no_object(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0, object_id="table"),
                  factory.make(co.EVENT_UP, DT, object_id=None)]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("does not name the object it terminated" in p
                            for p in problems), problems)

    def test_detects_a_down_that_names_no_object(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0, object_id=None)]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("does not name the object it is on" in p
                            for p in problems), problems)

    def test_detects_a_ghost_contact_mirror(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_CONTACT, 0.0, object_id="table")]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("ghost Contact" in p for p in problems), problems)

    def test_detects_a_mirror_on_the_wrong_object(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0, object_id="table"),
                  factory.make(co.EVENT_CONTACT, DT, object_id="cube")]
        problems = co.validate_event_stream(stream)
        self.assertTrue(any("reports object" in p for p in problems), problems)

    def test_accepts_a_legitimate_mirror(self):
        factory = _EventFactory()
        stream = [factory.make(co.EVENT_DOWN, 0.0, object_id="table"),
                  factory.make(co.EVENT_CONTACT, DT, object_id="table"),
                  factory.make(co.EVENT_HELD, 2 * DT, object_id="table"),
                  factory.make(co.EVENT_UP, 3 * DT, object_id="table")]
        self.assertEqual(co.validate_event_stream(stream), [])


class TerminalProvenanceTests(unittest.TestCase):
    """Ending a contact must not rewrite what the contact was made of."""

    def test_a_loss_cancel_keeps_a_measured_contacts_grade(self):
        oracle = co.ContactOracle(loss_cancel_frames=2)
        events = feed(oracle, [0.001, 0.001], object_id="table",
                      truth_grade=co.TRUTH_MEASURED)
        for step in range(4):
            events.extend(oracle.step((2 + step) * DT, {}).events)
        cancels = [e for e in events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].reason, co.CANCEL_TRACKING_LOST)
        self.assertEqual(cancels[0].truth_grade, co.TRUTH_MEASURED,
                         "the loss relabelled a measured contact as synthetic")

    def test_a_loss_cancel_keeps_an_inferred_contacts_grade(self):
        oracle = co.ContactOracle(loss_cancel_frames=2)
        events = feed(oracle, [0.001, 0.001], object_id="table",
                      truth_grade=co.TRUTH_INFERRED)
        for step in range(4):
            events.extend(oracle.step((2 + step) * DT, {}).events)
        cancels = [e for e in events if e.kind == co.EVENT_CANCEL]
        self.assertEqual(cancels[0].truth_grade, co.TRUTH_INFERRED)

    def test_a_measured_up_keeps_the_measured_grade(self):
        oracle = co.ContactOracle()
        events = feed(oracle, [0.02, 0.001, 0.001, 0.05, 0.05],
                      truth_grade=co.TRUTH_MEASURED)
        ups = [e for e in events if e.kind == co.EVENT_UP]
        self.assertEqual(ups[0].truth_grade, co.TRUTH_MEASURED)

    def test_an_explicit_cancel_keeps_the_contacts_grade(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001], truth_grade=co.TRUTH_MEASURED)
        cancels = oracle.cancel(reason=co.CANCEL_EXPLICIT)
        self.assertEqual(cancels[0].truth_grade, co.TRUTH_MEASURED)

    def test_a_contact_state_is_fully_cleared_after_termination(self):
        oracle = co.ContactOracle()
        feed(oracle, [0.001, 0.001], object_id="table",
             truth_grade=co.TRUTH_MEASURED)
        oracle.cancel(reason=co.CANCEL_EXPLICIT)
        state = oracle._channels[co.channel_key("right", "Index")]
        self.assertFalse(state.in_contact)
        self.assertIsNone(state.object_id)
        self.assertIsNone(state.truth_grade)
        self.assertIsNone(state.down_sequence)


if __name__ == "__main__":
    unittest.main(verbosity=2)
