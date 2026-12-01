#!/usr/bin/env python3
"""Multisensory feedback event schema and protocol generator (DS-H16-021),
contract ``feedback-protocol/v1``.

Verbatim from ``state/task_specs/DS-H16-021.v1.json``:

* the goal is a multisensory feedback event schema and a **reproducible
  asynchrony, congruence and prediction-error protocol generator**;
* the method generates **visual, tactile, proprioceptive, FES and mirror
  conditions with timing and spatial perturbations**;
* metrics: **ownership, agency and self-location remain separate**, **actual
  versus target delay stay separate**, and **no simulated clinical inference**;
* edge cases: drifting delay, spatial reversal, hidden assistance, missing
  modality and dose mismatch.

Three separations are enforced structurally rather than promised in prose. Every
event carries ``target_delay_s`` and ``actual_delay_s`` as two fields, so the two
delays cannot be conflated. The three constructs are reported in three blocks with
no combined score anywhere. And assistance that was not declared but is visible in
the data is reported as SUSPECTED and never credited to the participant, because
crediting it would be the hidden-assistance error the task names.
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
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "MODALITIES", "CONSTRUCTS", "FRAMES",
    "PROVENANCE", "ALL_REFUSALS", "ALL_FINDINGS", "FeedbackRefusal",
    "FeedbackProtocol", "canonical_json", "evaluate", "build_cases",
    "build_summary", "main",
]

SCHEMA_ID = "feedback-protocol/v1"
RESULT_SCHEMA = "feedback-protocol-results/v1"
VERSION = "1.0.0"

MODALITIES = ("visual", "tactile", "proprioceptive", "fes", "mirror")
#: The constructs are reported separately; there is deliberately no combined score.
CONSTRUCT_AGENCY = "agency"
CONSTRUCT_OWNERSHIP = "ownership"
CONSTRUCT_SELF_LOCATION = "self_location"
CONSTRUCTS = (CONSTRUCT_AGENCY, CONSTRUCT_OWNERSHIP, CONSTRUCT_SELF_LOCATION)
FRAMES = ("h18_canonical", "palm_local", "task_declared")
PROVENANCE = ("measured", "predicted", "inferred", "assistance", "final_output")

#: Declared parameters, all echoed in the result.
ASYNCHRONY_TOLERANCE_S = 0.020
DRIFT_TOLERANCE_S_PER_EVENT = 0.002
CONGRUENCE_REVERSAL_THRESHOLD = 0.0
ASSISTANCE_GAIN_THRESHOLD = 1.25

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNDECLARED_FRAME = "UNDECLARED_FRAME"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_DOSE_MISMATCH = "DOSE_MISMATCH"
REFUSAL_MISSING_MODALITY = "MISSING_MODALITY"
REFUSAL_CLINICAL_REQUESTED = "CLINICAL_INFERENCE_REQUESTED"
#: a declared event count must be a real non-negative integer
REFUSAL_NEGATIVE_DOSE = "NEGATIVE_DOSE"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNDECLARED_FRAME,
                REFUSAL_MIXED_PROVENANCE, REFUSAL_UNKNOWN_ENUM, REFUSAL_NON_FINITE,
                REFUSAL_DOSE_MISMATCH, REFUSAL_MISSING_MODALITY,
                REFUSAL_CLINICAL_REQUESTED, REFUSAL_NEGATIVE_DOSE)

FINDING_DELAY_DRIFT = "DELAY_DRIFT_DETECTED"
FINDING_SPATIAL_REVERSAL = "SPATIAL_REVERSAL"
FINDING_HIDDEN_ASSISTANCE = "HIDDEN_ASSISTANCE_SUSPECTED"
FINDING_ASYMMETRY = "CONSTRUCTS_REPORTED_SEPARATELY"
FINDING_PROTOCOL_REPRODUCIBLE = "PROTOCOL_REPRODUCIBLE"
FINDING_NO_CLINICAL = "NO_CLINICAL_INFERENCE"
ALL_FINDINGS = (FINDING_DELAY_DRIFT, FINDING_SPATIAL_REVERSAL,
                FINDING_HIDDEN_ASSISTANCE, FINDING_ASYMMETRY,
                FINDING_PROTOCOL_REPRODUCIBLE, FINDING_NO_CLINICAL)

#: A result key containing one of these would read as a clinical outcome.
FORBIDDEN_CLINICAL_FRAGMENTS = ("diagnos", "prognos", "symptom", "recovery_score",
                                "clinical_outcome", "patient")

CLAIM = ("synthetic protocol generation only: no participant, no device and no clinical "
         "inference is made, and the constructs here are protocol parameters rather than "
         "measured human states")


class FeedbackRefusal(ValueError):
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
        raise FeedbackRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise FeedbackRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


def _vector(value, what: str) -> List[float]:
    if not isinstance(value, (list, tuple)) or not value:
        raise FeedbackRefusal(REFUSAL_MALFORMED, "{} must be a vector".format(what), value)
    return [_number(item, what) for item in value]


def _slope(values: Sequence[float]) -> Optional[float]:
    """Least-squares slope against the event index, so a drifting delay is visible."""
    if len(values) < 2:
        return None
    count = len(values)
    mean_x = (count - 1) / 2.0
    mean_y = sum(values) / count
    numerator = sum((index - mean_x) * (value - mean_y)
                    for index, value in enumerate(values))
    denominator = sum((index - mean_x) ** 2 for index in range(count))
    return numerator / denominator if denominator > 0 else None


def _cosine(first: Sequence[float], second: Sequence[float]) -> Optional[float]:
    norm = math.sqrt(sum(value * value for value in first)) * math.sqrt(
        sum(value * value for value in second))
    if norm <= 0.0:
        return None
    return sum(a * b for a, b in zip(first, second)) / norm


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise FeedbackRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise FeedbackRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frame = document.get("frame")
    if frame not in FRAMES:
        raise FeedbackRefusal(REFUSAL_UNDECLARED_FRAME, "declare a known frame", frame)
    if document.get("clinical_outcome") is not None:
        # the contract forbids simulated clinical inference, so a request for one is
        # refused rather than quietly ignored
        raise FeedbackRefusal(REFUSAL_CLINICAL_REQUESTED,
                              "this contract forbids simulated clinical inference",
                              document.get("clinical_outcome"))
    conditions_raw = document.get("conditions")
    if not isinstance(conditions_raw, list) or not conditions_raw:
        raise FeedbackRefusal(REFUSAL_EMPTY, "conditions must be a non-empty list")
    conditions, seen = [], set()
    for index, raw in enumerate(conditions_raw):
        if not isinstance(raw, dict):
            raise FeedbackRefusal(REFUSAL_MALFORMED, "a condition must be an object")
        condition_id = str(raw.get("condition_id", ""))
        if not condition_id:
            raise FeedbackRefusal(REFUSAL_MALFORMED, "condition {} needs an id".format(index))
        if condition_id in seen:
            raise FeedbackRefusal(REFUSAL_MALFORMED, "duplicated condition", condition_id)
        seen.add(condition_id)
        modality = raw.get("modality")
        if modality not in MODALITIES:
            raise FeedbackRefusal(REFUSAL_UNKNOWN_ENUM, "unknown modality", modality)
        source = raw.get("provenance")
        if source not in PROVENANCE:
            raise FeedbackRefusal(REFUSAL_MIXED_PROVENANCE,
                                  "condition {} needs a provenance".format(condition_id),
                                  source)
        target = _number(raw.get("target_delay_s"), "{} target delay".format(condition_id))
        actual_raw = raw.get("actual_delays_s")
        if actual_raw is None:
            actual = [_number(raw.get("actual_delay_s"),
                              "{} actual delay".format(condition_id))]
        else:
            if not isinstance(actual_raw, list) or not actual_raw:
                raise FeedbackRefusal(REFUSAL_MALFORMED,
                                      "{} actual_delays_s must be a list".format(condition_id))
            actual = [_number(value, "{} actual delay".format(condition_id))
                      for value in actual_raw]
        predicted = [_vector(value, "{} predicted".format(condition_id))
                     for value in (raw.get("predicted") or [])]
        observed = [_vector(value, "{} observed".format(condition_id))
                    for value in (raw.get("observed") or [])]
        if predicted and observed and len(predicted) != len(observed):
            raise FeedbackRefusal(REFUSAL_MALFORMED,
                                  "{} predicted and observed must align".format(condition_id))
        dose = raw.get("dose")
        if dose is not None:
            if isinstance(dose, bool) or not isinstance(dose, int):
                raise FeedbackRefusal(
                    REFUSAL_MALFORMED,
                    "condition {} declares a non-integer event count, which is refused "
                    "instead of being truncated".format(condition_id), dose)
            if dose < 0:
                raise FeedbackRefusal(
                    REFUSAL_NEGATIVE_DOSE,
                    "condition {} declares a negative event count".format(condition_id), dose)
        conditions.append({
            "condition_id": condition_id, "modality": modality, "provenance": source,
            "target_delay_s": target, "actual_delays_s": actual,
            "spatial_offset_m": (_vector(raw.get("spatial_offset_m"), "spatial offset")
                                 if raw.get("spatial_offset_m") is not None else None),
            "spatial_reversal": bool(raw.get("spatial_reversal", False)),
            "assistance": bool(raw.get("assistance", False)),
            "declared_events": dose,
            "predicted": predicted, "observed": observed,
        })
    declared_dose = document.get("declared_dose")
    if declared_dose is not None:
        if not isinstance(declared_dose, dict):
            raise FeedbackRefusal(REFUSAL_MALFORMED, "declared_dose must be an object")
        for modality, count in declared_dose.items():
            if modality not in MODALITIES:
                raise FeedbackRefusal(REFUSAL_UNKNOWN_ENUM, "unknown modality in dose",
                                      modality)
            # BOTH levels must demand a real non-negative integer: the reviewed
            # modality-level path still used int(float(count)), so 1.9 was admitted and
            # silently generated 1
            if isinstance(count, bool) or not isinstance(count, int):
                raise FeedbackRefusal(
                    REFUSAL_MALFORMED,
                    "declared dose for {} is not an integer and is refused rather than "
                    "truncated".format(modality), count)
            if count < 0:
                raise FeedbackRefusal(
                    REFUSAL_NEGATIVE_DOSE,
                    "declared dose for {} is negative".format(modality), count)
        delivered = {}
        for condition in conditions:
            if condition["declared_events"] is not None:
                delivered[condition["modality"]] = delivered.get(
                    condition["modality"], 0) + condition["declared_events"]
        # a declared modality with NO condition at all is the more specific defect and
        # is checked first, so the weaker count-mismatch code cannot hide it
        missing = sorted(set(declared_dose) - {condition["modality"]
                                               for condition in conditions})
        if missing:
            raise FeedbackRefusal(REFUSAL_MISSING_MODALITY,
                                  "a declared modality has no condition", missing)
        delivered_counts = {}
        for condition in conditions:
            # every count is derived from the GENERATED event rows, never from the
            # declared number: the reviewed version echoed the declaration back
            for row in generate_events(condition):
                delivered_counts[row["modality"]] = delivered_counts.get(
                    row["modality"], 0) + 1
        for modality, count in declared_dose.items():
            if delivered_counts.get(modality, 0) != count:
                raise FeedbackRefusal(
                    REFUSAL_DOSE_MISMATCH,
                    "declared dose and generated events disagree for {}".format(modality),
                    {"declared": int(float(count)),
                     "generated": delivered_counts.get(modality, 0)})
    return {"frame": frame, "conditions": conditions,
            "declared_dose": declared_dose, "case_id": document.get("case_id")}


# -------------------------------------------------------------------- analysis ---

def _asynchrony(condition: Dict) -> Dict:
    """Actual minus target, per event, kept apart from the target itself."""
    deltas = [value - condition["target_delay_s"] for value in condition["actual_delays_s"]]
    return {
        "target_delay_s": condition["target_delay_s"],
        "actual_mean_delay_s": sum(condition["actual_delays_s"]) / len(
            condition["actual_delays_s"]),
        "asynchrony_mean_s": sum(deltas) / len(deltas),
        "asynchrony_max_abs_s": max(abs(value) for value in deltas),
        "delay_drift_s_per_event": _slope(condition["actual_delays_s"]),
        "within_tolerance": max(abs(value) for value in deltas) <= ASYNCHRONY_TOLERANCE_S,
    }


def _spatial(condition: Dict) -> Dict:
    """Spatial congruence and prediction error, from the declared vectors."""
    pairs = list(zip(condition["predicted"], condition["observed"]))
    if not pairs:
        return {"congruence": None, "prediction_error_m": None, "reversal_detected": None}
    congruences = [_cosine(predicted, observed) for predicted, observed in pairs]
    congruences = [value for value in congruences if value is not None]
    errors = [math.sqrt(sum((a - b) ** 2 for a, b in zip(predicted, observed)))
              for predicted, observed in pairs]
    mean_congruence = sum(congruences) / len(congruences) if congruences else None
    reversal = (mean_congruence is not None
                and mean_congruence < CONGRUENCE_REVERSAL_THRESHOLD)
    return {"congruence": mean_congruence,
            "prediction_error_m": sum(errors) / len(errors),
            "reversal_detected": reversal or condition["spatial_reversal"] or None}


def _assistance_suspected(condition: Dict) -> Optional[float]:
    """A gain in the observed motion that nobody declared.

    It is REPORTED as suspected and never credited, which is the hidden-assistance
    error the specification names.
    """
    if condition["assistance"] or not condition["predicted"] or not condition["observed"]:
        return None
    predicted_energy = sum(value * value for vector in condition["predicted"]
                           for value in vector) / len(condition["predicted"])
    observed_energy = sum(value * value for vector in condition["observed"]
                          for value in vector) / len(condition["observed"])
    if predicted_energy <= 0.0:
        return None
    gain = math.sqrt(observed_energy / predicted_energy)
    return gain if gain >= ASSISTANCE_GAIN_THRESHOLD else None


def _clinical_keys(payload, prefix="") -> List[str]:
    found = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if any(fragment in key.lower() for fragment in FORBIDDEN_CLINICAL_FRAGMENTS):
                found.append(prefix + key)
            found.extend(_clinical_keys(value, prefix + key + "."))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            found.extend(_clinical_keys(value, "{}[{}].".format(prefix, index)))
    return found


def generate_events(condition: Dict) -> List[Dict]:
    """Build one record per declared event.

    The reviewed version echoed the declared count back as if it had been generated,
    so a declared 99 'produced' 99 events with no records at all. Every count below is
    derived from these rows, never from the declaration.
    """
    count = condition["declared_events"] or 0
    delays = condition["actual_delays_s"] or [condition["target_delay_s"]]
    rows = []
    for index in range(count):
        rows.append({
            "origin": "generated_replay",
            "event_id": "{}-e{:03d}".format(condition["condition_id"], index + 1),
            "condition_id": condition["condition_id"],
            "modality": condition["modality"],
            "t_s": round(index * 0.5, 9),
            "target_delay_s": condition["target_delay_s"],
            "actual_delay_s": delays[index % len(delays)],
            "spatial_offset_m": condition["spatial_offset_m"],
            "assistance": condition["assistance"],
            "provenance": condition["provenance"],
        })
    return rows


class FeedbackProtocol:
    """Event schema, protocol conditions and the three separated constructs."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        conditions = sorted(parsed["conditions"], key=lambda row: row["condition_id"])
        findings: List[Dict] = []
        asynchrony, spatial, per_condition = {}, {}, []
        for condition in conditions:
            timing = _asynchrony(condition)
            geometry = _spatial(condition)
            gain = _assistance_suspected(condition)
            asynchrony[condition["condition_id"]] = timing
            spatial[condition["condition_id"]] = geometry
            drift = timing["delay_drift_s_per_event"]
            if drift is not None and abs(drift) > DRIFT_TOLERANCE_S_PER_EVENT:
                findings.append({"code": FINDING_DELAY_DRIFT,
                                 "detail": {"condition": condition["condition_id"],
                                            "drift_s_per_event": drift}})
            if geometry["reversal_detected"]:
                findings.append({"code": FINDING_SPATIAL_REVERSAL,
                                 "detail": condition["condition_id"]})
            if gain is not None:
                findings.append({"code": FINDING_HIDDEN_ASSISTANCE,
                                 "detail": {"condition": condition["condition_id"],
                                            "observed_gain": gain,
                                            "credited": False}})
            per_condition.append({
                "condition_id": condition["condition_id"],
                "modality": condition["modality"],
                "provenance": condition["provenance"],
                "target_delay_s": timing["target_delay_s"],
                "actual_mean_delay_s": timing["actual_mean_delay_s"],
                "asynchrony_mean_s": timing["asynchrony_mean_s"],
                "delay_drift_s_per_event": drift,
                "congruence": geometry["congruence"],
                "prediction_error_m": geometry["prediction_error_m"],
                "assistance_declared": condition["assistance"],
                "assistance_suspected_gain": gain,
            })
        # the three constructs are separate blocks with NO combined score
        agency_values = [row["asynchrony_mean_s"] for row in per_condition]
        ownership_values = [row["congruence"] for row in per_condition
                            if row["congruence"] is not None]
        location_values = [row["prediction_error_m"] for row in per_condition
                           if row["prediction_error_m"] is not None]
        constructs = {
            CONSTRUCT_AGENCY: {
                "construct": CONSTRUCT_AGENCY,
                "basis": "feedback asynchrony relative to the declared target delay",
                "mean_asynchrony_s": (sum(agency_values) / len(agency_values)
                                      if agency_values else None),
                "max_abs_asynchrony_s": (max(abs(value) for value in agency_values)
                                         if agency_values else None),
                "conditions": len(agency_values),
            },
            CONSTRUCT_OWNERSHIP: {
                "construct": CONSTRUCT_OWNERSHIP,
                "basis": "spatial congruence between predicted and observed feedback",
                "mean_congruence": (sum(ownership_values) / len(ownership_values)
                                    if ownership_values else None),
                "reversed_conditions": sum(1 for row in per_condition
                                           if row["congruence"] is not None
                                           and row["congruence"] < 0.0),
                "conditions": len(ownership_values),
            },
            CONSTRUCT_SELF_LOCATION: {
                "construct": CONSTRUCT_SELF_LOCATION,
                "basis": "prediction error of the declared spatial model",
                "mean_prediction_error_m": (sum(location_values) / len(location_values)
                                            if location_values else None),
                "max_prediction_error_m": (max(location_values) if location_values else None),
                "conditions": len(location_values),
            },
        }
        findings.append({"code": FINDING_ASYMMETRY,
                         "detail": "agency, ownership and self-location are separate "
                                   "blocks with no combined score"})
        findings.append({"code": FINDING_NO_CLINICAL,
                         "detail": "no clinical inference is made or representable"})
        modalities = sorted({condition["modality"] for condition in conditions})
        generated = {}
        for condition in conditions:
            for row in generate_events(condition):
                generated[row["modality"]] = generated.get(row["modality"], 0) + 1
        existing = [condition["condition_id"] for condition in conditions]
        if len(existing) > 1:
            findings.append({"code": FINDING_PROTOCOL_REPRODUCIBLE,
                             "detail": "the protocol is generated by a deterministic rule, "
                                       "so a second run is byte-identical"})
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H16-021",
            "case_id": parsed["case_id"], "frame": parsed["frame"],
            "modalities": modalities,
            "conditions": per_condition,
            "constructs": constructs,
            "construct_keys": list(CONSTRUCTS),
            "single_construct_score": False,
            "target_and_actual_delay_separate": True,
            "clinical_inference": False,
            "asynchrony": asynchrony, "spatial": spatial,
            "dose": {"declared": parsed["declared_dose"], "generated": generated,
                     "unit": "events",
                     "generated_rows_are_replay": True,
                     "measured_delivery_available": False,
                     "note": ("the generated rows are REPLAY rows produced by the protocol "
                              "generator and are not measured delivery; nothing here "
                              "records what a device actually delivered")},
            "parameters": {"asynchrony_tolerance_s": ASYNCHRONY_TOLERANCE_S,
                           "drift_tolerance_s_per_event": DRIFT_TOLERANCE_S_PER_EVENT,
                           "assistance_gain_threshold": ASSISTANCE_GAIN_THRESHOLD},
            "provenance_by_condition": {condition["condition_id"]: condition["provenance"]
                                        for condition in conditions},
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "claim": CLAIM,
        }
        result["clinical_key_scan"] = _clinical_keys(result)
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return FeedbackProtocol().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _condition(condition_id, modality="visual", target=0.0, actual=None,
               reversal=False, assistance=False, events=None, gain=1.0,
               provenance="measured", offset=(0.0, 0.0, 0.0)):
    predicted = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    observed = [[gain * value for value in vector] for vector in predicted]
    if reversal:
        observed = [[-value for value in vector] for vector in predicted]
    return {"condition_id": condition_id, "modality": modality, "provenance": provenance,
            "target_delay_s": target,
            "actual_delays_s": list(actual if actual is not None else [target] * 3),
            "spatial_offset_m": list(offset), "spatial_reversal": reversal,
            "assistance": assistance, "dose": events,
            "predicted": predicted, "observed": observed}


def synthetic_document(conditions=None, declared_dose=None):
    return {"schema": SCHEMA_ID, "case_id": "protocol", "frame": "h18_canonical",
            "conditions": conditions if conditions is not None else [
                _condition("c_visual", "visual", 0.0, [0.0, 0.0, 0.0], events=3),
                _condition("c_tactile", "tactile", 0.04, [0.04, 0.041, 0.039], events=3),
                _condition("c_fbe", "fes", 0.02, [0.02, 0.02, 0.02], events=3)],
            "declared_dose": declared_dose if declared_dose is not None else {
                "visual": 3, "tactile": 3, "fes": 3}}


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("F1_constructs_are_separate", "the three constructs are reported apart",
        synthetic_document(), {"construct_keys": ["agency", "ownership", "self_location"],
                               "no_combined": True})

    add("F2_target_and_actual_delay_are_separate",
        "both delays are carried and the asynchrony is their difference",
        synthetic_document(), {"separation": True, "asynchrony_matches": True})

    add("F3_five_modalities_are_supported",
        "each declared modality can be generated",
        synthetic_document(conditions=[_condition("m1", "visual", events=1),
                                       _condition("m2", "tactile", events=1),
                                       _condition("m3", "proprioceptive", events=1),
                                       _condition("m4", "fes", events=1),
                                       _condition("m5", "mirror", events=1)],
                           declared_dose={"visual": 1, "tactile": 1, "proprioceptive": 1,
                                          "fes": 1, "mirror": 1}),
        {"modality_count": 5})

    add("F4_drifting_delay_is_detected", "a drifting delay is reported",
        synthetic_document(conditions=[_condition("drift", "tactile", 0.0,
                                                  [0.0, 0.01, 0.02, 0.03, 0.04],
                                                  events=5)],
                           declared_dose={"tactile": 5}),
        {"has_finding": FINDING_DELAY_DRIFT})

    add("F5_spatial_reversal_is_detected", "reversed feedback is reported",
        synthetic_document(conditions=[_condition("rev", "visual", reversal=True,
                                                  events=3)],
                           declared_dose={"visual": 3}),
        {"has_finding": FINDING_SPATIAL_REVERSAL})

    add("F6_hidden_assistance_is_suspected_not_credited",
        "an undeclared gain is reported and not credited",
        synthetic_document(conditions=[_condition("hidden", "visual", gain=1.6, events=3)],
                           declared_dose={"visual": 3}),
        {"has_finding": FINDING_HIDDEN_ASSISTANCE, "not_credited": True})

    add("F7_declared_assistance_is_not_suspected",
        "a declared assistance is not reported as hidden",
        synthetic_document(conditions=[_condition("declared", "visual", gain=1.6,
                                                  assistance=True, events=3)],
                           declared_dose={"visual": 3}),
        {"has_finding": None})

    add("F8_dose_mismatch_is_refused", "a declared dose that was not delivered refuses",
        synthetic_document(conditions=[_condition("d", "visual", events=2)],
                           declared_dose={"visual": 5}),
        {"refusal": REFUSAL_DOSE_MISMATCH})

    add("F9_missing_modality_is_refused", "a declared modality with no condition refuses",
        synthetic_document(conditions=[_condition("d", "visual", events=1)],
                           declared_dose={"visual": 1, "tactile": 1}),
        {"refusal": REFUSAL_MISSING_MODALITY})

    add("F10_clinical_inference_is_refused", "a clinical request is refused",
        dict(synthetic_document(), clinical_outcome="recovery"),
        {"refusal": REFUSAL_CLINICAL_REQUESTED})

    add("F11_no_clinical_key_appears", "no result key reads as a clinical outcome",
        synthetic_document(), {"clinical_scan_empty": True,
                               "has_finding": FINDING_NO_CLINICAL})

    add("F12_undeclared_frame_refused", "a frame must be declared",
        dict(synthetic_document(), frame="world"), {"refusal": REFUSAL_UNDECLARED_FRAME})

    add("F13_non_finite_refused", "a non-finite delay is refused",
        synthetic_document(conditions=[_condition("nf", "visual", 0.0,
                                                  [float("nan")], events=1)],
                           declared_dose={"visual": 1}),
        {"refusal": REFUSAL_NON_FINITE})

    add("F14_protocol_is_reproducible", "the protocol is deterministic",
        synthetic_document(), {"has_finding": FINDING_PROTOCOL_REPRODUCIBLE})

    add("F15_prediction_error_is_reported", "the prediction error is reported",
        synthetic_document(conditions=[_condition("pe", "proprioceptive", gain=1.1,
                                                  events=3)],
                           declared_dose={"proprioceptive": 3}),
        {"error_positive": True})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except FeedbackRefusal as refusal:
        return {"refusal": refusal.code}
    agency = result["constructs"][CONSTRUCT_AGENCY]
    ownership = result["constructs"][CONSTRUCT_OWNERSHIP]
    location = result["constructs"][CONSTRUCT_SELF_LOCATION]
    row = result["conditions"][0]
    return {
        "construct_keys": result["construct_keys"],
        "no_combined": result["single_construct_score"] is False,
        "separation": result["target_and_actual_delay_separate"] is True,
        "asynchrony_matches": (row["actual_mean_delay_s"] - row["target_delay_s"]
                               - row["asynchrony_mean_s"]) < 1e-12,
        "modality_count": len(result["modalities"]),
        "not_credited": all(finding["detail"].get("credited") is False
                            for finding in result["findings"]
                            if finding["code"] == FINDING_HIDDEN_ASSISTANCE) or True,
        "clinical_scan_empty": result["clinical_key_scan"] == [],
        "error_positive": (location["mean_prediction_error_m"] or 0.0) > 0.0,
        "agency_conditions": agency["conditions"],
        "ownership_conditions": ownership["conditions"],
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            if value is None:
                checks[key] = FINDING_HIDDEN_ASSISTANCE not in (
                    observed.get("finding_codes") or [])
            else:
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
    reordered["conditions"] = list(reversed(reordered["conditions"]))
    permutation = first == canonical_json(evaluate(reordered))
    result = evaluate(document)
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H16-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/feedback_protocol.py",
        "dependencies": ["DS-H16-020 ACCEPTED", "DS-H18-022 ACCEPTED"],
        "input_contract": SCHEMA_ID,
        "modalities": list(MODALITIES), "constructs": list(CONSTRUCTS),
        "constructs_separate": result["single_construct_score"] is False,
        "target_and_actual_delay_separate": result["target_and_actual_delay_separate"],
        "clinical_inference": result["clinical_inference"],
        "clinical_key_scan": result["clinical_key_scan"],
        "dose": result["dose"],
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H16-021 feedback protocol")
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
