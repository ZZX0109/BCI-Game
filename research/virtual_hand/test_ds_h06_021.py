#!/usr/bin/env python3
"""Targeted tests for DS-H06-021 arm reachability and continuity."""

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

import arm_coordination as ac

RESULTS = os.path.join(_HERE, "results", "DS-H06-021.json")


def scenario(name):
    for entry in ac.build_scenarios():
        if entry["name"] == name:
            return entry
    raise AssertionError(name)


class SpecSurfaceTests(unittest.TestCase):
    def test_specified_class_and_functions_exist(self):
        oracle = ac.ArmCoordinationOracle()
        for name in ("solve_chain", "score_continuity", "classify_reachability"):
            self.assertTrue(callable(getattr(oracle, name, None)), name)
        for function in (ac.solve_chain, ac.score_continuity, ac.classify_reachability):
            self.assertTrue(callable(function))

    def test_schema_and_identity(self):
        summary = ac.build_summary()
        self.assertEqual(summary["task"], "DS-H06-021")
        self.assertEqual(summary["route"], "tencent-tokenhub/deepseek-v4.1-flash")
        self.assertEqual(len(ac.JOINT_NAMES), 3)
        self.assertAlmostEqual(ac.MAX_REACH_M, sum(ac.LINK_LENGTHS_M), places=12)

    def test_module_uses_only_the_standard_library(self):
        with open(os.path.join(_HERE, "arm_coordination.py"), encoding="utf-8") as handle:
            source = handle.read()
        for banned in ("import numpy", "import scipy", "import pandas",
                       "from numpy", "from scipy", "from pandas"):
            self.assertNotIn(banned, source, msg=banned)

    def test_the_accepted_dependency_limits_are_reused(self):
        with open(os.path.join(_HERE, "arm_coordination.py"), encoding="utf-8") as handle:
            source = handle.read()
        for reused in ("project_limits", "dof_centres_and_halfwidths",
                       "limit_avoidance_bias", "REACH_CERTIFICATE_MARGIN_M"):
            self.assertIn(reused, source, msg=reused)


class KinematicsTests(unittest.TestCase):
    def test_forward_chain_matches_the_declared_geometry(self):
        l1, l2 = ac.LINK_LENGTHS_M
        # straight arm along +x
        x, y, z = ac.forward_chain([0.0, 0.0, 0.0])
        self.assertAlmostEqual(x, l1 + l2, places=12)
        self.assertAlmostEqual(y, 0.0, places=12)
        self.assertAlmostEqual(z, 0.0, places=12)

    def test_jacobian_matches_a_finite_difference(self):
        params = [0.3, 0.7, 0.9]
        jacobian = ac.chain_jacobian(params)
        step = 1e-6
        for joint in range(3):
            shifted = list(params)
            shifted[joint] += step
            base = ac.forward_chain(params)
            moved = ac.forward_chain(shifted)
            for row in range(3):
                numeric = (moved[row] - base[row]) / step
                self.assertAlmostEqual(jacobian[row][joint], numeric, places=5,
                                       msg="row {} joint {}".format(row, joint))

    def test_yaw_rotates_the_arm_plane(self):
        reach = ac.LINK_LENGTHS_M[0] + ac.LINK_LENGTHS_M[1]
        x, y, _ = ac.forward_chain([math.pi / 2.0, 0.0, 0.0])
        self.assertAlmostEqual(x, 0.0, places=12)
        self.assertAlmostEqual(y, reach, places=12)

    def test_elbow_fold_reaches_inside_the_minimum(self):
        # Bent elbow shortens the reach; the classifier only bounds the outside.
        straight = ac.forward_chain([0.0, 0.0, 0.0])
        folded = ac.forward_chain([0.0, 0.0, math.pi / 2.0])
        self.assertLess(abs(folded[2]), abs(straight[0]))


class ReachabilityTests(unittest.TestCase):
    def test_nominal_targets_are_reachable(self):
        for target in scenario("S1_nominal")["targets"]:
            self.assertEqual(ac.classify_reachability(target)["classification"],
                             ac.CLASS_REACHABLE, msg=str(target))

    def test_edge_targets_are_edge_reachable(self):
        for target in scenario("S2_workspace_edge")["targets"]:
            self.assertEqual(ac.classify_reachability(target)["classification"],
                             ac.CLASS_EDGE, msg=str(target))

    def test_beyond_maximum_extent_is_unreachable(self):
        beyond = [ac.MAX_REACH_M * 1.2, 0.0, 0.0]
        report = ac.classify_reachability(beyond)
        self.assertEqual(report["classification"], ac.CLASS_UNREACHABLE)
        self.assertGreater(report["distance_m"], report["max_reach_m"])

    def test_classification_is_monotone_in_distance(self):
        labels = [ac.classify_reachability([d, 0.0, 0.0])["classification"]
                  for d in (0.10, ac.MAX_REACH_M * 0.98, ac.MAX_REACH_M * 1.5)]
        self.assertEqual(labels, [ac.CLASS_REACHABLE, ac.CLASS_EDGE, ac.CLASS_UNREACHABLE])

    def test_malformed_targets_refuse(self):
        for bad in ([0.1, 0.2], [0.1, float("nan"), 0.2], "0.1,0.2,0.3",
                    [0.1, True, 0.2]):
            with self.assertRaises(ac.ArmRefusal) as caught:
                ac.classify_reachability(bad)
            self.assertEqual(caught.exception.code, ac.REFUSAL_MALFORMED_TARGET)


class SolveTests(unittest.TestCase):
    def test_reachable_targets_converge_to_sub_millimetre_error(self):
        oracle = ac.ArmCoordinationOracle()
        for target in scenario("S1_nominal")["targets"]:
            result = oracle.solve_chain(target)
            self.assertLess(result["wrist_error_m"], 1e-3, msg=str(target))

    def test_hand_only_baseline_is_non_vacuous(self):
        oracle = ac.ArmCoordinationOracle()
        for target in scenario("S1_nominal")["targets"]:
            hand_only = oracle.solve_chain(target, method=ac.METHOD_HAND_ONLY)
            candidate = oracle.solve_chain(target)
            self.assertGreater(hand_only["wrist_error_m"], candidate["wrist_error_m"])
            self.assertEqual(hand_only["continuity"]["configuration_count"], 1)

    def test_candidate_has_lower_jerk_than_the_minimum_norm_baseline(self):
        oracle = ac.ArmCoordinationOracle()
        for name in ("S1_nominal", "S2_workspace_edge", "S3_cross_midline"):
            target = scenario(name)["targets"][0]
            candidate = oracle.solve_chain(target)
            baseline = oracle.solve_chain(target, method=ac.METHOD_MINIMUM_NORM)
            self.assertLess(candidate["continuity"]["jerk_rad"],
                            baseline["continuity"]["jerk_rad"], msg=name)

    def test_candidate_keeps_the_path_inside_the_bounds(self):
        oracle = ac.ArmCoordinationOracle()
        for entry in ac.build_scenarios():
            result = oracle.solve_chain(entry["targets"][0])
            self.assertEqual(result["bound_violations"], 0, msg=entry["name"])
            self.assertEqual(result["path_bound_violations"], 0, msg=entry["name"])

    def test_a_step_never_exceeds_the_declared_norm_limit(self):
        oracle = ac.ArmCoordinationOracle()
        result = oracle.solve_chain(scenario("S2_workspace_edge")["targets"][0])
        for before, after in zip(result["path_rad"], result["path_rad"][1:]):
            step = max(abs(a - b) for a, b in zip(before, after))
            self.assertLessEqual(step, oracle.max_step_rad + 1e-9)

    def test_projection_off_is_detectable(self):
        oracle = ac.ArmCoordinationOracle(bounds=ac.TIGHT_BOUNDS_RAD)
        target = scenario("S2_workspace_edge")["targets"][0]
        guarded = oracle.solve_chain(target, project=True)
        unguarded = oracle.solve_chain(target, project=False)
        self.assertEqual(guarded["path_bound_violations"], 0)
        self.assertGreater(unguarded["path_bound_violations"], 0)

    def test_unknown_method_refuses(self):
        with self.assertRaises(ac.ArmRefusal):
            ac.ArmCoordinationOracle().solve_chain([0.2, 0.0, 0.1], method="teleport")


class ContinuityTests(unittest.TestCase):
    def test_continuation_jump_measures_the_break(self):
        oracle = ac.ArmCoordinationOracle()
        path = [[0.0, 0.5, 1.0], [0.1, 0.6, 1.1]]
        report = oracle.score_continuity(path, previous=[0.0, 0.0, 0.0])
        self.assertAlmostEqual(report["continuation_jump_rad"], 1.0, places=12)

    def test_jerk_is_zero_for_a_constant_velocity_ramp(self):
        path = [[0.0, 0.1 * i, 0.2 * i] for i in range(6)]
        report = ac.ArmCoordinationOracle().score_continuity(path)
        self.assertAlmostEqual(report["jerk_rad"], 0.0, places=12)

    def test_jerk_detects_a_teleport_inside_the_path(self):
        path = [[0.0, 0.0, 0.0], [0.0, 0.1, 0.1], [0.0, 0.2, 0.2],
                [0.0, 1.5, 1.5], [0.0, 1.6, 1.6]]
        report = ac.ArmCoordinationOracle().score_continuity(path)
        self.assertGreater(report["jerk_rad"], 0.1)

    def test_empty_path_refuses(self):
        with self.assertRaises(ac.ArmRefusal) as caught:
            ac.ArmCoordinationOracle().score_continuity([])
        self.assertEqual(caught.exception.code, ac.REFUSAL_EMPTY_PATH)

    def test_malformed_configuration_refuses(self):
        with self.assertRaises(ac.ArmRefusal) as caught:
            ac.ArmCoordinationOracle().score_continuity([[0.0, 0.1], [0.0, 0.2]])
        self.assertEqual(caught.exception.code, ac.REFUSAL_MALFORMED_TARGET)

    def test_trusted_restart_shrinks_the_break_jump(self):
        breakage = scenario("S5_loss_reacquire")
        trusted = ac._run_scenario(ac.ArmCoordinationOracle(), breakage,
                                   ac.METHOD_LIMIT_AWARE)["primary"]
        stale = ac._run_scenario(ac.ArmCoordinationOracle(trusted_restart=False), breakage,
                                 ac.METHOD_LIMIT_AWARE)["primary"]
        self.assertLess(trusted["max_continuation_jump_rad"],
                        stale["max_continuation_jump_rad"])


class AblationTests(unittest.TestCase):
    def test_three_ablations_are_declared_and_detected(self):
        summary = ac.build_summary()
        names = {entry["ablation"] for entry in summary["ablations"]}
        self.assertEqual(names, {"A1_step_norm_limit_off", "A2_trusted_restart_off",
                                 "A3_limit_projection_off"})
        for entry in summary["ablations"]:
            self.assertTrue(entry["detected"], msg=entry["ablation"])

    def test_negative_results_are_reported_rather_than_dropped(self):
        summary = ac.build_summary()
        negative = {entry["ablation"]: entry for entry in summary["negative_results"]}
        self.assertIn("N1_limit_avoidance_bias_off", negative)
        self.assertIn("N2_damping_off", negative)
        for entry in negative.values():
            self.assertTrue(entry["reason"])

    def test_all_declared_refusals_are_reachable(self):
        summary = ac.build_summary()
        self.assertTrue(summary["refusals"])
        for row in summary["refusals"]:
            self.assertTrue(row["matches"], msg=row["case"])


class DeterminismTests(unittest.TestCase):
    def test_summary_is_byte_identical_across_builds(self):
        self.assertEqual(ac.canonical_json(ac.build_summary()),
                         ac.canonical_json(ac.build_summary()))

    def test_canonical_json_is_sorted_ascii(self):
        text = ac.canonical_json({"b": -0.0, "a": 1})
        self.assertTrue(text.startswith('{"a":1,"b":0.0}'))
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.isascii())

    def test_solving_the_same_target_twice_gives_the_same_path(self):
        oracle = ac.ArmCoordinationOracle()
        first = oracle.solve_chain([0.2, 0.05, 0.1])
        second = oracle.solve_chain([0.2, 0.05, 0.1])
        self.assertEqual(first["path_rad"], second["path_rad"])

    def test_cli_reproduces_the_committed_results_byte_for_byte(self):
        with open(RESULTS, encoding="utf-8") as handle:
            committed = handle.read()
        with tempfile.TemporaryDirectory() as folder:
            probe = os.path.join(folder, "probe.json")
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                code = ac.main(["--cases", "--out", probe, "--quiet"])
            self.assertEqual(code, 0)
            with open(probe, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), committed)

    def test_cli_can_solve_a_single_target(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = ac.main(["--target", "0.2", "0.05", "0.1", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(stream.getvalue())
        self.assertLess(payload["wrist_error_m"], 1e-3)


class ReachBandAndConvergenceTests(unittest.TestCase):
    """The review: a target inside the minimum reach was called REACHABLE while
    the solve had not converged and the wrist residual was 0.1635 m."""

    def setUp(self):
        self.oracle = ac.ArmCoordinationOracle()

    def test_the_origin_is_unreachable_because_it_is_inside_the_minimum_reach(self):
        verdict = self.oracle.classify_reachability([0.0, 0.0, 0.0])
        self.assertEqual(verdict["classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(verdict["reason"], "INSIDE_MIN_REACH")
        self.assertLess(verdict["distance_m"], ac.MIN_REACH_M)
        self.assertEqual(verdict["reachable_band_m"], [ac.MIN_REACH_M, ac.MAX_REACH_M])

    def test_both_ends_of_the_band_are_enforced(self):
        below = self.oracle.classify_reachability([0.0, 0.0, ac.MIN_REACH_M * 0.5])
        above = self.oracle.classify_reachability([0.0, 0.0, ac.MAX_REACH_M * 1.5])
        inside = self.oracle.classify_reachability([0.0, 0.0, ac.MAX_REACH_M * 0.5])
        self.assertEqual(below["classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(below["reason"], "INSIDE_MIN_REACH")
        self.assertEqual(above["classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(above["reason"], "BEYOND_MAX_REACH")
        self.assertEqual(inside["classification"], ac.CLASS_REACHABLE)

    def test_the_inner_region_is_decided_by_the_classifier_not_the_solver(self):
        verdict = self.oracle.classify_reachability([0.0, 0.0, 0.0])
        self.assertIn("not by the solver", verdict["note"])
        self.assertNotIn("elbow fold", verdict["note"])

    def test_the_reviewers_origin_solve_is_never_reachable(self):
        result = self.oracle.solve_chain([0.0, 0.0, 0.0])
        self.assertEqual(result["classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(result["solve_status"], "OUTSIDE_DECLARED_REACH")
        self.assertFalse(result["converged"])
        # the reviewer measured this residual; it is far outside the tolerance
        self.assertAlmostEqual(result["wrist_error_m"], 0.1635, places=3)
        self.assertGreater(result["wrist_error_m"], result["tolerance_m"])

    def test_a_reachable_verdict_requires_convergence_inside_tolerance(self):
        for scenario in ac.build_scenarios():
            target = scenario.get("target_m")
            if target is None:
                continue
            for method in ac.ALL_METHODS:
                result = self.oracle.solve_chain(target, method=method)
                if result["classification"] in (ac.CLASS_REACHABLE, ac.CLASS_EDGE):
                    self.assertTrue(result["converged"],
                                    msg="{}/{}".format(scenario.get("case_id"), method))
                    self.assertLessEqual(result["wrist_error_m"], result["tolerance_m"],
                                         msg=str(result["target_m"]))
                    self.assertEqual(result["solve_status"], "CONVERGED")

    def test_a_mid_band_target_now_converges(self):
        result = self.oracle.solve_chain([0.0, 0.0, 0.5 * ac.MAX_REACH_M])
        self.assertEqual(result["classification"], ac.CLASS_REACHABLE)
        self.assertEqual(result["solve_status"], "CONVERGED")
        self.assertTrue(result["converged"])
        self.assertLessEqual(result["wrist_error_m"], result["tolerance_m"])

    def test_an_unconverged_solve_says_so(self):
        result = self.oracle.solve_chain([0.0, 0.0, 0.5 * ac.MAX_REACH_M],
                                        method=ac.METHOD_HAND_ONLY)
        self.assertFalse(result["converged"])
        self.assertEqual(result["classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(result["solve_status"], "NOT_CONVERGED")
        self.assertGreater(result["wrist_error_m"], result["tolerance_m"])

    def test_the_residual_and_geometry_are_reported_separately(self):
        result = self.oracle.solve_chain([0.0, 0.0, 0.0])
        self.assertEqual(result["geometry_classification"], ac.CLASS_UNREACHABLE)
        self.assertEqual(result["geometry_reason"], "INSIDE_MIN_REACH")
        self.assertIn("tolerance_m", result)

    def test_the_cli_out_path_works(self):
        # the reviewed CLI read args.json while the parser stored emit_json, so
        # every --out run crashed before writing its file
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "results.json")
            code = ac.main(["--cases", "--out", path, "--quiet"])
            self.assertEqual(code, 0)
            with open(path, encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(payload["task"], "DS-H06-021")


if __name__ == "__main__":
    unittest.main(verbosity=2)
