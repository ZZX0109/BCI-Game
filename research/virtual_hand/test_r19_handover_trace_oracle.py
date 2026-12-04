"""Targeted tests for the pinned DS-H11-110 R19 trace adapter."""
import os
from pathlib import Path
import unittest

from research.virtual_hand import r19_handover_trace_oracle as h11


UNITY_REPO = Path(os.environ.get(
    "NEURALIFE_UNITY_REPO",
    "C:/Users/Ait/Desktop/Neuralife/Unity/Game04-VirtualHand",
))


class R19HandoverTraceOracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = h11.build_result(UNITY_REPO)
        cls.by_scenario = {row["scenario_id"]: row for row in cls.document["scenarios"]}

    def test_all_five_pinned_scenarios_match_independent_owner_sequences(self):
        self.assertEqual(self.document["source_revision"], h11.PINNED_REVISION)
        self.assertEqual(self.document["summary"]["scenarios_processed"], 5)
        self.assertEqual(self.document["summary"]["owner_sequence_matches_frozen_expectation"], 5)
        self.assertEqual(set(self.by_scenario), set(h11.SCENARIOS))
        for result in self.by_scenario.values():
            self.assertTrue(result["owner_sequence_matches"], result["scenario_id"])
            self.assertEqual(result["same_object_owner_overlap_violations"], 0)

    def test_contact_transition_and_executor_join_ids_are_preserved(self):
        total = 0
        for result in self.by_scenario.values():
            total += len(result["transition_trigger_joins"])
            for join in result["transition_trigger_joins"]:
                self.assertGreater(join["triggering_event_sequence"], 0)
                self.assertTrue(join["event_sample_id"])
            self.assertEqual(result["executor"]["command_count"],
                             result["executor"]["command_transition_join_count"])
        self.assertEqual(total, 44)
        self.assertEqual(self.document["summary"]["accepted_transfer_commands"], 2)

    def test_transfer_command_names_both_old_and_new_owner(self):
        for scenario in ("LeftToRightHandover", "RightToLeftHandover"):
            result = self.by_scenario[scenario]
            self.assertEqual(result["handover_counts"], {
                "attempts_started": 1,
                "completed": 1,
                "aborted": 0,
                "pending_unresolved": 0,
            })
            self.assertEqual(len(result["executor_transfer_checks"]), 1)
            transfer = result["executor_transfer_checks"][0]
            self.assertTrue(transfer["matches_transition"])
            self.assertTrue(transfer["accepted"])
            self.assertNotEqual(transfer["previous_owner_hand"], transfer["new_owner_hand"])

    def test_receiver_grasp_is_stable_at_pending_and_completion(self):
        for scenario in ("LeftToRightHandover", "RightToLeftHandover"):
            result = self.by_scenario[scenario]
            checks = result["receiver_grasp_stability_at_transitions"]
            by_type = {item["transition_type"]: item for item in checks
                       if item["transition_type"].startswith("Handover")}
            self.assertEqual(by_type["HandoverPending"]["contact_policy"]["active_fingers"],
                             ["Thumb", "Index"])
            self.assertEqual(len(by_type["HandoverCompleted"]["contact_policy"]["active_fingers"]), 5)
            self.assertTrue(by_type["HandoverCompleted"]["contact_policy"]["satisfied"])

    def test_contact_only_oracle_exposes_the_explicit_transfer_gap(self):
        left_to_right = self.by_scenario["LeftToRightHandover"]
        replay = left_to_right["bimanual_oracle_contact_only_replay"]
        self.assertFalse(replay["owner_sequence_matches_r19"])
        self.assertGreater(replay["refusal_counts"].get("AUTHORITY_BUSY", 0), 0)
        self.assertTrue(left_to_right["executor_transfer_checks"][0]["matches_transition"])
        self.assertEqual(replay["score"]["unknown_release_admitted_as_up"], 0)

    def test_tracking_loss_and_epoch_regression_require_fresh_reacquire(self):
        tracking = self.by_scenario["TrackingLossRecovery"]["tracking_loss_recovery"]
        stale = self.by_scenario["StaleDuplicateProtection"]["fresh_epoch_recovery"]
        self.assertEqual(len(tracking), 1)
        self.assertEqual(len(stale), 1)
        self.assertTrue(tracking[0]["epoch_advanced"])
        self.assertTrue(stale[0]["epoch_advanced"])
        self.assertNotEqual(tracking[0]["cancel_event_sequence"], tracking[0]["reacquire_event_sequence"])

    def test_independent_objects_allow_parallel_distinct_owners(self):
        result = self.by_scenario["IndependentObjects"]
        intervals = result["owner_intervals"]
        left = next(item for item in intervals if item["object_id"] == "202")
        right = next(item for item in intervals if item["object_id"] == "101")
        self.assertEqual(left["hand"], "left")
        self.assertEqual(right["hand"], "right")
        self.assertLess(max(left["start_time_s"], right["start_time_s"]),
                        min(left["end_time_s"], right["end_time_s"]))

    def test_all_seeded_mutations_are_detected_with_source_identity(self):
        checks = self.document["mutation_checks"]
        self.assertEqual(len(checks), 8)
        self.assertTrue(all(item["detected"] for item in checks))
        by_id = {item["mutation_id"]: item for item in checks}
        premature = by_id["handover_completed_before_receiver_power_grasp"]
        self.assertEqual(premature["refusal_code"], "GRASP_CONTACTS_INSUFFICIENT")
        self.assertEqual(premature["first_failing_transition_sequence"], 26)
        self.assertEqual(premature["first_failing_event_sequence"], 881)
        overlap = by_id["simultaneous_same_object_owner_acquire"]
        self.assertEqual(overlap["refusal_code"], "OWNER_OVERLAP")
        self.assertEqual(overlap["first_failing_transition_sequence"], 999999)
        self.assertEqual(overlap["first_failing_event_sequence"], 693)
        late_cancel = by_id["late_old_owner_cancel_after_fresh_receiver_acquire"]
        self.assertEqual(late_cancel["first_failing_event_sequence"], 5)
        self.assertTrue(by_id["reverse_input_arrival_order"]["detected"])

    def test_one_decision_clock_is_used_and_raw_missing_source_time_is_retained(self):
        missing_source_time_count = 0
        for result in self.by_scenario.values():
            policy = result["time_alignment"]
            self.assertEqual(policy["oracle_timestamp_field"], "decision_time_s")
            self.assertEqual(policy["source_timestamp_field"], "source_timestamp_s")
            self.assertTrue(policy["all_contact_event_timestamps_use_same_clock"])
            missing_source_time_count += policy["null_source_timestamps_preserved"]
        self.assertEqual(missing_source_time_count, 30)

    def test_no_device_or_force_measurement_claim(self):
        provenance = self.document["provenance"]
        self.assertEqual(provenance["source_type"], "REPLAY")
        self.assertEqual(provenance["physics_source"], "UNITY_SIMULATION")
        self.assertFalse(provenance["device_measurement"])
        self.assertFalse(provenance["force_or_torque_inference"])

    def test_export_is_deterministic_for_the_same_pinned_inputs(self):
        repeated = h11.build_result(UNITY_REPO)
        self.assertEqual(h11.canonical_json(self.document), h11.canonical_json(repeated))

    def test_unpinned_revision_is_refused(self):
        with self.assertRaises(h11.TraceRefusal) as caught:
            h11.verify_revision(UNITY_REPO, "HEAD")
        self.assertEqual(caught.exception.code, "UNPINNED_REVISION")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
