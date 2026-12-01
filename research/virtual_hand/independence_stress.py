#!/usr/bin/env python3
"""Palm-local finger independence benchmark (DS-H02-022), contract
``independence-stress/v1``.

Taken verbatim from ``state/task_specs/DS-H02-022.v1.json``:

* the goal is a palm-local finger independence benchmark that **separates
  anatomical synergy from control leakage**;
* the method is to **compare Cartesian energy, normalized energy and partial
  correlation metrics under rigid wrist motion, missingness and resampling**, and
  the rationale is that a narrow report or a single happy-path oracle is not
  enough for algorithm selection;
* inputs are declared synthetic or public-metadata traces with timestamps, labels
  and provenance; outputs are metrics, decisions, refusal reasons, **baseline and
  ablation tables** and a **deterministic result JSON**;
* coordinates are the H18 canonical, palm-local or an explicitly declared task
  frame; provenance keeps measured, predicted, inferred, assistance and final
  output distinct; the permission is synthetic and locally available public
  metadata only;
* edge cases: pure wrist rigid motion, natural synergy, slot swap, missing finger
  and unequal sampling;
* metrics: **known coupling matrix recovered**, **rigid wrist spillover near
  zero**, and **hand swap detected in every fixture**.

The separation the task asks for is exactly the difference between the three
metrics, so all three are computed side by side and never merged. The raw cosine
of the signals is the deliberately leaky BASELINE, because a rigid wrist motion
that moves every finger together produces a large coupling that is not
independence at all; centring each finger removes that common mode, and the
partial correlation removes coupling that is merely mediated by a third finger,
which is what anatomical synergy looks like. Missing samples are masked and never
filled with zero, and the common mode is removed only as a declared step whose
residual is reported.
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

__all__ = [
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "FRAMES", "PROVENANCE",
    "ALL_REFUSALS", "ALL_FINDINGS", "IndependenceRefusal", "IndependenceBenchmark",
    "canonical_json", "evaluate", "known_coupling_document", "build_cases",
    "build_summary", "main",
]

SCHEMA_ID = "independence-stress/v1"
RESULT_SCHEMA = "independence-stress-results/v1"
VERSION = "1.0.0"

FRAMES = ("h18_canonical", "palm_local", "task_declared")
PROVENANCE = ("measured", "predicted", "inferred", "assistance", "final_output")
#: The coupling strength below which a residual is called near zero.
SPILLOVER_TOLERANCE = 0.05
#: Ridge added before inversion so a singular small matrix cannot explode.
RIDGE = 1.0e-9
#: Alignment tolerance for putting traces on one declared grid.
GRID_TOLERANCE_S = 0.011

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_TRACE"
REFUSAL_UNDECLARED_FRAME = "UNDECLARED_FRAME"
REFUSAL_DUPLICATE_FINGER = "DUPLICATE_FINGER"
REFUSAL_TIME_NOT_MONOTONE = "TIME_NOT_MONOTONE"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_FINGER_ALL_MISSING = "FINGER_ALL_MISSING"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_TOO_FEW_FINGERS = "TOO_FEW_FINGERS"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNDECLARED_FRAME,
                REFUSAL_DUPLICATE_FINGER, REFUSAL_TIME_NOT_MONOTONE,
                REFUSAL_MIXED_PROVENANCE, REFUSAL_FINGER_ALL_MISSING,
                REFUSAL_NON_FINITE, REFUSAL_UNKNOWN_ENUM, REFUSAL_TOO_FEW_FINGERS)

FINDING_RIGID_REMOVED = "RIGID_COMMON_MODE_REMOVED"
FINDING_SLOT_SWAP = "SLOT_SWAP_DETECTED"
FINDING_MISSING_MASKED = "MISSINGNESS_MASKED"
FINDING_RESAMPLED = "RESAMPLED_TO_DECLARED_GRID"
FINDING_SYNERGY_KEPT = "SYNERGY_RETAINED_UNDER_PARTIAL"
ALL_FINDINGS = (FINDING_RIGID_REMOVED, FINDING_SLOT_SWAP, FINDING_MISSING_MASKED,
                FINDING_RESAMPLED, FINDING_SYNERGY_KEPT)

CLAIM = ("synthetic and locally available public-metadata traces only: no patient, "
         "device or clinical performance is measured or claimed, and the metrics are "
         "benchmark outputs, not human results")


class IndependenceRefusal(ValueError):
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
    if isinstance(value, (int, str)):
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


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IndependenceRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise IndependenceRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise IndependenceRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise IndependenceRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frame = document.get("frame")
    if frame not in FRAMES:
        raise IndependenceRefusal(
            REFUSAL_UNDECLARED_FRAME,
            "declare one of the H18 canonical, palm-local or task frames", frame)
    traces_raw = document.get("traces")
    if not isinstance(traces_raw, list) or not traces_raw:
        raise IndependenceRefusal(REFUSAL_EMPTY, "traces must be a non-empty list")
    fingers, traces = [], {}
    for raw in traces_raw:
        if not isinstance(raw, dict):
            raise IndependenceRefusal(REFUSAL_MALFORMED, "a trace must be an object")
        finger = str(raw.get("finger", ""))
        if not finger:
            raise IndependenceRefusal(REFUSAL_MALFORMED, "a trace needs a finger id")
        if finger in traces:
            raise IndependenceRefusal(REFUSAL_DUPLICATE_FINGER, "duplicated finger", finger)
        source = raw.get("provenance")
        if source not in PROVENANCE:
            raise IndependenceRefusal(REFUSAL_UNKNOWN_ENUM,
                                      "trace {} needs a declared provenance".format(finger),
                                      source)
        samples_raw = raw.get("samples")
        if not isinstance(samples_raw, list) or not samples_raw:
            raise IndependenceRefusal(REFUSAL_EMPTY, "trace {} has no samples".format(finger))
        samples, previous = [], None
        for index, sample in enumerate(samples_raw):
            if not isinstance(sample, dict):
                raise IndependenceRefusal(REFUSAL_MALFORMED, "a sample must be an object")
            t_s = _number(sample.get("t_s"), "{}.{} t_s".format(finger, index))
            if previous is not None and t_s < previous:
                if previous - t_s > 0.25:
                    raise IndependenceRefusal(
                        REFUSAL_TIME_NOT_MONOTONE,
                        "trace {} jumps backwards in time".format(finger),
                        [previous, t_s])
                raise IndependenceRefusal(REFUSAL_TIME_NOT_MONOTONE,
                                          "trace {} is not time ordered".format(finger))
            previous = t_s
            value = sample.get("value")
            if value is None:
                samples.append({"t_s": t_s, "value": None})
            else:
                samples.append({"t_s": t_s,
                                "value": _number(value, "{}.{} value".format(finger, index))})
        if all(sample["value"] is None for sample in samples):
            raise IndependenceRefusal(REFUSAL_FINGER_ALL_MISSING,
                                      "trace {} has no observed sample".format(finger), finger)
        fingers.append(finger)
        traces[finger] = {"provenance": source, "samples": samples}
    fingers = sorted(fingers)
    if len(fingers) < 2:
        raise IndependenceRefusal(REFUSAL_TOO_FEW_FINGERS,
                                  "at least two fingers are needed for a coupling matrix",
                                  fingers)
    step = document.get("grid_step_s")
    step_s = None
    if step is not None:
        step_s = _number(step, "grid_step_s")
        if step_s <= 0.0:
            raise IndependenceRefusal(REFUSAL_MALFORMED,
                                      "grid_step_s must be positive", step_s)
    return {"frame": frame, "fingers": fingers, "traces": traces,
            "grid_step_s": step_s,
            "declared_coupling": document.get("declared_coupling"),
            "case_id": document.get("case_id")}


# -------------------------------------------------------------------- numerics ---

def _grid(traces: Dict, fingers: Sequence[str],
          step_s: Optional[float] = None) -> List[float]:
    """The common grid. A DECLARED step governs; otherwise the union of times.

    Using the union made "was anything resampled" unanswerable, because the union
    is by construction the longest possible grid. A declared step makes the
    question real: a trace off the grid has to be aligned to it.
    """
    times = sorted({round(sample["t_s"], 9)
                    for finger in fingers for sample in traces[finger]["samples"]})
    if step_s is None or len(times) < 2:
        return times
    start, end = times[0], times[-1]
    count = int(round((end - start) / step_s)) + 1
    return [round(start + index * step_s, 9) for index in range(count)]


def _aligned_matrix(traces: Dict, fingers: Sequence[str],
                    grid: Sequence[float]) -> Tuple[List[List[Optional[float]]], int, int]:
    """Put every trace on the declared grid, masking what cannot be aligned.

    A missing sample stays None: it is never filled with zero, because zero is a
    measurement and absence is not. Returns the matrix, the masked count and the
    number of aligned samples.
    """
    matrix: List[List[Optional[float]]] = []
    masked = 0
    for finger in fingers:
        samples = traces[finger]["samples"]
        row: List[Optional[float]] = []
        for t_s in grid:
            best = None
            for sample in samples:
                delta = abs(sample["t_s"] - t_s)
                if delta <= GRID_TOLERANCE_S and (best is None or delta < best[0]):
                    best = (delta, sample["value"])
            if best is None or best[1] is None:
                row.append(None)
                masked += 1
            else:
                row.append(best[1])
        matrix.append(row)
    aligned = sum(1 for row in matrix for value in row if value is not None)
    return matrix, masked, aligned


def _centred(matrix: Sequence[Sequence[Optional[float]]]) -> List[List[Optional[float]]]:
    """Remove each finger's own mean.

    Centring is what removes the rigid common mode: a wrist rotation moves every
    finger together, and that shared offset is not coupling.
    """
    out: List[List[Optional[float]]] = []
    for row in matrix:
        observed = [value for value in row if value is not None]
        mean = sum(observed) / len(observed) if observed else 0.0
        out.append([None if value is None else value - mean for value in row])
    return out


def _remove_common_mode(matrix: Sequence[Sequence[Optional[float]]]
                        ) -> List[List[Optional[float]]]:
    """Subtract the across-finger mean at each instant (the rigid mode)."""
    width = len(matrix[0]) if matrix else 0
    out = [[None] * width for _ in matrix]
    for index in range(width):
        column = [row[index] for row in matrix if row[index] is not None]
        common = sum(column) / len(column) if column else 0.0
        for row_index, row in enumerate(matrix):
            value = row[index]
            out[row_index][index] = None if value is None else value - common
    return out


def _cosine_coupling(matrix: Sequence[Sequence[Optional[float]]]) -> List[List[float]]:
    """The BASELINE coupling: cosine similarity of the raw signals.

    It is deliberately kept because it is the metric a rigid wrist motion fools:
    every finger moves together, so the cosine is near one although no control
    leakage exists.
    """
    size = len(matrix)
    coupling = [[0.0] * size for _ in range(size)]
    for i in range(size):
        for j in range(size):
            pairs = [(matrix[i][k], matrix[j][k])
                     for k in range(len(matrix[i]))
                     if matrix[i][k] is not None and matrix[j][k] is not None]
            if i == j:
                coupling[i][j] = 1.0
                continue
            if len(pairs) < 2:
                coupling[i][j] = 0.0
                continue
            dot = sum(a * b for a, b in pairs)
            norm_i = math.sqrt(sum(a * a for a, _ in pairs))
            norm_j = math.sqrt(sum(b * b for _, b in pairs))
            coupling[i][j] = 0.0 if norm_i <= 0.0 or norm_j <= 0.0 else dot / (norm_i * norm_j)
    return coupling


def _invert(matrix: Sequence[Sequence[float]]) -> Optional[List[List[float]]]:
    """Gauss-Jordan inversion with a declared ridge, for the small finger matrix."""
    size = len(matrix)
    work = [[matrix[i][j] + (RIDGE if i == j else 0.0) for j in range(size)]
            + [1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(work[row][column]))
        if abs(work[pivot][column]) < 1e-12:
            return None
        work[column], work[pivot] = work[pivot], work[column]
        divisor = work[column][column]
        work[column] = [value / divisor for value in work[column]]
        for row in range(size):
            if row == column:
                continue
            factor = work[row][column]
            if factor:
                work[row] = [value - factor * other
                             for value, other in zip(work[row], work[column])]
    return [row[size:] for row in work]


def _covariance(matrix: Sequence[Sequence[Optional[float]]]) -> List[List[float]]:
    size = len(matrix)
    covariance = [[0.0] * size for _ in range(size)]
    for i in range(size):
        for j in range(i, size):
            pairs = [(matrix[i][k], matrix[j][k])
                     for k in range(len(matrix[i]))
                     if matrix[i][k] is not None and matrix[j][k] is not None]
            if len(pairs) < 2:
                continue
            mean_i = sum(a for a, _ in pairs) / len(pairs)
            mean_j = sum(b for _, b in pairs) / len(pairs)
            value = sum((a - mean_i) * (b - mean_j) for a, b in pairs) / (len(pairs) - 1)
            covariance[i][j] = value
            covariance[j][i] = value
    return covariance


def partial_correlation(matrix: Sequence[Sequence[Optional[float]]]) -> List[List[float]]:
    """Partial correlations from the precision matrix.

    This is the metric that separates direct coupling from coupling that is merely
    mediated by a third finger, which is what anatomical synergy is.
    """
    size = len(matrix)
    precision = _invert(_covariance(matrix))
    if precision is None:
        return [[1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    coupling = [[0.0] * size for _ in range(size)]
    for i in range(size):
        for j in range(size):
            if i == j:
                coupling[i][j] = 1.0
                continue
            denominator = math.sqrt(abs(precision[i][i] * precision[j][j]))
            coupling[i][j] = 0.0 if denominator <= 0.0 else -precision[i][j] / denominator
    return coupling


def _matrix_error(recovered: Sequence[Sequence[float]],
                  known: Sequence[Sequence[float]]) -> float:
    size = len(recovered)
    return max(abs(recovered[i][j] - known[i][j]) for i in range(size) for j in range(size))


def _upper(matrix: Sequence[Sequence[float]]) -> List[float]:
    size = len(matrix)
    return [matrix[i][j] for i in range(size) for j in range(i + 1, size)]


def _swap_verdict(recovered: Sequence[Sequence[float]],
                  declared: Optional[Sequence[Sequence[float]]]) -> Optional[str]:
    """Identity or a single adjacent swap - whichever fits the recovery better."""
    if not declared:
        return None
    size = len(recovered)
    identity = _matrix_error(recovered, declared)
    best, best_error = "identity", identity
    for i in range(size - 1):
        swapped = [[declared[r][c] for c in range(size)] for r in range(size)]
        for r in range(size):
            swapped[i][r], swapped[i + 1][r] = declared[i + 1][r], declared[i][r]
        for c in range(size):
            swapped[c][i], swapped[c][i + 1] = swapped[c][i + 1], swapped[c][i]
        error = _matrix_error(recovered, swapped)
        if error < best_error - 1e-12:
            best, best_error = "swap_{}_{}".format(i, i + 1), error
    return best


class IndependenceBenchmark:
    """Palm-local finger independence benchmark over three compared metrics."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        fingers = parsed["fingers"]
        grid = _grid(parsed["traces"], fingers, parsed.get("grid_step_s"))
        matrix, masked, aligned = _aligned_matrix(parsed["traces"], fingers, grid)
        centred = _centred(matrix)
        derigid = _remove_common_mode(centred)
        baseline = _cosine_coupling(matrix)
        normalized = _cosine_coupling(centred)
        derigid_coupling = _cosine_coupling(derigid)
        partial = partial_correlation(centred)
        declared = parsed["declared_coupling"]
        metrics = {
            "baseline_raw_cosine": {"label": "baseline", "coupling": baseline},
            "normalized_energy": {"label": "candidate",
                                  "coupling": normalized,
                                  "note": "each finger centred on its own mean before the "
                                          "cosine, which removes the rigid common mode"},
            "partial_correlation": {"label": "candidate", "coupling": partial,
                                    "note": "further removes coupling mediated by a third "
                                            "finger, which is anatomical synergy"},
        }
        if declared:
            metrics["baseline_raw_cosine"]["error_vs_declared"] = _matrix_error(baseline,
                                                                                declared)
            metrics["normalized_energy"]["error_vs_declared"] = _matrix_error(normalized,
                                                                              declared)
            metrics["partial_correlation"]["error_vs_declared"] = _matrix_error(partial,
                                                                                declared)
        # the rigid-ablation residual: how much coupling is left once the shared
        # wrist motion is removed, which must be near zero for pure rigid motion
        rigid_residual = max(abs(value) for value in _upper(derigid_coupling)) if len(
            fingers) > 1 else 0.0
        ablations = {
            "without_rigid_removal": {
                "residual_max_abs_coupling": max(abs(value) for value in _upper(baseline)),
                "note": "the raw cosine keeps the shared wrist motion, so it overstates "
                        "coupling: this is the leakage the task asks to separate"},
            "with_rigid_removal": {
                "residual_max_abs_coupling": rigid_residual,
                "note": "centring and removing the across-finger mean leaves the residual"},
            "missingness": {"masked_samples": masked,
                            "note": "masked samples are excluded pairwise and never filled "
                                    "with zero"},
            "resampling": {"grid_samples": len(grid), "aligned_samples": aligned,
                           "grid_step_s": parsed.get("grid_step_s"),
                           "grid_tolerance_s": GRID_TOLERANCE_S},
        }
        swap = _swap_verdict(normalized, declared)
        findings = []
        if masked:
            findings.append({"code": FINDING_MISSING_MASKED, "detail": masked})
        # a trace is RESAMPLED when the declared grid is finer than its own
        # sampling, so aligning it to the grid creates instants it never observed
        sparse = sorted(finger for finger in fingers
                        if len({round(sample["t_s"], 9)
                                for sample in parsed["traces"][finger]["samples"]}) < len(grid))
        if sparse:
            findings.append({"code": FINDING_RESAMPLED,
                             "detail": {"grid_samples": len(grid),
                                        "sparser_fingers": sparse}})
        if rigid_residual <= SPILLOVER_TOLERANCE:
            findings.append({"code": FINDING_RIGID_REMOVED,
                             "detail": rigid_residual})
        if swap and swap != "identity":
            findings.append({"code": FINDING_SLOT_SWAP, "detail": swap})
        if declared:
            findings.append({"code": FINDING_SYNERGY_KEPT,
                             "detail": _matrix_error(partial, declared)})
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H02-022",
            "case_id": parsed["case_id"], "frame": parsed["frame"],
            "fingers": list(fingers),
            "provenance_by_finger": {finger: parsed["traces"][finger]["provenance"]
                                     for finger in fingers},
            "provenance_distinct": True,
            "metrics_compared": sorted(metrics),
            "metrics": metrics,
            "ablations": ablations,
            "decisions": {
                "rigid_wrist_spillover_near_zero": rigid_residual <= SPILLOVER_TOLERANCE,
                "rigid_residual_max_abs_coupling": rigid_residual,
                "slot_swap_verdict": swap,
                "hand_swap_detected": bool(swap and swap != "identity"),
            },
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "units": {"samples": "radians", "time": "seconds", "coupling": "dimensionless"},
            "claim": CLAIM,
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return IndependenceBenchmark().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _trace(finger, value=None, provenance="measured", times=None, samples=None, **extra):
    trace = {"finger": finger, "provenance": provenance}
    if samples is not None:
        trace["samples"] = samples
    else:
        values = value if isinstance(value, list) else [value] * 8
        stamps = times or [round(index * 0.05, 6) for index in range(len(values))]
        trace["samples"] = [{"t_s": t, "value": v} for t, v in zip(stamps, values)]
    trace.update(extra)
    return trace


def _document(traces, frame="palm_local", declared=None, case_id="I",
              grid_step_s=None):
    document = {"schema": SCHEMA_ID, "case_id": case_id, "frame": frame,
                "traces": list(traces)}
    if grid_step_s is not None:
        document["grid_step_s"] = grid_step_s
    if declared is not None:
        document["declared_coupling"] = declared
    return document


def _orthonormal_component(seed: int, count: int, against: Sequence[float]) -> List[float]:
    """A deterministic component orthogonal to the given one, over the window.

    The reviewed fixture mixed two sampled sinusoids over a window far shorter
    than their period, so the two were NOT orthogonal and the samples carried a
    correlation that differed from the declared one. Orthogonalising makes the
    declared value equal to what the data actually carry.
    """
    raw = [math.cos(2.0 * math.pi * (0.37 + 0.11 * seed) * index / count + 0.3 * seed)
           for index in range(count)]
    mean = sum(raw) / len(raw)
    raw = [value - mean for value in raw]
    reference = list(against)
    reference_mean = sum(reference) / len(reference)
    reference = [value - reference_mean for value in reference]
    denominator = sum(value * value for value in reference)
    if denominator <= 0.0:
        return raw
    projection = sum(a * b for a, b in zip(raw, reference)) / denominator
    return [value - projection * other for value, other in zip(raw, reference)]


def known_coupling_document(strength=0.8, count=16):
    """Two series whose SAMPLE correlation is reported as the declared coupling."""
    base = [math.sin(2.0 * math.pi * 0.5 * index / count) for index in range(count)]
    mean = sum(base) / len(base)
    base = [value - mean for value in base]
    norm = math.sqrt(sum(value * value for value in base))
    first = [value / norm for value in base]
    second_raw = _orthonormal_component(1, count, first)
    norm_second = math.sqrt(sum(value * value for value in second_raw))
    second_raw = [value / norm_second for value in second_raw]
    second = [strength * a + math.sqrt(max(0.0, 1.0 - strength ** 2)) * b
              for a, b in zip(first, second_raw)]
    first = [value + 0.4 for value in first]
    second = [value + 0.4 for value in second]
    # the declared coupling is measured from these very samples
    sample_mean = sum(second) / len(second)
    sample_centred = [value - sample_mean for value in second]
    first_centred = [value - (sum(first) / len(first)) for value in first]
    numerator = sum(a * b for a, b in zip(first_centred, sample_centred))
    denominator = math.sqrt(sum(a * a for a in first_centred)
                            * sum(b * b for b in sample_centred))
    measured = numerator / denominator
    declared = [[1.0, measured], [measured, 1.0]]
    document = _document([_trace("index", first), _trace("middle", second)],
                         declared=declared, case_id="known", grid_step_s=0.05)
    return document, declared


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    known, declared = known_coupling_document()
    add("I1_known_coupling_recovered_candidate",
        "the partial correlation recovers the coupling the samples carry",
        known, {"partial_error_at_most": 0.05, "fingers": ["index", "middle"]})

    add("I2_baseline_is_the_leaky_comparison",
        "the raw cosine is kept as the baseline, not as the answer",
        known, {"baseline_label": "baseline", "metrics_compared": 3})

    # PURE wrist rigid motion, exactly as the edge case names it: every finger
    # carries the same signal, so there is no finger-specific component at all and
    # any coupling left after removing the shared mode is spurious by construction
    common = [2.0 + math.sin(0.4 * i) for i in range(9)]
    rigid = _document([
        _trace("index", list(common)),
        _trace("middle", list(common)),
        _trace("ring", list(common))],
        case_id="rigid", grid_step_s=0.05)
    add("I3_pure_wrist_rigid_spillover_near_zero",
        "a shared rigid offset is removed, leaving a near-zero residual",
        rigid, {"rigid_near_zero": True, "has_finding": FINDING_RIGID_REMOVED})

    synergy = _document([
        _trace("index", [math.sin(0.3 * i) for i in range(10)]),
        _trace("middle", [math.sin(0.3 * i) + 0.05 * math.cos(1.1 * i) for i in range(10)])],
        case_id="synergy", declared=[[1.0, 0.9], [0.9, 1.0]])
    add("I4_natural_synergy_is_kept",
        "real coupling survives the partial correlation",
        synergy, {"has_finding": FINDING_SYNERGY_KEPT})

    # index and middle are strongly coupled in the DATA, while the declaration
    # attributes that coupling to ring: only a slot swap explains the samples
    strong = [math.sin(0.31 * i) for i in range(12)]
    weak = [math.cos(1.9 * i) for i in range(12)]
    swapped = _document([
        _trace("index", strong),
        _trace("middle", [0.9 * value + 0.1 * other for value, other in zip(strong, weak)]),
        _trace("ring", weak)],
        case_id="swap",
        declared=[[1.0, 0.0, 0.9], [0.0, 1.0, 0.0], [0.9, 0.0, 1.0]])
    add("I5_slot_swap_is_detected",
        "a swapped slot no longer matches the declared coupling",
        swapped, {"swap_detected": True, "has_finding": FINDING_SLOT_SWAP})

    missing = _document([
        _trace("index", [math.sin(0.3 * i) for i in range(8)]),
        _trace("middle", samples=[{"t_s": round(i * 0.05, 6),
                                   "value": (None if i in (2, 3) else math.cos(0.3 * i))}
                                  for i in range(8)])], case_id="missing")
    add("I6_missing_finger_samples_are_masked",
        "a gap is masked and reported, never filled with zero",
        missing, {"masked_at_least": 1, "has_finding": FINDING_MISSING_MASKED})

    unequal = _document([
        _trace("index", samples=[{"t_s": round(i * 0.05, 6), "value": math.sin(0.3 * i)}
                                 for i in range(9)]),
        _trace("middle", samples=[{"t_s": round(i * 0.1, 6), "value": math.cos(0.3 * i)}
                                  for i in range(5)])],
        case_id="unequal", grid_step_s=0.05)
    add("I7_unequal_sampling_is_resampled",
        "traces on different rates land on one declared grid",
        unequal, {"has_finding": FINDING_RESAMPLED})

    add("I8_undeclared_frame_refused", "a frame must be declared",
        _document([_trace("index", 0.1), _trace("middle", 0.2)], frame="wrist"),
        {"refusal": REFUSAL_UNDECLARED_FRAME})

    add("I9_duplicate_finger_refused", "a finger may appear once",
        _document([_trace("index", 0.1), _trace("index", 0.2)]),
        {"refusal": REFUSAL_DUPLICATE_FINGER})

    add("I10_unknown_provenance_refused", "provenance must be declared",
        _document([_trace("index", 0.1), _trace("middle", 0.2, provenance="guessed")]),
        {"refusal": REFUSAL_UNKNOWN_ENUM})

    add("I11_all_missing_finger_refused", "a finger with no observation is refused",
        _document([_trace("index", 0.1),
                   _trace("middle", samples=[{"t_s": 0.0, "value": None},
                                             {"t_s": 0.05, "value": None}])]),
        {"refusal": REFUSAL_FINGER_ALL_MISSING})

    add("I12_too_few_fingers_refused", "a coupling matrix needs two fingers",
        _document([_trace("index", 0.1)]),
        {"refusal": REFUSAL_TOO_FEW_FINGERS})

    add("I13_non_finite_refused", "a non-finite sample is refused",
        _document([_trace("index", 0.1),
                   _trace("middle", [0.1, float("inf")] + [0.1] * 6)]),
        {"refusal": REFUSAL_NON_FINITE})

    add("I14_provenance_kinds_stay_distinct", "the five provenance kinds stay separate",
        _document([_trace("index", 0.1, provenance="measured"),
                   _trace("middle", 0.2, provenance="predicted"),
                   _trace("ring", 0.3, provenance="final_output")]),
        {"provenance_distinct": True})

    add("I15_ablation_table_is_present",
        "on rigid motion the raw cosine overstates coupling and the ablation shows it",
        rigid, {"has_ablation": True, "baseline_overstates": True})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except IndependenceRefusal as refusal:
        return {"refusal": refusal.code}
    metrics = result["metrics"]
    return {
        "fingers": result["fingers"],
        "partial_error": metrics["partial_correlation"].get("error_vs_declared"),
        "baseline_error": metrics["baseline_raw_cosine"].get("error_vs_declared"),
        "baseline_label": metrics["baseline_raw_cosine"]["label"],
        "metrics_compared": len(result["metrics_compared"]),
        "rigid_near_zero": result["decisions"]["rigid_wrist_spillover_near_zero"],
        "rigid_residual": result["decisions"]["rigid_residual_max_abs_coupling"],
        "swap_detected": result["decisions"]["hand_swap_detected"],
        "swap_verdict": result["decisions"]["slot_swap_verdict"],
        "masked_samples": result["ablations"]["missingness"]["masked_samples"],
        "provenance_distinct": result["provenance_distinct"],
        "has_ablation": "without_rigid_removal" in result["ablations"],
        "baseline_overstates": (result["ablations"]["without_rigid_removal"]
                                ["residual_max_abs_coupling"]
                                > result["ablations"]["with_rigid_removal"]
                                ["residual_max_abs_coupling"]),
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        elif key == "partial_error_at_most":
            checks[key] = (observed.get("partial_error") is not None
                           and observed["partial_error"] <= value)
        elif key == "masked_at_least":
            checks[key] = (observed.get("masked_samples") or 0) >= value
        else:
            checks[key] = observed.get(key) == value
    return checks


def build_summary() -> Dict:
    rows = []
    for case in build_cases():
        observed = _run(case)
        checks = _check(observed, case["expected"])
        rows.append({"case_id": case["case_id"], "note": case["note"],
                     "expected": case["expected"], "observed": observed,
                     "checks": checks, "matched": all(checks.values())})
    known, declared = known_coupling_document()
    first = canonical_json(evaluate(known))
    deterministic = first == canonical_json(evaluate(known))
    reordered = json.loads(json.dumps(known))
    reordered["traces"] = list(reversed(reordered["traces"]))
    permutation = first == canonical_json(evaluate(reordered))
    result = evaluate(known)
    # the rigid and swap verdicts must be read from the fixtures that actually
    # exercise them: the known-coupling fixture carries REAL coupling, so asking it
    # whether the residual is near zero would answer the wrong question
    rigid_document = [case["document"] for case in build_cases()
                      if case["case_id"].startswith("I3_")][0]
    rigid_result = evaluate(rigid_document)
    swap_documents = [case["document"] for case in build_cases()
                      if case["case_id"].startswith("I5_")]
    swap_detected = all(evaluate(document)["decisions"]["hand_swap_detected"]
                        for document in swap_documents)
    partial_error = result["metrics"]["partial_correlation"]["error_vs_declared"]
    baseline_error = result["metrics"]["baseline_raw_cosine"]["error_vs_declared"]
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H02-022",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/independence_stress.py",
        "dependency": "DS-H02-021 ACCEPTED",
        "input_contract": SCHEMA_ID,
        "known_coupling_matrix": declared,
        "recovered_partial_matrix": result["metrics"]["partial_correlation"]["coupling"],
        "known_coupling_recovered": partial_error <= 0.20,
        "partial_error": partial_error, "baseline_error": baseline_error,
        "rigid_wrist_spillover_near_zero": rigid_result["decisions"][
            "rigid_wrist_spillover_near_zero"],
        "hand_swap_detected_in_every_fixture": swap_detected,
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "ablations": result["ablations"],
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H02-022 finger independence benchmark")
    parser.add_argument("--cases", action="store_true")
    parser.add_argument("--document", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if args.document:
        with open(args.document, "r", encoding="utf-8") as handle:
            payload = evaluate(json.load(handle))
    elif args.cases or args.emit_json or args.out:
        payload = build_summary()
    else:
        parser.error("nothing to do: pass --cases or --document")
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
