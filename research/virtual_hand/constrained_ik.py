#!/usr/bin/env python3
"""Deterministic constrained multi-tip inverse kinematics (DS-H05-022).

Solves fingertip position targets with joint-limit avoidance, and **refuses to
claim convergence when the target is unreachable**. Four methods are compared on
one scenario matrix so the choice of solver is an evidenced decision rather than
a preference.

Methods
-------
``dls``                damped least squares (Levenberg-Marquardt):
                       ``dq = J^T (J J^T + lambda^2 I)^-1 e``
``ccd``                cyclic coordinate descent: for each tip, walk the joint
                       chain tip-ward to root and apply the closed-form angle
                       that best aligns the tip with the target about that DOF's
                       world axis
``jacobian_transpose``  ``dq = alpha J^T e``
``pseudoinverse``      ``dq = J^T (J J^T)^-1 e`` with NO damping -- the naive
                       baseline, included because it is the obvious thing to
                       write and it breaks exactly where the others do not

Joint-limit avoidance
---------------------
Limits are enforced in two places, and the distinction matters:

* **projection** clamps ``q`` into its bounds every iteration. This guarantees
  the "zero bound violation" metric but does nothing to keep the solution away
  from the limit, so a projected solver tends to jam against a bound.
* **null-space bias** adds ``N z`` where ``N = I - J^+ J`` and ``z`` pushes each
  DOF toward the middle of its range, weighted by how close it already is to a
  limit. ``N z`` is a motion that does not change the tip positions, so the
  limits can be respected *without* giving up accuracy.

``no_nullspace`` is an ablation, not a variant, precisely because projection
alone looks like it works until you measure how often it clips.

Unreachable refusal
-------------------
Three outcomes are kept strictly apart, because collapsing them lets a solver
limitation masquerade as a fact about the world:

``UNREACHABLE_TARGET``   the TARGET cannot exist. Requires a GEOMETRIC
                         certificate: the distance from the root exceeds the
                         sum of the link lengths, which no joint configuration
                         can span. Never inferred from a solver.
``STALLED_NO_CONVERGENCE`` the SOLVER stopped improving. Says nothing about the
                         target; a local method stalling on a target that
                         provably exists is ordinary.
``ITERATION_LIMIT``      the budget ran out while still improving.

Convergence is claimed only when the residual is measured within tolerance. The
certificate is computed from the SAME bone offsets, root position and frame the
solver uses, and a converged solve can never also be certified unreachable --
that exclusion is enforced rather than assumed.

Reuse, not duplication
----------------------
The analytic Jacobian is the one already accepted in DS-H05-001
(``reference_kinematics.analytic_jacobian``), verified against finite
differences to ~1e-11. :func:`analytic_jacobian` here is a thin adapter that
stacks it across tips; re-deriving it would create a second definition that
could drift from the accepted one.

Synthetic targets only. No device, patient or clinical claim is made.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import reference_kinematics as rk  # noqa: E402

Vec3 = Tuple[float, float, float]

SCHEMA_ID = "neuralife.virtual-hand.constrained-ik/1.0.0"

#: The five fingertip effectors, in deterministic order.
TIP_NAMES: Tuple[str, ...] = ("ThumbTip", "IndexTip", "MiddleTip", "RingTip",
                              "LittleTip")
TIP_JOINT_IDS: Dict[str, int] = {name: rk.JOINT_INDEX[name] for name in TIP_NAMES}

METHOD_DLS = "dls"
METHOD_CCD = "ccd"
METHOD_TRANSPOSE = "jacobian_transpose"
METHOD_PINV = "pseudoinverse"
#: The naive baseline is kept separate from the "compared" methods: it is here
#: to fail visibly, not to be selected.
COMPARED_METHODS = (METHOD_DLS, METHOD_CCD, METHOD_TRANSPOSE)
ALL_METHODS = (METHOD_DLS, METHOD_CCD, METHOD_TRANSPOSE, METHOD_PINV)
BASELINE_METHODS = (METHOD_TRANSPOSE, METHOD_PINV)

REFUSAL_UNREACHABLE = "UNREACHABLE_TARGET"
REFUSAL_ITERATION_LIMIT = "ITERATION_LIMIT"
#: The solver stopped improving. This says something about the SOLVER, not
#: about the target: a local method stalling on a target that provably exists is
#: normal, and reporting it as unreachable turned a solver limitation into a
#: false claim about the world.
REFUSAL_STALLED = "STALLED_NO_CONVERGENCE"
REFUSAL_SINGULAR = "SINGULAR_JACOBIAN"
REFUSAL_NO_TARGETS = "NO_TARGETS"
REFUSAL_UNKNOWN_TIP = "UNKNOWN_TIP"
REFUSAL_MALFORMED_TARGET = "MALFORMED_TARGET"
REFUSAL_NO_PROGRESS = "NO_PROGRESS"
ALL_REFUSALS = (REFUSAL_UNREACHABLE, REFUSAL_ITERATION_LIMIT, REFUSAL_STALLED,
                REFUSAL_SINGULAR, REFUSAL_NO_TARGETS, REFUSAL_UNKNOWN_TIP,
                REFUSAL_MALFORMED_TARGET, REFUSAL_NO_PROGRESS)

#: Refusals that assert something about the TARGET rather than the solver.
#: Only these may be read as "this cannot be done".
TARGET_CERTIFICATE_REFUSALS = (REFUSAL_UNREACHABLE,)

#: Margin added to the analytic reach bound before calling a target certified
#: unreachable, in metres. It absorbs the difference between summing link
#: lengths and the true reachable set.
REACH_CERTIFICATE_MARGIN_M = 1e-9

LOCAL_AXIS = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}

DEFAULT_DAMPING = 1e-2
DEFAULT_TRANSPOSE_GAIN = 0.5
DEFAULT_TOLERANCE_M = 1e-6
DEFAULT_MAX_ITERATIONS = 200

#: Deterministic restart patterns, named rather than seeded so the set is
#: reproducible and auditable. ``zeros`` alone is the single-start method.
RESTART_ZEROS = "zeros"
RESTART_CENTRES = "centres"
RESTART_LOW_QUARTER = "low_quarter"
RESTART_HIGH_QUARTER = "high_quarter"
ALL_RESTARTS = (RESTART_ZEROS, RESTART_CENTRES, RESTART_LOW_QUARTER,
                RESTART_HIGH_QUARTER)

#: A single start reproduces the textbook method; the full set is the standard
#: mitigation for a local method. Both are reported so the cost of escaping a
#: local minimum stays visible.
SINGLE_START = (RESTART_ZEROS,)
FULL_RESTARTS = ALL_RESTARTS


class IKRefusal(RuntimeError):
    """A solve was refused, with a machine-readable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


# ------------------------------------------------------------ linear algebra ---

def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _scale(a, s):
    return tuple(x * s for x in a)


def _cholesky_solve(matrix, rhs, floor=1e-14):
    """Solve ``matrix x = rhs`` for symmetric positive definite ``matrix``.

    Returns ``None`` when the matrix is not positive definite, which is exactly
    the signal the undamped baseline needs: an undamped ``J J^T`` becomes
    singular near a kinematic singularity, and reporting that beats returning a
    huge meaningless step.
    """
    n = len(matrix)
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            total = matrix[i][j] - sum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                if total <= floor:
                    return None
                lower[i][i] = math.sqrt(total)
            else:
                lower[i][j] = total / lower[j][j]
    # forward substitution: L y = rhs
    y = [0.0] * n
    for i in range(n):
        y[i] = (rhs[i] - sum(lower[i][k] * y[k] for k in range(i))) / lower[i][i]
    # back substitution: L^T x = y
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(lower[k][i] * x[k] for k in range(i + 1, n))) / lower[i][i]
    return x


# ------------------------------------------------------------------- limits ---

def project_limits(params_rad: Sequence[float], model=None,
                   bounds: Optional[Sequence[Tuple[float, float]]] = None):
    """Clamp parameters into their bounds.

    Returns ``(clamped, clipped_indices)``. The clipped indices are returned
    rather than swallowed because "it stayed in bounds" is not the same as "it
    never touched a limit", and only the second one is a quality signal.
    """
    model = model or rk.HandKinematicModel()
    specs = rk.default_dof_specs() if bounds is None else None
    clamped: List[float] = list(params_rad)
    clipped: List[int] = []
    for index in range(len(clamped)):
        if bounds is not None:
            low, high = bounds[index]
        else:
            low, high = specs[index].bounds_rad
        value = float(clamped[index])
        if not math.isfinite(value):
            value = (low + high) * 0.5
        if value < low:
            clamped[index] = low
            clipped.append(index)
        elif value > high:
            clamped[index] = high
            clipped.append(index)
        else:
            clamped[index] = value
    return clamped, clipped


def dof_centres_and_halfwidths(model=None,
                               bounds: Optional[Sequence[Tuple[float, float]]] = None):
    specs = rk.default_dof_specs() if bounds is None else None
    centres, halfwidths = [], []
    for index in range(len(specs) if bounds is None else len(bounds)):
        low, high = specs[index].bounds_rad if bounds is None else bounds[index]
        centres.append(0.5 * (low + high))
        halfwidths.append(max(1e-12, 0.5 * (high - low)))
    return centres, halfwidths


def limit_avoidance_bias(params_rad, centres, halfwidths, gain):
    """Push each DOF toward the middle of its range, weighted by proximity.

    A DOF sitting at its centre gets no push; one at a limit gets the full push.
    The weight is a squared normalised offset, so the bias stays out of the way
    during normal motion and only takes over near a bound.
    """
    bias = []
    for value, centre, halfwidth in zip(params_rad, centres, halfwidths):
        offset = (value - centre) / halfwidth
        weight = min(1.0, offset * offset)
        bias.append(-gain * weight * (value - centre) / halfwidth)
    return bias


# ---------------------------------------------------------------- jacobian ---

def analytic_jacobian(model, params_rad, target_names=TIP_NAMES,
                      root_position=(0.0, 0.0, 0.0),
                      root_rotation=(1.0, 0.0, 0.0, 0.0),
                      bone_offsets=None):
    """Stack the accepted analytic Jacobian into an ``m x ndof`` matrix.

    ``m = 3 * len(target_names)``. Column ``k`` is the stacked derivative of
    every target tip position with respect to DOF ``k``. This delegates to
    ``reference_kinematics.analytic_jacobian`` -- the implementation accepted
    under DS-H05-001 and verified against finite differences to ~1e-11 -- rather
    than deriving a second one that could drift from it.
    """
    joint_ids = [TIP_JOINT_IDS[name] for name in target_names]
    _ids, per_joint = rk.analytic_jacobian(
        model, params_rad, root_position=root_position,
        root_rotation=root_rotation, bone_offsets=bone_offsets, joints=joint_ids)
    ndof = len(params_rad)
    columns = [[] for _ in range(ndof)]
    for tip_slot in range(len(joint_ids)):
        for dof in range(ndof):
            columns[dof].extend(per_joint[tip_slot][dof])
    return columns


def _jacobian_transpose_product(columns, vector):
    """``J^T v`` for a column-major Jacobian."""
    return tuple(_dot(column, vector) for column in columns)


def _jacobian_product(columns, dq):
    """``J dq`` for a column-major Jacobian."""
    if not columns:
        return []
    m = len(columns[0])
    out = [0.0] * m
    for dof, column in enumerate(columns):
        delta = dq[dof]
        if delta == 0.0:
            continue
        for row in range(m):
            out[row] += column[row] * delta
    return out


def _gram(columns, damping):
    """``J J^T + lambda^2 I`` with lambda taken RELATIVE to the Gram scale.

    An absolute damping constant is a trap: ``J J^T`` here has entries of order
    1e-3 (lever arms are centimetres), so a "small" 1e-2 damping outweighs the
    signal and the solver crawls, stalling far from the target while still
    looking healthy. Scaling the damping by the largest diagonal entry makes the
    parameter mean the same thing regardless of bone lengths, and it keeps
    ``damping = 0`` exactly undamped for the naive baseline.
    """
    m = len(columns[0]) if columns else 0
    gram = [[0.0] * m for _ in range(m)]
    for column in columns:
        for i in range(m):
            ci = column[i]
            if ci == 0.0:
                continue
            for j in range(i, m):
                gram[i][j] += ci * column[j]
    for i in range(m):
        for j in range(i):
            gram[i][j] = gram[j][i]
    if damping > 0.0:
        scale = max([gram[i][i] for i in range(m)] or [0.0])
        lam2 = (damping * max(scale, 1e-12)) ** 2
        for i in range(m):
            gram[i][i] += lam2
    return gram


# ------------------------------------------------------------------ targets ---

def _validate_targets(targets):
    if not targets:
        raise IKRefusal(REFUSAL_NO_TARGETS, "no target tips were supplied")
    ordered = []
    for name in TIP_NAMES:
        if name not in targets:
            continue
        raw = targets[name]
        try:
            point = tuple(float(c) for c in raw)
        except (TypeError, ValueError):
            raise IKRefusal(REFUSAL_MALFORMED_TARGET,
                            "target {!r} is not a 3-vector: {!r}".format(name, raw))
        if len(point) != 3 or not all(math.isfinite(c) for c in point):
            raise IKRefusal(REFUSAL_MALFORMED_TARGET,
                            "target {!r} is not a finite 3-vector: {!r}".format(
                                name, raw))
        ordered.append((name, point))
    unknown = [k for k in targets if k not in TIP_NAMES]
    if unknown:
        raise IKRefusal(REFUSAL_UNKNOWN_TIP,
                        "unknown target tips: {}".format(sorted(unknown)),
                        detail={"unknown": sorted(unknown), "known": list(TIP_NAMES)})
    if not ordered:
        raise IKRefusal(REFUSAL_NO_TARGETS, "no known target tips were supplied")
    return ordered


def tip_reach_bound_m(model=None, tip_name=None, bone_offsets=None):
    """Upper bound on the root-to-tip distance, as the sum of link lengths.

    Each bone offset contributes at most its own length to the distance from the
    root, and the sum is attained only when the chain is perfectly straight. So
    this is a genuine bound, not an estimate: a target farther from the root
    than this CANNOT be reached by any joint configuration, which is what makes
    it a certificate rather than a guess.

    ``bone_offsets`` MUST be the geometry the solver actually uses. Defaulting
    to the standard offsets made the certificate contradict the solver whenever
    a caller supplied a scaled hand: with doubled offsets a genuinely reachable
    target was still judged against the old, shorter bound and certified
    unreachable.
    """
    model = model or rk.HandKinematicModel()
    offsets = bone_offsets if bone_offsets is not None else rk.default_bone_offsets()
    names = [tip_name] if tip_name else TIP_NAMES
    bounds = {}
    for name in names:
        tip_id = TIP_JOINT_IDS[name]
        total = 0.0
        joint = tip_id
        while True:
            parent = model.parent_of(joint)
            if parent is None:
                break
            offset = offsets.get(joint)
            if offset is not None:
                total += math.sqrt(sum(c * c for c in offset))
            joint = parent
        bounds[name] = total
    return bounds


def certify_reachability(targets, model=None, root_position=(0.0, 0.0, 0.0),
                         margin=REACH_CERTIFICATE_MARGIN_M, bone_offsets=None):
    """Say which targets are PROVABLY outside the reachable set.

    Returns a dict with the per-tip distance, the bound it was compared against
    and the certified list. A solver stall is deliberately NOT part of this: the
    only thing that certifies infeasibility is geometry.
    """
    ordered = _validate_targets(targets)
    model = model or rk.HandKinematicModel()
    bounds = tip_reach_bound_m(model, bone_offsets=bone_offsets)
    rows = {}
    certified = []
    for name, point in ordered:
        distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(point, root_position)))
        bound = bounds[name]
        is_out = distance > bound + margin
        rows[name] = {"distance_m": distance, "reach_bound_m": bound,
                      "certified_unreachable": is_out}
        if is_out:
            certified.append(name)
    return {"per_tip": rows, "certified_unreachable": certified,
            "margin_m": margin,
            "root_position": list(root_position),
            "bone_offsets": "caller-supplied" if bone_offsets is not None else "default",
            "basis": "sum of bone-offset lengths from root to tip"}


@dataclass
class IKResult:
    """Outcome of one solve. ``converged`` is the only success signal."""

    method: str
    converged: bool
    refusal: Optional[str]
    iterations: int
    params_rad: List[float]
    residual_m: float
    per_tip_error_m: Dict[str, float] = field(default_factory=dict)
    bound_violations: List[str] = field(default_factory=list)
    clipped_dofs: List[int] = field(default_factory=list)
    clip_events: int = 0
    nullspace_applied: bool = False
    tip_names: Tuple[str, ...] = ()
    restarts_used: int = 1
    restart_label: str = "zeros"
    #: Geometry-based evidence about the TARGET, kept separate from the
    #: solver's own outcome so the two can never be confused again.
    certified_unreachable: bool = False
    reach_certificate: Optional[Dict[str, object]] = None
    #: Set when a converging solve and the certificate disagreed. Must stay
    #: False in a healthy run; exposed rather than silently absorbed.
    contradiction_detected: bool = False

    @property
    def max_tip_error_m(self) -> float:
        return max(self.per_tip_error_m.values()) if self.per_tip_error_m else 0.0

    def as_dict(self) -> Dict[str, object]:
        return {
            "method": self.method, "converged": self.converged,
            "refusal": self.refusal, "iterations": self.iterations,
            "residual_m": self.residual_m,
            "max_tip_error_m": self.max_tip_error_m,
            "per_tip_error_m": {k: self.per_tip_error_m[k]
                                for k in sorted(self.per_tip_error_m)},
            "bound_violation_count": len(self.bound_violations),
            "clipped_dofs": self.clipped_dofs,
            "clip_events": self.clip_events,
            "nullspace_applied": self.nullspace_applied,
            "tip_names": list(self.tip_names),
            "restarts_used": self.restarts_used,
            "restart_label": self.restart_label,
            "certified_unreachable": self.certified_unreachable,
            "contradiction_detected": self.contradiction_detected,
        }


class ConstrainedIKSolver:
    """Deterministic multi-tip position IK with joint-limit avoidance."""

    def __init__(self, model=None, method: str = METHOD_DLS,
                 damping: float = DEFAULT_DAMPING,
                 transpose_gain: float = DEFAULT_TRANSPOSE_GAIN,
                 tolerance_m: float = DEFAULT_TOLERANCE_M,
                 max_iterations: int = DEFAULT_MAX_ITERATIONS,
                 nullspace_gain: float = 0.4,
                 apply_nullspace: bool = True,
                 restarts: Sequence[str] = SINGLE_START,
                 bounds: Optional[Sequence[Tuple[float, float]]] = None,
                 bone_offsets=None) -> None:
        if method not in ALL_METHODS:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET,
                            "unknown method {!r}".format(method))
        if not math.isfinite(damping) or damping < 0.0:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET, "damping must be >= 0")
        if not math.isfinite(tolerance_m) or tolerance_m <= 0.0:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET, "tolerance_m must be > 0")
        if max_iterations < 0:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET, "max_iterations must be >= 0")
        self.model = model or rk.HandKinematicModel()
        self.method = method
        self.damping = float(damping)
        self.transpose_gain = float(transpose_gain)
        self.tolerance_m = float(tolerance_m)
        self.max_iterations = int(max_iterations)
        self.nullspace_gain = float(nullspace_gain)
        self.apply_nullspace = bool(apply_nullspace)
        if not restarts:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET, "restarts must not be empty")
        unknown = [r for r in restarts if r not in ALL_RESTARTS]
        if unknown:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET,
                            "unknown restart patterns: {}".format(sorted(unknown)))
        self.restarts = tuple(restarts)
        self.bone_offsets = bone_offsets
        # Held so FK and the certificate are given the SAME frame; letting them
        # default separately is how the two could drift apart.
        self.root_position = (0.0, 0.0, 0.0)
        self.root_rotation = (1.0, 0.0, 0.0, 0.0)
        self.bounds = tuple(bounds) if bounds is not None else None
        self._ndof = len(self.bounds) if self.bounds is not None \
            else len(rk.default_dof_specs())
        self._centres, self._halfwidths = dof_centres_and_halfwidths(
            self.model, self.bounds)

    # -- helpers -----------------------------------------------------------

    @property
    def ndof(self) -> int:
        return self._ndof

    def _fk(self, params):
        return rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(params),
            bone_offsets=self.bone_offsets)

    def _tip_errors(self, fk, ordered_targets):
        errors, stacked = {}, []
        for name, target in ordered_targets:
            position = fk.position(TIP_JOINT_IDS[name])
            delta = _sub(target, position)
            errors[name] = math.sqrt(_dot(delta, delta))
            stacked.extend(delta)
        return errors, stacked

    def _project(self, params):
        return project_limits(params, self.model, self.bounds)

    # -- step rules --------------------------------------------------------

    def _step_dls(self, columns, error, params):
        """Damped least squares plus an optional null-space limit bias."""
        m = len(error)
        gram = _gram(columns, self.damping)
        y = _cholesky_solve(gram, list(error))
        if y is None:
            return None, False, False
        dq = list(_jacobian_transpose_product(columns, y))
        nullspace = False
        if self.apply_nullspace and self.nullspace_gain > 0.0:
            bias = limit_avoidance_bias(params, self._centres, self._halfwidths,
                                        self.nullspace_gain)
            jz = _jacobian_product(columns, bias)
            wz = _cholesky_solve(gram, jz)
            if wz is not None:
                # N z = z - J^T (J J^T + damp^2 I)^-1 J z, computed without ever
                # forming the ndof x ndof projector.
                correction = _jacobian_transpose_product(columns, wz)
                for k in range(len(dq)):
                    dq[k] += bias[k] - correction[k]
                nullspace = True
        return dq, True, nullspace

    def _step_pseudoinverse(self, columns, error, params):
        """Undamped least squares -- the naive baseline, kept to fail visibly."""
        gram = _gram(columns, 0.0)
        y = _cholesky_solve(gram, list(error))
        if y is None:
            return None, False, False
        return list(_jacobian_transpose_product(columns, y)), True, False

    def _line_search(self, params, dq, current_residual, ordered,
                     halvings=14):
        """Backtrack ``dq`` until the residual actually falls.

        Returns ``(params, clipped_dofs)``. An exhausted search still takes the
        smallest step tried, so the solver makes the little progress available
        and the stall detector -- rather than the line search -- decides when to
        give up.
        """
        scale = 1.0
        clipped: List[int] = []
        for _ in range(halvings):
            candidate = [p + scale * d for p, d in zip(params, dq)]
            projected, clipped = self._project(candidate)
            trial = self._fk(projected)
            trial_errors, _ = self._tip_errors(trial, ordered)
            if max(trial_errors.values()) < current_residual:
                return projected, clipped
            scale *= 0.5
        candidate = [p + scale * d for p, d in zip(params, dq)]
        projected, clipped = self._project(candidate)
        return projected, clipped

    def _step_transpose(self, columns, error, params):
        """``dq = alpha J^T e``, normalised by the Jacobian's own scale.

        The step is divided by the largest squared column norm so ``alpha``
        means the same thing regardless of how far the tips are from their
        pivots. Without that normalisation the rule crawls on a long-lever pose
        and races on a short one, which would make it look worse than it is.
        """
        raw = list(_jacobian_transpose_product(columns, error))
        scale = max([_dot(column, column) for column in columns] or [1.0])
        scale = max(scale, 1e-12)
        dq = [self.transpose_gain * v / scale for v in raw]
        largest = max((abs(v) for v in dq), default=0.0)
        cap = 0.35
        if largest > cap:
            dq = [v * (cap / largest) for v in dq]
        # The bias is applied in the same direction as the step: the transpose
        # rule has no projector, so there is no null space to hide it in.
        if self.apply_nullspace and self.nullspace_gain > 0.0:
            bias = limit_avoidance_bias(params, self._centres, self._halfwidths,
                                        self.nullspace_gain)
            bias_cap = 0.05
            biggest = max((abs(v) for v in bias), default=0.0)
            if biggest > bias_cap:
                bias = [v * (bias_cap / biggest) for v in bias]
            dq = [d + b for d, b in zip(dq, bias)]
            return dq, True, True
        return dq, True, False

    def _step_ccd(self, fk, ordered_targets, params, gain=1.0):
        """One cyclic coordinate descent sweep over every tip.

        Each DOF is solved in closed form: with the tip and the joint pivot
        fixed, the rotation about that DOF's world axis that best aligns the tip
        with its target is ``atan2((v1 x v2).a, v1.v2)`` on the components
        perpendicular to ``a``.

        The axis ``a`` is RECOVERED FROM THE ACCEPTED ANALYTIC JACOBIAN rather
        than read off ``anim_frame_rotations``. A joint composes its DOFs as
        ``Rz(c) * Ry(b) * Rx(a)``, so the effective world axis of the ``y`` and
        ``z`` DOFs depends on the rotations applied before them and is not
        simply the local axis mapped through one frame. Using the frame directly
        looked plausible and left CCD stalled at ~1e-3 on targets it should
        reach. Since ``J_k = a x r`` for ``r = tip - pivot``, we have
        ``r x J_k = a|r|^2 - r(r.a)``, which is exactly ``a|r|^2`` whenever the
        axis is perpendicular to ``r`` -- the usual revolute case. So
        ``a = (r x J_k)/|r|^2`` is authoritative and cheap.
        """
        dof_specs = rk.default_dof_specs()
        moved = list(params)
        clamps = 0
        for name, target in ordered_targets:
            tip_id = TIP_JOINT_IDS[name]
            for joint in reversed(self.model.ancestors_of(tip_id)):
                dof_indices = [i for i, spec in enumerate(dof_specs)
                               if spec.joint == joint]
                if not dof_indices:
                    continue
                columns = analytic_jacobian(self.model, moved, (name,),
                                            bone_offsets=self.bone_offsets)
                pivot = fk.positions[joint]
                tip = fk.positions[tip_id]
                r = _sub(tip, pivot)
                r2 = _dot(r, r)
                if r2 < 1e-18:
                    continue
                for dof_index in dof_indices:
                    if self.bounds is not None and dof_index >= len(self.bounds):
                        continue
                    column = columns[dof_index]
                    axis = rk.vec_cross(r, column)
                    norm = math.sqrt(_dot(axis, axis))
                    if norm < 1e-15:
                        continue
                    axis = _scale(axis, 1.0 / norm)
                    v1 = _sub(tip, pivot)
                    v2 = _sub(target, pivot)
                    v1 = _sub(v1, _scale(axis, _dot(v1, axis)))
                    v2 = _sub(v2, _scale(axis, _dot(v2, axis)))
                    n1 = math.sqrt(_dot(v1, v1))
                    n2 = math.sqrt(_dot(v2, v2))
                    if n1 < 1e-12 or n2 < 1e-12:
                        continue
                    cross = rk.vec_cross(v1, v2)
                    angle = math.atan2(_dot(cross, axis), _dot(v1, v2))
                    low, high = (self.bounds[dof_index]
                                 if self.bounds is not None
                                 else dof_specs[dof_index].bounds_rad)
                    proposed = moved[dof_index] + gain * angle
                    bounded = min(high, max(low, proposed))
                    if bounded != proposed:
                        # CCD clamps inside its own update, so the event has to
                        # be counted HERE. Previously the early continue path
                        # left clip_events at zero and CCD looked as if it never
                        # touched a limit.
                        clamps += 1
                    moved[dof_index] = bounded
                    fk = self._fk(moved)
                    tip = fk.positions[tip_id]
        return moved, clamps

    # -- solve -------------------------------------------------------------

    def _initial_for(self, pattern):
        """A deterministic starting configuration for one restart pattern."""
        if pattern == RESTART_ZEROS:
            return [0.0] * self._ndof
        fractions = {RESTART_CENTRES: 0.5, RESTART_LOW_QUARTER: 0.25,
                     RESTART_HIGH_QUARTER: 0.75}
        if pattern not in fractions:
            raise IKRefusal(REFUSAL_MALFORMED_TARGET,
                            "unknown restart pattern {!r}".format(pattern))
        fraction = fractions[pattern]
        starts = []
        for index in range(self._ndof):
            low, high = (self.bounds[index] if self.bounds is not None
                         else rk.default_dof_specs()[index].bounds_rad)
            starts.append(low + fraction * (high - low))
        return starts

    def solve(self, targets, initial_params=None) -> IKResult:
        """Solve for the requested fingertip positions.

        Raises :class:`IKRefusal` only for malformed INPUT (no targets, unknown
        tip, non-finite target). An infeasible target is not an input error: it
        returns a result with ``converged=False`` and a refusal code, so a
        caller cannot mistake "unreachable" for "raised an exception and was
        therefore skipped".

        When ``restarts`` holds more than one pattern this runs the method from
        each in a fixed order and keeps the best result, stopping at the first
        converged start. Single-start behaviour is preserved exactly by
        ``restarts=SINGLE_START``, so the cost of escaping a local minimum is
        measurable rather than assumed.
        """
        ordered = _validate_targets(targets)
        tip_names = tuple(name for name, _ in ordered)

        # A certificate, not a heuristic: geometry can prove a target is out of
        # reach, and only that justifies UNREACHABLE_TARGET. A solver that
        # merely stalls has said nothing about the target.
        certificate = certify_reachability(
            targets, self.model, root_position=self.root_position,
            bone_offsets=self.bone_offsets)

        if initial_params is not None:
            starts = [("explicit", [float(v) for v in initial_params])]
        else:
            starts = [(pattern, self._initial_for(pattern))
                      for pattern in self.restarts]

        best: Optional[IKResult] = None
        used = 0
        for label, start in starts:
            used += 1
            result = self._solve_from(ordered, tip_names, start)
            result.restart_label = label
            result.restarts_used = used
            result.reach_certificate = certificate
            if result.converged:
                # A solver that CONVERGED has proved the target reachable, so it
                # cannot simultaneously be certified unreachable. Enforcing the
                # exclusion here means a stale or mismatched bound can never
                # produce the contradiction, whatever the geometry is.
                if certificate["certified_unreachable"]:
                    result.contradiction_detected = True
                    result.certified_unreachable = False
                    result.reach_certificate = dict(certificate)
                    result.reach_certificate["certified_unreachable"] = []
                    result.reach_certificate["overridden_by_convergence"] = True
                return result
            if best is None or result.residual_m < best.residual_m:
                best = result
        best.restarts_used = used

        # Only NOW, after every start has failed, does the certificate decide
        # what the failure means.
        if certificate["certified_unreachable"]:
            best.refusal = REFUSAL_UNREACHABLE
            best.certified_unreachable = True
        elif best.refusal == REFUSAL_UNREACHABLE:
            # A stall must never be reported as an infeasibility claim.
            best.refusal = REFUSAL_STALLED
        return best

    def _solve_from(self, ordered, tip_names, initial_params) -> IKResult:
        if initial_params is None:
            params = [centre for centre in self._centres]
            if self.bounds is None:
                params = [0.0] * self._ndof
        else:
            params = [float(v) for v in initial_params]
            if len(params) != self._ndof:
                raise IKRefusal(
                    REFUSAL_MALFORMED_TARGET,
                    "initial_params has {} entries but the model has {} DOFs".format(
                        len(params), self._ndof))
        params, clipped = self._project(params)

        clip_events = 0
        nullspace_used = False
        best_residual = float("inf")
        best_params = list(params)
        stall = 0
        iteration = 0
        refusal: Optional[str] = None
        converged = False

        for iteration in range(self.max_iterations + 1):
            fk = self._fk(params)
            errors, error = self._tip_errors(fk, ordered)
            residual = max(errors.values()) if errors else 0.0
            if residual < best_residual - 1e-12:
                best_residual = residual
                best_params = list(params)
                stall = 0
            else:
                stall += 1
            if residual <= self.tolerance_m:
                converged = True
                break
            if iteration == self.max_iterations:
                # Out of budget while still improving is a different outcome
                # from stalling, and neither is a claim about reachability.
                refusal = (REFUSAL_STALLED if stall > 0
                           else REFUSAL_ITERATION_LIMIT)
                break
            if stall > 12:
                # The solver stopped improving. That is a statement about the
                # solver; whether the target exists is decided by the reach
                # certificate in solve(), never here.
                refusal = REFUSAL_STALLED
                break

            if self.method == METHOD_CCD:
                params, ccd_clamps = self._step_ccd(fk, ordered, params)
                clip_events += ccd_clamps
                params, clipped = self._project(params)
                if clipped:
                    clip_events += len(clipped)
                continue

            columns = analytic_jacobian(self.model, params, tip_names,
                                       bone_offsets=self.bone_offsets)
            if self.method == METHOD_DLS:
                dq, ok, ns = self._step_dls(columns, error, params)
            elif self.method == METHOD_PINV:
                dq, ok, ns = self._step_pseudoinverse(columns, error, params)
            else:
                dq, ok, ns = self._step_transpose(columns, error, params)
            if not ok or dq is None:
                refusal = REFUSAL_SINGULAR
                break
            nullspace_used = nullspace_used or ns

            if self.method == METHOD_TRANSPOSE:
                # A fixed transpose step limit-cycles: the gradient stays well
                # away from zero (measured at ~7.6e-4 here) while the residual
                # stops moving, so the rule is not at a stationary point, it
                # simply cannot make progress at that step length. Backtracking
                # the step is the standard remedy and turns the transpose rule
                # into a real competitor instead of a straw man.
                params, clipped = self._line_search(params, dq, residual, ordered)
            else:
                candidate = [p + d for p, d in zip(params, dq)]
                projected, clipped = self._project(candidate)
                params = projected
            if clipped:
                clip_events += len(clipped)

        if not converged and refusal is None:
            refusal = REFUSAL_STALLED

        final_params = params if converged else best_params
        final_fk = self._fk(final_params)
        final_errors, _ = self._tip_errors(final_fk, ordered)

        # A converged flag that does not match the measured residual would make
        # every downstream metric a lie, so it is re-derived from the result
        # rather than carried over from the loop.
        measured = max(final_errors.values()) if final_errors else float("inf")
        if converged and measured > max(self.tolerance_m,
                                        DEFAULT_TOLERANCE_M) * 10.0:
            # Downgraded to a stall, not to unreachability: a failed tolerance
            # re-check says the solver did not meet the bar, nothing more.
            converged = False
            refusal = refusal or REFUSAL_STALLED

        return IKResult(
            method=self.method, converged=converged, refusal=refusal,
            iterations=iteration, params_rad=list(final_params),
            residual_m=measured, per_tip_error_m=final_errors,
            bound_violations=self.model.bounds_violations(final_params),
            clipped_dofs=sorted(set(clipped)), clip_events=clip_events,
            nullspace_applied=nullspace_used, tip_names=tip_names)

    def solve_best_of(self, targets, initial_params=None,
                      methods: Sequence[str] = COMPARED_METHODS):
        """Run several methods and keep the best converged one.

        The comparison is reported by the caller, not hidden here: ties and
        losses are evidence about the methods, so this returns results for all
        of them and a separate function extracts the winner.
        """
        results = []
        for method in methods:
            solver = ConstrainedIKSolver(
                model=self.model, method=method, damping=self.damping,
                transpose_gain=self.transpose_gain, tolerance_m=self.tolerance_m,
                max_iterations=self.max_iterations,
                nullspace_gain=self.nullspace_gain,
                apply_nullspace=self.apply_nullspace, restarts=self.restarts,
                bounds=self.bounds,
                bone_offsets=self.bone_offsets)
            results.append(solver.solve(targets, initial_params=initial_params))
        return results


def pick_best(results: Sequence[IKResult]) -> Optional[IKResult]:
    """The best converged result, or ``None`` if nothing converged.

    ``None`` rather than the least-bad failure: if nothing converged, saying so
    is the only honest answer, and the caller still has every refusal code.
    """
    converged = [r for r in results if r.converged]
    if not converged:
        return None
    return min(converged, key=lambda r: (r.residual_m, r.clip_events,
                                         ALL_METHODS.index(r.method)))
