#!/usr/bin/env python3
"""Standard-library One Euro filter for the H07 tracking baseline (DS-H07-021).

Implements the One Euro filter (Casiez, Roussel & Vogel, CHI 2012) as a
dependency-free reference so it can be compared *fairly* against raw input and
against the existing H07 stability oracle on identical traces. It is a
baseline to be measured, not an assumed improvement.

Maths
-----
A first-order low-pass with a smoothing factor derived from a cutoff::

    tau(c)  = 1 / (2 * pi * c)
    alpha(c, dt) = 1 / (1 + tau(c) / dt)
    lowpass(a, x, x_prev) = a * x + (1 - a) * x_prev

The cutoff is raised when the signal moves fast, so the filter is smooth when
still and responsive when moving::

    dx      = (x - x_prev) / dt                 # raw derivative
    dx_hat  = lowpass(alpha(d_cutoff, dt), dx, dx_prev)
    c       = min_cutoff + beta * |dx_hat|
    x_hat   = lowpass(alpha(c, dt), x, x_hat_prev)

Vectors are filtered **per component for the low-pass, but with one shared
cutoff** taken from the joint speed ``|dx_hat|`` over all components. That
couples the components on purpose: a hand moving fast in X should also become
more responsive in Y and Z, rather than each axis smoothing independently and
the vector drifting out of shape. The consequence is that a vector filter is
**not** equivalent to three independent scalar filters, which is asserted by
test rather than left implicit.

Quaternions use the same structure on the rotation group: the derivative is the
shortest-path rotation vector between the previous and current orientation, and
the low-pass is a shortest-path ``slerp``. ``q`` and ``-q`` denote the same
rotation and are never interpolated the long way round.

Provenance and the no-relabelling guarantee
-------------------------------------------
Three provenances stay distinct and are never merged:

``RAW``               the input sample, untouched
``ONE_EURO_FILTERED`` output of this filter
``EXISTING_FILTERED`` output of the existing H07 oracle (in the benchmark)

An output is marked ``valid`` **only** on a frame that carried an accepted
measurement and from which a new estimate was actually produced. A held value
during a dropout is never valid, and a measurement returning after a dropout is
reported as ``REACQUIRED`` rather than silently continued. This is the property
the H07 metrics gate on: after a validity loss no output may be relabelled as
measured or silently treated as reacquired.

Units: metres, radians, seconds. The frame is whatever the caller declares;
this module applies no coordinate transform.

Synthetic traces only. No device, patient or clinical claim is made.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple, Union

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

if __package__:
    from . import reference_kinematics as rk
    from . import tracking_stability as ts
else:
    import reference_kinematics as rk
    import tracking_stability as ts

Number = float
Vector = Tuple[float, ...]
Value = Union[Number, Vector]

__all__ = [
    "PROV_RAW", "PROV_ONE_EURO", "PROV_EXISTING",
    "STATUS_FIRST_SAMPLE", "STATUS_ACCEPTED", "STATUS_DUPLICATE_TIMESTAMP",
    "STATUS_REORDERED_TIMESTAMP", "STATUS_NO_MEASUREMENT", "STATUS_HOLD_EXPIRED",
    "STATUS_REACQUIRED", "ALL_STATUSES",
    "DEFAULT_MIN_CUTOFF", "DEFAULT_BETA", "DEFAULT_D_CUTOFF",
    "alpha", "FilterOutput", "OneEuroFilter",
]

# ------------------------------------------------------------- provenance ---

PROV_RAW = "RAW"
PROV_ONE_EURO = "ONE_EURO_FILTERED"
PROV_EXISTING = "EXISTING_FILTERED"
ALL_PROVENANCE = (PROV_RAW, PROV_ONE_EURO, PROV_EXISTING)

STATUS_FIRST_SAMPLE = "FIRST_SAMPLE"
STATUS_ACCEPTED = "ACCEPTED"
STATUS_DUPLICATE_TIMESTAMP = "DUPLICATE_TIMESTAMP"
STATUS_REORDERED_TIMESTAMP = "REORDERED_TIMESTAMP"
STATUS_NO_MEASUREMENT = "NO_MEASUREMENT"
STATUS_HOLD_EXPIRED = "HOLD_EXPIRED"
STATUS_REACQUIRED = "REACQUIRED"

ALL_STATUSES = (STATUS_FIRST_SAMPLE, STATUS_ACCEPTED,
                STATUS_DUPLICATE_TIMESTAMP, STATUS_REORDERED_TIMESTAMP,
                STATUS_NO_MEASUREMENT, STATUS_HOLD_EXPIRED, STATUS_REACQUIRED)

#: Published One Euro defaults (Casiez et al. 2012). Kept as named constants so
#: the benchmark cannot quietly tune them per method.
DEFAULT_MIN_CUTOFF = 1.0
DEFAULT_BETA = 0.007
DEFAULT_D_CUTOFF = 1.0


def alpha(cutoff, dt):
    """Smoothing factor for a cutoff frequency and a time step.

    ``alpha = 1 / (1 + tau/dt)`` with ``tau = 1/(2*pi*cutoff)``. As ``dt``
    grows or ``cutoff`` falls, alpha falls and the filter smooths harder.
    """
    if not math.isfinite(cutoff) or cutoff <= 0.0:
        raise ValueError("cutoff must be finite and positive; got {!r}".format(cutoff))
    if not math.isfinite(dt) or dt <= 0.0:
        raise ValueError("dt must be finite and positive; got {!r}".format(dt))
    tau = 1.0 / (2.0 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


def _lowpass(a, x, x_prev):
    return a * x + (1.0 - a) * x_prev


def _as_vector(value):
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("non-finite sample: {!r}".format(value))
        return [float(value)]
    vector = [float(c) for c in value]
    if not vector:
        raise ValueError("empty sample vector")
    for component in vector:
        if not math.isfinite(component):
            raise ValueError("non-finite sample component: {!r}".format(component))
    return vector


@dataclass
class FilterOutput:
    """One frame of filter output.

    ``valid`` is true only when this frame carried an accepted measurement and
    a new estimate was produced from it. During a dropout the held value has
    ``valid=False``, so a stale pose can never be mistaken for a measured one.
    """

    timestamp_s: float
    value: Optional[Value]
    valid: bool
    provenance: str
    status: str
    is_quaternion: bool = False
    age_s: float = 0.0
    miss_count: int = 0
    detail: str = ""

    @property
    def measured(self) -> bool:
        """Alias for :attr:`valid`, named for the metric it protects."""
        return self.valid


class OneEuroFilter:
    """One Euro filter for scalars, vectors and quaternions.

    Args:
        min_cutoff: cutoff floor in Hz; lower is smoother when nearly still.
        beta: how strongly speed raises the cutoff; higher is more responsive.
        d_cutoff: cutoff used to smooth the derivative estimate, in Hz.
        max_hold_s: how long a value may be held through a dropout before the
            state is declared expired. An expired filter cannot silently
            continue: the next measurement is reported as ``REACQUIRED``.
    """

    def __init__(self, min_cutoff: float = DEFAULT_MIN_CUTOFF,
                 beta: float = DEFAULT_BETA,
                 d_cutoff: float = DEFAULT_D_CUTOFF,
                 max_hold_s: float = 0.1) -> None:
        for name, value in (("min_cutoff", min_cutoff), ("beta", beta),
                            ("d_cutoff", d_cutoff)):
            if not math.isfinite(value):
                raise ValueError("{} must be finite; got {!r}".format(name, value))
        if min_cutoff <= 0.0:
            raise ValueError("min_cutoff must be positive")
        if beta < 0.0:
            raise ValueError("beta must be non-negative")
        if d_cutoff <= 0.0:
            raise ValueError("d_cutoff must be positive")
        if not math.isfinite(max_hold_s) or max_hold_s <= 0.0:
            raise ValueError("max_hold_s must be finite and positive")

        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.max_hold_s = float(max_hold_s)
        self.reset()

    # -- lifecycle ---------------------------------------------------------

    def reset(self) -> None:
        """Forget all state; the next sample is a first sample again."""
        self._x_prev: Optional[List[float]] = None
        self._x_hat: Optional[List[float]] = None
        self._dx_hat: Optional[List[float]] = None
        self._q_prev = None
        self._q_hat = None
        self._omega_hat: Optional[List[float]] = None
        self._last_timestamp: Optional[float] = None
        self._last_measurement_s: Optional[float] = None
        self._miss_count = 0
        self._expired = False
        self._initialized = False
        self._is_sequence = False
        self._pending_is_sequence = False

    @property
    def initialized(self) -> bool:
        return self._initialized

    @property
    def expired(self) -> bool:
        return self._expired

    def last_timestamp(self) -> Optional[float]:
        return self._last_timestamp

    # -- scalar / vector ---------------------------------------------------

    def filter(self, timestamp_s, value=None, valid=True) -> FilterOutput:
        """Filter one scalar or vector sample.

        Args:
            timestamp_s: frame time in seconds.
            value: the measurement, or ``None`` for a frame with no data.
            valid: the caller's claim that ``value`` is usable.

        Returns:
            :class:`FilterOutput`. ``valid`` on the output is true only when a
            new estimate was produced from an accepted measurement.
        """
        if not math.isfinite(timestamp_s):
            raise ValueError("non-finite timestamp: {!r}".format(timestamp_s))
        if not isinstance(valid, bool):
            raise TypeError("valid must be bool")

        accepted = value is not None and valid

        # --- reordered frame: reject without touching state ---------------
        if self._last_timestamp is not None and timestamp_s < self._last_timestamp:
            return self._hold(timestamp_s, STATUS_REORDERED_TIMESTAMP,
                              "timestamp went backwards; frame rejected")

        if not accepted:
            return self._handle_missing(timestamp_s, is_quaternion=False)

        sample = _as_vector(value)
        self._pending_is_sequence = isinstance(value, (tuple, list))

        # --- first sample -------------------------------------------------
        if not self._initialized:
            self._seed(timestamp_s, sample)
            return FilterOutput(timestamp_s=timestamp_s, value=self._value_out(),
                                valid=True, provenance=PROV_ONE_EURO,
                                status=STATUS_FIRST_SAMPLE, age_s=0.0)

        dt = timestamp_s - self._last_timestamp

        # --- duplicate timestamp: no time advanced, so no new estimate ----
        if dt == 0.0:
            return self._hold(timestamp_s, STATUS_DUPLICATE_TIMESTAMP,
                              "duplicate timestamp; no new estimate produced")

        if len(sample) != len(self._x_hat):
            raise ValueError(
                "sample width changed from {} to {}".format(len(self._x_hat),
                                                            len(sample)))

        was_missing = self._miss_count > 0 or self._expired
        if self._expired:
            # The hold window closed, so this is a fresh start rather than a
            # continuation of a stale track.
            self._seed(timestamp_s, sample)
            self._expired = False
            return FilterOutput(timestamp_s=timestamp_s, value=self._value_out(),
                                valid=True, provenance=PROV_ONE_EURO,
                                status=STATUS_REACQUIRED, age_s=0.0)

        a_d = alpha(self.d_cutoff, dt)
        derivative = [(x - prev) / dt for x, prev in zip(sample, self._x_prev)]
        self._dx_hat = [_lowpass(a_d, d, d_hat)
                        for d, d_hat in zip(derivative, self._dx_hat)]

        speed = math.sqrt(sum(d * d for d in self._dx_hat))
        cutoff = self.min_cutoff + self.beta * speed
        a = alpha(cutoff, dt)
        # One cutoff for the whole vector, from the joint speed: see the module
        # docstring for why the components are deliberately coupled.
        self._x_hat = [_lowpass(a, x, x_hat)
                       for x, x_hat in zip(sample, self._x_hat)]
        self._x_prev = sample
        self._last_timestamp = timestamp_s
        self._last_measurement_s = timestamp_s
        self._miss_count = 0

        return FilterOutput(timestamp_s=timestamp_s, value=self._value_out(),
                            valid=True, provenance=PROV_ONE_EURO,
                            status=STATUS_REACQUIRED if was_missing
                            else STATUS_ACCEPTED, age_s=0.0)

    # -- quaternion --------------------------------------------------------

    def filter_quaternion(self, timestamp_s, quaternion=None, valid=True) -> FilterOutput:
        """Filter a unit quaternion, shortest path.

        ``q`` and ``-q`` are the same rotation, so the derivative is the
        shortest-path rotation vector and the correction is a shortest-path
        ``slerp``; interpolating a quaternion with its own negation returns the
        rotation itself rather than rotating the long way round.
        """
        if not math.isfinite(timestamp_s):
            raise ValueError("non-finite timestamp: {!r}".format(timestamp_s))
        if not isinstance(valid, bool):
            raise TypeError("valid must be bool")

        accepted = quaternion is not None and valid

        if self._last_timestamp is not None and timestamp_s < self._last_timestamp:
            return self._hold(timestamp_s, STATUS_REORDERED_TIMESTAMP,
                              "timestamp went backwards; frame rejected",
                              is_quaternion=True)

        if not accepted:
            return self._handle_missing(timestamp_s, is_quaternion=True)

        q = tuple(float(c) for c in quaternion)
        if not all(math.isfinite(c) for c in q):
            raise ValueError("non-finite quaternion: {!r}".format(quaternion))
        q = rk.quat_normalize(q)

        if not self._initialized:
            self._seed_quaternion(timestamp_s, q)
            return FilterOutput(timestamp_s=timestamp_s, value=self._q_hat,
                                valid=True, provenance=PROV_ONE_EURO,
                                status=STATUS_FIRST_SAMPLE, is_quaternion=True)

        dt = timestamp_s - self._last_timestamp
        if dt == 0.0:
            return self._hold(timestamp_s, STATUS_DUPLICATE_TIMESTAMP,
                              "duplicate timestamp; no new estimate produced",
                              is_quaternion=True)

        was_missing = self._miss_count > 0 or self._expired
        if self._expired:
            self._seed_quaternion(timestamp_s, q)
            self._expired = False
            return FilterOutput(timestamp_s=timestamp_s, value=self._q_hat,
                                valid=True, provenance=PROV_ONE_EURO,
                                status=STATUS_REACQUIRED, is_quaternion=True)

        # Shortest-path derivative as an angular rate vector.
        delta = ts.quat_log_vector(rk.quat_mul(rk.quat_conjugate(self._q_prev), q))
        rate = [c / dt for c in delta]
        a_d = alpha(self.d_cutoff, dt)
        self._omega_hat = [_lowpass(a_d, r, r_hat)
                           for r, r_hat in zip(rate, self._omega_hat)]

        speed = math.sqrt(sum(r * r for r in self._omega_hat))
        cutoff = self.min_cutoff + self.beta * speed
        a = alpha(cutoff, dt)
        self._q_hat = ts.slerp(self._q_hat, q, a)
        self._q_prev = q
        self._last_timestamp = timestamp_s
        self._last_measurement_s = timestamp_s
        self._miss_count = 0

        return FilterOutput(timestamp_s=timestamp_s, value=self._q_hat,
                            valid=True, provenance=PROV_ONE_EURO,
                            status=STATUS_REACQUIRED if was_missing
                            else STATUS_ACCEPTED, is_quaternion=True)

    # -- internals ---------------------------------------------------------

    def _seed(self, timestamp_s, sample):
        self._x_prev = list(sample)
        self._x_hat = list(sample)
        self._dx_hat = [0.0] * len(sample)
        # Remember whether the caller passed a sequence, so a one-component
        # vector stays a one-component vector instead of silently collapsing to
        # a bare float.
        self._is_sequence = self._pending_is_sequence
        self._initialized = True
        self._last_timestamp = timestamp_s
        self._last_measurement_s = timestamp_s
        self._miss_count = 0
        self._expired = False

    def _seed_quaternion(self, timestamp_s, q):
        self._q_prev = q
        self._q_hat = q
        self._omega_hat = [0.0, 0.0, 0.0]
        self._initialized = True
        self._last_timestamp = timestamp_s
        self._last_measurement_s = timestamp_s
        self._miss_count = 0
        self._expired = False

    def _value_out(self):
        if self._x_hat is None:
            return None
        if len(self._x_hat) == 1 and not self._is_sequence:
            return self._x_hat[0]
        return tuple(self._x_hat)

    def _handle_missing(self, timestamp_s, is_quaternion):
        """A frame with no accepted measurement: hold, never claim measured."""
        if not self._initialized:
            return FilterOutput(timestamp_s=timestamp_s, value=None, valid=False,
                                provenance=PROV_ONE_EURO,
                                status=STATUS_NO_MEASUREMENT,
                                is_quaternion=is_quaternion,
                                detail="no measurement and nothing to hold")

        self._miss_count += 1
        if self._last_measurement_s is not None:
            # Advance the clock so the held value ages even without new data.
            self._last_timestamp = timestamp_s
        age = (0.0 if self._last_measurement_s is None
               else max(0.0, timestamp_s - self._last_measurement_s))

        if age > self.max_hold_s:
            self._expired = True
            return FilterOutput(timestamp_s=timestamp_s,
                                value=self._q_hat if is_quaternion else self._value_out(),
                                valid=False, provenance=PROV_ONE_EURO,
                                status=STATUS_HOLD_EXPIRED,
                                is_quaternion=is_quaternion, age_s=age,
                                miss_count=self._miss_count,
                                detail="hold window expired; state is stale")

        return FilterOutput(timestamp_s=timestamp_s,
                            value=self._q_hat if is_quaternion else self._value_out(),
                            valid=False, provenance=PROV_ONE_EURO,
                            status=STATUS_NO_MEASUREMENT,
                            is_quaternion=is_quaternion, age_s=age,
                            miss_count=self._miss_count,
                            detail="holding last estimate; not a measurement")

    def _hold(self, timestamp_s, status, detail, is_quaternion=False):
        """Report the last estimate unchanged, explicitly not measured."""
        value = self._q_hat if is_quaternion else self._value_out()
        return FilterOutput(timestamp_s=timestamp_s, value=value, valid=False,
                            provenance=PROV_ONE_EURO, status=status,
                            is_quaternion=is_quaternion, detail=detail)


# ---------------------------------------------------------------- self-check ---

def _demo():  # pragma: no cover - manual diagnostics only
    f = OneEuroFilter()
    print("alpha(1.0 Hz, 1/60 s) = {:.6f}".format(alpha(1.0, 1.0 / 60.0)))
    out = None
    for i in range(5):
        out = f.filter(i * (1.0 / 60.0), 0.1 * i)
        print("  t={:.4f} v={!r} status={} valid={}".format(
            out.timestamp_s, out.value, out.status, out.valid))
    out = f.filter(5 * (1.0 / 60.0), None)
    print("  dropout -> status={} valid={} age={:.4f}".format(
        out.status, out.valid, out.age_s))
    out = f.filter(6 * (1.0 / 60.0), 0.5)
    print("  return  -> status={} valid={}".format(out.status, out.valid))


if __name__ == "__main__":
    _demo()
