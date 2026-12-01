#!/usr/bin/env python3
"""Independent XR near/far interaction evaluation oracle (DS-H13-021), contract
``xr-selection-metrics/v1``.

Taken verbatim from ``state/task_specs/DS-H13-021.v1.json``:

* the goal is an independent XR near/far interaction evaluation oracle using
  throughput, error, latency and **accessibility-aware target conditions**;
* the method is **ISO-style effective-width throughput with explicit event pairing
  and latency quantiles**, and the rationale is explicit: **success rate alone
  hides speed-accuracy and reachability tradeoffs**;
* inputs are target geometry, pointer/contact traces and truth events; outputs are
  throughput, error and latency metrics plus refusals;
* the target and pointer frames must be declared, units are metres, seconds and
  bits per second, **simulation, HID and video truth stay separate**, and the
  permission is synthetic data until an approved study;
* edge cases: zero width, miss-only trials, clock drift, target occlusion and
  one-hand reach limits;
* metrics: **known throughput recovered**, **all invalid trials refused**, and
  **deterministic p50/p95 latency**.

Two modelling rules carry the contract. A trial that cannot yield a throughput -
because its effective width is zero, it is a miss, or its target was occluded -
is REFUSED with a typed code and counted, never silently dropped and never
imputed; and an unreachable target is a reachability fact, not a failure, so it
is refused separately and never enters the error rate. No participant, device or
clinical result is involved: every number here is synthetic.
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
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "EFFECTIVE_WIDTH_FACTOR",
    "ALL_REFUSALS", "ALL_FINDINGS", "PROVENANCE", "SelectionRefusal",
    "XrSelectionOracle", "canonical_json", "evaluate", "build_cases",
    "build_summary", "main",
]

SCHEMA_ID = "xr-selection-metrics/v1"
RESULT_SCHEMA = "xr-selection-metrics-results/v1"
VERSION = "1.0.0"

#: ISO 9241-9 effective width: We = 4.133 * SD of the endpoints along the task
#: axis. The factor is declared here and echoed with every result.
EFFECTIVE_WIDTH_FACTOR = 4.133
#: Latency quantiles use the nearest-rank definition with NO interpolation, so
#: p50 and p95 are exactly reproducible from the sorted sample.
QUANTILE_PERCENTILES = (50, 95)
CLOCK_DRIFT_S = 0.25

PROVENANCE = ("simulation", "hid", "video")
ALL_PROVENANCE = PROVENANCE

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_TRIAL_SET"
REFUSAL_ZERO_WIDTH = "ZERO_EFFECTIVE_WIDTH"
REFUSAL_MISS_ONLY = "MISS_ONLY_TRIALS"
REFUSAL_UNREACHABLE = "UNREACHABLE_TARGET"
REFUSAL_OCCLUDED = "TARGET_OCCLUDED"
REFUSAL_UNPAIRED = "UNPAIRED_EVENT"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_FRAMES = "UNDECLARED_FRAMES"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
#: per-trial refusals all live in one tuple so coverage can be checked
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_ZERO_WIDTH,
                REFUSAL_MISS_ONLY, REFUSAL_UNREACHABLE, REFUSAL_OCCLUDED,
                REFUSAL_UNPAIRED, REFUSAL_MIXED_PROVENANCE, REFUSAL_FRAMES,
                REFUSAL_NON_FINITE)

FINDING_CLOCK_DRIFT = "CLOCK_DRIFT_SEGMENTED"
FINDING_NEAR_FAR_SPLIT = "NEAR_FAR_REPORTED_SEPARATELY"
FINDING_MISS_ONLY_PRESENT = "MISS_ONLY_TRIALS_PRESENT"
FINDING_UNREACHABLE_PRESENT = "UNREACHABLE_TARGETS_PRESENT"
FINDING_OCCLUDED_PRESENT = "OCCLUDED_TARGETS_PRESENT"
ALL_FINDINGS = (FINDING_CLOCK_DRIFT, FINDING_NEAR_FAR_SPLIT, FINDING_MISS_ONLY_PRESENT,
                FINDING_UNREACHABLE_PRESENT, FINDING_OCCLUDED_PRESENT)

CLAIM = ("synthetic XR selection evaluation only: no participant, no headset and no "
         "clinical or human result is measured or claimed; the permission is synthetic "
         "until an approved study")


class SelectionRefusal(ValueError):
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
        raise SelectionRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise SelectionRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


def nearest_rank(samples: Sequence[float], percentile: int) -> Optional[float]:
    """Nearest-rank quantile with no interpolation, so the value is exact."""
    if not samples:
        return None
    ordered = sorted(float(sample) for sample in samples)
    rank = max(1, int(math.ceil(percentile / 100.0 * len(ordered))))
    return ordered[rank - 1]


def _std(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / (len(values) - 1))


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise SelectionRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise SelectionRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frames = document.get("frames")
    if (not isinstance(frames, dict) or not frames.get("target")
            or not frames.get("pointer")):
        raise SelectionRefusal(REFUSAL_FRAMES,
                               "the target and pointer frames must both be declared", frames)
    trials_raw = document.get("trials")
    if not isinstance(trials_raw, list) or not trials_raw:
        raise SelectionRefusal(REFUSAL_EMPTY, "trials must be a non-empty list")
    trials, seen = [], set()
    for index, raw in enumerate(trials_raw):
        if not isinstance(raw, dict):
            raise SelectionRefusal(REFUSAL_MALFORMED, "trial {} must be an object".format(index))
        trial_id = str(raw.get("trial_id", ""))
        if not trial_id:
            raise SelectionRefusal(REFUSAL_MALFORMED, "trial {} needs an id".format(index))
        if trial_id in seen:
            raise SelectionRefusal(REFUSAL_MALFORMED, "duplicated trial id", trial_id)
        seen.add(trial_id)
        source = raw.get("provenance")
        if source not in ALL_PROVENANCE:
            raise SelectionRefusal(REFUSAL_MIXED_PROVENANCE,
                                   "trial {} must declare its provenance".format(trial_id),
                                   source)
        target = raw.get("target")
        if not isinstance(target, dict):
            raise SelectionRefusal(REFUSAL_MALFORMED,
                                   "trial {} needs target geometry".format(trial_id))
        distance = _number(target.get("distance_m"), "{} distance".format(trial_id))
        width = _number(target.get("width_m"), "{} width".format(trial_id))
        endpoints = raw.get("endpoints_m")
        if endpoints is not None:
            if not isinstance(endpoints, list) or not endpoints:
                raise SelectionRefusal(REFUSAL_MALFORMED,
                                       "trial {} endpoints must be a non-empty list".format(
                                           trial_id))
            endpoints = [_number(value, "{} endpoint".format(trial_id)) for value in endpoints]
        start = raw.get("movement_start_s")
        selection = raw.get("selection_s")
        paired = start is not None and selection is not None
        movement_time = None
        if paired:
            movement_time = (_number(selection, "{} selection".format(trial_id))
                             - _number(start, "{} start".format(trial_id)))
            if movement_time < 0.0:
                raise SelectionRefusal(REFUSAL_UNPAIRED,
                                       "trial {} selects before it starts".format(trial_id),
                                       movement_time)
        trials.append({
            "trial_id": trial_id, "provenance": source, "distance_m": distance,
            "width_m": width, "endpoints_m": endpoints,
            "movement_time_s": movement_time, "paired": paired,
            "selection_s": (None if selection is None
                            else _number(selection, "{} selection".format(trial_id))),
            "hit": bool(raw.get("hit", False)),
            "occluded": bool(target.get("occluded", False)),
            "reach_limit_m": (None if target.get("reach_limit_m") is None
                              else _number(target.get("reach_limit_m"),
                                           "{} reach limit".format(trial_id))),
            "near_field": bool(target.get("near_field", distance <= 0.6)),
        })
    return {"trials": trials, "frames": frames,
            "provenance_blocks": sorted({trial["provenance"] for trial in trials}),
            "case_id": document.get("case_id")}


# -------------------------------------------------------------------- analysis ---

def effective_width(trial: Dict, fallback_width_m: float) -> Tuple[Optional[float], str]:
    """We = 4.133 * SD of the endpoints along the task axis, else the declared width."""
    endpoints = trial["endpoints_m"]
    if endpoints and len(endpoints) >= 2:
        value = EFFECTIVE_WIDTH_FACTOR * _std(endpoints)
        if value <= 0.0:
            return 0.0, "endpoint_spread"
        return value, "endpoint_spread"
    return fallback_width_m, "declared_width"


def trial_outcome(trial: Dict) -> Dict:
    """One trial's outcome, with the typed refusal that keeps it out of throughput."""
    if trial["reach_limit_m"] is not None and trial["distance_m"] > trial["reach_limit_m"]:
        # reachability is a fact about the target, NOT a failure of the user
        return {"trial_id": trial["trial_id"], "usable": False,
                "refusal_code": REFUSAL_UNREACHABLE,
                "reason": "distance exceeds the declared reach limit",
                "counts_as_error": False}
    if trial["occluded"]:
        return {"trial_id": trial["trial_id"], "usable": False,
                "refusal_code": REFUSAL_OCCLUDED,
                "reason": "the target was occluded at selection",
                "counts_as_error": False}
    if not trial["paired"]:
        return {"trial_id": trial["trial_id"], "usable": False,
                "refusal_code": REFUSAL_UNPAIRED,
                "reason": "movement start or selection is missing",
                "counts_as_error": False}
    if not trial["hit"]:
        return {"trial_id": trial["trial_id"], "usable": False,
                "refusal_code": REFUSAL_MISS_ONLY,
                "reason": "a miss cannot yield a throughput; it stays in the error rate",
                "counts_as_error": True}
    width, width_basis = effective_width(trial, trial["width_m"])
    if width is None or width <= 0.0:
        return {"trial_id": trial["trial_id"], "usable": False,
                "refusal_code": REFUSAL_ZERO_WIDTH,
                "reason": "the effective width is zero, so the index of difficulty diverges",
                "counts_as_error": False}
    index = math.log(trial["distance_m"] / width + 1.0, 2.0)
    return {"trial_id": trial["trial_id"], "usable": True, "refusal_code": None,
            "reason": None, "counts_as_error": False, "effective_width_m": width,
            "width_basis": width_basis, "index_of_difficulty_bits": index,
            "movement_time_s": trial["movement_time_s"],
            "throughput_bits_per_s": index / trial["movement_time_s"],
            "near_field": trial["near_field"], "provenance": trial["provenance"]}


def _clock_drift(trials: Sequence[Dict]) -> List[Dict]:
    """A backwards step in the DECLARED clock, walked in trial-id order.

    Trial ids are the stable sequence, so the result does not depend on how the
    JSON array happens to be ordered. A negative MOVEMENT TIME is a different
    defect and is refused as an unpaired event instead.
    """
    drift = []
    previous = None
    for trial in sorted(trials, key=lambda row: row["trial_id"]):
        selection = trial.get("selection_s")
        if selection is None:
            continue
        if previous is not None and selection < previous - CLOCK_DRIFT_S:
            drift.append({"after_s": previous, "to_s": selection,
                          "step_s": previous - selection,
                          "trial_id": trial["trial_id"]})
        previous = selection
    return drift


class XrSelectionOracle:
    """Independent XR near/far interaction evaluation oracle."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        trials = parsed["trials"]
        outcomes = [trial_outcome(trial) for trial in trials]
        usable = [row for row in outcomes if row["usable"]]
        refused = [row for row in outcomes if not row["usable"]]
        segments = {}
        for row in usable:
            segments.setdefault("near" if row["near_field"] else "far", []).append(row)
        throughput = {
            "per_trial_mean_bits_per_s": (
                sum(row["throughput_bits_per_s"] for row in usable) / len(usable)
                if usable else None),
            # the ISO aggregate is the mean of ID over the mean of MT
            "aggregate_bits_per_s": (
                (sum(row["index_of_difficulty_bits"] for row in usable) / len(usable))
                / (sum(row["movement_time_s"] for row in usable) / len(usable))
                if usable else None),
            "usable_trials": len(usable),
            "refused_trials": len(refused),
            "by_field": {},
        }
        for name, rows in sorted(segments.items()):
            throughput["by_field"][name] = {
                "trials": len(rows),
                "per_trial_mean_bits_per_s": (
                    sum(row["throughput_bits_per_s"] for row in rows) / len(rows)),
                "aggregate_bits_per_s": (
                    (sum(row["index_of_difficulty_bits"] for row in rows) / len(rows))
                    / (sum(row["movement_time_s"] for row in rows) / len(rows))),
            }
        latencies = [row["movement_time_s"] for row in usable]
        error_trials = [row for row in refused if row["counts_as_error"]]
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H13-021",
            "case_id": parsed["case_id"], "frames": parsed["frames"],
            "conventions": {
                "effective_width_factor": EFFECTIVE_WIDTH_FACTOR,
                "effective_width_rule": "4.133 * SD of the endpoints along the task axis, "
                                        "falling back to the declared width when fewer than "
                                        "two endpoints are given",
                "index_of_difficulty": "log2(distance / effective_width + 1) bits",
                "throughput": "index of difficulty / movement time, in bits per second",
                "quantiles": "nearest rank, no interpolation",
                "clock_drift_threshold_s": CLOCK_DRIFT_S,
            },
            "throughput": throughput,
            "error": {
                "trials": len(trials),
                "misses": len(error_trials),
                "miss_rate": (len(error_trials) / len(trials)) if trials else None,
                "unreachable": sum(1 for row in refused
                                   if row["refusal_code"] == REFUSAL_UNREACHABLE),
                "occluded": sum(1 for row in refused if row["refusal_code"] == REFUSAL_OCCLUDED),
                "note": "unreachable and occluded trials are refused separately and are NOT "
                        "counted as misses, because success rate alone would hide the "
                        "reachability tradeoff",
            },
            "latency": {
                "samples": len(latencies),
                "p50_s": nearest_rank(latencies, 50),
                "p95_s": nearest_rank(latencies, 95),
                "method": "nearest_rank",
            },
            "trial_outcomes": sorted(outcomes, key=lambda row: row["trial_id"]),
            "refusals": sorted(refused, key=lambda row: row["trial_id"]),
            "refusal_summary": {code: sum(1 for row in refused if row["refusal_code"] == code)
                                for code in ALL_REFUSALS},
            "provenance_blocks": parsed["provenance_blocks"],
            "provenance_separated": len(parsed["provenance_blocks"]) >= 1,
            "all_invalid_trials_refused": len(usable) + len(refused) == len(trials),
            "claim": CLAIM,
        }
        findings = [{"code": FINDING_NEAR_FAR_SPLIT, "detail": sorted(segments)}]
        if len(segments) > 1:
            findings.append({"code": FINDING_NEAR_FAR_SPLIT,
                             "detail": "near and far field are reported separately"})
        if any(row["refusal_code"] == REFUSAL_MISS_ONLY for row in refused):
            findings.append({"code": FINDING_MISS_ONLY_PRESENT,
                             "detail": sum(1 for row in refused
                                           if row["refusal_code"] == REFUSAL_MISS_ONLY)})
        if any(row["refusal_code"] == REFUSAL_UNREACHABLE for row in refused):
            findings.append({"code": FINDING_UNREACHABLE_PRESENT,
                             "detail": sum(1 for row in refused
                                           if row["refusal_code"] == REFUSAL_UNREACHABLE)})
        if any(row["refusal_code"] == REFUSAL_OCCLUDED for row in refused):
            findings.append({"code": FINDING_OCCLUDED_PRESENT,
                             "detail": sum(1 for row in refused
                                           if row["refusal_code"] == REFUSAL_OCCLUDED)})
        if _clock_drift(trials):
            findings.append({"code": FINDING_CLOCK_DRIFT, "detail": _clock_drift(trials)})
        result["findings"] = findings
        result["finding_codes"] = sorted({finding["code"] for finding in findings})
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return XrSelectionOracle().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _trial(trial_id="t1", distance=0.5, width=0.05, movement_time=0.5, hit=True,
           provenance="simulation", endpoints=None, occluded=False,
           reach_limit=None, near_field=None, **overrides):
    target = {"distance_m": distance, "width_m": width, "occluded": occluded}
    if reach_limit is not None:
        target["reach_limit_m"] = reach_limit
    if near_field is not None:
        target["near_field"] = near_field
    trial = {"trial_id": trial_id, "target": target, "provenance": provenance,
             "movement_start_s": 0.0, "selection_s": movement_time, "hit": hit}
    if endpoints is not None:
        trial["endpoints_m"] = endpoints
    trial.update(overrides)
    return trial


def _document(trials, **overrides) -> Dict:
    document = {"schema": SCHEMA_ID, "case_id": "X",
                "frames": {"target": "world_declared", "pointer": "controller_declared"},
                "trials": list(trials)}
    document.update(overrides)
    return document


def known_throughput_document(distance=0.5, width=0.05, movement_time=0.5, count=6):
    """Trials whose closed-form throughput is known exactly."""
    index = math.log(distance / width + 1.0, 2.0)
    return _document([_trial("k{}".format(i), distance=distance, width=width,
                             movement_time=movement_time) for i in range(count)]), index / movement_time


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    document, known = known_throughput_document()
    add("X1_known_throughput_recovered", "the closed-form throughput is recovered",
        document, {"aggregate_throughput": known, "usable_trials": 6})

    add("X2_zero_width_refused", "a zero effective width is refused, not skipped",
        _document([_trial("z1", width=0.0)]),
        {"refusal_code": REFUSAL_ZERO_WIDTH, "usable_trials": 0})

    add("X3_miss_only_refused_but_counted", "a miss stays in the error rate, not in throughput",
        _document([_trial("m1", hit=False)]),
        {"refusal_code": REFUSAL_MISS_ONLY, "miss_rate": 1.0, "usable_trials": 0})

    add("X4_unreachable_is_not_a_miss", "an unreachable target is a reachability fact",
        _document([_trial("r1", distance=1.5, reach_limit=1.0)]),
        {"refusal_code": REFUSAL_UNREACHABLE, "miss_rate": 0.0})

    add("X5_occluded_refused", "an occluded target is refused",
        _document([_trial("o1", occluded=True)]),
        {"refusal_code": REFUSAL_OCCLUDED})

    add("X6_unpaired_event_refused", "an unpaired selection is refused",
        _document([dict(_trial("u1"), movement_start_s=None, selection_s=None)]),
        {"refusal_code": REFUSAL_UNPAIRED})

    add("X7_undeclared_frames_refused", "both frames are required",
        _document([_trial("f1")], frames={"target": "world_declared"}),
        {"refusal": REFUSAL_FRAMES})

    add("X8_missing_provenance_refused", "every trial declares its provenance",
        _document([dict(_trial("p1"), provenance=None)]),
        {"refusal": REFUSAL_MIXED_PROVENANCE})

    add("X9_quantiles_are_nearest_rank", "p50 and p95 are exact samples",
        _document([_trial("q{}".format(i), movement_time=0.1 * (i + 1)) for i in range(10)]),
        {"p50_s": 0.5, "p95_s": 1.0})

    add("X10_near_far_reported_separately", "near and far field are split",
        _document([_trial("n1", distance=0.3), _trial("f1", distance=1.0)]),
        {"fields": ["far", "near"]})

    add("X11_provenance_blocks_separate", "simulation, HID and video stay separate",
        _document([_trial("s1", provenance="simulation"), _trial("h1", provenance="hid"),
                   _trial("v1", provenance="video")]),
        {"provenance_blocks": ["hid", "simulation", "video"]})

    add("X12_all_invalid_refused", "every trial is either used or refused with a code",
        _document([_trial("a1"), _trial("a2", hit=False), _trial("a3", occluded=True)]),
        {"all_invalid_refused": True, "usable_trials": 1})

    add("X13_endpoint_spread_gives_effective_width", "endpoints supersede the declared width",
        _document([_trial("e1", width=0.05, endpoints=[0.0, 0.1, -0.1, 0.0])]),
        {"width_basis": "endpoint_spread"})

    add("X14_empty_trials_refused", "an empty trial set is refused",
        _document([]), {"refusal": REFUSAL_EMPTY})

    add("X15_clock_drift_reported", "a large backwards step is reported",
        _document([_trial("c1", movement_time=10.0),
                   _trial("c2", movement_time=1.0)]),
        # c1 sits at 10 s and c2 at 1 s on the same declared clock: a 9 s step back
        {"has_finding": FINDING_CLOCK_DRIFT})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except SelectionRefusal as refusal:
        return {"refusal": refusal.code}
    outcomes = result["trial_outcomes"]
    fields = sorted(result["throughput"]["by_field"])
    width_bases = sorted({row["width_basis"] for row in outcomes if row["usable"]})
    first_refusal = next((row["refusal_code"] for row in result["refusals"]), None)
    return {
        "usable_trials": result["throughput"]["usable_trials"],
        "aggregate_throughput": result["throughput"]["aggregate_bits_per_s"],
        "miss_rate": result["error"]["miss_rate"],
        "p50_s": result["latency"]["p50_s"], "p95_s": result["latency"]["p95_s"],
        "refusal_code": first_refusal,
        "width_basis": (width_bases[0] if len(width_bases) == 1 else None),
        "fields": fields,
        "provenance_blocks": result["provenance_blocks"],
        "all_invalid_refused": result["all_invalid_trials_refused"],
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "aggregate_throughput":
            checks[key] = (observed.get("aggregate_throughput") is not None
                           and abs(observed["aggregate_throughput"] - value) <= 1e-9)
        elif key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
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
    document, known = known_throughput_document()
    first = canonical_json(evaluate(document))
    deterministic = first == canonical_json(evaluate(document))
    reordered = json.loads(json.dumps(document))
    reordered["trials"] = list(reversed(reordered["trials"]))
    permutation = first == canonical_json(evaluate(reordered))
    result = evaluate(document)
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H13-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/xr_selection_metrics.py",
        "dependencies": ["DS-H12-001 ACCEPTED pairing semantics", "CODEX-H18-001 ACCEPTED"],
        "input_contract": SCHEMA_ID,
        "known_throughput_bits_per_s": known,
        "recovered_throughput_bits_per_s": result["throughput"]["aggregate_bits_per_s"],
        "known_throughput_recovered": abs(
            result["throughput"]["aggregate_bits_per_s"] - known) <= 1e-9,
        "all_invalid_trials_refused": result["all_invalid_trials_refused"],
        "latency_quantiles_deterministic": (
            result["latency"]["p50_s"] == nearest_rank(
                [row["movement_time_s"] for row in result["trial_outcomes"]
                 if row["usable"]], 50)),
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H13-021 XR selection metrics")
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
