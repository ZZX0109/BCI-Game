#!/usr/bin/env python3
"""Targeted tests for the DS-H11-020 bimanual coordination oracle.

Every test either pins a frozen semantic, proves a negative control is
non-vacuous, or proves an ablation is detectable. Nothing here measures a real
device or a human performance number.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import random
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import bimanual_oracle as bm
import contact_oracle as co


# ------------------------------------------------------------------ helpers ---

def ev(kind, hand, finger, timestamp_s, sequence, obj="A", reason=None,
       grade=co.TRUTH_SYNTHETIC):
    return co.ContactEvent(kind=kind, hand=hand, finger=finger, object_id=obj,
                           timestamp_s=timestamp_s, sequence=sequence,
                           distance_m=None, normal_velocity_mps=None,
                           truth_grade=grade, reason=reason)


def act(kind, hand, finger, timestamp_s, sequence, obj="A", admitted=True,
        authority=False, reason=bm.R_OK, source_channel=None):
    return bm.Action(kind=kind, hand=hand, finger=finger, object_id=obj,
                     timestamp_s=timestamp_s, sequence=sequence,
                     admitted=admitted, authority=authority, reason=reason,
                     source_channel=source_channel or co.channel_key(hand, finger),
                     truth_grade=co.TRUTH_SYNTHETIC)


def scenario(name):
    for item in bm.build_corpus():
        if item.name == name:
            return item
    raise AssertionError("unknown scenario " + name)


def candidate_metrics(name):
    oracle = bm.BimanualOracle()
    events = list(scenario(name).events)
    result = oracle.arbitrate(events)
    return result, oracle.score(result, events)


# --------------------------------------------------------------- spec surface ---

class SpecSurfaceTests(unittest.TestCase):
    def test_specified_class_and_functions_exist(self):
        oracle = bm.BimanualOracle()
        for name in ("order", "arbitrate", "score"):
            self.assertTrue(callable(getattr(oracle, name, None)), name)

    def test_schema_and_version_are_declared(self):
        summary = bm.build_summary()
        self.assertEqual(summary["schema"], bm.SCHEMA)
        self.assertEqual(summary["version"], bm.VERSION)
        self.assertEqual(summary["task"], "DS-H11-020")
        self.assertEqual(summary["route"], "tencent-tokenhub/deepseek-v4.1-flash")

    def test_events_come_from_the_accepted_h08_oracle(self):
        # The module must reuse DS-H08-001 rather than re-derive contact.
        self.assertIs(bm.co, co)
        events = list(scenario("S6_authority_handoff").events)
        self.assertTrue(events)
        for event in events:
            self.assertIsInstance(event, co.ContactEvent)

    def test_module_uses_only_the_standard_library(self):
        path = os.path.join(_HERE, "bimanual_oracle.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)

    def test_no_keyboard_specific_rule_is_present(self):
        path = os.path.join(_HERE, "bimanual_oracle.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read().lower()
        for banned in ("keycode", "keyboard", "piano", "keystroke"):
            self.assertNotIn(banned, source, msg=banned)


# ------------------------------------------------------------------- ordering ---

class OrderingTests(unittest.TestCase):
    def test_order_drops_contact_mirrors(self):
        events = list(scenario("S1_ten_finger_two_objects").events)
        self.assertTrue(any(e.kind == co.EVENT_CONTACT for e in events))
        ordered = bm.BimanualOracle().order(events)
        self.assertTrue(all(e.is_edge for e in ordered))
        self.assertNotIn(co.EVENT_CONTACT, {e.kind for e in ordered})

    def test_order_is_total_and_stable(self):
        events = list(scenario("S1_ten_finger_two_objects").events)
        oracle = bm.BimanualOracle()
        first = oracle.order(events)
        second = oracle.order(events)
        self.assertEqual([e.sequence for e in first], [e.sequence for e in second])
        keys = [oracle.order_key(e) for e in first]
        self.assertEqual(keys, sorted(keys))

    def test_order_is_independent_of_arrival_order(self):
        for item in bm.build_corpus():
            events = list(item.events)
            oracle = bm.BimanualOracle()
            expected = [e.sequence for e in oracle.order(events)]
            shuffled = list(events)
            random.Random(7).shuffle(shuffled)
            self.assertEqual(expected, [e.sequence for e in oracle.order(shuffled)],
                             msg=item.name)

    def test_order_key_is_a_pure_function_of_the_event(self):
        events = list(scenario("S2_same_timestamp_tie").events)
        first = bm.BimanualOracle.order_key(events[0])
        second = bm.BimanualOracle.order_key(events[0])
        self.assertEqual(first, second)
        self.assertEqual(first[0], round(events[0].timestamp_s, 12))

    def test_left_hand_wins_an_equal_timestamp_tie(self):
        result, metrics = candidate_metrics("S2_same_timestamp_tie")
        downs = [a for a in result.actions if a.kind == co.EVENT_DOWN]
        self.assertEqual(len(downs), 2)
        self.assertEqual(downs[0].hand, "left")
        self.assertTrue(downs[0].admitted)
        self.assertFalse(downs[1].admitted)
        self.assertEqual(downs[1].reason, bm.R_AUTHORITY_BUSY)
        self.assertEqual(metrics["authority_conflicts"], 1)

    def test_action_identity_is_never_rewritten(self):
        for item in bm.build_corpus():
            result, metrics = candidate_metrics(item.name)
            self.assertEqual(metrics["identity_swaps"], 0, msg=item.name)
            for action in result.actions:
                self.assertEqual(action.channel, action.source_channel)


# ----------------------------------------------------------------- arbitration ---

class ArbitrationTests(unittest.TestCase):
    def test_same_hand_multiple_fingers_share_one_authority(self):
        result, metrics = candidate_metrics("S1_ten_finger_two_objects")
        self.assertEqual(metrics["authority_conflicts"], 0)
        self.assertEqual(metrics["identity_swaps"], 0)
        owners = {(r.object_id, r.hand) for r in result.authorities}
        self.assertIn(("A", "left"), owners)
        self.assertIn(("B", "right"), owners)
        # one authority interval per object, not one per finger
        self.assertEqual(len({r.object_id for r in result.authorities}), 2)

    def test_second_hand_is_refused_while_the_object_is_busy(self):
        result, metrics = candidate_metrics("S5_shared_object_no_release")
        right_down = [a for a in result.actions
                      if a.kind == co.EVENT_DOWN and a.hand == "right"]
        self.assertEqual(len(right_down), 1)
        self.assertFalse(right_down[0].admitted)
        self.assertEqual(right_down[0].reason, bm.R_AUTHORITY_BUSY)
        self.assertEqual(metrics["authority_conflicts"], 1)
        self.assertEqual(metrics["authority_dispossessions"], 0)

    def test_a_refused_contact_never_inherits_authority(self):
        # fail-closed rule: no silent takeover after the owner releases
        result, _ = candidate_metrics("S5_shared_object_no_release")
        admitted_right = [a for a in result.actions
                          if a.hand == "right" and a.admitted and a.authority]
        self.assertEqual(admitted_right, [])

    def test_handover_happens_once_after_a_terminated_episode(self):
        result, metrics = candidate_metrics("S6_authority_handoff")
        self.assertEqual(metrics["handoffs"], 1)
        self.assertEqual(metrics["authority_conflicts"], 0)
        object_id, before, after, when = result.handovers[0]
        self.assertEqual((object_id, before, after), ("A", "left", "right"))
        self.assertEqual(when, 0.2)

    def test_two_objects_have_independent_authorities(self):
        result, metrics = candidate_metrics("S7_two_objects_parallel")
        self.assertEqual(metrics["authority_conflicts"], 0)
        self.assertEqual(metrics["handoffs"], 0)
        self.assertEqual(len({r.object_id for r in result.authorities}), 2)

    def test_tracking_loss_ends_authority_without_an_up(self):
        result, metrics = candidate_metrics("S4_one_hand_lost")
        cancels = [a for a in result.actions
                   if a.kind == co.EVENT_CANCEL and a.hand == "left"]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0].reason, bm.R_OK)
        self.assertEqual(metrics["unknown_release_admitted_as_up"], 0)
        # the loss must not be reported as a normal release
        self.assertNotIn(bm.R_UNKNOWN_RELEASE, {a.reason for a in result.actions})

    def test_object_switch_cancels_before_the_new_down(self):
        result, _ = candidate_metrics("S8_object_switch")
        kinds = [(a.kind, a.object_id) for a in result.actions
                 if a.hand == "left"]
        self.assertIn((co.EVENT_CANCEL, "A"), kinds)
        self.assertIn((co.EVENT_DOWN, "B"), kinds)
        self.assertLess(kinds.index((co.EVENT_CANCEL, "A")),
                        kinds.index((co.EVENT_DOWN, "B")))

    def test_events_without_an_object_are_refused(self):
        events = [ev(co.EVENT_DOWN, "left", "Index", 0.0, 1, obj=None)]
        result = bm.BimanualOracle().arbitrate(events)
        self.assertFalse(result.actions[0].admitted)
        self.assertEqual(result.actions[0].reason, bm.R_NO_OBJECT)
        self.assertEqual(result.actions[0].authority, False)

    def test_reversed_and_duplicate_frames_do_not_break_the_grammar(self):
        result, metrics = candidate_metrics("S9_reversed_and_duplicate_frames")
        self.assertEqual(metrics["duplicate_down"], 0)
        self.assertEqual(metrics["terminal_without_down"], 0)
        self.assertEqual(metrics["duplicate_terminals"], 0)
        self.assertEqual(metrics["handoffs"], 0)

    def test_action_rows_are_hashable_and_round_trip(self):
        result, _ = candidate_metrics("S6_authority_handoff")
        rows = {a.as_row() for a in result.actions}
        self.assertEqual(len(rows), len(result.actions))


# ------------------------------------------------------------------ invariants ---

class InvariantTests(unittest.TestCase):
    def test_candidate_has_zero_grammar_violations_everywhere(self):
        for item in bm.build_corpus():
            result, metrics = candidate_metrics(item.name)
            self.assertEqual(metrics["duplicate_down"], 0, msg=item.name)
            self.assertEqual(metrics["duplicate_terminals"], 0, msg=item.name)
            self.assertEqual(metrics["terminal_without_down"], 0, msg=item.name)
            self.assertEqual(metrics["held_without_down"], 0, msg=item.name)
            self.assertEqual(metrics["ghost_events_after_terminal"], 0, msg=item.name)

    def test_accepted_validator_agrees_with_the_bimanual_scan(self):
        # The accepted validator walks the oracle's EMISSION order (it requires
        # strictly increasing sequence numbers), while the bimanual order is a
        # deliberate permutation for same-instant ties. Both must stay clean.
        for item in bm.build_corpus():
            emission_order = sorted(item.events, key=lambda e: e.sequence)
            self.assertEqual(co.validate_event_stream(emission_order), [], msg=item.name)
            oracle = bm.BimanualOracle()
            counters = bm.scan_invariants(oracle.arbitrate(item.events).actions)
            self.assertEqual(sum(counters.values()), 0, msg=item.name)

    def test_scan_detects_a_duplicate_terminal(self):
        actions = [act(co.EVENT_DOWN, "left", "Index", 0.0, 1),
                   act(co.EVENT_UP, "left", "Index", 0.1, 2),
                   act(co.EVENT_UP, "left", "Index", 0.2, 3)]
        counters = bm.scan_invariants(actions)
        self.assertEqual(counters["duplicate_terminals"], 1)

    def test_scan_detects_a_terminal_without_a_down(self):
        actions = [act(co.EVENT_UP, "left", "Index", 0.0, 1)]
        self.assertEqual(bm.scan_invariants(actions)["terminal_without_down"], 1)

    def test_scan_detects_a_ghost_after_a_terminal(self):
        actions = [act(co.EVENT_DOWN, "left", "Index", 0.0, 1),
                   act(co.EVENT_UP, "left", "Index", 0.1, 2),
                   act(co.EVENT_HELD, "left", "Index", 0.2, 3)]
        self.assertEqual(bm.scan_invariants(actions)["ghost_events_after_terminal"], 1)

    def test_scan_detects_a_duplicate_down(self):
        actions = [act(co.EVENT_DOWN, "left", "Index", 0.0, 1),
                   act(co.EVENT_DOWN, "left", "Index", 0.1, 2)]
        self.assertEqual(bm.scan_invariants(actions)["duplicate_down"], 1)

    def test_score_counts_identity_swaps_when_a_channel_is_rewritten(self):
        actions = [act(co.EVENT_DOWN, "right", "Index", 0.0, 1,
                       source_channel=co.channel_key("left", "Index"))]
        metrics = bm.BimanualOracle().score(bm.ArbitrationResult(actions=actions))
        self.assertEqual(metrics["identity_swaps"], 1)

    def test_non_finite_values_cannot_be_serialised(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                bm._round(bad)

    def test_truth_grades_are_carried_through_unchanged(self):
        for item in bm.build_corpus():
            result, metrics = candidate_metrics(item.name)
            self.assertEqual(set(metrics["truth_grades"]),
                             {co.TRUTH_SYNTHETIC}, msg=item.name)
            for action in result.actions:
                self.assertEqual(action.truth_grade, co.TRUTH_SYNTHETIC)


# ------------------------------------------------------------------- baselines ---

class BaselineTests(unittest.TestCase):
    def test_merged_stream_baseline_is_non_vacuous(self):
        _, metrics = candidate_metrics("S3_crossing_hands")
        merged = bm.MergedStreamBaseline().run(list(scenario("S3_crossing_hands").events))
        self.assertEqual(metrics["identity_swaps"], 0)
        self.assertGreater(merged["identity_swaps"], 0)
        self.assertNotEqual(merged["identity_swaps"], metrics["identity_swaps"])

    def test_merged_stream_baseline_breaks_the_grammar(self):
        merged = bm.MergedStreamBaseline().run(list(scenario("S1_ten_finger_two_objects").events))
        self.assertGreater(merged["duplicate_terminals"] + merged["duplicate_down"], 0)

    def test_independent_hands_baseline_conflicts_on_a_shared_object(self):
        _, metrics = candidate_metrics("S5_shared_object_no_release")
        independent = bm.IndependentHandsBaseline().run(
            list(scenario("S5_shared_object_no_release").events))
        # the candidate records the refused attempt and never loses an owner
        self.assertEqual(metrics["authority_dispossessions"], 0)
        # the baseline lets the second hand down while the first is still down
        self.assertGreater(independent["cross_hand_overlaps"], 0)
        self.assertEqual(independent["authority_dispossessions"], 0)

    def test_independent_hands_baseline_does_not_conflict_across_objects(self):
        independent = bm.IndependentHandsBaseline().run(
            list(scenario("S7_two_objects_parallel").events))
        self.assertEqual(independent["cross_hand_overlaps"], 0)

    def test_baselines_keep_the_hand_identity_when_they_should(self):
        events = list(scenario("S10_mirrored_crossing_hands").events)
        metrics = bm.IndependentHandsBaseline().run(events)
        self.assertEqual(metrics["identity_swaps"], 0)


# ------------------------------------------------------------------- ablations ---

class AblationTests(unittest.TestCase):
    def test_all_three_ablations_are_declared_and_detected(self):
        summary = bm.build_summary()
        ablations = {a["ablation"]: a for a in summary["ablations"]}
        self.assertEqual(set(ablations), {"A1_authority_arbitration_off",
                                          "A2_release_evidence_off",
                                          "A3_tie_break_off"})
        for name, entry in ablations.items():
            self.assertTrue(entry["detected"], msg=name)
            self.assertGreater(entry["scenarios_changed"], 0, msg=name)

    def test_a1_removing_arbitration_dispossesses_a_live_owner(self):
        events = list(scenario("S5_shared_object_no_release").events)
        ablated = bm.BimanualOracle(authority_arbitration=False)
        result = ablated.arbitrate(events)
        metrics = ablated.score(result, events)
        self.assertGreater(metrics["authority_dispossessions"], 0)

    def test_a2_treating_loss_as_release_is_detected(self):
        events = list(scenario("S4_one_hand_lost").events)
        ablated = bm.BimanualOracle(require_release_evidence=False)
        result = ablated.arbitrate(events)
        metrics = ablated.score(result, events)
        self.assertEqual(metrics["unknown_release_admitted_as_up"], 1)
        self.assertIn(bm.R_UNKNOWN_RELEASE, {a.reason for a in result.actions})

    def test_a3_dropping_the_tie_break_makes_arrival_order_matter(self):
        events = list(scenario("S3_crossing_hands").events)
        ablated = bm.BimanualOracle(deterministic_tie_break=False)
        straight = ablated.arbitrate(events).digest()
        reverse = ablated.arbitrate(list(reversed(events))).digest()
        self.assertNotEqual(straight, reverse)
        frozen = bm.BimanualOracle()
        self.assertEqual(frozen.arbitrate(events).digest(),
                         frozen.arbitrate(list(reversed(events))).digest())

    def test_ablations_do_not_change_the_candidate(self):
        summary = bm.build_summary()
        for entry in summary["ablations"]:
            self.assertEqual(entry["counter"] in
                             ("authority_dispossessions",
                              "unknown_release_admitted_as_up",
                              "arrival_order_dependence"), True)
        totals = summary["totals"]["candidate"]
        self.assertEqual(totals["identity_swaps"], 0)
        self.assertEqual(totals["authority_dispossessions"], 0)
        self.assertEqual(totals["unknown_release_admitted_as_up"], 0)


# ----------------------------------------------------------------- determinism ---

class DeterminismTests(unittest.TestCase):
    def test_summary_is_byte_identical_across_two_builds(self):
        first = bm.canonical_json(bm.build_summary())
        second = bm.canonical_json(bm.build_summary())
        self.assertEqual(first, second)

    def test_corpus_is_reproducible(self):
        def fingerprint(item):
            return [(e.kind, e.hand, e.finger, e.object_id,
                     round(e.timestamp_s, 12), e.sequence) for e in item.events]
        self.assertEqual([fingerprint(s) for s in bm.build_corpus()],
                         [fingerprint(s) for s in bm.build_corpus()])

    def test_shuffled_replay_matches_the_frozen_order(self):
        summary = bm.build_summary()
        self.assertEqual(summary["determinism"]["shuffled_replay_identical"],
                         summary["determinism"]["scenarios"])

    def test_canonical_json_is_sorted_ascii_and_lf_terminated(self):
        payload = bm.canonical_json({"b": 1, "a": -0.0})
        self.assertTrue(payload.endswith("\n"))
        self.assertEqual(payload.count("\n"), 1)
        self.assertTrue(payload.isascii())
        self.assertEqual(json.loads(payload), {"a": 0.0, "b": 1})
        self.assertTrue(payload.startswith('{"a":0.0,"b":1}'))

    def test_digest_changes_when_an_action_changes(self):
        result, _ = candidate_metrics("S6_authority_handoff")
        mutated = bm.ArbitrationResult(actions=list(result.actions))
        mutated.actions[0] = act(co.EVENT_DOWN, "left", "Index", 0.0, 1,
                                 admitted=False, authority=False,
                                 reason=bm.R_AUTHORITY_BUSY)
        self.assertNotEqual(result.digest(), mutated.digest())

    def test_cli_emits_the_canonical_document(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = bm.main(["--json"])
        self.assertEqual(code, 0)
        self.assertEqual(stream.getvalue(), bm.canonical_json(bm.build_summary()))


# -------------------------------------------------------------------- mirroring ---

class MirrorTests(unittest.TestCase):
    def test_mirroring_swaps_hand_labels_only(self):
        events = list(scenario("S3_crossing_hands").events)
        mirrored = bm.mirror_events(events)
        self.assertEqual(len(mirrored), len(events))
        for before, after in zip(events, mirrored):
            self.assertEqual(before.finger, after.finger)
            self.assertEqual(before.kind, after.kind)
            self.assertEqual(before.timestamp_s, after.timestamp_s)
            self.assertNotEqual(before.hand, after.hand)

    def test_mirrored_corpus_has_label_invariant_metrics(self):
        base = candidate_metrics("S3_crossing_hands")[1]
        mirrored = candidate_metrics("S10_mirrored_crossing_hands")[1]
        for key in ("identity_swaps", "duplicate_terminals", "authority_conflicts",
                    "authority_dispossessions", "handoffs", "events",
                    "interleavings", "same_timestamp_pairs"):
            self.assertEqual(base[key], mirrored[key], msg=key)
        self.assertNotEqual(base["action_digest"], mirrored["action_digest"])

    def test_same_timestamp_pair_count_is_reported(self):
        _, metrics = candidate_metrics("S2_same_timestamp_tie")
        self.assertGreater(metrics["same_timestamp_pairs"], 0)


# ------------------------------------------------------------------ edge cases ---

class EdgeCaseTests(unittest.TestCase):
    def test_spec_edge_cases_are_each_covered_by_a_scenario(self):
        names = {s.name for s in bm.build_corpus()}
        self.assertIn("S2_same_timestamp_tie", names)
        self.assertIn("S3_crossing_hands", names)
        self.assertIn("S4_one_hand_lost", names)
        self.assertIn("S5_shared_object_no_release", names)
        self.assertIn("S6_authority_handoff", names)
        self.assertIn("S7_two_objects_parallel", names)

    def test_every_scenario_produces_actions(self):
        for item in bm.build_corpus():
            result, metrics = candidate_metrics(item.name)
            self.assertTrue(result.actions, msg=item.name)
            self.assertEqual(metrics["events"], len(result.actions))
            self.assertGreater(metrics["events"], 0)

    def test_objects_are_declared_per_scenario(self):
        for item in bm.build_corpus():
            result, _ = candidate_metrics(item.name)
            self.assertEqual(sorted(set(result.objects)), sorted(set(item.objects)),
                             msg=item.name)

    def test_ten_fingers_and_two_objects_are_exercised(self):
        result, metrics = candidate_metrics("S1_ten_finger_two_objects")
        self.assertEqual(metrics["channels"], len(co.ALL_FINGERS))
        self.assertEqual(metrics["objects"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
