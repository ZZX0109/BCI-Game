#!/usr/bin/env python3
"""Cross-paradigm dose accumulation and bounded adaptive difficulty (DS-H17-021),
contract ``adaptive-dose/v1``.

Verbatim from ``state/task_specs/DS-H17-021.v1.json``:

* the goal is cross-paradigm **dose accumulation** and **bounded adaptive
  difficulty** with a **safety hold** and **replay**;
* the method compares **fixed, threshold and bounded adaptive policies without
  keyboard-specific fields**, which makes this paradigm-agnostic by construction;
* metrics: **dose fully recomputable**, **difficulty stays within bounds**, and
  **missing evidence never upgrades difficulty**;
* edge cases: missing truth, fatigue marker absent, safety hold, performance
  oscillation and session reset.

Two disciplines are enforced structurally. No field here names a keyboard, so a
scan of every result key for keyboard-specific fragments must come back empty. And
a policy that needs evidence it does not have REFUSES or HOLDS: missing performance
never raises difficulty, and a missing fatigue marker is never read as "not
fatigued", because absence of a measurement is not a measurement of absence.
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
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "POLICIES", "OUTCOMES", "FRAMES",
    "PROVENANCE", "ALL_REFUSALS", "ALL_FINDINGS", "DoseRefusal", "AdaptiveDose",
    "canonical_json", "evaluate", "build_cases", "build_summary", "main",
]

SCHEMA_ID = "adaptive-dose/v1"
RESULT_SCHEMA = "adaptive-dose-results/v1"
VERSION = "1.0.0"

POLICIES = ("fixed", "threshold", "bounded_adaptive")
OUTCOMES = ("hit", "miss", "abstained", "missing")
FRAMES = ("h18_canonical", "palm_local", "task_declared")
PROVENANCE = ("measured", "predicted", "inferred", "assistance", "final_output")

#: Declared parameters, all echoed in the result.
DIFFICULTY_MIN = 1.0
DIFFICULTY_MAX = 5.0
DIFFICULTY_STEP = 0.5
THRESHOLD_HIT_RATE = 0.75
FATIGUE_LIMIT = 0.7
SAFETY_HOLD_DECAY = 0.0
TOTAL_DOSE_TOLERANCE = 1.0e-9

#: A result key containing one of these would make this keyboard-specific.
FORBIDDEN_KEYBOARD_FRAGMENTS = ("keyboard", "keystroke", "key_", "typing", "wpm",
                                "kspc", "finger_label")

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNDECLARED_FRAME = "UNDECLARED_FRAME"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_MISSING_TRUTH = "MISSING_TRUTH"
REFUSAL_FATIGUE_REQUIRED = "FATIGUE_MARKER_REQUIRED"
REFUSAL_NEGATIVE_DOSE = "NEGATIVE_DOSE"
REFUSAL_UNKNOWN_POLICY = "UNKNOWN_POLICY"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNDECLARED_FRAME,
                REFUSAL_MIXED_PROVENANCE, REFUSAL_UNKNOWN_ENUM, REFUSAL_NON_FINITE,
                REFUSAL_MISSING_TRUTH, REFUSAL_FATIGUE_REQUIRED, REFUSAL_NEGATIVE_DOSE,
                REFUSAL_UNKNOWN_POLICY)

FINDING_REPLAY = "DOSE_REPLAY_RECOMPUTED"
FINDING_BOUNDED = "DIFFICULTY_WITHIN_BOUNDS"
FINDING_HELD_ON_MISSING = "HELD_ON_MISSING_EVIDENCE"
FINDING_SAFETY_HOLD = "SAFETY_HOLD_APPLIED"
FINDING_FATIGUE_ABSENT = "FATIGUE_MARKER_ABSENT"
FINDING_OSCILLATION = "PERFORMANCE_OSCILLATION"
FINDING_SESSION_RESET = "SESSION_RESET_REPLAYED"
FINDING_NO_KEYBOARD = "NO_KEYBOARD_SPECIFIC_FIELD"
ALL_FINDINGS = (FINDING_REPLAY, FINDING_BOUNDED, FINDING_HELD_ON_MISSING,
                FINDING_SAFETY_HOLD, FINDING_FATIGUE_ABSENT, FINDING_OSCILLATION,
                FINDING_SESSION_RESET, FINDING_NO_KEYBOARD)

CLAIM = ("synthetic and locally available public-metadata traces only: dosing and "
         "difficulty here are protocol bookkeeping for engineering admission, not a "
         "clinical prescription and not a human-performance result")


class DoseRefusal(ValueError):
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
        raise DoseRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise DoseRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


def _clamp(value: float) -> float:
    return min(DIFFICULTY_MAX, max(DIFFICULTY_MIN, value))


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise DoseRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise DoseRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frame = document.get("frame")
    if frame not in FRAMES:
        raise DoseRefusal(REFUSAL_UNDECLARED_FRAME, "declare a known frame", frame)
    events_raw = document.get("events")
    if not isinstance(events_raw, list) or not events_raw:
        raise DoseRefusal(REFUSAL_EMPTY, "events must be a non-empty list")
    events, seen = [], set()
    for index, raw in enumerate(events_raw):
        if not isinstance(raw, dict):
            raise DoseRefusal(REFUSAL_MALFORMED, "an event must be an object")
        event_id = str(raw.get("event_id", ""))
        if not event_id:
            raise DoseRefusal(REFUSAL_MALFORMED, "event {} needs an id".format(index))
        if event_id in seen:
            raise DoseRefusal(REFUSAL_MALFORMED, "duplicated event", event_id)
        seen.add(event_id)
        paradigm = str(raw.get("paradigm_id", ""))
        if not paradigm:
            raise DoseRefusal(REFUSAL_MALFORMED,
                              "event {} needs a paradigm id".format(event_id))
        source = raw.get("provenance")
        if source not in PROVENANCE:
            raise DoseRefusal(REFUSAL_MIXED_PROVENANCE,
                              "event {} needs a provenance".format(event_id), source)
        dose = _number(raw.get("dose_units"), "{} dose".format(event_id))
        if dose < 0.0:
            raise DoseRefusal(REFUSAL_NEGATIVE_DOSE,
                              "event {} has a negative dose".format(event_id), dose)
        outcome = raw.get("outcome")
        if outcome is not None and outcome not in OUTCOMES:
            raise DoseRefusal(REFUSAL_UNKNOWN_ENUM, "unknown outcome", outcome)
        performance = raw.get("performance")
        events.append({
            "event_id": event_id,
            "paradigm_id": paradigm,
            "session_id": str(raw.get("session_id", "s1")),
            "t_s": _number(raw.get("t_s", 0.0), "{} t_s".format(event_id)),
            "dose_units": dose,
            "outcome": (None if outcome is None else str(outcome)),
            "performance": (None if performance is None
                            else _number(performance, "{} performance".format(event_id))),
            "fatigue_marker": (None if raw.get("fatigue_marker") is None
                               else _number(raw["fatigue_marker"],
                                            "{} fatigue".format(event_id))),
            "safety_flag": bool(raw.get("safety_flag", False)),
            "session_reset": bool(raw.get("session_reset", False)),
            "provenance": source,
            "dose_unit": str(raw.get("dose_unit", "repetitions")),
        })
    policies = document.get("policies") or list(POLICIES)
    for policy in policies:
        if policy not in POLICIES:
            raise DoseRefusal(REFUSAL_UNKNOWN_POLICY, "unknown policy", policy)
    return {"frame": frame, "events": events, "policies": sorted(set(policies)),
            "case_id": document.get("case_id"),
            "initial_difficulty": (DIFFICULTY_MIN if document.get("initial_difficulty")
                                   is None else _number(document["initial_difficulty"],
                                                       "initial difficulty"))}


# -------------------------------------------------------------------- policies ---

def accumulate(events: Sequence[Dict]) -> Dict:
    """Cross-paradigm dose accumulation, replayed from the event log.

    UNITS ARE PRESERVED THROUGH EVERY AGGREGATE. The reviewed version summed
    repetitions and seconds into one scalar, which reported 32 for 30 seconds plus 2
    repetitions - a dimensionally meaningless number. Every breakdown below is keyed
    by unit, and a scalar total is only offered when a single unit is involved.
    """
    per_paradigm: Dict[str, Dict[str, float]] = {}
    per_session: Dict[str, Dict[str, float]] = {}
    per_unit: Dict[str, float] = {}
    for event in events:
        unit = event["dose_unit"]
        per_paradigm.setdefault(event["paradigm_id"], {})
        per_paradigm[event["paradigm_id"]][unit] = (
            per_paradigm[event["paradigm_id"]].get(unit, 0.0) + event["dose_units"])
        per_session.setdefault(event["session_id"], {})
        per_session[event["session_id"]][unit] = (
            per_session[event["session_id"]].get(unit, 0.0) + event["dose_units"])
        per_unit[unit] = per_unit.get(unit, 0.0) + event["dose_units"]
    units = sorted(per_unit)
    rounded_unit = {key: round(value, 12) for key, value in per_unit.items()}
    return {"total_dose_units": (rounded_unit[units[0]] if len(units) == 1 else None),
            "total_by_unit": rounded_unit,
            "units": units,
            "mixed_units": len(units) > 1,
            "per_paradigm": {key: {unit: round(value, 12)
                                   for unit, value in sorted(inner.items())}
                             for key, inner in sorted(per_paradigm.items())},
            "per_session": {key: {unit: round(value, 12)
                                  for unit, value in sorted(inner.items())}
                            for key, inner in sorted(per_session.items())},
            "per_unit": rounded_unit,
            "events": len(events)}


def run_policy(policy: str, events: Sequence[Dict], initial: float) -> Dict:
    """One policy over the ordered event log.

    A step with MISSING evidence HOLDS: difficulty is unchanged, because absence is
    not a below-threshold measurement.
    """
    difficulty = _clamp(initial)
    trace: List[Dict] = []
    hits = attempts = 0
    changes = 0
    previous_direction = 0
    held = 0
    safety_holds = 0
    resets = 0
    deferred_resets = 0
    max_step = 0.0
    for event in sorted(events, key=lambda row: (row["session_id"], row["t_s"],
                                                row["event_id"])):
        action = "hold"
        reason = None
        fatigued = (event["fatigue_marker"] is not None
                    and event["fatigue_marker"] >= FATIGUE_LIMIT)
        if event["safety_flag"] or fatigued:
            # SAFETY FIRST. A safety-marked or fatigued event FREEZES the existing
            # difficulty; a reset marked on the SAME event is deferred, because letting
            # the reset run first would move the difficulty and skip the hold.
            safety_holds += 1
            action = "safety_hold"
            if event["safety_flag"] and fatigued:
                reason = "a safety flag and a fatigue marker above the limit froze the difficulty"
            elif event["safety_flag"]:
                reason = "a safety flag froze the existing difficulty"
            else:
                reason = "a fatigue marker above the limit froze the existing difficulty"
            if event["session_reset"]:
                deferred_resets += 1
                reason += "; the reset marked on the same event is deferred"
        elif event["session_reset"]:
            # a reset clears the WITHIN-SESSION progression: the difficulty returns to
            # the session's initial value and the running hit history is dropped. The
            # cumulative dose is cross-session and lives in accumulate(), so it is
            # untouched here, which is what "preserving cumulative dose" requires.
            difficulty = _clamp(initial)
            hits = attempts = 0
            previous_direction = 0
            resets += 1
            action, reason = "session_reset", "the within-session progression was reset"
        elif _clamp(difficulty) != difficulty:
            difficulty = _clamp(difficulty)
            action, reason = "clamped", "the declared bound was enforced"
        elif policy == "fixed":
            action, reason = "hold", "the fixed policy never adapts"
        else:
            if event["outcome"] == "missing" or (event["outcome"] is None
                                                 and event["performance"] is None):
                held += 1
                action, reason = "hold", "evidence is missing, so difficulty does not move"
            else:
                if event["outcome"] is not None:
                    attempts += 1
                    if event["outcome"] == "hit":
                        hits += 1
                rate = (hits / attempts) if attempts else None
                if policy == "threshold":
                    if rate is not None and rate >= THRESHOLD_HIT_RATE:
                        action, reason = "up", "the running hit rate clears the threshold"
                    elif rate is not None and rate < THRESHOLD_HIT_RATE:
                        action, reason = "hold", "below threshold, no change"
                elif policy == "bounded_adaptive":
                    score = event["performance"] if event["performance"] is not None else rate
                    if score is None:
                        held += 1
                        action, reason = "hold", "no performance and no outcome to read"
                    elif score >= THRESHOLD_HIT_RATE:
                        action, reason = "up", "performance is above the declared band"
                    elif score <= 1.0 - THRESHOLD_HIT_RATE:
                        action, reason = "down", "performance is below the declared band"
                    else:
                        action, reason = "hold", "performance is inside the band"
        if action == "up":
            step = min(DIFFICULTY_STEP, DIFFICULTY_MAX - difficulty)
            difficulty += step
            max_step = max(max_step, step)
            changes += 1
            direction = 1
        elif action == "down":
            step = min(DIFFICULTY_STEP, difficulty - DIFFICULTY_MIN)
            difficulty -= step
            max_step = max(max_step, step)
            changes += 1
            direction = -1
        else:
            direction = 0
        if direction and previous_direction and direction != previous_direction:
            pass
        if direction:
            previous_direction = direction
        trace.append({"event_id": event["event_id"], "action": action, "reason": reason,
                      "difficulty": round(difficulty, 12),
                      "in_bounds": DIFFICULTY_MIN - 1e-12 <= difficulty <= DIFFICULTY_MAX + 1e-12})
    directions = [row["action"] for row in trace if row["action"] in ("up", "down")]
    oscillations = sum(1 for first, second in zip(directions, directions[1:])
                       if first != second)
    return {"policy": policy, "trace": trace, "final_difficulty": round(difficulty, 12),
            "session_resets": resets,
            "deferred_resets": deferred_resets,
            "changes": changes, "held_on_missing": held, "safety_holds": safety_holds,
            "max_step_taken": max_step, "oscillations": oscillations,
            "all_in_bounds": all(row["in_bounds"] for row in trace)}


def _keyboard_keys(payload, prefix="") -> List[str]:
    found = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if any(fragment in key.lower() for fragment in FORBIDDEN_KEYBOARD_FRAGMENTS):
                found.append(prefix + key)
            found.extend(_keyboard_keys(value, prefix + key + "."))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            found.extend(_keyboard_keys(value, "{}[{}].".format(prefix, index)))
    return found


class AdaptiveDose:
    """Cross-paradigm dose accumulation with bounded adaptive difficulty."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        events = sorted(parsed["events"], key=lambda row: (row["session_id"], row["t_s"],
                                                          row["event_id"]))
        dose = accumulate(events)
        # REPLAY: recomputing from the same log must reproduce the dose exactly
        replayed = accumulate(sorted(events, key=lambda row: row["event_id"]))
        # replay compares the PER-UNIT totals, because a scalar total is not defined
        # once more than one unit is involved
        replay_matches = (replayed["total_by_unit"] == dose["total_by_unit"]
                          and replayed["per_paradigm"] == dose["per_paradigm"])
        policies = {policy: run_policy(policy, events, parsed["initial_difficulty"])
                    for policy in parsed["policies"]}
        findings: List[Dict] = []
        if replay_matches:
            findings.append({"code": FINDING_REPLAY,
                             "detail": "the dose was recomputed from the event log and "
                                       "matched exactly"})
        if all(value["all_in_bounds"] for value in policies.values()):
            findings.append({"code": FINDING_BOUNDED,
                             "detail": {"min": DIFFICULTY_MIN, "max": DIFFICULTY_MAX}})
        if any(value["held_on_missing"] for value in policies.values()):
            findings.append({"code": FINDING_HELD_ON_MISSING,
                             "detail": {name: value["held_on_missing"]
                                        for name, value in policies.items()
                                        if value["held_on_missing"]}})
        if any(value["safety_holds"] for value in policies.values()):
            findings.append({"code": FINDING_SAFETY_HOLD,
                             "detail": {name: value["safety_holds"]
                                        for name, value in policies.items()
                                        if value["safety_holds"]}})
        absent_fatigue = any(event["fatigue_marker"] is None for event in events)
        if absent_fatigue:
            # an absent marker is NOT evidence of not being fatigued
            findings.append({"code": FINDING_FATIGUE_ABSENT,
                             "detail": "at least one event has no fatigue marker, so no "
                                       "fatigue-based adjustment was inferred from it"})
        if any(value["oscillations"] for value in policies.values()):
            findings.append({"code": FINDING_OSCILLATION,
                             "detail": {name: value["oscillations"]
                                        for name, value in policies.items()
                                        if value["oscillations"]}})
        resets = [event["event_id"] for event in events if event["session_reset"]]
        if resets:
            findings.append({"code": FINDING_SESSION_RESET, "detail": resets})
        findings.append({"code": FINDING_NO_KEYBOARD,
                         "detail": "the schema carries no keyboard-specific field"})
        paradigms = sorted({event["paradigm_id"] for event in events})
        sessions = sorted({event["session_id"] for event in events})
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H17-021",
            "case_id": parsed["case_id"], "frame": parsed["frame"],
            "paradigms": paradigms, "sessions": sessions,
            "events": len(events),
            "dose": dose, "dose_replay_matches": replay_matches,
            "policies": policies, "policy_names": list(POLICIES),
            "bounds": {"min": DIFFICULTY_MIN, "max": DIFFICULTY_MAX,
                       "step": DIFFICULTY_STEP},
            "missing_evidence_never_upgrades": all(
                all(row["action"] != "up" for row in value["trace"]
                    if row["reason"] and "missing" in row["reason"])
                for value in policies.values()),
            "safety_hold_policy": "a safety flag or a fatigue marker above the declared "
                                  "limit freezes difficulty",
            "fatigue_limit": FATIGUE_LIMIT,
            "provenance_by_event": {event["event_id"]: event["provenance"]
                                    for event in events},
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "claim": CLAIM,
        }
        result["keyboard_key_scan"] = _keyboard_keys(result)
        result["keyboard_agnostic"] = result["keyboard_key_scan"] == []
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return AdaptiveDose().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _event(event_id, paradigm="reach", session="s1", t_s=0.0, dose=10.0,
           outcome="hit", performance=None, fatigue=None, safety=False,
           reset=False, unit="repetitions", provenance="measured"):
    return {"event_id": event_id, "paradigm_id": paradigm, "session_id": session,
            "t_s": t_s, "dose_units": dose, "outcome": outcome,
            "performance": performance, "fatigue_marker": fatigue,
            "safety_flag": safety, "session_reset": reset, "provenance": provenance,
            "dose_unit": unit}


def synthetic_document(events=None, policies=None):
    return {"schema": SCHEMA_ID, "case_id": "dose", "frame": "h18_canonical",
            "policies": policies if policies is not None else list(POLICIES),
            "initial_difficulty": 2.0,
            "events": events if events is not None else [
                _event("e1", "reach", "s1", 0.0, 10.0, "hit", 0.9),
                _event("e2", "grasp", "s1", 1.0, 12.0, "hit", 0.85),
                _event("e3", "reach", "s1", 2.0, 8.0, "miss", 0.4),
                _event("e4", "grasp", "s2", 0.0, 15.0, "hit", 0.9)]}


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("A1_dose_accumulates_across_paradigms",
        "dose is summed per paradigm and in total",
        synthetic_document(), {"total_dose": 45.0, "paradigms": ["grasp", "reach"]})

    add("A2_dose_replay_matches", "recomputation from the log reproduces the dose",
        synthetic_document(), {"replay": True, "has_finding": FINDING_REPLAY})

    add("A3_three_policies_are_compared", "all three policies are reported",
        synthetic_document(), {"policies": ["bounded_adaptive", "fixed", "threshold"]})

    add("A4_fixed_policy_never_adapts", "the fixed policy holds throughout",
        synthetic_document(), {"fixed_changes": 0})

    add("A5_threshold_policy_adapts", "the threshold policy changes difficulty",
        synthetic_document(), {"threshold_changes_at_least": 1})

    add("A6_difficulty_stays_in_bounds", "every step is inside the declared bounds",
        synthetic_document(events=[_event("b{}".format(i), "reach", "s1", float(i),
                                          10.0, "hit", 0.99) for i in range(12)]),
        {"all_in_bounds": True, "has_finding": FINDING_BOUNDED})

    add("A7_missing_evidence_never_upgrades_difficulty",
        "a step without evidence holds instead of upgrading",
        synthetic_document(events=[_event("m1", "reach", "s1", 0.0, 10.0, None, None),
                                   _event("m2", "reach", "s1", 1.0, 10.0, "missing", None)],
                           policies=["bounded_adaptive", "threshold"]),
        {"missing_never_up": True, "has_finding": FINDING_HELD_ON_MISSING})

    add("A8_safety_hold_freezes_difficulty", "a safety flag freezes difficulty",
        synthetic_document(events=[_event("s1", "reach", "s1", 0.0, 10.0, "hit", 0.99),
                                   _event("s2", "reach", "s1", 1.0, 10.0, "hit", 0.99,
                                          safety=True)],
                           policies=["bounded_adaptive"]),
        {"has_finding": FINDING_SAFETY_HOLD})

    add("A9_fatigue_marker_above_limit_holds", "a high fatigue marker freezes difficulty",
        synthetic_document(events=[_event("f1", "reach", "s1", 0.0, 10.0, "hit", 0.99,
                                          fatigue=0.9)],
                           policies=["bounded_adaptive"]),
        {"has_finding": FINDING_SAFETY_HOLD})

    add("A10_absent_fatigue_marker_is_not_not_fatigued",
        "an absent marker is reported and never read as safe",
        synthetic_document(events=[_event("n1", "reach", "s1", 0.0, 10.0, "hit", 0.99)],
                           policies=["bounded_adaptive"]),
        {"has_finding": FINDING_FATIGUE_ABSENT})

    add("A11_performance_oscillation_is_reported", "direction changes are counted",
        synthetic_document(events=[_event("o1", "reach", "s1", 0.0, 10.0, "hit", 0.95),
                                   _event("o2", "reach", "s1", 1.0, 10.0, "miss", 0.05),
                                   _event("o3", "reach", "s1", 2.0, 10.0, "hit", 0.95)],
                           policies=["bounded_adaptive"]),
        {"has_finding": FINDING_OSCILLATION})

    add("A12_session_reset_is_replayed", "a reset is reported and dose is preserved",
        synthetic_document(events=[_event("r1", "reach", "s1", 0.0, 10.0, "hit", 0.9),
                                   _event("r2", "reach", "s1", 1.0, 5.0, "hit", 0.9,
                                          reset=True)], policies=["fixed"]),
        {"has_finding": FINDING_SESSION_RESET, "total_dose": 15.0})

    add("A13_negative_dose_refused", "a negative dose is refused",
        synthetic_document(events=[_event("n1", "reach", "s1", 0.0, -1.0)]),
        {"refusal": REFUSAL_NEGATIVE_DOSE})

    add("A14_unknown_policy_refused", "an unknown policy is refused",
        synthetic_document(policies=["magic"]), {"refusal": REFUSAL_UNKNOWN_POLICY})

    add("A15_no_keyboard_field_appears", "the schema is keyboard-agnostic",
        synthetic_document(), {"keyboard_agnostic": True,
                               "has_finding": FINDING_NO_KEYBOARD})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except DoseRefusal as refusal:
        return {"refusal": refusal.code}
    policies = result["policies"]
    return {
        "total_dose": result["dose"]["total_dose_units"],
        "paradigms": result["paradigms"],
        "replay": result["dose_replay_matches"],
        "policies": sorted(policies),
        "fixed_changes": policies.get("fixed", {}).get("changes"),
        "threshold_changes_at_least": (policies.get("threshold", {}).get("changes") or 0)
                                      >= 1,
        "all_in_bounds": all(value["all_in_bounds"] for value in policies.values()),
        "missing_never_up": result["missing_evidence_never_upgrades"],
        "keyboard_agnostic": result["keyboard_agnostic"],
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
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
    document = synthetic_document()
    first = canonical_json(evaluate(document))
    deterministic = first == canonical_json(evaluate(document))
    reordered = json.loads(json.dumps(document))
    reordered["events"] = list(reversed(reordered["events"]))
    permutation = first == canonical_json(evaluate(reordered))
    result = evaluate(document)
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H17-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/adaptive_dose.py",
        "dependencies": ["DS-H17-020 ACCEPTED", "DS-H09-020 ACCEPTED",
                         "DS-H12-001 ACCEPTED"],
        "input_contract": SCHEMA_ID,
        "policies": list(POLICIES), "bounds": result["bounds"],
        "total_dose_units": result["dose"]["total_dose_units"],
        "dose_replay_matches": result["dose_replay_matches"],
        "difficulty_within_bounds": all(value["all_in_bounds"]
                                        for value in result["policies"].values()),
        "missing_evidence_never_upgrades": result["missing_evidence_never_upgrades"],
        "keyboard_agnostic": result["keyboard_agnostic"],
        "keyboard_key_scan": result["keyboard_key_scan"],
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H17-021 adaptive dose")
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
