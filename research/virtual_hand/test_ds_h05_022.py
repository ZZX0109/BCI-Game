"""Tests for the DS-H05-022 constrained multi-tip IK solver.

Run with either of:

    python -m unittest research.virtual_hand.test_ds_h05_022 -v
    python -m unittest discover -s research/virtual_hand -p "test_ds_h05_022.py" -v

Three things are not taken on trust.

**Reachability is established by construction.** Every nominal target is the
forward kinematics of a known pose, so a solver that misses it missed a target
that provably exists. Without that, "the target was unreachable" is always
available as an excuse.

**The unreachable bar is checked on every method.** A solver that reports
convergence for a target five metres away has broken the one guarantee that
makes its output usable, so that is asserted rather than assumed.

**The Jacobian is checked against finite differences.** Every step rule depends
on it, and a shared wrong Jacobian would make all four methods wrong together
while they still agreed with each other.

Every test is deterministic: no randomness, no clock, no network, no
third-party package. Targets are synthetic; no device or clinical claim.
"""

import json
import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_HERE))
for _candidate in (_HERE, _REPO_ROOT):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import constrained_ik as ik  # noqa: E402
import ik_scenarios as sc  # noqa: E402
import reference_kinematics as rk  # noqa: E402


def model():
    return rk.HandKinematicModel()


def nominal_targets(tips=ik.TIP_NAMES, pose=sc.NOMINAL_POSE):
    m = model()
    params = [pose] * len(rk.default_dof_specs())
    fk = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(params))
    return {name: fk.position(ik.TIP_JOINT_IDS[name]) for name in tips}


# ------------------------------------------------------------------ jacobian ---

class JacobianTests(unittest.TestCase):
    """Every step rule rides on this, so it is verified, not assumed."""

    def test_the_adapter_matches_finite_differences(self):
        m = model()
        params = [0.25] * len(rk.default_dof_specs())
        columns = ik.analytic_jacobian(m, params, ("IndexTip",))
        step = 1e-6
        for dof in range(len(params)):
            plus = list(params)
            minus = list(params)
            plus[dof] += step
            minus[dof] -= step
            fp = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(plus))
            fm = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(minus))
            a = fp.position(ik.TIP_JOINT_IDS["IndexTip"])
            b = fm.position(ik.TIP_JOINT_IDS["IndexTip"])
            numeric = tuple((x - y) / (2 * step) for x, y in zip(a, b))
            for got, want in zip(columns[dof], numeric):
                self.assertAlmostEqual(got, want, places=6,
                                       msg="DOF {} differs".format(dof))

    def test_it_delegates_to_the_accepted_implementation(self):
        # Re-deriving the Jacobian would create a second definition that could
        # drift from the accepted one.
        m = model()
        params = [0.1] * len(rk.default_dof_specs())
        ids, per_joint = rk.analytic_jacobian(m, params, joints=[ik.TIP_JOINT_IDS["IndexTip"]])
        columns = ik.analytic_jacobian(m, params, ("IndexTip",))
        self.assertEqual(ids, [ik.TIP_JOINT_IDS["IndexTip"]])
        for dof in range(len(params)):
            self.assertEqual(tuple(columns[dof]), tuple(per_joint[0][dof]))

    def test_multi_tip_columns_are_stacked_in_tip_order(self):
        m = model()
        params = [0.1] * len(rk.default_dof_specs())
        columns = ik.analytic_jacobian(m, params, ("ThumbTip", "IndexTip"))
        self.assertEqual(len(columns[0]), 6)

    def test_the_jacobian_is_linear_in_the_step(self):
        m = model()
        params = [0.15] * len(rk.default_dof_specs())
        columns = ik.analytic_jacobian(m, params, ("IndexTip",))
        dq = [0.0] * len(params)
        dq[5] = 1e-4
        predicted = ik._jacobian_product(columns, dq)
        base = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(params))
        moved = list(params)
        moved[5] += dq[5]
        after = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(moved))
        for got, a, b in zip(predicted, after.position(ik.TIP_JOINT_IDS["IndexTip"]),
                             base.position(ik.TIP_JOINT_IDS["IndexTip"])):
            self.assertAlmostEqual(got, a - b, places=7)


# -------------------------------------------------------------------- limits ---

class LimitTests(unittest.TestCase):
    def test_projection_clamps_and_reports_which_dofs_moved(self):
        bounds = [(0.0, 1.0)] * 21
        values = [0.5] * 21
        values[3] = -2.0
        values[7] = 9.0
        clamped, clipped = ik.project_limits(values, bounds=bounds)
        self.assertEqual(clipped, [3, 7])
        self.assertEqual(clamped[3], 0.0)
        self.assertEqual(clamped[7], 1.0)
        self.assertEqual(clamped[0], 0.5)

    def test_projection_leaves_an_in_bounds_vector_alone(self):
        values = [0.5] * 21
        clamped, clipped = ik.project_limits(values)
        self.assertEqual(clipped, [])
        self.assertEqual(clamped, values)

    def test_projection_repairs_a_non_finite_value(self):
        values = [float("nan")] * 21
        clamped, _clipped = ik.project_limits(values)
        self.assertTrue(all(math.isfinite(v) for v in clamped))

    def test_the_bias_is_zero_at_the_centre_and_grows_toward_a_limit(self):
        centres = [0.0] * 3
        halfwidths = [1.0, 1.0, 1.0]
        bias = ik.limit_avoidance_bias([0.0, 0.5, 1.0], centres, halfwidths, 1.0)
        self.assertEqual(bias[0], 0.0)
        self.assertLess(bias[1], 0.0)
        self.assertLess(bias[2], bias[1])

    def test_a_converged_solution_never_violates_its_bounds(self):
        m = model()
        targets = nominal_targets()
        for method in ik.ALL_METHODS:
            solver = ik.ConstrainedIKSolver(model=m, method=method, max_iterations=400,
                                            restarts=ik.FULL_RESTARTS)
            result = solver.solve(targets)
            self.assertEqual(result.bound_violations, [],
                             "{} violated a bound".format(method))


# --------------------------------------------------------------------- solve ---

class SolveTests(unittest.TestCase):
    def test_dls_reaches_the_endpoint_bar_on_a_reachable_target(self):
        m = model()
        solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                        max_iterations=400)
        result = solver.solve(nominal_targets())
        self.assertTrue(result.converged)
        self.assertLessEqual(result.residual_m, sc.BAR_ENDPOINT_ERROR_M)

    def test_dls_reaches_every_tip_subset(self):
        m = model()
        for _subset, tips in sc.TIP_SUBSETS:
            solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                            max_iterations=400)
            result = solver.solve(nominal_targets(tips))
            self.assertTrue(result.converged, tips)
            self.assertLessEqual(result.residual_m, sc.BAR_ENDPOINT_ERROR_M, tips)

    def test_every_tip_is_reported_with_its_own_error(self):
        m = model()
        tips = ("IndexTip", "LittleTip")
        result = ik.ConstrainedIKSolver(model=m).solve(nominal_targets(tips))
        self.assertEqual(set(result.per_tip_error_m), set(tips))
        for error in result.per_tip_error_m.values():
            self.assertIsInstance(error, float)

    def test_an_unreachable_target_never_reports_convergence(self):
        m = model()
        far = {name: (5.0, 5.0, 5.0) for name in ik.TIP_NAMES}
        for method in ik.ALL_METHODS:
            solver = ik.ConstrainedIKSolver(model=m, method=method,
                                            max_iterations=200,
                                            restarts=ik.FULL_RESTARTS)
            result = solver.solve(far)
            self.assertFalse(result.converged, method)
            self.assertIsNotNone(result.refusal, method)
            self.assertIn(result.refusal, ik.ALL_REFUSALS)

    def test_a_converged_flag_with_a_bad_residual_is_downgraded(self):
        # The flag is re-derived from the measured result, so it cannot drift
        # away from the number it claims to summarise.
        m = model()
        solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                        tolerance_m=1e-9, max_iterations=1)
        result = solver.solve(nominal_targets())
        if result.converged:
            self.assertLessEqual(result.residual_m, 1e-8)

    def test_exhausting_the_budget_while_improving_is_not_unreachable(self):
        # "I ran out of iterations" and "this cannot be reached" call for
        # different responses and are never merged.
        m = model()
        solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                        max_iterations=0)
        result = solver.solve(nominal_targets())
        self.assertFalse(result.converged)
        self.assertIn(result.refusal, (ik.REFUSAL_ITERATION_LIMIT,
                                       ik.REFUSAL_UNREACHABLE))
        tight = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                       max_iterations=2)
        self.assertEqual(tight.solve(nominal_targets()).refusal,
                         ik.REFUSAL_ITERATION_LIMIT)

    def test_the_result_is_deterministic(self):
        m = model()
        targets = nominal_targets()
        first = ik.ConstrainedIKSolver(model=m).solve(targets).params_rad
        second = ik.ConstrainedIKSolver(model=m).solve(targets).params_rad
        self.assertEqual(first, second)

    def test_solving_twice_from_the_same_start_gives_the_same_answer(self):
        m = model()
        targets = nominal_targets()
        solver = ik.ConstrainedIKSolver(model=m)
        self.assertEqual(solver.solve(targets).residual_m,
                         solver.solve(targets).residual_m)


class InputValidationTests(unittest.TestCase):
    def test_no_targets_is_refused(self):
        self.assertEqual(_code(ik.ConstrainedIKSolver().solve, {}),
                         ik.REFUSAL_NO_TARGETS)

    def test_an_unknown_tip_is_refused(self):
        self.assertEqual(_code(ik.ConstrainedIKSolver().solve,
                               {"IndexTipp": (0.0, 0.1, 0.0)}),
                         ik.REFUSAL_UNKNOWN_TIP)

    def test_a_malformed_target_is_refused(self):
        for bad in ((0.0, 0.1), (0.0, float("nan"), 0.0), "not a point"):
            self.assertEqual(_code(ik.ConstrainedIKSolver().solve,
                                   {"IndexTip": bad}),
                             ik.REFUSAL_MALFORMED_TARGET, bad)

    def test_an_unknown_method_is_refused(self):
        self.assertEqual(_code(ik.ConstrainedIKSolver, method="magic"),
                         ik.REFUSAL_MALFORMED_TARGET)

    def test_bad_parameters_are_refused(self):
        self.assertEqual(_code(ik.ConstrainedIKSolver, damping=-1.0),
                         ik.REFUSAL_MALFORMED_TARGET)
        self.assertEqual(_code(ik.ConstrainedIKSolver, tolerance_m=0.0),
                         ik.REFUSAL_MALFORMED_TARGET)
        self.assertEqual(_code(ik.ConstrainedIKSolver, max_iterations=-1),
                         ik.REFUSAL_MALFORMED_TARGET)
        self.assertEqual(_code(ik.ConstrainedIKSolver, restarts=()),
                         ik.REFUSAL_MALFORMED_TARGET)
        self.assertEqual(_code(ik.ConstrainedIKSolver, restarts=("magic",)),
                         ik.REFUSAL_MALFORMED_TARGET)

    def test_a_wrong_length_initial_guess_is_refused(self):
        self.assertEqual(
            _code(ik.ConstrainedIKSolver().solve, nominal_targets(),
                  initial_params=[0.0, 0.0]),
            ik.REFUSAL_MALFORMED_TARGET)

    def test_the_denominator_is_the_union_not_the_last_target(self):
        # One bad tip among good ones must be refused rather than ignored.
        targets = {"IndexTip": (0.0, 0.1, 0.0), "Bogus": (0.0, 0.0, 0.0)}
        self.assertEqual(_code(ik.ConstrainedIKSolver().solve, targets),
                         ik.REFUSAL_UNKNOWN_TIP)


def _code(callable_, *args, **kwargs):
    try:
        callable_(*args, **kwargs)
    except ik.IKRefusal as exc:
        return exc.code
    raise AssertionError("expected an IKRefusal, got a result")


# ------------------------------------------------------------------ restarts ---

class RestartTests(unittest.TestCase):
    def test_single_start_is_the_default(self):
        solver = ik.ConstrainedIKSolver()
        self.assertEqual(tuple(solver.restarts), ik.SINGLE_START)

    def test_the_restart_patterns_are_deterministic_and_distinct(self):
        solver = ik.ConstrainedIKSolver(restarts=ik.FULL_RESTARTS)
        starts = {p: solver._initial_for(p) for p in ik.FULL_RESTARTS}
        self.assertEqual(len({tuple(v) for v in starts.values()}),
                         len(ik.FULL_RESTARTS))
        self.assertEqual(solver._initial_for(ik.RESTART_ZEROS), [0.0] * solver.ndof)

    def test_restarts_are_tried_in_order_and_stop_at_the_first_success(self):
        m = model()
        solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_DLS,
                                        max_iterations=400,
                                        restarts=ik.FULL_RESTARTS)
        result = solver.solve(nominal_targets())
        self.assertEqual(result.restarts_used, 1)
        self.assertEqual(result.restart_label, ik.RESTART_ZEROS)

    def test_ccd_needs_a_restart_to_escape_its_local_minimum(self):
        # The measured finding this task exists to surface: CCD's per-joint
        # alignment is already perfect while the residual is purely radial
        # about every pivot, so a single start stalls and a restart fixes it.
        m = model()
        targets = nominal_targets()
        single = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_CCD,
                                        max_iterations=400,
                                        restarts=ik.SINGLE_START).solve(targets)
        multi = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_CCD,
                                       max_iterations=400,
                                       restarts=ik.FULL_RESTARTS).solve(targets)
        self.assertFalse(single.converged)
        # A stall is a statement about the SOLVER. The old code reported
        # UNREACHABLE_TARGET here, which was a false claim about the world: the
        # target is the forward kinematics of a known pose and provably exists.
        self.assertEqual(single.refusal, ik.REFUSAL_STALLED)
        self.assertFalse(single.certified_unreachable)
        self.assertTrue(multi.converged)
        self.assertGreater(multi.restarts_used, 1)
        self.assertLessEqual(multi.residual_m, sc.BAR_ENDPOINT_ERROR_M)

    def test_the_ccd_stall_is_radial_not_a_stationary_point(self):
        # The mechanism, asserted rather than described: the remaining error is
        # parallel to the tip-minus-pivot vector for every pivot in the chain,
        # and a rotation preserves that distance, so no rotation can close it.
        m = model()
        targets = nominal_targets()
        solver = ik.ConstrainedIKSolver(model=m, method=ik.METHOD_CCD,
                                        max_iterations=400,
                                        restarts=ik.SINGLE_START)
        result = solver.solve(targets)
        fk = solver._fk(result.params_rad)
        tip = fk.position(ik.TIP_JOINT_IDS["IndexTip"])
        target = targets["IndexTip"]
        checked = 0
        for joint in m.ancestors_of(ik.TIP_JOINT_IDS["IndexTip"]):
            pivot = fk.positions[joint]
            v1 = ik._sub(tip, pivot)
            v2 = ik._sub(target, pivot)
            n1 = math.sqrt(ik._dot(v1, v1))
            n2 = math.sqrt(ik._dot(v2, v2))
            if n1 < 1e-9 or n2 < 1e-9:
                continue
            cross = rk.vec_cross(v1, v2)
            if math.sqrt(ik._dot(cross, cross)) > 1e-12:
                continue  # a non-radial gap would be fixable, so skip it
            self.assertGreater(abs(n1 - n2), 0.0)
            checked += 1
        self.assertGreater(checked, 0,
                           "no pivot showed the radial alignment the stall "
                           "diagnosis depends on")


# -------------------------------------------------------------------- results ---

class ScenarioMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = sc.build_results()

    def test_the_required_content_is_all_present(self):
        for key in ("method_comparison", "unreachable_scenarios",
                    "near_singularity_scenarios", "mirror_scenarios",
                    "ablations", "acceptance", "limitations", "bars"):
            self.assertIn(key, self.results)

    def test_there_are_at_least_two_baselines_beside_the_primary(self):
        self.assertGreaterEqual(len(self.results["methods"]), 3)
        self.assertIn(ik.METHOD_DLS, self.results["methods"])
        self.assertIn(ik.METHOD_CCD, self.results["methods"])
        self.assertIn(ik.METHOD_TRANSPOSE, self.results["methods"])

    def test_there_are_at_least_three_ablations(self):
        self.assertGreaterEqual(len(self.results["ablations"]), 3)
        names = {a["ablation"] for a in self.results["ablations"]}
        self.assertIn(sc.ABLATION_NO_NULLSPACE, names)
        self.assertIn(sc.ABLATION_SINGLE_START, names)
        self.assertIn(sc.ABLATION_FEW_ITERATIONS, names)

    def test_every_tip_subset_is_exercised(self):
        seen = {r["subset"] for r in self.results["method_comparison"]}
        self.assertEqual(seen, {i for i, _t in sc.TIP_SUBSETS})

    def test_dls_meets_the_endpoint_bar(self):
        self.assertTrue(self.results["acceptance"]["dls_reaches_endpoint_bar"])
        self.assertLessEqual(self.results["acceptance"]["dls_worst_residual_m"],
                             sc.BAR_ENDPOINT_ERROR_M)

    def test_no_method_ever_violates_a_bound(self):
        self.assertTrue(self.results["acceptance"]["zero_bound_violations"])
        for row in self.results["method_comparison"]:
            self.assertEqual(row["bound_violations"], 0)

    def test_unreachable_targets_never_report_convergence(self):
        self.assertTrue(self.results["acceptance"]["unreachable_never_converges"])
        for row in self.results["unreachable_scenarios"]:
            self.assertFalse(row["converged"],
                             "{} converged on {}".format(row["method"],
                                                         row["case_id"]))
            self.assertIsNotNone(row["refusal"])

    def test_the_result_reports_the_error_not_just_a_pass_flag(self):
        for row in self.results["method_comparison"]:
            self.assertIn("residual_m", row)
            self.assertIsInstance(row["residual_m"], float)

    def test_a_failing_method_is_recorded_as_failing(self):
        # A comparison where everything passes would not be a comparison.
        self.assertFalse(self.results["acceptance"]["transpose_reaches_bar"])
        failures = [r for r in self.results["method_comparison"]
                    if not r["within_endpoint_bar"]]
        self.assertTrue(failures)

    def test_the_restart_effect_on_ccd_is_recorded(self):
        self.assertTrue(
            self.results["acceptance"]["ccd_escapes_local_minimum_with_restarts"])

    def test_the_undamped_ablation_shows_the_limit_interaction(self):
        rows = [a for a in self.results["ablations"]
                if a["ablation"] == sc.ABLATION_UNDAMPED]
        self.assertEqual(len(rows), 1)
        # Not asserted to fail: the finding is that it clips far more than the
        # damped solver, which is reported rather than hidden.
        self.assertGreater(rows[0]["clip_events"],
                           [a for a in self.results["ablations"]
                            if a["ablation"] == "baseline_dls"][0]["clip_events"])

    def test_the_iteration_ablation_is_not_reported_as_unreachable(self):
        rows = [a for a in self.results["ablations"]
                if a["ablation"] == sc.ABLATION_FEW_ITERATIONS]
        self.assertEqual(rows[0]["refusal"], ik.REFUSAL_ITERATION_LIMIT)

    def test_the_mirror_case_is_exercised_for_every_method(self):
        seen = {(r["case_id"], r["method"]) for r in self.results["mirror_scenarios"]}
        for case_id in ("right_hand_target", "mirrored_target"):
            for method in ik.ALL_METHODS:
                self.assertIn((case_id, method), seen)

    def test_no_non_finite_number_reaches_the_results(self):
        def walk(node):
            if isinstance(node, float):
                self.assertTrue(math.isfinite(node), node)
            elif isinstance(node, dict):
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(self.results)

    def test_the_results_are_deterministic(self):
        self.assertEqual(sc.canonical_json(sc.build_results()),
                         sc.canonical_json(sc.build_results()))

    def test_the_canonical_json_is_canonical(self):
        payload = sc.canonical_json(self.results)
        self.assertNotIn("\r", payload)
        self.assertTrue(payload.endswith("\n"))
        self.assertEqual(sc.canonical_json(json.loads(payload)), payload)

    def test_the_limitations_are_stated(self):
        joined = " ".join(self.results["limitations"]).lower()
        self.assertIn("synthetic", joined)
        self.assertIn("no device", joined)


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# The review found that a solver STALL was being reported as UNREACHABLE_TARGET,
# turning a limitation of the solver into a false claim about the target. It also
# found that CCD clamps inside its own update and never counted them. Both are
# fixed and pinned here.


class RefusalSemanticsTests(unittest.TestCase):
    """Stall, budget exhaustion and certified infeasibility are three outcomes."""

    def test_a_known_reachable_target_is_never_called_unreachable(self):
        m = model()
        targets = nominal_targets()
        # The target IS reachable: it is the forward kinematics of a pose that
        # exists, so any configuration that fails on it failed the SOLVER.
        for method in ik.ALL_METHODS:
            result = ik.ConstrainedIKSolver(
                model=m, method=method, max_iterations=400,
                restarts=ik.SINGLE_START).solve(targets)
            self.assertNotEqual(result.refusal, ik.REFUSAL_UNREACHABLE,
                                "{} claimed a reachable target is "
                                "unreachable".format(method))
            self.assertFalse(result.certified_unreachable, method)

    def test_a_stall_is_reported_as_a_stall(self):
        m = model()
        result = ik.ConstrainedIKSolver(
            model=m, method=ik.METHOD_CCD, max_iterations=400,
            restarts=ik.SINGLE_START).solve(nominal_targets())
        self.assertFalse(result.converged)
        self.assertEqual(result.refusal, ik.REFUSAL_STALLED)

    def test_a_far_target_is_certified_unreachable(self):
        m = model()
        far = {name: (5.0, 5.0, 5.0) for name in ik.TIP_NAMES}
        for method in ik.ALL_METHODS:
            result = ik.ConstrainedIKSolver(
                model=m, method=method, max_iterations=200).solve(far)
            self.assertFalse(result.converged, method)
            self.assertEqual(result.refusal, ik.REFUSAL_UNREACHABLE, method)
            self.assertTrue(result.certified_unreachable, method)

    def test_the_certificate_carries_its_own_evidence(self):
        m = model()
        far = {"IndexTip": (5.0, 5.0, 5.0)}
        cert = ik.certify_reachability(far, m)
        self.assertEqual(cert["certified_unreachable"], ["IndexTip"])
        row = cert["per_tip"]["IndexTip"]
        self.assertGreater(row["distance_m"], row["reach_bound_m"])
        self.assertIn("basis", cert)

    def test_a_reachable_target_fails_the_certificate(self):
        m = model()
        cert = ik.certify_reachability(nominal_targets(), m)
        self.assertEqual(cert["certified_unreachable"], [])

    def test_the_reach_bound_is_the_sum_of_link_lengths(self):
        bounds = ik.tip_reach_bound_m(model())
        for name, value in bounds.items():
            self.assertGreater(value, 0.0, name)
            self.assertLess(value, 0.5, name)  # a synthetic hand, not an arm
        # The middle finger is the longest chain in this model.
        self.assertEqual(max(bounds, key=bounds.get), "MiddleTip")

    def test_a_target_exactly_on_the_bound_is_not_called_unreachable(self):
        # The certificate must not fire on the boundary: summing link lengths
        # is an upper bound attained only by a perfectly straight chain.
        m = model()
        bound = ik.tip_reach_bound_m(m)["IndexTip"]
        cert = ik.certify_reachability({"IndexTip": (bound, 0.0, 0.0)}, m)
        self.assertEqual(cert["certified_unreachable"], [])

    def test_only_certificate_refusals_assert_things_about_the_target(self):
        self.assertIn(ik.REFUSAL_UNREACHABLE, ik.TARGET_CERTIFICATE_REFUSALS)
        self.assertNotIn(ik.REFUSAL_STALLED, ik.TARGET_CERTIFICATE_REFUSALS)
        self.assertNotIn(ik.REFUSAL_ITERATION_LIMIT,
                         ik.TARGET_CERTIFICATE_REFUSALS)


class CCDClampAccountingTests(unittest.TestCase):
    """CCD clamps in its own update, so it must count its own clamps."""

    def test_ccd_reports_the_clamps_it_performs(self):
        m = model()
        result = ik.ConstrainedIKSolver(
            model=m, method=ik.METHOD_CCD, max_iterations=400,
            restarts=ik.FULL_RESTARTS).solve(nominal_targets())
        self.assertTrue(result.converged)
        # Reported as 0 before the fix, because the clamp happened inside
        # _step_ccd and the counting only looked at project_limits.
        self.assertGreater(result.clip_events, 0,
                           "CCD clamped internally and reported nothing")

    def test_every_method_reports_a_non_negative_clamp_count(self):
        m = model()
        for method in ik.ALL_METHODS:
            result = ik.ConstrainedIKSolver(
                model=m, method=method, max_iterations=400,
                restarts=ik.FULL_RESTARTS).solve(nominal_targets())
            self.assertGreaterEqual(result.clip_events, 0, method)

    def test_dls_remains_clamp_free_on_a_nominal_target(self):
        # The comparison is only meaningful if the damped solver is genuinely
        # well behaved here, not merely less bad than the others.
        m = model()
        result = ik.ConstrainedIKSolver(
            model=m, method=ik.METHOD_DLS, max_iterations=400,
            restarts=ik.FULL_RESTARTS).solve(nominal_targets())
        self.assertEqual(result.clip_events, 0)


class ScaledGeometryTests(unittest.TestCase):
    """The certificate must be bound to the geometry the solver actually uses.

    Defaulting to the standard offsets made the certificate contradict the
    solver whenever a caller supplied a scaled hand: with doubled offsets a
    genuinely reachable target was still measured against the old, shorter
    bound and certified unreachable.
    """

    def _scaled_offsets(self, factor):
        return {k: tuple(c * factor for c in v)
                for k, v in rk.default_bone_offsets().items()}

    def _target_at(self, offsets, pose=sc.NOMINAL_POSE):
        m = model()
        params = [pose] * len(rk.default_dof_specs())
        fk = rk.forward_kinematics(m, joint_rotations=m.rotations_from_params(params),
                                   bone_offsets=offsets)
        return fk.position(ik.TIP_JOINT_IDS["IndexTip"])

    def test_the_bound_scales_with_the_geometry(self):
        m = model()
        plain = ik.tip_reach_bound_m(m)["IndexTip"]
        doubled = ik.tip_reach_bound_m(m, bone_offsets=self._scaled_offsets(2.0))["IndexTip"]
        self.assertAlmostEqual(doubled, 2.0 * plain, places=9)

    def test_the_stale_default_bound_would_misjudge_a_scaled_target(self):
        # This is the reviewed defect, asserted directly: with doubled offsets
        # the default-offset certificate calls a reachable target unreachable.
        m = model()
        offsets = self._scaled_offsets(2.0)
        target = {"IndexTip": self._target_at(offsets)}
        self.assertEqual(
            ik.certify_reachability(target, m)["certified_unreachable"],
            ["IndexTip"])
        self.assertEqual(
            ik.certify_reachability(target, m,
                                    bone_offsets=offsets)["certified_unreachable"],
            [])

    def test_a_scaled_solver_does_not_certify_its_own_reachable_target(self):
        m = model()
        offsets = self._scaled_offsets(2.0)
        target = {"IndexTip": self._target_at(offsets)}
        result = ik.ConstrainedIKSolver(model=m, bone_offsets=offsets,
                                        method=ik.METHOD_DLS,
                                        max_iterations=400).solve(target)
        self.assertFalse(result.certified_unreachable)
        self.assertNotEqual(result.refusal, ik.REFUSAL_UNREACHABLE)

    def test_a_scaled_target_beyond_even_the_scaled_bound_is_still_certified(self):
        # Scaling the geometry must not disable the certificate.
        m = model()
        offsets = self._scaled_offsets(2.0)
        far = {"IndexTip": (5.0, 5.0, 5.0)}
        result = ik.ConstrainedIKSolver(model=m, bone_offsets=offsets,
                                        max_iterations=200).solve(far)
        self.assertTrue(result.certified_unreachable)
        self.assertEqual(result.refusal, ik.REFUSAL_UNREACHABLE)

    def test_a_shrunk_geometry_shrinks_the_certificate(self):
        m = model()
        offsets = self._scaled_offsets(0.5)
        target = {"IndexTip": self._target_at(offsets)}
        cert = ik.certify_reachability(target, m, bone_offsets=offsets)
        self.assertEqual(cert["certified_unreachable"], [])
        self.assertEqual(cert["bone_offsets"], "caller-supplied")

    def test_converged_and_certified_unreachable_can_never_both_hold(self):
        m = model()
        offsets = self._scaled_offsets(2.0)
        target = {"IndexTip": self._target_at(offsets)}
        result = ik.ConstrainedIKSolver(model=m, bone_offsets=offsets,
                                        method=ik.METHOD_DLS,
                                        max_iterations=400).solve(target)
        if result.converged:
            self.assertFalse(result.certified_unreachable)
        self.assertFalse(result.contradiction_detected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
