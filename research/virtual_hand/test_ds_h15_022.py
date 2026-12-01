#!/usr/bin/env python3
"""Targeted tests for DS-H15-022 uncertainty-aware shared control."""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import shared_control_simulator as sc

RESULTS = os.path.join(_HERE, "results", "DS-H15-022.json")
N = sc.CONTROL_COUNT


def zeros():
    return [0.0] * N


def sample(user=None, assist=None, target=None, **flags):
    row = {"t_s": 0.0,
           "user_command": list(user if user is not None else zeros()),
           "assist_command": list(assist if assist is not None else zeros()),
           "target_command": list(target if target is not None else zeros()),
           "confidence": 1.0, "risk": 0.0,
           "tracking_valid": True, "contact_eligible": True, "intent_matches": True}
    row.update(flags)
    return row


def scenario(name):
    for entry in sc.build_corpus():
        if entry["name"] == name:
            return entry
    raise AssertionError(name)


class SpecSurfaceTests(unittest.TestCase):
    def test_specified_class_and_functions_exist(self):
        simulator = sc.SharedControlSimulator()
        for name in ("arbitrate", "project_safety", "counterfactual"):
            self.assertTrue(callable(getattr(simulator, name, None)), name)

    def test_schema_and_identity(self):
        self.assertEqual(sc.CONTROL_COUNT, 20)
        self.assertEqual(sc.RESULT_SCHEMA, "shared-control-results/v1")
        summary = sc.build_summary()
        self.assertEqual(summary["task"], "DS-H15-022")
        self.assertEqual(summary["route"], "tencent-tokenhub/deepseek-v4.1-flash")

    def test_module_uses_only_the_standard_library(self):
        with open(os.path.join(_HERE, "shared_control_simulator.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)

    def test_policy_weights_are_validated(self):
        for bad in (-0.1, 1.1, float("nan")):
            with self.assertRaises(ValueError):
                sc.FixedAuthorityPolicy(bad)
        with self.assertRaises(ValueError):
            sc.AdaptiveAuthorityPolicy(risk_weight=-1.0)


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.policy = sc.AdaptiveAuthorityPolicy()

    def base(self, **flags):
        row = sample(confidence=1.0, risk=0.0)
        row.update(flags)
        return row

    def test_no_assistance_when_tracking_is_invalid(self):
        self.assertEqual(self.policy.authority(self.base(tracking_valid=False)), 0.0)

    def test_no_assistance_when_the_contact_gate_is_closed(self):
        self.assertEqual(self.policy.authority(self.base(contact_eligible=False)), 0.0)

    def test_no_assistance_when_the_intent_does_not_match(self):
        self.assertEqual(self.policy.authority(self.base(intent_matches=False)), 0.0)

    def test_confidence_and_risk_drive_assistance(self):
        calm = self.policy.authority(self.base(confidence=0.95, risk=0.05))
        worried = self.policy.authority(self.base(confidence=0.2, risk=0.6))
        self.assertLess(calm, worried)
        self.assertLessEqual(worried, 1.0)
        self.assertGreaterEqual(calm, 0.0)

    def test_authority_is_clamped_to_the_accepted_bounds(self):
        loud = sc.AdaptiveAuthorityPolicy(risk_weight=10.0, low_confidence_weight=10.0)
        self.assertEqual(loud.authority(self.base(confidence=0.0, risk=1.0)), 1.0)

    def test_fixed_policy_ignores_every_gate(self):
        fixed = sc.FixedAuthorityPolicy(0.5)
        self.assertEqual(fixed.authority(self.base(tracking_valid=False)), 0.5)
        self.assertEqual(fixed.authority(self.base(contact_eligible=False)), 0.5)

    def test_no_assist_policy_is_always_zero(self):
        self.assertEqual(sc.NoAssistPolicy().authority(self.base()), 0.0)


class InvariantTests(unittest.TestCase):
    def test_ratios_partition_the_unit_interval(self):
        simulator = sc.SharedControlSimulator()
        for entry in sc.build_corpus():
            metrics = simulator.arbitrate(entry["trace"],
                                          sc.AdaptiveAuthorityPolicy())["metrics"]
            self.assertGreaterEqual(metrics["user_contribution_ratio"], 0.0)
            self.assertLessEqual(metrics["user_contribution_ratio"], 1.0)
            self.assertAlmostEqual(
                metrics["user_contribution_ratio"] + metrics["assistance_ratio"],
                1.0, places=12, msg=entry["name"])

    def test_components_sum_to_the_blended_command(self):
        simulator = sc.SharedControlSimulator()
        result = simulator.arbitrate(scenario("S2_low_confidence")["trace"],
                                     sc.AdaptiveAuthorityPolicy())
        for step in result["steps"]:
            for u, a, b in zip(step["user_component"], step["assistance_component"],
                               step["blended_command"]):
                self.assertAlmostEqual(u + a, b, places=12)

    def test_final_commands_never_violate_the_bounds(self):
        simulator = sc.SharedControlSimulator()
        for entry in sc.build_corpus():
            result = simulator.arbitrate(entry["trace"], sc.AdaptiveAuthorityPolicy())
            self.assertEqual(result["metrics"]["constraint_violations"], 0,
                             msg=entry["name"])
            for step in result["steps"]:
                for value, (low, high) in zip(step["final_command"], simulator.bounds):
                    self.assertGreaterEqual(value, low - 1e-12)
                    self.assertLessEqual(value, high + 1e-12)

    def test_the_candidate_never_assists_through_a_closed_gate(self):
        simulator = sc.SharedControlSimulator()
        for entry in sc.build_corpus():
            metrics = simulator.arbitrate(entry["trace"],
                                          sc.AdaptiveAuthorityPolicy())["metrics"]
            self.assertEqual(metrics["unsafe_assisted_steps"], 0, msg=entry["name"])

    def test_projection_measures_and_moves_separately(self):
        simulator = sc.SharedControlSimulator()
        out_of_bounds = [1.4] * N
        applied = simulator.project_safety(out_of_bounds)
        measured = simulator.project_safety(out_of_bounds, apply=False)
        self.assertEqual(applied["violations"], N)
        self.assertTrue(applied["intervened"])
        self.assertEqual(measured["violations"], N)
        self.assertFalse(measured["intervened"])
        self.assertEqual(measured["projected_command"], out_of_bounds)
        self.assertEqual(applied["projected_command"], [0.6] * N)


class BaselineTests(unittest.TestCase):
    def test_fixed_authority_assists_through_a_gate_and_the_candidate_does_not(self):
        simulator = sc.SharedControlSimulator()
        fixed = simulator.arbitrate(scenario("S4_tracking_loss")["trace"],
                                    sc.FixedAuthorityPolicy(0.5))["metrics"]
        candidate = simulator.arbitrate(scenario("S4_tracking_loss")["trace"],
                                        sc.AdaptiveAuthorityPolicy())["metrics"]
        self.assertGreater(fixed["unsafe_assisted_steps"], 0)
        self.assertGreater(fixed["assistance_ratio"], candidate["assistance_ratio"])

    def test_contact_interruption_separates_the_policies(self):
        simulator = sc.SharedControlSimulator()
        fixed = simulator.arbitrate(scenario("S5_contact_interruption")["trace"],
                                    sc.FixedAuthorityPolicy(0.5))["metrics"]
        candidate = simulator.arbitrate(scenario("S5_contact_interruption")["trace"],
                                        sc.AdaptiveAuthorityPolicy())["metrics"]
        self.assertGreater(fixed["unsafe_assisted_steps"], candidate["unsafe_assisted_steps"])

    def test_no_assist_ratio_is_exactly_zero(self):
        simulator = sc.SharedControlSimulator()
        metrics = simulator.arbitrate(scenario("S7_mixed_stress")["trace"],
                                      sc.NoAssistPolicy())["metrics"]
        self.assertEqual(metrics["assistance_ratio"], 0.0)
        self.assertEqual(metrics["user_contribution_ratio"], 1.0)

    def test_low_confidence_raises_assistance_above_nominal(self):
        simulator = sc.SharedControlSimulator()
        policy = sc.AdaptiveAuthorityPolicy()
        nominal = simulator.arbitrate(scenario("S1_nominal")["trace"], policy)["metrics"]
        worried = simulator.arbitrate(scenario("S2_low_confidence")["trace"],
                                      policy)["metrics"]
        self.assertGreater(worried["assistance_ratio"], nominal["assistance_ratio"])


class AblationTests(unittest.TestCase):
    def test_all_three_ablations_are_detected(self):
        summary = sc.build_summary()
        declared = {a["ablation"]: a for a in summary["ablations"]}
        self.assertEqual(set(declared), {"A1_uncertainty_gate_off",
                                         "A2_contact_gate_off",
                                         "A3_safety_projection_off"})
        for name, entry in declared.items():
            self.assertTrue(entry["detected"], msg=name)

    def test_projection_ablation_moves_the_violation_into_the_final_command(self):
        simulator = sc.SharedControlSimulator()
        trace = scenario("S3_constraint_risk")["trace"]
        policy = sc.AdaptiveAuthorityPolicy()
        with_projection = simulator.arbitrate(trace, policy, project=True)["metrics"]
        without = simulator.arbitrate(trace, policy, project=False)["metrics"]
        self.assertEqual(with_projection["constraint_violations"], 0)
        # S3 has two steps whose user demand is far outside the bounds, so the
        # unprojected arm carries 2 * CONTROL_COUNT violations into the output.
        self.assertEqual(without["constraint_violations"], 2 * N)
        self.assertGreater(with_projection["interventions"], 0)


class CounterfactualTests(unittest.TestCase):
    def test_gain_is_never_negative_on_the_corpus(self):
        simulator = sc.SharedControlSimulator()
        for entry in sc.build_corpus():
            report = simulator.counterfactual(entry["trace"],
                                              sc.AdaptiveAuthorityPolicy())
            self.assertGreaterEqual(report["counterfactual_gain"], -1e-12, msg=entry["name"])
            # Both arms hash the parsed samples, so the reported digest is the one
            # a direct arbitration reports for the same trace.
            direct = simulator.arbitrate(entry["trace"], sc.AdaptiveAuthorityPolicy())
            self.assertEqual(report["trace_digest"], direct["trace_digest"])

    def test_the_stress_scenario_shows_the_largest_gain(self):
        simulator = sc.SharedControlSimulator()
        gains = {entry["name"]: simulator.counterfactual(
            entry["trace"], sc.AdaptiveAuthorityPolicy())["counterfactual_gain"]
            for entry in sc.build_corpus()}
        self.assertEqual(max(gains, key=gains.get), "S7_mixed_stress")
        self.assertGreater(gains["S7_mixed_stress"], 0.2)

    def test_counterfactual_uses_the_same_corpus_for_both_arms(self):
        simulator = sc.SharedControlSimulator()
        trace = scenario("S2_low_confidence")["trace"]
        report = simulator.counterfactual(trace, sc.AdaptiveAuthorityPolicy())
        self.assertEqual(report["no_assist_mean_score"],
                         simulator.arbitrate(trace, sc.NoAssistPolicy())["metrics"]["mean_score"])

    def test_incomparable_counterfactual_is_a_typed_refusal(self):
        self.assertIn(sc.REFUSAL_INCOMPARABLE_COUNTERFACTUAL, sc.ALL_REFUSALS)
        simulator = sc.SharedControlSimulator()
        original = simulator.trace_digest
        calls = {"n": 0}

        def drifting(trace):
            calls["n"] += 1
            return "arm-{}".format(calls["n"])

        simulator.trace_digest = drifting  # type: ignore[assignment]
        try:
            with self.assertRaises(sc.SharedControlRefusal) as caught:
                simulator.counterfactual(scenario("S1_nominal")["trace"],
                                         sc.AdaptiveAuthorityPolicy())
            self.assertEqual(caught.exception.code,
                             sc.REFUSAL_INCOMPARABLE_COUNTERFACTUAL)
        finally:
            simulator.trace_digest = original  # type: ignore[assignment]


class RefusalTests(unittest.TestCase):
    def test_every_declared_refusal_case_matches(self):
        summary = sc.build_summary()
        self.assertTrue(summary["refusals"])
        for row in summary["refusals"]:
            self.assertTrue(row["matches"], msg=row["case"])
            self.assertEqual(row["code"], row["expected"])

    def test_empty_trace_refuses(self):
        with self.assertRaises(sc.SharedControlRefusal) as caught:
            sc.SharedControlSimulator().arbitrate([], sc.NoAssistPolicy())
        self.assertEqual(caught.exception.code, sc.REFUSAL_EMPTY_TRACE)

    def test_non_finite_and_wrong_length_refuse(self):
        for bad in ([float("inf")] * N, [0.0] * (N - 1)):
            with self.assertRaises(sc.SharedControlRefusal) as caught:
                sc.SharedControlSimulator().arbitrate(
                    [sample(user=bad)], sc.NoAssistPolicy())
            self.assertEqual(caught.exception.code, sc.REFUSAL_INVALID_SAMPLE)

    def test_out_of_range_authority_refuses(self):
        class Broken:
            name = "broken"

            def authority(self, _sample):
                return 1.5

        with self.assertRaises(sc.SharedControlRefusal):
            sc.SharedControlSimulator().arbitrate(
                [sample()], Broken())


class DeterminismTests(unittest.TestCase):
    def test_summary_is_byte_identical_across_builds(self):
        self.assertEqual(sc.canonical_json(sc.build_summary()),
                         sc.canonical_json(sc.build_summary()))

    def test_canonical_json_is_sorted_ascii(self):
        text = sc.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.isascii())

    def test_corpus_is_reproducible(self):
        first = sc.canonical_json([e["trace"] for e in sc.build_corpus()])
        second = sc.canonical_json([e["trace"] for e in sc.build_corpus()])
        self.assertEqual(first, second)

    def test_cli_reproduces_the_committed_results_byte_for_byte(self):
        with open(RESULTS, encoding="utf-8") as handle:
            committed = handle.read()
        with tempfile.TemporaryDirectory() as folder:
            probe = os.path.join(folder, "probe.json")
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                code = sc.main(["--out", probe, "--quiet"])
            self.assertEqual(code, 0)
            with open(probe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), committed)


class SafetyFlagReworkTests(unittest.TestCase):
    """Regression for the reviewer's probe: a non-boolean gate must never assist.

    Acceptance: production safety state requires an explicit JSON boolean, and an
    invalid or missing flag either refuses or grants zero authority. Each of the
    three gates is exercised with a string, a missing field, a null and a real
    false.
    """

    NON_BOOLEAN = ("false", "true", "0", "1", None, 1, 0, [], {})

    def setUp(self):
        self.simulator = sc.SharedControlSimulator()
        self.policy = sc.AdaptiveAuthorityPolicy()

    def row(self, **overrides):
        row = sample(confidence=0.9, risk=0.2)
        row.update(overrides)
        return row

    def test_every_gate_refuses_every_non_boolean_form(self):
        for gate in sc.SAFETY_FLAGS:
            for bad in self.NON_BOOLEAN:
                result = self.simulator.arbitrate([self.row(**{gate: bad})], self.policy)
                step = result["steps"][0]
                self.assertEqual(step["authority"], 0.0,
                                 msg="{}={!r}".format(gate, bad))
                self.assertNotEqual(step["flag_status"][gate], "boolean",
                                    msg="{}={!r}".format(gate, bad))
                self.assertEqual(result["metrics"]["unsafe_assisted_steps"], 0)

    def test_a_missing_gate_grants_no_authority(self):
        for gate in sc.SAFETY_FLAGS:
            row = self.row()
            del row[gate]
            result = self.simulator.arbitrate([row], self.policy)
            self.assertEqual(result["steps"][0]["authority"], 0.0, msg=gate)
            self.assertEqual(result["steps"][0]["flag_status"][gate], "missing", msg=gate)

    def test_real_booleans_still_work(self):
        allowed = self.simulator.arbitrate([self.row()], self.policy)
        self.assertGreater(allowed["steps"][0]["authority"], 0.0)
        for gate in sc.SAFETY_FLAGS:
            blocked = self.simulator.arbitrate([self.row(**{gate: False})], self.policy)
            self.assertEqual(blocked["steps"][0]["authority"], 0.0, msg=gate)

    def test_the_reported_probe_no_longer_grants_authority(self):
        # the exact case from the review: tracking_valid='false' and a missing field
        string_false = self.simulator.arbitrate(
            [self.row(tracking_valid="false")], self.policy)
        self.assertEqual(string_false["steps"][0]["authority"], 0.0)
        row = self.row()
        del row["tracking_valid"]
        missing = self.simulator.arbitrate([row], self.policy)
        self.assertEqual(missing["steps"][0]["authority"], 0.0)

    def test_the_refusing_policy_raises_a_typed_refusal(self):
        strict = sc.SharedControlSimulator(flag_policy=sc.FLAG_REFUSE)
        for gate in sc.SAFETY_FLAGS:
            with self.assertRaises(sc.SharedControlRefusal) as caught:
                strict.arbitrate([self.row(**{gate: "false"})], self.policy)
            self.assertEqual(caught.exception.code, sc.REFUSAL_MALFORMED_FLAG)
        self.assertIn(sc.REFUSAL_MALFORMED_FLAG, sc.ALL_REFUSALS)

    def test_an_unknown_policy_or_contract_is_rejected(self):
        for kwargs in ({"flag_policy": "permissive"}, {"combine": "average"}):
            with self.assertRaises(ValueError):
                sc.SharedControlSimulator(**kwargs)

    def test_the_corpus_supplies_explicit_booleans(self):
        simulator = sc.SharedControlSimulator()
        for entry in sc.build_corpus():
            result = simulator.arbitrate(entry["trace"], self.policy)
            for step in result["steps"]:
                for gate in sc.SAFETY_FLAGS:
                    self.assertEqual(step["flag_status"][gate], "boolean",
                                     msg="{}:{}".format(entry["name"], gate))


class ContractMappingTests(unittest.TestCase):
    """The simulated blend versus the frozen R13 additive contract."""

    def setUp(self):
        self.row = sample(user=[0.10] * N, assist=[0.20] * N, target=[0.15] * N,
                          confidence=0.9, risk=0.2)

    def test_the_two_contracts_are_reported_and_differ(self):
        blend = sc.SharedControlSimulator(combine=sc.COMBINE_BLEND)
        additive = sc.SharedControlSimulator(combine=sc.COMBINE_ADDITIVE)
        blend_result = blend.arbitrate([self.row], sc.AdaptiveAuthorityPolicy())
        additive_result = additive.arbitrate([self.row], sc.AdaptiveAuthorityPolicy())
        self.assertNotEqual(blend_result["steps"][0]["final_command"],
                            additive_result["steps"][0]["final_command"])
        self.assertEqual(blend.combine, sc.COMBINE_BLEND)
        self.assertEqual(additive.combine, sc.COMBINE_ADDITIVE)

    def test_additive_does_not_scale_the_user_command(self):
        additive = sc.SharedControlSimulator(combine=sc.COMBINE_ADDITIVE
                                             if hasattr(sc, "COMBINE_ADDITIVE")
                                             else sc.COMBINE_ADDITIVE)
        result = additive.arbitrate([self.row], sc.AdaptiveAuthorityPolicy())
        step = result["steps"][0]
        self.assertEqual(step["user_component"], list(self.row["user_command"]))

    def test_blend_scales_the_user_command_by_one_minus_the_authority(self):
        blend = sc.SharedControlSimulator()
        result = blend.arbitrate([self.row], sc.AdaptiveAuthorityPolicy())
        step = result["steps"][0]
        weight = step["authority"]
        for expected, actual in zip(self.row["user_command"], step["user_component"]):
            self.assertAlmostEqual((1.0 - weight) * expected, actual, places=12)


class SharedBoundaryFailSafeTests(unittest.TestCase):
    """Second review: raw types are validated at the PUBLIC boundary, so no
    policy class can be the softer route through malformed input."""

    def good(self, **overrides):
        sample = {"confidence": 0.9, "risk": 0.1, "tracking_valid": True,
                  "contact_eligible": True, "intent_matches": True,
                  "t_s": 0.0,
                  "user_command": [0.4] + [0.0] * 19,
                  "assist_command": [0.0, 1.0] + [0.0] * 18,
                  "target_command": [0.5] * 20}
        sample.update(overrides)
        return sample

    def test_the_reviewers_string_false_probe_is_zeroed_for_both_policies(self):
        # the exact input Codex probed: a hand-assembled sample, no flag_status
        sample = self.good(tracking_valid="false")
        self.assertEqual(sc.AdaptiveAuthorityPolicy().authority(sample), 0.0)
        self.assertEqual(sc.FixedAuthorityPolicy().authority(sample), 0.0)

    def test_a_missing_gate_is_zeroed_for_both_policies(self):
        sample = {"confidence": 0.9, "risk": 0.1}
        self.assertEqual(sc.AdaptiveAuthorityPolicy().authority(sample), 0.0)
        self.assertEqual(sc.FixedAuthorityPolicy().authority(sample), 0.0)
    def test_every_malformed_form_is_zeroed_for_every_policy(self):
        policies = [sc.AdaptiveAuthorityPolicy(), sc.FixedAuthorityPolicy(),
                    sc.NoAssistPolicy()]
        for gate in sc.SAFETY_FLAGS:
            for bad in ("false", "true", 0, 1, None, [], {}):
                sample = self.good(**{gate: bad})
                for policy in policies:
                    self.assertEqual(policy.authority(sample), 0.0,
                                     msg="{}/{}".format(gate, repr(bad)))

    def test_a_genuine_boolean_false_is_the_labelled_fault_experiment(self):
        sample = self.good(tracking_valid=False)
        # the adaptive policy refuses; the fixed baseline still assists, and that
        # asymmetry is exactly the labelled negative control
        self.assertEqual(sc.AdaptiveAuthorityPolicy().authority(sample), 0.0)
        self.assertEqual(sc.FixedAuthorityPolicy().authority(sample), 0.5)
        self.assertEqual(sc.FAULT_EXPERIMENT_FIXED_REAL_FALSE,
                         "FAULT_EXPERIMENT_FIXED_REAL_FALSE")
        with open(os.path.join(_HERE, "shared_control_simulator.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("FAULT_EXPERIMENT_FIXED_REAL_FALSE", source)
        self.assertIn("Malformed input is NOT part of this", source)

    def test_valid_gates_still_grant_authority(self):
        sample = self.good()
        self.assertGreater(sc.AdaptiveAuthorityPolicy().authority(sample), 0.0)
        self.assertEqual(sc.FixedAuthorityPolicy().authority(sample), 0.5)

    def test_flag_states_name_the_reason(self):
        states = {state["gate"]: state for state in sc.flag_states(self.good())}
        self.assertEqual(states["tracking_valid"]["reason"], sc.GATE_OK)
        self.assertEqual(sc.flag_states(self.good(tracking_valid=False))[0]["reason"],
                         sc.REASON_GATE_FALSE)
        self.assertEqual(sc.flag_states(self.good(tracking_valid="false"))[0]["reason"],
                         sc.REASON_GATE_MALFORMED)
        self.assertEqual(sc.flag_states({"confidence": 0.9})[0]["reason"],
                         sc.REASON_GATE_MISSING)
        self.assertTrue(sc.raw_gates_usable(self.good()))
        self.assertFalse(sc.raw_gates_usable(self.good(tracking_valid="false")))

    def test_a_malformed_step_is_reported_with_its_raw_state(self):
        result = sc.SharedControlSimulator().arbitrate(
            [self.good(tracking_valid="false")], sc.FixedAuthorityPolicy())
        step = result["steps"][0]
        self.assertEqual(step["authority"], 0.0)
        self.assertEqual(step["raw_flag_states"][0]["reason"], sc.REASON_GATE_MALFORMED)
        self.assertEqual(result["metrics"]["assisted_steps"], 0)


class AdditiveLabellingTests(unittest.TestCase):
    """Second review: the additive contract must name its three data sets."""

    def sample(self):
        return {"confidence": 0.4, "risk": 0.6, "tracking_valid": True,
                "contact_eligible": True, "intent_matches": True, "t_s": 0.0,
                "user_command": [0.4] + [0.0] * 19,
                "assist_command": [0.0, 1.0] + [0.0] * 18,
                "target_command": [0.5] * 20}

    def test_the_result_names_the_combine_contract_and_the_three_data_sets(self):
        result = sc.SharedControlSimulator(combine=sc.COMBINE_ADDITIVE).arbitrate(
            [self.sample()], sc.FixedAuthorityPolicy())
        self.assertEqual(result["combine"], sc.COMBINE_ADDITIVE)
        self.assertEqual(set(result["data_labels"]),
                         {"raw_assistance", "applied_increment", "no_assist"})
        self.assertIn("reference only", result["production_status"])
        self.assertIn("C# numeric acceptance", result["production_status"])

    def test_additive_applies_the_raw_assistance_as_the_increment(self):
        result = sc.SharedControlSimulator(combine=sc.COMBINE_ADDITIVE).arbitrate(
            [self.sample()], sc.FixedAuthorityPolicy())
        step = result["steps"][0]
        self.assertEqual(step["applied_increment"], step["raw_assistance"])
        self.assertEqual(step["applied_increment"][:2], [0.0, 0.5])
        self.assertEqual(step["no_assist_command"][0], 0.4)

    def test_blend_instead_removes_part_of_the_user_command(self):
        result = sc.SharedControlSimulator(combine=sc.COMBINE_BLEND).arbitrate(
            [self.sample()], sc.FixedAuthorityPolicy())
        step = result["steps"][0]
        # under blend the increment is assist*w - user*w, so it differs from the
        # raw assistance the policy wanted to inject
        self.assertNotEqual(step["applied_increment"], step["raw_assistance"])
        self.assertEqual(step["raw_assistance"][:2], [0.0, 0.5])
        self.assertEqual(step["applied_increment"][:2], [-0.2, 0.5])

    def test_the_three_data_sets_stay_distinct_in_every_step(self):
        for combine in sc.ALL_COMBINE_MODES:
            result = sc.SharedControlSimulator(combine=combine).arbitrate(
                [self.sample()], sc.FixedAuthorityPolicy())
            for step in result["steps"]:
                for key in ("raw_assistance", "applied_increment", "no_assist_command"):
                    self.assertIn(key, step, msg=combine)


    def test_the_task_results_document_carries_the_labels(self):
        summary = sc.build_summary()
        self.assertEqual(summary["combine"], sc.COMBINE_ADDITIVE)
        self.assertEqual(set(summary["data_labels"]),
                         {"raw_assistance", "applied_increment", "no_assist"})
        self.assertIn("reference only", summary["production_status"])
        self.assertIn("C# numeric acceptance", summary["production_status"])
        self.assertIn(sc.FAULT_EXPERIMENT_FIXED_REAL_FALSE, summary["fault_experiments"])
        self.assertIn("before any policy decision", summary["shared_boundary"]["rule"])
        self.assertEqual(summary["shared_boundary"]["gate_reasons"],
                         [sc.GATE_OK, sc.REASON_GATE_MISSING, sc.REASON_GATE_MALFORMED,
                          sc.REASON_GATE_FALSE])


if __name__ == "__main__":
    unittest.main(verbosity=2)
