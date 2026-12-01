#!/usr/bin/env python3
"""Targeted tests for DS-H16-021, contract ``feedback-protocol/v1``.

Closed-form, invariant, refusal and mutation coverage. Three invariants carry the
task: the three constructs stay separate with no combined score, the target and
actual delays stay separate, and no clinical inference is made or representable.
"""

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

import feedback_protocol as fp


def case(case_id):
    for entry in fp.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class SeparationTests(unittest.TestCase):
    def test_the_three_constructs_are_separate_blocks(self):
        result = fp.evaluate(fp.synthetic_document())
        self.assertEqual(set(result["constructs"]), set(fp.CONSTRUCTS))
        self.assertFalse(result["single_construct_score"])
        for forbidden in ("embodiment_score", "total", "combined"):
            self.assertNotIn(forbidden, result)

    def test_the_target_and_actual_delay_are_two_fields(self):
        result = fp.evaluate(fp.synthetic_document())
        for row in result["conditions"]:
            self.assertIn("target_delay_s", row)
            self.assertIn("actual_mean_delay_s", row)
            self.assertAlmostEqual(row["asynchrony_mean_s"],
                                   row["actual_mean_delay_s"] - row["target_delay_s"],
                                   places=9)
        self.assertTrue(result["target_and_actual_delay_separate"])

    def test_no_clinical_inference_and_no_clinical_key(self):
        result = fp.evaluate(fp.synthetic_document())
        self.assertFalse(result["clinical_inference"])
        self.assertEqual(result["clinical_key_scan"], [])
        self.assertIn(fp.FINDING_NO_CLINICAL, result["finding_codes"])
        self.assertIn("no clinical", result["claim"])

    def test_a_clinical_request_is_refused(self):
        document = dict(fp.synthetic_document(), clinical_outcome="recovery")
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_CLINICAL_REQUESTED)


class ProtocolTests(unittest.TestCase):
    def test_all_five_modalities_are_supported(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("m{}".format(index), modality, events=1)
                        for index, modality in enumerate(fp.MODALITIES)],
            declared_dose={modality: 1 for modality in fp.MODALITIES})
        result = fp.evaluate(document)
        self.assertEqual(sorted(result["modalities"]), sorted(fp.MODALITIES))

    def test_a_drifting_delay_is_detected(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("drift", "tactile", 0.0,
                                      [0.0, 0.01, 0.02, 0.03, 0.04], events=5)],
            declared_dose={"tactile": 5})
        result = fp.evaluate(document)
        self.assertIn(fp.FINDING_DELAY_DRIFT, result["finding_codes"])
        self.assertGreater(result["conditions"][0]["delay_drift_s_per_event"], 0.005)

    def test_a_steady_delay_does_not_look_like_drift(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("steady", "visual", 0.03,
                                      [0.03, 0.03, 0.03], events=3)],
            declared_dose={"visual": 3})
        result = fp.evaluate(document)
        self.assertNotIn(fp.FINDING_DELAY_DRIFT, result["finding_codes"])

    def test_a_spatial_reversal_is_detected(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("rev", "visual", reversal=True, events=3)],
            declared_dose={"visual": 3})
        result = fp.evaluate(document)
        self.assertIn(fp.FINDING_SPATIAL_REVERSAL, result["finding_codes"])
        self.assertLess(result["constructs"][fp.CONSTRUCT_OWNERSHIP]["mean_congruence"], 0.0)

    def test_an_asynchrony_is_the_signed_difference(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("late", "visual", 0.0, [0.05, 0.05], events=2)],
            declared_dose={"visual": 2})
        result = fp.evaluate(document)
        self.assertGreater(result["conditions"][0]["asynchrony_mean_s"], 0.0)
        self.assertFalse(result["asynchrony"]["late"]["within_tolerance"])

    def test_the_prediction_error_is_reported(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("pe", "proprioceptive", gain=1.2, events=3)],
            declared_dose={"proprioceptive": 3})
        result = fp.evaluate(document)
        self.assertGreater(result["constructs"][fp.CONSTRUCT_SELF_LOCATION]
                           ["mean_prediction_error_m"], 0.0)


class AssistanceTests(unittest.TestCase):
    def test_hidden_assistance_is_suspected_and_never_credited(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("hidden", "visual", gain=1.6, events=3)],
            declared_dose={"visual": 3})
        result = fp.evaluate(document)
        self.assertIn(fp.FINDING_HIDDEN_ASSISTANCE, result["finding_codes"])
        finding = [row for row in result["findings"]
                   if row["code"] == fp.FINDING_HIDDEN_ASSISTANCE][0]
        self.assertIs(finding["detail"]["credited"], False)

    def test_declared_assistance_is_not_reported_as_hidden(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("declared", "visual", gain=1.6,
                                      assistance=True, events=3)],
            declared_dose={"visual": 3})
        result = fp.evaluate(document)
        self.assertNotIn(fp.FINDING_HIDDEN_ASSISTANCE, result["finding_codes"])


class RefusalTests(unittest.TestCase):
    def test_a_dose_mismatch_is_refused(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("d", "visual", events=2)],
            declared_dose={"visual": 5})
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_DOSE_MISMATCH)

    def test_a_missing_modality_is_refused_with_its_own_code(self):
        # the more specific code must win over the count mismatch
        document = fp.synthetic_document(
            conditions=[fp._condition("d", "visual", events=1)],
            declared_dose={"visual": 1, "tactile": 1})
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_MISSING_MODALITY)

    def test_an_undeclared_frame_is_refused(self):
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(dict(fp.synthetic_document(), frame="world"))
        self.assertEqual(caught.exception.code, fp.REFUSAL_UNDECLARED_FRAME)

    def test_a_non_finite_delay_is_refused(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("nf", "visual", 0.0, [float("nan")], events=1)],
            declared_dose={"visual": 1})
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_NON_FINITE)

    def test_an_unknown_modality_is_refused(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("u", "telepathy", events=1)],
            declared_dose={"telepathy": 1})
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_UNKNOWN_ENUM)

    def test_the_vocabularies_are_unique(self):
        self.assertEqual(len(fp.ALL_REFUSALS), len(set(fp.ALL_REFUSALS)))
        self.assertEqual(len(fp.ALL_FINDINGS), len(set(fp.ALL_FINDINGS)))


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = fp.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_the_protocol_is_reproducible(self):
        document = fp.synthetic_document()
        first = fp.canonical_json(fp.evaluate(document))
        self.assertEqual(first, fp.canonical_json(fp.evaluate(document)))
        summary = fp.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = fp.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(fp.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H16-021")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(fp.synthetic_document(), handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(fp.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], fp.RESULT_SCHEMA)


class GeneratedDoseTests(unittest.TestCase):
    """The rework: counts come from generated records, invalid counts are refused."""

    def test_a_large_declared_dose_emits_that_many_records(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("adv", "visual", events=99)],
            declared_dose={"visual": 99})
        result = fp.evaluate(document)
        self.assertEqual(result["dose"]["generated"]["visual"], 99)
        parsed = fp.parse_document(document)
        rows = fp.generate_events(parsed["conditions"][0])
        self.assertEqual(len(rows), 99)
        self.assertEqual(len({row["event_id"] for row in rows}), 99)
        for row in rows:
            self.assertEqual(row["modality"], "visual")
            self.assertIn("actual_delay_s", row)

    def test_counts_are_derived_from_records_not_from_the_declaration(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("adv", "visual", events=4)],
            declared_dose={"visual": 4})
        result = fp.evaluate(document)
        parsed = fp.parse_document(document)
        derived = len(fp.generate_events(parsed["conditions"][0]))
        self.assertEqual(result["dose"]["generated"]["visual"], derived)

    def test_a_negative_declared_count_is_refused(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("neg", "visual", events=-2)], declared_dose=None)
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_NEGATIVE_DOSE)

    def test_a_fractional_declared_count_is_refused_not_truncated(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("frac", "visual", events=1.9)], declared_dose=None)
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_MALFORMED)

    def test_a_dose_mismatch_is_still_refused(self):
        document = fp.synthetic_document(
            conditions=[fp._condition("m", "visual", events=2)], declared_dose={"visual": 5})
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_DOSE_MISMATCH)


class ModalityLevelValidationTests(unittest.TestCase):
    """The second rework: both levels validate, and replay is not measured delivery."""

    def test_a_fractional_modality_declaration_is_refused(self):
        document = dict(fp.synthetic_document(
            conditions=[fp._condition("v", "visual", events=1)],
            declared_dose={"visual": 1.9}))
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_MALFORMED)

    def test_a_negative_modality_declaration_is_refused(self):
        document = dict(fp.synthetic_document(
            conditions=[fp._condition("v", "visual", events=1)],
            declared_dose={"visual": -1}))
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_NEGATIVE_DOSE)

    def test_a_boolean_modality_declaration_is_refused(self):
        document = dict(fp.synthetic_document(
            conditions=[fp._condition("v", "visual", events=1)],
            declared_dose={"visual": True}))
        with self.assertRaises(fp.FeedbackRefusal) as caught:
            fp.evaluate(document)
        self.assertEqual(caught.exception.code, fp.REFUSAL_MALFORMED)

    def test_a_valid_modality_declaration_still_passes(self):
        result = fp.evaluate(fp.synthetic_document())
        self.assertEqual(result["dose"]["generated"], result["dose"]["declared"])

    def test_generated_rows_are_labelled_as_replay(self):
        parsed = fp.parse_document(fp.synthetic_document())
        rows = fp.generate_events(parsed["conditions"][0])
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(row["origin"], "generated_replay")

    def test_the_result_distinguishes_replay_from_measured_delivery(self):
        result = fp.evaluate(fp.synthetic_document())
        dose = result["dose"]
        self.assertTrue(dose["generated_rows_are_replay"])
        self.assertFalse(dose["measured_delivery_available"])
        self.assertIn("not measured delivery", dose["note"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
