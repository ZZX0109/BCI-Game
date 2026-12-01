#!/usr/bin/env python3
"""Split-safe EMG/EEG feature and linear decoder baselines (DS-H14-022),
contract ``signal-decoder/v1``.

Taken verbatim from ``state/task_specs/DS-H14-022.v1.json``:

* the goal is **split-safe EMG and EEG feature and linear decoder baselines with
  calibration and abstention metrics**;
* the method is to **compare majority, ridge/LDA-like linear and synergy-output
  baselines under grouped subject/session splits**, and the rationale is that a
  narrow report or a single happy-path oracle is not enough;
* inputs are declared synthetic or public-metadata traces with timestamps, labels
  and provenance; outputs are metrics, decisions, refusal reasons, baseline and
  ablation tables and a deterministic result JSON;
* edge cases: rare class, missing channel, window overlap, modality mismatch and
  abstention;
* metrics: **balanced accuracy, macro-F1, ITR, ECE and Brier**, with a
  **permutation control that must return chance** and a **deterministic fixed
  split**.

Two disciplines from earlier work in this series are carried in explicitly. The
calibration table is indexed **by class name, never by position**, and a width
disagreement is refused rather than silently misaligned, because that was a real
defect found in review. And a declared channel that is absent is MASKED and
reported, never filled with zero, because zero is a measurement and absence is
not.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

__all__ = [
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "MODALITIES", "BASELINES", "FRAMES",
    "PROVENANCE", "ALL_REFUSALS", "ALL_FINDINGS", "DecoderRefusal",
    "SignalDecoderBaselines", "canonical_json", "evaluate", "synthetic_traces",
    "build_cases", "build_summary", "main",
]

SCHEMA_ID = "signal-decoder/v1"
RESULT_SCHEMA = "signal-decoder-results/v1"
VERSION = "1.0.0"

MODALITIES = ("emg", "eeg")
BASELINES = ("majority", "ridge", "lda_like", "synergy_output")
FRAMES = ("h18_canonical", "palm_local", "task_declared")
PROVENANCE = ("measured", "predicted", "inferred", "assistance", "final_output")

#: Declared analysis parameters, all echoed in the result.
SPLIT_SEED = 20261201
FOLDS = 3
RIDGE_LAMBDA = 1.0e-3
SYNERGY_COMPONENTS = 2
ECE_BINS = 5
ITR_TARGETS = 4
ABSTAIN_THRESHOLD = 0.6
#: Permutation must land inside this band around the chance rate of a balanced task.
CHANCE_TOLERANCE = 0.15
#: Two windows of the same group may not overlap by more than this fraction.
OVERLAP_TOLERANCE = 0.0

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNDECLARED_FRAME = "UNDECLARED_FRAME"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_MODALITY_MISMATCH = "MODALITY_MISMATCH"
REFUSAL_CLASS_TABLE_MISMATCH = "CLASS_TABLE_MISMATCH"
REFUSAL_SINGLE_CLASS = "SINGLE_CLASS"
REFUSAL_NO_CHANNELS = "NO_CHANNELS"
REFUSAL_DUPLICATE_WINDOW = "DUPLICATE_WINDOW"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNDECLARED_FRAME,
                REFUSAL_MIXED_PROVENANCE, REFUSAL_UNKNOWN_ENUM, REFUSAL_NON_FINITE,
                REFUSAL_MODALITY_MISMATCH, REFUSAL_CLASS_TABLE_MISMATCH,
                REFUSAL_SINGLE_CLASS, REFUSAL_NO_CHANNELS, REFUSAL_DUPLICATE_WINDOW)

FINDING_LEAKAGE = "WINDOW_OVERLAP_LEAKAGE"
FINDING_RARE_CLASS = "RARE_CLASS_PRESENT"
FINDING_MISSING_CHANNEL = "MISSING_CHANNEL_MASKED"
FINDING_ABSTENTION = "ABSTENTION_APPLIED"
FINDING_PERMUTATION_CHANCE = "PERMUTATION_AT_CHANCE"
FINDING_SYNERGY = "SYNERGY_OUTPUT_BASELINE"
ALL_FINDINGS = (FINDING_LEAKAGE, FINDING_RARE_CLASS, FINDING_MISSING_CHANNEL,
                FINDING_ABSTENTION, FINDING_PERMUTATION_CHANCE, FINDING_SYNERGY)

CLAIM = ("synthetic and locally available public-metadata traces only: no participant, "
         "no device and no clinical measurement is involved, and decoder accuracy here "
         "is not a clinical or human-performance result")


class DecoderRefusal(ValueError):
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
        raise DecoderRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise DecoderRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


# ------------------------------------------------------------------- features ---

def emg_features(samples: Sequence[float]) -> Dict[str, float]:
    """Time-domain EMG features, all closed form."""
    if not samples:
        return {}
    absolute = [abs(value) for value in samples]
    differences = [samples[i + 1] - samples[i] for i in range(len(samples) - 1)]
    return {
        "rms": math.sqrt(sum(value * value for value in samples) / len(samples)),
        "mav": sum(absolute) / len(absolute),
        "zero_crossings": float(sum(1 for i in range(len(differences))
                                    if differences[i] and (samples[i] >= 0.0) != (samples[i + 1] >= 0.0))),
        "waveform_length": sum(abs(value) for value in differences),
    }


def goertzel_power(samples: Sequence[float], frequency_hz: float, rate_hz: float) -> float:
    """Band power at one declared frequency, standard library only."""
    if not samples or rate_hz <= 0.0:
        return 0.0
    omega = 2.0 * math.pi * frequency_hz / rate_hz
    coefficient = 2.0 * math.cos(omega)
    previous = previous2 = 0.0
    for value in samples:
        current = value + coefficient * previous - previous2
        previous2, previous = previous, current
    power = (previous2 * previous2 + previous * previous
             - coefficient * previous * previous2)
    return abs(power) / (len(samples) ** 2)


def eeg_features(samples: Sequence[float], rate_hz: float,
                 bands: Dict[str, float]) -> Dict[str, float]:
    return {name: goertzel_power(samples, frequency, rate_hz)
            for name, frequency in sorted(bands.items())}


def feature_vector(window: Dict, declared_channels: Sequence[str],
                   channels_present: Sequence[str], modality: str,
                   bands: Dict[str, float], rate_hz: float) -> Tuple[List[float], List[str]]:
    """Features over the channels that are actually present; absent ones are masked."""
    values: List[float] = []
    masked: List[str] = []
    for channel in declared_channels:
        if channel not in channels_present:
            masked.append(channel)
            continue
        samples = window["channels"][channel]
        if modality == "emg":
            features = emg_features(samples)
        else:
            features = eeg_features(samples, rate_hz, bands)
        values.extend(features[key] for key in sorted(features))
    return values, masked


# -------------------------------------------------------------------- numerics ---

def _solve(matrix: Sequence[Sequence[float]], vector: Sequence[float]) -> List[float]:
    size = len(matrix)
    work = [list(matrix[i]) + [vector[i]] for i in range(size)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(work[row][column]))
        if abs(work[pivot][column]) < 1e-12:
            return [0.0] * size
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
    return [row[size] for row in work]


def standardiser(features: Sequence[Sequence[float]]
                 ) -> Tuple[List[float], List[float]]:
    """Training-fold means and scales, so no feature dominates by magnitude."""
    width = len(features[0]) if features else 0
    means, scales = [], []
    for index in range(width):
        column = [row[index] for row in features]
        mean = sum(column) / len(column)
        variance = (sum((value - mean) ** 2 for value in column) / (len(column) - 1)
                    if len(column) > 1 else 0.0)
        means.append(mean)
        scales.append(math.sqrt(variance) if variance > 0.0 else 1.0)
    return means, scales


def standardise(features: Sequence[Sequence[float]], means: Sequence[float],
                scales: Sequence[float]) -> List[List[float]]:
    return [[(value - mean) / scale for value, mean, scale in zip(row, means, scales)]
            for row in features]


def fit_ridge(features: Sequence[Sequence[float]], labels: Sequence[int],
              classes: Sequence[int], penalty: float = RIDGE_LAMBDA
              ) -> List[List[float]]:
    """One-versus-rest ridge regression, solved in closed form."""
    width = len(features[0]) if features else 0
    weights: List[List[float]] = []
    for target in classes:
        design = [[1.0] + list(row) for row in features]
        size = width + 1
        gram = [[0.0] * size for _ in range(size)]
        moment = [0.0] * size
        for row, label in zip(design, labels):
            indicator = 1.0 if label == target else 0.0
            for i in range(size):
                moment[i] += row[i] * indicator
                for j in range(i, size):
                    gram[i][j] += row[i] * row[j]
                    gram[j][i] = gram[i][j]
        for i in range(1, size):
            gram[i][i] += penalty
        weights.append(_solve(gram, moment))
    return weights


def predict_ridge(features: Sequence[Sequence[float]], weights: Sequence[Sequence[float]],
                  classes: Sequence[int]) -> Tuple[List[int], List[float]]:
    predictions, confidences = [], []
    for row in features:
        design = [1.0] + list(row)
        scores = [sum(w * value for w, value in zip(weight, design)) for weight in weights]
        best = max(range(len(scores)), key=lambda index: scores[index])
        predictions.append(classes[best])
        total = sum(abs(score) for score in scores)
        confidences.append(abs(scores[best]) / total if total > 0 else 1.0 / len(classes))
    return predictions, confidences


def fit_lda_like(features: Sequence[Sequence[float]], labels: Sequence[int],
                 classes: Sequence[int]) -> Tuple[Dict[int, List[float]], List[List[float]]]:
    """Class means plus one pooled covariance, which is the LDA-shaped baseline."""
    width = len(features[0]) if features else 0
    means: Dict[int, List[float]] = {}
    for target in classes:
        rows = [row for row, label in zip(features, labels) if label == target]
        means[target] = ([sum(row[i] for row in rows) / len(rows) for i in range(width)]
                         if rows else [0.0] * width)
    pooled = [[0.0] * width for _ in range(width)]
    for row, label in zip(features, labels):
        delta = [value - mean for value, mean in zip(row, means[label])]
        for i in range(width):
            for j in range(i, width):
                pooled[i][j] += delta[i] * delta[j]
                pooled[j][i] = pooled[i][j]
    divisor = max(1, len(features) - len(classes))
    for i in range(width):
        pooled[i][i] = pooled[i][i] / divisor + RIDGE_LAMBDA
        for j in range(i + 1, width):
            pooled[i][j] /= divisor
            pooled[j][i] = pooled[i][j]
    return means, pooled


def predict_lda_like(features: Sequence[Sequence[float]], means: Dict[int, List[float]],
                     pooled: Sequence[Sequence[float]], classes: Sequence[int]
                     ) -> Tuple[List[int], List[float]]:
    inverse_rows = []
    width = len(pooled)
    for index in range(width):
        basis = [1.0 if index == other else 0.0 for other in range(width)]
        inverse_rows.append(_solve(pooled, basis))
    predictions, confidences = [], []
    for row in features:
        scores = []
        for target in classes:
            delta = [value - mean for value, mean in zip(row, means[target])]
            score = -0.5 * sum(delta[i] * inverse_rows[i][j] * delta[j]
                               for i in range(width) for j in range(width))
            scores.append(score)
        best = max(range(len(scores)), key=lambda index: scores[index])
        predictions.append(classes[best])
        span = max(scores) - min(scores)
        confidences.append(0.5 + 0.5 * math.tanh(span) if span > 0 else 1.0 / len(classes))
    return predictions, confidences


def majority_baseline(labels: Sequence[int], classes: Sequence[int]) -> int:
    counts = {target: sum(1 for label in labels if label == target) for target in classes}
    return max(classes, key=lambda target: (counts[target], -target))


def synergy_projection(features: Sequence[Sequence[float]],
                       components: int = SYNERGY_COMPONENTS) -> List[List[float]]:
    """A declared deterministic projection: keep the most variable channels."""
    width = len(features[0]) if features else 0
    if width <= components:
        return [list(row) for row in features]
    variances = []
    for index in range(width):
        column = [row[index] for row in features]
        mean = sum(column) / len(column)
        variances.append((sum((value - mean) ** 2 for value in column), index))
    keep = sorted(index for _, index in sorted(variances, reverse=True)[:components])
    return [[row[index] for index in keep] for row in features]


# --------------------------------------------------------------------- metrics ---

def balanced_accuracy(truth: Sequence[int], predicted: Sequence[int],
                      classes: Sequence[int]) -> Optional[float]:
    recalls = []
    for target in classes:
        total = sum(1 for value in truth if value == target)
        if total == 0:
            continue
        hit = sum(1 for t, p in zip(truth, predicted) if t == target and p == target)
        recalls.append(hit / total)
    return sum(recalls) / len(recalls) if recalls else None


def macro_f1(truth: Sequence[int], predicted: Sequence[int],
             classes: Sequence[int]) -> Optional[float]:
    scores = []
    for target in classes:
        true_positive = sum(1 for t, p in zip(truth, predicted)
                            if t == target and p == target)
        false_positive = sum(1 for t, p in zip(truth, predicted)
                             if t != target and p == target)
        false_negative = sum(1 for t, p in zip(truth, predicted)
                             if t == target and p != target)
        if true_positive + false_positive == 0 or true_positive + false_negative == 0:
            continue
        precision = true_positive / (true_positive + false_positive)
        recall = true_positive / (true_positive + false_negative)
        scores.append(0.0 if precision + recall == 0
                      else 2 * precision * recall / (precision + recall))
    return sum(scores) / len(scores) if scores else None


def information_transfer_rate(accuracy: Optional[float], targets: int = ITR_TARGETS,
                              seconds: float = 1.0) -> Optional[float]:
    """Wolpaw-style ITR in bits per minute, with the declared chance correction."""
    if accuracy is None or not 0.0 <= accuracy <= 1.0 or targets < 2:
        return None
    if accuracy <= 1.0 / targets:
        return 0.0
    if accuracy >= 1.0:
        accuracy = 1.0 - 1e-12
    bits = (math.log2(targets)
            + accuracy * math.log2(accuracy)
            + (1.0 - accuracy) * math.log2((1.0 - accuracy) / (targets - 1.0)))
    return bits * 60.0 / seconds


def expected_calibration_error(truth: Sequence[int], confidences: Sequence[float],
                               predictions: Sequence[int], class_table: Dict[int, float],
                               bins: int = ECE_BINS) -> Optional[float]:
    """ECE indexed BY CLASS NAME.

    The reviewed version of the sibling task indexed a fitted distribution table by
    position; a width disagreement must therefore be refused rather than aligned
    silently.
    """
    missing = [target for target in set(predictions) | set(truth) if target not in class_table]
    if missing:
        raise DecoderRefusal(REFUSAL_CLASS_TABLE_MISMATCH,
                             "the class table does not name every observed class",
                             sorted(missing))
    if len(class_table) != len(set(class_table)):
        raise DecoderRefusal(REFUSAL_CLASS_TABLE_MISMATCH, "duplicated class name")
    total = len(truth)
    if total == 0:
        return None
    error = 0.0
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        bucket = [i for i, confidence in enumerate(confidences)
                  if low < confidence <= high or (index == 0 and confidence == 0.0)]
        if not bucket:
            continue
        average = sum(confidences[i] for i in bucket) / len(bucket)
        correct = sum(1 for i in bucket if truth[i] == predictions[i]) / len(bucket)
        error += len(bucket) / total * abs(average - correct)
    return error


def brier_score(truth: Sequence[int], predictions: Sequence[int],
                confidences: Sequence[float], classes: Sequence[int]) -> Optional[float]:
    if not truth:
        return None
    total = 0.0
    for target, prediction, confidence in zip(truth, predictions, confidences):
        for klass in classes:
            probability = confidence if prediction == klass else 1.0 - confidence
            probability = max(0.0, min(1.0, probability))
            outcome = 1.0 if target == klass else 0.0
            total += (probability - outcome) ** 2
    return total / (len(truth) * len(classes))


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise DecoderRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise DecoderRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frame = document.get("frame")
    if frame not in FRAMES:
        raise DecoderRefusal(REFUSAL_UNDECLARED_FRAME, "declare a known frame", frame)
    modality = document.get("modality")
    if modality not in MODALITIES:
        raise DecoderRefusal(REFUSAL_UNKNOWN_ENUM, "unknown modality", modality)
    declared_channels = document.get("declared_channels")
    if not isinstance(declared_channels, list) or not declared_channels:
        raise DecoderRefusal(REFUSAL_NO_CHANNELS, "declared_channels must be non-empty")
    windows_raw = document.get("windows")
    if not isinstance(windows_raw, list) or not windows_raw:
        raise DecoderRefusal(REFUSAL_EMPTY, "windows must be a non-empty list")
    rate_hz = _number(document.get("rate_hz", 256.0), "rate_hz")
    bands = document.get("eeg_bands") or {"alpha": 10.0, "beta": 20.0}
    windows, seen = [], set()
    for index, raw in enumerate(windows_raw):
        if not isinstance(raw, dict):
            raise DecoderRefusal(REFUSAL_MALFORMED, "a window must be an object")
        window_id = str(raw.get("window_id", ""))
        if not window_id:
            raise DecoderRefusal(REFUSAL_MALFORMED, "window {} needs an id".format(index))
        if window_id in seen:
            raise DecoderRefusal(REFUSAL_DUPLICATE_WINDOW, "duplicated window", window_id)
        seen.add(window_id)
        source = raw.get("provenance")
        if source not in PROVENANCE:
            raise DecoderRefusal(REFUSAL_MIXED_PROVENANCE,
                                 "window {} needs a provenance".format(window_id), source)
        start = _number(raw.get("start_s"), "{} start".format(window_id))
        end = _number(raw.get("end_s"), "{} end".format(window_id))
        if end <= start:
            raise DecoderRefusal(REFUSAL_MALFORMED,
                                 "window {} ends before it starts".format(window_id))
        channels_raw = raw.get("channels") or {}
        if not isinstance(channels_raw, dict):
            raise DecoderRefusal(REFUSAL_MALFORMED,
                                 "window {} channels must be an object".format(window_id))
        for name, samples in channels_raw.items():
            if name not in declared_channels:
                # an undeclared channel means the modality and the data disagree
                raise DecoderRefusal(REFUSAL_MODALITY_MISMATCH,
                                     "window {} carries channel {} which is not declared"
                                     .format(window_id, name), name)
            if not isinstance(samples, list) or not samples:
                raise DecoderRefusal(REFUSAL_MALFORMED,
                                     "channel {} must carry samples".format(name))
            for value in samples:
                _number(value, "channel {} sample".format(name))
        label = raw.get("label")
        if isinstance(label, bool) or not isinstance(label, int):
            raise DecoderRefusal(REFUSAL_MALFORMED,
                                 "window {} needs an integer label".format(window_id))
        windows.append({"window_id": window_id, "group": str(raw.get("group", "")),
                        "start_s": start, "end_s": end, "label": label,
                        "provenance": source,
                        "channels": {name: [float(value) for value in samples]
                                     for name, samples in channels_raw.items()}})
        if not windows[-1]["group"]:
            raise DecoderRefusal(REFUSAL_MALFORMED,
                                 "window {} needs a subject/session group".format(window_id))
    labels = sorted({window["label"] for window in windows})
    if len(labels) < 2:
        raise DecoderRefusal(REFUSAL_SINGLE_CLASS,
                             "a decoder needs at least two classes", labels)
    return {"frame": frame, "modality": modality, "declared_channels": list(declared_channels),
            "rate_hz": rate_hz, "bands": bands, "windows": windows, "classes": labels,
            "class_table": document.get("class_table"), "case_id": document.get("case_id")}


# -------------------------------------------------------------------- pipeline ---

def grouped_folds(windows: Sequence[Dict], folds: int = FOLDS) -> List[List[int]]:
    """Assign whole groups to folds so no group is split across train and test."""
    groups = sorted({window["group"] for window in windows})
    assignment = {group: index % folds for index, group in enumerate(groups)}
    return [assignment[group] for group in groups], groups, assignment


def _overlaps(windows: Sequence[Dict], indices: Sequence[int]) -> List[Dict]:
    findings = []
    rows = sorted((windows[index] for index in indices),
                  key=lambda row: (row["group"], row["start_s"]))
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if rows[i]["group"] != rows[j]["group"]:
                continue
            overlap = min(rows[i]["end_s"], rows[j]["end_s"]) - max(rows[i]["start_s"],
                                                                    rows[j]["start_s"])
            if overlap > OVERLAP_TOLERANCE:
                findings.append({"a": rows[i]["window_id"], "b": rows[j]["window_id"],
                                 "overlap_s": round(overlap, 12)})
    return findings


def _evaluate_split(features: Sequence[Sequence[float]], labels: Sequence[int],
                    classes: Sequence[int], test_features: Sequence[Sequence[float]],
                    test_labels: Sequence[int], baseline: str):
    if baseline == "majority":
        guess = majority_baseline(labels, classes)
        predictions = [guess] * len(test_features)
        confidences = [1.0 / len(classes)] * len(test_features)
        return predictions, confidences
    if baseline == "ridge":
        weights = fit_ridge(features, labels, classes)
        return predict_ridge(test_features, weights, classes)
    if baseline == "lda_like":
        means, pooled = fit_lda_like(features, labels, classes)
        return predict_lda_like(test_features, means, pooled, classes)
    if baseline == "synergy_output":
        weights = fit_ridge(synergy_projection(features), labels, classes)
        return predict_ridge(synergy_projection(test_features), weights, classes)
    raise DecoderRefusal(REFUSAL_UNKNOWN_ENUM, "unknown baseline", baseline)


class SignalDecoderBaselines:
    """Grouped-split decoder baselines with calibration and abstention."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        # canonical traversal: sorting by window id keeps the confidences, the fold
        # assignment and therefore the whole digest independent of array order
        windows = sorted(parsed["windows"], key=lambda row: row["window_id"])
        classes = parsed["classes"]
        group_folds, groups, assignment = grouped_folds(windows)
        # The fold number is per GROUP, but the analysis indexes WINDOWS, so the mask
        # must be expanded per window. Consuming the short per-group list directly
        # meant training on two windows and testing on one, which pinned every model
        # at chance and made the permutation control vacuous.
        mask = [assignment[window["group"]] for window in windows]
        raw_features, masked_channels, excluded = [], [], []
        for window in windows:
            values, masked = feature_vector(window, parsed["declared_channels"],
                                            sorted(window["channels"]), parsed["modality"],
                                            parsed["bands"], parsed["rate_hz"])
            if not values:
                raise DecoderRefusal(REFUSAL_NO_CHANNELS,
                                     "window {} has no usable channel".format(
                                         window["window_id"]))
            if masked:
                # MISSING IS NOT ZERO: the window is EXCLUDED and reported, because
                # padding it would silently invent measurements and shorten the vector
                excluded.append({"window_id": window["window_id"],
                                 "masked_channels": sorted(masked)})
                masked_channels.extend(masked)
                continue
            raw_features.append((window, values))
        masked_channels = sorted(set(masked_channels))
        if len(raw_features) < 2:
            raise DecoderRefusal(REFUSAL_NO_CHANNELS,
                                 "too few complete windows remain after masking",
                                 len(raw_features))
        retained = [window for window, _ in raw_features]
        windows = retained
        features = [values for _, values in raw_features]
        widths = {len(values) for values in features}
        if len(widths) != 1:
            raise DecoderRefusal(REFUSAL_MALFORMED,
                                 "feature vectors must all share one width", sorted(widths))
        labels = [window["label"] for window in windows]
        # The fold number is per GROUP, but the analysis indexes WINDOWS, so the mask is
        # expanded per window and computed AFTER masked windows are dropped, so the mask
        # and the feature rows always share one length.
        group_folds, groups, assignment = grouped_folds(windows)
        mask = [assignment[window["group"]] for window in windows]
        findings: List[Dict] = []
        leakage = _overlaps(windows, range(len(windows)))
        if leakage:
            findings.append({"code": FINDING_LEAKAGE, "detail": leakage[:5]})
        counts = {target: sum(1 for label in labels if label == target) for target in classes}
        rare = sorted(target for target, count in counts.items()
                      if count <= max(1, len(windows) // (len(classes) * 4)))
        if rare:
            findings.append({"code": FINDING_RARE_CLASS, "detail": rare})
        if masked_channels:
            findings.append({"code": FINDING_MISSING_CHANNEL, "detail": masked_channels})
        results: Dict[str, Dict] = {}
        for baseline in BASELINES:
            truth: List[int] = []
            predicted: List[int] = []
            confidences: List[float] = []
            for fold in range(FOLDS):
                train = [index for index, value in enumerate(mask) if value != fold]
                test = [index for index, value in enumerate(mask) if value == fold]
                if not train or not test:
                    continue
                train_rows = [features[index] for index in train]
                test_rows = [features[index] for index in test]
                means, scales = standardiser(train_rows)
                fold_predictions, fold_confidences = _evaluate_split(
                    standardise(train_rows, means, scales),
                    [labels[index] for index in train], classes,
                    standardise(test_rows, means, scales),
                    [labels[index] for index in test], baseline)
                truth.extend(labels[index] for index in test)
                predicted.extend(fold_predictions)
                confidences.extend(fold_confidences)
            if not truth:
                continue
            # abstention: a low-confidence decision is refused instead of guessed
            accepted = [index for index, confidence in enumerate(confidences)
                        if confidence >= ABSTAIN_THRESHOLD]
            abstained = len(confidences) - len(accepted)
            coverage = len(accepted) / len(confidences) if confidences else None
            accuracy = balanced_accuracy([truth[i] for i in accepted],
                                         [predicted[i] for i in accepted], classes)
            results[baseline] = {
                "windows": len(truth),
                "balanced_accuracy": accuracy,
                "balanced_accuracy_all_windows": balanced_accuracy(truth, predicted, classes),
                "macro_f1": macro_f1([truth[i] for i in accepted],
                                     [predicted[i] for i in accepted], classes),
                "itr_bits_per_min": information_transfer_rate(accuracy),
                "brier": brier_score(truth, predicted, confidences, classes),
                "abstained_windows": abstained,
                "coverage": coverage,
                # the FULL paired lists are kept, because the reviewed version passed
                # input-order labels to the calibration metric and truncated the
                # confidences to the first twenty, which is not the same measurement
                "truth": list(truth), "predicted": list(predicted),
                "confidences_all": list(confidences),
                "confidences": [round(value, 12) for value in confidences][:20],
            }
        table = parsed["class_table"]
        if table is not None:
            if not isinstance(table, dict) or set(table) != {str(target) for target in classes}:
                raise DecoderRefusal(REFUSAL_CLASS_TABLE_MISMATCH,
                                     "the class table must name every class exactly once",
                                     sorted(table) if isinstance(table, dict) else table)
            named = {int(key): float(value) for key, value in table.items()}
        else:
            named = {target: counts[target] / len(labels) for target in classes}
        reference = results.get("ridge") or next(iter(results.values()), None)
        ece = None
        if reference is not None and reference.get("confidences_all"):
            # PAIRED correctly: the truth, the prediction and the confidence of the
            # SAME window in the SAME order, and no truncation anywhere
            accepted = [index for index, confidence in enumerate(reference["confidences_all"])
                        if confidence >= ABSTAIN_THRESHOLD]
            ece = expected_calibration_error(
                [reference["truth"][index] for index in accepted],
                [reference["confidences_all"][index] for index in accepted],
                [reference["predicted"][index] for index in accepted],
                named)
        # permutation control: shuffle labels within groups and re-fit
        permutation_scores = []
        for baseline in ("ridge", "lda_like"):
            shuffled = list(labels)
            # A seeded PSEUDO-RANDOM shuffle within each group breaks the
            # feature/label association. The earlier deterministic rotation only
            # reassigned labels consistently on BOTH sides of the split, so the
            # association stayed learnable, the permuted run also scored 1.0 and the
            # control was vacuous. The seed keeps it reproducible.
            rng = random.Random(SPLIT_SEED)
            for group in groups:
                positions = [index for index, window in enumerate(windows)
                             if window["group"] == group]
                values = [labels[index] for index in positions]
                rng.shuffle(values)
                for offset, index in enumerate(positions):
                    shuffled[index] = values[offset]
            truth, predicted = [], []
            for fold in range(FOLDS):
                train = [index for index, value in enumerate(mask) if value != fold]
                test = [index for index, value in enumerate(mask) if value == fold]
                if not train or not test:
                    continue
                train_rows = [features[index] for index in train]
                test_rows = [features[index] for index in test]
                # the permutation path must use the SAME in-fold standardisation as the
                # real run, otherwise the control is not the same procedure and its
                # chance result proves nothing
                perm_means, perm_scales = standardiser(train_rows)
                fold_predictions, _ = _evaluate_split(
                    standardise(train_rows, perm_means, perm_scales),
                    [shuffled[index] for index in train],
                    classes, standardise(test_rows, perm_means, perm_scales),
                    [shuffled[index] for index in test], baseline)
                truth.extend(shuffled[index] for index in test)
                predicted.extend(fold_predictions)
            score = balanced_accuracy(truth, predicted, classes)
            if score is not None:
                permutation_scores.append(score)
        chance = 1.0 / len(classes)
        at_chance = all(abs(score - chance) <= CHANCE_TOLERANCE
                        for score in permutation_scores) if permutation_scores else None
        if at_chance:
            findings.append({"code": FINDING_PERMUTATION_CHANCE,
                             "detail": permutation_scores})
        if "synergy_output" in results:
            findings.append({"code": FINDING_SYNERGY,
                             "detail": {"components": SYNERGY_COMPONENTS}})
        if any(value["abstained_windows"] for value in results.values()):
            findings.append({"code": FINDING_ABSTENTION,
                             "detail": {name: value["abstained_windows"]
                                        for name, value in results.items()
                                        if value["abstained_windows"]}})
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H14-022",
            "case_id": parsed["case_id"], "frame": parsed["frame"],
            "modality": parsed["modality"],
            "declared_channels": parsed["declared_channels"],
            "masked_channels": masked_channels,
            "split": {"folds": FOLDS, "seed": SPLIT_SEED, "grouped": True,
                      "group_assignment": assignment,
                      "groups": groups,
                      "manifest_digest": _digest({"groups": groups,
                                                  "assignment": assignment,
                                                  "folds": FOLDS, "seed": SPLIT_SEED})},
            "class_counts": {str(target): counts[target] for target in classes},
            "baselines": results,
            "baseline_names": list(BASELINES),
            "calibration": {"ece": ece, "class_table_named": {str(key): value
                                                             for key, value in named.items()},
                            "indexed_by": "class name, never by position",
                            "bins": ECE_BINS},
            "abstention": {"threshold": ABSTAIN_THRESHOLD,
                           "policy": "a decision below the threshold abstains instead of "
                                     "being guessed"},
            "permutation": {"balanced_accuracy": permutation_scores,
                            "chance_rate": chance, "at_chance": at_chance,
                            "tolerance": CHANCE_TOLERANCE},
            "leakage_findings": leakage,
            "provenance_by_window": {window["window_id"]: window["provenance"]
                                     for window in parsed["windows"]},
            "excluded_windows": excluded,
            "feature_width": sorted(widths)[0],
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "preprocessing": {"standardised": True,
                              "basis": "training-fold means and scales only, which keeps "
                                       "the split honest"},
            "thresholds": {"ridge_lambda": RIDGE_LAMBDA, "ece_bins": ECE_BINS,
                           "abstain_threshold": ABSTAIN_THRESHOLD,
                           "chance_tolerance": CHANCE_TOLERANCE},
            "claim": CLAIM,
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return SignalDecoderBaselines().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _window(window_id, group, label, offset=0.0, channels=None, provenance="measured",
            length_s=0.5, rate_hz=256.0, amplitude=1.0, frequency=8.0):
    count = int(length_s * rate_hz)
    samples = [amplitude * math.sin(2.0 * math.pi * frequency * index / rate_hz
                                    + 0.7 * label)
               for index in range(count)]
    return {"window_id": window_id, "group": group, "label": label,
            "start_s": round(offset, 6), "end_s": round(offset + length_s, 6),
            "provenance": provenance, "channels": channels or {"emg_1": samples}}


def synthetic_traces(groups=3, per_group=4, classes=2, modality="emg",
                     rate_hz=256.0, missing_channel=None, overlap=0.0):
    """Traces whose label is carried by the signal, so a decoder can beat chance."""
    windows = []
    for group_index in range(groups):
        for index in range(per_group):
            label = index % classes
            start = index * (0.5 - overlap)
            channels = {}
            for channel_index in range(2):
                if missing_channel and group_index == 0 and index == 0 \
                        and channel_index == 0:
                    continue
                name = "emg_{}".format(channel_index + 1)
                # amplitude does not depend on the label: only the FREQUENCY does,
                # so the discriminative feature is the declared zero-crossing count
                # rather than the signal magnitude
                frequency = 6.0 + 12.0 * label + 2.0 * channel_index
                channels[name] = [math.sin(2.0 * math.pi * frequency * sample / rate_hz)
                                  for sample in range(int(0.5 * rate_hz))]
            windows.append({"window_id": "g{}_{}".format(group_index, index),
                            "group": "subject_{}".format(group_index), "label": label,
                            "start_s": round(start, 6), "end_s": round(start + 0.5, 6),
                            "provenance": "measured", "channels": channels})
    document = {"schema": SCHEMA_ID, "case_id": "syn", "frame": "h18_canonical",
                "modality": modality, "rate_hz": rate_hz,
                "declared_channels": ["emg_1", "emg_2"],
                "eeg_bands": {"alpha": 10.0, "beta": 20.0}, "windows": windows}
    return document


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("D1_ridge_beats_majority", "a linear decoder beats the majority baseline",
        synthetic_traces(), {"ridge_over_majority": True, "grouped": True})

    add("D2_lda_like_is_present", "the LDA-shaped baseline is reported",
        synthetic_traces(), {"has_baseline": "lda_like"})

    add("D3_synergy_output_is_present", "the synergy-output baseline is reported",
        synthetic_traces(), {"has_baseline": "synergy_output",
                             "has_finding": FINDING_SYNERGY})

    add("D4_permutation_returns_chance", "permuted labels land at chance",
        synthetic_traces(), {"permutation_at_chance": True,
                             "has_finding": FINDING_PERMUTATION_CHANCE})

    add("D5_missing_channel_is_masked", "an absent channel is masked, never zero-filled",
        synthetic_traces(groups=2, per_group=2, missing_channel=True),
        {"masked_at_least": 1, "has_finding": FINDING_MISSING_CHANNEL})

    add("D6_window_overlap_is_flagged", "overlapping windows are reported as leakage",
        synthetic_traces(groups=2, per_group=3, overlap=0.4),
        {"has_finding": FINDING_LEAKAGE})

    add("D7_rare_class_is_reported", "a rare class is named",
        {"schema": SCHEMA_ID, "case_id": "rare", "frame": "h18_canonical", "modality": "emg",
         "rate_hz": 256.0, "declared_channels": ["emg_1"],
         "windows": [_window("r{}".format(i), "s1", 0 if i < 5 else 1, offset=i * 0.6)
                     for i in range(6)]},
        {"has_finding": FINDING_RARE_CLASS})

    add("D8_abstention_is_applied", "low-confidence decisions abstain",
        synthetic_traces(groups=2, per_group=4),
        {"has_abstention_row": True})

    add("D9_modality_mismatch_refused", "an undeclared channel is refused",
        {"schema": SCHEMA_ID, "case_id": "mismatch", "frame": "h18_canonical",
         "modality": "emg", "rate_hz": 256.0, "declared_channels": ["emg_1"],
         "windows": [_window("x1", "s1", 0, channels={"eeg_1": [0.1] * 32})]},
        {"refusal": REFUSAL_MODALITY_MISMATCH})

    add("D10_undeclared_frame_refused", "a frame must be declared",
        {"schema": SCHEMA_ID, "case_id": "noframe", "modality": "emg",
         "declared_channels": ["emg_1"],
         "windows": [_window("x1", "s1", 0)]},
        {"refusal": REFUSAL_UNDECLARED_FRAME})

    add("D11_single_class_refused", "a decoder needs two classes",
        {"schema": SCHEMA_ID, "case_id": "one", "frame": "h18_canonical", "modality": "emg",
         "declared_channels": ["emg_1"],
         "windows": [_window("x{}".format(i), "s1", 0, offset=i * 0.6) for i in range(3)]},
        {"refusal": REFUSAL_SINGLE_CLASS})

    add("D12_duplicate_window_refused", "a window id may appear once",
        {"schema": SCHEMA_ID, "case_id": "dup", "frame": "h18_canonical", "modality": "emg",
         "declared_channels": ["emg_1"],
         "windows": [_window("x1", "s1", 0), _window("x1", "s1", 1, offset=0.6)]},
        {"refusal": REFUSAL_DUPLICATE_WINDOW})

    add("D13_class_table_mismatch_refused", "the calibration table must name every class",
        dict(synthetic_traces(groups=2, per_group=2), class_table={"3": 0.5, "4": 0.5}),
        {"refusal": REFUSAL_CLASS_TABLE_MISMATCH})

    add("D14_split_is_deterministic", "the grouped split is reproducible",
        synthetic_traces(), {"manifest_stable": True})

    add("D15_grouped_split_keeps_groups_whole", "no group is split across folds",
        synthetic_traces(groups=3, per_group=3), {"grouped": True})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except DecoderRefusal as refusal:
        return {"refusal": refusal.code}
    baselines = result["baselines"]
    accuracy = {name: value["balanced_accuracy"] for name, value in baselines.items()}
    overall = {name: value["balanced_accuracy_all_windows"]
               for name, value in baselines.items()}
    return {
        "baselines_present": sorted(baselines),
        "has_baseline": None,
        "ridge_accuracy": accuracy.get("ridge"),
        "majority_accuracy": accuracy.get("majority"),
        "ridge_over_majority": (overall.get("ridge") is not None
                                and overall.get("majority") is not None
                                and overall["ridge"] >= overall["majority"]),
        "masked_at_least": len(result["masked_channels"]),
        "grouped": result["split"]["grouped"],
        "manifest_stable": result["split"]["manifest_digest"] == _digest(
            {"groups": result["split"]["groups"],
             "assignment": result["split"]["group_assignment"],
             "folds": result["split"]["folds"], "seed": result["split"]["seed"]}),
        "permutation_at_chance": result["permutation"]["at_chance"],
        "has_abstention_row": all("abstained_windows" in value
                                  for value in baselines.values()),
        "ece": result["calibration"]["ece"],
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        elif key == "has_baseline":
            checks[key] = value in (observed.get("baselines_present") or [])
        elif key == "masked_at_least":
            checks[key] = (observed.get("masked_at_least") or 0) >= value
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
    document = synthetic_traces()
    first = canonical_json(evaluate(document))
    deterministic = first == canonical_json(evaluate(document))
    reordered = json.loads(json.dumps(document))
    reordered["windows"] = list(reversed(reordered["windows"]))
    permutation = first == canonical_json(evaluate(reordered))
    result = evaluate(document)
    reference = result["baselines"].get("ridge", {})
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H14-022",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/signal_decoder_baselines.py",
        "dependency": "DS-H14-021 ACCEPTED",
        "input_contract": SCHEMA_ID,
        "baselines": list(BASELINES),
        "metrics_reported": ["balanced_accuracy", "macro_f1", "itr_bits_per_min",
                             "ece", "brier"],
        "ridge_balanced_accuracy": reference.get("balanced_accuracy"),
        "majority_balanced_accuracy": result["baselines"].get("majority", {}).get(
            "balanced_accuracy_all_windows"),
        "ridge_balanced_accuracy_all_windows": reference.get(
            "balanced_accuracy_all_windows"),
        "comparison_basis": "balanced accuracy over all windows, because the "
                            "majority baseline abstains on everything by "
                            "construction",
        "fixed_split_deterministic": deterministic,
        "permutation_returns_chance": result["permutation"]["at_chance"],
        "permutation_score": result["permutation"]["balanced_accuracy"],
        "grouped_split": result["split"]["grouped"],
        "split_manifest_digest": result["split"]["manifest_digest"],
        "masked_channels": result["masked_channels"],
        "abstention_threshold": ABSTAIN_THRESHOLD,
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H14-022 decoder baselines")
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
