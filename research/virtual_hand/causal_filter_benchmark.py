#!/usr/bin/env python3
"""Causal jitter/lag/error Pareto benchmark for H07 hand-tracking filters (DS-H07-022).

Accepted history
----------------
``DS-H07-001`` froze the timestamp-aware stability oracle;
``DS-H07-021`` measured the One Euro filter against that oracle on identical
traces and found it does not meet the H07 lag gate at its published defaults.
One happy-path comparison is not enough to choose a filter for engineering
admission, so this task adds the missing width: a scenario *grid*, at least two
meaningful baselines, an explicit acceleration-model candidate, parameter
sensitivity, fault injection and a machine-checked causality proof.

Methods compared
----------------
===============  =============================================================
``RAW``          pass-through baseline; no filtering at all
``ALPHA_BETA``   constant-velocity alpha-beta tracker (meaningful baseline 1)
``ONE_EURO``     the accepted :mod:`one_euro_filter` (meaningful baseline 2)
``ACCEL_MODEL``  constant-acceleration alpha-beta-gamma tracker (candidate)
===============  =============================================================

``RAW`` is a trivial baseline and is never counted as one of the "two
meaningful baselines": those are ``ALPHA_BETA`` and ``ONE_EURO``.

Why a Pareto front and not one score
------------------------------------
Jitter, lag and error trade against each other, and the trade is what an
engineer needs. Reporting a single "best" number would hide the choice, so the
deliverable is the non-dominated set on
``(jitter_reduction maximised, lag minimised, error minimised)``, computed both
per scenario cell and across the parameter sweep. A point that is worse on every
axis is dropped; nothing is averaged away before the front is taken.

Causality is verified, not asserted
-----------------------------------
The failure mode that matters in an engine port is not a filter that peeks
forward on purpose; it is a streaming filter being replaced by a batch or
centred smoother (a very common "optimisation" when moving Python into C#).
:func:`verify_causality` therefore takes a *whole-array runner* and proves
prefix independence: mutate everything after frame ``k`` and every output for
frames ``0..k`` must stay bit-identical, and mutate only frame ``k`` and every
output before ``k`` must stay bit-identical. Two deliberately non-causal
reference runners are included so the check is falsifiable: if the verifier
cannot detect them, it proves nothing. All four real filters must pass, and the
two lookahead runners must fail.

Provenance and the no-relabelling guarantee
-------------------------------------------
Four states stay distinct and are never merged::

    MEASURED   produced from an accepted measurement this frame
    PREDICTED  extrapolated by a motion model with no measurement this frame
    HELD       last estimate frozen; no model ran either
    (absence)  no value yet at all

``valid`` is true only for ``MEASURED``. Two independent checks enforce it: an
internal one (``valid`` implies ``MEASURED``) and a trace-level one (a frame
whose input sample was dropped may never be reported ``MEASURED``). The second
does not trust the filter's own labels.

Determinism
-----------
Fixed seeds, one private :class:`random.Random` per trace, no clock, no network,
no numeric library. Floats are rounded before serialisation and the JSON is
canonical (sorted keys, ASCII, LF), so the same configuration produces
byte-identical output. Traces are cached by an immutable config key, so the
sweep and the grid score exactly the same samples.

Units and scope
---------------
SI throughout: metres, seconds, hertz, radians. Synthetic traces only. Nothing
here is device, patient or clinical evidence, and no occlusion-recovery claim is
made -- a bounded prediction is not recovery.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

if __package__:
    from . import one_euro_filter as oef
    from . import tracking_stability as ts
    from .benchmark_tracking_filters import (
        canonical_json, percentile, window_lags)
else:
    import one_euro_filter as oef
    import tracking_stability as ts
    from benchmark_tracking_filters import (
        canonical_json, percentile, window_lags)

Vec3 = Tuple[float, float, float]
Sample = Optional[Vec3]

__all__ = [
    "SCHEMA", "VERSION", "FLOAT_DIGITS",
    "PROV_MEASURED", "PROV_PREDICTED", "PROV_HELD", "ALL_PROVENANCE",
    "STATUS_FIRST_SAMPLE", "STATUS_MEASURED", "STATUS_PREDICTED", "STATUS_HELD",
    "STATUS_REACQUIRED", "STATUS_REORDERED_TIMESTAMP",
    "STATUS_DUPLICATE_TIMESTAMP", "STATUS_NO_MEASUREMENT", "ALL_STATUSES",
    "GATE_MIN_JITTER_REDUCTION", "GATE_MAX_ADDED_LAG_FRAMES",
    "FilterFrame", "RawFilter", "AlphaBetaFilter", "AlphaBetaGammaFilter",
    "OneEuroAdapter",
    "TraceConfig", "MotionTrace", "make_trace",
    "run_pipeline", "run_filter", "make_streaming_runner",
    "lookahead_average_runner", "centered_average_runner",
    "pareto_front", "verify_causality",
    "CausalFilterBenchmark", "DEFAULT_FILTERS", "build_summary",
]

SCHEMA = "neuralife.h07.causal-filter-pareto/1"
VERSION = "DS-H07-022-1.0.0"
FLOAT_DIGITS = 12

# ------------------------------------------------------------- provenance ---

PROV_MEASURED = "MEASURED"
PROV_PREDICTED = "PREDICTED"
PROV_HELD = "HELD"
ALL_PROVENANCE = (PROV_MEASURED, PROV_PREDICTED, PROV_HELD)

STATUS_FIRST_SAMPLE = "FIRST_SAMPLE"
STATUS_MEASURED = "MEASURED"
STATUS_PREDICTED = "PREDICTED"
STATUS_HELD = "HELD"
STATUS_REACQUIRED = "REACQUIRED"
STATUS_REORDERED_TIMESTAMP = "REORDERED_TIMESTAMP"
STATUS_DUPLICATE_TIMESTAMP = "DUPLICATE_TIMESTAMP"
STATUS_UNRELIABLE_STEP = "UNRELIABLE_STEP"
STATUS_NO_MEASUREMENT = "NO_MEASUREMENT"
ALL_STATUSES = (STATUS_FIRST_SAMPLE, STATUS_MEASURED, STATUS_PREDICTED,
                STATUS_HELD, STATUS_REACQUIRED, STATUS_REORDERED_TIMESTAMP,
                STATUS_DUPLICATE_TIMESTAMP, STATUS_UNRELIABLE_STEP,
                STATUS_NO_MEASUREMENT)

#: The frozen DS-H07-021 acceptance gate, restated so the recommendation rule
#: here cannot silently drift from the accepted one.
GATE_MIN_JITTER_REDUCTION = 0.30
GATE_MAX_ADDED_LAG_FRAMES = 2

#: Output magnitude above which a tracker is treated as numerically divergent
#: rather than merely inaccurate. Hand-scale traces live inside a few tens of
#: centimetres of the origin, so 1 m is a generous admission bound: a track that
#: leaves it is not tracking, and must never enter a Pareto front.
STABILITY_BOUND_M = 1.0


def _round(value, digits=FLOAT_DIGITS):
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("non-finite value cannot be serialised: {!r}".format(value))
    rounded = round(x, digits)
    return 0.0 if rounded == 0.0 else rounded


def _finite(value, name):
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("{} must be finite; got {!r}".format(name, value))
    return x


def _vec3(value, name="sample"):
    if value is None:
        return None
    try:
        components = tuple(float(c) for c in value)
    except TypeError:
        raise ValueError("{} must be a 3-vector; got {!r}".format(name, value))
    if len(components) != 3:
        raise ValueError("{} must have 3 components; got {!r}".format(name, value))
    for component in components:
        if not math.isfinite(component):
            raise ValueError("{} has a non-finite component: {!r}".format(name, value))
    return components


# ------------------------------------------------------------------ frames ---

@dataclass(frozen=True)
class FilterFrame:
    """One filter output frame.

    ``valid`` is true only when the value came from an accepted measurement on
    this frame. ``provenance`` says where the value came from and is never
    rewritten: a held or extrapolated value cannot become ``MEASURED``.
    """

    timestamp_s: float
    value: Optional[Vec3]
    valid: bool
    provenance: str
    status: str

    @property
    def measured(self) -> bool:
        return self.valid


def _frame(timestamp_s, value, valid, provenance, status):
    if valid and provenance != PROV_MEASURED:
        raise ValueError("a valid frame must be MEASURED; got {!r}".format(provenance))
    if not valid and provenance == PROV_MEASURED:
        raise ValueError("a MEASURED frame must be valid")
    if provenance not in ALL_PROVENANCE:
        raise ValueError("unknown provenance {!r}".format(provenance))
    if status not in ALL_STATUSES:
        raise ValueError("unknown status {!r}".format(status))
    return FilterFrame(timestamp_s=float(timestamp_s), value=value, valid=bool(valid),
                       provenance=provenance, status=status)


# ----------------------------------------------------------------- filters ---

class RawFilter:
    """Pass-through baseline: the input sample, or a held copy of the last one.

    The pass-through exists so the grid has a reference for what "no filtering"
    costs. During a dropout it *holds* rather than extrapolating, and it labels
    that frame ``HELD`` with ``valid=False``.
    """

    name = "RAW"

    def reset(self):
        self._last: Optional[Vec3] = None
        self._last_t: Optional[float] = None
        self._have = False

    def __init__(self):
        self.reset()

    def process(self, timestamp_s, sample) -> FilterFrame:
        timestamp_s = _finite(timestamp_s, "timestamp_s")
        z = _vec3(sample)
        if z is not None:
            if self._last_t is not None and timestamp_s < self._last_t:
                return _frame(timestamp_s, self._last, False,
                              PROV_HELD, STATUS_REORDERED_TIMESTAMP)
            if self._last_t is not None and timestamp_s == self._last_t:
                return _frame(timestamp_s, self._last, False,
                              PROV_HELD, STATUS_DUPLICATE_TIMESTAMP)
            self._last = z
            self._have = True
            self._last_t = timestamp_s
            return _frame(timestamp_s, z, True, PROV_MEASURED, STATUS_MEASURED)
        if not self._have:
            return _frame(timestamp_s, None, False, PROV_HELD, STATUS_NO_MEASUREMENT)
        if self._last_t is not None and timestamp_s < self._last_t:
            return _frame(timestamp_s, self._last, False,
                          PROV_HELD, STATUS_REORDERED_TIMESTAMP)
        self._last_t = timestamp_s
        return _frame(timestamp_s, self._last, False, PROV_HELD, STATUS_NO_MEASUREMENT)


class _PredictiveTracker:
    """Shared alpha-beta(-gamma) machinery: strict causality, explicit ageing.

    Subclasses supply the prediction and correction step; this class owns the
    clock handling that all of them must agree on:

    * a non-increasing timestamp is refused (reordered / duplicate), never
      silently absorbed, and never produces a new estimate;
    * a *positive but implausibly small* time step is refused too. A 1 us step
      between two 60 Hz frames is not motion information: the correction gains
      go as ``1/dt`` and ``1/dt^2``, so such a step multiplies a normal noise
      residual into an unbounded state jump. This was measured, not imagined --
      the acceleration model diverged to 1e30 m on a timestamp-noise grid cell
      before the guard existed. The gain denominators are additionally clamped
      to ``min_dt_s`` as defence in depth, so no single frame can inject an
      unbounded correction even if a step just above the floor arrives;
    * a step longer than ``max_gap_s`` is a discontinuity: the state is
      re-seeded from the measurement and the frame is ``REACQUIRED``;
    * with no measurement, the state is extrapolated only while the age is
      inside ``max_prediction_s`` (``PREDICTED``); past it the estimate is
      frozen (``HELD``) and never grows an invented position.
    """

    name = "TRACKER"

    def __init__(self, max_prediction_s=0.1, max_gap_s=0.5,
                 predict_on_loss=True, min_dt_s=0.002):
        self.max_prediction_s = _finite(max_prediction_s, "max_prediction_s")
        self.max_gap_s = _finite(max_gap_s, "max_gap_s")
        self.min_dt_s = _finite(min_dt_s, "min_dt_s")
        if self.max_prediction_s < 0.0:
            raise ValueError("max_prediction_s must be >= 0")
        if self.max_gap_s <= 0.0:
            raise ValueError("max_gap_s must be positive")
        if self.min_dt_s <= 0.0:
            raise ValueError("min_dt_s must be positive")
        if self.min_dt_s > self.max_gap_s:
            raise ValueError("min_dt_s must not exceed max_gap_s")
        if not isinstance(predict_on_loss, bool):
            raise TypeError("predict_on_loss must be bool")
        self.predict_on_loss = predict_on_loss
        self.reset()

    def reset(self):
        self._p = None
        self._v = None
        self._a = None
        self._last_t = None
        self._last_measurement_s = None
        self._miss = 0

    # -- subclass hooks ----------------------------------------------------

    def _advance(self, dt):
        """Return the predicted (p, v, a) after ``dt`` seconds."""
        raise NotImplementedError

    def _correct(self, predicted, residual, dt):
        raise NotImplementedError

    def _seed_state(self, z):
        raise NotImplementedError

    # -- shared driver -----------------------------------------------------

    @property
    def initialized(self):
        return self._p is not None

    def process(self, timestamp_s, sample) -> FilterFrame:
        timestamp_s = _finite(timestamp_s, "timestamp_s")
        z = _vec3(sample)

        if self._last_t is not None and timestamp_s < self._last_t:
            return _frame(timestamp_s, self._p, False, PROV_HELD,
                          STATUS_REORDERED_TIMESTAMP)
        if self._last_t is not None and timestamp_s == self._last_t:
            return _frame(timestamp_s, self._p, False, PROV_HELD,
                          STATUS_DUPLICATE_TIMESTAMP)

        # ---- no measurement: predict inside the window, then freeze ------
        if z is None:
            if not self.initialized:
                self._last_t = timestamp_s
                return _frame(timestamp_s, None, False, PROV_HELD,
                              STATUS_NO_MEASUREMENT)
            dt = timestamp_s - self._last_t
            self._last_t = timestamp_s
            self._miss += 1
            age = timestamp_s - self._last_measurement_s
            if self.predict_on_loss and 0.0 < age <= self.max_prediction_s:
                self._p, self._v, self._a = self._advance(min(dt, self.max_prediction_s))
                return _frame(timestamp_s, self._p, False, PROV_PREDICTED,
                              STATUS_PREDICTED)
            return _frame(timestamp_s, self._p, False, PROV_HELD,
                          STATUS_HELD if age > self.max_prediction_s
                          else STATUS_NO_MEASUREMENT)

        # ---- a measurement arrived ---------------------------------------
        if not self.initialized:
            self._seed_state(z)
            self._last_t = timestamp_s
            self._last_measurement_s = timestamp_s
            self._miss = 0
            return _frame(timestamp_s, self._p, True, PROV_MEASURED,
                          STATUS_FIRST_SAMPLE)

        dt = timestamp_s - self._last_t
        was_missing = self._miss > 0
        self._last_t = timestamp_s
        self._miss += 1

        # A step below the declared floor carries no usable motion information
        # and would amplify the residual without bound through the 1/dt and
        # 1/dt^2 gains. Refuse it: no new estimate, the measurement is not
        # accepted, and the sample is not relabelled in any way.
        if dt < self.min_dt_s:
            return _frame(timestamp_s, self._p, False, PROV_HELD,
                          STATUS_UNRELIABLE_STEP)

        jump = dt > self.max_gap_s
        self._last_measurement_s = timestamp_s
        self._miss = 0

        if jump:
            self._seed_state(z)
            return _frame(timestamp_s, self._p, True, PROV_MEASURED,
                          STATUS_REACQUIRED)

        predicted = self._advance(dt)
        residual = tuple(a - b for a, b in zip(z, predicted[0]))
        self._p, self._v, self._a = self._correct(predicted, residual, dt)
        return _frame(timestamp_s, self._p, True, PROV_MEASURED,
                      STATUS_REACQUIRED if was_missing else STATUS_MEASURED)


class AlphaBetaFilter(_PredictiveTracker):
    """Constant-velocity alpha-beta tracker (meaningful baseline 1).

    ``p_pred = p + v*dt``; ``p = p_pred + alpha*r``; ``v = v + (beta/dt)*r``.
    On a constant-velocity truth seeded with the exact state the residual is
    exactly zero, so the tracker stays exact: that invariant is asserted by
    test rather than assumed.
    """

    name = "ALPHA_BETA"

    def __init__(self, alpha=0.35, beta=0.08, **kwargs):
        self.alpha = _finite(alpha, "alpha")
        self.beta = _finite(beta, "beta")
        if not 0.0 < self.alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]; got {!r}".format(alpha))
        if not 0.0 <= self.beta <= 2.0 - self.alpha:
            raise ValueError(
                "beta must be in [0, 2 - alpha] for stability; got {!r}".format(beta))
        super().__init__(**kwargs)

    def _advance(self, dt):
        return (tuple(p + v * dt for p, v in zip(self._p, self._v)),
                self._v, None)

    def _correct(self, predicted, residual, dt):
        p_pred, v_pred, _ = predicted
        gain_dt = max(dt, self.min_dt_s)
        p = tuple(a + self.alpha * r for a, r in zip(p_pred, residual))
        if dt > 0.0:
            v = tuple(a + (self.beta / gain_dt) * r for a, r in zip(v_pred, residual))
        else:
            v = v_pred
        return p, v, None

    def _seed_state(self, z):
        self._p = z
        self._v = (0.0, 0.0, 0.0)
        self._a = None


class AlphaBetaGammaFilter(_PredictiveTracker):
    """Constant-acceleration alpha-beta-gamma tracker (the candidate method).

    ``p_pred = p + v*dt + a*dt^2/2``; ``v_pred = v + a*dt``;
    ``p = p_pred + alpha*r``; ``v = v_pred + (beta/dt)*r``;
    ``a = a + (2*gamma/dt^2)*r``.

    The ablation ``gamma = 0`` reduces this exactly to
    :class:`AlphaBetaFilter`, which is how the acceleration term's value is
    measured rather than asserted. On a constant-acceleration truth seeded with
    the exact (p, v, a) the residual is exactly zero and the tracker is exact.

    Numerical-stability admission bound
    -----------------------------------
    The acceleration correction divides by ``dt^2``, so the gain triple is not
    free. A gain scan over the timestamp-noise grid (120 Hz, 3 ms timestamp
    sigma, 4 mm sample noise) puts the measured divergence boundary near
    ``gamma = alpha*beta/2``: at ``alpha=0.5, beta=0.1`` the tracker was finite
    at ``gamma=0.01`` (max |x| = 0.08 m) and diverged to 8e3 at ``gamma=0.01``
    with ``alpha=0.2, beta=0.1``, and to 1e30 at ``alpha=0.5, beta=0.2,
    gamma=0.05``. Construction therefore refuses ``gamma > alpha*beta/4``,
    keeping a 2x margin below the measured boundary. That is a conservative
    admission rule, and it is *measured*, not asserted: the refusal is exercised
    by test and the surviving points are screened again on the traces.
    """

    name = "ACCEL_MODEL"

    #: Conservative numerical-stability admission bound, as a fraction of
    #: ``alpha * beta``. See the class docstring for the measured boundary.
    GAMMA_STABILITY_FRACTION = 0.25

    def __init__(self, alpha=0.5, beta=0.2, gamma=0.01, **kwargs):
        self.alpha = _finite(alpha, "alpha")
        self.beta = _finite(beta, "beta")
        self.gamma = _finite(gamma, "gamma")
        if not 0.0 < self.alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]; got {!r}".format(alpha))
        if not 0.0 <= self.beta:
            raise ValueError("beta must be non-negative")
        if not 0.0 <= self.gamma:
            raise ValueError("gamma must be non-negative")
        if self.beta > 2.0 - self.alpha:
            raise ValueError(
                "beta must be in [0, 2 - alpha] for stability; got {!r}".format(beta))
        bound = self.GAMMA_STABILITY_FRACTION * self.alpha * self.beta
        if self.gamma > bound:
            raise ValueError(
                "gamma={!r} exceeds the numerical-stability admission bound "
                "alpha*beta/4={!r} for alpha={!r}, beta={!r}; the acceleration "
                "gain divides by dt^2 and diverges past this bound".format(
                    gamma, bound, alpha, beta))
        super().__init__(**kwargs)

    def _advance(self, dt):
        half = 0.5 * dt * dt
        p = tuple(a + v * dt + acc * half
                  for a, v, acc in zip(self._p, self._v, self._a))
        v = tuple(v + acc * dt for v, acc in zip(self._v, self._a))
        return p, v, self._a

    def _correct(self, predicted, residual, dt):
        p_pred, v_pred, a_pred = predicted
        gain_dt = max(dt, self.min_dt_s)
        gain_dt2 = max(dt * dt, self.min_dt_s * self.min_dt_s)
        p = tuple(a + self.alpha * r for a, r in zip(p_pred, residual))
        v = tuple(a + (self.beta / gain_dt) * r for a, r in zip(v_pred, residual))
        a = tuple(acc + (2.0 * self.gamma / gain_dt2) * r
                  for acc, r in zip(a_pred, residual))
        return p, v, a

    def _seed_state(self, z):
        self._p = z
        self._v = (0.0, 0.0, 0.0)
        self._a = (0.0, 0.0, 0.0)


class OneEuroAdapter:
    """Adapter over the accepted :mod:`one_euro_filter` (meaningful baseline 2).

    The accepted module is imported unmodified. It has no motion model, so a
    frame without a measurement is reported ``HELD`` -- never ``MEASURED`` and
    never ``PREDICTED``, because nothing was extrapolated.
    """

    name = "ONE_EURO"

    def __init__(self, min_cutoff=oef.DEFAULT_MIN_CUTOFF,
                 beta=oef.DEFAULT_BETA, d_cutoff=oef.DEFAULT_D_CUTOFF,
                 max_hold_s=0.1):
        self._filter = oef.OneEuroFilter(min_cutoff=min_cutoff, beta=beta,
                                         d_cutoff=d_cutoff, max_hold_s=max_hold_s)

    def reset(self):
        self._filter.reset()

    def process(self, timestamp_s, sample) -> FilterFrame:
        timestamp_s = _finite(timestamp_s, "timestamp_s")
        z = _vec3(sample)
        out = self._filter.filter(timestamp_s, z)
        value = out.value
        if value is not None:
            value = tuple(float(c) for c in value)
        if out.valid:
            return _frame(timestamp_s, value, True, PROV_MEASURED, STATUS_MEASURED
                          if out.status == oef.STATUS_ACCEPTED else STATUS_FIRST_SAMPLE
                          if out.status == oef.STATUS_FIRST_SAMPLE else STATUS_REACQUIRED)
        status = {
            oef.STATUS_REORDERED_TIMESTAMP: STATUS_REORDERED_TIMESTAMP,
            oef.STATUS_DUPLICATE_TIMESTAMP: STATUS_DUPLICATE_TIMESTAMP,
            oef.STATUS_HOLD_EXPIRED: STATUS_HELD,
            oef.STATUS_NO_MEASUREMENT: STATUS_NO_MEASUREMENT,
        }.get(out.status, STATUS_NO_MEASUREMENT)
        return _frame(timestamp_s, value, False, PROV_HELD, status)


DEFAULT_FILTERS = (
    ("RAW", RawFilter),
    ("ALPHA_BETA", AlphaBetaFilter),
    ("ONE_EURO", OneEuroAdapter),
    ("ACCEL_MODEL", AlphaBetaGammaFilter),
)
#: The two baselines that carry information, as opposed to the trivial RAW.
MEANINGFUL_BASELINES = ("ALPHA_BETA", "ONE_EURO")
CANDIDATE_METHOD = "ACCEL_MODEL"


# ------------------------------------------------------------------ traces ---

@dataclass(frozen=True)
class TraceConfig:
    """Immutable trace recipe; the cache key and the reproducibility unit."""

    frequency_hz: float = 1.5
    rate_hz: int = 60
    frames: int = 180
    seed: int = 1
    noise_sigma_m: float = 0.004
    timestamp_sigma_s: float = 0.0
    dropout_probability: float = 0.0
    dropout_burst: int = 0
    impulse_frame: int = -1
    impulse_m: float = 0.0
    clock_reset_frame: int = -1
    clock_reset_s: float = 0.0
    duplicate_frames: int = 0

    def __post_init__(self):
        if not math.isfinite(self.frequency_hz) or self.frequency_hz < 0.0:
            raise ValueError("frequency_hz must be finite and non-negative")
        if self.rate_hz <= 0:
            raise ValueError("rate_hz must be positive")
        if self.frames < 4:
            raise ValueError("frames must be >= 4")
        if self.noise_sigma_m < 0.0 or self.timestamp_sigma_s < 0.0:
            raise ValueError("noise sigmas must be non-negative")
        if not 0.0 <= self.dropout_probability <= 1.0:
            raise ValueError("dropout_probability must be in [0, 1]")
        if self.dropout_burst < 0:
            raise ValueError("dropout_burst must be non-negative")
        if self.duplicate_frames < 0:
            raise ValueError("duplicate_frames must be non-negative")


@dataclass
class MotionTrace:
    """A deterministic synthetic trace plus the flags describing its faults."""

    config: TraceConfig
    truth: List[Vec3]
    samples: List[Sample]
    timestamps: List[float]
    flags: Dict[str, int] = field(default_factory=dict)

    @property
    def frames(self):
        return len(self.timestamps)


_TRACE_CACHE: Dict[TraceConfig, MotionTrace] = {}


def truth_at(config: TraceConfig) -> List[Vec3]:
    """The noiseless hand-scale sinusoid used as ground truth.

    Amplitude 0.06 m at 0.5-3.0 Hz gives peak speeds of roughly 0.19-1.13 m/s,
    which is hand scale. That matters for the lag metric: if per-frame
    displacement were far below the sample noise, the alignment lag would be
    unidentifiable.
    """
    amplitude = 0.06
    out = []
    for i in range(config.frames):
        t = i / float(config.rate_hz)
        w = 2.0 * math.pi * config.frequency_hz
        out.append((
            amplitude * math.sin(w * t),
            amplitude * math.cos(w * t),
            amplitude * 0.4 * math.sin(0.5 * w * t),
        ))
    return out


def make_trace(config: TraceConfig) -> MotionTrace:
    """Build (and cache) one deterministic trace.

    All randomness comes from one private :class:`random.Random` seeded from the
    config, drawn in a fixed order, so the same config always yields identical
    samples and timestamps. Timestamps are deliberately **not** sorted: the
    timestamp-noise fault must reach the filter as a reordered or duplicate
    frame, which is exactly what a real device clock does.
    """
    if not isinstance(config, TraceConfig):
        raise TypeError("config must be a TraceConfig")
    cached = _TRACE_CACHE.get(config)
    if cached is not None:
        return cached

    rng = random.Random(config.seed * 1000003 + config.rate_hz)
    truth = truth_at(config)

    # 1) measurement noise, one draw per component per frame, fixed order
    noisy: List[Sample] = [
        tuple(c + rng.gauss(0.0, config.noise_sigma_m) for c in sample)
        for sample in truth
    ]

    # 2) timestamp noise
    timestamps = []
    for i in range(config.frames):
        base = i / float(config.rate_hz)
        offset = (rng.gauss(0.0, config.timestamp_sigma_s)
                  if config.timestamp_sigma_s > 0.0 else 0.0)
        timestamps.append(base + offset)

    # 3) dropout decisions
    dropped = 0
    if config.dropout_probability > 0.0:
        for i in range(config.frames):
            if rng.random() < config.dropout_probability:
                noisy[i] = None
                dropped += 1

    # 4) burst dropout
    burst_start = config.frames // 2
    if config.dropout_burst > 0:
        for i in range(burst_start, min(burst_start + config.dropout_burst,
                                        config.frames)):
            if noisy[i] is not None:
                dropped += 1
            noisy[i] = None

    # 5) motion impulse (a one-frame spike, the classic tracker poison)
    if config.impulse_frame >= 0 and config.impulse_m != 0.0:
        index = min(config.impulse_frame, config.frames - 1)
        if noisy[index] is not None:
            noisy[index] = (noisy[index][0] + config.impulse_m,
                            noisy[index][1], noisy[index][2])

    # 6) duplicate timestamps: repeat the previous instant
    duplicates = 0
    for d in range(config.duplicate_frames):
        index = config.frames // 3 + d
        if 0 < index < config.frames:
            timestamps[index] = timestamps[index - 1]
            duplicates += 1

    # 7) clock reset: a backwards jump, not a forward discontinuity
    if config.clock_reset_frame >= 0 and config.clock_reset_s != 0.0:
        for i in range(config.clock_reset_frame, config.frames):
            timestamps[i] -= config.clock_reset_s

    non_monotonic = 0
    for i in range(1, config.frames):
        if timestamps[i] <= timestamps[i - 1]:
            non_monotonic += 1

    trace = MotionTrace(
        config=config,
        truth=truth,
        samples=noisy,
        timestamps=timestamps,
        flags={
            "frames": config.frames,
            "dropped_frames": dropped,
            "duplicate_timestamps": duplicates,
            "non_monotonic_timestamps": non_monotonic,
        },
    )
    _TRACE_CACHE[config] = trace
    return trace


# ----------------------------------------------------------------- runners ---

Runner = Callable[[Sequence[float], Sequence[Sample]], List[FilterFrame]]


def run_pipeline(factory, timestamps, samples) -> List[FilterFrame]:
    """Run one streaming filter over explicit timestamps and samples."""
    if len(timestamps) != len(samples):
        raise ValueError("timestamps and samples must have the same length")
    instance = factory()
    return [instance.process(t, z) for t, z in zip(timestamps, samples)]


def run_filter(factory, trace: MotionTrace) -> List[FilterFrame]:
    """Run one streaming filter over a trace."""
    if not isinstance(trace, MotionTrace):
        raise TypeError("trace must be a MotionTrace")
    return run_pipeline(factory, trace.timestamps, trace.samples)


def make_streaming_runner(factory) -> Runner:
    """Adapt a streaming filter factory to the whole-array runner interface."""

    def runner(timestamps, samples):
        return run_pipeline(factory, timestamps, samples)

    return runner


def lookahead_average_runner(timestamps, samples) -> List[FilterFrame]:
    """NON-CAUSAL negative control: averages the *next* sample into this frame.

    This is the realistic failure mode, not a strawman. Vectorised smoothing in
    NumPy, or a "one pass over the array" C# port, frequently ends up centred or
    forward-looking. The causality verifier must detect this runner; if it does
    not, the verifier has no power and its verdict on the real filters is
    worthless.
    """
    n = len(samples)
    out = []
    for i in range(n):
        a = samples[i]
        b = samples[i + 1] if i + 1 < n else samples[i]
        if a is None or b is None:
            out.append(_frame(timestamps[i], None, False, PROV_HELD,
                              STATUS_NO_MEASUREMENT))
            continue
        value = tuple(0.5 * (x + y) for x, y in zip(a, b))
        out.append(_frame(timestamps[i], value, True, PROV_MEASURED,
                          STATUS_MEASURED))
    return out


def centered_average_runner(timestamps, samples) -> List[FilterFrame]:
    """NON-CAUSAL negative control: symmetric three-point average."""
    n = len(samples)
    out = []
    for i in range(n):
        window = [samples[j] for j in (i - 1, i, i + 1) if 0 <= j < n
                  and samples[j] is not None]
        if not window:
            out.append(_frame(timestamps[i], None, False, PROV_HELD,
                              STATUS_NO_MEASUREMENT))
            continue
        value = tuple(sum(s[k] for s in window) / len(window) for k in range(3))
        out.append(_frame(timestamps[i], value, True, PROV_MEASURED,
                          STATUS_MEASURED))
    return out


NON_CAUSAL_REFERENCE_RUNNERS = (
    ("lookahead_average", lookahead_average_runner),
    ("centered_average", centered_average_runner),
)


# ------------------------------------------------------------ pareto front ---

def pareto_front(records: Sequence[Dict], objectives: Sequence[Tuple[str, str]]):
    """Indices of the non-dominated records, ascending.

    Args:
        records: mappings carrying the objective keys.
        objectives: ``(key, sense)`` pairs with sense ``"+"`` to maximise or
            ``"-"`` to minimise.

    A record ``a`` dominates ``b`` when ``a`` is no worse on every objective and
    strictly better on at least one. Records that tie on every objective
    dominate nothing, so both survive: dropping one would silently discard a
    distinct implementation with identical measured behaviour.
    """
    if not records:
        raise ValueError("no records to rank")
    parsed = []
    for key, sense in objectives:
        if sense not in ("+", "-"):
            raise ValueError("objective sense must be '+' or '-'; got {!r}".format(sense))
        parsed.append((key, sense))
    if not parsed:
        raise ValueError("at least one objective is required")
    for record in records:
        for key, _sense in parsed:
            if key not in record:
                raise ValueError("record is missing objective {!r}".format(key))
            if not math.isfinite(float(record[key])):
                raise ValueError("objective {!r} is not finite".format(key))

    def no_worse(a, b):
        for key, sense in parsed:
            av, bv = float(a[key]), float(b[key])
            if sense == "+" and av < bv:
                return False
            if sense == "-" and av > bv:
                return False
        return True

    def strictly_better(a, b):
        for key, sense in parsed:
            av, bv = float(a[key]), float(b[key])
            if sense == "+" and av > bv:
                return True
            if sense == "-" and av < bv:
                return True
        return False

    front = []
    for i, record in enumerate(records):
        if not any(j != i and no_worse(other, record) and strictly_better(other, record)
                   for j, other in enumerate(records)):
            front.append(i)
    return front


# -------------------------------------------------------- causality verifier ---

def _frame_mismatch(a: FilterFrame, b: FilterFrame):
    """(value_mismatch, label_mismatch) between two frames. Exact, not fuzzy.

    Causality must be bit-exact: identical inputs to a deterministic causal
    computation have to give identical floats, so no tolerance is applied.
    """
    value_mismatch = False
    if (a.value is None) != (b.value is None):
        value_mismatch = True
    elif a.value is not None and a.value != b.value:
        value_mismatch = True
    label_mismatch = (a.valid != b.valid or a.provenance != b.provenance
                      or a.status != b.status)
    return value_mismatch, label_mismatch


def verify_causality(runner: Runner, trace: MotionTrace,
                     prefix_cuts: Optional[Sequence[int]] = None,
                     probe_indices: Optional[Sequence[int]] = None,
                     sentinel: Vec3 = (123.456, -987.654, 555.555),
                     timestamp_shift_s: float = 1000.0) -> Dict:
    """Prove (or refute) that ``runner`` never uses a future sample.

    Two independent mutations, both against a baseline run on the unmodified
    trace:

    ``prefix``
        Everything after frame ``k`` is replaced by a sentinel sample and its
        timestamp is shifted forward. Frames ``0..k`` see byte-identical input,
        so a causal runner must reproduce their outputs exactly (inclusive of
        frame ``k``).
    ``single``
        Only frame ``k`` is mutated. Every output before ``k`` must be
        unchanged. This catches a runner that reads one frame ahead while
        emitting the current one, which the prefix test alone can miss when the
        cut happens to be outside that one-frame window.

    Args:
        runner: ``(timestamps, samples) -> list[FilterFrame]``.
        trace: the trace to probe.
        prefix_cuts: cut indices; defaults to six spread over the trace.
        probe_indices: single-frame probe indices; defaults to eight.
        sentinel: the substituting sample, far outside hand scale.
        timestamp_shift_s: forward shift applied to the mutated tail.

    Returns:
        A machine-readable report. ``causal`` is true only when every checked
        prefix and probe matched exactly.
    """
    if not isinstance(trace, MotionTrace):
        raise TypeError("trace must be a MotionTrace")
    sentinel = _vec3(sentinel, "sentinel")
    n = trace.frames
    baseline = runner(trace.timestamps, trace.samples)
    if len(baseline) != n:
        raise ValueError("runner returned {} frames for {} inputs".format(
            len(baseline), n))
    if prefix_cuts is None:
        prefix_cuts = [int(round((i + 1) * (n - 1) / 7.0)) for i in range(6)]
    if probe_indices is None:
        probe_indices = [int(round((i + 1) * (n - 1) / 9.0)) for i in range(8)]
    prefix_cuts = sorted({int(k) for k in prefix_cuts if 0 <= int(k) < n})
    probe_indices = sorted({int(k) for k in probe_indices if 0 <= int(k) < n})

    violations = []
    checked_prefix_frames = 0
    checked_probe_frames = 0

    for cut in prefix_cuts:
        mutated_t = list(trace.timestamps[:cut + 1]) + [
            t + timestamp_shift_s for t in trace.timestamps[cut + 1:]]
        mutated_z = list(trace.samples[:cut + 1]) + [sentinel] * (n - cut - 1)
        outputs = runner(mutated_t, mutated_z)
        if len(outputs) != n:
            raise ValueError("runner returned {} frames".format(len(outputs)))
        for i in range(0, cut + 1):
            checked_prefix_frames += 1
            value_bad, label_bad = _frame_mismatch(baseline[i], outputs[i])
            if value_bad or label_bad:
                violations.append({
                    "kind": "prefix_future_mutation",
                    "mutated_from_frame": cut,
                    "affected_frame": i,
                    "value_mismatch": value_bad,
                    "label_mismatch": label_bad,
                    "baseline_status": baseline[i].status,
                    "mutated_status": outputs[i].status,
                })

    for probe in probe_indices:
        mutated_t = list(trace.timestamps)
        mutated_z = list(trace.samples)
        mutated_t[probe] = mutated_t[probe] + timestamp_shift_s
        mutated_z[probe] = sentinel
        outputs = runner(mutated_t, mutated_z)
        for i in range(0, probe):
            checked_probe_frames += 1
            value_bad, label_bad = _frame_mismatch(baseline[i], outputs[i])
            if value_bad or label_bad:
                violations.append({
                    "kind": "single_future_frame_mutation",
                    "mutated_frame": probe,
                    "affected_frame": i,
                    "value_mismatch": value_bad,
                    "label_mismatch": label_bad,
                })

    return {
        "causal": not violations,
        "prefix_cuts": prefix_cuts,
        "probe_indices": probe_indices,
        "checked_prefix_frames": checked_prefix_frames,
        "checked_probe_frames": checked_probe_frames,
        "violation_count": len(violations),
        "first_violation": violations[0] if violations else None,
        "violations": violations[:5],
        "method": ("prefix mutation (tail replaced by a sentinel sample plus a "
                   "1000 s forward timestamp shift) and single-frame mutation; "
                   "exact float comparison, no tolerance"),
        "limitation": ("this proves prefix independence on the mutated traces it "
                       "is given, not causality for every possible input"),
    }


# --------------------------------------------------------------- benchmark ---

def _filled_series(frames: Sequence[FilterFrame]):
    """Displayed-value series plus the frame index it starts at.

    The downstream consumer displays the last value it was given, so a frame
    with no emitted value displays the previous one. That hold policy is applied
    identically to every method, which is what makes the error comparison fair.
    A ``None`` frame is counted as held but is *not* relabelled as measured: the
    metric layer only fills the number, it never touches provenance.
    """
    values = []
    start = None
    held = 0
    last = None
    for i, frame in enumerate(frames):
        if frame.value is not None:
            last = frame.value
            if start is None:
                start = i
        else:
            held += 1
        values.append(last)
    if start is None:
        return [], None, held
    return values[start:], start, held


class CausalFilterBenchmark:
    """Scenario-grid Pareto benchmark with verified causality.

    Args:
        filters: ``(name, factory)`` pairs. Defaults to the four methods above.
        profile: ``"full"`` for the committed result, ``"quick"`` for tests.
    """

    def __init__(self, filters=DEFAULT_FILTERS, profile="full",
                 frequencies_hz=(0.5, 1.5, 3.0), rates_hz=(60, 90, 120),
                 timestamp_sigmas_s=(0.0, 0.003), dropout_probabilities=(0.0, 0.05),
                 seeds=(1, 42), noise_sigma_m=0.004,
                 window_s=0.75, hop_fraction=0.5, max_lag_frames=20):
        if profile not in ("full", "quick"):
            raise ValueError("profile must be 'full' or 'quick'")
        if profile == "quick":
            frequencies_hz, rates_hz = (0.5, 3.0), (60,)
            timestamp_sigmas_s, dropout_probabilities = (0.0,), (0.0, 0.05)
            seeds = (1,)
        self.filters = tuple(filters)
        names = [name for name, _factory in self.filters]
        if len(set(names)) != len(names):
            raise ValueError("filter names must be unique")
        self.profile = profile
        self.frequencies_hz = tuple(float(f) for f in frequencies_hz)
        self.rates_hz = tuple(int(r) for r in rates_hz)
        self.timestamp_sigmas_s = tuple(float(s) for s in timestamp_sigmas_s)
        self.dropout_probabilities = tuple(float(p) for p in dropout_probabilities)
        self.seeds = tuple(int(s) for s in seeds)
        self.noise_sigma_m = float(noise_sigma_m)
        self.duration_s = 3.0
        self.window_s = float(window_s)
        self.hop_fraction = float(hop_fraction)
        self.max_lag_frames = int(max_lag_frames)

    # -- geometry ----------------------------------------------------------

    def frames_for(self, rate_hz):
        return max(32, int(round(rate_hz * self.duration_s)))

    def window_frames_for(self, rate_hz):
        return max(8, int(round(rate_hz * self.window_s)))

    def hop_frames_for(self, rate_hz):
        return max(1, int(round(self.window_frames_for(rate_hz) * self.hop_fraction)))

    def configs(self):
        """The full scenario grid, in a fixed order."""
        out = []
        for frequency in self.frequencies_hz:
            for rate in self.rates_hz:
                for sigma_t in self.timestamp_sigmas_s:
                    for dropout in self.dropout_probabilities:
                        for seed in self.seeds:
                            out.append(TraceConfig(
                                frequency_hz=frequency, rate_hz=rate,
                                frames=self.frames_for(rate), seed=seed,
                                noise_sigma_m=self.noise_sigma_m,
                                timestamp_sigma_s=sigma_t,
                                dropout_probability=dropout))
        return out

    # -- one cell ----------------------------------------------------------

    def score_cell(self, config: TraceConfig):
        trace = make_trace(config)
        window = self.window_frames_for(config.rate_hz)
        hop = self.hop_frames_for(config.rate_hz)
        dt = 1.0 / float(config.rate_hz)

        # Run every method first so the RAW method's displayed jitter can be the
        # definitional reference. Filling dropped frames with the noiseless
        # truth instead would make RAW look smoother than it displays and hand
        # every other method a flattering baseline.
        runs = {}
        for name, factory in self.filters:
            frames = run_filter(factory, trace)
            series, start, held = _filled_series(frames)
            if not series:
                raise ValueError("filter {!r} produced no output at all".format(name))
            runs[name] = (frames, series, start, held, ts.rms_jitter(series))
        if "RAW" in runs:
            raw_jitter = runs["RAW"][4]
        else:
            raw_jitter = ts.rms_jitter([z if z is not None else trace.truth[i]
                                        for i, z in enumerate(trace.samples)])

        methods = {}
        for name, _factory in self.filters:
            frames, series, start, _held, jitter = runs[name]
            truth = trace.truth[start:]
            lags = window_lags(truth, series, window, hop, self.max_lag_frames)
            measured = sum(1 for f in frames if f.valid)
            max_abs = max((abs(c) for value in series if value for c in value),
                          default=0.0)
            relabelled = sum(1 for f in frames
                             if f.valid and f.provenance != PROV_MEASURED)
            measured_on_dropout = 0
            for i, frame in enumerate(frames):
                if frame.valid and trace.samples[i] is None:
                    measured_on_dropout += 1
            methods[name] = {
                "provenance_of_valid": PROV_MEASURED,
                "rms_jitter": _round(jitter),
                "jitter_reduction_vs_raw": _round(
                    0.0 if raw_jitter == 0.0 else 1.0 - jitter / raw_jitter),
                "rms_error_vs_truth": _round(ts.rms_error(series, truth)),
                "lag_frames_p50": _round(percentile(lags, 0.50)) if lags else 0.0,
                "lag_frames_p95": _round(percentile(lags, 0.95)) if lags else 0.0,
                "lag_frames_max": max(lags) if lags else 0,
                "lag_s_p95": _round(percentile(lags, 0.95) * dt) if lags else 0.0,
                "lag_saturated": bool(lags) and max(lags) >= self.max_lag_frames,
                "measured_frames": measured,
                "predicted_frames": sum(1 for f in frames
                                        if f.provenance == PROV_PREDICTED),
                "held_frames": sum(1 for f in frames
                                   if f.provenance == PROV_HELD),
                "invalid_frames": sum(1 for f in frames if not f.valid),
                "relabelled_as_measured": relabelled,
                "measured_on_dropout_frame": measured_on_dropout,
                "scored_frames": len(series),
                "leading_unscored_frames": start,
                "max_abs_output_m": _round(max_abs),
                "stable": max_abs <= STABILITY_BOUND_M,
            }
        return {
            "frequency_hz": _round(config.frequency_hz),
            "rate_hz": int(config.rate_hz),
            "timestamp_sigma_s": _round(config.timestamp_sigma_s),
            "dropout_probability": _round(config.dropout_probability),
            "seed": int(config.seed),
            "frames": trace.frames,
            "window_frames": window,
            "hop_frames": hop,
            "max_lag_frames": self.max_lag_frames,
            "trace_flags": dict(trace.flags),
            "raw_rms_jitter": _round(raw_jitter),
            "methods": methods,
        }

    # -- grid --------------------------------------------------------------

    def run_grid(self, configs=None):
        """Score every scenario cell. Returns per-cell results plus aggregates."""
        configs = list(self.configs() if configs is None else configs)
        if not configs:
            raise ValueError("the scenario grid is empty")
        cells = [self.score_cell(config) for config in configs]

        aggregates = {}
        for name, _factory in self.filters:
            reductions = [c["methods"][name]["jitter_reduction_vs_raw"] for c in cells]
            errors = [c["methods"][name]["rms_error_vs_truth"] for c in cells]
            lags = [c["methods"][name]["lag_frames_p95"] for c in cells]
            saturated = sum(1 for c in cells if c["methods"][name]["lag_saturated"])
            aggregates[name] = {
                "mean_jitter_reduction": _round(sum(reductions) / len(reductions)),
                "min_jitter_reduction": _round(min(reductions)),
                "mean_rms_error": _round(sum(errors) / len(errors)),
                "max_lag_frames_p95": _round(max(lags)),
                "mean_lag_frames_p95": _round(sum(lags) / len(lags)),
                "lag_saturated_cells": saturated,
                "unstable_cells": sum(
                    1 for c in cells if not c["methods"][name]["stable"]),
                "max_abs_output_m": _round(max(
                    c["methods"][name]["max_abs_output_m"] for c in cells)),
                "total_relabelled_as_measured": sum(
                    c["methods"][name]["relabelled_as_measured"] for c in cells),
                "total_measured_on_dropout_frame": sum(
                    c["methods"][name]["measured_on_dropout_frame"] for c in cells),
                "total_predicted_frames": sum(
                    c["methods"][name]["predicted_frames"] for c in cells),
                "total_held_frames": sum(
                    c["methods"][name]["held_frames"] for c in cells),
            }

        # Per-cell non-dominated set: which methods a rational engineer would
        # keep for this cell, given the three competing objectives.
        per_cell_fronts = {}
        for cell in cells:
            records = []
            names = []
            for name, _factory in self.filters:
                names.append(name)
                records.append({
                    "jitter_reduction": cell["methods"][name]["jitter_reduction_vs_raw"],
                    "lag": cell["methods"][name]["lag_frames_p95"],
                    "error": cell["methods"][name]["rms_error_vs_truth"],
                })
            front = pareto_front(records, (("jitter_reduction", "+"), ("lag", "-"),
                                           ("error", "-")))
            key = "f{}Hz_r{}_t{}_d{}_s{}".format(
                cell["frequency_hz"], cell["rate_hz"], cell["timestamp_sigma_s"],
                cell["dropout_probability"], cell["seed"])
            per_cell_fronts[key] = sorted(names[i] for i in front)

        global_records = [
            {"method": name,
             "jitter_reduction": aggregates[name]["mean_jitter_reduction"],
             "lag": aggregates[name]["max_lag_frames_p95"],
             "error": aggregates[name]["mean_rms_error"]}
            for name, _factory in self.filters
        ]
        global_front = pareto_front(global_records,
                                    (("jitter_reduction", "+"), ("lag", "-"),
                                     ("error", "-")))
        return {
            "cell_count": len(cells),
            "grid": {
                "frequencies_hz": [_round(f) for f in self.frequencies_hz],
                "rates_hz": list(self.rates_hz),
                "timestamp_sigmas_s": [_round(s) for s in self.timestamp_sigmas_s],
                "dropout_probabilities": [_round(p) for p in self.dropout_probabilities],
                "seeds": list(self.seeds),
                "noise_sigma_m": _round(self.noise_sigma_m),
                "duration_s": _round(self.duration_s),
                "window_s": _round(self.window_s),
                "hop_fraction": _round(self.hop_fraction),
                "max_lag_frames": self.max_lag_frames,
            },
            "aggregates": aggregates,
            "global_pareto": {
                "objectives": ["jitter_reduction:+", "lag:-", "error:-"],
                "front": [global_records[i]["method"] for i in global_front],
                "points": global_records,
            },
            "per_cell_front_counts": self._front_counts(per_cell_fronts),
            "per_cell_fronts": per_cell_fronts,
            "cells": cells,
        }

    def _front_counts(self, per_cell_fronts):
        counts: Dict[str, int] = {}
        for members in per_cell_fronts.values():
            for name in members:
                counts[name] = counts.get(name, 0) + 1
        return counts

    @staticmethod
    def pareto_front(records, objectives):
        """Non-dominated indices; see the module-level :func:`pareto_front`.

        Kept on the class because the DS-H07-022 specification names
        ``run_grid``, ``pareto_front`` and ``verify_causality`` as this class's
        interface.
        """
        return pareto_front(records, objectives)

    # -- parameter sweep ---------------------------------------------------

    def sweep(self, training=None, min_cutoffs=(1.0, 2.0, 4.0, 8.0, 16.0),
              one_euro_betas=(0.007, 0.05, 0.2, 1.0),
              accel_alphas=(0.2, 0.35, 0.5), accel_betas=(0.05, 0.1, 0.2),
              accel_gammas=(0.0, 0.002, 0.005, 0.01)):
        """Held-out parameter sensitivity, per method family.

        Training cells are fixed and small; the front is taken over measured
        (jitter reduction, lag) plus error, so a parameter choice that only wins
        on one axis is visible instead of hidden inside a weighted score. The
        recommended point is the front member with the smallest lag that still
        meets the frozen DS-H07-021 jitter gate; ``None`` is an honest answer
        when nothing meets it.
        """
        if training is None:
            training = [TraceConfig(frequency_hz=1.5, rate_hz=rate,
                                    frames=self.frames_for(rate), seed=1,
                                    noise_sigma_m=self.noise_sigma_m)
                        for rate in (60, 120)]
        traces = [make_trace(c) for c in training]

        def evaluate(factory, params):
            try:
                record = self._sweep_score(factory, traces)
            except (ValueError, TypeError) as exc:
                return None, {"parameters": params,
                              "refused_at_construction": type(exc).__name__,
                              "reason": str(exc)[:200]}
            record["parameters"] = params
            return record, None

        euro_all, euro_refused = [], []
        for cutoff in min_cutoffs:
            for beta in one_euro_betas:
                record, refused = evaluate(
                    lambda co=cutoff, be=beta: OneEuroAdapter(min_cutoff=co, beta=be),
                    {"min_cutoff": _round(cutoff), "beta": _round(beta)})
                (euro_all if record else euro_refused).append(record or refused)
        euro_eligible = [r for r in euro_all if r["stable"]]
        euro_unstable = [r for r in euro_all if not r["stable"]]
        euro_front = pareto_front(euro_eligible, (("jitter_reduction", "+"),
                                                  ("lag", "-"), ("error", "-")))
        euro_front_points = [euro_eligible[i] for i in euro_front]

        accel_all, accel_refused = [], []
        for alpha in accel_alphas:
            for beta in accel_betas:
                for gamma in accel_gammas:
                    record, refused = evaluate(
                        lambda a=alpha, b=beta, g=gamma: AlphaBetaGammaFilter(
                            alpha=a, beta=b, gamma=g),
                        {"alpha": _round(alpha), "beta": _round(beta),
                         "gamma": _round(gamma)})
                    (accel_all if record else accel_refused).append(record or refused)
        accel_eligible = [r for r in accel_all if r["stable"]]
        accel_unstable = [r for r in accel_all if not r["stable"]]
        accel_front = pareto_front(accel_eligible, (("jitter_reduction", "+"),
                                                    ("lag", "-"), ("error", "-")))
        accel_front_points = [accel_eligible[i] for i in accel_front]

        return {
            "training_cells": [self._config_key(c) for c in training],
            "objectives": ["jitter_reduction:+", "lag:-", "error:-"],
            "stability_bound_m": STABILITY_BOUND_M,
            "screens": ("construction refusal on the acceleration gain bound, "
                        "then a measured stability screen on the training traces"),
            "one_euro": {
                "evaluated": len(euro_all),
                "refused_at_construction": len(euro_refused),
                "excluded_as_unstable": len(euro_unstable),
                "front_size": len(euro_front),
                "front": euro_front_points,
                "recommended": self._recommend(euro_front_points),
                "unstable_points": euro_unstable,
                "refused_points": euro_refused,
            },
            "accel_model": {
                "evaluated": len(accel_all),
                "refused_at_construction": len(accel_refused),
                "excluded_as_unstable": len(accel_unstable),
                "front_size": len(accel_front),
                "front": accel_front_points,
                "recommended": self._recommend(accel_front_points),
                "unstable_points": accel_unstable,
                "refused_points": accel_refused,
            },
            "recommendation_rule": (
                "among stable non-dominated points, the smallest lag whose mean "
                "jitter reduction still meets the frozen DS-H07-021 gate; null "
                "when nothing meets the gate"),
            "scope_note": ("synthetic-trajectory sensitivity only; not a device "
                           "tuning and not a latency measurement"),
        }

    @staticmethod
    def _config_key(config):
        return ("f{}Hz_r{}_s{}".format(config.frequency_hz, config.rate_hz,
                                       config.seed))

    def _sweep_score(self, factory, traces):
        reductions, lags, errors = [], [], []
        max_abs = 0.0
        for trace in traces:
            frames = run_filter(factory, trace)
            series, start, _held = _filled_series(frames)
            truth = trace.truth[start:]
            raw_series, _raw_start, _raw_held = _filled_series(
                run_filter(RawFilter, trace))
            raw_jitter = ts.rms_jitter(raw_series)
            jitter = ts.rms_jitter(series)
            found = window_lags(truth, series, self.window_frames_for(trace.config.rate_hz),
                                self.hop_frames_for(trace.config.rate_hz),
                                self.max_lag_frames)
            max_abs = max(max_abs, max((abs(c) for value in series if value
                                        for c in value), default=0.0))
            reductions.append(0.0 if raw_jitter == 0.0 else 1.0 - jitter / raw_jitter)
            lags.append(float(percentile(found, 0.95)) if found else 0.0)
            errors.append(ts.rms_error(series, truth))
        return {
            "jitter_reduction": _round(sum(reductions) / len(reductions)),
            "lag": _round(max(lags)),
            "lag_mean": _round(sum(lags) / len(lags)),
            "error": _round(sum(errors) / len(errors)),
            "max_abs_output_m": _round(max_abs),
            "stable": max_abs <= STABILITY_BOUND_M,
        }

    @staticmethod
    def _recommend(front):
        eligible = [r for r in front
                    if r["jitter_reduction"] >= GATE_MIN_JITTER_REDUCTION]
        if not eligible:
            return None
        best = min(eligible, key=lambda r: (r["lag"], -r["jitter_reduction"],
                                            r["error"]))
        return dict(best)

    # -- causality ---------------------------------------------------------

    def verify_causality(self, probes=None, samples_per_probe=220):
        """Verify every method, and prove the verifier can fail.

        The negative controls are not decoration: if a deliberately lookahead
        runner passed, the "causal" verdict on the real filters would be
        meaningless. Both must be reported ``causal: false``.
        """
        if probes is None:
            probes = [
                TraceConfig(frequency_hz=1.5, rate_hz=60,
                            frames=max(32, samples_per_probe), seed=1,
                            noise_sigma_m=self.noise_sigma_m),
                TraceConfig(frequency_hz=1.5, rate_hz=60,
                            frames=max(32, samples_per_probe), seed=7,
                            noise_sigma_m=self.noise_sigma_m,
                            timestamp_sigma_s=0.003),
                TraceConfig(frequency_hz=1.5, rate_hz=60,
                            frames=max(32, samples_per_probe), seed=11,
                            noise_sigma_m=self.noise_sigma_m,
                            dropout_probability=0.1, dropout_burst=5),
            ]
        traces = [make_trace(c) for c in probes]
        methods = {}
        for name, factory in self.filters:
            runner = make_streaming_runner(factory)
            reports = [verify_causality(runner, trace) for trace in traces]
            methods[name] = {
                "causal": all(r["causal"] for r in reports),
                "probes": len(reports),
                "checked_prefix_frames": sum(r["checked_prefix_frames"] for r in reports),
                "checked_probe_frames": sum(r["checked_probe_frames"] for r in reports),
                "violation_count": sum(r["violation_count"] for r in reports),
                "first_violation": next((r["first_violation"] for r in reports
                                         if r["first_violation"]), None),
            }
        controls = {}
        for name, runner in NON_CAUSAL_REFERENCE_RUNNERS:
            reports = [verify_causality(runner, trace) for trace in traces]
            controls[name] = {
                "causal": all(r["causal"] for r in reports),
                "violation_count": sum(r["violation_count"] for r in reports),
                "first_violation": next((r["first_violation"] for r in reports
                                         if r["first_violation"]), None),
            }
        return {
            "probe_traces": len(traces),
            "methods": methods,
            "negative_controls": controls,
            "negative_controls_detected": all(
                not c["causal"] for c in controls.values()),
            "all_methods_causal": all(m["causal"] for m in methods.values()),
            "limitation": ("prefix and single-frame mutation over the listed "
                           "probes; it is evidence, not a proof over all inputs"),
        }

    # -- faults and ablations ---------------------------------------------

    def fault_families(self):
        """Injected faults: timestamp noise, dropout, clock reset, impulse, extremes."""
        families = []

        # F1 -- timestamp noise plus duplicate instants: reordered/duplicate
        # frames must be refused, never absorbed into the estimate.
        rows = []
        for sigma_t in (0.0, 0.002, 0.005):
            for duplicates in (0, 3):
                config = TraceConfig(frequency_hz=1.5, rate_hz=60, frames=180,
                                     seed=5, noise_sigma_m=self.noise_sigma_m,
                                     timestamp_sigma_s=sigma_t,
                                     duplicate_frames=duplicates)
                trace = make_trace(config)
                entry = {"timestamp_sigma_s": _round(sigma_t),
                         "duplicate_frames": duplicates,
                         "trace_flags": dict(trace.flags), "methods": {}}
                for name, factory in self.filters:
                    frames = run_filter(factory, trace)
                    refused = sum(1 for f in frames if f.status in (
                        STATUS_REORDERED_TIMESTAMP, STATUS_DUPLICATE_TIMESTAMP))
                    unreliable = sum(1 for f in frames
                                     if f.status == STATUS_UNRELIABLE_STEP)
                    entry["methods"][name] = {
                        "refused_frames": refused,
                        "unreliable_step_refused": unreliable,
                        "relabelled_as_measured": sum(
                            1 for f in frames if f.valid
                            and f.provenance != PROV_MEASURED),
                    }
                rows.append(entry)
        families.append({
            "family": "F1_TIMESTAMP_NOISE",
            "purpose": ("reordered and duplicate instants from timestamp noise "
                        "must be refused, not silently absorbed"),
            "rows": rows,
            "passed": all(r["methods"][n]["relabelled_as_measured"] == 0
                          for r in rows for n, _f in self.filters),
        })

        # F2 -- burst dropout: no relabelling and a bounded, declared hold.
        gap_rows = []
        for gap in (1, 3, 6, 12, 30):
            config = TraceConfig(frequency_hz=1.5, rate_hz=60, frames=180,
                                 seed=5, noise_sigma_m=self.noise_sigma_m,
                                 dropout_burst=gap)
            trace = make_trace(config)
            start = trace.frames // 2
            entry = {"gap_frames": gap, "methods": {}}
            for name, factory in self.filters:
                frames = run_filter(factory, trace)
                window = range(start, min(start + gap, trace.frames))
                entry["methods"][name] = {
                    "measured_inside_gap": sum(1 for i in window if frames[i].valid),
                    "predicted_inside_gap": sum(
                        1 for i in window
                        if frames[i].provenance == PROV_PREDICTED),
                    "held_inside_gap": sum(
                        1 for i in window if frames[i].provenance == PROV_HELD),
                    "status_on_first_frame_after_gap": frames[
                        min(start + gap, trace.frames - 1)].status,
                }
            entry["no_relabelling"] = all(
                entry["methods"][n]["measured_inside_gap"] == 0
                for n, _f in self.filters)
            gap_rows.append(entry)
        families.append({
            "family": "F2_DROPOUT",
            "purpose": ("a frame with no measurement may never be reported "
                        "measured; extrapolation must stay bounded"),
            "rows": gap_rows,
            "passed": all(r["no_relabelling"] for r in gap_rows),
        })

        # F3 -- clock reset: a backwards jump is a discontinuity, not negative dt.
        config = TraceConfig(frequency_hz=1.5, rate_hz=60, frames=180, seed=5,
                             noise_sigma_m=self.noise_sigma_m,
                             clock_reset_frame=120, clock_reset_s=0.5)
        trace = make_trace(config)
        entry = {"clock_reset_frame": 120, "clock_reset_s": 0.5, "methods": {}}
        for name, factory in self.filters:
            frames = run_filter(factory, trace)
            inside = range(120, trace.frames)
            entry["methods"][name] = {
                "refused_or_unmeasured_frames": sum(
                    1 for i in inside if not frames[i].valid),
                "measured_frames_after_reset": sum(
                    1 for i in inside if frames[i].valid),
                "relabelled_as_measured": sum(
                    1 for i in inside if frames[i].valid
                    and frames[i].provenance != PROV_MEASURED),
                "non_finite_values": sum(
                    1 for i in inside
                    if frames[i].value is not None
                    and not all(math.isfinite(c) for c in frames[i].value)),
            }
        families.append({
            "family": "F3_CLOCK_RESET",
            "purpose": ("a backwards clock jump must not produce a negative dt "
                        "estimate or a non-finite value"),
            "rows": [entry],
            "passed": all(r["methods"][n]["relabelled_as_measured"] == 0
                          and r["methods"][n]["non_finite_values"] == 0
                          for r in [entry] for n, _f in self.filters),
        })

        # F4 -- motion impulse: a single-frame spike. A tracker with real
        # innovation gating limits the damage; none of these four have a gate,
        # which is reported honestly rather than hidden.
        impulse_rows = []
        for magnitude in (0.05, 0.25):
            config = TraceConfig(frequency_hz=1.5, rate_hz=60, frames=180,
                                 seed=5, noise_sigma_m=self.noise_sigma_m,
                                 impulse_frame=90, impulse_m=magnitude)
            trace = make_trace(config)
            entry = {"impulse_m": _round(magnitude), "methods": {}}
            for name, factory in self.filters:
                frames = run_filter(factory, trace)
                worst = 0.0
                for i, frame in enumerate(frames):
                    if frame.value is None:
                        continue
                    worst = max(worst, math.dist(frame.value, trace.truth[i]))
                entry["methods"][name] = {
                    "peak_error_after_impulse_m": _round(worst),
                    "relabelled_as_measured": sum(
                        1 for f in frames if f.valid
                        and f.provenance != PROV_MEASURED),
                }
            impulse_rows.append(entry)
        families.append({
            "family": "F4_MOTION_IMPULSE",
            "purpose": ("measure how far one poisoned frame moves each method; "
                        "no innovation gate is claimed for any of them"),
            "rows": impulse_rows,
            "passed": all(r["methods"][n]["relabelled_as_measured"] == 0
                          for r in impulse_rows for n, _f in self.filters),
        })

        # F5 -- parameter extremes: the guards must refuse, or the output must
        # stay finite. Either is acceptable evidence; a crash or NaN is not.
        extremes = [
            ("alpha_beta_alpha_1", lambda: AlphaBetaFilter(alpha=1.0, beta=1.0)),
            ("accel_gamma_0", lambda: AlphaBetaGammaFilter(gamma=0.0)),
            ("one_euro_cutoff_64", lambda: OneEuroAdapter(min_cutoff=64.0, beta=0.0)),
            ("one_euro_beta_50", lambda: OneEuroAdapter(min_cutoff=0.5, beta=50.0)),
        ]
        refusals = [
            ("alpha_beta_beta_too_large", lambda: AlphaBetaFilter(alpha=0.2, beta=5.0)),
            ("accel_negative_gamma", lambda: AlphaBetaGammaFilter(gamma=-1.0)),
            ("accel_gamma_over_stability_bound",
             lambda: AlphaBetaGammaFilter(alpha=0.5, beta=0.1, gamma=0.05)),
            ("one_euro_zero_cutoff", lambda: OneEuroAdapter(min_cutoff=0.0)),
            ("tracker_zero_gap", lambda: AlphaBetaFilter(max_gap_s=0.0)),
            ("tracker_zero_min_dt", lambda: AlphaBetaFilter(min_dt_s=0.0)),
        ]
        config = TraceConfig(frequency_hz=1.5, rate_hz=60, frames=180, seed=5,
                             noise_sigma_m=self.noise_sigma_m,
                             dropout_probability=0.05)
        trace = make_trace(config)
        extreme_rows = []
        for label, factory in extremes:
            frames = run_filter(factory, trace)
            finite = all(f.value is None or all(math.isfinite(c) for c in f.value)
                         for f in frames)
            extreme_rows.append({
                "case": label,
                "accepted": True,
                "all_values_finite": finite,
                "mean_rms_error": _round(ts.rms_error(
                    [f.value if f.value is not None else trace.truth[i]
                     for i, f in enumerate(frames)], trace.truth)),
            })
        refusal_rows = []
        for label, factory in refusals:
            try:
                factory()
                refusal_rows.append({"case": label, "raised": False})
            except (ValueError, TypeError) as exc:
                refusal_rows.append({"case": label, "raised": True,
                                     "reason": type(exc).__name__})
        families.append({
            "family": "F5_PARAMETER_EXTREME",
            "purpose": ("extreme-but-legal parameters must stay finite and "
                        "illegal parameters must be refused with a typed error"),
            "rows": extreme_rows,
            "refusal_rows": refusal_rows,
            "passed": (all(r["all_values_finite"] for r in extreme_rows)
                       and all(r["raised"] for r in refusal_rows)),
        })
        return families

    def ablations(self, configs=None):
        """Ablations that isolate one design decision each."""
        if configs is None:
            configs = [TraceConfig(frequency_hz=1.5, rate_hz=rate,
                                   frames=self.frames_for(rate), seed=seed,
                                   noise_sigma_m=self.noise_sigma_m,
                                   dropout_probability=0.05)
                       for rate in (60, 120) for seed in (1, 42)]
        traces = [make_trace(c) for c in configs]

        def score(factory):
            reductions, errors, lags = [], [], []
            for trace in traces:
                frames = run_filter(factory, trace)
                series, start, _held = _filled_series(frames)
                truth = trace.truth[start:]
                raw_series, _raw_start, _raw_held = _filled_series(
                    run_filter(RawFilter, trace))
                raw_jitter = ts.rms_jitter(raw_series)
                jitter = ts.rms_jitter(series)
                found = window_lags(
                    truth, series, self.window_frames_for(trace.config.rate_hz),
                    self.hop_frames_for(trace.config.rate_hz), self.max_lag_frames)
                reductions.append(0.0 if raw_jitter == 0.0
                                  else 1.0 - jitter / raw_jitter)
                errors.append(ts.rms_error(series, truth))
                lags.append(float(percentile(found, 0.95)) if found else 0.0)
            return {
                "mean_jitter_reduction": _round(sum(reductions) / len(reductions)),
                "mean_rms_error": _round(sum(errors) / len(errors)),
                "max_lag_frames_p95": _round(max(lags)),
            }

        variants = {
            "A0_RAW": lambda: RawFilter(),
            "A1_ACCEL_MODEL": lambda: AlphaBetaGammaFilter(),
            "A2_ACCEL_TERM_REMOVED": lambda: AlphaBetaGammaFilter(gamma=0.0),
            "A3_PREDICTION_REMOVED": lambda: AlphaBetaGammaFilter(predict_on_loss=False),
            "A4_ONE_EURO_ADAPTIVE": lambda: OneEuroAdapter(),
            "A5_ONE_EURO_STATIC": lambda: OneEuroAdapter(beta=0.0),
        }
        scores = {label: score(factory) for label, factory in variants.items()}

        def delta(a, b, key):
            return _round(scores[a][key] - scores[b][key])

        return {
            "training_cells": [self._config_key(c) for c in configs],
            "scores": scores,
            "contrasts": [
                {"ablation": "acceleration term (gamma=0) removed from ACCEL_MODEL",
                 "with": "A1_ACCEL_MODEL", "without": "A2_ACCEL_TERM_REMOVED",
                 "jitter_reduction_delta": delta("A1_ACCEL_MODEL",
                                                 "A2_ACCEL_TERM_REMOVED",
                                                 "mean_jitter_reduction"),
                 "error_delta": delta("A1_ACCEL_MODEL", "A2_ACCEL_TERM_REMOVED",
                                      "mean_rms_error")},
                {"ablation": "motion prediction removed (hold instead of extrapolate)",
                 "with": "A1_ACCEL_MODEL", "without": "A3_PREDICTION_REMOVED",
                 "jitter_reduction_delta": delta("A1_ACCEL_MODEL",
                                                 "A3_PREDICTION_REMOVED",
                                                 "mean_jitter_reduction"),
                 "error_delta": delta("A1_ACCEL_MODEL", "A3_PREDICTION_REMOVED",
                                      "mean_rms_error")},
                {"ablation": "One Euro speed adaptation removed (beta=0)",
                 "with": "A4_ONE_EURO_ADAPTIVE", "without": "A5_ONE_EURO_STATIC",
                 "jitter_reduction_delta": delta("A4_ONE_EURO_ADAPTIVE",
                                                 "A5_ONE_EURO_STATIC",
                                                 "mean_jitter_reduction"),
                 "error_delta": delta("A4_ONE_EURO_ADAPTIVE", "A5_ONE_EURO_STATIC",
                                      "mean_rms_error")},
            ],
            "note": ("each contrast changes exactly one design decision; a "
                     "positive jitter delta means the removed term helped"),
        }

    # -- top level ---------------------------------------------------------

    def build_summary(self):
        """The complete deterministic result document."""
        grid = self.run_grid()
        return {
            "schema": SCHEMA,
            "version": VERSION,
            "profile": self.profile,
            "units": {"length": "m", "time": "s", "rate": "Hz"},
            "seed_policy": "fixed seeds; one private random.Random per trace",
            "methods": [name for name, _factory in self.filters],
            "baselines": list(MEANINGFUL_BASELINES),
            "candidate_method": CANDIDATE_METHOD,
            "gate": {"min_jitter_reduction": GATE_MIN_JITTER_REDUCTION,
                     "max_added_lag_frames": GATE_MAX_ADDED_LAG_FRAMES,
                     "source": "frozen DS-H07-021 acceptance gate"},
            "metric_definitions": {
                "rms_jitter": "RMS of the second difference of the displayed series",
                "jitter_reduction_vs_raw": "1 - jitter(method)/jitter(RAW)",
                "rms_error_vs_truth": "RMS position error against noiseless truth",
                "lag_frames_p95": ("per-window alignment lag; positive means the "
                                   "output reports where the hand was"),
                "displayed_series": ("frames with no emitted value display the "
                                     "previous value; applied identically to all "
                                     "methods and never relabelled as measured"),
            },
            "grid": grid,
            "faults": self.fault_families(),
            "ablations": self.ablations(),
            "parameter_sweep": self.sweep(),
            "causality": self.verify_causality(),
            "invariants": {
                "relabelled_as_measured_total": sum(
                    grid["aggregates"][name]["total_relabelled_as_measured"]
                    for name, _f in self.filters),
                "measured_on_dropout_frame_total": sum(
                    grid["aggregates"][name]["total_measured_on_dropout_frame"]
                    for name, _f in self.filters),
            },
        }


def build_summary(profile="full", filters=DEFAULT_FILTERS):
    """Convenience wrapper: build the full result document."""
    return CausalFilterBenchmark(filters=filters, profile=profile).build_summary()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Causal jitter/lag/error Pareto benchmark for H07 filters")
    parser.add_argument("--output", default=None,
                        help="write the canonical JSON summary here")
    parser.add_argument("--profile", default="full", choices=("full", "quick"))
    parser.add_argument("--print", dest="do_print", action="store_true",
                        help="also print a short human summary")
    args = parser.parse_args(argv)

    summary = build_summary(profile=args.profile)
    payload = canonical_json(summary)

    if args.output:
        directory = os.path.dirname(os.path.abspath(args.output))
        os.makedirs(directory, exist_ok=True)
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        print("wrote {} ({} bytes)".format(args.output,
                                           len(payload.encode("utf-8"))))

    if args.do_print or not args.output:
        grid = summary["grid"]
        print("cells: {}".format(grid["cell_count"]))
        for name in summary["methods"]:
            a = grid["aggregates"][name]
            print("  {:<12} mean_jitter_reduction={:+.4f} mean_error={:.6f} "
                  "max_lag_p95={}".format(name, a["mean_jitter_reduction"],
                                          a["mean_rms_error"],
                                          a["max_lag_frames_p95"]))
        print("global pareto front: {}".format(
            ", ".join(grid["global_pareto"]["front"])))
        print("causality: all_methods_causal={} controls_detected={}".format(
            summary["causality"]["all_methods_causal"],
            summary["causality"]["negative_controls_detected"]))
        print("invariants: relabelled={} measured_on_dropout={}".format(
            summary["invariants"]["relabelled_as_measured_total"],
            summary["invariants"]["measured_on_dropout_frame_total"]))
        for family in summary["faults"]:
            print("  {:<22} passed={}".format(family["family"], family["passed"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
