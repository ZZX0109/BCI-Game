"""Targeted parser, identity-join and pinned R19 integration checks for H09-110."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from research.virtual_hand import r19_grasp_trace_adapter as adapter


class R19GraspTraceAdapterTests(unittest.TestCase):
    def test_unpinned_revision_is_refused(self):
        with self.assertRaises(adapter.AdapterRefusal) as caught:
            adapter._verify_revision(Path("."), "main")
        self.assertEqual(caught.exception.code, "UNPINNED_REVISION")

    def test_malformed_ndjson_is_typed_refusal(self):
        with self.assertRaises(adapter.AdapterRefusal) as caught:
            adapter._json_lines(b"{not-json}\n", "bad.ndjson")
        self.assertEqual(caught.exception.code, "MALFORMED_NDJSON")

    def test_reset_prelude_is_counted_and_never_joined_to_scenario(self):
        rows = [{"scenario_id": "R19_RESET", "sample_id": "reset"},
                {"scenario_id": "FinePinch", "sample_id": "scenario"}]
        selected, reset = adapter._scenario_rows(rows, "FinePinch", "fixture")
        self.assertEqual([row["sample_id"] for row in selected], ["scenario"])
        self.assertEqual(reset, 1)

    def test_active_contact_joins_geometry_by_object_hand_finger_epoch_revision(self):
        geometry = [{"object_id": 101, "_hand": "left", "finger": "thumb",
                     "source_epoch": 5, "revision": 94,
                     "source_timestamp": 0.15, "sample_id": "CG-1"}]
        events = [{"object_id": 101, "_hand": "left", "finger": "thumb",
                   "source_epoch": 5, "revision": 94,
                   "source_timestamp": 0.15, "phase": "acquire", "contact_event": "Down"},
                  # Down and Contact are lifecycle mirrors for the same channel;
                  # they must contribute one fingertip, not two.
                  {"object_id": 101, "_hand": "left", "finger": "thumb",
                   "source_epoch": 5, "revision": 94,
                   "source_timestamp": 0.15, "phase": "acquire", "contact_event": "Contact"}]
        snapshots, failures = adapter._active_snapshots(geometry, events)
        self.assertEqual(failures, {})
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(len(snapshots[0]["contacts"]), 1)

    def test_active_event_without_same_epoch_revision_geometry_is_not_silently_used(self):
        geometry = [{"object_id": 101, "_hand": "left", "finger": "thumb",
                     "source_epoch": 4, "revision": 94,
                     "source_timestamp": 0.15, "sample_id": "CG-1"}]
        events = [{"object_id": 101, "_hand": "left", "finger": "thumb",
                   "source_epoch": 5, "revision": 94,
                   "source_timestamp": 0.15, "phase": "acquire", "contact_event": "Down"}]
        snapshots, failures = adapter._active_snapshots(geometry, events)
        self.assertEqual(snapshots, [])
        self.assertEqual(failures["ACTIVE_EVENT_WITHOUT_GEOMETRY"], 1)

    def test_pinned_results_owner_labels_preserve_sequence_and_simultaneity(self):
        results = """| Scenario | Live constraint samples | Observed owners |
| --- | ---: | --- |
| LeftToRightHandover | 19 | Left then Right |
| IndependentObjects | 32 | Left and Right simultaneously |
| InsufficientContactRefusal | 0 | none |
"""
        self.assertEqual(adapter._scenario_owner_expectation(results, "LeftToRightHandover"),
                         {"source_text": "Left then Right", "hands": ["Left", "Right"], "mode": "sequence"})
        self.assertEqual(adapter._scenario_owner_expectation(results, "IndependentObjects")["mode"], "simultaneous")
        self.assertEqual(adapter._scenario_owner_expectation(results, "InsufficientContactRefusal")["hands"], [])

    def test_simultaneous_ownership_refuses_missing_fixed_step_identity(self):
        # Without a fixed-step ID, rows from separate times could be grouped
        # under None and incorrectly reported as simultaneous.
        main_rows = [
            {"has_owner": True, "owner_hand": "Left", "object_id": "A", "timestamp_s": 1.0},
            {"has_owner": True, "owner_hand": "Right", "object_id": "B", "timestamp_s": 2.0},
        ]
        with self.assertRaises(adapter.AdapterRefusal) as caught:
            adapter._owner_evidence(
                {"transitions": []}, main_rows, [],
                {"mode": "simultaneous", "hands": ["Left", "Right"]},
            )
        self.assertEqual(caught.exception.code, "INVALID_FIXED_STEP_INDEX")

    def test_five_pinned_r19_scenarios_keep_refusals_mismatches_and_source_provenance(self):
        result = adapter.build_result(adapter.DEFAULT_UNITY_REPO)
        self.assertEqual(result["source_revision"], adapter.PINNED_REVISION)
        self.assertEqual(result["scenario_count"], 5)
        self.assertTrue(result["all_expected_scenarios_loaded"])
        self.assertTrue(result["all_owner_coverage_matches"])
        scenarios = {row["scenario_id"]: row for row in result["scenarios"]}
        self.assertEqual(set(scenarios), set(adapter.EXPECTED_SCENARIOS))
        self.assertEqual(scenarios["LeftToRightHandover"]["owner_evidence"]["observed_owner_hands_in_rigidbody_trace"],
                         ["Left", "Right"])
        self.assertIsNotNone(scenarios["IndependentObjects"]["owner_evidence"]["simultaneous_distinct_object_ownership_witness"])
        insufficient = scenarios["InsufficientContactRefusal"]
        self.assertEqual(insufficient["geometry_snapshots"], 0)
        self.assertEqual(insufficient["scenario_refusal"]["code"], "NO_ACTIVE_CONTACTS")
        self.assertTrue(insufficient["no_contact_refusal_match"])
        pinch = scenarios["FinePinch"]
        self.assertGreater(pinch["taxonomy_mismatch_count"], 0)
        self.assertEqual(pinch["first_mismatch"]["predicted"], "power")
        for scenario in result["scenarios"]:
            if scenario["geometry_snapshots"]:
                self.assertEqual(scenario["source_coverage"]["contact_truth_source_counts"],
                                 {"InferredContact": scenario["source_coverage"]["contact_trace_records"]})
                self.assertEqual(scenario["source_coverage"]["event_geometry_join_failures"], {})
                self.assertEqual(scenario["normal_removed_ablation_refusals"],
                                 scenario["evaluated_snapshots"])

    def test_exact_pinned_run_is_byte_deterministic(self):
        first = adapter.canonical_json(adapter.build_result(adapter.DEFAULT_UNITY_REPO))
        second = adapter.canonical_json(adapter.build_result(adapter.DEFAULT_UNITY_REPO))
        self.assertEqual(first, second)
        payload = json.loads(first)
        self.assertEqual(payload["measurement_level"], "PINNED_R19_UNITY_SIMULATION_REPLAY")
        self.assertIn("no grip force", payload["claim"])


if __name__ == "__main__":
    unittest.main()
