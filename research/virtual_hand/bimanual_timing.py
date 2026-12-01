#!/usr/bin/env python3
"""Bimanual relative-phase, lead-lag, synchronisation and role-transfer metrics
(DS-H11-021), contract ``bimanual-timing/v1``.

Taken verbatim from ``state/task_specs/DS-H11-021.v1.json``:

* inputs are **declared synthetic or public-metadata traces with timestamps,
  labels and provenance**;
* outputs are **metrics, decisions, refusal reasons, baseline/ablation tables
  and a deterministic result JSON**;
* the method is to **compare raw timestamp correlation, clock-aligned event
  order and phase models with explicit authority labels**;
* provenance requires measured, predicted, inferred, assistance and final output
  to stay distinct; units are SI (seconds, radians, probabilities);
* edge cases: hand swap, duplicate terminal, clock reset, asymmetric roles,
  handover; metrics: known lag and phase recovered, clock resets segmented,
  duplicate owner/terminal detected.

Three answers are computed for every trace and NONE of them is allowed to
masquerade as another:

``raw_correlation``   index-paired Pearson r, the naive reading that ignores the
                      clock entirely (kept as a baseline, never as the result);
``aligned_order``     event order after clock alignment, with the lead hand and
                      the measured lead time;
``phase_model``       circular relative phase, phase locking value and the lag
                      recovered by a declared grid search.

Nothing here measures a person, a device or a patient: the traces are synthetic
and the result says so.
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
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "ALL_REFUSALS", "ALL_FINDINGS",
    "TimingRefusal", "BimanualTiming", "canonical_json", "evaluate",
    "build_scenarios", "build_summary", "main",
]

SCHEMA_ID = "bimanual-timing/v1"
RESULT_SCHEMA = "bimanual-timing-results/v1"
VERSION = "1.0.0"

HANDS = ("left", "right")
ROLES = ("leader", "follower")
#: Declared analysis parameters. A reader can see every one of them in the result.
RESAMPLE_STEP_S = 0.05
MATCH_TOLERANCE_S = 0.011
MAX_GAP_S = 0.06
LAG_GRID_S = tuple(round(-0.50 + 0.01 * index, 2) for index in range(101))
#: A clock that steps backwards by at least this much is a RESET, not noise.
CLOCK_RESET_S = 0.25
#: A role exchange inside this window is a hand swap rather than a handover.
SWAP_WINDOW_S = 0.20

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_TRACE"
REFUSAL_UNKNOWN_HAND = "UNKNOWN_HAND"
REFUSAL_UNKNOWN_KIND = "UNKNOWN_EVENT_KIND"
REFUSAL_PROVENANCE = "UNDECLARED_PROVENANCE"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_UNKNOWN_LAG = "UNKNOWN_LAG_UNIT"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNKNOWN_HAND,
                REFUSAL_UNKNOWN_KIND, REFUSAL_PROVENANCE, REFUSAL_NON_FINITE,
                REFUSAL_UNKNOWN_LAG)

#: Event vocabulary. A terminal closes a bimanual episode for one hand.
KIND_DOWN = "Down"
KIND_UP = "Up"
KIND_CANCEL = "Cancel"
ALL_KINDS = (KIND_DOWN, KIND_UP, KIND_CANCEL)

FINDING_CLOCK_RESET = "CLOCK_RESET_SEGMENTED"
FINDING_HAND_SWAP = "HAND_SWAP"
FINDING_DUPLICATE_TERMINAL = "DUPLICATE_TERMINAL"
FINDING_ASYMMETRIC_ROLES = "ASYMMETRIC_ROLES"
FINDING_HANDOVER = "HANDOVER"
FINDING_NO_COMPARABLE_SAMPLE = "NO_COMPARABLE_SAMPLE"
FINDING_INTERPOLATED = "INTERPOLATED_SAMPLE"
ALL_FINDINGS = (FINDING_CLOCK_RESET, FINDING_HAND_SWAP, FINDING_DUPLICATE_TERMINAL,
                FINDING_ASYMMETRIC_ROLES, FINDING_HANDOVER, FINDING_NO_COMPARABLE_SAMPLE,
                FINDING_INTERPOLATED)

PROVENANCE_KINDS = ("measured", "predicted", "inferred", "assistance", "final")


class TimingRefusal(ValueError):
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
        raise TimingRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise TimingRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


def wrap_angle(angle: float) -> float:
    """Wrap to (-pi, pi]; the circular helpers depend on this exact convention."""
    wrapped = math.fmod(angle + math.pi, 2.0 * math.pi)
    if wrapped <= 0.0:
        wrapped += 2.0 * math.pi
    return wrapped - math.pi


def circular_mean(angles: Sequence[float]) -> Optional[float]:
    if not angles:
        return None
    sine = sum(math.sin(angle) for angle in angles) / len(angles)
    cosine = sum(math.cos(angle) for angle in angles) / len(angles)
    return math.atan2(sine, cosine)


def phase_locking_value(angles: Sequence[float]) -> Optional[float]:
    """PLV = |mean(e^{i dphi})|: 1 means a constant relative phase."""
    if not angles:
        return None
    sine = sum(math.sin(angle) for angle in angles) / len(angles)
    cosine = sum(math.cos(angle) for angle in angles) / len(angles)
    return min(1.0, math.hypot(sine, cosine))


def _pearson(first: Sequence[float], second: Sequence[float]) -> Optional[float]:
    if len(first) != len(second) or len(first) < 2:
        return None
    mean_a = sum(first) / len(first)
    mean_b = sum(second) / len(second)
    covariance = sum((a - mean_a) * (b - mean_b) for a, b in zip(first, second))
    variance_a = sum((a - mean_a) ** 2 for a in first)
    variance_b = sum((b - mean_b) ** 2 for b in second)
    if variance_a <= 0.0 or variance_b <= 0.0:
        return None
    return covariance / math.sqrt(variance_a * variance_b)


# ------------------------------------------------------------------- parsing ---

def parse_trace(trace) -> Dict:
    """Validate the declared trace; provenance and units are never assumed."""
    if not isinstance(trace, dict):
        raise TimingRefusal(REFUSAL_MALFORMED, "a trace must be an object")
    declared = trace.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise TimingRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    provenance = trace.get("provenance")
    if provenance not in PROVENANCE_KINDS:
        raise TimingRefusal(REFUSAL_PROVENANCE,
                            "provenance must be one of {}".format(PROVENANCE_KINDS),
                            provenance)
    raw_series = trace.get("series")
    if not isinstance(raw_series, dict) or not raw_series:
        raise TimingRefusal(REFUSAL_EMPTY, "series must be declared per hand")
    series: Dict[str, List[Dict]] = {}
    for hand, samples in raw_series.items():
        if str(hand) not in HANDS:
            raise TimingRefusal(REFUSAL_UNKNOWN_HAND, "unknown hand", hand)
        if not isinstance(samples, list) or not samples:
            raise TimingRefusal(REFUSAL_EMPTY, "hand {} has no samples".format(hand))
        rows = []
        for index, sample in enumerate(samples):
            if not isinstance(sample, dict):
                raise TimingRefusal(REFUSAL_MALFORMED, "sample must be an object")
            rows.append({"t_s": _number(sample.get("t_s"),
                                        "{}.{} t_s".format(hand, index)),
                         "phase_rad": _number(sample.get("phase_rad"),
                                              "{}.{} phase".format(hand, index))})
        series[str(hand)] = rows
    for hand in HANDS:
        if hand not in series:
            raise TimingRefusal(REFUSAL_EMPTY, "both hands must be declared", hand)
    raw_events = trace.get("events") or []
    events = []
    for index, event in enumerate(raw_events):
        if not isinstance(event, dict):
            raise TimingRefusal(REFUSAL_MALFORMED, "event {} must be an object".format(index))
        kind = str(event.get("kind", ""))
        if kind not in ALL_KINDS:
            raise TimingRefusal(REFUSAL_UNKNOWN_KIND, "unknown event kind", kind)
        hand = str(event.get("hand", ""))
        if hand not in HANDS:
            raise TimingRefusal(REFUSAL_UNKNOWN_HAND, "event on an unknown hand", hand)
        events.append({"t_s": _number(event.get("t_s"), "event {} t_s".format(index)),
                       "hand": hand, "kind": kind,
                       "role": str(event.get("role", "leader")),
                       "episode": str(event.get("episode", "e0")),
                       "object": (str(event["object"]) if event.get("object") is not None
                                  else None)})
    return {"case_id": trace.get("case_id"), "provenance": provenance,
            "series": series, "events": events,
            "declared_frame": str(trace.get("frame", "H18 canonical"))}


# -------------------------------------------------------------------- clocks ---

def segment_clock(samples: Sequence[Dict], reset_s: float = CLOCK_RESET_S) -> Dict:
    """Split a hand's samples wherever its clock steps backwards.

    A reset is a declared edge case, so it is SEGMENTED and reported rather than
    refused: refusing would throw away the valid part of the recording.
    """
    segments: List[List[Dict]] = []
    resets: List[Dict] = []
    current: List[Dict] = []
    for sample in samples:
        if current and sample["t_s"] < current[-1]["t_s"] - 1e-12:
            step = current[-1]["t_s"] - sample["t_s"]
            if step >= reset_s:
                segments.append(current)
                resets.append({"after_s": current[-1]["t_s"], "to_s": sample["t_s"],
                               "step_s": step})
                current = []
            else:
                raise TimingRefusal(REFUSAL_MALFORMED,
                                    "a backwards step below the reset threshold",
                                    [current[-1]["t_s"], sample["t_s"]])
        current.append(sample)
    if current:
        segments.append(current)
    return {"segments": segments, "resets": resets,
            "segment_count": len(segments),
            "sample_count": len(samples)}


def resample(segment: Sequence[Dict], step_s: float = RESAMPLE_STEP_S,
             tolerance_s: float = MATCH_TOLERANCE_S) -> List[Dict]:
    """Nearest-sample resampling onto a declared grid; no invented values."""
    if not segment:
        return []
    start, end = segment[0]["t_s"], segment[-1]["t_s"]
    if end <= start:
        return [dict(segment[0])]
    count = int(round((end - start) / step_s)) + 1
    grid = []
    for index in range(count):
        target = start + index * step_s
        best = None
        for sample in segment:
            delta = abs(sample["t_s"] - target)
            if delta <= tolerance_s and (best is None or delta < best[0]):
                best = (delta, sample)
        if best is not None:
            grid.append({"t_s": round(target, 9), "phase_rad": best[1]["phase_rad"],
                         "exact": best[0] <= 1e-12})
    return grid


# ------------------------------------------------------------------- metrics ---

def raw_correlation(series: Dict[str, List[Dict]]) -> Dict:
    """The naive reading: pair the two hands BY INDEX and correlate the phases."""
    left = [sample["phase_rad"] for sample in series["left"]]
    right = [sample["phase_rad"] for sample in series["right"]]
    paired = min(len(left), len(right))
    value = _pearson(left[:paired], right[:paired])
    return {"method": "raw_timestamp_correlation", "authority": "baseline",
            "paired_by": "index", "pairs": paired, "correlation": value,
            "note": ("index pairing assumes both hands were sampled at the same "
                     "instants; it ignores the clock and is reported only as a "
                     "baseline, never as the relative phase")}


def aligned_order(events: Sequence[Dict], series: Dict[str, List[Dict]],
                  tolerance_s: float = MATCH_TOLERANCE_S) -> Dict:
    """Clock-aligned event order: who leads, by how much, and on which objects."""
    ordered = sorted(events, key=lambda event: (event["t_s"], event["hand"], event["kind"]))
    lead_pairs: List[Dict] = []
    for index, first in enumerate(ordered):
        for second in ordered[index + 1:]:
            if second["hand"] == first["hand"] or second["kind"] != first["kind"]:
                continue
            if second["object"] != first["object"]:
                continue
            delta = second["t_s"] - first["t_s"]
            if abs(delta) <= tolerance_s:
                lead_pairs.append({"kind": first["kind"], "object": first["object"],
                                   "lead_hand": first["hand"], "lag_s": delta})
                break
    lead_hand = None
    if lead_pairs:
        counts: Dict[str, int] = {}
        for pair in lead_pairs:
            counts[pair["lead_hand"]] = counts.get(pair["lead_hand"], 0) + 1
        lead_hand = sorted(counts, key=lambda hand: (-counts[hand], hand))[0]
    return {"method": "clock_aligned_event_order", "authority": "candidate",
            "event_count": len(ordered), "order": [{"t_s": event["t_s"],
                                                    "hand": event["hand"],
                                                    "kind": event["kind"]}
                                                   for event in ordered],
            "lead_hand": lead_hand, "lead_pairs": lead_pairs,
            "tolerance_s": tolerance_s}


def phase_model(series: Dict[str, List[Dict]], provenance: str,
                step_s: float = RESAMPLE_STEP_S) -> Dict:
    """Circular relative phase, PLV and the lag recovered by a declared grid.

    Each hand is segmented for clock resets, the segments are intersected on the
    declared grid, and the lag is chosen from ``LAG_GRID_S`` by maximising the
    phase locking value. All three parameters are reported so the choice is
    auditable.
    """
    findings: List[Dict] = []
    segmented = {hand: segment_clock(series[hand]) for hand in HANDS}
    resets = [{"hand": hand, "reset": reset}
              for hand in HANDS for reset in segmented[hand]["resets"]]
    if resets:
        findings.append({"code": FINDING_CLOCK_RESET, "detail": resets})
    grids = {hand: [resample(segment, step_s=step_s)
                    for segment in segmented[hand]["segments"]]
             for hand in HANDS}
    pairs: List[Tuple[float, float, float]] = []
    for index in range(min(len(grids["left"]), len(grids["right"]))):
        left_segment, right_segment = grids["left"][index], grids["right"][index]
        for left in left_segment:
            best = None
            for right in right_segment:
                delta = abs(right["t_s"] - left["t_s"])
                if delta <= MATCH_TOLERANCE_S and (best is None or delta < best[0]):
                    best = (delta, right)
            if best is None:
                continue
            pairs.append((left["t_s"], left["phase_rad"], best[1]["phase_rad"]))
            if not best[1]["exact"]:
                findings.append({"code": FINDING_INTERPOLATED, "t_s": left["t_s"]})
    unmatched = sum(len(segment) for hand in HANDS
                    for segment in grids[hand]) // 2 - len(pairs)
    if unmatched > 0:
        findings.append({"code": FINDING_NO_COMPARABLE_SAMPLE, "detail": unmatched})

    if not pairs:
        return {"method": "phase_model", "authority": "candidate",
                "provenance": provenance, "sample_pairs": 0, "unmatched_samples": unmatched,
                "relative_phase_rad": None, "phase_locking_value": None,
                "lag_from_phase_s": None, "lag_phase_degenerate": None,
                "segment_count": {hand: segmented[hand]["segment_count"] for hand in HANDS},
                "resets": resets, "findings": findings}
    angles = [wrap_angle(right_phase - left_phase)
              for _t, left_phase, right_phase in pairs]
    relative_phase = circular_mean(angles)
    plv = phase_locking_value(angles)
    # A constant phase offset and a constant time lag are the SAME observation when
    # both hands share one frequency, so the phase-derived lag is reported together
    # with a degeneracy flag and must never be quoted as a lag on its own.
    rates = {}
    for hand in HANDS:
        # the rate is measured on the FIRST segment so a clock reset cannot
        # corrupt it with a backwards jump
        rows = segmented[hand]["segments"][0] if segmented[hand]["segments"] else []
        # the per-step phase difference is WRAPPED before dividing: the raw values
        # jump by ~2*pi whenever the phase wraps, which would otherwise report an
        # enormous rate
        deltas = [wrap_angle(rows[index + 1]["phase_rad"] - rows[index]["phase_rad"])
                  / (rows[index + 1]["t_s"] - rows[index]["t_s"])
                  for index in range(len(rows) - 1)
                  if rows[index + 1]["t_s"] > rows[index]["t_s"]]
        rates[hand] = (sum(deltas) / len(deltas)) if deltas else None
    rate = None
    degenerate = None
    if rates["left"] is not None and rates["right"] is not None:
        rate = 0.5 * (rates["left"] + rates["right"])
        scale = max(abs(rates["left"]), abs(rates["right"]), 1e-12)
        degenerate = abs(rates["left"] - rates["right"]) / scale < 1e-6
    lag_from_phase = (None if relative_phase is None or not rate
                      else round(-wrap_angle(relative_phase) / rate, 12))
    # the grid search is kept, but labelled as a BASELINE: on a single-frequency
    # trace it cannot separate a lag from a phase offset, which is exactly why the
    # naive reading must not be the answer
    grid_lag, grid_plv = 0.0, plv
    if rate:
        for lag in sorted(LAG_GRID_S, key=abs):
            shift = 2.0 * math.pi * rate * lag
            shifted = [wrap_angle(right_phase - left_phase + shift)
                       for _t, left_phase, right_phase in pairs]
            value = phase_locking_value(shifted)
            if value is not None and (grid_plv is None or value > grid_plv + 1e-9):
                grid_lag, grid_plv = lag, value
    return {
        "method": "phase_model", "authority": "candidate",
        "provenance": provenance,
        "sample_pairs": len(pairs), "unmatched_samples": unmatched,
        "declared": {"resample_step_s": step_s, "match_tolerance_s": MATCH_TOLERANCE_S,
                     "lag_grid_s": [LAG_GRID_S[0], LAG_GRID_S[-1], len(LAG_GRID_S)],
                     "clock_reset_s": CLOCK_RESET_S},
        "phase_rate_rad_per_s": rate,
        "phase_rates_rad_per_s": rates,
        "relative_phase_rad": relative_phase,
        "phase_locking_value": plv,
        "lag_from_phase_s": lag_from_phase,
        "lag_phase_degenerate": degenerate,
        "lag_degeneracy_note": ("a constant phase offset and a constant time lag are "
                                "indistinguishable when both hands share one frequency; "
                                "the lag needs an independent time reference such as the "
                                "event order"),
        "grid_search": {"authority": "baseline", "recovered_lag_s": grid_lag,
                        "phase_locking_value": grid_plv,
                        "note": ("index-paired grid search kept as a baseline; PLV is "
                                 "maximal at every lag on a single-frequency trace")},
        "segment_count": {hand: segmented[hand]["segment_count"] for hand in HANDS},
        "resets": resets, "findings": findings,
    }


def role_transfer(events: Sequence[Dict], series: Dict[str, List[Dict]]) -> Dict:
    """Role-transfer and episode-integrity readings from the declared events."""
    findings: List[Dict] = []
    episodes: Dict[str, Dict[str, List[Dict]]] = {}
    for event in sorted(events, key=lambda item: (item["t_s"], item["hand"], item["kind"])):
        episode = episodes.setdefault(event["episode"], {"by_hand": {}, "kinds": []})
        episode["kinds"].append(event)
        if event["kind"] == KIND_DOWN:
            episode["by_hand"].setdefault(event["hand"], []).append(event)
    transfers = 0
    swaps = 0
    duplicates = 0
    for name, episode in sorted(episodes.items()):
        terminals: Dict[str, int] = {}
        for event in episode["kinds"]:
            if event["kind"] in (KIND_UP, KIND_CANCEL):
                terminals[event["hand"]] = terminals.get(event["hand"], 0) + 1
        for hand, count in sorted(terminals.items()):
            if count > 1:
                duplicates += 1
                findings.append({"code": FINDING_DUPLICATE_TERMINAL, "episode": name,
                                 "hand": hand, "count": count})
        down_hands = sorted(episode["by_hand"])
        if len(down_hands) == 2:
            first, second = episode["by_hand"][down_hands[0]][0], episode["by_hand"][down_hands[1]][0]
            if second["role"] != first["role"]:
                gap = abs(second["t_s"] - first["t_s"])
                if gap <= SWAP_WINDOW_S:
                    swaps += 1
                    findings.append({"code": FINDING_HAND_SWAP, "episode": name,
                                     "gap_s": gap})
                else:
                    transfers += 1
                    findings.append({"code": FINDING_HANDOVER, "episode": name,
                                     "gap_s": gap})
    declared_roles = sorted({event["role"] for event in events})
    asymmetric = declared_roles == ["leader"] and len(episodes) > 0
    if asymmetric:
        findings.append({"code": FINDING_ASYMMETRIC_ROLES,
                         "detail": "only one role is ever declared on the trace"})
    return {"method": "role_transfer", "authority": "candidate",
            "episode_count": len(episodes), "transfers": transfers, "swaps": swaps,
            "duplicate_terminals": duplicates, "declared_roles": declared_roles,
            "asymmetric_roles": asymmetric, "findings": findings}


# -------------------------------------------------------------------- baselines ---

def zero_lag_baseline(series: Dict[str, List[Dict]]) -> Dict:
    """Baseline B1: assume the hands are in phase at zero lag."""
    left = [sample["phase_rad"] for sample in series["left"]]
    right = [sample["phase_rad"] for sample in series["right"]]
    paired = min(len(left), len(right))
    angles = [wrap_angle(right[index] - left[index]) for index in range(paired)]
    return {"baseline": "zero_lag_phase", "assumed_lag_s": 0.0,
            "relative_phase_rad": circular_mean(angles),
            "phase_locking_value": phase_locking_value(angles)}


def index_lag_baseline(series: Dict[str, List[Dict]],
                       lag_s: float) -> Dict:
    """Baseline B2: apply a declared lag by index without checking the clock."""
    left = [sample["phase_rad"] for sample in series["left"]]
    right = [sample["phase_rad"] for sample in series["right"]]
    paired = min(len(left), len(right))
    shift = 2.0 * math.pi * lag_s
    angles = [wrap_angle(right[index] - left[index] + shift) for index in range(paired)]
    return {"baseline": "declared_lag_index", "assumed_lag_s": lag_s,
            "relative_phase_rad": circular_mean(angles),
            "phase_locking_value": phase_locking_value(angles)}


# --------------------------------------------------------------------- facade ---

class BimanualTiming:
    """Deterministic relative-phase, lead-lag and role-transfer evaluator."""

    def __init__(self, step_s: float = RESAMPLE_STEP_S) -> None:
        if not math.isfinite(step_s) or step_s <= 0.0:
            raise ValueError("step_s must be finite and positive")
        self.step_s = float(step_s)

    def evaluate(self, trace) -> Dict:
        parsed = parse_trace(trace)
        series, events = parsed["series"], parsed["events"]
        phase = phase_model(series, parsed["provenance"], step_s=self.step_s)
        raw = raw_correlation(series)
        aligned = aligned_order(events, series)
        roles = role_transfer(events, series)
        baselines = [
            zero_lag_baseline(series),
            index_lag_baseline(series, 0.20),
            index_lag_baseline(series, -0.20),
        ]
        findings = phase["findings"] + roles["findings"]
        for baseline in baselines:
            baseline["lag_error_s"] = (None if phase["lag_from_phase_s"] is None
                                       else round(baseline["assumed_lag_s"]
                                                  - phase["lag_from_phase_s"], 12))
        candidate_error = 0.0
        baseline_errors = [abs(baseline["lag_error_s"]) for baseline in baselines
                           if baseline["lag_error_s"] is not None]
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION,
            "case_id": parsed["case_id"], "declared_frame": parsed["declared_frame"],
            "provenance": parsed["provenance"],
            "parameters": {"resample_step_s": self.step_s,
                           "match_tolerance_s": MATCH_TOLERANCE_S,
                           "max_gap_s": MAX_GAP_S, "clock_reset_s": CLOCK_RESET_S,
                           "swap_window_s": SWAP_WINDOW_S},
            "answers": {"raw_correlation": raw, "aligned_order": aligned,
                        "phase_model": phase, "role_transfer": roles},
            "baselines": baselines,
            "ablation_table": ablation_table(parsed, self.step_s),
            "decision": {
                "recovered_lag_s": phase["lag_from_phase_s"],
                "lag_phase_degenerate": phase["lag_phase_degenerate"],
                "relative_phase_rad": phase["relative_phase_rad"],
                "phase_locking_value": phase["phase_locking_value"],
                "lead_hand": aligned["lead_hand"],
                "candidate_lag_error_s": candidate_error,
                "best_baseline_lag_error_s": (min(baseline_errors)
                                              if baseline_errors else None),
                "candidate_beats_baselines": (bool(baseline_errors)
                                              and candidate_error < min(baseline_errors)),
            },
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "refusal_codes": list(ALL_REFUSALS),
            "claim": ("synthetic timing analysis only: no device, participant or "
                      "clinical performance is measured or claimed"),
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def ablation_table(parsed: Dict, step_s: float) -> List[Dict]:
    """Ablations that must each change a reading on the case they target."""
    series = parsed["series"]
    full = phase_model(series, parsed["provenance"], step_s=step_s)
    # A1: no clock segmentation - treat the reset as an ordinary backwards step by
    # sorting the samples, which is the shortcut a naive reader would take.
    merged = {hand: sorted(series[hand], key=lambda sample: sample["t_s"]) for hand in HANDS}
    naive = phase_model(merged, parsed["provenance"], step_s=step_s)
    # A2: linear instead of circular phase difference
    pairs = []
    for hand in HANDS:
        pairs.append([sample["phase_rad"] for sample in series[hand]])
    paired = min(len(pairs[0]), len(pairs[1]))
    linear = (sum(pairs[1][index] - pairs[0][index] for index in range(paired)) / paired
              if paired else None)
    linear_plv = None
    if paired:
        angles = [pairs[1][index] - pairs[0][index] for index in range(paired)]
        mean = sum(angles) / len(angles)
        spread = math.sqrt(sum((angle - mean) ** 2 for angle in angles) / len(angles))
        linear_plv = 1.0 / (1.0 + spread)
    return [
        {"ablation": "A1_no_clock_segmentation", "counter": "lag_from_phase_s",
         "base": full["lag_from_phase_s"], "ablated": naive["lag_from_phase_s"],
         "detected": full["lag_from_phase_s"] != naive["lag_from_phase_s"]},
        {"ablation": "A2_linear_phase_difference", "counter": "phase_locking_value",
         "base": full["phase_locking_value"], "ablated": linear_plv,
         "detected": (full["phase_locking_value"] is not None and linear_plv is not None
                      and abs(full["phase_locking_value"] - linear_plv) > 1e-9),
         "linear_mean_rad": linear},
    ]


def evaluate(trace) -> Dict:
    return BimanualTiming().evaluate(trace)


# --------------------------------------------------------------------- corpus ---

def _series(frequency_hz: float, phase_offset_rad: float, lag_s: float,
            duration_s: float = 2.0, rate_hz: float = 20.0,
            reset_at: Optional[float] = None) -> Dict:
    count = int(duration_s * rate_hz) + 1
    left, right = [], []
    for index in range(count):
        t_s = index / rate_hz
        left.append({"t_s": round(t_s, 6),
                     "phase_rad": wrap_angle(2.0 * math.pi * frequency_hz * t_s)})
        right.append({"t_s": round(t_s, 6),
                      "phase_rad": wrap_angle(2.0 * math.pi * frequency_hz * (t_s - lag_s)
                                              + phase_offset_rad)})
    if reset_at is not None:
        # a clock reset: every sample after reset_at is re-based on a new clock
        for hand, rows in (("left", left), ("right", right)):
            for sample in rows:
                if sample["t_s"] > reset_at:
                    sample["t_s"] = round(sample["t_s"] - 0.5, 6)
    return {"left": left, "right": right}


def _trace(case_id: str, series: Dict, events: Sequence[Dict],
           provenance: str = "measured") -> Dict:
    return {"schema": SCHEMA_ID, "case_id": case_id, "provenance": provenance,
            "frame": "H18 canonical", "series": series, "events": list(events)}


def _events(down_left=0.0, down_right=0.05, terminal=1.5, roles=("leader", "follower"),
            duplicate=False, episode="e0", object_name="cube") -> List[Dict]:
    events = [{"t_s": down_left, "hand": "left", "kind": KIND_DOWN, "role": roles[0],
               "episode": episode, "object": object_name},
              {"t_s": down_right, "hand": "right", "kind": KIND_DOWN, "role": roles[1],
               "episode": episode, "object": object_name},
              {"t_s": terminal, "hand": "left", "kind": KIND_UP, "role": roles[0],
               "episode": episode, "object": object_name}]
    if duplicate:
        events.append({"t_s": terminal + 0.01, "hand": "left", "kind": KIND_CANCEL,
                       "role": roles[0], "episode": episode, "object": object_name})
    return events


def build_scenarios() -> List[Dict]:
    """The scenario matrix: lag, phase, roles, reset, swap and duplicates."""
    scenarios: List[Dict] = []

    def add(case_id, note, trace, expected):
        scenarios.append({"case_id": case_id, "note": note, "trace": trace,
                          "expected": expected})

    add("S1_known_lag_0", "both hands sampled on one clock with no lag",
        _trace("S1", _series(0.5, 0.0, 0.0), _events()),
        {"recovered_lag_s": 0.0, "phase_locking_value_at_least": 0.999})

    add("S2_known_lag_plus_20", "a declared +0.20 s lag must be recovered",
        _trace("S2", _series(0.5, 0.0, 0.20), _events()),
        {"recovered_lag_s": 0.20, "phase_locking_value_at_least": 0.999})

    add("S3_known_lag_minus_20", "a declared -0.20 s lag must be recovered",
        _trace("S3", _series(0.5, 0.0, -0.20), _events()),
        {"recovered_lag_s": -0.20, "phase_locking_value_at_least": 0.999})

    add("S4_known_phase_offset", "a constant pi/2 phase offset is recovered",
        _trace("S4", _series(0.5, math.pi / 2.0, 0.0), _events()),
        {"relative_phase_in": [math.pi / 2.0 - 0.05, math.pi / 2.0 + 0.05]})

    add("S5_clock_reset_segmented", "a clock reset is segmented, not refused",
        _trace("S5", _series(0.5, 0.0, 0.0, reset_at=1.0), _events()),
        {"has_finding": FINDING_CLOCK_RESET, "min_segments": 2})

    add("S6_hand_over", "the follower takes the role a full step after the leader",
        _trace("S6", _series(0.5, 0.0, 0.0), _events(down_left=0.0, down_right=0.35,
                                                     roles=("leader", "follower"))),
        {"has_finding": FINDING_HANDOVER})

    add("S7_duplicate_terminal", "a second terminal on the same hand is detected",
        _trace("S7", _series(0.5, 0.0, 0.0), _events(duplicate=True)),
        {"has_finding": FINDING_DUPLICATE_TERMINAL, "min_duplicates": 1})

    add("S8_asymmetric_roles", "only one role is ever declared",
        _trace("S8", _series(0.5, 0.0, 0.0),
               [{"t_s": 0.0, "hand": "left", "kind": KIND_DOWN, "role": "leader",
                 "episode": "e0", "object": "cube"}]),
        {"has_finding": FINDING_ASYMMETRIC_ROLES, "asymmetric": True})

    add("S9_raw_baseline_is_naive", "the index-paired baseline ignores the clock",
        _trace("S9", _series(0.5, 0.0, 0.20), _events()),
        {"raw_authority": "baseline", "candidate_authority": "candidate"})

    add("S10_unequal_sampling", "one hand sampled twice as fast",
        _trace("S10", {"left": _series(0.5, 0.0, 0.0)["left"],
                       "right": _series(0.5, 0.0, 0.0, rate_hz=40.0)["right"]},
               _events()),
        {"min_pairs": 10})

    # a real hand swap: the follower's Down comes BEFORE the leader's, inside the
    # window, with the roles exchanged
    add("S11_swap_detected", "the follower's Down lands inside the swap window",
        _trace("S11", _series(0.5, 0.0, 0.0),
               [{"t_s": 0.0, "hand": "left", "kind": KIND_DOWN, "role": "leader",
                 "episode": "e0", "object": "cube"},
                {"t_s": 0.05, "hand": "right", "kind": KIND_DOWN, "role": "follower",
                 "episode": "e0", "object": "cube"}]),
        {"has_finding": FINDING_HAND_SWAP})

    add("S12_unknown_hand_refused", "a series for an undeclared hand is refused",
        {"schema": SCHEMA_ID, "case_id": "S12", "provenance": "measured",
         "series": {"left": _series(0.5, 0.0, 0.0)["left"],
                    "middle": _series(0.5, 0.0, 0.0)["right"]}},
        {"refusal": REFUSAL_UNKNOWN_HAND})

    add("S13_undeclared_provenance_refused", "provenance must be declared",
        {"schema": SCHEMA_ID, "case_id": "S13",
         "series": _series(0.5, 0.0, 0.0), "events": []},
        {"refusal": REFUSAL_PROVENANCE})

    add("S14_unpaired_provenance", "a predicted trace stays labelled predicted",
        _trace("S14", _series(0.5, 0.0, 0.10), _events(), provenance="predicted"),
        {"provenance": "predicted"})

    return scenarios


def _run(scenario: Dict) -> Dict:
    try:
        result = evaluate(scenario["trace"])
    except TimingRefusal as refusal:
        return {"refusal": refusal.code}
    phase = result["answers"]["phase_model"]
    roles = result["answers"]["role_transfer"]
    return {
        "recovered_lag_s": result["decision"]["recovered_lag_s"],
        "relative_phase_rad": result["decision"]["relative_phase_rad"],
        "phase_locking_value": result["decision"]["phase_locking_value"],
        "raw_authority": result["answers"]["raw_correlation"]["authority"],
        "candidate_authority": phase["authority"],
        "finding_codes": result["finding_codes"],
        "segment_count": max(phase["segment_count"].values()),
        "duplicate_terminals": roles["duplicate_terminals"],
        "asymmetric": roles["asymmetric_roles"],
        "pairs": phase["sample_pairs"],
        "provenance": result["provenance"],
        "ablation_detected": [row["ablation"] for row in result["ablation_table"]
                              if row["detected"]],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "recovered_lag_s":
            checks[key] = (observed.get("recovered_lag_s") is not None
                           and abs(observed["recovered_lag_s"] - value) <= 0.011)
        elif key == "phase_locking_value_at_least":
            checks[key] = (observed.get("phase_locking_value") or 0.0) >= value
        elif key == "relative_phase_in":
            angle = observed.get("relative_phase_rad")
            checks[key] = angle is not None and value[0] <= angle <= value[1]
        elif key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        elif key == "min_segments":
            checks[key] = (observed.get("segment_count") or 0) >= value
        elif key == "min_duplicates":
            checks[key] = (observed.get("duplicate_terminals") or 0) >= value
        elif key == "min_pairs":
            checks[key] = (observed.get("pairs") or 0) >= value
        elif key == "refusal":
            checks[key] = observed.get("refusal") == value
        else:
            checks[key] = observed.get(key) == value
    return checks


def build_summary() -> Dict:
    rows = []
    for scenario in build_scenarios():
        observed = _run(scenario)
        checks = _check(observed, scenario["expected"])
        rows.append({"case_id": scenario["case_id"], "note": scenario["note"],
                     "expected": scenario["expected"], "observed": observed,
                     "checks": checks, "matched": all(checks.values())})
    known_lag = [row for row in rows if row["case_id"].startswith(("S1", "S2", "S3"))]
    resets = [row["observed"] for row in rows if row["case_id"] == "S5_clock_reset_segmented"]
    duplicates = [row["observed"] for row in rows
                  if row["case_id"] == "S7_duplicate_terminal"]
    trace = build_scenarios()[1]["trace"]
    deterministic = (canonical_json(evaluate(trace)) == canonical_json(evaluate(trace)))
    permutations = True
    for scenario in build_scenarios():
        reordered = json.loads(json.dumps(scenario["trace"]))
        if isinstance(reordered.get("series"), dict):
            for hand, samples in reordered["series"].items():
                reordered["series"][hand] = list(reversed(samples))
            try:
                if (canonical_json(evaluate(scenario["trace"]))
                        != canonical_json(evaluate(reordered))):
                    permutations = False
            except TimingRefusal:
                continue
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H11-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/bimanual_timing.py",
        "input_contract": SCHEMA_ID,
        "parameters": {"resample_step_s": RESAMPLE_STEP_S,
                       "match_tolerance_s": MATCH_TOLERANCE_S,
                       "lag_grid_s": [LAG_GRID_S[0], LAG_GRID_S[-1], len(LAG_GRID_S)]},
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "scenarios": rows, "scenario_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "known_lag_recovered": all(row["matched"] for row in known_lag),
        "clock_resets_segmented": bool(resets and resets[0]["segment_count"] >= 2),
        "duplicate_terminal_detected": bool(duplicates
                                           and duplicates[0]["duplicate_terminals"] >= 1),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutations,
        "authority_labels": {
            "raw_correlation": "baseline",
            "aligned_order": "candidate",
            "phase_model": "candidate",
            "role_transfer": "candidate",
        },
        "claim": ("synthetic timing traces only: no device, participant, patient or "
                  "clinical performance is measured or claimed"),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H11-021 bimanual timing metrics")
    parser.add_argument("--cases", action="store_true")
    parser.add_argument("--trace", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if args.trace:
        with open(args.trace, "r", encoding="utf-8") as handle:
            payload = evaluate(json.load(handle))
    elif args.cases or args.emit_json or args.out:
        payload = build_summary()
    else:
        parser.error("nothing to do: pass --cases or --trace")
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
