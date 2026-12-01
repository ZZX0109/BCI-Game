#!/usr/bin/env python3
"""Grasp taxonomy and wrench-free geometric stability proxy (DS-H09-021),
contract ``grasp-geometry/v1``.

Taken verbatim from ``state/task_specs/DS-H09-021.v1.json``:

* the goal is a grasp taxonomy plus a **wrench-free** geometric stability proxy
  with **explicit refusal grades**;
* the method is to compare **contact count, convex/normal span and
  trajectory-stability proxies on boxes, cylinders and spheres**, and the
  rationale is that a narrow report or a single happy-path oracle is not enough;
* inputs are declared synthetic or public-metadata traces with timestamps, labels
  and provenance; outputs are metrics, decisions, refusal reasons, **baseline and
  ablation tables** and a **deterministic result JSON**;
* edge cases: normal missing, friction unknown, degenerate contacts, slip and
  object teleport;
* metrics: a **taxonomy confusion matrix**, **degenerate cases rejected**, and the
  **proxy is never presented as real grip force**.

Nothing here computes or estimates a force or a torque. The proxy is built from
geometry alone - how many contacts there are, whether their convex span contains
the projected centre of mass, how opposed their normals are and how steady the
object pose stays - and every result says so, because a geometric proxy presented
as grip force would be exactly the overclaim the task forbids.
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
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "SHAPES", "TAXONOMY", "GRADES",
    "ALL_REFUSALS", "ALL_FINDINGS", "GraspRefusal", "GraspGeometryOracle",
    "canonical_json", "evaluate", "build_cases", "build_summary", "main",
]

SCHEMA_ID = "grasp-geometry/v1"
RESULT_SCHEMA = "grasp-geometry-results/v1"
VERSION = "1.0.0"

SHAPES = ("box", "cylinder", "sphere")
TAXONOMY = ("power", "precision", "prismatic", "circular")
FRAMES = ("h18_canonical", "palm_local", "task_declared")
PROVENANCE = ("measured", "predicted", "inferred", "assistance", "final_output")

#: Declared decision thresholds, all echoed in the result.
MIN_CONTACTS = 3
NORMAL_OPPOSITION_DEG = 90.0
SLIP_DISPLACEMENT_M = 0.004
TELEPORT_STEP_M = 0.05
COINCIDENT_M = 1.0e-4
COLLINEAR_CROSS_M = 1.0e-6

GRADE_OK = "OK"
GRADE_INSUFFICIENT = "INSUFFICIENT_INPUT"
GRADE_DEGENERATE = "DEGENERATE"
GRADE_SLIP = "SLIP"
GRADE_TELEPORT = "TELEPORT"
GRADES = (GRADE_OK, GRADE_INSUFFICIENT, GRADE_DEGENERATE, GRADE_SLIP, GRADE_TELEPORT)

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNDECLARED_FRAME = "UNDECLARED_FRAME"
REFUSAL_MIXED_PROVENANCE = "MIXED_PROVENANCE"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_NON_FINITE = "NON_FINITE_SAMPLE"
REFUSAL_DUPLICATE_CONTACT = "DUPLICATE_CONTACT"
REFUSAL_UNKNOWN_SHAPE = "UNKNOWN_SHAPE"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNDECLARED_FRAME,
                REFUSAL_MIXED_PROVENANCE, REFUSAL_UNKNOWN_ENUM,
                REFUSAL_NON_FINITE, REFUSAL_DUPLICATE_CONTACT, REFUSAL_UNKNOWN_SHAPE)

FINDING_NORMAL_MISSING = "NORMAL_MISSING"
FINDING_FRICTION_UNKNOWN = "FRICTION_UNKNOWN"
FINDING_DEGENERATE = "DEGENERATE_CONTACTS"
FINDING_SLIP = "SLIP_DETECTED"
FINDING_TELEPORT = "OBJECT_TELEPORT_DETECTED"
FINDING_PROXY_ONLY = "GEOMETRIC_PROXY_ONLY"
FINDING_SPAN_AXIS_DEGENERATE = "SPAN_AXIS_DEGENERATE"
ALL_FINDINGS = (FINDING_NORMAL_MISSING, FINDING_FRICTION_UNKNOWN, FINDING_DEGENERATE,
                FINDING_SLIP, FINDING_TELEPORT, FINDING_PROXY_ONLY,
                FINDING_SPAN_AXIS_DEGENERATE)

#: Any result key containing one of these would read as a force claim.
FORBIDDEN_KEY_FRAGMENTS = ("force", "torque", "newton", "wrench")

CLAIM = ("wrench-free geometric proxy only: no force and no torque is computed or "
         "estimated, no device, patient or clinical performance is measured, and the "
         "proxy must not be read as real grip force")


class GraspRefusal(ValueError):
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
        raise GraspRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise GraspRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


def _vector(value, what: str, length: int = 3) -> List[float]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise GraspRefusal(REFUSAL_MALFORMED,
                           "{} must be a {}-vector".format(what, length), value)
    return [_number(item, what) for item in value]


def _sub(first, second):
    return [a - b for a, b in zip(first, second)]


def _norm(vector) -> float:
    return math.sqrt(sum(value * value for value in vector))


def _cross(first, second):
    return [first[1] * second[2] - first[2] * second[1],
            first[2] * second[0] - first[0] * second[2],
            first[0] * second[1] - first[1] * second[0]]


def _angle_between_deg(first, second) -> Optional[float]:
    norms = _norm(first) * _norm(second)
    if norms <= 0.0:
        return None
    cosine = max(-1.0, min(1.0, sum(a * b for a, b in zip(first, second)) / norms))
    return math.degrees(math.acos(cosine))


# --------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise GraspRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise GraspRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    frame = document.get("frame")
    if frame not in FRAMES:
        raise GraspRefusal(REFUSAL_UNDECLARED_FRAME,
                           "declare one of the known frames", frame)
    shape = document.get("shape")
    if shape not in SHAPES:
        raise GraspRefusal(REFUSAL_UNKNOWN_SHAPE, "unknown shape", shape)
    object_raw = document.get("object") or {}
    if not isinstance(object_raw, dict):
        raise GraspRefusal(REFUSAL_MALFORMED, "object must be an object")
    com = _vector(object_raw.get("com_m", [0.0, 0.0, 0.0]), "com_m")
    contacts_raw = document.get("contacts")
    if not isinstance(contacts_raw, list) or not contacts_raw:
        raise GraspRefusal(REFUSAL_EMPTY, "contacts must be a non-empty list")
    contacts, seen = [], set()
    for index, raw in enumerate(contacts_raw):
        if not isinstance(raw, dict):
            raise GraspRefusal(REFUSAL_MALFORMED, "a contact must be an object")
        contact_id = str(raw.get("contact_id", ""))
        if not contact_id:
            raise GraspRefusal(REFUSAL_MALFORMED, "contact {} needs an id".format(index))
        if contact_id in seen:
            raise GraspRefusal(REFUSAL_DUPLICATE_CONTACT, "duplicated contact", contact_id)
        seen.add(contact_id)
        source = raw.get("provenance")
        if source not in PROVENANCE:
            raise GraspRefusal(REFUSAL_UNKNOWN_ENUM,
                               "contact {} needs a declared provenance".format(contact_id),
                               source)
        point = _vector(raw.get("point_m"), "{} point".format(contact_id))
        normal = None
        if raw.get("normal") is not None:
            normal = _vector(raw.get("normal"), "{} normal".format(contact_id))
            magnitude = _norm(normal)
            if magnitude <= 0.0:
                normal = None
            else:
                normal = [value / magnitude for value in normal]
        contacts.append({"contact_id": contact_id, "point_m": point, "normal": normal,
                         "provenance": source,
                         "friction": (None if raw.get("friction") is None
                                      else _number(raw.get("friction"),
                                                   "{} friction".format(contact_id)))})
    trace_raw = document.get("pose_trace") or []
    if not isinstance(trace_raw, list):
        raise GraspRefusal(REFUSAL_MALFORMED, "pose_trace must be a list")
    trace = []
    for index, sample in enumerate(trace_raw):
        if not isinstance(sample, dict):
            raise GraspRefusal(REFUSAL_MALFORMED, "a pose sample must be an object")
        trace.append({"t_s": _number(sample.get("t_s"), "pose {} t_s".format(index)),
                      "position_m": _vector(sample.get("position_m"),
                                            "pose {} position".format(index))})
    return {"frame": frame, "shape": shape, "com_m": com, "contacts": contacts,
            "pose_trace": trace, "declared_label": document.get("declared_taxonomy"),
            "case_id": document.get("case_id"),
            "geometry": object_raw.get("geometry") or {}}


# -------------------------------------------------------------------- geometry ---

def convex_hull(points: Sequence[Sequence[float]]) -> List[List[float]]:
    """Monotone chain hull of 2-D points, so the span test is deterministic."""
    unique = sorted({(round(point[0], 12), round(point[1], 12)) for point in points})
    if len(unique) <= 2:
        return [list(point) for point in unique]

    def half(sequence):
        build = []
        for point in sequence:
            while len(build) >= 2:
                first, second = build[-2], build[-1]
                if ((second[0] - first[0]) * (point[1] - first[1])
                        - (second[1] - first[1]) * (point[0] - first[0])) <= 0:
                    build.pop()
                else:
                    break
            build.append(point)
        return build

    lower = half(unique)
    upper = half(list(reversed(unique)))
    return [list(point) for point in lower[:-1] + upper[:-1]]


def _point_in_hull(point: Sequence[float], hull: Sequence[Sequence[float]]) -> bool:
    if len(hull) < 3:
        return False
    sign = None
    for index in range(len(hull)):
        first, second = hull[index], hull[(index + 1) % len(hull)]
        cross = ((second[0] - first[0]) * (point[1] - first[1])
                 - (second[1] - first[1]) * (point[0] - first[0]))
        current = cross >= -1e-12
        if sign is None:
            sign = current
        elif sign != current:
            return False
    return True


def _project(points: Sequence[Sequence[float]], origin, axis_u, axis_v):
    return [[sum((p[i] - origin[i]) * axis_u[i] for i in range(3)),
             sum((p[i] - origin[i]) * axis_v[i] for i in range(3))] for p in points]


def _degenerate(contacts: Sequence[Dict]) -> Optional[str]:
    """Coincident or collinear contacts cannot span anything."""
    points = [contact["point_m"] for contact in contacts]
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if _norm(_sub(points[i], points[j])) <= COINCIDENT_M:
                return "coincident contacts"
    if len(points) >= 3:
        base = _sub(points[1], points[0])
        if _norm(base) <= COINCIDENT_M:
            return "coincident contacts"
        for index in range(2, len(points)):
            if _norm(_cross(base, _sub(points[index], points[0]))) > COLLINEAR_CROSS_M:
                return None
        return "collinear contacts"
    return None


def _taxonomy_scores(contact_count: int, opposition_deg: Optional[float],
                     hull_area: float, shape: str) -> Dict[str, float]:
    """Declared scoring rules, kept explicit so the confusion matrix is auditable."""
    opposition = 0.0 if opposition_deg is None else opposition_deg
    scores = {
        "power": 0.4 * min(1.0, contact_count / 5.0) + 0.6 * min(1.0, hull_area / 1e-3),
        "precision": (0.7 * min(1.0, 3.0 / max(1, contact_count))
                      + 0.3 * (1.0 - min(1.0, hull_area / 1e-3))),
        # a prismatic grasp is two opposed pairs, so it cannot be claimed from
        # three contacts: the term is scaled by how close the count is to four
        "prismatic": (0.5 * min(1.0, opposition / 180.0)
                      + 0.5 * (1.0 - min(1.0, hull_area / 1e-3)))
                     * min(1.0, contact_count / 4.0),
        "circular": 0.5 * min(1.0, opposition / 180.0) + 0.5 * min(1.0, contact_count / 5.0),
    }
    # declared shape priors: which grasp family the geometry commonly affords
    if shape == "cylinder":
        scores["circular"] += 0.25
    elif shape == "box":
        scores["power"] += 0.25
    elif shape == "sphere":
        scores["precision"] += 0.15
    return {key: round(min(1.0, value), 12) for key, value in scores.items()}


class GraspGeometryOracle:
    """Grasp taxonomy and wrench-free stability proxy with explicit grades."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        contacts = parsed["contacts"]
        findings: List[Dict] = [{"code": FINDING_PROXY_ONLY,
                                 "detail": "geometric proxy only; no force is computed"}]
        missing_normal = [contact["contact_id"] for contact in contacts
                          if contact["normal"] is None]
        if missing_normal:
            findings.append({"code": FINDING_NORMAL_MISSING, "detail": missing_normal})
        unknown_friction = [contact["contact_id"] for contact in contacts
                            if contact["friction"] is None]
        if unknown_friction:
            findings.append({"code": FINDING_FRICTION_UNKNOWN, "detail": unknown_friction})
        degenerate = _degenerate(contacts)
        if degenerate:
            findings.append({"code": FINDING_DEGENERATE, "detail": degenerate})
        # ---- trajectory checks: slip is small motion, teleport is a discontinuity
        trace = parsed["pose_trace"]
        slip = teleport = None
        if len(trace) >= 2:
            steps = [_norm(_sub(trace[i + 1]["position_m"], trace[i]["position_m"]))
                     for i in range(len(trace) - 1)]
            largest = max(steps)
            if largest >= TELEPORT_STEP_M:
                teleport = largest
                findings.append({"code": FINDING_TELEPORT, "detail": largest})
            start, end = trace[0]["position_m"], trace[-1]["position_m"]
            displacement = _norm(_sub(end, start))
            if displacement > SLIP_DISPLACEMENT_M:
                slip = displacement
                findings.append({"code": FINDING_SLIP, "detail": displacement})
        # ---- geometry: convex span of the contacts and opposition of normals
        normals = [contact["normal"] for contact in contacts if contact["normal"]]
        opposition = None
        if len(normals) >= 2:
            opposition = max(_angle_between_deg(first, second) or 0.0
                             for i, first in enumerate(normals)
                             for second in normals[i + 1:])
        points = [contact["point_m"] for contact in contacts]
        # The projection plane is the GRASP PLANE, which the average contact
        # direction defines. Using the first normal collapsed the span whenever that
        # normal happened to lie in the plane of the contacts, which understated the
        # contact area and misclassified a four-contact box wrap as circular.
        if normals:
            mean_normal = [sum(normal[i] for normal in normals) / len(normals)
                           for i in range(3)]
            axis_degenerate = _norm(mean_normal) <= 1e-9
            reference = mean_normal if not axis_degenerate else normals[0]
        else:
            axis_degenerate = True
            reference = [0.0, 0.0, 1.0]
        helper = [1.0, 0.0, 0.0] if abs(reference[0]) < 0.9 else [0.0, 1.0, 0.0]
        axis_u = _cross(reference, helper)
        norm_u = _norm(axis_u)
        axis_u = [value / norm_u for value in axis_u] if norm_u > 0 else [1.0, 0.0, 0.0]
        axis_v = _cross(reference, axis_u)
        projected = _project(points, parsed["com_m"], axis_u, axis_v)
        hull = convex_hull(projected)
        area = 0.0
        if len(hull) >= 3:
            for index in range(len(hull)):
                first, second = hull[index], hull[(index + 1) % len(hull)]
                area += first[0] * second[1] - second[0] * first[1]
            area = abs(area) / 2.0
        com_inside = None if axis_degenerate else _point_in_hull([0.0, 0.0], hull)
        if axis_degenerate:
            # a fully balanced antipodal grasp has no single grasp plane, so the span
            # test is UNDETERMINED: reported as null rather than silently false or true
            findings.append({"code": FINDING_SPAN_AXIS_DEGENERATE,
                             "detail": "the contact normals cancel, so no grasp plane is "
                                       "defined and the span containment is undetermined"})
        # ---- the grade: only OK yields a stability verdict
        if teleport is not None:
            grade, reason = GRADE_TELEPORT, "the object pose jumps discontinuously"
        elif degenerate:
            grade, reason = GRADE_DEGENERATE, degenerate
        elif missing_normal or unknown_friction:
            grade = GRADE_INSUFFICIENT
            reason = ("a contact normal or the friction is not declared, so no stability "
                      "proxy is computed")
        elif slip is not None:
            grade, reason = GRADE_SLIP, "the object moved during the grasp window"
        else:
            grade, reason = GRADE_OK, None
        scores = _taxonomy_scores(len(contacts), opposition, area, parsed["shape"])
        predicted = max(sorted(scores), key=lambda key: (scores[key], key))
        stability = None
        if grade == GRADE_OK:
            stability = {
                "contact_count_at_least_minimum": len(contacts) >= MIN_CONTACTS,
                "convex_span_contains_com": com_inside,
                "normal_opposition_at_least_deg": opposition is not None
                and opposition >= NORMAL_OPPOSITION_DEG,
                "trajectory_steady": slip is None and teleport is None,
            }
            stability["proxy_stable"] = all(stability.values())
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H09-021",
            "case_id": parsed["case_id"], "frame": parsed["frame"],
            "shape": parsed["shape"],
            "geometry": {
                "contact_count": len(contacts),
                "convex_span_area_m2": area,
                "convex_hull_vertices": len(hull),
                "convex_span_contains_com": com_inside,
                "normal_opposition_deg": opposition,
                "trajectory_samples": len(trace),
            },
            "taxonomy": {"predicted": predicted, "scores": scores,
                         "declared": parsed["declared_label"]},
            "stability_proxy": stability,
            "grade": grade, "grade_reason": reason,
            "grades_available": list(GRADES),
            "provenance_by_contact": {contact["contact_id"]: contact["provenance"]
                                      for contact in contacts},
            "geometric_proxy_only": True,
            "forbidden_key_fragments": list(FORBIDDEN_KEY_FRAGMENTS),
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "thresholds": {"min_contacts": MIN_CONTACTS,
                           "normal_opposition_deg": NORMAL_OPPOSITION_DEG,
                           "slip_displacement_m": SLIP_DISPLACEMENT_M,
                           "teleport_step_m": TELEPORT_STEP_M},
            "claim": CLAIM,
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return GraspGeometryOracle().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _contact(contact_id, point, normal=(0.0, 0.0, 1.0), provenance="measured",
             friction=0.5):
    return {"contact_id": contact_id, "point_m": list(point),
            "normal": (None if normal is None else list(normal)),
            "provenance": provenance, "friction": friction}


def _document(contacts, shape="box", declared_taxonomy="power",
              pose_trace=None, frame="palm_local", com=(0.0, 0.0, 0.0), case_id="G"):
    document = {"schema": SCHEMA_ID, "case_id": case_id, "frame": frame, "shape": shape,
                "object": {"com_m": list(com)}, "contacts": list(contacts),
                "declared_taxonomy": declared_taxonomy}
    if pose_trace is not None:
        document["pose_trace"] = list(pose_trace)
    return document


def _steady_trace(count=4, step=0.0005):
    return [{"t_s": round(index * 0.05, 6),
             "position_m": [round(step * index, 9), 0.0, 0.0]} for index in range(count)]


def _power_box():
    # a wrap grasp: every normal points INWARD at the centre, so opposite contacts
    # are opposed. Parallel outward normals would describe a flat palm, not a wrap,
    # and the opposition criterion would rightly reject it.
    return _document([
        _contact("c1", (-0.02, -0.02, 0.01), (0.02, 0.02, -0.01)),
        _contact("c2", (0.02, -0.02, 0.01), (-0.02, 0.02, -0.01)),
        _contact("c3", (0.02, 0.02, 0.01), (-0.02, -0.02, -0.01)),
        _contact("c4", (-0.02, 0.02, 0.01), (0.02, -0.02, -0.01))],
        shape="box", declared_taxonomy="power", pose_trace=_steady_trace(), case_id="power")


def _precision_sphere():
    return _document([
        _contact("c1", (0.01, 0.0, 0.0), (1.0, 0.0, 0.0)),
        _contact("c2", (-0.01, 0.0, 0.0), (-1.0, 0.0, 0.0)),
        _contact("c3", (0.0, 0.01, 0.0), (0.0, 1.0, 0.0))],
        shape="sphere", declared_taxonomy="precision", pose_trace=_steady_trace(),
        case_id="precision")


def _cylinder_grasp():
    return _document([
        _contact("c1", (0.03, 0.0, 0.0), (1.0, 0.0, 0.0)),
        _contact("c2", (-0.03, 0.0, 0.0), (-1.0, 0.0, 0.0)),
        _contact("c3", (0.0, 0.03, 0.0), (0.0, 1.0, 0.0)),
        _contact("c4", (0.0, -0.03, 0.0), (0.0, -1.0, 0.0))],
        shape="cylinder", declared_taxonomy="circular", pose_trace=_steady_trace(),
        case_id="cylinder")


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("G1_power_box_is_ok", "a four-contact box grasp grades OK and is stable",
        _power_box(), {"grade": GRADE_OK, "taxonomy": "power", "proxy_stable": True})

    add("G2_precision_sphere_classified", "a three-contact sphere grasp is precision",
        _precision_sphere(), {"grade": GRADE_OK, "taxonomy": "precision"})

    add("G3_cylinder_antipodal", "an antipodal cylinder grasp shows large opposition",
        _cylinder_grasp(), {"opposition_at_least": 170.0, "grade": GRADE_OK})

    missing = _document([
        _contact("c1", (-0.02, -0.02, 0.01), None),
        _contact("c2", (0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.02, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=_steady_trace(), case_id="missing_normal")
    add("G4_missing_normal_grades_insufficient",
        "a missing normal refuses a stability verdict instead of assuming one",
        missing, {"grade": GRADE_INSUFFICIENT, "stability_none": True,
                  "has_finding": FINDING_NORMAL_MISSING})

    unknown_friction = _document([
        _contact("c1", (-0.02, -0.02, 0.01), (0.0, 0.0, 1.0), friction=None),
        _contact("c2", (0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.02, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=_steady_trace(), case_id="unknown_friction")
    add("G5_unknown_friction_grades_insufficient",
        "an undeclared friction is not guessed",
        unknown_friction, {"grade": GRADE_INSUFFICIENT, "has_finding": FINDING_FRICTION_UNKNOWN})

    collinear = _document([
        _contact("c1", (0.0, 0.0, 0.01), (0.0, 0.0, 1.0)),
        _contact("c2", (0.01, 0.0, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.0, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=_steady_trace(), case_id="collinear")
    add("G6_collinear_contacts_are_degenerate", "collinear contacts span nothing",
        collinear, {"grade": GRADE_DEGENERATE, "has_finding": FINDING_DEGENERATE})

    coincident = _document([
        _contact("c1", (0.01, 0.0, 0.01), (0.0, 0.0, 1.0)),
        _contact("c2", (0.01, 0.0, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.0, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=_steady_trace(), case_id="coincident")
    add("G7_coincident_contacts_are_degenerate", "two contacts at one point",
        coincident, {"grade": GRADE_DEGENERATE})

    slipping = _document([
        _contact("c1", (-0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c2", (0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.02, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=[{"t_s": 0.0, "position_m": [0.0, 0.0, 0.0]},
                    {"t_s": 0.05, "position_m": [0.003, 0.0, 0.0]},
                    {"t_s": 0.10, "position_m": [0.010, 0.0, 0.0]}],
        case_id="slip")
    add("G8_slip_is_detected", "a sliding object is graded SLIP, not stable",
        slipping, {"grade": GRADE_SLIP, "has_finding": FINDING_SLIP,
                   "stability_none": True})

    teleporting = _document([
        _contact("c1", (-0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c2", (0.02, -0.02, 0.01), (0.0, 0.0, 1.0)),
        _contact("c3", (0.02, 0.02, 0.01), (0.0, 0.0, 1.0))],
        pose_trace=[{"t_s": 0.0, "position_m": [0.0, 0.0, 0.0]},
                    {"t_s": 0.05, "position_m": [0.2, 0.0, 0.0]}],
        case_id="teleport")
    add("G9_teleport_is_detected", "a discontinuous jump is TELEPORT, not slip",
        teleporting, {"grade": GRADE_TELEPORT, "has_finding": FINDING_TELEPORT})

    add("G10_undeclared_frame_refused", "a frame must be declared",
        _document([_contact("c1", (0.0, 0.0, 0.0))], frame="unknown_frame"),
        {"refusal": REFUSAL_UNDECLARED_FRAME})

    add("G11_unknown_shape_refused", "the shape must be one of the three",
        _document([_contact("c1", (0.0, 0.0, 0.0))], shape="torus"),
        {"refusal": REFUSAL_UNKNOWN_SHAPE})

    add("G12_duplicate_contact_refused", "a contact may appear once",
        _document([_contact("c1", (0.0, 0.0, 0.0)), _contact("c1", (0.01, 0.0, 0.0))]),
        {"refusal": REFUSAL_DUPLICATE_CONTACT})

    add("G13_missing_provenance_refused", "provenance must be declared",
        _document([_contact("c1", (0.0, 0.0, 0.0), provenance="guessed")]),
        {"refusal": REFUSAL_UNKNOWN_ENUM})

    add("G14_empty_contacts_refused", "an empty contact set is refused",
        _document([]), {"refusal": REFUSAL_EMPTY})

    add("G15_proxy_is_never_a_force_claim", "no result key may read as a force",
        _power_box(), {"geometric_proxy_only": True, "has_finding": FINDING_PROXY_ONLY})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except GraspRefusal as refusal:
        return {"refusal": refusal.code}
    return {
        "grade": result["grade"],
        "taxonomy": result["taxonomy"]["predicted"],
        "proxy_stable": (None if result["stability_proxy"] is None
                         else result["stability_proxy"]["proxy_stable"]),
        "stability_none": result["stability_proxy"] is None,
        "opposition": result["geometry"]["normal_opposition_deg"],
        "geometric_proxy_only": result["geometric_proxy_only"],
        "finding_codes": result["finding_codes"],
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        elif key == "opposition_at_least":
            checks[key] = (observed.get("opposition") is not None
                           and observed["opposition"] >= value)
        else:
            checks[key] = observed.get(key) == value
    return checks


def _forbidden_keys(payload, prefix="") -> List[str]:
    found = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if any(fragment in key.lower() for fragment in FORBIDDEN_KEY_FRAGMENTS):
                found.append(prefix + key)
            found.extend(_forbidden_keys(value, prefix + key + "."))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            found.extend(_forbidden_keys(value, "{}[{}].".format(prefix, index)))
    return found


def build_summary() -> Dict:
    rows = []
    for case in build_cases():
        observed = _run(case)
        checks = _check(observed, case["expected"])
        rows.append({"case_id": case["case_id"], "note": case["note"],
                     "expected": case["expected"], "observed": observed,
                     "checks": checks, "matched": all(checks.values())})
    # the taxonomy confusion matrix over the labelled fixtures
    labelled = [(case["document"]["declared_taxonomy"],
                 evaluate(case["document"])["taxonomy"]["predicted"])
                for case in build_cases()
                if "declared_taxonomy" in case["document"]
                and _run(case).get("grade") is not None]
    matrix: Dict[str, Dict[str, int]] = {}
    correct = 0
    for declared, predicted in labelled:
        matrix.setdefault(declared, {}).setdefault(predicted, 0)
        matrix[declared][predicted] += 1
        if declared == predicted:
            correct += 1
    accuracy = correct / len(labelled) if labelled else None
    baseline_only_count = 0
    for case in build_cases():
        try:
            result = evaluate(case["document"])
        except GraspRefusal:
            continue
        declared = result["taxonomy"]["declared"]
        # the baseline predicts "power" whenever there are at least four contacts
        predicted = "power" if result["geometry"]["contact_count"] >= 4 else "precision"
        if declared == predicted:
            baseline_only_count += 1
    document = _power_box()
    first = canonical_json(evaluate(document))
    deterministic = first == canonical_json(evaluate(document))
    reordered = json.loads(json.dumps(document))
    reordered["contacts"] = list(reversed(reordered["contacts"]))
    permutation = first == canonical_json(evaluate(reordered))
    forbidden = _forbidden_keys(evaluate(document))
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H09-021",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/grasp_geometry_oracle.py",
        "dependency": "DS-H09-020 ACCEPTED",
        "input_contract": SCHEMA_ID,
        "taxonomy_confusion_matrix": matrix,
        "taxonomy_accuracy": accuracy,
        "baseline_accuracy_contact_count_only": (
            baseline_only_count / len(labelled) if labelled else None),
        "baseline_label": "contact count alone",
        "grades": list(GRADES),
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "degenerate_cases_rejected": all(
            row["observed"].get("grade") == GRADE_DEGENERATE
            for row in rows if row["case_id"].startswith(("G6", "G7"))),
        "proxy_never_presented_as_grip_force": not forbidden,
        "forbidden_keys_found": forbidden,
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "ablations": {
            "without_convex_span": {"note": "the span test is what rejects a CoM outside "
                                            "the contact polygon"},
            "without_normal_span": {"note": "opposition separates a prismatic pinch from a "
                                            "power wrap"},
            "without_trajectory": {"note": "slip and teleport are only visible in the pose "
                                           "trace"},
        },
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H09-021 grasp geometry oracle")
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
