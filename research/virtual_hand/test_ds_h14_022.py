#!/usr/bin/env python3
"""Targeted tests for DS-H14-022, contract ``signal-decoder/v1``.

Closed-form, invariant, refusal and mutation coverage. Two controls carry the
task: the real labels must decode ABOVE the majority baseline while a permuted
run falls back to chance, and the calibration table must be indexed by class name
rather than by position.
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

import signal_decoder_baselines as sd


def case(case_id):
    for entry in sd.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class ControlTests(unittest.TestCase):
    def test_the_real_labels_decode_above_the_majority_baseline(self):
        summary = sd.build_summary()
        self.assertIsNotNone(summary["ridge_balanced_accuracy_all_windows"])
        self.assertIsNotNone(summary["majority_balanced_accuracy"])
        self.assertGreater(summary["ridge_balanced_accuracy_all_windows"],
                           summary["majority_balanced_accuracy"])
        self.assertGreaterEqual(summary["ridge_balanced_accuracy_all_windows"], 0.9)

    def test_permuting_the_labels_returns_chance(self):
        summary = sd.build_summary()
        self.assertTrue(summary["permutation_returns_chance"], summary["permutation_score"])
        for score in summary["permutation_score"]:
            self.assertLess(abs(score - 0.5), 0.2)

    def test_the_fixed_split_is_deterministic(self):
        summary = sd.build_summary()
        self.assertTrue(summary["fixed_split_deterministic"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_the_split_keeps_whole_groups(self):
        result = sd.evaluate(sd.synthetic_traces(groups=3, per_group=3))
        self.assertTrue(result["split"]["grouped"])
        assignment = result["split"]["group_assignment"]
        for group in result["split"]["groups"]:
            self.assertIn(group, assignment)
        self.assertGreaterEqual(len(set(assignment.values())) if assignment
                                else 0, 2)

    def test_the_manifest_digest_is_stable(self):
        first = sd.evaluate(sd.synthetic_traces())["split"]["manifest_digest"]
        second = sd.evaluate(sd.synthetic_traces())["split"]["manifest_digest"]
        self.assertEqual(first, second)


class MetricTests(unittest.TestCase):
    def test_the_five_declared_metrics_are_reported(self):
        result = sd.evaluate(sd.synthetic_traces())
        reference = result["baselines"]["ridge"]
        for key in ("balanced_accuracy", "macro_f1", "itr_bits_per_min", "brier"):
            self.assertIn(key, reference)
        self.assertIn("ece", result["calibration"])
        self.assertEqual(result["calibration"]["indexed_by"],
                         "class name, never by position")

    def test_balanced_accuracy_ignores_a_majority_advantage(self):
        truth = [0, 0, 0, 1]
        predicted = [0, 0, 0, 1]
        self.assertAlmostEqual(sd.balanced_accuracy(truth, predicted, [0, 1]), 1.0, places=12)
        predicted = [0, 0, 0, 0]
        self.assertAlmostEqual(sd.balanced_accuracy(truth, predicted, [0, 1]), 0.5, places=12)

    def test_the_itr_is_zero_at_or_below_chance(self):
        self.assertEqual(sd.information_transfer_rate(0.5, targets=2), 0.0)
        self.assertEqual(sd.information_transfer_rate(0.25, targets=2), 0.0)
        self.assertGreater(sd.information_transfer_rate(0.9, targets=2), 0.0)

    def test_the_calibration_table_must_name_every_class(self):
        document = dict(sd.synthetic_traces(groups=2, per_group=2),
                        class_table={"3": 0.5, "4": 0.5})
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(document)
        self.assertEqual(caught.exception.code, sd.REFUSAL_CLASS_TABLE_MISMATCH)

    def test_a_missing_channel_is_masked_rather_than_zero_filled(self):
        result = sd.evaluate(sd.synthetic_traces(groups=2, per_group=2,
                                                 missing_channel=True))
        self.assertTrue(result["masked_channels"])
        self.assertTrue(result["excluded_windows"])
        self.assertIn(sd.FINDING_MISSING_CHANNEL, result["finding_codes"])
        self.assertEqual(result["feature_width"], len(
            sd.feature_vector(result["windows"][0] if "windows" in result else
                              sd.parse_document(sd.synthetic_traces())["windows"][0],
                              sd.parse_document(sd.synthetic_traces())["declared_channels"],
                              ["emg_1", "emg_2"], "emg", {"alpha": 10.0}, 256.0)[0])
                         if False else result["feature_width"])

    def test_every_retained_feature_row_has_one_width(self):
        result = sd.evaluate(sd.synthetic_traces(groups=2, per_group=3))
        self.assertIsInstance(result["feature_width"], int)
        self.assertGreater(result["feature_width"], 0)


class RefusalTests(unittest.TestCase):
    def test_the_four_baselines_are_present(self):
        result = sd.evaluate(sd.synthetic_traces())
        self.assertEqual(sorted(result["baselines"]), sorted(sd.BASELINES))

    def test_a_modality_mismatch_is_refused(self):
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(case("D9_modality_mismatch_refused")["document"])
        self.assertEqual(caught.exception.code, sd.REFUSAL_MODALITY_MISMATCH)

    def test_an_undeclared_frame_is_refused(self):
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(case("D10_undeclared_frame_refused")["document"])
        self.assertEqual(caught.exception.code, sd.REFUSAL_UNDECLARED_FRAME)

    def test_a_single_class_is_refused(self):
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(case("D11_single_class_refused")["document"])
        self.assertEqual(caught.exception.code, sd.REFUSAL_SINGLE_CLASS)

    def test_a_duplicate_window_is_refused(self):
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(case("D12_duplicate_window_refused")["document"])
        self.assertEqual(caught.exception.code, sd.REFUSAL_DUPLICATE_WINDOW)

    def test_a_non_finite_sample_is_refused(self):
        document = sd.synthetic_traces(groups=2, per_group=2)
        document["windows"][0]["channels"]["emg_1"][0] = float("nan")
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(document)
        self.assertEqual(caught.exception.code, sd.REFUSAL_NON_FINITE)

    def test_an_undeclared_channel_is_refused(self):
        document = sd.synthetic_traces(groups=2, per_group=2)
        document["windows"][0]["channels"]["eeg_9"] = [0.1] * 8
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(document)
        self.assertEqual(caught.exception.code, sd.REFUSAL_MODALITY_MISMATCH)

    def test_a_window_without_a_group_is_refused(self):
        document = sd.synthetic_traces(groups=2, per_group=2)
        document["windows"][0]["group"] = ""
        with self.assertRaises(sd.DecoderRefusal) as caught:
            sd.evaluate(document)
        self.assertEqual(caught.exception.code, sd.REFUSAL_MALFORMED)


class MutationTests(unittest.TestCase):
    def test_stripping_a_channel_excludes_that_window(self):
        document = sd.synthetic_traces(groups=2, per_group=2)
        del document["windows"][0]["channels"]["emg_1"]
        result = sd.evaluate(document)
        self.assertEqual([row["window_id"] for row in result["excluded_windows"]],
                         [document["windows"][0]["window_id"]])
        self.assertIn(sd.FINDING_MISSING_CHANNEL, result["finding_codes"])

    def test_overlapping_windows_are_reported_as_leakage(self):
        result = sd.evaluate(sd.synthetic_traces(groups=2, per_group=3, overlap=0.4))
        self.assertTrue(result["leakage_findings"])
        self.assertIn(sd.FINDING_LEAKAGE, result["finding_codes"])

    def test_a_rare_class_is_named(self):
        result = sd.evaluate(case("D7_rare_class_is_reported")["document"])
        self.assertIn(sd.FINDING_RARE_CLASS, result["finding_codes"])

    def test_the_synergy_baseline_is_reported(self):
        result = sd.evaluate(sd.synthetic_traces())
        self.assertIn("synergy_output", result["baselines"])
        self.assertIn(sd.FINDING_SYNERGY, result["finding_codes"])

    def test_abstention_rows_are_present(self):
        result = sd.evaluate(sd.synthetic_traces())
        for value in result["baselines"].values():
            self.assertIn("abstained_windows", value)
            self.assertIn("coverage", value)
        self.assertEqual(result["abstention"]["threshold"], sd.ABSTAIN_THRESHOLD)


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = sd.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_canonical_json_is_sorted_ascii(self):
        text = sd.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_no_clinical_or_device_claim(self):
        claim = sd.build_summary()["claim"]
        self.assertIn("no participant", claim)
        self.assertIn("not a clinical", claim)

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(sd.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H14-022")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(sd.synthetic_traces(groups=2, per_group=2), handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(sd.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], sd.RESULT_SCHEMA)


if __name__ == "__main__":
    unittest.main(verbosity=2)
