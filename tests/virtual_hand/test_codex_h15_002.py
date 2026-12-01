import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from tools.virtual_hand.verify_authority_ledger import (
    LedgerRefusal,
    refusal_result,
    verify_document,
)


def layer(values, provenance):
    return {"values": list(values), "provenance": provenance}


def sample(sample_id, timestamp, user, assistance, authority, final, counterfactual, contribution=None):
    value = {
        "sample_id": sample_id,
        "timestamp_s": timestamp,
        "assistance_authority": authority,
        "active_user": layer(user, "MODEL_PREDICTION"),
        "assistance_command": layer(assistance, "ASSISTANCE_COMMAND"),
        "final_output": layer(final, "FINAL_OUTPUT"),
        "counterfactual_no_assistance": layer(counterfactual, "COUNTERFACTUAL_NO_ASSISTANCE"),
    }
    if contribution is not None:
        value["declared_assistance_contribution"] = list(contribution)
    return value


def document(samples=None):
    return {
        "schema": "authority-ledger/v1",
        "control_count": 3,
        "bounds": [[-1.0, 1.0], [0.0, 1.0], [-0.5, 0.5]],
        "tolerance": 1e-9,
        "samples": samples or [
            sample("zero", 0.0, [0.2, 0.4, -0.1], [0.8, 0.8, 0.8], 0.0,
                   [0.2, 0.4, -0.1], [0.2, 0.4, -0.1], [0.0, 0.0, 0.0]),
            sample("dynamic", 0.1, [0.2, 0.4, -0.1], [0.4, -0.4, 0.8], 0.5,
                   [0.4, 0.2, 0.3], [0.2, 0.4, -0.1], [0.2, -0.2, 0.4]),
            sample("projected", 0.2, [0.9, 0.9, 0.4], [0.5, 0.5, 0.5], 1.0,
                   [1.0, 1.0, 0.5], [0.9, 0.9, 0.4], [0.1, 0.1, 0.1]),
        ],
    }


class AuthorityLedgerTests(unittest.TestCase):
    def test_zero_dynamic_and_full_authority_closed_forms(self):
        result = verify_document(document())
        self.assertEqual(result["summary"]["status"], "PASS")
        self.assertEqual(result["summary"]["pass_count"], 3)
        self.assertEqual(result["samples"][1]["recomputed"]["final_output"], [0.4, 0.2, 0.30000000000000004])

    def test_projection_loss_is_separate_from_requested_assistance(self):
        entry = verify_document(document())["samples"][2]
        self.assertEqual(entry["recomputed"]["requested_assistance"], [0.5, 0.5, 0.5])
        for actual, expected in zip(entry["recomputed"]["realized_assistance"], [0.1, 0.1, 0.1]):
            self.assertAlmostEqual(actual, expected, places=12)
        for actual, expected in zip(entry["recomputed"]["safety_projection_delta"], [-0.4, -0.4, -0.4]):
            self.assertAlmostEqual(actual, expected, places=12)

    def test_all_four_declared_layers_remain_separate(self):
        entry = verify_document(document())["samples"][1]
        self.assertEqual(
            set(entry["layers"]),
            {"active_user", "assistance_command", "pre_projection", "final_output", "counterfactual_no_assistance"},
        )

    def test_absent_contribution_stays_unverified(self):
        value = document()
        del value["samples"][0]["declared_assistance_contribution"]
        result = verify_document(value)
        self.assertEqual(result["samples"][0]["checks"]["declared_contribution"]["status"], "UNVERIFIED")
        self.assertEqual(result["summary"]["unverified_contribution_count"], 1)

    def test_wrong_final_fails_without_overwriting_readback(self):
        value = document()
        value["samples"][1]["final_output"]["values"][0] = 0.9
        result = verify_document(value)
        entry = result["samples"][1]
        self.assertEqual(entry["status"], "FAIL")
        self.assertEqual(entry["layers"]["final_output"][0], 0.9)
        self.assertEqual(entry["recomputed"]["final_output"][0], 0.4)
        self.assertIn("FINAL_OUTPUT_MISMATCH", entry["findings"])

    def test_wrong_counterfactual_fails_independently(self):
        value = document()
        value["samples"][0]["counterfactual_no_assistance"]["values"][2] = 0.2
        entry = verify_document(value)["samples"][0]
        self.assertEqual(entry["checks"]["final_output"]["status"], "PASS")
        self.assertEqual(entry["checks"]["counterfactual"]["status"], "FAIL")

    def test_wrong_declared_contribution_fails(self):
        value = document()
        value["samples"][1]["declared_assistance_contribution"][0] = 0.7
        entry = verify_document(value)["samples"][1]
        self.assertEqual(entry["checks"]["declared_contribution"]["status"], "FAIL")
        self.assertIn("CONTRIBUTION_MISMATCH", entry["findings"])

    def test_provenance_conflation_is_refused(self):
        value = document()
        value["samples"][0]["assistance_command"]["provenance"] = "MEASURED"
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "PROVENANCE_CONFLATION")

    def test_authority_below_zero_and_above_one_are_refused(self):
        for authority in (-0.001, 1.001):
            value = document()
            value["samples"][0]["assistance_authority"] = authority
            with self.subTest(authority=authority), self.assertRaises(LedgerRefusal) as caught:
                verify_document(value)
            self.assertEqual(caught.exception.code, "AUTHORITY_OUT_OF_RANGE")

    def test_non_finite_values_are_refused(self):
        for bad in (math.nan, math.inf, -math.inf):
            value = document()
            value["samples"][0]["active_user"]["values"][0] = bad
            with self.subTest(bad=bad), self.assertRaises(LedgerRefusal) as caught:
                verify_document(value)
            self.assertEqual(caught.exception.code, "NON_FINITE")

    def test_dimension_mismatch_is_refused(self):
        value = document()
        value["samples"][0]["final_output"]["values"].pop()
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "DIMENSION_MISMATCH")

    def test_duplicate_ids_are_refused(self):
        value = document()
        value["samples"][1]["sample_id"] = "zero"
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "DUPLICATE_SAMPLE_ID")

    def test_non_monotonic_time_is_refused(self):
        value = document()
        value["samples"][1]["timestamp_s"] = 0.0
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "NON_MONOTONIC_TIME")

    def test_invalid_bounds_are_refused(self):
        value = document()
        value["bounds"][0] = [1.0, -1.0]
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "INVALID_BOUNDS")

    def test_unknown_schema_is_refused(self):
        value = document()
        value["schema"] = "authority-ledger/v0"
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "SCHEMA_MISMATCH")

    def test_results_are_byte_stable(self):
        first = json.dumps(verify_document(document()), sort_keys=True, separators=(",", ":"))
        second = json.dumps(verify_document(copy.deepcopy(document())), sort_keys=True, separators=(",", ":"))
        self.assertEqual(first, second)

    def test_input_order_is_semantic_and_not_silently_sorted(self):
        value = document()
        value["samples"].reverse()
        with self.assertRaises(LedgerRefusal) as caught:
            verify_document(value)
        self.assertEqual(caught.exception.code, "NON_MONOTONIC_TIME")

    def test_refusal_result_is_deterministic_and_redacted(self):
        error = LedgerRefusal("TEST", "$.secret", "invalid")
        first = refusal_result(error)
        second = refusal_result(error)
        self.assertEqual(first, second)
        self.assertEqual(first["summary"]["status"], "REFUSED")
        self.assertNotIn("credential", json.dumps(first).lower())

    def test_result_limits_reject_human_and_device_inference(self):
        limits = verify_document(document())["limits"]
        self.assertEqual(limits["evidence_kind"], "software_or_synthetic_only")
        self.assertIn("human intent", limits["does_not_prove"])
        self.assertIn("device measurement", limits["does_not_prove"])


if __name__ == "__main__":
    unittest.main()
