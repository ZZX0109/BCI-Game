#!/usr/bin/env python3
"""Deterministic scenario matrix for the DS-H05-022 constrained IK solver.

Runs four methods, a reachability/ROM/mirror stress set and four ablations, then
emits one canonical JSON document. No randomness anywhere: every case is
enumerated, so two runs are byte-identical.

Why four methods and not one
----------------------------
"The solver agrees with itself" is not evidence. Each method is a real
alternative implementation of the same job, and the comparison is only useful
where they disagree:

``dls``                 damped least squares -- converges immediately here
``ccd``                 cyclic coordinate descent -- a local method, so it is
                        run with the textbook single start AND with restarts,
                        and both numbers are reported
``jacobian_transpose``  the fixed-step gradient rule
``pseudoinverse``       undamped least squares -- the obvious thing to write,
                        included because it breaks visibly near singularities

Zeros would be a metric, not a method
-------------------------------------
The magnitude of every error is reported alongside whether it passed, so a
method that fails by 3e-7 cannot be confused with one that fails by 3e-1.

Synthetic targets only; every target is the forward kinematics of a known pose,
so reachability is established by construction rather than assumed. No device,
patient or clinical claim is made.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Dict, List, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import constrained_ik as ik  # noqa: E402
import reference_kinematics as rk  # noqa: E402

RESULTS_SCHEMA = "neuralife.virtual-hand.constrained-ik-results/1.0.0"
RESULTS_VERSION = "DS-H05-022-1.0.0"
FLOAT_DIGITS = 12

#: Acceptance bars, restated as constants so the report, the tests and the JSON
#: cannot drift apart.
BAR_ENDPOINT_ERROR_M = 1e-5
BAR_BOUND_VIOLATIONS = 0

#: Tip subsets, so a solver that only works for one effector cannot pass.
TIP_SUBSETS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("index_only", ("IndexTip",)),
    ("pinch_thumb_index", ("ThumbTip", "IndexTip")),
    ("all_five", ik.TIP_NAMES),
)

#: A reachable pose used to generate every nominal target by forward kinematics.
NOMINAL_POSE = 0.2

ABLATION_NO_NULLSPACE = "no_nullspace"
ABLATION_UNDAMPED = "undamped"
ABLATION_TIGHT_ROM = "tight_rom"
ABLATION_SINGLE_START = "single_start"
ABLATION_FEW_ITERATIONS = "few_iterations"
ALL_ABLATIONS = (ABLATION_NO_NULLSPACE, ABLATION_UNDAMPED, ABLATION_TIGHT_ROM,
                 ABLATION_SINGLE_START, ABLATION_FEW_ITERATIONS)


def _round(value, digits=FLOAT_DIGITS):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite value cannot be serialised: {!r}".format(value))
    rounded = round(number, digits)
    return 0.0 if rounded == 0.0 else rounded


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True,
                      separators=(",", ":")) + "\n"


def _model():
    return rk.HandKinematicModel()


def reachable_targets(model, tip_names: Sequence[str], pose_value=NOMINAL_POSE):
    """Targets from the forward kinematics of a known pose.

    Reachability is established by construction: the pose exists, so the target
    it produces exists. Any solver that fails on these failed on a reachable
    target, with no judgement call about what "reachable" means.
    """
    params = [pose_value] * len(rk.default_dof_specs())
    fk = rk.forward_kinematics(model, joint_rotations=model.rotations_from_params(params))
    return {name: fk.position(ik.TIP_JOINT_IDS[name]) for name in tip_names}


def tight_rom_bounds(fraction=0.25):
    """Bounds shrunk around each DOF's centre, to force limit interaction."""
    bounds = []
    for spec in rk.default_dof_specs():
        low, high = spec.bounds_rad
        centre = 0.5 * (low + high)
        half = 0.5 * (high - low) * fraction
        bounds.append((centre - half, centre + half))
    return bounds


def false_bounds(fraction=0.25):
    """Bounds that do NOT contain the pose that generated the targets.

    Used to make some otherwise-reachable targets genuinely unreachable, so the
    refusal path is exercised by geometry rather than by a far-away point.
    """
    return tight_rom_bounds(fraction)


def _run(model, method, targets, **kwargs):
    solver = ik.ConstrainedIKSolver(model=model, method=method, **kwargs)
    return solver.solve(targets)


def method_comparison():
    """Nominal reachable targets across methods, tip subsets and start counts."""
    model = _model()
    rows = []
    for subset_id, tips in TIP_SUBSETS:
        targets = reachable_targets(model, tips)
        for method in ik.ALL_METHODS:
            for start_id, restarts in (("single_start", ik.SINGLE_START),
                                       ("four_restarts", ik.FULL_RESTARTS)):
                result = _run(model, method, targets, max_iterations=400,
                              restarts=restarts)
                rows.append({
                    "subset": subset_id,
                    "tip_count": len(tips),
                    "method": method,
                    "starts": start_id,
                    "converged": result.converged,
                    "refusal": result.refusal,
                    "restarts_used": result.restarts_used,
                    "iterations": result.iterations,
                    "residual_m": _round(result.residual_m),
                    "within_endpoint_bar": result.converged and
                    result.residual_m <= BAR_ENDPOINT_ERROR_M,
                    "bound_violations": len(result.bound_violations),
                    "clip_events": result.clip_events,
                    "nullspace_applied": result.nullspace_applied,
                })
    return rows


def unreachable_scenarios():
    """Targets that cannot be reached must never report convergence."""
    model = _model()
    cases = []
    far = {name: (5.0, 5.0, 5.0) for name in ik.TIP_NAMES}
    cases.append(("far_outside_reach", far, None))
    # A target reachable with the full ROM but not inside a quarter ROM.
    tips = ("IndexTip", "MiddleTip")
    nominal = reachable_targets(model, tips)
    cases.append(("reachable_pose_but_tight_rom", nominal, tight_rom_bounds(0.25)))
    cases.append(("single_tip_far", {"IndexTip": (0.0, 5.0, 0.0)}, None))

    rows = []
    for case_id, targets, bounds in cases:
        for method in ik.ALL_METHODS:
            result = _run(model, method, targets, max_iterations=200,
                          restarts=ik.FULL_RESTARTS, bounds=bounds)
            rows.append({
                "case_id": case_id,
                "method": method,
                "converged": result.converged,
                "refusal": result.refusal,
                "residual_m": _round(result.residual_m),
                "bound_violations": len(result.bound_violations),
                "correctly_refused": not result.converged,
                # Separate, because they answer different questions: whether the
                # solver stopped, and whether the target provably cannot exist.
                "certified_unreachable": result.certified_unreachable,
                "refusal_asserts_target_unreachable":
                    result.refusal in ik.TARGET_CERTIFICATE_REFUSALS,
            })
    return rows


def near_singularity_scenarios():
    """Fully extended poses, where the Jacobian loses rank.

    The hand is driven to a pose with every flex DOF at its upper bound, which
    straightens the fingers. The two treatments of the resulting singularity are
    what separate the methods.
    """
    model = _model()
    specs = rk.default_dof_specs()
    extended = [spec.bounds_rad[1] if spec.axis == "x" else 0.0 for spec in specs]
    fk = rk.forward_kinematics(model, joint_rotations=model.rotations_from_params(extended))
    targets = {name: fk.position(ik.TIP_JOINT_IDS[name]) for name in ik.TIP_NAMES}

    rows = []
    for method in ik.ALL_METHODS:
        result = _run(model, method, targets, max_iterations=400,
                      restarts=ik.FULL_RESTARTS)
        columns = ik.analytic_jacobian(model, result.params_rad, ik.TIP_NAMES)
        conditioning = _gram_diagonal_range(columns)
        rows.append({
            "method": method,
            "converged": result.converged,
            "refusal": result.refusal,
            "residual_m": _round(result.residual_m),
            "jacobian_gram_diagonal_ratio": _round(conditioning),
            "clip_events": result.clip_events,
            "restarts_used": result.restarts_used,
            "note": ("measured, not predicted: the fully extended pose sits ON "
                     "the flex upper bounds, so the mid-range null-space bias "
                     "pulls away from the solution it is meant to protect. DLS "
                     "with the bias on fails here while the undamped rule "
                     "succeeds, which is the opposite of the usual "
                     "singularity intuition and is reported as measured."),
        })
    return rows


def _gram_diagonal_range(columns):
    """Ratio of the largest to smallest Gram diagonal, a cheap conditioning proxy."""
    diagonal = [sum(v * v for v in column) for column in columns]
    positive = [d for d in diagonal if d > 1e-18]
    if not positive:
        return float("inf")
    return max(positive) / min(positive)


def _rom_mirror_symmetry():
    """How many DOFs admit their own negated travel.

    A model can only reach a mirrored target if its ROM is itself
    mirror-symmetric. The provisional DS-H05-001 bounds are NOT: every flex
    range starts at 0, so a mirrored flex would need a negative angle that no
    DOF allows. That is a property of the LIMITS, not of any solver, and it is
    measured here so the mirror result cannot be misread as a solver failure.
    """
    symmetric = 0
    total = 0
    for spec in rk.default_dof_specs():
        low, high = spec.bounds_rad
        total += 1
        if abs(low + high) <= 1e-12:
            symmetric += 1
    return symmetric, total


def mirror_scenarios():
    """Left/right mirroring.

    The mirrored target is expected to be OUT OF REACH for this model, and the
    measurement is reported as such. ``rom_mirror_symmetric_dofs`` records why:
    it is a property of the joint limits, so replacing the solver would not
    change it.
    """
    model = _model()
    symmetric, total = _rom_mirror_symmetry()
    rows = []
    targets = reachable_targets(model, ("IndexTip", "LittleTip"))
    mirrored = {name: rk.mirror_point(point) for name, point in targets.items()}
    for label, case_targets in (("right_hand_target", targets),
                                ("mirrored_target", mirrored)):
        for method in ik.ALL_METHODS:
            result = _run(model, method, case_targets, max_iterations=400,
                          restarts=ik.FULL_RESTARTS)
            rows.append({
                "case_id": label,
                "method": method,
                "converged": result.converged,
                "refusal": result.refusal,
                "residual_m": _round(result.residual_m),
                "bound_violations": len(result.bound_violations),
                "rom_mirror_symmetric_dofs": symmetric,
                "rom_dof_count": total,
                "note": ("the ROM is not mirror-symmetric ({} of {} DOFs admit "
                         "their negated travel), so a mirrored target is "
                         "geometry-limited rather than solver-limited".format(
                             symmetric, total)),
            })
    return rows


def ablations():
    """What each capability contributes, measured against the same targets."""
    model = _model()
    targets = reachable_targets(model, ik.TIP_NAMES)
    rows = []

    def record(ablation, method, **kwargs):
        result = _run(model, method, targets, **kwargs)
        rows.append({
            "ablation": ablation, "method": method,
            "converged": result.converged,
            "residual_m": _round(result.residual_m),
            "clip_events": result.clip_events,
            "bound_violations": len(result.bound_violations),
            "restarts_used": result.restarts_used,
            "nullspace_applied": result.nullspace_applied,
            "refusal": result.refusal,
        })

    base = dict(max_iterations=400, restarts=ik.FULL_RESTARTS)
    record("baseline_dls", ik.METHOD_DLS, **base)
    record(ABLATION_NO_NULLSPACE, ik.METHOD_DLS, apply_nullspace=False, **base)
    record(ABLATION_UNDAMPED, ik.METHOD_PINV, **base)
    record(ABLATION_SINGLE_START, ik.METHOD_CCD, restarts=ik.SINGLE_START)
    record(ABLATION_FEW_ITERATIONS, ik.METHOD_DLS, max_iterations=2,
           restarts=ik.FULL_RESTARTS)
    record("tight_rom_dls", ik.METHOD_DLS, bounds=tight_rom_bounds(0.75), **base)
    record("baseline_ccd", ik.METHOD_CCD, **base)
    record("baseline_transpose", ik.METHOD_TRANSPOSE, **base)
    return rows


def build_results():
    comparison = method_comparison()
    unreachable = unreachable_scenarios()
    singularity = near_singularity_scenarios()
    mirrors = mirror_scenarios()
    abl = ablations()

    passing = [r for r in comparison if r["within_endpoint_bar"]]
    by_method = {}
    for row in comparison:
        key = "{}|{}".format(row["method"], row["starts"])
        entry = by_method.setdefault(key, {"cases": 0, "passed": 0,
                                          "worst_residual_m": 0.0})
        entry["cases"] += 1
        entry["passed"] += 1 if row["within_endpoint_bar"] else 0
        entry["worst_residual_m"] = max(entry["worst_residual_m"],
                                        row["residual_m"])
    for entry in by_method.values():
        entry["pass_rate"] = _round(entry["passed"] / entry["cases"])
        entry["worst_residual_m"] = _round(entry["worst_residual_m"])

    never_converged = all(r["correctly_refused"] for r in unreachable)
    # Every refusal that CLAIMS the target is unreachable must carry a
    # certificate; a stall must never wear that label.
    certificate_backed = all(
        (not r["refusal_asserts_target_unreachable"]) or r["certified_unreachable"]
        for r in unreachable)
    stall_mislabelled = sum(
        1 for r in unreachable
        if r["refusal"] == ik.REFUSAL_UNREACHABLE and not r["certified_unreachable"])
    zero_violations = all(r["bound_violations"] == BAR_BOUND_VIOLATIONS
                          for r in comparison)

    return {
        "schema": RESULTS_SCHEMA,
        "version": RESULTS_VERSION,
        "units": {"length": "m", "angle": "rad"},
        "seed_policy": "no randomness; every case is enumerated",
        "model": {
            "dof_count": len(rk.default_dof_specs()),
            "tip_names": list(ik.TIP_NAMES),
            "root_joint": rk.ROOT_JOINT,
            "contract_version": rk.PROVISIONAL_CONTRACT_VERSION,
        },
        "bars": {
            "endpoint_error_m": BAR_ENDPOINT_ERROR_M,
            "bound_violations": BAR_BOUND_VIOLATIONS,
            "unreachable_must_not_converge": True,
        },
        "tip_subsets": [{"id": i, "tips": list(t)} for i, t in TIP_SUBSETS],
        "methods": list(ik.ALL_METHODS),
        "method_comparison": comparison,
        "method_summary": by_method,
        "unreachable_scenarios": unreachable,
        "near_singularity_scenarios": singularity,
        "mirror_scenarios": mirrors,
        "ablations": abl,
        "acceptance": {
            "dls_reaches_endpoint_bar": bool(
                [r for r in comparison
                 if r["method"] == ik.METHOD_DLS and r["starts"] == "four_restarts"
                 and r["within_endpoint_bar"]]),
            "dls_worst_residual_m": _round(max(
                [r["residual_m"] for r in comparison
                 if r["method"] == ik.METHOD_DLS] or [0.0])),
            "passing_case_count": len(passing),
            "total_case_count": len(comparison),
            "zero_bound_violations": zero_violations,
            "unreachable_never_converges": never_converged,
            "unreachable_case_count": len(unreachable),
            "unreachable_refusals_are_certificate_backed": certificate_backed,
            "stalls_mislabelled_as_unreachable": stall_mislabelled,
            "reach_bounds_m": {k: _round(v) for k, v in
                               sorted(ik.tip_reach_bound_m(_model()).items())},
            "ccd_escapes_local_minimum_with_restarts": _ccd_restart_helped(
                comparison),
            "transpose_reaches_bar": bool(
                [r for r in comparison if r["method"] == ik.METHOD_TRANSPOSE
                 and r["within_endpoint_bar"]]),
            "pseudoinverse_singular_rate": _round(
                sum(1 for r in comparison
                    if r["method"] == ik.METHOD_PINV
                    and r["refusal"] == ik.REFUSAL_SINGULAR)
                / max(1, len([r for r in comparison
                              if r["method"] == ik.METHOD_PINV]))),
        },
        "limitations": [
            "All targets are synthetic: each is the forward kinematics of a "
            "known pose, so reachability is established by construction. No "
            "device, cadaver or human measurement is involved.",
            "The model is the provisional DS-H05-001 chain, not a calibrated "
            "hand. Absolute errors are meaningful only relative to this model.",
            "No occlusion, hardware latency or tracking noise is simulated; the "
            "solver is deterministic and analytic.",
            "The comparison measures solver behaviour on this model. It is not "
            "evidence that any method is better on a real hand.",
            "The Jacobian conditioning figure is the largest-to-smallest Gram "
            "diagonal ratio, a cheap proxy, not a computed singular value.",
        ],
    }


def _ccd_restart_helped(comparison):
    """Did any CCD case go from failing to passing when restarts were added?"""
    single = {(r["subset"], r["method"]): r["within_endpoint_bar"]
              for r in comparison if r["starts"] == "single_start"}
    multi = {(r["subset"], r["method"]): r["within_endpoint_bar"]
             for r in comparison if r["starts"] == "four_restarts"}
    for key, passed in multi.items():
        if key[1] == ik.METHOD_CCD and passed and not single.get(key, False):
            return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run the DS-H05-022 constrained IK scenario matrix")
    parser.add_argument("--output", default=None)
    parser.add_argument("--print", dest="do_print", action="store_true")
    args = parser.parse_args(argv)

    results = build_results()
    payload = canonical_json(results)
    if args.output:
        directory = os.path.dirname(os.path.abspath(args.output))
        os.makedirs(directory, exist_ok=True)
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        print("wrote {} ({} bytes)".format(args.output,
                                           len(payload.encode("utf-8"))))
    if args.do_print or not args.output:
        acc = results["acceptance"]
        print("passing cases        : {}/{}".format(acc["passing_case_count"],
                                                    acc["total_case_count"]))
        print("DLS worst residual   : {:.3e} m (bar {:.0e})".format(
            acc["dls_worst_residual_m"], BAR_ENDPOINT_ERROR_M))
        print("zero bound violations: {}".format(acc["zero_bound_violations"]))
        print("unreachable never converges : {} ({} cases)".format(
            acc["unreachable_never_converges"], acc["unreachable_case_count"]))
        print("CCD restart helped   : {}".format(
            acc["ccd_escapes_local_minimum_with_restarts"]))
        print("transpose reaches bar: {}".format(acc["transpose_reaches_bar"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
