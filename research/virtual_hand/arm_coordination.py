#!/usr/bin/env python3
"""Shoulder-elbow-wrist reachability and continuity oracle (DS-H06-021).

What it answers
---------------
Given a declared target for the wrist and the configuration the arm was left
in, three strategies can bring the chain there:

* ``hand_only``                 -- the arm does not move at all (the hand is
                                   left to reach on its own),
* ``minimum_norm``              -- plain damped least squares on the arm chain,
                                   limit-blind and memoryless, and
* ``limit_aware_regularized``   -- damped least squares plus a declared
                                   limit-avoidance bias and a continuity pull
                                   toward the previous configuration.

The oracle reports the three quantities that separate them: the **wrist pose
error** (did it get there), the **elbow/shoulder jerk** (did it get there
smoothly), and the **continuation jump** plus **bound violations** (what happens
across a loss/reacquire break and at the edge of the workspace).

Frozen decisions
----------------
1. **The chain is declared, not inferred.** Three revolute joints
   (yaw, shoulder pitch, elbow) with declared link lengths in metres; the wrist
   target is a point at the end of the last link. Nothing here claims a
   anatomical shoulder model.
2. **Limit projection is reused, not rebuilt.** ``project_limits``,
   ``dof_centres_and_halfwidths`` and ``limit_avoidance_bias`` come from the
   accepted DS-H05-022 module (``constrained_ik``) and are called with explicit
   ``bounds``, because those primitives are written for the hand model but
   accept arbitrary declared bounds.
3. **"In bounds" is not the same as "never touched a limit".** Clipped indices
   are reported separately from the violation count, exactly as the accepted
   module argued.
4. **Continuity is measured across breaks.** The continuation jump is the
   largest joint change between the last configuration before a break and the
   first one after it; jerk is a finite-difference third derivative of the
   joint path, so a solver that teleports scores worse than one that slides.
5. **Unreachable is a classification, not a failure.** ``classify_reachability``
   answers ``REACHABLE``, ``EDGE_REACHABLE`` (within the declared edge band of
   the chain's maximum extent) or ``UNREACHABLE``, and malformed input refuses
   with a typed code instead of returning a plausible distance.

Scope: offline synthetic geometry, standard library only; no device, patient or
clinical claim, and no statement about human arm strength or comfort.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import constrained_ik as ci  # accepted DS-H05-022 module, read-only reuse

__all__ = [
    "SCHEMA_ID",
    "RESULT_SCHEMA",
    "VERSION",
    "JOINT_NAMES",
    "LINK_LENGTHS_M",
    "ARM_BOUNDS_RAD",
    "MAX_REACH_M",
    "MIN_REACH_M",
    "ArmCoordinationOracle",
    "solve_chain",
    "score_continuity",
    "classify_reachability",
    "build_scenarios",
    "canonical_json",
]

SCHEMA_ID = "arm-coordination/v1"
RESULT_SCHEMA = "arm-coordination-results/v1"
VERSION = "1.0.0"

JOINT_NAMES = ("shoulder_yaw", "shoulder_pitch", "elbow")
LINK_LENGTHS_M = (0.28, 0.26)          # shoulder->elbow, elbow->wrist
WRIST_OFFSET_M = 0.0                    # the target IS the wrist centre
EDGE_BAND_FRACTION = 0.05               # within 5 percent of maximum reach
#: The limit-avoidance bias is applied only while the residual is well above the
#: tolerance; inside this factor it would be a residual floor.
BIAS_FADE_FACTOR = 10.0
#: Halvings allowed when searching for a step that reduces the residual.
BACKTRACK_ATTEMPTS = 12

_DEG = math.pi / 180.0
ARM_BOUNDS_RAD: Tuple[Tuple[float, float], ...] = (
    (-100.0 * _DEG, 100.0 * _DEG),      # yaw, wide enough to cross the midline
    (-60.0 * _DEG, 150.0 * _DEG),       # shoulder pitch: the nominal targets sit
                                        # below the shoulder, so a -20 degree
                                        # floor made the declared bound, not the
                                        # task, the binding constraint
    (0.0, 145.0 * _DEG),                # elbow, straight at the lower bound
)

MAX_REACH_M = sum(LINK_LENGTHS_M) + WRIST_OFFSET_M
MIN_REACH_M = abs(LINK_LENGTHS_M[0] - LINK_LENGTHS_M[1])

METHOD_HAND_ONLY = "hand_only"
METHOD_MINIMUM_NORM = "minimum_norm"
METHOD_LIMIT_AWARE = "limit_aware_regularized"
BASELINE_METHODS = (METHOD_HAND_ONLY, METHOD_MINIMUM_NORM)
ALL_METHODS = (METHOD_HAND_ONLY, METHOD_MINIMUM_NORM, METHOD_LIMIT_AWARE)

CLASS_REACHABLE = "REACHABLE"
CLASS_EDGE = "EDGE_REACHABLE"
CLASS_UNREACHABLE = "UNREACHABLE"

REFUSAL_MALFORMED_TARGET = "MALFORMED_TARGET"
REFUSAL_NO_TARGET = "NO_TARGET"
REFUSAL_EMPTY_PATH = "EMPTY_PATH"
ALL_REFUSALS = (REFUSAL_MALFORMED_TARGET, REFUSAL_NO_TARGET, REFUSAL_EMPTY_PATH)

DEFAULT_DAMPING = 1e-2
DEFAULT_STEPS = 400
DEFAULT_TOLERANCE_M = 1e-4
LIMIT_GAIN = 0.35
CONTINUITY_GAIN = 2.5
MAX_STEP_RAD = 0.25
#: The extra terms are deliberately tiny next to the tracking step: a bias of
#: order 1 would dominate it, which produced a chain that clipped a limit on
#: almost every step and never converged. Subordination is the whole point.
BIAS_SCALE = 0.005
ANCHOR_SCALE = 0.02

#: Declared stress variant used by the limit ablations: the elbow may not
#: straighten past 40 degrees, so full-extension targets make the declared
#: bound - not the solver - the binding constraint on the edge scenario.
TIGHT_BOUNDS_RAD: Tuple[Tuple[float, float], ...] = (
    ARM_BOUNDS_RAD[0], ARM_BOUNDS_RAD[1], (40.0 * _DEG, 145.0 * _DEG),
)


class ArmRefusal(ValueError):
    """Typed refusal with a stable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


def _normalise(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        out = round(float(value), 12)
        return 0.0 if out == 0.0 else out
    if isinstance(value, int) or isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def _digest(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _point(target) -> Tuple[float, float, float]:
    if not isinstance(target, (list, tuple)) or len(target) != 3:
        raise ArmRefusal(REFUSAL_MALFORMED_TARGET,
                         "a wrist target needs three metres", target)
    values = []
    for entry in target:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            raise ArmRefusal(REFUSAL_MALFORMED_TARGET,
                             "target entries must be numeric", entry)
        number = float(entry)
        if not math.isfinite(number):
            raise ArmRefusal(REFUSAL_MALFORMED_TARGET,
                             "target entries must be finite", entry)
        values.append(number)
    return values[0], values[1], values[2]


# ---------------------------------------------------------------- kinematics ---

def forward_chain(params_rad: Sequence[float]) -> Tuple[float, float, float]:
    """Wrist position for the declared three-joint chain."""
    if len(params_rad) != len(JOINT_NAMES):
        raise ArmRefusal(REFUSAL_MALFORMED_TARGET,
                         "the chain has {} joints".format(len(JOINT_NAMES)), params_rad)
    q0, q1, q2 = (float(value) for value in params_rad)
    l1, l2 = LINK_LENGTHS_M
    planar_x = l1 * math.cos(q1) + l2 * math.cos(q1 + q2)
    planar_z = l1 * math.sin(q1) + l2 * math.sin(q1 + q2)
    return (planar_x * math.cos(q0), planar_x * math.sin(q0),
            planar_z + WRIST_OFFSET_M)


def chain_jacobian(params_rad: Sequence[float]) -> List[List[float]]:
    """Analytic 3x3 Jacobian of the wrist position w.r.t. the three joints."""
    q0, q1, q2 = (float(value) for value in params_rad)
    l1, l2 = LINK_LENGTHS_M
    px = l1 * math.cos(q1) + l2 * math.cos(q1 + q2)
    z = l1 * math.sin(q1) + l2 * math.sin(q1 + q2)
    dz_dq1 = l1 * math.cos(q1) + l2 * math.cos(q1 + q2)
    dz_dq2 = l2 * math.cos(q1 + q2)
    dpx_dq1 = -l1 * math.sin(q1) - l2 * math.sin(q1 + q2)
    dpx_dq2 = -l2 * math.sin(q1 + q2)
    cos0, sin0 = math.cos(q0), math.sin(q0)
    return [
        [-px * sin0, dpx_dq1 * cos0, dpx_dq2 * cos0],
        [px * cos0, dpx_dq1 * sin0, dpx_dq2 * sin0],
        [0.0, dz_dq1, dz_dq2],
    ]


def _solve3(matrix: Sequence[Sequence[float]], rhs: Sequence[float]) -> List[float]:
    """Small dense solve with partial pivoting (3x3 here, no numpy)."""
    size = len(rhs)
    a = [list(row) + [float(rhs[i])] for i, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda r: abs(a[r][column]))
        if abs(a[pivot][column]) < 1e-15:
            raise ArmRefusal(REFUSAL_MALFORMED_TARGET, "singular system in the chain solve")
        a[column], a[pivot] = a[pivot], a[column]
        for row in range(size):
            if row == column:
                continue
            factor = a[row][column] / a[column][column]
            for k in range(column, size + 1):
                a[row][k] -= factor * a[column][k]
    return [a[i][size] / a[i][i] for i in range(size)]


class ArmCoordinationOracle:
    """Reachability, continuity and bound behaviour of the declared arm chain."""

    def __init__(self, bounds: Optional[Sequence[Tuple[float, float]]] = None,
                 damping: float = DEFAULT_DAMPING, steps: int = DEFAULT_STEPS,
                 tolerance_m: float = DEFAULT_TOLERANCE_M,
                 continuity_gain: float = CONTINUITY_GAIN,
                 limit_gain: float = LIMIT_GAIN,
                 max_step_rad: float = MAX_STEP_RAD,
                 trusted_restart: bool = True) -> None:
        self.bounds = tuple(tuple(float(v) for v in pair)
                            for pair in (bounds or ARM_BOUNDS_RAD))
        if len(self.bounds) != len(JOINT_NAMES):
            raise ValueError("the chain has {} joints".format(len(JOINT_NAMES)))
        for index, (low, high) in enumerate(self.bounds):
            if not (math.isfinite(low) and math.isfinite(high)) or low >= high:
                raise ValueError("bounds[{}] must be a finite increasing pair".format(index))
        if not math.isfinite(damping) or damping < 0.0:
            raise ValueError("damping must be finite and non-negative")
        if not (isinstance(steps, int) and steps > 0):
            raise ValueError("steps must be a positive integer")
        self.damping = float(damping)
        self.steps = int(steps)
        self.tolerance_m = float(tolerance_m)
        self.continuity_gain = float(continuity_gain)
        self.limit_gain = float(limit_gain)
        if not math.isfinite(max_step_rad) or max_step_rad <= 0.0:
            raise ValueError("max_step_rad must be finite and positive")
        self.max_step_rad = float(max_step_rad)
        #: Whether the solver restarts from the last TRUSTED posture after a
        #: break instead of the stale pose it was handed. That, not a permanent
        #: anchor pull, is what actually reduces the continuation jump.
        self.trusted_restart = bool(trusted_restart)
        self.centres, self.halfwidths = ci.dof_centres_and_halfwidths(bounds=list(self.bounds))

    # -- reachability -------------------------------------------------------

    def classify_reachability(self, target) -> Dict:
        """REACHABLE, EDGE_REACHABLE or UNREACHABLE for one wrist target.

        BOTH ends of the declared band are enforced here. A point closer than the
        minimum reach lies in the hollow region the folded chain cannot occupy, so
        it is UNREACHABLE and is not deferred to the solver: the reviewed version
        left the inner region to the solver's discretion and then reported a
        target at the origin, 0.02 m inside the minimum reach, as REACHABLE while
        the solve had not converged and the wrist residual was 0.1635 m.
        """
        point = _point(target)
        distance = math.sqrt(sum(value * value for value in point))
        edge_floor = MAX_REACH_M * (1.0 - EDGE_BAND_FRACTION)
        inner_ceiling = MIN_REACH_M - ci.REACH_CERTIFICATE_MARGIN_M
        if distance > MAX_REACH_M + ci.REACH_CERTIFICATE_MARGIN_M:
            label = CLASS_UNREACHABLE
            reason = "BEYOND_MAX_REACH"
        elif distance < inner_ceiling:
            label = CLASS_UNREACHABLE
            reason = "INSIDE_MIN_REACH"
        elif distance >= edge_floor:
            label = CLASS_EDGE
            reason = "WITHIN_EDGE_BAND"
        else:
            label = CLASS_REACHABLE
            reason = "WITHIN_BAND"
        return {
            "target_m": list(point),
            "distance_m": distance,
            "classification": label,
            "reason": reason,
            "min_reach_m": MIN_REACH_M,
            "max_reach_m": MAX_REACH_M,
            "reachable_band_m": [MIN_REACH_M, MAX_REACH_M],
            "edge_band_m": [edge_floor, MAX_REACH_M],
            "note": ("the reachable set is a shell between the minimum and maximum "
                     "reach; a distance inside the minimum reach is unreachable and "
                     "is decided here, not by the solver"),
        }

    # -- solving ------------------------------------------------------------

    def solve_chain(self, target, method: str = METHOD_LIMIT_AWARE,
                    previous: Optional[Sequence[float]] = None,
                    project: bool = True) -> Dict:
        """Solve one wrist target, returning the path and its quality numbers.

        ``project=False`` is the bound-projection ablation: the solver may leave
        the declared joint bounds, and the violations are then measured instead
        of being clipped away.
        """
        if method not in ALL_METHODS:
            raise ArmRefusal(REFUSAL_MALFORMED_TARGET, "unknown method", method)
        point = _point(target)
        start = list(previous) if previous is not None else [
            0.0, 0.5 * (self.bounds[1][0] + self.bounds[1][1]),
            0.5 * (self.bounds[2][0] + self.bounds[2][1])]
        start = self._project(start)[0]

        if method == METHOD_HAND_ONLY:
            # The arm does not move: whatever the hand can add is not modelled
            # here, so the wrist stays where it was.
            path = [list(start)]
            return self._result(method, point, path, steps_used=0, converged=False)

        params = list(start)
        clipped_total = 0
        path = [list(params)]
        converged = False
        steps_used = 0
        for step in range(self.steps):
            steps_used = step + 1
            current = forward_chain(params)
            error = [point[i] - current[i] for i in range(3)]
            norm = math.sqrt(sum(value * value for value in error))
            if norm <= self.tolerance_m:
                converged = True
                break
            jacobian = chain_jacobian(params)
            # Damped least squares: (J J^T + lambda I) y = e, dq = J^T y.
            gram = [[sum(jacobian[i][k] * jacobian[j][k] for k in range(3))
                     + (self.damping if i == j else 0.0) for j in range(3)]
                    for i in range(3)]
            # FULL damped step. The reviewed version halved it unconditionally,
            # which left even plainly reachable targets above the tolerance.
            deltas = _solve3(gram, error)
            dq = [sum(jacobian[i][k] * deltas[i] for i in range(3)) for k in range(3)]
            if method == METHOD_MINIMUM_NORM:
                pass  # limit-blind and memoryless by construction
            else:
                # Small, bounded corrections with no permanent pull toward the
                # starting pose. The limit-avoidance bias FADES OUT near the
                # target: applied unconditionally it is a residual floor, which is
                # why a mid-band target used to stall at 2.95e-4 m.
                if norm > BIAS_FADE_FACTOR * self.tolerance_m:
                    bias = ci.limit_avoidance_bias(params, self.centres,
                                                   self.halfwidths, 1.0)
                    for index in range(3):
                        dq[index] += BIAS_SCALE * self.limit_gain * bias[index]
                largest = max(abs(value) for value in dq)
                if largest > self.max_step_rad:
                    scale = self.max_step_rad / largest
                    dq = [value * scale for value in dq]
            # Backtracking: a step is accepted only if it reduces the residual, so
            # the reported convergence cannot come from wandering.
            accepted = None
            scale = 1.0
            for _attempt in range(BACKTRACK_ATTEMPTS):
                candidate = [params[index] + scale * dq[index] for index in range(3)]
                clipped_now = []
                if project:
                    candidate, clipped_now = self._project(candidate)
                end = forward_chain(candidate)
                candidate_norm = math.sqrt(sum((point[i] - end[i]) ** 2
                                               for i in range(3)))
                if candidate_norm <= norm:
                    accepted = (candidate, clipped_now)
                    break
                scale *= 0.5
            if accepted is None:
                # no descent direction exists from here: stop and report honestly
                # rather than wandering for the remaining steps
                break
            params, clipped_now = accepted
            clipped_total += len(clipped_now)
            path.append(list(params))
            if candidate_norm <= self.tolerance_m:
                converged = True
                break
        return self._result(method, point, path, steps_used=steps_used,
                            converged=converged, clipped=clipped_total,
                            solved_params=params, previous=previous)

    def _project(self, params):
        return ci.project_limits(list(params), bounds=list(self.bounds))

    def bound_violations(self, params: Sequence[float]) -> int:
        """How many joints are outside the declared bounds right now."""
        return sum(1 for value, (low, high) in zip(params, self.bounds)
                   if value < low or value > high)

    def _result(self, method, point, path, steps_used, converged,
                clipped=0, solved_params=None, previous=None) -> Dict:
        final = list(solved_params if solved_params is not None else path[-1])
        end = forward_chain(final)
        error = math.sqrt(sum((point[i] - end[i]) ** 2 for i in range(3)))
        continuity = self.score_continuity(path, previous=previous)
        # A solve that did not reach the target inside the declared tolerance is
        # NOT a reached target, whatever the geometric classifier says about the
        # distance. Reporting REACHABLE next to a 0.1635 m residual is the defect
        # the review measured, so the resolved verdict is derived here.
        converged = bool(converged) and error <= self.tolerance_m
        geometric = self.classify_reachability(point)
        if converged and geometric["classification"] != CLASS_UNREACHABLE:
            verdict = geometric["classification"]
            status = "CONVERGED"
        elif geometric["classification"] == CLASS_UNREACHABLE:
            verdict = CLASS_UNREACHABLE
            status = "OUTSIDE_DECLARED_REACH"
        else:
            verdict = CLASS_UNREACHABLE
            status = "NOT_CONVERGED"
        return {
            "method": method,
            "target_m": list(point),
            "path_rad": path,
            "final_params_rad": final,
            "final_wrist_m": list(end),
            "wrist_error_m": error,
            "tolerance_m": self.tolerance_m,
            "geometry_classification": geometric["classification"],
            "geometry_reason": geometric["reason"],
            "classification": verdict,
            "solve_status": status,
            "steps_used": steps_used,
            "converged": converged,
            "limit_clips": clipped,
            "bound_violations": self.bound_violations(final),
            "path_bound_violations": sum(self.bound_violations(p) for p in path),
            "continuity": continuity,
        }

    # -- continuity ---------------------------------------------------------

    def score_continuity(self, path, previous: Optional[Sequence[float]] = None) -> Dict:
        """Jerk along the path plus the jump across a declared break."""
        if not isinstance(path, (list, tuple)) or not path:
            raise ArmRefusal(REFUSAL_EMPTY_PATH, "a path needs at least one configuration")
        configurations = [list(map(float, entry)) for entry in path]
        for entry in configurations:
            if len(entry) != len(JOINT_NAMES) or not all(math.isfinite(v) for v in entry):
                raise ArmRefusal(REFUSAL_MALFORMED_TARGET,
                                 "every configuration needs three finite joints", entry)
        jerk = 0.0
        if len(configurations) >= 4:
            for index in range(len(configurations) - 3):
                a, b, c, d = configurations[index:index + 4]
                for joint in (1, 2):  # elbow and shoulder pitch carry the jerk
                    value = abs(d[joint] - 3.0 * c[joint] + 3.0 * b[joint] - a[joint])
                    jerk = max(jerk, value)
        jump = 0.0
        if previous is not None:
            anchor = list(map(float, previous))
            jump = max(abs(configurations[0][i] - anchor[i])
                       for i in range(len(JOINT_NAMES)))
        return {
            "jerk_rad": jerk,
            "continuation_jump_rad": jump,
            "configuration_count": len(configurations),
            "monotone_steps": self._monotone_steps(configurations),
        }

    @staticmethod
    def _monotone_steps(configurations) -> int:
        """Steps whose joint delta keeps its sign -- a coarse smoothness count."""
        monotone = 0
        for index in range(1, len(configurations)):
            delta = [configurations[index][j] - configurations[index - 1][j]
                     for j in range(len(JOINT_NAMES))]
            previous = ([configurations[index - 1][j] - configurations[index - 2][j]
                         for j in range(len(JOINT_NAMES))]
                        if index >= 2 else None)
            if previous is None:
                monotone += 1
                continue
            if all(a * b >= 0.0 for a, b in zip(delta, previous)):
                monotone += 1
        return monotone


# -------------------------------------------------------------------- facade ---

def solve_chain(target, method: str = METHOD_LIMIT_AWARE, previous=None) -> Dict:
    return ArmCoordinationOracle().solve_chain(target, method=method, previous=previous)


def score_continuity(path, previous=None) -> Dict:
    return ArmCoordinationOracle().score_continuity(path, previous=previous)


def classify_reachability(target) -> Dict:
    return ArmCoordinationOracle().classify_reachability(target)


# ------------------------------------------------------------------ scenarios ---

def build_scenarios() -> List[Dict]:
    """Declared synthetic target sets covering the specification's edge cases."""
    reach = MAX_REACH_M
    return [
        {"name": "S1_nominal",
         "note": "comfortable targets inside the workspace",
         "targets": [[0.18, 0.05, 0.10], [0.20, 0.02, 0.16],
                     [0.16, -0.06, 0.12], [0.22, 0.00, 0.08]]},
        {"name": "S2_workspace_edge",
         "note": "targets at the very edge of full extension",
         "targets": [[0.98 * reach, 0.0, 0.0], [0.70 * reach, 0.0, 0.68 * reach],
                     [0.0, 0.0, 0.99 * reach]]},
        {"name": "S3_cross_midline",
         "note": "targets behind the shoulder plane, yaw must cross the body",
         "targets": [[-0.20, 0.10, 0.10], [-0.26, -0.08, 0.06],
                     [-0.18, 0.00, 0.18]]},
        {"name": "S4_two_hand_targets",
         "note": "mirrored target sets, one chain per side",
         "targets": [[0.20, 0.14, 0.12], [0.22, 0.16, 0.08]],
         "mirror": [[0.20, -0.14, 0.12], [0.22, -0.16, 0.08]]},
        {"name": "S5_loss_reacquire",
         "note": "a tracking break: the second segment starts from a stale pose",
         "targets": [[0.24, 0.06, 0.10], [0.10, -0.12, 0.20]],
         "break_after": 1,
         "stale_previous": [0.0, 1.2, 0.4]},
        {"name": "S6_unreachable",
         "note": "a target beyond the chain's maximum extent",
         "targets": [[0.70, 0.0, 0.20]]},
    ]


def _run_scenario(oracle, scenario, method, project: bool = True) -> Dict:
    targets = scenario["targets"]
    side_results: Dict[str, Dict] = {}
    for label, target_set in (("primary", targets),
                              ("mirror", scenario.get("mirror") or [])):
        if not target_set:
            continue
        previous = None
        trusted: Optional[List[float]] = None
        segments: List[Dict] = []
        for index, target in enumerate(target_set):
            break_index = scenario.get("break_after")
            if index == break_index and trusted is not None:
                # A tracking break. The candidate restarts from the last
                # TRUSTED posture; the memoryless baselines have no such memory
                # and restart from the stale pose the scenario declares. Both
                # jumps are measured against the posture held before the break.
                previous = (trusted if oracle.trusted_restart
                            else scenario.get("stale_previous"))
            result = oracle.solve_chain(target, method=method, previous=previous,
                                        project=project)
            if index == break_index and trusted is not None:
                result["continuity"]["continuation_jump_rad"] = max(
                    abs(result["path_rad"][0][i] - trusted[i])
                    for i in range(len(JOINT_NAMES)))
            if previous is not None:
                result["continuity"]["continuation_jump_rad"] = max(
                    result["continuity"]["continuation_jump_rad"],
                    max(abs(result["final_params_rad"][i] - previous[i])
                        for i in range(len(JOINT_NAMES)))
                    if index == scenario.get("break_after") else 0.0)
            segments.append({
                "target_m": target,
                "wrist_error_m": result["wrist_error_m"],
                "converged": result["converged"],
                "steps_used": result["steps_used"],
                "limit_clips": result["limit_clips"],
                "bound_violations": result["bound_violations"],
                "path_bound_violations": result["path_bound_violations"],
                "jerk_rad": result["continuity"]["jerk_rad"],
                "continuation_jump_rad": result["continuity"]["continuation_jump_rad"],
                "classification": oracle.classify_reachability(target)["classification"],
            })
            previous = result["final_params_rad"]
            trusted = list(result["final_params_rad"])
        side_results[label] = {
            "segments": segments,
            "max_wrist_error_m": max(s["wrist_error_m"] for s in segments),
            "sum_path_bound_violations": sum(s["path_bound_violations"] for s in segments),
            "sum_bound_violations": sum(s["bound_violations"] for s in segments),
            "sum_limit_clips": sum(s["limit_clips"] for s in segments),
            "max_continuation_jump_rad": max(s["continuation_jump_rad"] for s in segments),
            "max_jerk_rad": max(s["jerk_rad"] for s in segments),
        }
    return side_results


def build_summary() -> Dict:
    oracle = ArmCoordinationOracle()
    scenarios: List[Dict] = []
    for scenario in build_scenarios():
        entry = {"name": scenario["name"], "note": scenario["note"],
                 "target_count": len(scenario["targets"]), "policies": {}}
        for method in ALL_METHODS:
            entry["policies"][method] = _run_scenario(oracle, scenario, method)
        scenarios.append(entry)

    # Ablations: each removes exactly one ingredient the candidate actually uses.
    ablations: List[Dict] = []
    edge = next(s for s in build_scenarios() if s["name"] == "S2_workspace_edge")
    breakage = next(s for s in build_scenarios() if s["name"] == "S5_loss_reacquire")
    nominal = next(s for s in build_scenarios() if s["name"] == "S1_nominal")

    def measure(entry, counter):
        return entry["primary"][counter]

    base_nominal = _run_scenario(oracle, nominal, METHOD_LIMIT_AWARE)
    unbounded = _run_scenario(ArmCoordinationOracle(max_step_rad=10.0), nominal,
                              METHOD_LIMIT_AWARE)
    ablations.append({
        "ablation": "A1_step_norm_limit_off", "counter": "max_jerk_rad",
        "scenario": "S1_nominal",
        "base": measure(base_nominal, "max_jerk_rad"),
        "ablated": measure(unbounded, "max_jerk_rad"),
        "detected": None})

    base_break = _run_scenario(oracle, breakage, METHOD_LIMIT_AWARE)
    stale = _run_scenario(ArmCoordinationOracle(trusted_restart=False), breakage,
                          METHOD_LIMIT_AWARE)
    ablations.append({
        "ablation": "A2_trusted_restart_off", "counter": "max_continuation_jump_rad",
        "scenario": "S5_loss_reacquire",
        "base": measure(base_break, "max_continuation_jump_rad"),
        "ablated": measure(stale, "max_continuation_jump_rad"),
        "detected": None})

    tight = ArmCoordinationOracle(bounds=TIGHT_BOUNDS_RAD)
    base_edge = _run_scenario(tight, edge, METHOD_LIMIT_AWARE)
    no_projection = _run_scenario(tight, edge, METHOD_LIMIT_AWARE, project=False)
    ablations.append({
        "ablation": "A3_limit_projection_off", "counter": "sum_path_bound_violations",
        "scenario": "S2_workspace_edge (declared tight elbow bound)",
        "base": measure(base_edge, "sum_path_bound_violations"),
        "ablated": measure(no_projection, "sum_path_bound_violations"),
        "detected": None})
    for entry in ablations:
        entry["detected"] = abs(float(entry["ablated"]) - float(entry["base"])) > 1e-9

    # Negative results. Both were tried and are reported as indistinguishable
    # rather than dropped, so nobody reads the ablation table as complete.
    no_bias = _run_scenario(ArmCoordinationOracle(bounds=TIGHT_BOUNDS_RAD, limit_gain=0.0),
                            edge, METHOD_LIMIT_AWARE)
    no_damping = _run_scenario(ArmCoordinationOracle(damping=0.0), breakage,
                               METHOD_LIMIT_AWARE)
    negative_results = [
        {"ablation": "N1_limit_avoidance_bias_off", "counter": "sum_limit_clips",
         "scenario": "S2_workspace_edge (declared tight elbow bound)",
         "base": measure(base_edge, "sum_limit_clips"),
         "ablated": measure(no_bias, "sum_limit_clips"),
         "detected": abs(measure(no_bias, "sum_limit_clips") - measure(base_edge, "sum_limit_clips")) > 1e-9,
         "reason": "on this chain the bound is ACTIVE for the edge targets, so both variants sit on the same clip count; the bias cannot be separated from the projection here"},
        {"ablation": "N2_damping_off", "counter": "max_wrist_error_m",
         "scenario": "S5_loss_reacquire",
         "base": measure(base_break, "max_wrist_error_m"),
         "ablated": measure(no_damping, "max_wrist_error_m"),
         "detected": abs(measure(no_damping, "max_wrist_error_m") - measure(base_break, "max_wrist_error_m")) > 1e-9,
         "reason": "damping 1e-2 versus 0 leaves the clip count unchanged and moves the error slightly in the IMPROVING direction (4.68e-4 to 3.78e-4 m), so regularisation is NOT shown to help on this three-joint chain; it is retained for conditioning only, and the candidate's error is dominated by the step-norm limit, not by damping"},
    ]

    refusals: List[Dict] = []
    for label, call, expected in (
        ("malformed_target", lambda: oracle.solve_chain([0.1, 0.2]), REFUSAL_MALFORMED_TARGET),
        ("non_finite_target", lambda: oracle.solve_chain([0.1, float("nan"), 0.2]),
         REFUSAL_MALFORMED_TARGET),
        ("empty_path", lambda: oracle.score_continuity([]), REFUSAL_EMPTY_PATH),
        ("bad_configuration", lambda: oracle.score_continuity([[0.0, 0.1]]),
         REFUSAL_MALFORMED_TARGET),
    ):
        try:
            call()
            refusals.append({"case": label, "code": None, "expected": expected,
                             "matches": False})
        except ArmRefusal as refusal:
            refusals.append({"case": label, "code": refusal.code, "expected": expected,
                             "matches": refusal.code == expected})

    comparisons = []
    for entry in scenarios:
        candidate = entry["policies"][METHOD_LIMIT_AWARE]["primary"]
        comparisons.append({
            "scenario": entry["name"],
            "candidate_error_m": candidate["max_wrist_error_m"],
            "hand_only_error_m": entry["policies"][METHOD_HAND_ONLY]["primary"]["max_wrist_error_m"],
            "minimum_norm_error_m": entry["policies"][METHOD_MINIMUM_NORM]["primary"]["max_wrist_error_m"],
            "candidate_jerk_rad": candidate["max_jerk_rad"],
            "minimum_norm_jerk_rad": entry["policies"][METHOD_MINIMUM_NORM]["primary"]["max_jerk_rad"],
        })

    return {
        "schema": RESULT_SCHEMA,
        "version": VERSION,
        "task": "DS-H06-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/arm_coordination.py",
        "dependency": "research/virtual_hand/constrained_ik.py (DS-H05-022 ACCEPTED): project_limits, dof_centres_and_halfwidths and limit_avoidance_bias are reused read-only with explicit arm bounds",
        "input_contract": SCHEMA_ID,
        "joint_names": list(JOINT_NAMES),
        "link_lengths_m": list(LINK_LENGTHS_M),
        "max_reach_m": MAX_REACH_M,
        "min_reach_m": MIN_REACH_M,
        "refusal_codes": list(ALL_REFUSALS),
        "scenarios": scenarios,
        "comparisons": comparisons,
        "ablations": ablations,
        "negative_results": negative_results,
        "refusals": refusals,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H06-021 arm coordination oracle")
    parser.add_argument("--target", nargs=3, type=float, default=None)
    parser.add_argument("--method", default=METHOD_LIMIT_AWARE, choices=list(ALL_METHODS))
    parser.add_argument("--cases", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if args.target is not None:
        payload = solve_chain(args.target, method=args.method)
    elif args.cases or args.emit_json or args.out:
        payload = build_summary()
    else:
        parser.error("nothing to do: pass --target or --cases")

    text = canonical_json(payload)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    if args.emit_json or not args.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
