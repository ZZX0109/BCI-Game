#!/usr/bin/env python3
"""Targeted tests for DS-H13-022 mode arbitration (``interaction-mode-oracle/v1``)."""

import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import interaction_mode_oracle as mo  # noqa: E402


class CorpusTests(unittest.TestCase):
    def test_the_whole_corpus_matches(self):
        summary = mo.build_summary()
        self.assertEqual(summary["case_count"], 15)
        for row in summary["cases"]:
            self.assertTrue(row["matched"], row["case_id"])

    def test_the_three_required_metrics_are_claimed(self):
        summary = mo.build_summary()
        self.assertTrue(summary["at_most_one_completion_per_interaction"])
        self.assertTrue(summary["switch_churn_reported"])
        self.assertTrue(summary["missed_and_duplicate_detected"])

    def test_the_declared_vocabularies_are_complete(self):
        summary = mo.build_summary()
        self.assertEqual(len(summary["refusal_codes"]), 9)
        self.assertEqual(len(summary["finding_codes"]), 10)
        for mode in ("direct", "ray", "dwell", "pinch"):
            self.assertIn(mode, summary["modes"])


class BaselineComparisonTests(unittest.TestCase):
    """The spec demands at least two MEANINGFUL baseline comparisons."""

    def summary(self):
        return mo.build_summary()

    def test_two_baselines_are_declared(self):
        summary = self.summary()
        self.assertEqual(len(summary["baselines"]), 2)
        for arm in summary["baselines"]:
            self.assertTrue(summary["arms_table"][arm]["is_baseline"])

    def test_the_baselines_are_meaningfully_different_from_the_method(self):
        summary = self.summary()
        self.assertTrue(summary["baselines_are_meaningfully_different"])
        for key, value in summary["arm_discrimination"].items():
            self.assertTrue(value, key)

    def test_hysteresis_beats_threshold_only_within_the_band(self):
        arms = self.summary()["arms_table"]
        self.assertGreater(arms["threshold_only"]["within_band"]["switches"],
                           arms["hysteretic_intent_gated"]["within_band"]["switches"])
        self.assertEqual(arms["hysteretic_intent_gated"]["within_band"]["switches"], 0)

    def test_hysteresis_yields_where_stickiness_will_not(self):
        arms = self.summary()["arms_table"]
        self.assertGreaterEqual(arms["hysteretic_intent_gated"]["decisive"]["switches"], 1)
        self.assertEqual(arms["sticky_last_mode"]["decisive"]["switches"], 0)


class ArbitrationTests(unittest.TestCase):
    def episode(self, samples, arm=mo.ARM_HYSTERETIC):
        document = mo.synthetic_document(samples=samples, arm=arm)
        return mo.evaluate(document)["episodes"]["e1"]

    def test_a_sustained_dwell_completes_exactly_once(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_DWELL, 0.95),
                                mo._sample(0.3, mo.MODE_DWELL, 0.95),
                                mo._sample(0.6, mo.MODE_DWELL, 0.95)])
        self.assertEqual(episode["completions"], 1)
        self.assertTrue(episode["at_most_one_completion"])

    def test_a_switch_mid_selection_cannot_recomplete(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_RAY, 0.95),
                                mo._sample(0.3, mo.MODE_RAY, 0.95),
                                mo._sample(0.6, mo.MODE_DWELL, 0.95),
                                mo._sample(0.9, mo.MODE_DWELL, 0.95)])
        self.assertLessEqual(episode["completions"], 1)
        self.assertTrue(episode["at_most_one_completion"])

    def test_pinch_requires_contact(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_PINCH, 0.95, contact=False),
                                mo._sample(0.3, mo.MODE_PINCH, 0.95, contact=False)])
        self.assertEqual(episode["completions"], 0)

    def test_occlusion_holds_the_mode(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_RAY, 0.95),
                                mo._sample(0.3, mo.MODE_RAY, 0.95, occluded=True),
                                mo._sample(0.6, mo.MODE_RAY, 0.95)])
        self.assertGreaterEqual(episode["occlusion_holds"], 1)

    def test_a_lost_hand_aborts(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_RAY, 0.95),
                                mo._sample(0.3, mo.MODE_RAY, 0.95, hand_present=False)])
        self.assertGreaterEqual(episode["aborted"], 1)

    def test_two_hand_contention_is_resolved_and_counted(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_RAY, 0.95, hands_visible=2),
                                mo._sample(0.3, mo.MODE_RAY, 0.95, hands_visible=2)])
        self.assertGreaterEqual(episode["contention"], 1)
        self.assertTrue(episode["at_most_one_completion"])

    def test_switch_churn_is_reported(self):
        episode = self.episode([mo._sample(0.0, mo.MODE_RAY, 0.95),
                                mo._sample(0.3, mo.MODE_DWELL, 0.95)])
        self.assertIn("switch_churn_per_s", episode)

    def test_score_gates_an_occluded_sample(self):
        sample = mo._sample(0.0, mo.MODE_RAY, 0.9, occluded=True)
        self.assertEqual(mo.score(sample, mo.MODE_RAY), 0.0)
        self.assertAlmostEqual(mo.score(sample, mo.MODE_RAY, gate=False), 0.9, places=9)

    def test_score_refuses_an_unknown_mode(self):
        with self.assertRaises(mo.ModeRefusal) as caught:
            mo.score(mo._sample(0.0, mo.MODE_RAY, 0.9), "telepathy")
        self.assertEqual(caught.exception.code, mo.REFUSAL_UNKNOWN_MODE)


class RefusalTests(unittest.TestCase):
    def refuse(self, document):
        with self.assertRaises(mo.ModeRefusal) as caught:
            mo.evaluate(document)
        return caught.exception.code

    def test_a_single_sample_is_refused(self):
        self.assertEqual(self.refuse(mo.synthetic_document(
            samples=[mo._sample(0.0, mo.MODE_RAY, 0.9)])), mo.REFUSAL_SINGLE_SAMPLE)

    def test_an_unknown_mode_is_refused(self):
        document = {"schema": mo.SCHEMA_ID, "frame": "h18_canonical",
                    "arm": mo.ARM_HYSTERETIC,
                    "episodes": [{"episode_id": "e1", "provenance": "predicted",
                                  "samples": [{"t_s": 0.0, "intent": {"telepathy": 0.9}},
                                              {"t_s": 0.3, "intent": {"telepathy": 0.9}}]}]}
        self.assertEqual(self.refuse(document), mo.REFUSAL_UNKNOWN_MODE)

    def test_an_undeclared_frame_is_refused(self):
        self.assertEqual(self.refuse(dict(mo.synthetic_document(), frame="elsewhere")),
                         mo.REFUSAL_UNDECLARED_FRAME)

    def test_a_missing_provenance_is_refused(self):
        document = dict(mo.synthetic_document())
        document["episodes"] = [{"episode_id": "e1", "samples":
                                 document["episodes"][0]["samples"]}]
        self.assertEqual(self.refuse(document), mo.REFUSAL_MIXED_PROVENANCE)

    def test_a_non_finite_sample_is_refused(self):
        document = mo.synthetic_document(
            samples=[mo._sample(0.0, mo.MODE_RAY, 0.9), mo._sample(0.3, mo.MODE_RAY, 0.9)])
        document["episodes"][0]["samples"][1]["t_s"] = float("nan")
        self.assertEqual(self.refuse(document), mo.REFUSAL_NON_FINITE)

    def test_an_empty_document_is_refused(self):
        self.assertEqual(self.refuse({"schema": mo.SCHEMA_ID, "frame": "h18_canonical",
                                      "episodes": []}), mo.REFUSAL_EMPTY)


class ReproducibilityTests(unittest.TestCase):
    def test_the_result_is_byte_identical_under_permutation(self):
        document = mo.synthetic_document()
        permuted = json.loads(json.dumps(document))
        permuted["episodes"] = list(reversed(permuted["episodes"]))
        self.assertEqual(mo.canonical_json(mo.evaluate(document)),
                         mo.canonical_json(mo.evaluate(permuted)))

    def test_the_arbitration_is_reproducible(self):
        document = mo.synthetic_document()
        first = mo.canonical_json(mo.evaluate(document))
        self.assertEqual(first, mo.canonical_json(mo.evaluate(document)))

    def test_the_digest_covers_the_payload(self):
        self.assertNotEqual(mo.evaluate(mo.synthetic_document())["digest"],
                            mo.evaluate(mo.synthetic_document(arm=mo.ARM_STICKY))["digest"])

    def test_declared_thresholds_travel_with_the_result(self):
        result = mo.evaluate(mo.synthetic_document())
        self.assertIn("hysteresis_band", result["thresholds"])
        self.assertEqual(result["rule_priority"][0], "lost_hand_abort")

    def test_the_claim_limits_the_scope(self):
        self.assertIn("not a device", mo.evaluate(mo.synthetic_document())["claim"])


if __name__ == "__main__":
    unittest.main()
