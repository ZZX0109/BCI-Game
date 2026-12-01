#!/usr/bin/env python3
"""Targeted tests for DS-H09-020 grasp/contact quality metrics."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import contact_oracle as co
import grasp_metrics as gm

RESULTS = os.path.join(_HERE, "results", "DS-H09-020.json")


def episode(case_id):
    for entry in gm.build_episodes():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


def minimal(**overrides):
    """A smallest clean episode, so each test can perturb one thing."""
    payload = {
        "schema": gm.SCHEMA_ID, "case_id": "T", "truth_grade": co.TRUTH_SYNTHETIC,
        "hands": ["left"], "objects": {"cube": {"radius_m": 0.02}},
        "events": [
            {"t_s": 0.0, "hand": "left", "object": "cube", "kind": co.EVENT_DOWN},
            {"t_s": 0.1, "hand": "left", "object": "cube", "kind": co.EVENT_HELD},
            {"t_s": 0.2, "hand": "left", "object": "cube", "kind": co.EVENT_UP},
        ],
        "object_tracks": {"cube": [
            {"t_s": 0.0, "position_m": [0.3, 0.0, 0.0]},
            {"t_s": 0.2, "position_m": [0.3, 0.0, 0.0]}]},
        "grip_points": {"left": [
            {"t_s": 0.0, "position_m": [0.32, 0.0, 0.0]},
            {"t_s": 0.2, "position_m": [0.32, 0.0, 0.0]}]},
    }
    payload.update(overrides)
    return payload


class SpecSurfaceTests(unittest.TestCase):
    def test_specified_class_and_functions_exist(self):
        evaluator = gm.GraspEvaluator()
        self.assertTrue(callable(evaluator.evaluate))
        for function in (gm.evaluate, gm.pair_events, gm.summarize):
            self.assertTrue(callable(function))

    def test_schema_and_identity(self):
        summary = gm.summarize(gm.build_episodes())
        self.assertEqual(summary["task"], "DS-H09-020")
        self.assertEqual(summary["route"], "tencent-tokenhub/deepseek-v4.1-flash")
        self.assertEqual(gm.SCHEMA_ID, "grasp-episode/v1")

    def test_the_event_vocabulary_is_imported_not_redeclared(self):
        self.assertEqual(gm.EVENT_KINDS, co.ALL_EVENT_KINDS)
        self.assertEqual(gm.TERMINAL_KINDS, co.TERMINAL_EVENT_KINDS)
        self.assertIn(co.CANCEL_TRACKING_LOST, gm.CANCEL_REASONS)
        with open(os.path.join(_HERE, "grasp_metrics.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("import contact_oracle as co", source)

    def test_module_uses_only_the_standard_library(self):
        with open(os.path.join(_HERE, "grasp_metrics.py"), encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)


class ForcePolicyTests(unittest.TestCase):
    def test_a_force_field_is_refused_not_ignored(self):
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(minimal(force_n=12.5))
        self.assertEqual(caught.exception.code, gm.REFUSAL_FORCE)

    def test_a_nested_force_field_is_refused_too(self):
        bad = minimal()
        bad["objects"]["cube"]["contact_force_n"] = 3.0
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(bad)
        self.assertEqual(caught.exception.code, gm.REFUSAL_FORCE)

    def test_no_reported_key_smells_of_force(self):
        # Keys only: the document's claim string legitimately says that no force
        # quantity is reported, and a substring scan would flag that prose.
        def keys_of(payload):
            if isinstance(payload, dict):
                for key, value in payload.items():
                    yield str(key)
                    for nested in keys_of(value):
                        yield nested
            elif isinstance(payload, (list, tuple)):
                for item in payload:
                    for nested in keys_of(item):
                        yield nested

        for key in keys_of(gm.evaluate(minimal())):
            for marker in gm.FORCE_KEY_MARKERS:
                self.assertNotIn(marker, key.lower(), msg=key)

    def test_the_document_states_the_geometric_claim(self):
        document = gm.evaluate(minimal())
        self.assertIn("no force", document["claim"])
        self.assertIn("geometric", document["claim"])


class PairingTests(unittest.TestCase):
    def test_a_clean_episode_pairs_once(self):
        paired = gm.pair_events(minimal())
        self.assertEqual(len(paired["intervals"]), 1)
        self.assertEqual(paired["findings"], [])

    def test_late_up_is_reported(self):
        document = gm.evaluate(episode("E3_late_up"))
        self.assertIn(gm.FINDING_UNPAIRED_UP, document["finding_codes"])
        self.assertEqual(document["summary"]["interval_count"], 1)

    def test_open_down_at_the_end_is_reported(self):
        document = gm.evaluate(episode("E4_loss_cancel_and_open_down"))
        self.assertIn(gm.FINDING_UNPAIRED_DOWN, document["finding_codes"])

    def test_double_down_is_reported(self):
        payload = minimal()
        payload["events"].insert(1, {"t_s": 0.05, "hand": "left", "object": "cube",
                                     "kind": co.EVENT_DOWN})
        document = gm.evaluate(payload)
        self.assertIn(gm.FINDING_DOUBLE_DOWN, document["finding_codes"])

    def test_cancel_makes_the_interval_degraded_and_excluded_from_clean_totals(self):
        document = gm.evaluate(episode("E4_loss_cancel_and_open_down"))
        self.assertEqual(document["summary"]["clean_interval_count"], 0)
        self.assertIn(gm.FINDING_DEGRADED, document["finding_codes"])
        self.assertTrue(all(segment["degraded"] for segment in document["segments"]))

    def test_two_hands_are_evaluated_independently(self):
        document = gm.evaluate(episode("E2_two_hands"))
        hands = {segment["hand"] for segment in document["segments"]}
        self.assertEqual(hands, {"left", "right"})
        self.assertEqual(document["summary"]["clean_interval_count"], 2)
        self.assertAlmostEqual(document["summary"]["hold_duration_s"], 0.80, places=9)

    def test_object_switch_keeps_both_intervals(self):
        document = gm.evaluate(episode("E5_object_switch"))
        self.assertEqual(document["summary"]["interval_count"], 2)
        self.assertEqual({segment["object"] for segment in document["segments"]},
                         {"cube", "ball"})


class MetricTests(unittest.TestCase):
    def test_penetration_is_the_declared_surface_proxy(self):
        document = gm.evaluate(episode("E6_teleport_and_penetration"))
        self.assertAlmostEqual(document["summary"]["max_penetration_depth_m"], 0.003,
                               places=9)

    def test_a_grip_on_the_surface_has_zero_penetration(self):
        document = gm.evaluate(minimal())
        self.assertAlmostEqual(document["summary"]["max_penetration_depth_m"], 0.0,
                               places=12)

    def test_slip_is_relative_displacement_not_object_motion(self):
        document = gm.evaluate(minimal())
        self.assertAlmostEqual(document["summary"]["max_slip_distance_m"], 0.0, places=12)

    def test_hold_duration_is_the_paired_interval(self):
        document = gm.evaluate(minimal())
        self.assertAlmostEqual(document["summary"]["hold_duration_s"], 0.2, places=9)

    def test_a_drop_is_reported_when_the_grip_leaves_the_object(self):
        payload = minimal()
        payload["grip_points"]["left"][-1]["position_m"] = [0.9, 0.0, 0.0]
        document = gm.evaluate(payload)
        self.assertIn(gm.FINDING_DROP, document["finding_codes"])
        self.assertEqual(document["summary"]["dropped_intervals"], 1)

    def test_teleport_is_reported_and_degrades_the_reading(self):
        document = gm.evaluate(episode("E6_teleport_and_penetration"))
        self.assertIn(gm.FINDING_TELEPORT, document["finding_codes"])
        self.assertIn(gm.FINDING_DEGRADED, document["finding_codes"])


class RefusalTests(unittest.TestCase):
    def test_unknown_event_kind_refuses(self):
        payload = minimal()
        payload["events"][0]["kind"] = "Tickle"
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_UNKNOWN_KIND)

    def test_unknown_hand_and_object_refuse(self):
        payload = minimal()
        payload["events"][0]["hand"] = "third"
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_UNKNOWN_HAND)
        payload = minimal()
        payload["events"][0]["object"] = "ghost"
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_UNKNOWN_OBJECT)

    def test_non_monotone_events_refuse(self):
        payload = minimal()
        payload["events"][2]["t_s"] = -1.0
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_NON_MONOTONE)

    def test_empty_events_refuse(self):
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(minimal(events=[]))
        self.assertEqual(caught.exception.code, gm.REFUSAL_EMPTY)

    def test_non_finite_position_refuses(self):
        payload = minimal()
        payload["object_tracks"]["cube"][0]["position_m"] = [0.3, float("nan"), 0.0]
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_MALFORMED)


class MutationTests(unittest.TestCase):
    def test_every_declared_mutation_is_detected(self):
        summary = gm.summarize(gm.build_episodes())
        self.assertGreater(summary["mutation_count"], 0)
        missed = [entry["mutation"] for entry in summary["mutations"]
                  if not entry["detected"]]
        self.assertEqual(missed, [])
        self.assertTrue(summary["mutations_detected"])

    def test_mutations_cover_pairing_identity_and_force(self):
        summary = gm.summarize(gm.build_episodes())
        labels = {entry["mutation"] for entry in summary["mutations"]}
        for expected in ("opening_down_deleted", "terminal_event_deleted",
                         "duplicate_down_inserted", "identity_swap",
                         "timestamp_shift", "truth_grade_forged",
                         "object_teleport", "grip_pull_away", "force_injection"):
            self.assertIn(expected, labels, msg=expected)

    def test_an_episode_digest_moves_when_content_moves(self):
        base = gm.evaluate(minimal())
        shifted = minimal()
        shifted["events"][0]["t_s"] = 0.001
        self.assertNotEqual(base["digest"], gm.evaluate(shifted)["digest"])


class DeterminismTests(unittest.TestCase):
    def test_episodes_are_deterministic(self):
        summary = gm.summarize(gm.build_episodes())
        self.assertTrue(summary["deterministic_episodes"])
        self.assertEqual(summary["episode_count"], 8)

    def test_summary_is_byte_identical_across_builds(self):
        self.assertEqual(gm.canonical_json(gm.summarize(gm.build_episodes())),
                         gm.canonical_json(gm.summarize(gm.build_episodes())))

    def test_canonical_json_is_sorted_ascii(self):
        text = gm.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.isascii())

    def test_cli_reproduces_the_canonical_document_byte_for_byte(self):
        # The specification lists only three files, so there is no committed
        # results JSON to compare against: the CLI is pinned to the in-memory
        # canonical document instead of to an untracked artefact.
        expected = gm.canonical_json(gm.summarize(gm.build_episodes()))
        with tempfile.TemporaryDirectory() as folder:
            probe = os.path.join(folder, "probe.json")
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                code = gm.main(["--cases", "--out", probe, "--quiet"])
            self.assertEqual(code, 0)
            with open(probe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), expected)

    def test_cli_can_evaluate_one_episode_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "episode.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(minimal(), handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                code = gm.main(["--episode", path, "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], gm.RESULT_SCHEMA)


class TimePairingTests(unittest.TestCase):
    """The reviewer's probe: samples must be matched by TIME, not by position."""

    def repro(self):
        return {
            "schema": gm.SCHEMA_ID, "case_id": "REPRO", "truth_grade": co.TRUTH_SYNTHETIC,
            "hands": ["left"], "objects": {"cube": {"radius_m": 0.02}},
            "events": [{"t_s": 0.0, "hand": "left", "object": "cube",
                        "kind": co.EVENT_DOWN},
                       {"t_s": 1.0, "hand": "left", "object": "cube",
                        "kind": co.EVENT_UP}],
            "object_tracks": {"cube": [{"t_s": 0.0, "position_m": [0.0, 0.0, 0.0]},
                                       {"t_s": 1.0, "position_m": [0.20, 0.0, 0.0]}]},
            "grip_points": {"left": [{"t_s": 1.0, "position_m": [0.22, 0.0, 0.0]}]},
        }

    def test_the_reported_probe_reports_the_same_time_distance(self):
        document = gm.evaluate(self.repro())
        segment = document["segments"][0]
        # the same-moment distance is 0.02 m, not the 0.22 m an index pairing gave
        self.assertAlmostEqual(segment["final_offset_m"], 0.02, places=12)
        self.assertFalse(segment["dropped"])
        self.assertEqual(document["summary"]["dropped_intervals"], 0)

    def test_the_unmatched_frame_degrades_the_interval(self):
        document = gm.evaluate(self.repro())
        segment = document["segments"][0]
        self.assertEqual(segment["unmatched_object_frames"], 1)
        self.assertEqual(segment["exact_matches"], 1)
        self.assertTrue(segment["degraded"])
        self.assertIn(gm.FINDING_NO_COMPARABLE_SAMPLE, document["finding_codes"])

    def test_position_pairing_would_have_given_the_wrong_answer(self):
        # guard against a regression to index pairing: the first object frame is
        # 0.22 m from the only grip sample even though it is 1 s away
        document = gm.evaluate(self.repro())
        self.assertLess(document["segments"][0]["final_offset_m"], 0.05)

    def test_unequal_sampling_rates_are_handled(self):
        document = gm.evaluate(episode("E7_unequal_sampling"))
        segment = document["segments"][0]
        self.assertEqual(segment["exact_matches"], 2)
        self.assertEqual(segment["unmatched_object_frames"], 3)
        self.assertTrue(segment["degraded"])

    def test_a_declared_gap_is_bridged_by_interpolation(self):
        document = gm.evaluate(episode("E8_interpolated_alignment"))
        segment = document["segments"][0]
        self.assertEqual(segment["interpolated_matches"], 1)
        self.assertEqual(segment["exact_matches"], 0)
        self.assertEqual(segment["unmatched_object_frames"], 0)
        self.assertIn(gm.FINDING_INTERPOLATED, document["finding_codes"])
        # the interpolated grip is midway between 0.05 s and 0.15 s
        self.assertAlmostEqual(segment["final_offset_m"], 0.02, places=12)

    def test_a_repeated_timestamp_in_a_track_is_refused(self):
        for field in ("object_tracks", "grip_points"):
            payload = self.repro()
            if field == "object_tracks":
                payload[field]["cube"].append({"t_s": 0.0, "position_m": [0.1, 0.0, 0.0]})
            else:
                payload[field]["left"].append({"t_s": 1.0, "position_m": [0.22, 0.0, 0.0]})
            with self.assertRaises(gm.GraspRefusal) as caught:
                gm.evaluate(payload)
            self.assertEqual(caught.exception.code, gm.REFUSAL_NON_MONOTONE_TRACK, msg=field)

    def test_a_backwards_track_time_is_refused(self):
        payload = self.repro()
        payload["object_tracks"]["cube"] = [
            {"t_s": 1.0, "position_m": [0.20, 0.0, 0.0]},
            {"t_s": 0.0, "position_m": [0.0, 0.0, 0.0]}]
        with self.assertRaises(gm.GraspRefusal) as caught:
            gm.evaluate(payload)
        self.assertEqual(caught.exception.code, gm.REFUSAL_NON_MONOTONE_TRACK)

    def test_a_single_grip_sample_is_not_fatal(self):
        payload = self.repro()
        payload["grip_points"]["left"] = [{"t_s": 0.0, "position_m": [0.01, 0.0, 0.0]}]
        document = gm.evaluate(payload)
        segment = document["segments"][0]
        self.assertEqual(segment["exact_matches"], 1)
        self.assertEqual(segment["unmatched_object_frames"], 1)
        self.assertTrue(segment["degraded"])

    def test_the_declared_tolerances_are_reported(self):
        document = gm.evaluate(self.repro())
        segment = document["segments"][0]
        self.assertEqual(segment["match_tolerance_s"], gm.MATCH_TOLERANCE_S)
        self.assertEqual(segment["max_interpolation_gap_s"], gm.MAX_INTERPOLATION_GAP_S)


if __name__ == "__main__":
    unittest.main(verbosity=2)
