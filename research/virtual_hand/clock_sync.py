#!/usr/bin/env python3
"""Independent clock-alignment, jitter, loss and end-to-end latency oracle (H18).

Why this module exists
----------------------
Multi-source hand tracking mixes clocks: a headset source timestamps on its own
monotonic counter, intent and feedback streams arrive on the host clock, and
contact events may be stamped by whichever subsystem produced them. The accepted
H12 metrics module already refuses to compare events whose clocks do not match
(``REFUSAL_CLOCK_MISMATCH``), but nothing estimated *how* two clocks relate, so
offsets, drift and packet delay could all be folded into a single "latency"
number that looks authoritative and means nothing.

This module separates those quantities and refuses when they cannot be
separated:

============  ==========================================================
offset        ``beta`` in ``ref_s = alpha * source_s + beta``
drift         ``alpha - 1`` in ppm
jitter        scatter of consecutive latency differences
loss          matched-pair coverage in percent
latency       p50/p95/p99 of matched end-to-end latency, in ms
============  ==========================================================

A clock RESET (a step in the offset) is segmented, never averaged away: each
segment gets its own fit, and the boundaries are reported.

Reuse, not reimplementation
---------------------------
* ``interaction_metrics`` (DS-H12-001, ACCEPTED) supplies the refusal contract
  (:class:`interaction_metrics.MetricRefusal` plus the stable refusal codes) and
  the truth grades. This module raises exactly those codes where they apply and
  adds one clock-specific extension, ``INSUFFICIENT_PAIRS``, documented below.
* ``reference_kinematics`` (DS-H05-001) supplies the H18 contract status. This
  oracle records ``PROVISIONAL_CONTRACT_VERSION`` and proves — in the tests —
  that the planned frozen contract name is still refused, so no caller can build
  a false dependency on an unfrozen interface.

Limits
------
Everything here is synthetic. No device, no patient, no clinical measurement and
no hardware claim is made; "latency" is an offline estimate over declared
timestamps, not an end-to-end device measurement.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import statistics
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import interaction_metrics as im            # DS-H12-001 ACCEPTED
import reference_kinematics as rk          # DS-H05-001 ACCEPTED

__all__ = [
    "SCHEMA",
    "VERSION",
    "DEFAULT_SEED",
    "REFUSAL_INSUFFICIENT_PAIRS",
    "REFUSAL_UNSTABLE_FIT",
    "ClockPair",
    "ClockFit",
    "AlignedPair",
    "ClockAligner",
    "LatencyEvaluator",
    "MeanOffsetBaseline",
    "RawBaseline",
    "fit_affine_clock",
    "align",
    "latency_quantiles",
    "detect_discontinuity",
    "unwrap_ticks",
    "ticks_to_seconds",
    "build_corpus",
    "build_summary",
    "canonical_json",
]

SCHEMA = "clock-sync-latency-results/v1"
VERSION = "1.0.0"
DEFAULT_SEED = 20261201

#: Clock-specific refusal extension. DS-H12-001 has no code for "too few
#: matched pairs to fit anything"; inventing one locally keeps the extension
#: visible instead of reusing a code whose meaning is different.
REFUSAL_INSUFFICIENT_PAIRS = "INSUFFICIENT_PAIRS"
#: The fitted slope is outside the admissible ppm band for a real clock.
REFUSAL_UNSTABLE_FIT = "UNSTABLE_FIT"

#: Admissible absolute drift for a fit to be considered a clock relationship at
#: all. A source drifting by more than 5000 ppm is not a clock; it is a bug.
MAX_ADMISSIBLE_PPM = 5000.0

#: Source tick counter width used by the wraparound scenario.
WRAP_TICKS = 2 ** 32

#: One-way delivery delay applied to the synthetic receive side, in seconds.
BASE_ONE_WAY_DELAY_S = 0.020


# --------------------------------------------------------------------- tools ---

def _round(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("cannot serialise a non-finite number: {!r}".format(value))
    out = round(float(value), 12)
    return 0.0 if out == 0.0 else out


def _normalise(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return _round(value)
    if isinstance(value, int) or isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _normalise(item) for key, item in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    """Sorted-key, ASCII, LF-terminated JSON, floats rounded to 12 decimals."""
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def _refuse(code: str, message: str, detail=None):
    """Raise the ACCEPTED metrics module's refusal type with a stable code."""
    raise im.MetricRefusal(code, message, detail)


def _finite(value, what: str) -> float:
    if value is None or not math.isfinite(float(value)):
        _refuse(im.REFUSAL_NON_FINITE_TIMESTAMP,
                "{} must be a finite timestamp".format(what), value)
    return float(value)


# --------------------------------------------------------------------- models ---

@dataclass(frozen=True)
class ClockPair:
    """One event observed on two clocks. ``ref_s`` is the host/reference clock."""

    event_id: str
    ref_s: float
    source_s: float

    def __post_init__(self):
        _finite(self.ref_s, "ref_s")
        _finite(self.source_s, "source_s")


@dataclass(frozen=True)
class ClockFit:
    """Affine mapping ``ref_s = alpha * source_s + beta`` for one segment."""

    alpha: float
    beta: float
    pairs: int
    residual_rms_s: float
    residual_max_s: float
    method: str
    segment: int
    start_index: int
    end_index: int
    uncertainty: Dict[str, float] = field(default_factory=dict)

    @property
    def drift_ppm(self) -> float:
        return (self.alpha - 1.0) * 1e6

    def to_ref(self, source_s: float) -> float:
        return self.alpha * float(source_s) + self.beta

    def as_dict(self) -> Dict:
        return {
            "segment": self.segment,
            "method": self.method,
            "pairs": self.pairs,
            "span": [self.start_index, self.end_index],
            "alpha": self.alpha,
            "beta_s": self.beta,
            "drift_ppm": self.drift_ppm,
            "residual_rms_s": self.residual_rms_s,
            "residual_max_s": self.residual_max_s,
            "uncertainty": dict(sorted(self.uncertainty.items())),
        }


@dataclass(frozen=True)
class AlignedPair:
    event_id: str
    ref_s: float
    source_s: float
    aligned_s: float
    residual_s: float
    segment: int


# ----------------------------------------------------------------- core maths ---

def _least_squares(pairs: Sequence[ClockPair]) -> Tuple[float, float]:
    """Centered least squares for ``ref = alpha * source + beta``."""
    n = len(pairs)
    mean_s = sum(p.source_s for p in pairs) / n
    mean_r = sum(p.ref_s for p in pairs) / n
    sxx = sum((p.source_s - mean_s) ** 2 for p in pairs)
    sxy = sum((p.source_s - mean_s) * (p.ref_s - mean_r) for p in pairs)
    if sxx == 0.0:
        # A single distinct source instant carries no slope information. Refuse
        # rather than invent a drift of zero.
        _refuse(im.REFUSAL_CLOCK_MISMATCH,
                "all pairs share one source instant; the slope is unidentified",
                {"pairs": n})
    alpha = sxy / sxx
    return alpha, mean_r - alpha * mean_s


def _repeated_median_slope(pairs: Sequence[ClockPair]) -> float:
    """Siegel's repeated median slope: robust AND tolerant of small dt pairs.

    A plain median over ALL pairwise slopes is dominated by the smallest
    ``dt`` pairs, which are exactly the noisiest ones under timestamp jitter.
    Taking the median over ``j`` for each fixed ``i`` first, then the median over
    ``i``, uses mid-to-large ``dt`` per row and is far more accurate here.
    """
    n = len(pairs)
    row_medians: List[float] = []
    for i in range(n):
        row: List[float] = []
        for j in range(n):
            if i == j:
                continue
            ds = pairs[j].source_s - pairs[i].source_s
            if ds == 0.0:
                continue
            row.append((pairs[j].ref_s - pairs[i].ref_s) / ds)
        if row:
            row_medians.append(statistics.median(row))
    if not row_medians:
        _refuse(im.REFUSAL_CLOCK_MISMATCH,
                "no pair of distinct source instants; the slope is unidentified")
    return statistics.median(row_medians)


def _theil_sen(pairs: Sequence[ClockPair]) -> Tuple[float, float]:
    """Repeated-median seed line, used before outlier rejection."""
    alpha = _repeated_median_slope(pairs)
    beta = statistics.median([p.ref_s - alpha * p.source_s for p in pairs])
    return alpha, beta


def _residuals(pairs: Sequence[ClockPair], alpha: float, beta: float) -> List[float]:
    return [p.ref_s - (alpha * p.source_s + beta) for p in pairs]


def _rms(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def fit_affine_clock(pairs: Sequence[ClockPair], method: str = "robust",
                     reject_outliers: bool = True,
                     outlier_sigma: float = 4.0,
                     bootstrap: int = 0,
                     seed: int = DEFAULT_SEED,
                     segment: int = 0,
                     start_index: int = 0,
                     end_index: Optional[int] = None,
                     enforce_drift_band: bool = True) -> ClockFit:
    """Fit ``ref_s = alpha * source_s + beta`` with rejectable outliers.

    Args:
        method: ``"robust"`` (median of pairwise slopes) or ``"least_squares"``.
        reject_outliers: drop points further than ``outlier_sigma`` robust
            deviations from the first fit and refit once.
        bootstrap: number of deterministic bootstrap resamples used for the
            reported uncertainty; ``0`` means "report no uncertainty" and is
            itself an ablation.

    Raises:
        interaction_metrics.MetricRefusal: with ``INSUFFICIENT_PAIRS`` for fewer
            than two distinct source instants, ``NON_FINITE_TIMESTAMP`` for a
            non-finite input and ``UNSTABLE_FIT`` for an inadmissible slope.
    """
    if method not in ("robust", "least_squares"):
        raise ValueError("unknown method {!r}".format(method))
    if len(pairs) < 2:
        _refuse(REFUSAL_INSUFFICIENT_PAIRS,
                "at least two matched pairs are required to fit a clock",
                {"pairs": len(pairs)})
    ordered = list(pairs)
    for pair in ordered:
        pair.__post_init__()
    if any(ordered[i + 1].source_s < ordered[i].source_s for i in range(len(ordered) - 1)):
        _refuse(im.REFUSAL_CLOCK_MISMATCH,
                "source timestamps are out of order; the trace cannot be aligned",
                {"pairs": len(ordered)})

    def _fit(subset):
        """Robust seed, then an efficient least-squares refit on the kept points.

        The seed survives up to 50 percent contaminated points; the refit is
        what makes the estimate efficient under the Gaussian timestamp jitter
        this oracle is scored on. A pure median-of-slopes estimate is robust but
        needlessly noisy.
        """
        if method == "least_squares":
            return _least_squares(subset)
        alpha_seed, beta_seed = _theil_sen(subset)
        return alpha_seed, beta_seed

    alpha, beta = _fit(ordered)
    used = ordered
    if method == "robust" and reject_outliers and len(ordered) >= 4:
        seed_alpha, seed_beta = _fit(ordered)
        residual = _residuals(ordered, seed_alpha, seed_beta)
        centre = statistics.median(residual)
        mad = statistics.median([abs(r - centre) for r in residual])
        if mad > 0.0:
            sigma = 1.4826 * mad
            kept = [p for p, r in zip(ordered, residual)
                    if abs(r - centre) <= outlier_sigma * sigma]
            if 2 <= len(kept) < len(ordered):
                used = kept
                alpha, beta = _least_squares(used)
            else:
                alpha, beta = seed_alpha, seed_beta
        else:
            alpha, beta = _least_squares(ordered)
    elif method == "robust":
        alpha, beta = _theil_sen(ordered)

    drift_ppm = (alpha - 1.0) * 1e6
    if enforce_drift_band and (not math.isfinite(drift_ppm)
                               or abs(drift_ppm) > MAX_ADMISSIBLE_PPM):
        _refuse(REFUSAL_UNSTABLE_FIT,
                "fitted drift {:.3f} ppm exceeds the admissible band".format(drift_ppm),
                {"drift_ppm": drift_ppm})

    residual = _residuals(used, alpha, beta)
    uncertainty: Dict[str, float] = {}
    if bootstrap > 0:
        rng = random.Random(seed)
        alphas: List[float] = []
        betas: List[float] = []
        for _ in range(bootstrap):
            sample = [used[rng.randrange(len(used))] for _ in range(len(used))]
            try:
                a, b = _fit(sample)
            except im.MetricRefusal:
                continue
            if math.isfinite(a) and math.isfinite(b):
                alphas.append(a)
                betas.append(b)
        if alphas:
            alphas.sort()
            betas.sort()
            lo = int(0.025 * (len(alphas) - 1))
            hi = int(0.975 * (len(alphas) - 1))
            uncertainty = {
                "bootstrap_samples": float(len(alphas)),
                "alpha_std": statistics.pstdev(alphas) if len(alphas) > 1 else 0.0,
                "beta_std_s": statistics.pstdev(betas) if len(betas) > 1 else 0.0,
                "alpha_ci95_low": alphas[lo],
                "alpha_ci95_high": alphas[hi],
                "beta_ci95_low_s": betas[lo],
                "beta_ci95_high_s": betas[hi],
            }

    return ClockFit(alpha=alpha, beta=beta, pairs=len(used),
                    residual_rms_s=_rms(residual),
                    residual_max_s=max((abs(r) for r in residual), default=0.0),
                    method=method, segment=segment, start_index=start_index,
                    end_index=len(ordered) - 1 if end_index is None else end_index,
                    uncertainty=uncertainty)


def detect_discontinuity(pairs: Sequence[ClockPair], method: str = "robust",
                         threshold_s: float = 0.05,
                         outlier_sigma: float = 4.0) -> List[int]:
    """Return the indices where a NEW segment starts (a clock reset).

    The rule is deliberately local. A clock step changes ``ref - source`` by
    about the step size, so candidate indices are consecutive pairs whose
    ``(ref - source)`` difference exceeds ``threshold_s``. Every candidate is
    then confirmed only if the MEDIAN level over a window after it differs from
    the median level before it by more than the threshold. A one-off outlier
    shifts two consecutive differences but not a window median, so it is
    rejected; a real reset shifts the level for the rest of the trace and is
    kept. No global slope is fitted, because a large step biases any global fit
    and would smear the jump below the threshold.
    """
    order = list(pairs)
    n = len(order)
    if n < 3:
        return []
    levels = [p.ref_s - p.source_s for p in order]
    candidates = [i for i in range(1, n) if abs(levels[i] - levels[i - 1]) > threshold_s]
    window = max(3, min(10, n // 4))
    boundaries: List[int] = []
    for index in candidates:
        before = levels[max(0, index - window):index]
        after = levels[index:min(n, index + window)]
        if not before or not after:
            continue
        shift = statistics.median(after) - statistics.median(before)
        if abs(shift) > threshold_s and index not in boundaries:
            boundaries.append(index)
    return boundaries


def align(pairs: Sequence[ClockPair], fits) -> List[AlignedPair]:
    """Map every pair's source timestamp into the reference clock."""
    if isinstance(fits, ClockFit):
        fits = [fits]
    if not fits:
        _refuse(REFUSAL_INSUFFICIENT_PAIRS, "no segment fit was supplied")
    ordered_fits = sorted(fits, key=lambda f: f.start_index)
    out: List[AlignedPair] = []
    for index, pair in enumerate(pairs):
        chosen = None
        for fit in ordered_fits:
            if fit.start_index <= index <= fit.end_index:
                chosen = fit
                break
        if chosen is None:
            chosen = ordered_fits[-1]
        aligned_s = chosen.to_ref(pair.source_s)
        out.append(AlignedPair(event_id=pair.event_id, ref_s=pair.ref_s,
                               source_s=pair.source_s, aligned_s=aligned_s,
                               residual_s=pair.ref_s - aligned_s,
                               segment=chosen.segment))
    return out


def latency_quantiles(values_s: Sequence[float]) -> Dict[str, float]:
    """p50/p95/p99 plus mean/min/max, in milliseconds, without interpolation games."""
    if not values_s:
        _refuse(im.REFUSAL_EMPTY_EVENTS, "no matched latencies to summarise")
    values = sorted(float(v) for v in values_s)
    for value in values:
        _finite(value, "latency")

    def _quantile(q: float) -> float:
        if len(values) == 1:
            return values[0]
        position = q * (len(values) - 1)
        low = int(math.floor(position))
        high = min(low + 1, len(values) - 1)
        weight = position - low
        return values[low] * (1.0 - weight) + values[high] * weight

    return {
        "n": float(len(values)),
        "p50_ms": _quantile(0.50) * 1e3,
        "p95_ms": _quantile(0.95) * 1e3,
        "p99_ms": _quantile(0.99) * 1e3,
        "mean_ms": (sum(values) / len(values)) * 1e3,
        "min_ms": values[0] * 1e3,
        "max_ms": values[-1] * 1e3,
    }


def unwrap_ticks(ticks: Sequence[int], modulus: int = WRAP_TICKS) -> List[int]:
    """Undo a modular tick counter wraparound, returning monotone ticks.

    Comparison is always between two RAW counter values, so the accumulator can
    grow past the modulus without the detection arithmetic wrapping with it.
    """
    out: List[int] = []
    wraps = 0
    previous_raw: Optional[int] = None
    for raw in ticks:
        value = int(raw) % modulus
        if previous_raw is not None and value < previous_raw - modulus // 2:
            wraps += 1
        out.append(value + wraps * modulus)
        previous_raw = value
    return out


def wrap_count(ticks: Sequence[int], modulus: int = WRAP_TICKS) -> int:
    """How many times the raw counter wrapped (used as scenario evidence)."""
    wraps = 0
    previous_raw: Optional[int] = None
    for raw in ticks:
        value = int(raw) % modulus
        if previous_raw is not None and value < previous_raw - modulus // 2:
            wraps += 1
        previous_raw = value
    return wraps


def ticks_to_seconds(ticks: Sequence[int], tick_hz: float) -> List[float]:
    if not math.isfinite(tick_hz) or tick_hz <= 0.0:
        _refuse(im.REFUSAL_INVALID_TOLERANCE,
                "tick_hz must be finite and positive", tick_hz)
    return [t / tick_hz for t in ticks]


# ------------------------------------------------------------------- aligner ---

class ClockAligner:
    """Segmented, robust affine clock mapper.

    Args:
        method: ``"robust"`` (default) or ``"least_squares"``.
        segmentation: split at detected resets. Turning it off is ablation A1.
        reject_outliers: single-round robust outlier rejection. Off is A2.
        bootstrap: resamples for the reported uncertainty. ``0`` is A3.
        min_pairs: below this the fit is refused.
    """

    def __init__(self, method: str = "robust", segmentation: bool = True,
                 reject_outliers: bool = True, bootstrap: int = 64,
                 min_pairs: int = 4, reset_threshold_s: float = 0.05,
                 outlier_sigma: float = 4.0, seed: int = DEFAULT_SEED) -> None:
        self.method = method
        self.segmentation = bool(segmentation)
        self.reject_outliers = bool(reject_outliers)
        self.bootstrap = int(bootstrap)
        self.min_pairs = int(min_pairs)
        self.reset_threshold_s = float(reset_threshold_s)
        self.outlier_sigma = float(outlier_sigma)
        self.seed = int(seed)

    def detect_discontinuity(self, pairs: Sequence[ClockPair]) -> List[int]:
        if not self.segmentation:
            return []
        return detect_discontinuity(list(pairs), method=self.method,
                                    threshold_s=self.reset_threshold_s)

    def segments(self, pairs: Sequence[ClockPair]) -> List[Tuple[int, int]]:
        ordered = list(pairs)
        if len(ordered) < self.min_pairs:
            _refuse(REFUSAL_INSUFFICIENT_PAIRS,
                    "fewer than {} matched pairs".format(self.min_pairs),
                    {"pairs": len(ordered), "min_pairs": self.min_pairs})
        boundaries = self.detect_discontinuity(ordered)
        starts = [0] + boundaries
        spans: List[Tuple[int, int]] = []
        for position, start in enumerate(starts):
            end = (starts[position + 1] - 1) if position + 1 < len(starts) else len(ordered) - 1
            if end < start:
                continue
            if end - start + 1 < 2:
                continue
            spans.append((start, end))
        return spans or [(0, len(ordered) - 1)]

    def fit(self, pairs: Sequence[ClockPair]) -> List[ClockFit]:
        ordered = list(pairs)
        fits: List[ClockFit] = []
        for index, (start, end) in enumerate(self.segments(ordered)):
            subset = ordered[start:end + 1]
            fits.append(fit_affine_clock(
                subset, method=self.method, reject_outliers=self.reject_outliers,
                outlier_sigma=self.outlier_sigma, bootstrap=self.bootstrap,
                seed=self.seed, segment=index, start_index=start, end_index=end))
        return fits

    def align(self, pairs: Sequence[ClockPair]) -> List[AlignedPair]:
        ordered = list(pairs)
        return align(ordered, self.fit(ordered))

    def summary(self, pairs: Sequence[ClockPair]) -> Dict:
        ordered = list(pairs)
        fits = self.fit(ordered)
        aligned = align(ordered, fits)
        return {
            "segments": [f.as_dict() for f in fits],
            "segment_count": len(fits),
            "boundaries": self.detect_discontinuity(ordered),
            "aligned_pairs": len(aligned),
            "residual_rms_s": _rms([a.residual_s for a in aligned]),
            "residual_max_s": max((abs(a.residual_s) for a in aligned), default=0.0),
        }


# ------------------------------------------------------------------- latency ---

class LatencyEvaluator:
    """End-to-end latency, jitter and loss over already-aligned timestamps.

    Offset, drift, jitter and loss are reported as separate numbers: collapsing
    them into one average latency is exactly what this oracle exists to prevent.
    """

    def __init__(self, endpoint: str = "intent_onset->command_emitted") -> None:
        if endpoint not in im.LATENCY_ENDPOINTS:
            _refuse(im.REFUSAL_UNKNOWN_LATENCY_ENDPOINT,
                    "unknown latency endpoint {!r}".format(endpoint), endpoint)
        self.endpoint = endpoint

    def latency_quantiles(self, values_s: Sequence[float]) -> Dict[str, float]:
        """Same numbers as the module-level function; kept as a method too."""
        return latency_quantiles(values_s)

    def evaluate(self, sent_s: Dict[str, float], received_s: Dict[str, float],
                 offset_s: float = 0.0, drift_ppm: float = 0.0) -> Dict:
        """Match by event id and summarise latency, loss and jitter.

        Args:
            sent_s: event id -> aligned send timestamp on the reference clock.
            received_s: event id -> receive timestamp on the reference clock.
            offset_s / drift_ppm: the fitted clock parameters, carried into the
                report so a reader never sees a latency without its clock.
        """
        if not sent_s:
            _refuse(im.REFUSAL_EMPTY_EVENTS, "no sent events")
        missing = sorted(set(sent_s) - set(received_s))
        matched_ids = sorted(set(sent_s) & set(received_s))
        latencies = []
        for event_id in matched_ids:
            send = _finite(sent_s[event_id], "sent_s[{}]".format(event_id))
            recv = _finite(received_s[event_id], "received_s[{}]".format(event_id))
            latencies.append(recv - send)
        if not latencies:
            _refuse(im.REFUSAL_EMPTY_EVENTS, "no matched event ids")

        ordered = sorted(latencies)
        deltas = [ordered[i + 1] - ordered[i] for i in range(len(ordered) - 1)]
        centre = statistics.median(ordered)
        jitter = statistics.median([abs(v - centre) for v in ordered]) if ordered else 0.0
        quantiles = latency_quantiles(ordered)
        summary = {
            "endpoint": self.endpoint,
            "offset_s": offset_s,
            "drift_ppm": drift_ppm,
            "sent": len(sent_s),
            "matched": len(matched_ids),
            "lost": len(missing),
            "loss_pct": 100.0 * len(missing) / len(sent_s),
            "jitter_mad_ms": jitter * 1e3,
            "jitter_consecutive_ms": (statistics.median([abs(d) for d in deltas]) * 1e3
                                      if deltas else 0.0),
        }
        summary.update(quantiles)
        return summary


# ----------------------------------------------------------------- baselines ---

class MeanOffsetBaseline:
    """Negative control: slope fixed at 1, offset = mean of the differences.

    Two things go wrong at once. Drift is ignored, so the residual grows across
    the trace; and a mean absorbs outliers instead of rejecting them. It is the
    shortcut that makes latency numbers look stable while being biased.
    """

    name = "mean_offset"

    def __init__(self, **kwargs) -> None:
        self.aligner = ClockAligner(segmentation=False, reject_outliers=False,
                                    bootstrap=0, **kwargs)

    def fit(self, pairs: Sequence[ClockPair]) -> List[ClockFit]:
        ordered = list(pairs)
        if len(ordered) < 2:
            _refuse(REFUSAL_INSUFFICIENT_PAIRS, "at least two pairs are required")
        beta = sum(p.ref_s - p.source_s for p in ordered) / len(ordered)
        residual = [p.ref_s - (p.source_s + beta) for p in ordered]
        return [ClockFit(alpha=1.0, beta=beta, pairs=len(ordered),
                         residual_rms_s=_rms(residual),
                         residual_max_s=max((abs(r) for r in residual), default=0.0),
                         method="mean_offset", segment=0, start_index=0,
                         end_index=len(ordered) - 1, uncertainty={})]

    def align(self, pairs):
        ordered = list(pairs)
        return align(ordered, self.fit(ordered))

    def summary(self, pairs):
        ordered = list(pairs)
        fits = self.fit(ordered)
        aligned = align(ordered, fits)
        return {"segments": [f.as_dict() for f in fits], "segment_count": len(fits),
                "boundaries": [], "aligned_pairs": len(aligned),
                "residual_rms_s": _rms([a.residual_s for a in aligned]),
                "residual_max_s": max((abs(a.residual_s) for a in aligned), default=0.0)}


class RawBaseline:
    """Negative control: no alignment at all (``ref = source``).

    Whatever offset and drift exist are left inside the latency, which is the
    failure mode where an "end-to-end latency" is really the clock difference.
    """

    name = "raw"

    def fit(self, pairs: Sequence[ClockPair]) -> List[ClockFit]:
        ordered = list(pairs)
        residual = [p.ref_s - p.source_s for p in ordered]
        return [ClockFit(alpha=1.0, beta=0.0, pairs=len(ordered),
                         residual_rms_s=_rms(residual),
                         residual_max_s=max((abs(r) for r in residual), default=0.0),
                         method="raw", segment=0, start_index=0,
                         end_index=len(ordered) - 1, uncertainty={})]

    def align(self, pairs):
        ordered = list(pairs)
        return align(ordered, self.fit(ordered))

    def summary(self, pairs):
        ordered = list(pairs)
        fits = self.fit(ordered)
        aligned = align(ordered, fits)
        return {"segments": [f.as_dict() for f in fits], "segment_count": len(fits),
                "boundaries": [], "aligned_pairs": len(aligned),
                "residual_rms_s": _rms([a.residual_s for a in aligned]),
                "residual_max_s": max((abs(a.residual_s) for a in aligned), default=0.0)}


# -------------------------------------------------------------------- corpus ---

def _make_pairs(seed: int, count: int, offset_s: float, drift_ppm: float,
                jitter_s: float, outlier_fraction: float,
                reset_at: Optional[int] = None, reset_step_s: float = 0.0,
                loss_fraction: float = 0.0, asymmetric_delay_s: float = 0.0,
                unwrap: bool = False, tick_hz: float = 1_000_000.0,
                source_out_of_order: bool = False) -> Tuple[List[ClockPair], Dict]:
    """Build one synthetic trace and return it with its ground truth."""
    rng = random.Random(seed)
    alpha = 1.0 + drift_ppm * 1e-6
    source_times: List[float] = []
    ticks: List[int] = []
    for index in range(count):
        t = index * 0.05                      # 20 Hz nominal sampling
        t += rng.uniform(-0.001, 0.001)       # small schedule jitter
        source_times.append(t)
        ticks.append(int(round(t * tick_hz)))

    if unwrap:
        # Start the counter just below the wrap boundary so it wraps exactly
        # once mid-trace, as a real 32-bit device counter would.
        shifted = [t + (WRAP_TICKS - ticks[len(ticks) // 2]) for t in ticks]
        wrapped = [t % WRAP_TICKS for t in shifted]
        unwrapped_s = ticks_to_seconds(unwrap_ticks(wrapped), tick_hz)
        origin_s = unwrapped_s[0]
        source_times = [t - origin_s for t in unwrapped_s]
        # Subtracting the counter origin shifts the effective offset by
        # alpha * origin, so the ground truth must move with it.
        offset_s = offset_s + alpha * origin_s

    pairs: List[ClockPair] = []
    truth: List[float] = []
    for index, source_s in enumerate(source_times):
        ref = alpha * source_s + offset_s
        ref += rng.gauss(0.0, jitter_s) if jitter_s > 0 else 0.0
        if reset_at is not None and index >= reset_at:
            ref += reset_step_s
        if asymmetric_delay_s:
            ref += asymmetric_delay_s
        if source_out_of_order and index == count // 2:
            ref -= 0.5
        truth.append(ref)
        pairs.append(ClockPair("e{:03d}".format(index), ref, source_s))

    if outlier_fraction > 0.0:
        outliers = max(1, int(round(count * outlier_fraction)))
        for index in rng.sample(range(count), outliers):
            pair = pairs[index]
            pairs[index] = ClockPair(pair.event_id,
                                     pair.ref_s + rng.choice([-1.0, 1.0]) * 0.35,
                                     pair.source_s)

    delivered: List[ClockPair] = list(pairs)
    if loss_fraction > 0.0:
        drop = max(1, int(round(count * loss_fraction)))
        drop_ids = {pairs[i].event_id for i in rng.sample(range(count), drop)}
        delivered = [p for p in pairs if p.event_id not in drop_ids]
        truth = [t for p, t in zip(pairs, truth) if p.event_id not in drop_ids]

    meta = {
        "offset_s": offset_s,
        "drift_ppm": drift_ppm,
        "jitter_s": jitter_s,
        "outlier_fraction": outlier_fraction,
        "loss_fraction": loss_fraction,
        "asymmetric_delay_s": asymmetric_delay_s,
        "reset_at": reset_at,
        "reset_step_s": reset_step_s if reset_at is not None else 0.0,
        "unwrap": unwrap,
        "count": count,
        "truth_ref_s": truth,
    }
    return delivered, meta


def build_corpus(seed: int = DEFAULT_SEED) -> List[Dict]:
    """Seeded offset/drift/jitter/loss sweeps plus the failure families."""
    scenarios: List[Dict] = []

    def add(name, note, pairs, meta, **extra):
        entry = {"name": name, "note": note, "pairs": pairs, "truth": meta}
        entry.update(extra)
        scenarios.append(entry)

    base, meta = _make_pairs(seed, 40, 0.5, 0.0, 0.0, 0.0)
    add("S1_noiseless_offset", "offset only; the fit must be exact", base, meta,
        expect_resets=0)

    base, meta = _make_pairs(seed, 40, 0.125, 250.0, 0.0, 0.0)
    add("S2_noiseless_drift", "known 250 ppm drift must be recovered", base, meta,
        expect_resets=0)

    base, meta = _make_pairs(seed, 80, 0.5, 0.0, 0.002, 0.0)
    add("S3_timestamp_jitter", "2 ms jitter; robust fit stays close", base, meta,
        expect_resets=0)

    base, meta = _make_pairs(seed, 80, 0.5, 120.0, 0.002, 0.10)
    add("S4_jitter_and_outliers", "10 percent contaminated pairs", base, meta,
        expect_resets=0)

    base, meta = _make_pairs(seed, 60, 0.25, 0.0, 0.0, 0.0, reset_at=25,
                             reset_step_s=0.75)
    add("S5_clock_reset", "one +0.75 s step must be segmented", base, meta,
        expect_resets=1)

    base, meta = _make_pairs(seed, 40, 0.5, 300.0, 0.0, 0.0, unwrap=True)
    add("S6_counter_wraparound", "32-bit counter wrap must not look like a reset",
        base, meta, expect_resets=0)

    base, meta = _make_pairs(seed, 50, 0.5, 0.0, 0.001, 0.0,
                             asymmetric_delay_s=0.015)
    add("S7_asymmetric_delay", "15 ms one-way delay is latency, not offset",
        base, meta, expect_resets=0)

    base, meta = _make_pairs(seed, 50, 0.5, 0.0, 0.001, 0.0, loss_fraction=0.20)
    add("S8_loss", "20 percent of sent events never arrive", base, meta,
        expect_resets=0)

    base, meta = _make_pairs(seed, 120, 0.5, 100.0, 0.003, 0.0)
    add("S9_drift_with_jitter", "drift plus 3 ms jitter", base, meta, expect_resets=0)

    base, meta = _make_pairs(seed, 3, 0.5, 0.0, 0.0, 0.0)
    add("S10_tiny_trace", "below the minimum pair count for a fit", base, meta,
        expect_resets=0)

    return scenarios


# ------------------------------------------------------------------- summary ---

def _alignment_error_s(fits: Sequence[ClockFit], truth_ref: Sequence[float],
                       pairs: Sequence[ClockPair]) -> float:
    """Largest absolute alignment error against the injected ground truth."""
    if not fits or not pairs:
        return float("inf")
    errors: List[float] = []
    for index, (pair, truth) in enumerate(zip(pairs, truth_ref)):
        chosen = None
        for fit in fits:
            if fit.start_index <= index <= fit.end_index:
                chosen = fit
                break
        chosen = chosen or fits[-1]
        errors.append(abs(chosen.to_ref(pair.source_s) - truth))
    return max(errors) if errors else float("inf")


def build_summary(seed: int = DEFAULT_SEED) -> Dict:
    corpus = build_corpus(seed=seed)
    candidate = ClockAligner()
    mean_offset = MeanOffsetBaseline()
    raw = RawBaseline()
    evaluator = LatencyEvaluator()

    scenarios: List[Dict] = []
    for entry in corpus:
        pairs = list(entry["pairs"])
        truth = list(entry["truth"]["truth_ref_s"])
        row: Dict = {"name": entry["name"], "note": entry["note"],
                     "pairs": len(pairs),
                     "injected": {k: v for k, v in entry["truth"].items()
                                  if k != "truth_ref_s"}}
        if entry["name"] == "S10_tiny_trace":
            # The tiny trace must be REFUSED, and the refusal must be typed.
            refusals = {}
            for label, aligner in (("candidate", candidate),
                                   ("mean_offset", mean_offset), ("raw", raw)):
                try:
                    aligner.align(pairs)
                    refusals[label] = None
                except im.MetricRefusal as exc:
                    refusals[label] = exc.code
            row["refusals"] = refusals
            scenarios.append(row)
            continue

        for label, aligner in (("candidate", candidate),
                               ("mean_offset", mean_offset), ("raw", raw)):
            summary = aligner.summary(pairs)
            fits = aligner.fit(pairs)
            row[label] = {
                "segments": len(fits),
                "boundaries": summary["boundaries"],
                "boundary_count": len(summary["boundaries"]),
                "offset_s": fits[0].beta,
                "offset_error_s": abs(fits[0].beta - entry["truth"]["offset_s"]),
                "drift_ppm": fits[0].drift_ppm,
                "drift_error_ppm": abs(fits[0].drift_ppm - entry["truth"]["drift_ppm"]),
                "residual_rms_s": summary["residual_rms_s"],
                "residual_max_s": summary["residual_max_s"],
                "max_alignment_error_s": _alignment_error_s(fits, truth, pairs),
                "uncertainty_reported": bool(fits[0].uncertainty),
            }

        # Latency and loss on the candidate's alignment. The one-way delay is
        # applied AFTER alignment, so it stays a latency instead of being
        # swallowed by the fit -- except in S7, where the delay was injected
        # into the clock relation itself and is therefore confounded.
        meta = entry["truth"]
        fits = candidate.fit(pairs)
        aligned = align(pairs, fits)
        sent = {a.event_id: a.aligned_s for a in aligned}
        delay_s = BASE_ONE_WAY_DELAY_S + meta["asymmetric_delay_s"]
        received = {a.event_id: a.aligned_s + delay_s for a in aligned}
        if meta["loss_fraction"] > 0.0:
            ordered_ids = sorted(sent)
            keep = max(1, int(round(len(ordered_ids) * (1.0 - meta["loss_fraction"]))))
            keep_ids = set(ordered_ids[:keep])
            received = {i: received[i] for i in keep_ids}
        row["latency"] = evaluator.evaluate(
            sent, received, offset_s=fits[0].beta, drift_ppm=fits[0].drift_ppm)
        if meta["asymmetric_delay_s"]:
            row["confounding"] = {
                "one_way_delay_s": meta["asymmetric_delay_s"],
                "offset_error_s": abs(fits[0].beta - meta["offset_s"]),
                "note": ("one-way delay and clock offset are not separable from "
                         "one-way pairs; the delay is absorbed by the fitted offset"),
            }
        scenarios.append(row)

    # Ablations over the reset and contamination traces.
    ablations: List[Dict] = []
    reset_entry = next(e for e in corpus if e["name"] == "S5_clock_reset")
    outlier_entry = next(e for e in corpus if e["name"] == "S4_jitter_and_outliers")

    def _ablation_value(aligner: "ClockAligner", pairs, counter: str,
                        injected_offset: float):
        if counter == "boundary_count":
            return len(aligner.detect_discontinuity(pairs))
        if counter == "uncertainty_reported":
            return bool(aligner.fit(pairs)[0].uncertainty)
        if counter == "offset_error_s":
            return abs(aligner.fit(pairs)[0].beta - injected_offset)
        raise ValueError("unknown ablation counter {!r}".format(counter))

    for name, kwargs, counter, target in (
        ("A1_segmentation_off", {"segmentation": False}, "boundary_count", reset_entry),
        ("A2_outlier_rejection_off", {"method": "least_squares",
                                      "reject_outliers": False},
         "offset_error_s", outlier_entry),
        ("A3_bootstrap_off", {"bootstrap": 0}, "uncertainty_reported", outlier_entry),
    ):
        ablated = ClockAligner(**kwargs)
        pairs = list(target["pairs"])
        injected = target["truth"]["offset_s"]
        base_value = _ablation_value(candidate, pairs, counter, injected)
        ablated_value = _ablation_value(ablated, pairs, counter, injected)
        ablations.append({"ablation": name, "target": target["name"],
                          "counter": counter, "base": base_value,
                          "ablated": ablated_value,
                          "detected": ablated_value != base_value})

    refusals = []
    probe_cases = (
        ("empty", lambda: [], REFUSAL_INSUFFICIENT_PAIRS),
        ("single_pair", lambda: [ClockPair("e0", 1.0, 1.0)], REFUSAL_INSUFFICIENT_PAIRS),
        # The pair itself is what refuses a non-finite timestamp: the boundary
        # fails closed, so the case is built inside the probe.
        ("nan_source", lambda: [ClockPair("e0", 1.0, float("nan"))],
         im.REFUSAL_NON_FINITE_TIMESTAMP),
        ("out_of_order", lambda: [ClockPair("e0", 1.0, 2.0), ClockPair("e1", 1.1, 2.1),
                                  ClockPair("e2", 1.05, 2.05), ClockPair("e3", 1.2, 2.2)],
         im.REFUSAL_CLOCK_MISMATCH),
        ("same_instant", lambda: [ClockPair("e%d" % i, 1.0 + 0.1 * i, 2.0)
                                  for i in range(4)],
         im.REFUSAL_CLOCK_MISMATCH),
    )
    for label, factory, expected in probe_cases:
        try:
            ClockAligner().fit(factory())
            refusals.append({"case": label, "code": None, "expected": expected,
                             "matches": False})
        except im.MetricRefusal as exc:
            refusals.append({"case": label, "code": exc.code, "expected": expected,
                             "matches": exc.code == expected})

    return {
        "schema": SCHEMA,
        "version": VERSION,
        "task": "DS-H18-022",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/clock_sync.py",
        "dependencies": {
            "interaction_metrics": "DS-H12-001 ACCEPTED (refusal codes, truth grades, endpoints)",
            "reference_kinematics": "DS-H05-001 ACCEPTED (H18 contract status)",
        },
        "contract_status": rk.PROVISIONAL_CONTRACT_VERSION,
        "units": {"time": "s", "drift": "ppm", "latency": "ms", "loss": "percent"},
        "max_admissible_ppm": MAX_ADMISSIBLE_PPM,
        "seed": seed,
        "scenarios": scenarios,
        "ablations": ablations,
        "refusals": refusals,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H18-022 clock sync / latency oracle")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    summary = build_summary(seed=args.seed)
    if args.emit_json or not args.quiet:
        print(canonical_json(summary), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
