#!/usr/bin/env python3
"""One executable definition of the H12 interaction metrics.

Metrics documented in prose drift apart. This module is the single
implementation every acceptance tool is expected to call, and it says out loud
when a metric is not defined for the data it was handed.

What is defined here
--------------------
=========================  ==================================================
:func:`edit_distance`      Levenshtein distance over Unicode code points
:func:`cer`                character error rate, with the operation breakdown
:func:`wpm`                gross (raw) and net (corrected) words per minute
:func:`kspc`               keystrokes per character
:func:`confusion`          per-finger confusion matrix and precision/recall/F1
:func:`pair_events`        deterministic event pairing with a clock offset
:func:`latency_percentiles`  p50/p95/p99 over EXPLICIT latency endpoints
:func:`two_hand_sync_error`  per-hand synchronisation error
=========================  ==================================================

Refusal instead of a plausible number
-------------------------------------
Some metrics are undefined for some inputs, and returning a number anyway is
how a broken pipeline ships. Every such case raises :class:`MetricRefusal`
with a machine-readable ``code``:

``EMPTY_REFERENCE``            CER/WPM against an empty reference
``NON_POSITIVE_DURATION``      WPM with no elapsed time
``EMPTY_OUTPUT_FOR_KSPC``      KSPC with no characters produced
``EMPTY_INPUT``                a percentile over nothing
``NO_FINGER_TRUTH``            per-finger accuracy without per-finger truth
``NON_INDEPENDENT_TRUTH``      truth derived from the same source as the answer
``UNKNOWN_LATENCY_ENDPOINT``   a latency endpoint that was never declared
``CLOCK_MISMATCH``             the two clocks differ by more than allowed
``EMPTY_EVENTS``               pairing with nothing to pair

The rule that matters most for H12: **per-finger accuracy is refused unless an
independent per-finger truth exists.** A prediction cannot be scored against
itself, and an inferred truth is not evidence.

Latency endpoints are explicit
------------------------------
A latency number without its endpoints is meaningless, so :func:`latency_percentiles`
requires the caller to name them and rejects any name that is not in
:data:`LATENCY_ENDPOINTS`. Latency is always ``end_s - start_s``.

Percentiles use **linear interpolation between order statistics** (the
``(n - 1) * p`` method, as in NumPy's default and Excel's ``PERCENTILE.INC``),
stated here so two implementations cannot disagree:

    h = (n - 1) * p ; lo = floor(h) ; x = sorted[lo] + (h - lo) * (sorted[lo+1] - sorted[lo])

One definition for every object
-------------------------------
None of these functions takes a device, keyboard or object parameter that
changes the arithmetic. ``object_id`` appears only on events, and only to stop
an event on one object from being paired with one on another. A keyboard
fixture and a non-keyboard fixture therefore produce comparable numbers by
construction, which is tested.

Units: characters, minutes (derived), seconds. All inputs are synthetic in this
module's own tests. No clinical claim is made or implied.
"""

from __future__ import annotations

import math
import os
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "MetricRefusal", "LATENCY_ENDPOINTS", "TRUTH_MEASURED", "TRUTH_SYNTHETIC",
    "TRUTH_INFERRED", "ALL_TRUTH_GRADES",
    "CERResult", "WpmResult", "KspcResult", "ConfusionResult", "PairingResult",
    "LatencyResult", "SyncResult", "FingerPair", "InteractionEvent",
    "prepare_text", "edit_distance", "edit_breakdown", "cer", "wpm", "kspc",
    "confusion", "precision_recall_f1", "pair_events", "estimate_clock_offset",
    "latency_percentiles", "two_hand_sync_error", "percentile",
]

# ---------------------------------------------------------------- refusals ---

class MetricRefusal(ValueError):
    """Raised when a metric is undefined for the given inputs.

    ``code`` is a stable, machine-readable reason so acceptance tooling can
    assert on *why* a metric was refused rather than on a message string.
    """

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


REFUSAL_EMPTY_REFERENCE = "EMPTY_REFERENCE"
REFUSAL_NON_POSITIVE_DURATION = "NON_POSITIVE_DURATION"
REFUSAL_EMPTY_OUTPUT_FOR_KSPC = "EMPTY_OUTPUT_FOR_KSPC"
REFUSAL_EMPTY_INPUT = "EMPTY_INPUT"
REFUSAL_NO_FINGER_TRUTH = "NO_FINGER_TRUTH"
REFUSAL_NON_INDEPENDENT_TRUTH = "NON_INDEPENDENT_TRUTH"
REFUSAL_UNKNOWN_LATENCY_ENDPOINT = "UNKNOWN_LATENCY_ENDPOINT"
REFUSAL_CLOCK_MISMATCH = "CLOCK_MISMATCH"
REFUSAL_EMPTY_EVENTS = "EMPTY_EVENTS"
#: A tolerance or offset that is NaN, infinite or negative. NaN is the
#: dangerous one: ``delta > NaN`` is false, so a NaN tolerance matches EVERY
#: candidate pair and inflates precision and recall to 1.0.
REFUSAL_INVALID_TOLERANCE = "INVALID_TOLERANCE"
#: An event carrying a NaN or infinite timestamp.
REFUSAL_NON_FINITE_TIMESTAMP = "NON_FINITE_TIMESTAMP"
#: Too many rows abstained for the accuracy figure to mean anything.
REFUSAL_EXCESSIVE_ABSTENTION = "EXCESSIVE_ABSTENTION"

ALL_REFUSAL_CODES = (
    REFUSAL_EMPTY_REFERENCE, REFUSAL_NON_POSITIVE_DURATION,
    REFUSAL_EMPTY_OUTPUT_FOR_KSPC, REFUSAL_EMPTY_INPUT,
    REFUSAL_NO_FINGER_TRUTH, REFUSAL_NON_INDEPENDENT_TRUTH,
    REFUSAL_UNKNOWN_LATENCY_ENDPOINT, REFUSAL_CLOCK_MISMATCH,
    REFUSAL_EMPTY_EVENTS,
)

# ------------------------------------------------------------- truth grades ---

TRUTH_MEASURED = "MEASURED"
TRUTH_SYNTHETIC = "SYNTHETIC"
TRUTH_INFERRED = "INFERRED"
ALL_TRUTH_GRADES = (TRUTH_MEASURED, TRUTH_SYNTHETIC, TRUTH_INFERRED)

#: Latency endpoints that may be named. Anything else is refused.
LATENCY_ENDPOINTS = (
    "stimulus_onset->output_onset",
    "stimulus_onset->output_complete",
    "intent_onset->command_emitted",
    "command_emitted->effect_observed",
)


# ------------------------------------------------------------ text handling ---

def prepare_text(text, unicode_form=None, ignore_case=False,
                 ignore_whitespace=False, collapse_whitespace=False):
    """Apply the documented text normalisation, identically to both sides.

    Args:
        text: the string to normalise.
        unicode_form: ``None`` or one of ``"NFC"``/``"NFD"``/``"NFKC"``/
            ``"NFKD"``. Left alone by default, because normalising silently
            would change the character count and therefore CER.
        ignore_case: casefold before comparing.
        ignore_whitespace: remove every whitespace character.
        collapse_whitespace: collapse runs of whitespace to a single space and
            strip the ends. Ignored when ``ignore_whitespace`` is set.

    The unit of comparison is a **Unicode code point**. A grapheme cluster such
    as ``e`` + combining acute is two code points unless the caller asks for
    NFC, which is a documented choice rather than a hidden one.
    """
    if not isinstance(text, str):
        raise TypeError("text must be str, got {}".format(type(text).__name__))
    value = text
    if unicode_form is not None:
        if unicode_form not in ("NFC", "NFD", "NFKC", "NFKD"):
            raise ValueError("unknown unicode_form {!r}".format(unicode_form))
        value = unicodedata.normalize(unicode_form, value)
    if ignore_case:
        value = value.casefold()
    if ignore_whitespace:
        value = "".join(ch for ch in value if not ch.isspace())
    elif collapse_whitespace:
        value = " ".join(value.split())
    return value


def edit_breakdown(reference, output):
    """Levenshtein breakdown as ``(substitutions, insertions, deletions)``.

    Operates on Unicode code points. Ties are resolved so the breakdown is
    deterministic: a diagonal (substitution) move is preferred, then deletion,
    then insertion, which is the conventional ordering.
    """
    ref = list(reference)
    out = list(output)
    n = len(ref)
    m = len(out)
    # dp[i][j] = (cost, subs, inserts, dels)
    dp = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = (0, 0, 0, 0)
    for i in range(1, n + 1):
        cost, s, ins, dele = dp[i - 1][0]
        dp[i][0] = (cost + 1, s, ins, dele + 1)
    for j in range(1, m + 1):
        cost, s, ins, dele = dp[0][j - 1]
        dp[0][j] = (cost + 1, s, ins + 1, dele)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ref[i - 1] == out[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
                continue
            best = None
            cost, s, ins, dele = dp[i - 1][j - 1]
            best = (cost + 1, s + 1, ins, dele)
            cost, s, ins, dele = dp[i - 1][j]
            candidate = (cost + 1, s, ins, dele + 1)
            if candidate[0] < best[0]:
                best = candidate
            cost, s, ins, dele = dp[i][j - 1]
            candidate = (cost + 1, s, ins + 1, dele)
            if candidate[0] < best[0]:
                best = candidate
            dp[i][j] = best
    return dp[n][m][1], dp[n][m][2], dp[n][m][3]


def edit_distance(reference, output):
    """Levenshtein distance between two strings, over Unicode code points.

    Explicit dynamic-programming implementation so the definition cannot vary
    with a library version. O(n*m) time and O(min(n, m)) space.
    """
    ref = list(reference)
    out = list(output)
    if len(ref) < len(out):
        ref, out = out, ref
    if not out:
        return len(ref)
    previous = list(range(len(out) + 1))
    for i, ref_char in enumerate(ref, start=1):
        current = [i]
        for j, out_char in enumerate(out, start=1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (0 if ref_char == out_char else 1),
            ))
        previous = current
    return previous[-1]


# ------------------------------------------------------------------ results ---

@dataclass
class CERResult:
    reference_characters: int
    output_characters: int
    distance: int
    substitutions: int
    insertions: int
    deletions: int
    cer: float
    correct_characters: int
    accuracy: float
    normalized_reference: str
    normalized_output: str


@dataclass
class WpmResult:
    elapsed_s: float
    elapsed_minutes: float
    reference_characters: int
    output_characters: int
    correct_characters: int
    errors: int
    raw_wpm: float
    corrected_wpm: float


@dataclass
class KspcResult:
    keystrokes: int
    output_characters: int
    kspc: float
    corrections: int


@dataclass
class ConfusionResult:
    labels: List[str]
    matrix: Dict[str, Dict[str, int]]
    per_finger: Dict[str, Dict[str, float]]
    #: Honest accuracy: ``correct / sample_count``, so a row that was abstained
    #: on or that carried no truth counts against the score instead of being
    #: dropped. This is the metric to quote.
    accuracy: float
    macro_precision: float
    macro_recall: float
    macro_f1: float
    sample_count: int
    truth_grades: Dict[str, int]
    #: Rows that could not be scored, split so the reason is visible.
    abstained: int = 0
    no_truth: int = 0
    #: ``abstained / sample_count``; a high value means the accuracy above is
    #: being carried by a small answered subset.
    abstention_rate: float = 0.0
    #: Accuracy over answered rows only, reported ALONGSIDE the honest figure
    #: and never instead of it.
    scored_accuracy: float = 0.0
    scored_count: int = 0


@dataclass
class InteractionEvent:
    """One discrete event, on a channel, at a time, on an object."""

    channel: str
    kind: str
    timestamp_s: float
    object_id: str = "default"
    truth_grade: str = TRUTH_SYNTHETIC


@dataclass
class PairingResult:
    tolerance_s: float
    clock_offset_s: float
    matched: List[Tuple[InteractionEvent, InteractionEvent]]
    unmatched_reference: List[InteractionEvent]
    unmatched_output: List[InteractionEvent]
    reference_count: int
    output_count: int
    precision: float
    recall: float
    f1: float
    latency_s: List[float]
    clock_mismatch: bool

    def pairs_as_latencies(self):
        return list(self.latency_s)


@dataclass
class LatencyResult:
    endpoint: str
    sample_count: int
    p50_s: float
    p95_s: float
    p99_s: float
    minimum_s: float
    maximum_s: float
    mean_s: float


@dataclass
class SyncResult:
    tolerance_s: float
    pair_count: int
    unmatched_left: int
    unmatched_right: int
    p50_s: float
    p95_s: float
    p99_s: float
    maximum_s: float


# -------------------------------------------------------------------- CER/WPM ---

def cer(reference, output, unicode_form=None, ignore_case=False,
        ignore_whitespace=False, collapse_whitespace=False):
    """Character error rate and the exact edit breakdown.

    ``CER = edit_distance(reference, output) / len(reference)``.

    Raises :class:`MetricRefusal` with ``EMPTY_REFERENCE`` when the reference is
    empty: CER against nothing is not zero, it is undefined, and reporting 0.0
    would look like a perfect score.
    """
    ref = prepare_text(reference, unicode_form, ignore_case, ignore_whitespace,
                       collapse_whitespace)
    out = prepare_text(output, unicode_form, ignore_case, ignore_whitespace,
                       collapse_whitespace)
    if not ref:
        raise MetricRefusal(REFUSAL_EMPTY_REFERENCE,
                            "CER is undefined against an empty reference")
    subs, ins, dele = edit_breakdown(ref, out)
    distance = subs + ins + dele
    correct = max(0, len(ref) - distance)
    return CERResult(
        reference_characters=len(ref),
        output_characters=len(out),
        distance=distance,
        substitutions=subs,
        insertions=ins,
        deletions=dele,
        cer=distance / len(ref),
        correct_characters=correct,
        accuracy=correct / len(ref),
        normalized_reference=ref,
        normalized_output=out,
    )


def wpm(reference, output, elapsed_s, unicode_form=None, ignore_case=False,
        ignore_whitespace=False, collapse_whitespace=False, word_length=5.0):
    """Gross and net words per minute over a measured elapsed time.

    Definitions, stated so no two tools can disagree::

        raw_wpm       = (len(output) / word_length) / minutes       # gross
        corrected_wpm = (correct / word_length) / minutes           # net
        correct       = max(0, len(reference) - edit_distance)

    ``raw_wpm`` is gross speed and ignores correctness; ``corrected_wpm``
    charges the same elapsed time for every error, so it is the number to quote
    when accuracy matters.

    Refuses with ``EMPTY_REFERENCE`` for an empty reference and
    ``NON_POSITIVE_DURATION`` when ``elapsed_s <= 0``: speed over no time is
    undefined, and silently returning ``inf`` or ``0`` would corrupt any
    average it entered.
    """
    if not isinstance(elapsed_s, (int, float)) or not math.isfinite(elapsed_s):
        raise MetricRefusal(REFUSAL_NON_POSITIVE_DURATION,
                            "elapsed_s must be finite; got {!r}".format(elapsed_s))
    if elapsed_s <= 0.0:
        raise MetricRefusal(REFUSAL_NON_POSITIVE_DURATION,
                            "elapsed_s must be positive; got {!r}".format(elapsed_s))
    if word_length <= 0.0:
        raise ValueError("word_length must be positive")
    result = cer(reference, output, unicode_form, ignore_case, ignore_whitespace,
                 collapse_whitespace)
    minutes = elapsed_s / 60.0
    return WpmResult(
        elapsed_s=float(elapsed_s),
        elapsed_minutes=minutes,
        reference_characters=result.reference_characters,
        output_characters=result.output_characters,
        correct_characters=result.correct_characters,
        errors=result.distance,
        raw_wpm=(result.output_characters / word_length) / minutes,
        corrected_wpm=(result.correct_characters / word_length) / minutes,
    )


def kspc(keystrokes, reference, output, unicode_form=None, ignore_case=False,
         ignore_whitespace=False, collapse_whitespace=False):
    """Keystrokes per character: every key pressed divided by the text produced.

    ``KSPC = keystrokes / len(output)``. ``keystrokes`` must count EVERY key,
    including the ones later undone, which is why it is an input rather than
    something derivable from the final text. The gap between ``keystrokes`` and
    ``len(output)`` is the correction effort.

    Refuses with ``EMPTY_OUTPUT_FOR_KSPC`` when the output has no characters:
    the ratio has no denominator and any value would be invented. A non-empty
    reference is NOT required -- KSPC is about the effort spent per character
    produced.
    """
    if not isinstance(keystrokes, int) or isinstance(keystrokes, bool):
        raise TypeError("keystrokes must be an int")
    if keystrokes < 0:
        raise ValueError("keystrokes must be non-negative")
    if reference is not None and not isinstance(reference, str):
        raise TypeError("reference must be str or None")
    out = prepare_text(output, unicode_form, ignore_case, ignore_whitespace,
                       collapse_whitespace)
    if not out:
        raise MetricRefusal(REFUSAL_EMPTY_OUTPUT_FOR_KSPC,
                            "KSPC is undefined with no characters produced")
    return KspcResult(
        keystrokes=keystrokes,
        output_characters=len(out),
        kspc=keystrokes / len(out),
        corrections=max(0, keystrokes - len(out)),
    )


# ------------------------------------------------------------------- confusion ---

@dataclass
class FingerPair:
    """One finger classification outcome.

    ``truth`` is the INDEPENDENT ground truth for the finger. ``truth_grade``
    says where it came from and ``truth_source`` identifies the producing
    pipeline, so truth derived from the same source as the prediction can be
    rejected instead of quietly inflating the score.
    """

    predicted: Optional[str]
    truth: Optional[str]
    truth_grade: Optional[str] = None
    truth_source: Optional[str] = None


def precision_recall_f1(true_positive, false_positive, false_negative):
    """Precision, recall and F1, with the degenerate cases defined.

    With no positive predictions precision is 0.0 (not 1.0): predicting nothing
    correctly is not precision. Same for recall with no true positives.
    """
    precision = (true_positive / (true_positive + false_positive)
                 if (true_positive + false_positive) > 0 else 0.0)
    recall = (true_positive / (true_positive + false_negative)
              if (true_positive + false_negative) > 0 else 0.0)
    f1 = (2.0 * precision * recall / (precision + recall)
          if (precision + recall) > 0 else 0.0)
    return precision, recall, f1


def confusion(pairs, prediction_source=None, require_independent_truth=True,
              max_abstention_rate=None):
    """Per-finger confusion matrix with precision, recall and F1.

    Args:
        pairs: iterable of :class:`FingerPair`.
        prediction_source: label of the pipeline that produced the predictions.
            If a pair's ``truth_source`` equals it, the truth is not
            independent and the metric is refused.
        require_independent_truth: when true (the default) a per-finger metric
            is refused unless every pair carries a real, independent truth.
        max_abstention_rate: optional ceiling on the fraction of rows that were
            abstained on. When set, exceeding it refuses with
            ``EXCESSIVE_ABSTENTION``.

    Refuses with ``NO_FINGER_TRUTH`` when any pair lacks a truth label, lacks a
    truth grade, or carries an inferred grade -- and with
    ``NON_INDEPENDENT_TRUTH`` when the truth came from the prediction's own
    source. This is the H12 acceptance rule: **no finger accuracy without an
    independent finger truth.**

    Abstention is counted, not dropped. ``accuracy`` is ``correct /
    sample_count`` over EVERY supplied row, so a row the predictor abstained on
    counts against the score exactly as a wrong answer does. Excluding
    abstentions from the denominator let a predictor inflate its accuracy simply
    by declining the hard samples, which is the failure this guards against.
    The answered-only figure is available as ``scored_accuracy`` and must be
    quoted together with ``abstention_rate``.
    """
    rows = list(pairs)
    if not rows:
        raise MetricRefusal(REFUSAL_EMPTY_INPUT, "no finger samples were supplied")
    for row in rows:
        if not isinstance(row, FingerPair):
            raise TypeError("expected FingerPair, got {}".format(type(row).__name__))

    if max_abstention_rate is not None:
        ceiling = float(max_abstention_rate)
        if not math.isfinite(ceiling) or not 0.0 <= ceiling <= 1.0:
            raise MetricRefusal(
                REFUSAL_INVALID_TOLERANCE,
                "max_abstention_rate must be a finite fraction in [0, 1]",
                detail={"max_abstention_rate": max_abstention_rate})

    if require_independent_truth:
        missing = sum(1 for row in rows if row.truth is None)
        ungraded = sum(1 for row in rows
                       if row.truth is not None
                       and row.truth_grade not in ALL_TRUTH_GRADES)
        inferred = sum(1 for row in rows if row.truth_grade == TRUTH_INFERRED)
        if missing or ungraded:
            raise MetricRefusal(
                REFUSAL_NO_FINGER_TRUTH,
                "per-finger accuracy requires an independent per-finger truth",
                detail={"missing_truth": missing, "ungraded_truth": ungraded,
                        "sample_count": len(rows)})
        if inferred:
            raise MetricRefusal(
                REFUSAL_NO_FINGER_TRUTH,
                "an INFERRED truth is not evidence for a per-finger metric",
                detail={"inferred_truth": inferred, "sample_count": len(rows)})
        if prediction_source is not None:
            same = sum(1 for row in rows if row.truth_source == prediction_source)
            if same:
                raise MetricRefusal(
                    REFUSAL_NON_INDEPENDENT_TRUTH,
                    "truth was produced by the same source as the prediction",
                    detail={"shared_source": prediction_source,
                            "affected": same})

    labels = sorted({row.predicted for row in rows if row.predicted is not None}
                    | {row.truth for row in rows if row.truth is not None})
    matrix = {t: {p: 0 for p in labels} for t in labels}
    grades: Dict[str, int] = {}
    abstained = 0
    no_truth = 0
    for row in rows:
        if row.truth is None:
            # No truth at all: the row cannot be scored and must not vanish
            # from the denominator.
            no_truth += 1
            continue
        if row.predicted is None:
            # An explicit abstention. Counted against the score below.
            abstained += 1
            continue
        if row.predicted not in matrix[row.truth]:
            matrix[row.truth][row.predicted] = 0
        matrix[row.truth][row.predicted] += 1
        if row.truth_grade:
            grades[row.truth_grade] = grades.get(row.truth_grade, 0) + 1

    total = sum(sum(row.values()) for row in matrix.values())
    correct = sum(matrix[label][label] for label in labels)
    scored_count = total
    unscored = abstained + no_truth
    per_finger: Dict[str, Dict[str, float]] = {}
    for label in labels:
        tp = matrix[label][label]
        fp = sum(matrix[other][label] for other in labels if other != label)
        fn = sum(matrix[label][other] for other in labels if other != label)
        precision, recall, f1 = precision_recall_f1(tp, fp, fn)
        support = sum(matrix[label].values())
        per_finger[label] = {
            "precision": precision, "recall": recall, "f1": f1,
            "support": float(support), "true_positive": float(tp),
            "false_positive": float(fp), "false_negative": float(fn),
        }

    scored = [per_finger[label] for label in labels
              if per_finger[label]["support"] > 0
              or per_finger[label]["false_positive"] > 0]
    macro_precision = (sum(v["precision"] for v in scored) / len(scored)
                       if scored else 0.0)
    macro_recall = (sum(v["recall"] for v in scored) / len(scored)
                    if scored else 0.0)
    macro_f1 = (sum(v["f1"] for v in scored) / len(scored) if scored else 0.0)

    abstention_rate = (abstained / len(rows)) if rows else 0.0
    if (max_abstention_rate is not None
            and abstention_rate > float(max_abstention_rate)):
        raise MetricRefusal(
            REFUSAL_EXCESSIVE_ABSTENTION,
            "abstention rate {:.4f} exceeds the allowed {:.4f}".format(
                abstention_rate, float(max_abstention_rate)),
            detail={"abstention_rate": abstention_rate,
                    "max_abstention_rate": float(max_abstention_rate),
                    "abstained": abstained, "sample_count": len(rows)})

    return ConfusionResult(
        labels=labels, matrix=matrix, per_finger=per_finger,
        # Honest accuracy: unanswered and unscored rows stay in the denominator.
        accuracy=(correct / len(rows)) if rows else 0.0,
        macro_precision=macro_precision, macro_recall=macro_recall,
        macro_f1=macro_f1, sample_count=len(rows), truth_grades=grades,
        abstained=abstained, no_truth=no_truth,
        abstention_rate=abstention_rate,
        scored_accuracy=(correct / scored_count) if scored_count else 0.0,
        scored_count=scored_count,
    )


# ---------------------------------------------------------------- event pairing ---

def _require_tolerance(tolerance_s):
    """Validate a pairing tolerance and return it as a float.

    Finiteness is checked explicitly because NaN defeats the comparison it is
    used in: ``delta > NaN`` is false for every delta, so a NaN tolerance
    accepts every candidate and reports perfect precision and recall.
    """
    value = float(tolerance_s)
    if not math.isfinite(value):
        raise MetricRefusal(
            REFUSAL_INVALID_TOLERANCE,
            "tolerance_s must be finite; got {!r}".format(tolerance_s),
            detail={"tolerance_s": value})
    if value < 0.0:
        raise MetricRefusal(
            REFUSAL_INVALID_TOLERANCE,
            "tolerance_s must be non-negative; got {!r}".format(tolerance_s),
            detail={"tolerance_s": value})
    return value


def _require_finite_event_times(events, stream):
    """Refuse a stream containing a non-finite event timestamp."""
    bad = [index for index, event in enumerate(events)
           if not math.isfinite(event.timestamp_s)]
    if bad:
        raise MetricRefusal(
            REFUSAL_NON_FINITE_TIMESTAMP,
            "{} of {} {} events have non-finite timestamps".format(
                len(bad), len(events), stream),
            detail={"stream": stream, "count": len(bad),
                    "first_indices": bad[:10]})


def _require_finite_times(times, stream):
    """Refuse a list of raw timestamps containing a non-finite value."""
    bad = [index for index, value in enumerate(times)
           if not math.isfinite(value)]
    if bad:
        raise MetricRefusal(
            REFUSAL_NON_FINITE_TIMESTAMP,
            "{} of {} {} times are non-finite".format(len(bad), len(times), stream),
            detail={"stream": stream, "count": len(bad),
                    "first_indices": bad[:10]})


def estimate_clock_offset(reference, output):
    """Estimate a constant clock offset between two event streams.

    For every ``(object_id, channel, kind)`` group present in BOTH streams,
    take ``median(reference times) - median(output times)``; return the median
    of those per-group differences, or 0.0 when there is no shared group.

    Deliberately does NOT use the pairing tolerance: a tolerance-based estimate
    cannot work when the skew exceeds the tolerance (nothing matches, so there
    is nothing to measure), and if it were applied automatically it would
    always align a lone event pair and make the tolerance meaningless. Call
    this explicitly and pass the result to :func:`pair_events`, so shifting the
    clocks stays a visible decision.

    Refuses with ``NON_FINITE_TIMESTAMP`` if any event time is NaN or infinite:
    a single NaN reaches the group median and propagates all the way out as a
    NaN offset, which then silently disables the tolerance downstream.
    """
    refs = list(reference)
    outs = list(output)
    _require_finite_event_times(refs, "reference")
    _require_finite_event_times(outs, "output")

    groups: Dict[Tuple[str, str, str], Tuple[List[float], List[float]]] = {}
    for ref in refs:
        groups.setdefault((ref.object_id, ref.channel, ref.kind),
                          ([], []))[0].append(ref.timestamp_s)
    for out in outs:
        groups.setdefault((out.object_id, out.channel, out.kind),
                          ([], []))[1].append(out.timestamp_s)

    deltas = []
    for key in sorted(groups):
        ref_times, out_times = groups[key]
        if not ref_times or not out_times:
            continue
        deltas.append(_median(ref_times) - _median(out_times))
    if not deltas:
        return 0.0
    return _median(deltas)


def _median(values):
    ordered = sorted(float(v) for v in values)
    count = len(ordered)
    middle = count // 2
    if count % 2 == 1:
        return ordered[middle]
    return 0.5 * (ordered[middle - 1] + ordered[middle])


def _greedy_match(reference, output, tolerance_s, offset_s):
    """Deterministic nearest-in-time matching within ``tolerance_s``.

    Returns matched ``(reference_index, output_index)`` pairs. Indices, not
    object identities, are tracked, so the result is correct even when the same
    event object appears more than once in a list.

    Groups by ``(object_id, channel, kind)``, then walks the reference events in
    sorted time order and takes the closest still-unmatched output event. Ties
    break on the earlier output timestamp, then on the output index, so the
    result never depends on input ordering.
    """
    groups: Dict[Tuple[str, str, str], Tuple[List[int], List[int]]] = {}
    for ri, ref in enumerate(reference):
        groups.setdefault((ref.object_id, ref.channel, ref.kind), ([], []))[0].append(ri)
    for oi, out in enumerate(output):
        groups.setdefault((out.object_id, out.channel, out.kind), ([], []))[1].append(oi)

    matched: List[Tuple[int, int]] = []
    used_outputs = set()
    for key in sorted(groups):
        ref_indices, out_indices = groups[key]
        for ri in sorted(ref_indices,
                         key=lambda i: (reference[i].timestamp_s, i)):
            ref = reference[ri]
            best = None
            for oi in out_indices:
                if oi in used_outputs:
                    continue
                out = output[oi]
                delta = abs((out.timestamp_s + offset_s) - ref.timestamp_s)
                if delta > tolerance_s:
                    continue
                candidate = (delta, out.timestamp_s, oi)
                if best is None or candidate < best:
                    best = candidate
            if best is not None:
                used_outputs.add(best[2])
                matched.append((ri, best[2]))
    matched.sort(key=lambda pair: (reference[pair[0]].timestamp_s,
                                   reference[pair[0]].channel,
                                   reference[pair[0]].kind,
                                   pair[0]))
    return matched


def pair_events(reference, output, tolerance_s=0.05, clock_offset_s=0.0,
                max_clock_offset_s=1.0):
    """Pair reference events with output events and score the pairing.

    Pairing rules, stated so two tools cannot disagree:

    * events pair only within the same ``(object_id, channel, kind)``, so a
      press on one object never matches a press on another and a ``Down`` never
      matches an ``Up``;
    * matches are made nearest-in-time first, each event used at most once;
    * an event further than ``tolerance_s`` from its counterpart is unmatched.

    ``clock_offset_s`` is added to every output timestamp before matching. It
    defaults to ``0.0`` and is NEVER estimated here: auto-estimation would
    align any lone event pair and silently destroy the tolerance check. When
    the two streams are known to be skewed, call :func:`estimate_clock_offset`
    and pass the result, so the shift is an explicit decision.

    A declared offset larger in magnitude than ``max_clock_offset_s`` is
    refused with ``CLOCK_MISMATCH`` rather than being applied, because a skew
    that large means the streams were probably not recorded together.

    Latency is reported per matched pair as ``(output_time + offset) -
    reference_time``: **positive means the output happened after the
    reference**. Latency is only meaningful together with its endpoints, so
    feed these values to :func:`latency_percentiles` with a named endpoint.
    """
    refs = list(reference)
    outs = list(output)
    if not refs and not outs:
        raise MetricRefusal(REFUSAL_EMPTY_EVENTS, "nothing to pair")

    _require_finite_event_times(refs, "reference")
    _require_finite_event_times(outs, "output")
    tolerance_s = _require_tolerance(tolerance_s)

    offset = float(clock_offset_s)
    if not math.isfinite(offset):
        raise MetricRefusal(
            REFUSAL_INVALID_TOLERANCE,
            "clock_offset_s must be finite; got {!r}".format(clock_offset_s),
            detail={"clock_offset_s": offset})
    if abs(offset) > max_clock_offset_s:
        raise MetricRefusal(
            REFUSAL_CLOCK_MISMATCH,
            "declared clock offset {:.6f}s exceeds the allowed {:.6f}s".format(
                offset, max_clock_offset_s),
            detail={"clock_offset_s": offset,
                    "max_clock_offset_s": max_clock_offset_s})

    matched_indices = _greedy_match(refs, outs, tolerance_s, offset)
    matched = [(refs[ri], outs[oi]) for ri, oi in matched_indices]
    matched_refs = {ri for ri, _oi in matched_indices}
    matched_outs = {oi for _ri, oi in matched_indices}

    precision, recall, f1 = precision_recall_f1(
        len(matched), len(outs) - len(matched), len(refs) - len(matched))
    latency = sorted((out.timestamp_s + offset) - ref.timestamp_s
                     for ref, out in matched)
    return PairingResult(
        tolerance_s=float(tolerance_s),
        clock_offset_s=offset,
        matched=matched,
        unmatched_reference=[e for i, e in enumerate(refs) if i not in matched_refs],
        unmatched_output=[e for i, e in enumerate(outs) if i not in matched_outs],
        reference_count=len(refs),
        output_count=len(outs),
        precision=precision,
        recall=recall,
        f1=f1,
        latency_s=latency,
        clock_mismatch=False,
    )


# ------------------------------------------------------------------- latency ---

def percentile(samples, fraction):
    """Percentile by linear interpolation between order statistics.

    ``h = (n - 1) * fraction``; the value is interpolated between ``x[floor(h)]``
    and ``x[ceil(h)]``. This is the ``PERCENTILE.INC`` / NumPy default
    definition, named here so a second implementation can be checked against it.
    """
    if not 0.0 <= fraction <= 1.0:
        raise ValueError("fraction must be in [0, 1]")
    values = sorted(float(v) for v in samples)
    if not values:
        raise MetricRefusal(REFUSAL_EMPTY_INPUT, "no samples for a percentile")
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] + weight * (values[upper] - values[lower])


def latency_percentiles(samples, endpoint):
    """p50/p95/p99 latency over an explicitly named endpoint.

    Args:
        samples: iterable of ``(start_s, end_s)`` pairs, or objects with
            ``start_s`` and ``end_s`` attributes. Latency is ``end_s - start_s``.
        endpoint: one of :data:`LATENCY_ENDPOINTS`. A latency number without
            its endpoints cannot be compared with anything, so an undeclared
            endpoint is refused with ``UNKNOWN_LATENCY_ENDPOINT``.

    A negative duration is rejected: it means the endpoints were swapped or the
    clocks disagree, and averaging it in would hide the fault.
    """
    if endpoint not in LATENCY_ENDPOINTS:
        raise MetricRefusal(
            REFUSAL_UNKNOWN_LATENCY_ENDPOINT,
            "latency endpoint {!r} is not declared".format(endpoint),
            detail={"declared": list(LATENCY_ENDPOINTS)})

    durations: List[float] = []
    for sample in samples:
        if isinstance(sample, (tuple, list)):
            if len(sample) != 2:
                raise ValueError("a latency sample must be (start_s, end_s)")
            start, end = float(sample[0]), float(sample[1])
        else:
            start = float(sample.start_s)
            end = float(sample.end_s)
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError("latency endpoints must be finite")
        if end < start:
            raise ValueError(
                "latency endpoint ended before it started: {!r} -> {!r}".format(
                    start, end))
        durations.append(end - start)

    if not durations:
        raise MetricRefusal(REFUSAL_EMPTY_INPUT, "no latency samples were supplied")

    return LatencyResult(
        endpoint=endpoint,
        sample_count=len(durations),
        p50_s=percentile(durations, 0.50),
        p95_s=percentile(durations, 0.95),
        p99_s=percentile(durations, 0.99),
        minimum_s=min(durations),
        maximum_s=max(durations),
        mean_s=sum(durations) / len(durations),
    )


def two_hand_sync_error(left_times, right_times, tolerance_s=0.10):
    """Synchronisation error between the two hands' event streams.

    Pairs each left timestamp with the nearest unclaimed right timestamp within
    ``tolerance_s`` and reports the absolute difference. Unmatched events are
    counted rather than dropped, because a hand that produced no event is a
    synchronisation failure, not an absent measurement.

    Times must be on ONE clock: this function takes no offset, because applying
    a per-hand offset would hide exactly the fault it is meant to measure.
    """
    left = sorted(float(t) for t in left_times)
    right = sorted(float(t) for t in right_times)
    if not left and not right:
        raise MetricRefusal(REFUSAL_EMPTY_INPUT, "no events for either hand")
    _require_finite_times(left, "left")
    _require_finite_times(right, "right")
    # Finiteness first: NaN passes a bare ``<= 0.0`` test, and a NaN tolerance
    # then matches every candidate.
    if not math.isfinite(float(tolerance_s)):
        raise MetricRefusal(
            REFUSAL_INVALID_TOLERANCE,
            "tolerance_s must be finite; got {!r}".format(tolerance_s),
            detail={"tolerance_s": float(tolerance_s)})
    if tolerance_s <= 0.0:
        raise ValueError("tolerance_s must be positive")

    used = set()
    deltas: List[float] = []
    for timestamp in left:
        best = None
        for index, other in enumerate(right):
            if index in used:
                continue
            delta = abs(other - timestamp)
            if delta > tolerance_s:
                continue
            if best is None or delta < best[0]:
                best = (delta, index)
        if best is not None:
            used.add(best[1])
            deltas.append(best[0])

    if not deltas:
        return SyncResult(tolerance_s=float(tolerance_s), pair_count=0,
                          unmatched_left=len(left), unmatched_right=len(right),
                          p50_s=0.0, p95_s=0.0, p99_s=0.0, maximum_s=0.0)

    return SyncResult(
        tolerance_s=float(tolerance_s),
        pair_count=len(deltas),
        unmatched_left=len(left) - len(deltas),
        unmatched_right=len(right) - len(deltas),
        p50_s=percentile(deltas, 0.50),
        p95_s=percentile(deltas, 0.95),
        p99_s=percentile(deltas, 0.99),
        maximum_s=max(deltas),
    )


# ---------------------------------------------------------------- self-check ---

def _demo():  # pragma: no cover - manual diagnostics only
    print("CER('hello', 'helo')      =", "%.6f" % cer("hello", "helo").cer)
    print("edit breakdown sub/ins/del=", edit_breakdown("hello", "hallo"))
    print("raw/corrected WPM          =", tuple(
        "%.4f" % v for v in (lambda r: (r.raw_wpm, r.corrected_wpm))(
            wpm("the quick brown fox", "the quik brown fox", 12.0))))
    print("KSPC                       =", "%.6f" % kspc(12, None, "hello").kspc)
    print("CER empty reference refused:", end=" ")
    try:
        cer("", "abc")
    except MetricRefusal as exc:
        print(exc.code)
    print("finger accuracy without truth refused:", end=" ")
    try:
        confusion([FingerPair("Index", None)])
    except MetricRefusal as exc:
        print(exc.code)
    print("latency p50/p95/p99 (ms)   =", tuple(
        "%.2f" % v for v in (lambda r: (r.p50_s * 1000, r.p95_s * 1000,
                                        r.p99_s * 1000))(
            latency_percentiles([(0.0, 0.01), (0.0, 0.02), (0.0, 0.03),
                                 (0.0, 0.04), (0.0, 0.05)],
                                "stimulus_onset->output_onset"))))


if __name__ == "__main__":
    _demo()
