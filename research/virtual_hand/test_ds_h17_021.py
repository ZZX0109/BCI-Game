#!/usr/bin/env python3
"""Targeted tests for DS-H17-021, contract ``adaptive-dose/v1``.

Closed-form, invariant, refusal and mutation coverage. Three invariants carry the
task: the dose must be fully recomputable from the event log, difficulty must stay
inside its declared bounds, and missing evidence must never upgrade difficulty.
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

import adaptive_dose as ad


def case(case_id):
    for entry in ad.build_cases():
        if entry["case_id"] == case_id:
            return entry
    raise AssertionError(case_id)


class DoseTests(unittest.TestCase):
    def test_dose_accumulates_across_paradigms(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertAlmostEqual(result["dose"]["total_dose_units"], 45.0, places=9)
        self.assertEqual(sorted(result["dose"]["per_paradigm"]), ["grasp", "reach"])
        # the breakdown is keyed by UNIT now, so the value is read through its unit
        self.assertAlmostEqual(result["dose"]["per_paradigm"]["reach"]["repetitions"],
                               18.0, places=9)

    def test_dose_is_fully_recomputable_by_replay(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertTrue(result["dose_replay_matches"])
        self.assertIn(ad.FINDING_REPLAY, result["finding_codes"])
        events = ad.synthetic_document()["events"]
        ordered = sorted(events, key=lambda row: (row["session_id"], row["t_s"],
                                                 row["event_id"]))
        self.assertAlmostEqual(ad.accumulate(list(reversed(ordered)))["total_dose_units"],
                               ad.accumulate(ordered)["total_dose_units"], places=9)

    def test_dose_is_split_per_session_and_per_unit(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertEqual(sorted(result["dose"]["per_session"]), ["s1", "s2"])
        self.assertIn("repetitions", result["dose"]["per_unit"])


class PolicyTests(unittest.TestCase):
    def test_three_policies_are_compared(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertEqual(sorted(result["policies"]), sorted(ad.POLICIES))

    def test_the_fixed_policy_never_adapts(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertEqual(result["policies"]["fixed"]["changes"], 0)

    def test_the_threshold_policy_adapts_on_a_clear_run(self):
        document = ad.synthetic_document(
            events=[ad._event("t{}".format(i), "reach", "s1", float(i), 10.0, "hit", 0.9)
                    for i in range(6)],
            policies=["threshold"])
        result = ad.evaluate(document)
        self.assertGreaterEqual(result["policies"]["threshold"]["changes"], 1)

    def test_difficulty_stays_within_bounds_on_a_long_run(self):
        document = ad.synthetic_document(
            events=[ad._event("b{}".format(i), "reach", "s1", float(i), 10.0, "hit", 0.99)
                    for i in range(15)])
        result = ad.evaluate(document)
        for value in result["policies"].values():
            self.assertTrue(value["all_in_bounds"])
            self.assertLessEqual(value["final_difficulty"], ad.DIFFICULTY_MAX)
            self.assertGreaterEqual(value["final_difficulty"], ad.DIFFICULTY_MIN)
        self.assertIn(ad.FINDING_BOUNDED, result["finding_codes"])

    def test_no_step_exceeds_the_declared_step_size(self):
        document = ad.synthetic_document(
            events=[ad._event("c{}".format(i), "reach", "s1", float(i), 10.0, "hit", 0.99)
                    for i in range(8)],
            policies=["bounded_adaptive"])
        result = ad.evaluate(document)
        self.assertLessEqual(result["policies"]["bounded_adaptive"]["max_step_taken"],
                             ad.DIFFICULTY_STEP + 1e-12)

    def test_performance_oscillation_is_counted(self):
        document = ad.synthetic_document(
            events=[ad._event("o1", "reach", "s1", 0.0, 10.0, "hit", 0.95),
                    ad._event("o2", "reach", "s1", 1.0, 10.0, "miss", 0.05),
                    ad._event("o3", "reach", "s1", 2.0, 10.0, "hit", 0.95)],
            policies=["bounded_adaptive"])
        result = ad.evaluate(document)
        self.assertGreaterEqual(result["policies"]["bounded_adaptive"]["oscillations"], 1)
        self.assertIn(ad.FINDING_OSCILLATION, result["finding_codes"])


class EvidenceTests(unittest.TestCase):
    def test_missing_evidence_never_upgrades_difficulty(self):
        document = ad.synthetic_document(
            events=[ad._event("m1", "reach", "s1", 0.0, 10.0, None, None),
                    ad._event("m2", "reach", "s1", 1.0, 10.0, "missing", None)],
            policies=["bounded_adaptive", "threshold"])
        result = ad.evaluate(document)
        self.assertTrue(result["missing_evidence_never_upgrades"])
        for value in result["policies"].values():
            for row in value["trace"]:
                if row["reason"] and "missing" in row["reason"]:
                    self.assertNotEqual(row["action"], "up")
            self.assertEqual(value["changes"], 0)
        self.assertIn(ad.FINDING_HELD_ON_MISSING, result["finding_codes"])

    def test_a_safety_flag_freezes_difficulty(self):
        document = ad.synthetic_document(
            events=[ad._event("s1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
                    ad._event("s2", "reach", "s1", 1.0, 10.0, "hit", 0.99, safety=True)],
            policies=["bounded_adaptive"])
        result = ad.evaluate(document)
        trace = result["policies"]["bounded_adaptive"]["trace"]
        self.assertEqual(trace[1]["action"], "safety_hold")

    def test_a_high_fatigue_marker_freezes_difficulty(self):
        document = ad.synthetic_document(
            events=[ad._event("f1", "reach", "s1", 0.0, 10.0, "hit", 0.99, fatigue=0.9)],
            policies=["bounded_adaptive"])
        result = ad.evaluate(document)
        self.assertEqual(result["policies"]["bounded_adaptive"]["trace"][0]["action"],
                         "safety_hold")

    def test_an_absent_fatigue_marker_is_not_read_as_safe(self):
        # absence of a measurement is not a measurement of absence
        document = ad.synthetic_document(
            events=[ad._event("n1", "reach", "s1", 0.0, 10.0, "hit", 0.99)],
            policies=["bounded_adaptive"])
        result = ad.evaluate(document)
        self.assertIn(ad.FINDING_FATIGUE_ABSENT, result["finding_codes"])
        self.assertIn("no fatigue marker", " ".join(
            finding["detail"] for finding in result["findings"]
            if finding["code"] == ad.FINDING_FATIGUE_ABSENT))

    def test_a_session_reset_is_replayed_and_dose_is_preserved(self):
        document = ad.synthetic_document(
            events=[ad._event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.9),
                    ad._event("r2", "reach", "s1", 1.0, 5.0, "hit", 0.9, reset=True)],
            policies=["fixed"])
        result = ad.evaluate(document)
        self.assertIn(ad.FINDING_SESSION_RESET, result["finding_codes"])
        self.assertAlmostEqual(result["dose"]["total_dose_units"], 15.0, places=9)


class KeyboardAgnosticTests(unittest.TestCase):
    def test_no_result_key_is_keyboard_specific(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertEqual(result["keyboard_key_scan"], [])
        self.assertTrue(result["keyboard_agnostic"])
        self.assertIn(ad.FINDING_NO_KEYBOARD, result["finding_codes"])

    def test_the_synthetic_events_carry_no_keyboard_field(self):
        document = ad.synthetic_document()
        text = json.dumps(document)
        for fragment in ("keystroke", "wpm", "typing", "kspc"):
            self.assertNotIn(fragment, text.lower())


class RefusalTests(unittest.TestCase):
    def test_a_negative_dose_is_refused(self):
        document = ad.synthetic_document(
            events=[ad._event("n1", "reach", "s1", 0.0, -1.0)])
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(document)
        self.assertEqual(caught.exception.code, ad.REFUSAL_NEGATIVE_DOSE)

    def test_an_unknown_policy_is_refused(self):
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(ad.synthetic_document(policies=["magic"]))
        self.assertEqual(caught.exception.code, ad.REFUSAL_UNKNOWN_POLICY)

    def test_an_undeclared_frame_is_refused(self):
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(dict(ad.synthetic_document(), frame="lab"))
        self.assertEqual(caught.exception.code, ad.REFUSAL_UNDECLARED_FRAME)

    def test_a_non_finite_dose_is_refused(self):
        document = ad.synthetic_document(
            events=[ad._event("nf", "reach", "s1", 0.0, float("nan"))])
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(document)
        self.assertEqual(caught.exception.code, ad.REFUSAL_NON_FINITE)

    def test_an_empty_event_log_is_refused(self):
        document = ad.synthetic_document(events=[])
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(document)
        self.assertEqual(caught.exception.code, ad.REFUSAL_EMPTY)

    def test_a_duplicate_event_is_refused(self):
        document = ad.synthetic_document(
            events=[ad._event("d", "reach", "s1", 0.0, 1.0),
                    ad._event("d", "reach", "s1", 1.0, 1.0)])
        with self.assertRaises(ad.DoseRefusal) as caught:
            ad.evaluate(document)
        self.assertEqual(caught.exception.code, ad.REFUSAL_MALFORMED)

    def test_the_vocabularies_are_unique(self):
        self.assertEqual(len(ad.ALL_REFUSALS), len(set(ad.ALL_REFUSALS)))
        self.assertEqual(len(ad.ALL_FINDINGS), len(set(ad.ALL_FINDINGS)))


class DeterminismTests(unittest.TestCase):
    def test_every_case_matches(self):
        summary = ad.build_summary()
        self.assertTrue(summary["all_matched"])
        self.assertEqual(summary["case_count"], 15)

    def test_determinism_and_permutation(self):
        summary = ad.build_summary()
        self.assertTrue(summary["deterministic_results"])
        self.assertTrue(summary["permutation_byte_identical"])

    def test_canonical_json_is_sorted_ascii(self):
        text = ad.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.isascii())

    def test_no_clinical_or_prescriptive_claim(self):
        claim = ad.build_summary()["claim"]
        self.assertIn("not a clinical prescription", claim)
        self.assertIn("synthetic", claim)

    def test_the_cli_writes_and_accepts_a_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "summary.json")
            self.assertEqual(ad.main(["--cases", "--out", path, "--quiet"]), 0)
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["task"], "DS-H17-021")
            document_path = os.path.join(folder, "document.json")
            with open(document_path, "w", encoding="utf-8") as handle:
                json.dump(ad.synthetic_document(), handle)
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(ad.main(["--document", document_path, "--json"]), 0)
            self.assertEqual(json.loads(stream.getvalue())["schema"], ad.RESULT_SCHEMA)


class UnitAndResetReworkTests(unittest.TestCase):
    """The rework: units survive every aggregate, and the reset happens in the policy."""

    def mixed(self):
        return ad.synthetic_document(events=[
            ad._event("m1", "reach", "s1", 0.0, 30.0, "hit", 0.9, unit="seconds"),
            ad._event("m2", "reach", "s1", 31.0, 2.0, "hit", 0.9, unit="repetitions")])

    def test_a_mixed_unit_run_never_reports_one_scalar(self):
        result = ad.evaluate(self.mixed())
        self.assertIsNone(result["dose"]["total_dose_units"])
        self.assertTrue(result["dose"]["mixed_units"])
        self.assertEqual(result["dose"]["total_by_unit"],
                         {"seconds": 30.0, "repetitions": 2.0})

    def test_units_survive_every_breakdown(self):
        result = ad.evaluate(self.mixed())
        self.assertEqual(result["dose"]["per_paradigm"]["reach"],
                         {"repetitions": 2.0, "seconds": 30.0})
        self.assertEqual(result["dose"]["per_session"]["s1"],
                         {"repetitions": 2.0, "seconds": 30.0})
        self.assertNotIn("32", json.dumps(result["dose"]["per_unit"]))

    def test_a_single_unit_run_still_offers_a_scalar(self):
        result = ad.evaluate(ad.synthetic_document())
        self.assertFalse(result["dose"]["mixed_units"])
        self.assertAlmostEqual(result["dose"]["total_dose_units"], 45.0, places=9)

    def test_the_replay_still_matches_with_mixed_units(self):
        result = ad.evaluate(self.mixed())
        self.assertTrue(result["dose_replay_matches"])

    def test_a_reset_is_handled_inside_the_policy(self):
        document = ad.synthetic_document(
            events=[ad._event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
                    ad._event("r2", "reach", "s1", 1.0, 10.0, "hit", 0.99, reset=True)],
            policies=["bounded_adaptive"])
        trace = ad.evaluate(document)["policies"]["bounded_adaptive"]["trace"]
        self.assertEqual(trace[1]["action"], "session_reset")
        self.assertEqual(ad.evaluate(document)["policies"]["bounded_adaptive"]
                         ["session_resets"], 1)

    def test_reset_followed_by_evidence_restarts_from_the_initial_difficulty(self):
        document = ad.synthetic_document(
            events=[ad._event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
                    ad._event("r2", "reach", "s1", 1.0, 10.0, "hit", 0.99, reset=True),
                    ad._event("r3", "reach", "s1", 2.0, 10.0, "hit", 0.99)],
            policies=["bounded_adaptive"])
        policy = ad.evaluate(document)["policies"]["bounded_adaptive"]
        actions = [row["action"] for row in policy["trace"]]
        self.assertEqual(actions, ["up", "session_reset", "up"])
        after_reset = [row["difficulty"] for row in policy["trace"]]
        self.assertLess(after_reset[1], after_reset[0])

    def test_the_cumulative_dose_survives_a_reset(self):
        document = ad.synthetic_document(
            events=[ad._event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
                    ad._event("r2", "reach", "s1", 1.0, 10.0, "hit", 0.99, reset=True),
                    ad._event("r3", "reach", "s1", 2.0, 10.0, "hit", 0.99)],
            policies=["bounded_adaptive"])
        self.assertAlmostEqual(ad.evaluate(document)["dose"]["total_dose_units"], 30.0,
                               places=9)


class SafetyPriorityTests(unittest.TestCase):
    """The third rework: the safety hold outranks a reset on the same event."""

    def combined(self, **extra):
        return ad.synthetic_document(events=[
            ad._event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
            ad._event("r2", "reach", "s1", 1.0, 10.0, "hit", 0.99, reset=True, **extra),
            ad._event("r3", "reach", "s1", 2.0, 10.0, "hit", 0.99)],
            policies=["bounded_adaptive"])

    def test_a_reset_and_safety_on_one_event_freezes_the_existing_difficulty(self):
        policy = ad.evaluate(self.combined(safety=True))["policies"]["bounded_adaptive"]
        actions = [row["action"] for row in policy["trace"]]
        difficulty = [row["difficulty"] for row in policy["trace"]]
        self.assertEqual(actions, ["up", "safety_hold", "up"])
        # the safety event keeps the difficulty where it was: it is NOT reset downwards
        self.assertEqual(difficulty[1], difficulty[0])
        self.assertGreater(difficulty[1], 2.0)

    def test_the_combined_case_reports_the_hold_and_the_deferral(self):
        policy = ad.evaluate(self.combined(safety=True))["policies"]["bounded_adaptive"]
        self.assertEqual(policy["safety_holds"], 1)
        self.assertEqual(policy["deferred_resets"], 1)
        self.assertEqual(policy["session_resets"], 0)

    def test_the_deferral_is_stated_in_the_trace_reason(self):
        policy = ad.evaluate(self.combined(safety=True))["policies"]["bounded_adaptive"]
        self.assertIn("deferred", policy["trace"][1]["reason"])

    def test_a_reset_and_fatigue_on_one_event_also_freezes(self):
        policy = ad.evaluate(self.combined(fatigue=0.9))["policies"]["bounded_adaptive"]
        self.assertEqual(policy["trace"][1]["action"], "safety_hold")
        self.assertEqual(policy["safety_holds"], 1)
        self.assertEqual(policy["deferred_resets"], 1)

    def test_a_plain_reset_still_resets_and_defers_nothing(self):
        policy = ad.evaluate(self.combined())["policies"]["bounded_adaptive"]
        self.assertEqual(policy["trace"][1]["action"], "session_reset")
        self.assertEqual(policy["session_resets"], 1)
        self.assertEqual(policy["deferred_resets"], 0)
        self.assertEqual(policy["safety_holds"], 0)

    def test_a_high_fatigue_marker_still_freezes_without_a_reset(self):
        document = ad.synthetic_document(
            events=[ad._event("f1", "reach", "s1", 0.0, 10.0, "hit", 0.99, fatigue=0.9)],
            policies=["bounded_adaptive"])
        policy = ad.evaluate(document)["policies"]["bounded_adaptive"]
        self.assertEqual(policy["trace"][0]["action"], "safety_hold")
        self.assertEqual(policy["safety_holds"], 1)
        self.assertEqual(policy["deferred_resets"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
