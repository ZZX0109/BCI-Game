#!/usr/bin/env python3
"""Replay pinned R19 contact traces through the accepted H09 geometry oracle.

Only blobs read with ``git show`` at ``PINNED_REVISION`` are inputs.  The
adapter does not touch the Unity working tree and never converts replay or
inferred contacts into device measurements or grip-force claims.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import grasp_geometry_oracle as oracle  # noqa: E402

SCHEMA_VERSION = "neuralife.r19-grasp-trace-adapter/1.0.0"
PINNED_REVISION = "885f5a78d4a706ed5f7273a0da03e4af5cdc6223"
DEFAULT_UNITY_REPO = Path("C:/Users/Ait/Desktop/Neuralife/Unity/Game04-VirtualHand")
TRACE_ROOT = "evidence/R19/traces"
SUMS_PATH = "evidence/R19/SHA256SUMS.txt"
RESULTS_PATH = "evidence/R19/Results.md"
EXPECTED_SCENARIOS = (
    "FinePinch",
    "CylinderTransport",
    "InsufficientContactRefusal",
    "LeftToRightHandover",
    "IndependentObjects",
)
ACTIVE_EVENTS = frozenset(("Down", "Contact", "Held"))
TERMINAL_EVENTS = frozenset(("Up", "Cancel"))
CONTACT_EVENTS = ACTIVE_EVENTS | TERMINAL_EVENTS
BODY_POSE_TOLERANCE_S = 0.021
SCHEMA_CONTACT = "neuralife.contact-grasp-trace/1.0.0"
SCHEMA_SCENARIO = "neuralife.physical-grasp-lab/1.0.0"
SCHEMA_EXECUTOR = "neuralife.physical_grasp.v1"
SHAPE_MAP = {"Sphere": "sphere", "Box": "box", "Cylinder": "cylinder"}
PATTERN_TAXONOMY = {
    "PrecisionPinch": "precision",
    "Cylindrical": "circular",
    "PowerWrap": "power",
    # Tripod is represented by the existing precision family in this proxy.
    # This is an explicit software label mapping, not an anatomical assertion.
    "Tripod": "precision",
}


class AdapterRefusal(ValueError):
    """Stable typed refusal for malformed or unjoinable source evidence."""

    def __init__(self, code: str, message: str, detail=None):
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


def _finite_number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AdapterRefusal("MALFORMED_FIELD", "{} must be numeric".format(label), value)
    result = float(value)
    if not math.isfinite(result):
        raise AdapterRefusal("NONFINITE_FIELD", "{} must be finite".format(label), value)
    return result


def _vec3(value, label: str) -> List[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise AdapterRefusal("MALFORMED_VECTOR", "{} must have three values".format(label), value)
    return [_finite_number(component, label) for component in value]


def _json_lines(raw: bytes, path: str, allow_empty: bool = False) -> List[Dict]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AdapterRefusal("INVALID_UTF8", "{} is not UTF-8".format(path)) from exc
    lines = text.splitlines()
    if not lines and allow_empty:
        return []
    if not lines:
        raise AdapterRefusal("EMPTY_STREAM", "{} must contain records".format(path))
    rows = []
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            raise AdapterRefusal("EMPTY_NDJSON_LINE", "{} line {} is blank".format(path, line_number))
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AdapterRefusal("MALFORMED_NDJSON", "{} line {}: {}".format(path, line_number, exc.msg)) from exc
        if not isinstance(row, dict):
            raise AdapterRefusal("MALFORMED_ROW", "{} line {} must be an object".format(path, line_number))
        rows.append(row)
    return rows


def _parse_sums(raw: bytes) -> Dict[str, str]:
    result = {}
    for line_number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        pieces = line.split(None, 1)
        if len(pieces) != 2 or not re.fullmatch(r"[0-9a-f]{64}", pieces[0]):
            raise AdapterRefusal("MALFORMED_SHA256SUMS", "invalid checksum line {}".format(line_number))
        result[pieces[1].strip().lstrip("* ").replace("\\", "/")] = pieces[0]
    return result


def _git_blob(repo: Path, revision: str, path: str) -> bytes:
    completed = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(repo), "show", "{}:{}".format(revision, path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise AdapterRefusal("PINNED_BLOB_MISSING", "{} is absent at pinned revision".format(path), detail)
    return completed.stdout


def _verify_revision(repo: Path, revision: str) -> str:
    if revision != PINNED_REVISION:
        raise AdapterRefusal("UNPINNED_REVISION", "only the task-pinned R19 SHA is allowed", revision)
    completed = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(repo), "rev-parse", "{}^{{commit}}".format(revision)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if completed.returncode != 0:
        raise AdapterRefusal("PINNED_COMMIT_UNAVAILABLE", "the pinned R19 commit is unavailable")
    resolved = completed.stdout.decode("ascii", errors="strict").strip()
    if resolved != PINNED_REVISION:
        raise AdapterRefusal("PINNED_REVISION_MISMATCH", "Git resolved a different commit", resolved)
    return resolved


def _require_fields(row: Mapping, names: Iterable[str], label: str) -> None:
    missing = [name for name in names if name not in row]
    if missing:
        raise AdapterRefusal("MISSING_FIELD", "{} lacks required fields".format(label), missing)


def _scenario_rows(rows: Sequence[Dict], scenario: str, stream: str) -> Tuple[List[Dict], int]:
    selected = []
    reset_rows = 0
    for index, row in enumerate(rows, 1):
        _require_fields(row, ("scenario_id",), "{} row {}".format(stream, index))
        row_scenario = row["scenario_id"]
        if row_scenario == scenario:
            selected.append(row)
        elif row_scenario == "R19_RESET":
            reset_rows += 1
        else:
            raise AdapterRefusal("UNEXPECTED_SCENARIO_ID", "{} contains an undeclared scenario".format(stream), row_scenario)
    if not selected:
        raise AdapterRefusal("SCENARIO_NOT_FOUND", "{} has no {} rows".format(stream, scenario))
    return selected, reset_rows


def _scenario_owner_expectation(results_text: str, scenario: str) -> Dict:
    found = None
    for line in results_text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] == scenario:
            found = cells[2]
            break
    if found is None:
        raise AdapterRefusal("EXPECTED_OWNER_LABEL_MISSING", "Results.md lacks {}".format(scenario))
    if found.lower() == "none":
        return {"source_text": found, "hands": [], "mode": "none"}
    if found.lower().endswith("simultaneously"):
        hands = re.findall(r"Left|Right", found)
        return {"source_text": found, "hands": hands, "mode": "simultaneous"}
    if " then " in found:
        return {"source_text": found, "hands": re.findall(r"Left|Right", found), "mode": "sequence"}
    if found in ("Left", "Right"):
        return {"source_text": found, "hands": [found], "mode": "single"}
    raise AdapterRefusal("UNKNOWN_OWNER_EXPECTATION", "unrecognized owner label", found)


def _validate_contact_stream(rows: Sequence[Dict], scenario: str) -> Tuple[List[Dict], Dict]:
    selected, reset_count = _scenario_rows(rows, scenario, "contact stream")
    geometries, events, transitions = [], [], []
    invalid_geometry = Counter()
    truth_sources = Counter()
    source_types = Counter()
    for index, row in enumerate(selected, 1):
        _require_fields(row, ("schema_version", "record_kind", "source_type", "coordinate_frame",
                              "unit", "object_id", "hand", "source_epoch", "revision",
                              "source_timestamp", "sample_id", "validity"),
                       "contact row {}".format(index))
        if row["schema_version"] != SCHEMA_CONTACT:
            raise AdapterRefusal("CONTACT_SCHEMA_MISMATCH", "unexpected contact schema", row["schema_version"])
        if row["source_type"] != "REPLAY":
            raise AdapterRefusal("UNEXPECTED_CONTACT_SOURCE", "only R19 REPLAY rows are allowed", row["source_type"])
        if row["coordinate_frame"] != "unity_world_m; normal=unity_world_unit" or row["unit"] != "m":
            raise AdapterRefusal("UNDECLARED_COORDINATE_CONTRACT", "contact row frame or unit changed", row["sample_id"])
        source_types[row["source_type"]] += 1
        if row.get("contact_truth_source") is not None:
            truth_sources[str(row["contact_truth_source"])] += 1
        kind = row["record_kind"]
        if kind == "geometry":
            if row.get("contact_truth_source") != "InferredContact":
                raise AdapterRefusal("UNKNOWN_CONTACT_TRUTH_SOURCE", "geometry provenance is not declared as inferred", row.get("contact_truth_source"))
            row["_hand"] = str(row["hand"]).lower()
            row["_time"] = _finite_number(row["source_timestamp"], "source_timestamp")
            if row["hand"] not in ("left", "right"):
                raise AdapterRefusal("UNKNOWN_HAND", "geometry hand must be left or right", row["hand"])
            if row.get("geometry_validity") is True and row.get("validity") is True:
                _require_fields(row, ("finger", "target_id", "contact_position", "contact_normal"),
                                "valid geometry {}".format(row["sample_id"]))
                _vec3(row["contact_position"], "contact_position")
                normal = _vec3(row["contact_normal"], "contact_normal")
                norm = math.sqrt(sum(value * value for value in normal))
                if norm <= 1e-12:
                    invalid_geometry["ZERO_NORMAL"] += 1
                elif abs(norm - 1.0) > 0.02:
                    invalid_geometry["NON_UNIT_NORMAL"] += 1
                else:
                    geometries.append(row)
            else:
                invalid_geometry[str(row.get("invalid_reason") or "GEOMETRY_INVALID")] += 1
        elif kind == "contact_event":
            event = row.get("contact_event")
            if event not in CONTACT_EVENTS:
                raise AdapterRefusal("UNKNOWN_CONTACT_EVENT", "unexpected Contact event kind", event)
            row["_hand"] = str(row["hand"]).lower()
            if row.get("source_timestamp") is None and event in TERMINAL_EVENTS:
                # Some accepted R19 Cancel records have only decision_time after
                # the source epoch has already been invalidated. They terminate
                # a channel but are never paired to a geometry snapshot.
                row["_time"] = None
            else:
                row["_time"] = _finite_number(row.get("source_timestamp"), "contact_event.source_timestamp")
            if row["hand"] not in ("left", "right"):
                raise AdapterRefusal("UNKNOWN_HAND", "event hand must be left or right", row["hand"])
            events.append(row)
        elif kind == "grasp_transition":
            transition = row.get("grasp_transition")
            if not isinstance(transition, str) or not transition:
                raise AdapterRefusal("UNKNOWN_GRASP_TRANSITION", "transition label is missing", row.get("sample_id"))
            transitions.append(row)
        else:
            raise AdapterRefusal("UNKNOWN_RECORD_KIND", "unexpected contact record kind", kind)
    return geometries, {"events": events, "transitions": transitions,
                        "reset_rows_excluded": reset_count,
                        "invalid_geometry_reasons": dict(sorted(invalid_geometry.items())),
                        "contact_truth_source_counts": dict(sorted(truth_sources.items())),
                        "source_type_counts": dict(sorted(source_types.items())),
                        "scenario_rows": len(selected)}


def _validate_main_stream(rows: Sequence[Dict], scenario: str) -> Tuple[List[Dict], Dict]:
    selected, reset_count = _scenario_rows(rows, scenario, "rigidbody stream")
    object_shapes = defaultdict(set)
    patterns = set()
    for index, row in enumerate(selected, 1):
        _require_fields(row, ("schema_version", "record_kind", "source_type", "physics_source",
                              "timestamp_s", "object_id", "object_shape", "target_id",
                              "body_position_world_m", "static_friction", "validity"),
                       "rigidbody row {}".format(index))
        if row["schema_version"] != SCHEMA_SCENARIO or row["record_kind"] != "rigidbody_sample":
            raise AdapterRefusal("RIGIDBODY_SCHEMA_MISMATCH", "unexpected scenario stream schema or record kind", row.get("schema_version"))
        if row["source_type"] != "REPLAY" or row["physics_source"] != "UNITY_SIMULATION":
            raise AdapterRefusal("UNEXPECTED_RIGIDBODY_SOURCE", "R19 rows must remain tagged REPLAY/UNITY_SIMULATION", row.get("source_type"))
        _finite_number(row["timestamp_s"], "rigidbody.timestamp_s")
        _vec3([row["body_position_world_m"][key] for key in ("x", "y", "z")], "body_position_world_m")
        if row.get("validity") is not True:
            raise AdapterRefusal("INVALID_RIGIDBODY_ROW", "invalid body-pose row cannot be silently used", row.get("sample_id"))
        if row.get("object_shape") not in SHAPE_MAP:
            raise AdapterRefusal("UNKNOWN_OBJECT_SHAPE", "unsupported object shape", row.get("object_shape"))
        object_shapes[row["object_id"]].add(row["object_shape"])
        if row.get("selected_pattern"):
            patterns.add(row["selected_pattern"])
    if len(patterns) != 1:
        raise AdapterRefusal("MIXED_PATTERN_LABELS", "scenario pattern must be constant", sorted(patterns))
    for object_id, shapes in object_shapes.items():
        if len(shapes) != 1:
            raise AdapterRefusal("MIXED_OBJECT_SHAPES", "object shape changed inside scenario", {str(object_id): sorted(shapes)})
    return selected, {"reset_rows_excluded": reset_count,
                      "selected_pattern": next(iter(patterns)),
                      "object_shapes": {str(key): next(iter(value)) for key, value in sorted(object_shapes.items())},
                      "scenario_rows": len(selected)}


def _validate_executor_stream(rows: Sequence[Dict], scenario: str) -> List[Dict]:
    # Executor files are already scenario-scoped and intentionally omit a
    # scenario_id field. If a future version adds one, it must match the file.
    selected = list(rows)
    for index, row in enumerate(selected, 1):
        if row.get("scenario_id", scenario) != scenario:
            raise AdapterRefusal("UNEXPECTED_SCENARIO_ID", "executor file contains another scenario", row.get("scenario_id"))
        _require_fields(row, ("schema_version", "source", "event_type", "timestamp_s", "accepted",
                              "object_id", "hand", "source_epoch", "transition_sequence"),
                       "executor row {}".format(index))
        if row["schema_version"] != SCHEMA_EXECUTOR or row["source"] != "UNITY_SIMULATION":
            raise AdapterRefusal("EXECUTOR_SCHEMA_MISMATCH", "unexpected executor schema/source", row.get("schema_version"))
    return selected


def _key_for_geometry(row: Mapping) -> Tuple:
    epoch = row.get("source_epoch")
    revision = row.get("revision")
    if not isinstance(epoch, int) or isinstance(epoch, bool) or not isinstance(revision, int) or isinstance(revision, bool):
        raise AdapterRefusal("MISSING_SOURCE_REVISION", "geometry identity requires integer epoch and revision", row.get("sample_id"))
    return (row["object_id"], row["_hand"], row.get("finger"), epoch, revision)


def _vec_object_position(value) -> List[float]:
    if not isinstance(value, Mapping):
        raise AdapterRefusal("MALFORMED_BODY_POSITION", "body position must be an XYZ object")
    return _vec3([value.get("x"), value.get("y"), value.get("z")], "body_position_world_m")


def _nearest_body_pose(main_rows: Sequence[Dict], object_id, sample_time: float) -> Dict:
    candidates = [row for row in main_rows if row.get("object_id") == object_id]
    if not candidates:
        raise AdapterRefusal("BODY_POSE_NOT_FOUND", "no body pose for object", object_id)
    ranked = sorted(candidates, key=lambda row: (abs(float(row["timestamp_s"]) - sample_time),
                                                 float(row["timestamp_s"]), str(row.get("sample_id", ""))))
    delta = abs(float(ranked[0]["timestamp_s"]) - sample_time)
    if delta > BODY_POSE_TOLERANCE_S:
        raise AdapterRefusal("BODY_POSE_TIME_MISMATCH", "nearest rigidbody sample exceeds tolerance",
                             {"delta_s": delta, "tolerance_s": BODY_POSE_TOLERANCE_S,
                              "object_id": object_id, "sample_time_s": sample_time})
    if len(ranked) > 1:
        second_delta = abs(float(ranked[1]["timestamp_s"]) - sample_time)
        if abs(second_delta - delta) <= 1e-12 and ranked[1].get("body_position_world_m") != ranked[0].get("body_position_world_m"):
            raise AdapterRefusal("AMBIGUOUS_BODY_POSE", "two different body poses tie for nearest timestamp", object_id)
    return ranked[0]


def _active_snapshots(geometries: Sequence[Dict], events: Sequence[Dict]) -> Tuple[List[Dict], Dict]:
    geometry_index = defaultdict(list)
    for row in geometries:
        geometry_index[_key_for_geometry(row)].append(row)
    active_rows = {}
    join_failures = Counter()
    for event in events:
        if event["contact_event"] not in ACTIVE_EVENTS:
            continue
        epoch, revision = event.get("source_epoch"), event.get("revision")
        if not isinstance(epoch, int) or isinstance(epoch, bool) or not isinstance(revision, int) or isinstance(revision, bool):
            join_failures["ACTIVE_EVENT_MISSING_EPOCH_OR_REVISION"] += 1
            continue
        key = (event.get("object_id"), event["_hand"], event.get("finger"), epoch, revision)
        matches = geometry_index.get(key, [])
        if not matches:
            join_failures["ACTIVE_EVENT_WITHOUT_GEOMETRY"] += 1
            continue
        if len(matches) != 1:
            join_failures["AMBIGUOUS_GEOMETRY_JOIN"] += 1
            continue
        geometry = matches[0]
        if abs(float(geometry["source_timestamp"]) - float(event["source_timestamp"])) > 1e-9:
            join_failures["EVENT_GEOMETRY_TIMESTAMP_MISMATCH"] += 1
            continue
        snapshot_key = (event["object_id"], event["_hand"], epoch, revision,
                        float(event["source_timestamp"]), str(event.get("phase", "")))
        contact_key = str(event.get("finger"))
        snapshot = active_rows.setdefault(snapshot_key, {})
        previous = snapshot.get(contact_key)
        if previous is None:
            snapshot[contact_key] = geometry
        elif previous["sample_id"] != geometry["sample_id"]:
            join_failures["DUPLICATE_ACTIVE_FINGER_GEOMETRY"] += 1
    snapshots = []
    for key, contacts_by_finger in sorted(active_rows.items(), key=lambda item: item[0]):
        object_id, hand, epoch, revision, timestamp, phase = key
        snapshots.append({"object_id": object_id, "hand": hand, "source_epoch": epoch,
                          "revision": revision, "source_timestamp_s": timestamp,
                          "phase": phase,
                          "contacts": [contacts_by_finger[finger] for finger in sorted(contacts_by_finger)]})
    return snapshots, dict(sorted(join_failures.items()))


def _snapshot_document(scenario: str, snapshot: Mapping, body_pose: Mapping,
                       pattern: str, executor_rows: Sequence[Dict]) -> Tuple[Dict, Dict]:
    shape = SHAPE_MAP.get(body_pose.get("object_shape"))
    if shape is None:
        raise AdapterRefusal("UNKNOWN_OBJECT_SHAPE", "cannot map rigidbody shape", body_pose.get("object_shape"))
    body_position = _vec_object_position(body_pose.get("body_position_world_m"))
    contacts = []
    provenance = Counter()
    for row in snapshot["contacts"]:
        position = _vec3(row["contact_position"], "contact_position")
        point_from_pivot = [position[index] - body_position[index] for index in range(3)]
        normal = _vec3(row["contact_normal"], "contact_normal")
        magnitude = math.sqrt(sum(value * value for value in normal))
        if magnitude <= 1e-12:
            normal_value = None
        else:
            normal_value = [value / magnitude for value in normal]
        contacts.append({"contact_id": str(row.get("finger")), "point_m": point_from_pivot,
                         "normal": normal_value, "provenance": "inferred",
                         "friction": (None if body_pose.get("static_friction") is None
                                      else _finite_number(body_pose["static_friction"], "static_friction"))})
        provenance[str(row.get("contact_truth_source"))] += 1
    hand = str(snapshot["hand"])
    object_id = snapshot["object_id"]
    epoch = snapshot["source_epoch"]
    pose_rows = []
    for row in executor_rows:
        if (row.get("event_type") != "physics_step" or row.get("accepted") is not True
                or row.get("object_id") != object_id
                or str(row.get("hand", "")).lower() != hand
                or row.get("source_epoch") != epoch
                or row.get("palm_relative_position_m") is None):
            continue
        relative = row["palm_relative_position_m"]
        pose_rows.append({"t_s": _finite_number(row.get("timestamp_s"), "executor.timestamp_s"),
                          "position_m": _vec_object_position(relative),
                          "transition_sequence": row.get("transition_sequence")})
    pose_rows.sort(key=lambda row: (row["t_s"], row["transition_sequence"] or 0))
    pose_trace = [{"t_s": row["t_s"], "position_m": row["position_m"]} for row in pose_rows]
    taxonomy = PATTERN_TAXONOMY.get(pattern)
    if taxonomy is None:
        raise AdapterRefusal("UNMAPPED_GRASP_PATTERN", "pattern has no declared H09 taxonomy mapping", pattern)
    case_id = "{}:object={}:hand={}:epoch={}:revision={}:phase={}".format(
        scenario, object_id, hand, epoch, snapshot["revision"], snapshot["phase"])
    document = {
        "schema": oracle.SCHEMA_ID,
        "case_id": case_id,
        "frame": "task_declared",
        "shape": shape,
        "declared_taxonomy": taxonomy,
        "object": {"com_m": [0.0, 0.0, 0.0],
                   "geometry": {"center_reference": "Unity body transform pivot proxy; physical COM not supplied",
                                "object_id": object_id,
                                "target_ids": sorted({str(row.get("target_id", "")) for row in snapshot["contacts"]})}},
        "contacts": contacts,
        "pose_trace": pose_trace,
    }
    evidence = {"center_reference": "Unity body transform pivot proxy; physical center of mass not supplied",
                "contact_provenance": dict(sorted(provenance.items())),
                "trajectory_sample_count": len(pose_trace),
                "trajectory_source": "accepted R19 UNITY_SIMULATION executor palm_relative_position_m" if pose_trace else "NOT_AVAILABLE",
                "trajectory_assessed": len(pose_trace) >= 2,
                "source_sample_ids": [str(row.get("sample_id")) for row in snapshot["contacts"]],
                "fingers": [str(row.get("finger")) for row in snapshot["contacts"]],
                "target_ids": sorted({str(row.get("target_id", "")) for row in snapshot["contacts"]}),
                "body_pose_sample_id": body_pose.get("sample_id"),
                "body_pose_delta_s": abs(float(body_pose["timestamp_s"]) - snapshot["source_timestamp_s"]),
                "static_friction_source": "R19 UNITY_SIMULATION Rigidbody material parameter" if body_pose.get("static_friction") is not None else "UNAVAILABLE"}
    return document, evidence


def _compact_oracle_result(result: Mapping, trajectory_assessed: bool) -> Dict:
    proxy = result.get("stability_proxy")
    return {
        "grade": result.get("grade"),
        "grade_reason": result.get("grade_reason"),
        "contact_count": result.get("geometry", {}).get("contact_count"),
        "convex_span_area_m2": result.get("geometry", {}).get("convex_span_area_m2"),
        "convex_span_contains_pivot_proxy": result.get("geometry", {}).get("convex_span_contains_com"),
        "normal_opposition_deg": result.get("geometry", {}).get("normal_opposition_deg"),
        "taxonomy": result.get("taxonomy"),
        "findings": result.get("finding_codes"),
        "raw_oracle_stability_proxy": proxy,
        "interpretable_stability_proxy": proxy if trajectory_assessed else None,
    }


def _no_normal_ablation(document: Mapping) -> Dict:
    altered = copy.deepcopy(document)
    for contact in altered["contacts"]:
        contact["normal"] = None
    result = oracle.evaluate(altered)
    return {"grade": result["grade"], "findings": result["finding_codes"],
            "normal_inputs_removed": True}


def _owner_evidence(contact_info: Mapping, main_rows: Sequence[Dict], executor_rows: Sequence[Dict],
                    expectation: Mapping) -> Dict:
    transitions = []
    # The contact transition stream is the authoritative lifecycle source.
    # The raw rows are retained in the scenario result, not interpreted as force.
    for row in contact_info["transitions"]:
        transitions.append({"sample_id": row.get("sample_id"),
                            "transition": row.get("grasp_transition"),
                            "object_id": row.get("object_id"),
                            "owner_hand": row.get("owner_hand"),
                            "receiver_hand": row.get("receiver_hand"),
                            "source_epoch": row.get("source_epoch"),
                            "revision": row.get("revision"),
                            "transition_sequence": row.get("transition_sequence"),
                            "triggering_event_sequence": row.get("triggering_event_sequence"),
                            "source_timestamp": row.get("source_timestamp")})
    attachments = []
    for row in executor_rows:
        if row.get("event_type") == "command" and row.get("accepted") is True and row.get("command_type") in ("Attach", "Transfer"):
            attachments.append({"object_id": row.get("object_id"), "hand": row.get("hand"),
                                "command_type": row.get("command_type"),
                                "source_epoch": row.get("source_epoch"),
                                "transition_sequence": row.get("transition_sequence"),
                                "timestamp_s": row.get("timestamp_s")})
    attachments.sort(key=lambda row: (row["timestamp_s"], row["transition_sequence"] or 0))
    observed_hands = []
    for row in main_rows:
        hand = row.get("owner_hand")
        if row.get("has_owner") is True and hand and hand not in observed_hands:
            observed_hands.append(hand)
    owner_ids = sorted({str(row.get("object_id")) for row in main_rows if row.get("has_owner") is True})
    simultaneous_overlap = None
    if expectation["mode"] == "simultaneous":
        # A missing fixed-step key must never collapse unrelated timestamps
        # into the same ``None`` bucket; that would fabricate simultaneity.
        for row in main_rows:
            if row.get("has_owner") is not True or not row.get("owner_hand"):
                continue
            fixed_step = row.get("fixed_step_index")
            if isinstance(fixed_step, bool) or not isinstance(fixed_step, int) or fixed_step < 0:
                raise AdapterRefusal(
                    "INVALID_FIXED_STEP_INDEX",
                    "simultaneous ownership evidence requires a non-negative fixed_step_index",
                    row.get("sample_id"),
                )
        by_fixed_step = defaultdict(lambda: defaultdict(set))
        for row in main_rows:
            if row.get("has_owner") is True and row.get("owner_hand"):
                by_fixed_step[row.get("fixed_step_index")][str(row["owner_hand"])].add(str(row.get("object_id")))
        for fixed_step, owners in sorted(by_fixed_step.items(), key=lambda item: (item[0] is None, item[0])):
            if ("Left" in owners and "Right" in owners
                    and owners["Left"] and owners["Right"]
                    and owners["Left"].isdisjoint(owners["Right"])):
                simultaneous_overlap = {"fixed_step_index": fixed_step,
                                        "left_object_ids": sorted(owners["Left"]),
                                        "right_object_ids": sorted(owners["Right"])}
                break
    return {"expected_from_pinned_Results_md": dict(expectation),
            "observed_owner_hands_in_rigidbody_trace": observed_hands,
            "observed_owned_object_ids": owner_ids,
            "simultaneous_distinct_object_ownership_witness": simultaneous_overlap,
            "accepted_executor_attachments": attachments,
            "contact_transition_count": len(transitions),
            "contact_transitions": transitions}


def _evaluate_scenario(scenario: str, contact_rows: Sequence[Dict], main_rows: Sequence[Dict],
                       executor_rows: Sequence[Dict], results_text: str,
                       stream_hashes: Mapping[str, str]) -> Dict:
    geometries, contact_info = _validate_contact_stream(contact_rows, scenario)
    selected_main, main_info = _validate_main_stream(main_rows, scenario)
    selected_executor = _validate_executor_stream(executor_rows, scenario)
    expectation = _scenario_owner_expectation(results_text, scenario)
    pattern = main_info["selected_pattern"]
    expected_taxonomy = PATTERN_TAXONOMY.get(pattern)
    if expected_taxonomy is None:
        raise AdapterRefusal("UNMAPPED_GRASP_PATTERN", "scenario pattern has no frozen H09 category", pattern)
    snapshots, join_failures = _active_snapshots(geometries, contact_info["events"])
    snapshot_results = []
    first_taxonomy_mismatch = None
    for snapshot in snapshots:
        snapshot_id = "{}:{}:{}:{}:{}:{}".format(scenario, snapshot["object_id"], snapshot["hand"],
                                                  snapshot["source_epoch"], snapshot["revision"], snapshot["phase"])
        try:
            body_pose = _nearest_body_pose(selected_main, snapshot["object_id"], snapshot["source_timestamp_s"])
            document, evidence = _snapshot_document(scenario, snapshot, body_pose,
                                                    pattern, selected_executor)
            result = oracle.evaluate(document)
            compact = _compact_oracle_result(result, evidence["trajectory_assessed"])
            ablation = _no_normal_ablation(document)
            predicted = result["taxonomy"]["predicted"]
            match = predicted == expected_taxonomy
            if not match and first_taxonomy_mismatch is None:
                first_taxonomy_mismatch = {"snapshot_id": snapshot_id,
                                           "expected": expected_taxonomy,
                                           "predicted": predicted,
                                           "source_sample_ids": evidence["source_sample_ids"]}
            snapshot_results.append({"snapshot_id": snapshot_id,
                                     "source_identity": {"scenario_id": scenario,
                                                         "object_id": snapshot["object_id"],
                                                         "hand": snapshot["hand"],
                                                         "source_epoch": snapshot["source_epoch"],
                                                         "revision": snapshot["revision"],
                                                         "source_timestamp_s": snapshot["source_timestamp_s"],
                                                         "phase": snapshot["phase"]},
                                     "expected_taxonomy": expected_taxonomy,
                                     "taxonomy_match": match,
                                     "contact_count_only_baseline": {"accepts": len(snapshot["contacts"]) >= oracle.MIN_CONTACTS,
                                                                      "threshold": oracle.MIN_CONTACTS},
                                     "normal_removed_ablation": ablation,
                                     "geometry_proxy": compact,
                                     "evidence": evidence})
        except (AdapterRefusal, oracle.GraspRefusal) as refusal:
            code = refusal.code if isinstance(refusal, AdapterRefusal) else refusal.code
            snapshot_results.append({"snapshot_id": snapshot_id,
                                     "source_identity": {"scenario_id": scenario,
                                                         "object_id": snapshot["object_id"],
                                                         "hand": snapshot["hand"],
                                                         "source_epoch": snapshot["source_epoch"],
                                                         "revision": snapshot["revision"],
                                                         "source_timestamp_s": snapshot["source_timestamp_s"],
                                                         "phase": snapshot["phase"]},
                                     "typed_refusal": {"code": code, "detail": str(refusal)}})
    owner_evidence = _owner_evidence(contact_info, selected_main, selected_executor, expectation)
    observed = owner_evidence["observed_owner_hands_in_rigidbody_trace"]
    expected = expectation["hands"]
    if expectation["mode"] == "sequence":
        owner_match = observed == expected
    elif expectation["mode"] == "simultaneous":
        owner_match = (sorted(set(observed)) == sorted(set(expected))
                       and owner_evidence["simultaneous_distinct_object_ownership_witness"] is not None)
    else:
        owner_match = sorted(set(observed)) == sorted(set(expected))
    no_contact_expected = expectation["mode"] == "none"
    no_contact_match = (not snapshots and not observed
                        and not owner_evidence["accepted_executor_attachments"]) if no_contact_expected else None
    confusion = Counter()
    for row in snapshot_results:
        taxonomy = row.get("geometry_proxy", {}).get("taxonomy", {}).get("predicted")
        if taxonomy:
            confusion[(expected_taxonomy, taxonomy)] += 1
    first_mismatch = first_taxonomy_mismatch
    if not owner_match and first_mismatch is None:
        first_mismatch = {"kind": "OWNER_COVERAGE_MISMATCH",
                          "expected_owner_hands": expected,
                          "observed_owner_hands": observed,
                          "source": "pinned R19 Results.md versus rigidbody owner trace"}
    if no_contact_expected and no_contact_match is False and first_mismatch is None:
        first_mismatch = {"kind": "EXPECTED_NO_CONTACT_REFUSAL_MISMATCH",
                          "active_geometry_snapshots": len(snapshots),
                          "observed_owner_hands": observed,
                          "accepted_executor_attachments": owner_evidence["accepted_executor_attachments"]}
    baseline_accepted = sum(1 for row in snapshot_results
                            if row.get("contact_count_only_baseline", {}).get("accepts"))
    interpretable = sum(1 for row in snapshot_results
                        if row.get("geometry_proxy", {}).get("interpretable_stability_proxy") is not None)
    normal_stable = sum(1 for row in snapshot_results
                        if isinstance(row.get("geometry_proxy", {}).get("interpretable_stability_proxy"), dict)
                        and row["geometry_proxy"]["interpretable_stability_proxy"].get("proxy_stable") is True)
    count_only_false_accepts = sum(
        1 for row in snapshot_results
        if row.get("contact_count_only_baseline", {}).get("accepts") is True
        and isinstance(row.get("geometry_proxy", {}).get("interpretable_stability_proxy"), dict)
        and row["geometry_proxy"]["interpretable_stability_proxy"].get("proxy_stable") is not True)
    normal_ablation_refused = sum(1 for row in snapshot_results
                                 if row.get("normal_removed_ablation", {}).get("grade") == oracle.GRADE_INSUFFICIENT)
    return {
        "scenario_id": scenario,
        "expected_label_source": "selected_pattern in pinned scenario replay; adapter mapping is explicit",
        "declared_pattern": pattern,
        "expected_taxonomy": expected_taxonomy,
        "expected_contact_behavior": "no active contact events and no executor owner command" if no_contact_expected else "active contact geometry evaluated per source snapshot",
        "no_contact_refusal_match": no_contact_match,
        "geometry_snapshots": len(snapshot_results),
        "evaluated_snapshots": sum(1 for row in snapshot_results if "geometry_proxy" in row),
        "refused_snapshots": sum(1 for row in snapshot_results if "typed_refusal" in row),
        "taxonomy_match_count": sum(1 for row in snapshot_results if row.get("taxonomy_match") is True),
        "taxonomy_mismatch_count": sum(1 for row in snapshot_results if row.get("taxonomy_match") is False),
        "confusion_matrix": [{"expected": key[0], "predicted": key[1], "count": count}
                              for key, count in sorted(confusion.items())],
        "count_only_baseline_accepts": baseline_accepted,
        "normal_aware_stable_snapshots": normal_stable,
        "count_only_false_accepts_vs_normal_aware_proxy": count_only_false_accepts,
        "normal_removed_ablation_refusals": normal_ablation_refused,
        "interpretable_normal_aware_stability_snapshots": interpretable,
        "scenario_refusal": ({"code": "NO_ACTIVE_CONTACTS",
                              "reason": "no Down/Contact/Held event joined to valid geometry"}
                             if no_contact_expected and not snapshots else None),
        "owner_coverage_match": owner_match,
        "owner_evidence": owner_evidence,
        "source_coverage": {
            "contact_trace_source_type_counts": contact_info["source_type_counts"],
            "contact_truth_source_counts": contact_info["contact_truth_source_counts"],
            "contact_trace_records": contact_info["scenario_rows"],
            "valid_geometry_rows": len(geometries),
            "geometry_rejections": contact_info["invalid_geometry_reasons"],
            "event_rows": len(contact_info["events"]),
            "event_geometry_join_failures": join_failures,
            "reset_prelude_rows_excluded": contact_info["reset_rows_excluded"],
            "rigidbody_rows": main_info["scenario_rows"],
            "rigidbody_reset_prelude_rows_excluded": main_info["reset_rows_excluded"],
            "executor_rows": len(selected_executor),
        },
        "trace_sha256": dict(sorted(stream_hashes.items())),
        "first_mismatch": first_mismatch,
        "snapshots": snapshot_results,
    }


def build_result(unity_repo: Path, revision: str = PINNED_REVISION) -> Dict:
    repo = Path(unity_repo).expanduser().resolve()
    resolved = _verify_revision(repo, revision)
    sums_raw = _git_blob(repo, resolved, SUMS_PATH)
    sums = _parse_sums(sums_raw)
    results_raw = _git_blob(repo, resolved, RESULTS_PATH)
    results_text = results_raw.decode("utf-8")
    scenarios = []
    all_hashes = {RESULTS_PATH: hashlib.sha256(results_raw).hexdigest()}
    for scenario in EXPECTED_SCENARIOS:
        paths = {"contacts": "{}/{}.contacts.ndjson".format(TRACE_ROOT, scenario),
                 "rigidbody": "{}/{}.ndjson".format(TRACE_ROOT, scenario),
                 "executor": "{}/{}.executor.ndjson".format(TRACE_ROOT, scenario)}
        streams = {}
        hashes = {}
        for stream_name, path in paths.items():
            raw = _git_blob(repo, resolved, path)
            relpath = path[len("evidence/R19/"):]
            expected_sha = sums.get(relpath)
            actual_sha = hashlib.sha256(raw).hexdigest()
            if expected_sha is None or actual_sha != expected_sha:
                raise AdapterRefusal("TRACE_HASH_MISMATCH", "pinned trace does not match R19 SHA256SUMS", path)
            all_hashes[path] = actual_sha
            hashes[stream_name] = actual_sha
            streams[stream_name] = raw
        contact_rows = _json_lines(streams["contacts"], paths["contacts"])
        main_rows = _json_lines(streams["rigidbody"], paths["rigidbody"])
        executor_rows = _json_lines(streams["executor"], paths["executor"], allow_empty=True)
        scenarios.append(_evaluate_scenario(scenario, contact_rows, main_rows,
                                            executor_rows, results_text, hashes))
    return {
        "schema_version": SCHEMA_VERSION,
        "task_id": "DS-H09-110",
        "measurement_level": "PINNED_R19_UNITY_SIMULATION_REPLAY",
        "source_revision": resolved,
        "source_repo": str(repo),
        "source_file_hashes": dict(sorted(all_hashes.items())),
        "coordinate_contract": "contact world positions in metres; normals in Unity world unit vectors; object pivot translation used only as declared geometric center proxy",
        "provenance_contract": "R19 source_type REPLAY and contact_truth_source InferredContact; no device, patient, clinical or force measurement",
        "parameters": {"body_pose_match_tolerance_s": BODY_POSE_TOLERANCE_S,
                       "active_contact_event_kinds": sorted(ACTIVE_EVENTS),
                       "terminal_event_kinds": sorted(TERMINAL_EVENTS),
                       "pattern_to_oracle_taxonomy": dict(sorted(PATTERN_TAXONOMY.items())),
                       "trajectory_min_samples_for_interpretable_proxy": 2,
                       "count_only_baseline_min_contacts": oracle.MIN_CONTACTS},
        "scenario_count": len(scenarios),
        "scenario_denominator": len(EXPECTED_SCENARIOS),
        "all_owner_coverage_matches": all(scenario["owner_coverage_match"] for scenario in scenarios),
        "all_expected_scenarios_loaded": len(scenarios) == len(EXPECTED_SCENARIOS),
        "scenarios": scenarios,
        "claim": "deterministic software replay adapter to an existing geometric proxy; no grip force, patient, device or clinical claim",
    }


def canonical_json(payload: Mapping) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=True, indent=2,
                      allow_nan=False) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unity-repo", default=str(DEFAULT_UNITY_REPO))
    parser.add_argument("--revision", default=PINNED_REVISION)
    parser.add_argument("--out", default=str(_HERE / "results" / "DS-H09-110.json"))
    args = parser.parse_args(argv)
    try:
        result = build_result(Path(args.unity_repo), args.revision)
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(canonical_json(result), encoding="utf-8", newline="\n")
        print(json.dumps({"status": "OK", "scenarios": result["scenario_count"],
                          "out": str(output)}, sort_keys=True))
        return 0
    except AdapterRefusal as refusal:
        print(json.dumps({"status": "REFUSED", "code": refusal.code,
                          "message": refusal.message, "detail": refusal.detail},
                         sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
