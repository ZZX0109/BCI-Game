#!/usr/bin/env python3
"""Deterministic low-dimensional intent to 20-control synergy baseline (H15).

Maps a small intent vector onto the 20 rig controls through a frozen
synergy basis, keeps the user's own contribution, the assistance contribution
and the arbitrated result **separately**, and always reports the
no-assistance counterfactual as well.

Why the separation matters
--------------------------
Collapsing user intent, assistance and the final command into one number
destroys the ability to answer the two questions that decide whether a shared
control scheme is safe:

* what did the *user* ask for?
* what would have happened **without** assistance?

So :meth:`SynergyDecoder.decode` returns four distinct 20-vectors:

============================  ==========================================
``user_only``                 the user's intent decoded and in bounds
``assistance_command``        the assistance contribution, tagged
                              ``ASSISTANCE_COMMAND``, unclamped by design
``final_output``              ``arbitrate(user_only, assistance_command)``
``counterfactual_no_assistance``  the same arbitration with authority 0
============================  ==========================================

``user_only`` is tagged ``MODEL_PREDICTION`` and the assistance vector
``ASSISTANCE_COMMAND``; the two provenances are never merged into one field.

Exactness when assistance is zero
---------------------------------
With a zero assistance intent the command is exactly ``+0.0`` in every channel,
so ``final_output`` is **bit-identical** to ``user_only`` -- not close, equal.
The counterfactual is computed by running the *same* arbitration function with
authority ``0.0`` rather than by copying ``user_only``, so it is a genuine
counterfactual and not an alias.

Maths
-----
The basis is a deterministic PCA of synthetic samples, computed with a cyclic
Jacobi eigendecomposition written against the standard library only::

    latent_i = (basis_i . (x - mean)) / sqrt(lambda_i)
    x_hat    = mean + sum_i latent_i * sqrt(lambda_i) * basis_i

Eigenvector signs are pinned (the largest-magnitude entry of each component is
made positive) and components are ordered by descending eigenvalue with ties
broken by index, so ``fit`` is reproducible run to run and across machines.

Units are normalised rig controls in ``[0, 1]``, in the 20-control semantic
order taken from the H05 oracle (``UNITY_CONTROL_TO_JOINT_AXIS``), so a
downstream consumer cannot accidentally reorder them.

This is a **synthetic baseline** for shared control. It is not fitted to any
person, and no claim is made that it improves anyone's control.
"""

from __future__ import annotations

import math
import os
import random
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

if __package__:
    from . import reference_kinematics as rk
else:
    import reference_kinematics as rk

__all__ = [
    "CONTROL_COUNT", "DEFAULT_RANK", "PROV_MODEL_PREDICTION",
    "PROV_ASSISTANCE_COMMAND", "CONTROL_NAMES", "control_label",
    "jacobi_eigen_symmetric", "SynergyBasis", "DecodeResult", "SynergyDecoder",
    "reconstruction_nrmse", "max_abs_error", "bound_violations",
    "rank4_dataset", "noisy_holdout",
]

# --------------------------------------------------------------- contract ---

CONTROL_COUNT = 20
DEFAULT_RANK = 4

#: Frozen authority range. Authority is the SHARE of control handed to the
#: assistance command, so 0.0 means the user is fully in control and 1.0 means
#: the assistance command is applied at its commanded magnitude. Negative
#: authority would make assistance oppose the user, and authority above 1.0
#: would over-drive past the commanded assistance; neither is a meaningful
#: share, so both are rejected instead of being silently clamped or applied.
AUTHORITY_MIN = 0.0
AUTHORITY_MAX = 1.0


def _require_authority(value):
    """Validate an authority weight against the frozen range."""
    weight = float(value)
    if not math.isfinite(weight):
        raise ValueError("authority must be finite; got {!r}".format(value))
    if not AUTHORITY_MIN <= weight <= AUTHORITY_MAX:
        raise ValueError(
            "authority {} is outside the frozen range [{}, {}]".format(
                weight, AUTHORITY_MIN, AUTHORITY_MAX))
    return weight

PROV_MODEL_PREDICTION = "MODEL_PREDICTION"
PROV_ASSISTANCE_COMMAND = "ASSISTANCE_COMMAND"

#: Semantic order of the 20 rig controls, taken from the H05 oracle so the
#: two modules cannot drift apart.
CONTROL_NAMES: Tuple[str, ...] = tuple(
    "{}.{}".format(joint, axis)
    for _index, joint, axis in rk.UNITY_CONTROL_TO_JOINT_AXIS
)


def control_label(index: int) -> str:
    """Human-readable label for a control index, for diagnostics."""
    if not 0 <= index < CONTROL_COUNT:
        raise IndexError("control index out of range: {}".format(index))
    return CONTROL_NAMES[index]


# --------------------------------------------------------- linear algebra ---

def _require_vector(values, size, what):
    vector = [float(v) for v in values]
    if len(vector) != size:
        raise ValueError("{} must have {} entries; got {}".format(what, size, len(vector)))
    for value in vector:
        if not math.isfinite(value):
            raise ValueError("{} contains a non-finite value: {!r}".format(what, value))
    return vector


def jacobi_eigen_symmetric(matrix, max_sweeps=100, tolerance=1e-13):
    """Eigendecomposition of a real symmetric matrix by cyclic Jacobi rotations.

    Standard library only. Returns ``(eigenvalues, eigenvectors)`` ordered by
    **descending** eigenvalue, where ``eigenvectors[i]`` is a unit vector for
    ``eigenvalues[i]``. Eigenvector signs are pinned so the result is
    reproducible rather than arbitrary.
    """
    n = len(matrix)
    if n == 0:
        return [], []
    for row in matrix:
        if len(row) != n:
            raise ValueError("matrix must be square")
    a = [[float(matrix[i][j]) for j in range(n)] for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if abs(a[i][j] - a[j][i]) > 1e-12 * max(1.0, abs(a[i][j])):
                raise ValueError("matrix must be symmetric")

    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

    for _sweep in range(max_sweeps):
        off = math.sqrt(sum(a[p][q] * a[p][q]
                            for p in range(n) for q in range(p + 1, n)))
        if off <= tolerance:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = a[p][q]
                if abs(apq) <= 1e-300:
                    continue
                theta = (a[q][q] - a[p][p]) / (2.0 * apq)
                if theta == 0.0:
                    t = 1.0
                else:
                    t = math.copysign(1.0, theta) / (abs(theta)
                                                     + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c

                for i in range(n):
                    if i == p or i == q:
                        continue
                    aip = a[i][p]
                    aiq = a[i][q]
                    a[i][p] = c * aip - s * aiq
                    a[p][i] = a[i][p]
                    a[i][q] = s * aip + c * aiq
                    a[q][i] = a[i][q]

                app = a[p][p]
                aqq = a[q][q]
                a[p][p] = app - t * apq
                a[q][q] = aqq + t * apq
                a[p][q] = 0.0
                a[q][p] = 0.0

                for i in range(n):
                    vip = v[i][p]
                    viq = v[i][q]
                    v[i][p] = c * vip - s * viq
                    v[i][q] = s * vip + c * viq

    eigenvalues = [a[i][i] for i in range(n)]
    vectors = [[v[i][j] for i in range(n)] for j in range(n)]

    order = sorted(range(n), key=lambda j: (-eigenvalues[j], j))
    ordered_values = [eigenvalues[j] for j in order]
    ordered_vectors = []
    for j in order:
        component = vectors[j]
        # Pin the sign so the basis is reproducible: the largest-magnitude
        # entry of every component is made positive.
        pivot = max(range(n), key=lambda i: (abs(component[i]), -i))
        if component[pivot] < 0.0:
            component = [-c for c in component]
        norm = math.sqrt(sum(c * c for c in component))
        if norm > 0.0:
            component = [c / norm for c in component]
        ordered_vectors.append(component)
    return ordered_values, ordered_vectors


# ----------------------------------------------------------------- records ---

@dataclass
class SynergyBasis:
    """A frozen synergy basis: mean plus orthonormal components."""

    mean: List[float]
    components: List[List[float]]
    eigenvalues: List[float]
    latent_scale: List[float]
    explained_variance_ratio: List[float]
    sample_count: int
    #: The rank the CALLER asked for, or ``None`` when they asked for whatever
    #: the data supports. It used to be filled with ``DEFAULT_RANK`` in that
    #: case, which recorded a request that was never made and could contradict
    #: :attr:`data_rank` outright.
    requested_rank: Optional[int]

    @property
    def rank(self) -> int:
        """Number of components carried (may be below the requested rank)."""
        return len(self.components)

    @property
    def data_rank(self) -> int:
        """How many components had a non-negligible eigenvalue."""
        return sum(1 for value in self.eigenvalues if value > 1e-12)

    def encode(self, controls: Sequence[float]) -> List[float]:
        """Project 20 controls onto the latent intent."""
        x = _require_vector(controls, CONTROL_COUNT, "controls")
        centred = [a - b for a, b in zip(x, self.mean)]
        latent = []
        for index, component in enumerate(self.components):
            projection = sum(c * d for c, d in zip(component, centred))
            scale = self.latent_scale[index]
            latent.append(0.0 if scale <= 0.0 else projection / scale)
        return latent

    def decode(self, latent: Sequence[float]) -> List[float]:
        """Reconstruct 20 controls from a latent intent.

        A latent shorter than the basis is zero-padded; a longer one is
        rejected, because silently ignoring extra intent would hide a caller
        error.
        """
        values = [float(v) for v in latent]
        if len(values) > self.rank:
            raise ValueError(
                "intent has {} entries but the basis has rank {}".format(
                    len(values), self.rank))
        for value in values:
            if not math.isfinite(value):
                raise ValueError("intent contains a non-finite value: {!r}".format(value))
        padded = values + [0.0] * (self.rank - len(values))
        out = list(self.mean)
        for index, component in enumerate(self.components):
            weight = padded[index] * self.latent_scale[index]
            for i in range(CONTROL_COUNT):
                out[i] += weight * component[i]
        return out


@dataclass
class DecodeResult:
    """The four separated outputs plus their provenance."""

    intent: List[float]
    user_only: List[float]
    user_only_provenance: str
    assistance_command: List[float]
    assistance_provenance: str
    final_output: List[float]
    counterfactual_no_assistance: List[float]
    authority: float
    bound_violations: List[str] = field(default_factory=list)

    def assist_effect(self) -> List[float]:
        """Per-channel difference the assistance made to the final output."""
        return [f - c for f, c in zip(self.final_output,
                                      self.counterfactual_no_assistance)]

    def as_dict(self) -> Dict[str, object]:
        return {
            "intent": list(self.intent),
            "user_only": list(self.user_only),
            "user_only_provenance": self.user_only_provenance,
            "assistance_command": list(self.assistance_command),
            "assistance_provenance": self.assistance_provenance,
            "final_output": list(self.final_output),
            "counterfactual_no_assistance": list(self.counterfactual_no_assistance),
            "authority": self.authority,
            "bound_violations": list(self.bound_violations),
        }


# ------------------------------------------------------------------ metrics ---

def reconstruction_nrmse(targets: Sequence[Sequence[float]],
                         reconstructions: Sequence[Sequence[float]]) -> float:
    """Range-normalised RMS reconstruction error.

    ``NRMSE = sqrt(mean((r - t)^2)) / (max(t) - min(t))`` over every entry of
    the whole matrix, so the result is dimensionless and comparable across
    datasets. A degenerate (constant) target yields 0 when the reconstruction
    is exact and ``inf`` otherwise, which fails loudly rather than silently
    scoring well.
    """
    if len(targets) != len(reconstructions):
        raise ValueError("targets and reconstructions differ in length")
    if not targets:
        return 0.0
    total = 0.0
    count = 0
    lo = None
    hi = None
    for target, recon in zip(targets, reconstructions):
        if len(target) != len(recon):
            raise ValueError("row width mismatch")
        for t, r in zip(target, recon):
            total += (r - t) ** 2
            count += 1
            lo = t if lo is None or t < lo else lo
            hi = t if hi is None or t > hi else hi
    if count == 0:
        return 0.0
    rms = math.sqrt(total / count)
    spread = (hi - lo) if (lo is not None and hi is not None) else 0.0
    if spread <= 0.0:
        return 0.0 if rms == 0.0 else float("inf")
    return rms / spread


def max_abs_error(targets: Sequence[Sequence[float]],
                  reconstructions: Sequence[Sequence[float]]) -> float:
    worst = 0.0
    for target, recon in zip(targets, reconstructions):
        for t, r in zip(target, recon):
            worst = max(worst, abs(r - t))
    return worst


def bound_violations(controls: Sequence[float],
                     bounds: Optional[Sequence[Tuple[float, float]]] = None,
                     tolerance: float = 1e-12) -> List[str]:
    """Names of controls outside their bounds, as ``"<index>:<label>"``.

    Both sequences must cover every control. ``zip`` stops at the shorter one,
    so a wrong-length vector used to be checked only as far as it reached: a
    one-entry ``controls`` reported no violations at all, and an over-long one
    silently ignored the tail. A partial check that reports "clean" is worse
    than no check, so a wrong length is an error.
    """
    if bounds is None:
        bounds = [(0.0, 1.0)] * CONTROL_COUNT
    values = _require_vector(controls, CONTROL_COUNT, "controls")
    bound_list = list(bounds)
    if len(bound_list) != CONTROL_COUNT:
        raise ValueError("bounds must have {} entries; got {}".format(
            CONTROL_COUNT, len(bound_list)))
    problems: List[str] = []
    for index, (value, (lo, hi)) in enumerate(zip(values, bound_list)):
        if value < lo - tolerance or value > hi + tolerance:
            problems.append("{}:{}={:.9f} outside [{}, {}]".format(
                index, control_label(index), value, lo, hi))
    return problems


# ------------------------------------------------------------ synthetic data ---

def _orthonormal_basis(rng, rows, cols):
    """Deterministic orthonormal ``rows x cols`` basis via Gram-Schmidt."""
    basis = []
    for j in range(cols):
        vector = [rng.gauss(0.0, 1.0) for _ in range(rows)]
        for previous in basis:
            projection = sum(a * b for a, b in zip(vector, previous))
            vector = [a - projection * b for a, b in zip(vector, previous)]
        norm = math.sqrt(sum(c * c for c in vector))
        if norm <= 1e-12:
            raise RuntimeError("degenerate synthetic basis")
        basis.append([c / norm for c in vector])
    return basis


def rank4_dataset(sample_count=200, rank=DEFAULT_RANK, basis_seed=20261130,
                  sample_seed=None, mean=None, latent_scale=1.0,
                  component_weights=None):
    """Synthetic controls of exactly the requested rank, deterministic.

    Each sample is ``mean + sum_j latent_j * weight_j * basis_j`` with
    ``basis`` orthonormal, so the sample covariance has rank exactly ``rank``
    and a rank-``rank`` PCA reconstructs it up to floating-point error.

    The BASIS and the SAMPLES are seeded separately. That matters: a holdout
    set must share the training set's latent subspace, otherwise the measured
    error is dominated by subspace mismatch and stops measuring what it
    claims to. Pass the same ``basis_seed`` with a different ``sample_seed``
    for a genuine within-subspace holdout.
    """
    if sample_count < rank:
        raise ValueError("need at least {} samples for rank {}".format(rank, rank))
    if sample_seed is None:
        sample_seed = basis_seed + 1
    basis_rng = random.Random(basis_seed)
    sample_rng = random.Random(sample_seed)
    centre = ([0.5] * CONTROL_COUNT if mean is None
              else _require_vector(mean, CONTROL_COUNT, "mean"))
    basis = _orthonormal_basis(basis_rng, CONTROL_COUNT, rank)
    if component_weights is None:
        # Distinct, deterministic per-component weights so the eigenvalues are
        # separated and the component ordering is unambiguous.
        weights = [latent_scale * (1.0 - 0.15 * j) for j in range(rank)]
    else:
        weights = [float(w) for w in component_weights]
        if len(weights) != rank:
            raise ValueError("component_weights must have {} entries".format(rank))
    samples = []
    for _ in range(sample_count):
        latent = [sample_rng.gauss(0.0, 1.0) for _ in range(rank)]
        row = list(centre)
        for j in range(rank):
            factor = latent[j] * weights[j]
            component = basis[j]
            for i in range(CONTROL_COUNT):
                row[i] += factor * component[i]
        samples.append(row)
    return samples


def noisy_holdout(sample_count=120, rank=DEFAULT_RANK, basis_seed=20261130,
                  sample_seed=999001, noise_sigma=0.02, mean=None):
    """Held-out samples: the SAME latent subspace plus fresh deterministic noise.

    Returns ``(clean, noisy)``. Because the basis seed matches the training
    data, the reconstruction error is the noise component perpendicular to the
    fitted subspace -- which is what the holdout metric should measure.
    """
    clean = rank4_dataset(sample_count=sample_count, rank=rank,
                          basis_seed=basis_seed, sample_seed=sample_seed,
                          mean=mean)
    rng = random.Random(sample_seed + 1)
    noisy = [[c + rng.gauss(0.0, noise_sigma) for c in row] for row in clean]
    return clean, noisy


def offsubspace_dataset(sample_count=120, rank=DEFAULT_RANK, basis_seed=20261130,
                        sample_seed=999002, extra_scale=0.25, mean=None):
    """Held-out samples carrying a direction the fitted basis cannot represent.

    This is the honest failure mode of a rank-limited decoder: the extra
    direction lies outside the training subspace, so its energy appears as
    reconstruction error instead of being filtered away as noise.
    """
    rows = rank4_dataset(sample_count=sample_count, rank=rank,
                         basis_seed=basis_seed, sample_seed=sample_seed,
                         mean=mean)
    rng = random.Random(sample_seed + 7)
    # A direction orthogonal to the training subspace by construction: draw an
    # independent vector, then remove its overlap with the training basis.
    training = _orthonormal_basis(random.Random(basis_seed), CONTROL_COUNT, rank)
    extra = [rng.gauss(0.0, 1.0) for _ in range(CONTROL_COUNT)]
    for component in training:
        projection = sum(a * b for a, b in zip(extra, component))
        extra = [a - projection * b for a, b in zip(extra, component)]
    norm = math.sqrt(sum(c * c for c in extra))
    if norm <= 1e-12:
        raise RuntimeError("degenerate off-subspace direction")
    extra = [c / norm for c in extra]
    out = []
    for row in rows:
        factor = rng.gauss(0.0, 1.0) * extra_scale
        out.append([c + factor * e for c, e in zip(row, extra)])
    return out


# ------------------------------------------------------------------ decoder ---

class SynergyDecoder:
    """Deterministic intent -> 20-control decoder with explicit arbitration.

    Args:
        bounds: per-control ``(low, high)``; defaults to ``[0, 1]`` on every
            channel, matching the rig's normalised control range.
        authority: default assistance weight for :meth:`arbitrate`.
    """

    def __init__(self, bounds=None, authority: float = 1.0) -> None:
        if bounds is None:
            bounds = [(0.0, 1.0)] * CONTROL_COUNT
        if len(bounds) != CONTROL_COUNT:
            raise ValueError("bounds must have {} entries".format(CONTROL_COUNT))
        self.bounds: List[Tuple[float, float]] = []
        for low, high in bounds:
            low = float(low)
            high = float(high)
            if not (math.isfinite(low) and math.isfinite(high)):
                raise ValueError("bounds must be finite")
            if low > high:
                raise ValueError("bound low {} exceeds high {}".format(low, high))
            self.bounds.append((low, high))
        if not math.isfinite(authority):
            raise ValueError("authority must be finite")
        self.authority = _require_authority(authority)
        self.basis: Optional[SynergyBasis] = None

    # -- fitting -----------------------------------------------------------

    def fit(self, samples: Iterable[Sequence[float]], rank: Optional[int] = None,
            eigenvalue_tolerance: float = 1e-12) -> SynergyBasis:
        """Fit the synergy basis by deterministic PCA of ``samples``.

        Rank deficiency is handled explicitly rather than by crashing: if the
        data carries fewer directions than requested, the basis simply holds
        fewer components and :attr:`SynergyBasis.rank` reports it.
        """
        rows = [_require_vector(s, CONTROL_COUNT, "sample") for s in samples]
        if not rows:
            raise ValueError("cannot fit a basis from zero samples")

        mean = [sum(row[i] for row in rows) / len(rows) for i in range(CONTROL_COUNT)]
        centred = [[row[i] - mean[i] for i in range(CONTROL_COUNT)] for row in rows]

        divisor = max(1, len(rows) - 1)
        covariance = [[0.0] * CONTROL_COUNT for _ in range(CONTROL_COUNT)]
        for row in centred:
            for i in range(CONTROL_COUNT):
                ri = row[i]
                if ri == 0.0:
                    continue
                for j in range(i, CONTROL_COUNT):
                    covariance[i][j] += ri * row[j]
        for i in range(CONTROL_COUNT):
            for j in range(i, CONTROL_COUNT):
                value = covariance[i][j] / divisor
                covariance[i][j] = value
                covariance[j][i] = value

        eigenvalues, eigenvectors = jacobi_eigen_symmetric(covariance)

        keep = [i for i, value in enumerate(eigenvalues)
                if value > eigenvalue_tolerance]
        if rank is not None:
            if rank < 0:
                raise ValueError("rank must be non-negative")
            if rank > CONTROL_COUNT:
                raise ValueError(
                    "rank {} exceeds the {} controls".format(rank, CONTROL_COUNT))
            keep = keep[:rank]

        total_variance = sum(value for value in eigenvalues if value > 0.0)
        components = [eigenvectors[i] for i in keep]
        kept_values = [eigenvalues[i] for i in keep]
        scales = [math.sqrt(max(0.0, value)) for value in kept_values]
        ratios = [(value / total_variance) if total_variance > 0.0 else 0.0
                  for value in kept_values]

        self.basis = SynergyBasis(
            mean=mean, components=components, eigenvalues=kept_values,
            latent_scale=scales, explained_variance_ratio=ratios,
            sample_count=len(rows),
            # None records "no rank was requested", which is the truth. Storing
            # DEFAULT_RANK here claimed a request the caller never made.
            requested_rank=None if rank is None else int(rank))
        return self.basis

    def _require_basis(self) -> SynergyBasis:
        if self.basis is None:
            raise RuntimeError("fit() must be called before decode()")
        return self.basis

    # -- projection --------------------------------------------------------

    def project(self, controls: Sequence[float]) -> List[float]:
        """Clamp controls into the configured bounds."""
        values = _require_vector(controls, CONTROL_COUNT, "controls")
        return [min(hi, max(lo, v)) for v, (lo, hi) in zip(values, self.bounds)]

    def bound_violations(self, controls: Sequence[float]) -> List[str]:
        return bound_violations(controls, self.bounds)

    # -- arbitration -------------------------------------------------------

    def arbitrate(self, user_only: Sequence[float],
                  assistance_command: Sequence[float],
                  authority: Optional[float] = None) -> List[float]:
        """Combine the user's controls with an assistance command.

        Additive shared control, then projected into bounds::

            final = clamp(user_only + authority * assistance_command)

        With ``authority == 0.0`` the result is ``clamp(user_only)``. Because
        ``assistance_command`` is exactly zero when there is no assistance and
        ``clamp`` is idempotent on in-bounds input, a zero authority returns
        the user's vector **bit-identically**, which is what the H15
        counterfactual requirement demands.
        """
        user = _require_vector(user_only, CONTROL_COUNT, "user_only")
        command = _require_vector(assistance_command, CONTROL_COUNT,
                                  "assistance_command")
        weight = self.authority if authority is None else _require_authority(authority)
        return self.project([u + weight * a for u, a in zip(user, command)])

    def assistance_command(self, assistance_intent: Optional[Sequence[float]]) -> List[float]:
        """Map an assistance intent onto the 20 controls through the basis.

        A latent shorter than the basis is zero-padded, matching
        :meth:`SynergyBasis.decode`. A latent LONGER than the basis is
        rejected: it used to be truncated with ``min(len(latent), rank)``, which
        silently discarded the extra intent and disagreed with ``decode``,
        which has always refused it.
        """
        basis = self._require_basis()
        if assistance_intent is None:
            return [0.0] * CONTROL_COUNT
        latent = [float(v) for v in assistance_intent]
        for value in latent:
            if not math.isfinite(value):
                raise ValueError("assistance intent contains a non-finite value")
        if len(latent) > basis.rank:
            raise ValueError(
                "assistance intent has {} entries but the basis has rank "
                "{}".format(len(latent), basis.rank))
        command = [0.0] * CONTROL_COUNT
        for index in range(len(latent)):
            weight = latent[index] * basis.latent_scale[index]
            if weight == 0.0:
                continue
            component = basis.components[index]
            for i in range(CONTROL_COUNT):
                command[i] += weight * component[i]
        return command

    # -- main entry point --------------------------------------------------

    def decode(self, intent: Sequence[float],
               assistance: Optional[Sequence[float]] = None,
               authority: Optional[float] = None) -> DecodeResult:
        """Decode a low-dimensional intent, optionally with assistance.

        Args:
            intent: latent intent, at most ``basis.rank`` entries.
            assistance: latent assistance intent, same basis. ``None`` or all
                zeros means no assistance, and then ``final_output`` is exactly
                ``user_only``.
            authority: overrides the instance default for this call.

        Returns:
            :class:`DecodeResult` carrying ``user_only``, ``assistance_command``,
            ``final_output`` and ``counterfactual_no_assistance`` as separate
            fields with separate provenance tags.
        """
        basis = self._require_basis()
        weight = self.authority if authority is None else _require_authority(authority)

        intent_values = [float(v) for v in intent]
        for value in intent_values:
            if not math.isfinite(value):
                raise ValueError("intent contains a non-finite value: {!r}".format(value))

        user_only = self.project(basis.decode(intent_values))
        command = self.assistance_command(assistance)
        final = self.arbitrate(user_only, command, weight)
        # The counterfactual runs the SAME arbitration with authority 0, so it
        # is a real counterfactual computation and not a copy of user_only.
        counterfactual = self.arbitrate(user_only, command, 0.0)

        return DecodeResult(
            intent=intent_values,
            user_only=user_only,
            user_only_provenance=PROV_MODEL_PREDICTION,
            assistance_command=command,
            assistance_provenance=PROV_ASSISTANCE_COMMAND,
            final_output=final,
            counterfactual_no_assistance=counterfactual,
            authority=weight,
            bound_violations=self.bound_violations(final),
        )

    # -- evaluation --------------------------------------------------------

    def reconstruction_error(self, samples: Sequence[Sequence[float]]) -> float:
        """Range-normalised RMS reconstruction error over ``samples``."""
        basis = self._require_basis()
        reconstructions = [basis.decode(basis.encode(row)) for row in samples]
        return reconstruction_nrmse(samples, reconstructions)

    def evaluate(self, samples: Sequence[Sequence[float]]) -> Dict[str, float]:
        basis = self._require_basis()
        reconstructions = [self.project(basis.decode(basis.encode(row)))
                           for row in samples]
        return {
            "nrmse": reconstruction_nrmse(samples, reconstructions),
            "max_abs_error": max_abs_error(samples, reconstructions),
            "sample_count": float(len(samples)),
            "rank": float(basis.rank),
        }


# ---------------------------------------------------------------- self-check ---

def _demo():  # pragma: no cover - manual diagnostics only
    decoder = SynergyDecoder()
    samples = rank4_dataset(sample_count=200, rank=4, basis_seed=20261130,
                            sample_seed=20261131)
    basis = decoder.fit(samples, rank=4)
    print("rank={} data_rank={} eigenvalues={}".format(
        basis.rank, basis.data_rank,
        ["{:.6g}".format(v) for v in basis.eigenvalues]))
    print("explained variance ratio:",
          ["{:.6f}".format(v) for v in basis.explained_variance_ratio])
    print("train NRMSE    : {:.3e}".format(decoder.reconstruction_error(samples)))

    _clean, noisy = noisy_holdout(sample_count=120, rank=4,
                                  basis_seed=20261130, sample_seed=999001,
                                  noise_sigma=0.02)
    print("holdout NRMSE  : {:.4f}".format(decoder.reconstruction_error(noisy)))

    off = offsubspace_dataset(sample_count=120, rank=4, basis_seed=20261130,
                              sample_seed=999002, extra_scale=0.25)
    print("off-subspace NRMSE: {:.4f}".format(decoder.reconstruction_error(off)))

    result = decoder.decode([1.0, -0.5, 0.25, 0.0], assistance=[0.0, 0.0, 0.0, 0.0])
    print("assistance zero -> final == user_only:",
          result.final_output == result.user_only)
    result = decoder.decode([1.0, -0.5, 0.25, 0.0], assistance=[0.5, 0.0, 0.0, 0.0])
    print("assist effect (max): {:.4f}".format(
        max(abs(v) for v in result.assist_effect())))
    print("bound violations:", result.bound_violations)


if __name__ == "__main__":
    _demo()
