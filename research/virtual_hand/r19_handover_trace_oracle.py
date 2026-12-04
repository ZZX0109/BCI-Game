"""Evaluate pinned R19 handover traces without changing the accepted oracle.

The adapter deliberately keeps the R19 transition/executor stream beside the
contact-only BimanualOracle result.  The latter has no explicit transfer input,
so a disagreement at a transfer is reported instead of patched away.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

# Running this file by path sets sys.path[0] to research/virtual_hand.  Add the
# pinned research checkout root so the already-accepted oracle modules resolve
# without installing or vendoring anything.
_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(_REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPOSITORY_ROOT))

from research.virtual_hand import bimanual_oracle as bo
from research.virtual_hand import contact_oracle as co


TASK_ID = "DS-H11-110"
PINNED_REVISION = "885f5a78d4a706ed5f7273a0da03e4af5cdc6223"
CONTACT_SCHEMA = "neuralife.contact-grasp-trace/1.0.0"
EXECUTOR_SCHEMA = "neuralife.physical_grasp.v1"
CONTACT_FRAME = "unity_world_m; normal=unity_world_unit"
SCENARIOS = (
    "LeftToRightHandover",
    "RightToLeftHandover",
    "TrackingLossRecovery",
    "StaleDuplicateProtection",
    "IndependentObjects",
)

# These expected episodes are frozen from the task's declared Stage 1 cases,
# not inferred from the transition stream under test. Epochs make recovery
# episodes distinguishable even when the same hand reacquires the object.
EXPECTED_RESULT_LABELS = {
    "LeftToRightHandover": "Left then Right",
    "RightToLeftHandover": "Right then Left",
    "TrackingLossRecovery": "Left before loss and after recovery",
    "StaleDuplicateProtection": "Left before regression and after fresh epoch",
    "IndependentObjects": "Left and Right simultaneously",
}
EXPECTED_OWNER_EPISODES = {
    "LeftToRightHandover": {"101": [("left", 6), ("right", 6)]},
    "RightToLeftHandover": {"303": [("right", 7), ("left", 7)]},
    "TrackingLossRecovery": {"202": [("left", 10), ("left", 11)]},
    "StaleDuplicateProtection": {"101": [("left", 13), ("left", 14)]},
    "IndependentObjects": {"202": [("left", 8)], "101": [("right", 8)]},
}

GRASP_POLICIES = {
    "Pinch": {"required": ("Thumb", "Index")},
    "Tripod": {"required": ("Thumb", "Index", "Middle")},
    "Power": {
        "required": ("Thumb",),
        "pool": ("Index", "Middle", "Ring", "Little"),
        "minimum_additional": 3,
    },
}

DEFAULT_UNITY_REPO = Path(os.environ.get(
    "NEURALIFE_UNITY_REPO",
    "C:/Users/Ait/Desktop/Neuralife/Unity/Game04-VirtualHand",
))


class TraceRefusal(ValueError):
    """Typed fail-closed refusal with a stable code and source identity."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail

    def as_dict(self) -> Dict:
        return {"code": self.code, "message": str(self), "detail": self.detail}


def canonical_json(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _git(repo: Path, *args: str) -> bytes:
    completed = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(repo), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise TraceRefusal("PINNED_GIT_READ_FAILED", "read-only pinned Git operation failed", detail)
    return completed.stdout


def verify_revision(repo: Path, revision: str = PINNED_REVISION) -> str:
    if revision != PINNED_REVISION:
        raise TraceRefusal("UNPINNED_REVISION", "only the task-pinned R19 SHA is allowed", revision)
    resolved = _git(repo, "rev-parse", "--verify", "{}^{{commit}}".format(revision)).decode("ascii").strip()
    if resolved != PINNED_REVISION:
        raise TraceRefusal("PINNED_REVISION_MISMATCH", "Git resolved a different R19 commit", resolved)
    return resolved


def _git_blob(repo: Path, revision: str, path: str) -> bytes:
    if path.startswith("/") or ".." in Path(path).parts:
        raise TraceRefusal("UNSAFE_SOURCE_PATH", "source path must stay inside the pinned repository", path)
    repo_path = path if path.startswith("Assets/") else "evidence/R19/{}".format(path)
    return _git(repo, "show", "{}:{}".format(revision, repo_path))


def _parse_sums(raw: bytes) -> Dict[str, str]:
    result = {}
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise TraceRefusal("MALFORMED_SHA256SUMS", "checksum manifest is not UTF-8", exc.start)
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]) is None:
            raise TraceRefusal("MALFORMED_SHA256SUMS", "invalid checksum manifest row", line_number)
        path = parts[1].strip().lstrip("* ").replace("\\", "/")
        if path in result:
            raise TraceRefusal("DUPLICATE_CHECKSUM_PATH", "checksum manifest repeats a path", path)
        result[path] = parts[0].lower()
    return result


def _checked_blob(repo: Path, revision: str, relpath: str,
                  sums: Mapping[str, str]) -> Tuple[bytes, str]:
    expected = sums.get(relpath)
    if expected is None:
        raise TraceRefusal("CHECKSUM_MISSING", "pinned manifest does not cover required source", relpath)
    raw = _git_blob(repo, revision, relpath)
    actual = _sha256(raw)
    if actual != expected:
        raise TraceRefusal("CHECKSUM_MISMATCH", "pinned source bytes differ from SHA256SUMS", {
            "path": relpath, "expected": expected, "actual": actual,
        })
    return raw, actual


def _json_lines(raw: bytes, label: str) -> List[Dict]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TraceRefusal("INVALID_UTF8", "NDJSON is not UTF-8", {"path": label, "offset": exc.start})
    rows = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise TraceRefusal("MALFORMED_NDJSON", "invalid JSON row", {
                "path": label, "line": line_number, "error": exc.msg,
            })
        if not isinstance(row, dict):
            raise TraceRefusal("MALFORMED_ROW", "NDJSON row must be an object", {
                "path": label, "line": line_number,
            })
        rows.append(row)
    if not rows:
        raise TraceRefusal("EMPTY_STREAM", "pinned stream has no rows", label)
    return rows


def _finite_number(value, label: str, identity=None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TraceRefusal("INVALID_NUMBER", "expected a finite numeric field", {
            "field": label, "identity": identity, "value": value,
        })
    value = float(value)
    if not math.isfinite(value):
        raise TraceRefusal("NONFINITE_NUMBER", "non-finite numeric field is refused", {
            "field": label, "identity": identity,
        })
    return value


def _strict_int(value, label: str, identity=None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TraceRefusal("INVALID_INTEGER", "expected an integer identity", {
            "field": label, "identity": identity, "value": value,
        })
    return value


def _object_id(value, label: str) -> str:
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int)):
        raise TraceRefusal("INVALID_OBJECT_ID", "object identity must be a string or integer", {
            "field": label, "value": value,
        })
    value = str(value)
    if not value:
        raise TraceRefusal("INVALID_OBJECT_ID", "object identity cannot be empty", label)
    return value


def _hand(value, label: str, allow_empty: bool = False) -> Optional[str]:
    if allow_empty and value in (None, ""):
        return None
    if not isinstance(value, str):
        raise TraceRefusal("INVALID_HAND", "hand identity must be a declared string", {"field": label, "value": value})
    normal = value.strip().lower()
    if normal not in co.HANDS:
        raise TraceRefusal("INVALID_HAND", "unknown hand identity", {"field": label, "value": value})
    return normal


def _finger(value, label: str) -> str:
    if not isinstance(value, str):
        raise TraceRefusal("INVALID_FINGER", "finger identity must be a declared string", {"field": label, "value": value})
    by_lower = {item.lower(): item for item in co.FINGERS}
    normal = by_lower.get(value.strip().lower())
    if normal is None:
        raise TraceRefusal("INVALID_FINGER", "unknown finger identity", {"field": label, "value": value})
    return normal


def _optional_time(value, label: str, identity=None) -> Optional[float]:
    if value is None:
        return None
    return _finite_number(value, label, identity)


def _scenario_rows(rows: Sequence[Dict], scenario: str, label: str) -> Tuple[List[Dict], int]:
    selected, reset_rows = [], 0
    for index, row in enumerate(rows, 1):
        if "scenario_id" not in row:
            raise TraceRefusal("MISSING_SCENARIO_ID", "contact row lacks scenario identity", {
                "path": label, "row": index,
            })
        if row["scenario_id"] == scenario:
            selected.append(row)
        elif row["scenario_id"] == "R19_RESET":
            reset_rows += 1
        else:
            raise TraceRefusal("UNEXPECTED_SCENARIO_ID", "contact file contains an undeclared scenario", {
                "path": label, "row": index, "scenario": row["scenario_id"],
            })
    if not selected:
        raise TraceRefusal("SCENARIO_NOT_FOUND", "contact file has no rows for scenario", scenario)
    return selected, reset_rows


def _owner_label(results_text: str, scenario: str) -> str:
    for line in results_text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[0] == scenario:
            return cells[2]
    raise TraceRefusal("EXPECTED_OWNER_LABEL_MISSING", "pinned Results.md lacks expected owner row", scenario)


def _validate_common_row(row: Mapping, scenario: str, index: int) -> None:
    required = (
        "schema_version", "record_kind", "source_type", "coordinate_frame", "unit",
        "scenario_id", "object_id", "hand", "source_epoch", "revision",
        "source_timestamp", "sample_id", "validity",
    )
    missing = [name for name in required if name not in row]
    if missing:
        raise TraceRefusal("MISSING_FIELD", "contact record lacks required fields", {
            "scenario": scenario, "row": index, "missing": missing,
        })
    if row["schema_version"] != CONTACT_SCHEMA:
        raise TraceRefusal("CONTACT_SCHEMA_MISMATCH", "unexpected pinned contact schema", row["schema_version"])
    if row["scenario_id"] != scenario:
        raise TraceRefusal("SCENARIO_FILTER_FAILURE", "selected row belongs to another scenario", row.get("scenario_id"))
    if row["source_type"] != "REPLAY":
        raise TraceRefusal("UNEXPECTED_CONTACT_SOURCE", "only explicitly tagged R19 REPLAY is allowed", row["source_type"])
    if row["coordinate_frame"] != CONTACT_FRAME or row["unit"] != "m":
        raise TraceRefusal("UNDECLARED_COORDINATE_CONTRACT", "contact frame or unit changed", row.get("sample_id"))
    if not isinstance(row["sample_id"], str) or not row["sample_id"]:
        raise TraceRefusal("INVALID_SAMPLE_ID", "source sample identity is missing", index)
    if not isinstance(row["validity"], bool):
        raise TraceRefusal("INVALID_VALIDITY", "validity must remain an explicit boolean", row["sample_id"])
    if row["revision"] is not None:
        _strict_int(row["revision"], "revision", row["sample_id"])
    if row["source_epoch"] is not None:
        _strict_int(row["source_epoch"], "source_epoch", row["sample_id"])
    _optional_time(row["source_timestamp"], "source_timestamp", row["sample_id"])
    _finite_number(row.get("decision_time"), "decision_time", row["sample_id"])
    _object_id(row["object_id"], "object_id")


def _validate_transition_sequence(transitions: Sequence[Dict]) -> None:
    seen = set()
    previous = None
    for transition in transitions:
        sequence = _strict_int(transition.get("transition_sequence"), "transition_sequence",
                               transition.get("sample_id"))
        if sequence <= 0:
            raise TraceRefusal("INVALID_TRANSITION_SEQUENCE", "transition sequence must be positive", sequence)
        if sequence in seen:
            raise TraceRefusal("DUPLICATE_TRANSITION_SEQUENCE", "transition sequence is duplicated", {
                "transition_sequence": sequence,
                "sample_id": transition.get("sample_id"),
                "triggering_event_sequence": transition.get("triggering_event_sequence"),
            })
        if previous is not None and sequence <= previous:
            raise TraceRefusal("TRANSITION_SEQUENCE_REWOUND", "transition sequence is not monotonic in source order", {
                "previous_transition_sequence": previous,
                "transition_sequence": sequence,
                "sample_id": transition.get("sample_id"),
                "triggering_event_sequence": transition.get("triggering_event_sequence"),
            })
        seen.add(sequence)
        previous = sequence


def _validate_event_sequence_ids(event_rows: Sequence[Dict]) -> None:
    seen = set()
    for row in event_rows:
        if row["contact_event"] == co.EVENT_CONTACT:
            continue
        sequence = row["event_sequence"]
        if sequence in seen:
            raise TraceRefusal("DUPLICATE_EVENT_SEQUENCE", "contact event ID is duplicated", {
                "event_sequence": sequence,
                "sample_id": row["sample_id"],
            })
        seen.add(sequence)


def _parse_contact_records(rows: Sequence[Dict], scenario: str) -> Tuple[List[co.ContactEvent], List[Dict], Dict]:
    selected, reset_rows = _scenario_rows(rows, scenario, "contact stream")
    events: List[co.ContactEvent] = []
    event_rows: List[Dict] = []
    transitions: List[Dict] = []
    counts = collections.Counter()

    for index, row in enumerate(selected, 1):
        _validate_common_row(row, scenario, index)
        kind = row["record_kind"]
        counts[kind] += 1
        if kind == "geometry":
            continue
        if kind == "contact_event":
            event_kind = row.get("contact_event")
            if event_kind not in co.ALL_EVENT_KINDS:
                raise TraceRefusal("UNKNOWN_CONTACT_EVENT", "unrecognized contact event kind", {
                    "sample_id": row["sample_id"], "contact_event": event_kind,
                })
            if row["validity"] is not True:
                raise TraceRefusal("INVALID_CONTACT_EVENT", "invalid source contact event cannot affect ownership", {
                    "sample_id": row["sample_id"], "event_sequence": row.get("event_sequence"),
                })
            if row.get("contact_truth_source") != "InferredContact":
                raise TraceRefusal("UNDECLARED_CONTACT_TRUTH", "contact event is not explicitly tagged InferredContact", {
                    "sample_id": row["sample_id"],
                    "contact_truth_source": row.get("contact_truth_source"),
                })
            hand = _hand(row["hand"], "hand")
            finger = _finger(row.get("finger"), "finger")
            object_id = _object_id(row["object_id"], "object_id")
            event_sequence = _strict_int(row.get("event_sequence"), "event_sequence", row["sample_id"])
            if event_kind != co.EVENT_CONTACT:
                if event_sequence <= 0:
                    raise TraceRefusal("INVALID_EVENT_SEQUENCE", "edge event requires a positive source ID", row["sample_id"])
            if row["revision"] is None and event_kind not in co.TERMINAL_EVENT_KINDS:
                raise TraceRefusal("EVENT_REVISION_MISSING", "only terminal source events may lack a revision", {
                    "event_sequence": event_sequence, "sample_id": row["sample_id"],
                })
            source_epoch = row["source_epoch"]
            decision_time = _finite_number(row["decision_time"], "decision_time", row["sample_id"])
            source_time = _optional_time(row["source_timestamp"], "source_timestamp", row["sample_id"])
            raw_reason = row.get("cancel_reason")
            reason = None if raw_reason in (None, "", "None") else str(raw_reason)
            events.append(co.ContactEvent(
                kind=event_kind,
                hand=hand,
                finger=finger,
                object_id=object_id,
                timestamp_s=decision_time,
                sequence=event_sequence,
                distance_m=None,
                normal_velocity_mps=None,
                truth_grade=co.TRUTH_INFERRED,
                reason=reason,
            ))
            event_rows.append({
                "sample_id": row["sample_id"],
                "event_sequence": event_sequence,
                "contact_event": event_kind,
                "object_id": object_id,
                "hand": hand,
                "finger": finger,
                "source_epoch": source_epoch,
                "revision": row["revision"],
                "phase": row.get("phase", ""),
                "source_timestamp_s": source_time,
                "decision_time_s": decision_time,
                "cancel_reason_raw": raw_reason,
            })
            continue
        if kind == "grasp_transition":
            transition_name = row.get("grasp_transition")
            if not isinstance(transition_name, str) or not transition_name:
                raise TraceRefusal("UNKNOWN_GRASP_TRANSITION", "grasp transition name is missing", row["sample_id"])
            if row["validity"] is not True:
                raise TraceRefusal("INVALID_GRASP_TRANSITION", "invalid transition cannot substantiate ownership", {
                    "sample_id": row["sample_id"],
                    "transition_sequence": row.get("transition_sequence"),
                })
            if row.get("contact_truth_source") != "InferredContact":
                raise TraceRefusal("UNDECLARED_CONTACT_TRUTH", "grasp transition is not explicitly tagged InferredContact", {
                    "sample_id": row["sample_id"],
                    "contact_truth_source": row.get("contact_truth_source"),
                })
            transition_sequence = _strict_int(row.get("transition_sequence"), "transition_sequence", row["sample_id"])
            source_epoch = row["source_epoch"]
            if source_epoch is None:
                raise TraceRefusal("MISSING_TRANSITION_EPOCH", "grasp transition requires a source epoch", row["sample_id"])
            trigger_sequence = _strict_int(row.get("triggering_event_sequence"),
                                           "triggering_event_sequence", row["sample_id"])
            if trigger_sequence <= 0:
                raise TraceRefusal("MISSING_TRIGGER_EVENT_ID", "grasp transition must retain its triggering event ID", {
                    "transition_sequence": transition_sequence,
                    "sample_id": row["sample_id"],
                })
            revision = _strict_int(row["revision"], "revision", row["sample_id"])
            transition = {
                "sample_id": row["sample_id"],
                "transition_sequence": transition_sequence,
                "grasp_transition": transition_name,
                "object_id": _object_id(row["object_id"], "object_id"),
                "owner_hand": _hand(row.get("owner_hand"), "owner_hand", allow_empty=True),
                "receiver_hand": _hand(row.get("receiver_hand"), "receiver_hand", allow_empty=True),
                "source_epoch": source_epoch,
                "revision": revision,
                "triggering_event_sequence": trigger_sequence,
                "grasp_mode": row.get("grasp_mode", ""),
                "phase": row.get("phase", ""),
                "decision_time_s": _finite_number(row["decision_time"], "decision_time", row["sample_id"]),
                "source_timestamp_s": _optional_time(row["source_timestamp"], "source_timestamp", row["sample_id"]),
                "has_owner": row.get("has_owner"),
                "preview_command": row.get("preview_command", ""),
            }
            transitions.append(transition)
            continue
        raise TraceRefusal("UNKNOWN_RECORD_KIND", "unexpected contact trace record kind", {
            "sample_id": row["sample_id"], "record_kind": kind,
        })

    _validate_event_sequence_ids(event_rows)
    _validate_transition_sequence(transitions)
    if not events or not transitions:
        raise TraceRefusal("INCOMPLETE_SCENARIO", "scenario needs both source contact events and transitions", scenario)
    return events, event_rows, {
        "rows_selected": len(selected),
        "reset_rows_excluded": reset_rows,
        "record_kind_counts": dict(sorted(counts.items())),
        "contact_event_count_including_mirrors": len(events),
        "transition_count": len(transitions),
    }, transitions


def _validate_trigger_joins(event_rows: Sequence[Dict], transitions: Sequence[Dict]) -> Tuple[Dict[int, Dict], List[Dict]]:
    by_sequence = {row["event_sequence"]: row for row in event_rows
                   if row["contact_event"] != co.EVENT_CONTACT}
    joins = []
    by_transition = {}
    for transition in transitions:
        event_sequence = transition["triggering_event_sequence"]
        event = by_sequence.get(event_sequence)
        if event is None or event["object_id"] != transition["object_id"]:
            raise TraceRefusal("TRIGGER_EVENT_MISSING", "transition cannot join its exact source event ID", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": event_sequence,
                "object_id": transition["object_id"],
            })
        event_epoch = event["source_epoch"]
        epoch_status = "MATCH"
        if event_epoch is None:
            if event["contact_event"] not in co.TERMINAL_EVENT_KINDS:
                raise TraceRefusal("TRIGGER_EVENT_EPOCH_MISSING", "only terminal events may have null source epoch", {
                    "transition_sequence": transition["transition_sequence"],
                    "triggering_event_sequence": event_sequence,
                    "event_sample_id": event["sample_id"],
                })
            epoch_status = "TERMINAL_SOURCE_EPOCH_NULL_RETAINED"
        elif event_epoch != transition["source_epoch"]:
            raise TraceRefusal("TRIGGER_EPOCH_MISMATCH", "trigger event and transition source epochs differ", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": event_sequence,
                "event_source_epoch": event_epoch,
                "transition_source_epoch": transition["source_epoch"],
            })
        by_transition[transition["transition_sequence"]] = event
        joins.append({
            "transition_sequence": transition["transition_sequence"],
            "transition_sample_id": transition["sample_id"],
            "triggering_event_sequence": event_sequence,
            "event_sample_id": event["sample_id"],
            "event_kind": event["contact_event"],
            "event_hand": event["hand"],
            "event_finger": event["finger"],
            "object_id": transition["object_id"],
            "event_source_epoch": event_epoch,
            "transition_source_epoch": transition["source_epoch"],
            "epoch_join": epoch_status,
        })
    return by_transition, joins


def _parse_executor(rows: Sequence[Dict], scenario: str,
                    transitions: Sequence[Dict]) -> Tuple[List[Dict], Dict]:
    transition_index = {
        (row["object_id"], row["source_epoch"], row["transition_sequence"]): row
        for row in transitions
    }
    commands = []
    event_counts = collections.Counter()
    command_keys = set()
    accepted_counts = collections.Counter()
    for index, row in enumerate(rows, 1):
        if row.get("scenario_id", scenario) != scenario:
            raise TraceRefusal("UNEXPECTED_SCENARIO_ID", "executor file contains another scenario", row.get("scenario_id"))
        required = ("schema_version", "source", "event_type", "timestamp_s", "accepted",
                    "object_id", "hand", "source_epoch", "transition_sequence")
        missing = [name for name in required if name not in row]
        if missing:
            raise TraceRefusal("MISSING_EXECUTOR_FIELD", "executor row lacks required fields", {
                "scenario": scenario, "row": index, "missing": missing,
            })
        if row["schema_version"] != EXECUTOR_SCHEMA or row["source"] != "UNITY_SIMULATION":
            raise TraceRefusal("EXECUTOR_SCHEMA_MISMATCH", "unexpected executor schema/source", {
                "row": index, "schema_version": row["schema_version"], "source": row["source"],
            })
        event_type = row["event_type"]
        if event_type not in ("command", "physics_step"):
            raise TraceRefusal("UNKNOWN_EXECUTOR_EVENT", "unexpected executor event type", {
                "row": index, "event_type": event_type,
            })
        event_counts[event_type] += 1
        if not isinstance(row["accepted"], bool):
            raise TraceRefusal("INVALID_EXECUTOR_ACCEPTED", "accepted must remain an explicit boolean", index)
        accepted_counts[str(row["accepted"]).lower()] += 1
        time_s = _finite_number(row["timestamp_s"], "timestamp_s", row.get("record_sequence"))
        object_id = _object_id(row["object_id"], "object_id")
        hand = _hand(row["hand"], "hand")
        epoch = _strict_int(row["source_epoch"], "source_epoch", row.get("record_sequence"))
        transition_sequence = _strict_int(row["transition_sequence"], "transition_sequence", row.get("record_sequence"))
        if event_type == "command":
            key = (object_id, epoch, transition_sequence)
            transition = transition_index.get(key)
            if transition is None:
                raise TraceRefusal("EXECUTOR_TRANSITION_MISSING", "executor command has no exact transition join", {
                    "record_sequence": row.get("record_sequence"),
                    "object_id": object_id,
                    "source_epoch": epoch,
                    "transition_sequence": transition_sequence,
                })
            if key in command_keys:
                raise TraceRefusal("DUPLICATE_EXECUTOR_COMMAND", "executor repeats a transition command identity", {
                    "object_id": object_id, "source_epoch": epoch,
                    "transition_sequence": transition_sequence,
                })
            command_keys.add(key)
            commands.append({
                "object_id": object_id,
                "source_epoch": epoch,
                "transition_sequence": transition_sequence,
                "command_type": row.get("command_type"),
                "hand": hand,
                "previous_owner_hand": _hand(row.get("previous_owner_hand"), "previous_owner_hand", allow_empty=True),
                "accepted": row["accepted"],
                "timestamp_s": time_s,
                "record_sequence": row.get("record_sequence"),
                "refusal": row.get("refusal"),
                "transition_type": transition["grasp_transition"],
            })
    return commands, {
        "record_count": len(rows),
        "event_type_counts": dict(sorted(event_counts.items())),
        "accepted_counts": dict(sorted(accepted_counts.items())),
        "command_count": len(commands),
        "command_transition_join_count": len(commands),
    }


def _active_snapshots(event_rows: Sequence[Dict]) -> Tuple[Dict[Tuple[str, int, str], List[str]], Dict]:
    active: Dict[Tuple[str, str], set] = collections.defaultdict(set)
    snapshots: Dict[Tuple[str, int], List[str]] = {}
    diagnostics = collections.Counter()
    for row in sorted(event_rows, key=lambda item: (
            item["decision_time_s"], item["event_sequence"], item["sample_id"])):
        kind = row["contact_event"]
        if kind == co.EVENT_CONTACT:
            continue
        key = (row["object_id"], row["hand"])
        fingers = active[key]
        finger = row["finger"]
        if kind == co.EVENT_DOWN:
            if finger in fingers:
                diagnostics["duplicate_down_while_active"] += 1
            fingers.add(finger)
        elif kind == co.EVENT_HELD:
            if finger not in fingers:
                diagnostics["held_without_active_down"] += 1
        elif kind in co.TERMINAL_EVENT_KINDS:
            if finger not in fingers:
                diagnostics["terminal_without_active_down"] += 1
            else:
                fingers.remove(finger)
        for side in co.HANDS:
            snapshots[(row["object_id"], row["event_sequence"], side)] = sorted(
                active[(row["object_id"], side)], key=co.FINGERS.index)
    return snapshots, dict(sorted(diagnostics.items()))


def _policy_satisfied(mode: str, active_fingers: Iterable[str]) -> Tuple[bool, Dict]:
    policy = GRASP_POLICIES.get(mode)
    if policy is None:
        raise TraceRefusal("UNKNOWN_GRASP_MODE", "source transition uses an undeclared grasp mode", mode)
    active = set(active_fingers)
    missing = [finger for finger in policy["required"] if finger not in active]
    pool = policy.get("pool", ())
    additional_count = sum(1 for finger in pool if finger in active)
    minimum = policy.get("minimum_additional", 0)
    satisfied = not missing and additional_count >= minimum
    return satisfied, {
        "mode": mode,
        "active_fingers": sorted(active, key=co.FINGERS.index),
        "required_fingers": list(policy["required"]),
        "additional_finger_count": additional_count,
        "minimum_additional_fingers": minimum,
        "missing_required_fingers": missing,
        "satisfied": satisfied,
    }


def _validate_grasp_stability(transitions: Sequence[Dict],
                              trigger_events: Mapping[int, Dict],
                              snapshots: Mapping[Tuple[str, int], List[str]]) -> List[Dict]:
    checks = []
    for transition in transitions:
        kind = transition["grasp_transition"]
        if kind not in ("GraspAcquired", "HandoverPending", "HandoverCompleted"):
            continue
        trigger = trigger_events[transition["transition_sequence"]]
        if kind == "HandoverPending":
            receiver = transition["receiver_hand"]
        elif kind == "HandoverCompleted":
            receiver = transition["receiver_hand"] or transition["owner_hand"]
        else:
            receiver = transition["owner_hand"]
        if receiver is None:
            raise TraceRefusal("GRASP_RECEIVER_MISSING", "grasp transition has no hand to validate", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": transition["triggering_event_sequence"],
            })
        active = snapshots.get((transition["object_id"],
                                transition["triggering_event_sequence"], receiver), [])
        satisfied, policy = _policy_satisfied(transition["grasp_mode"], active)
        check = {
            "transition_sequence": transition["transition_sequence"],
            "transition_type": kind,
            "triggering_event_sequence": transition["triggering_event_sequence"],
            "triggering_event_sample_id": trigger["sample_id"],
            "object_id": transition["object_id"],
            "receiver_hand": receiver,
            "source_epoch": transition["source_epoch"],
            "contact_policy": policy,
        }
        if not satisfied:
            raise TraceRefusal("GRASP_CONTACTS_INSUFFICIENT", "transition fired without its declared grasp-mode contacts", check)
        checks.append(check)
    return checks


def _derive_owner_episodes(transitions: Sequence[Dict]) -> Tuple[Dict[str, List[Dict]], List[Dict], Dict]:
    current: Dict[str, str] = {}
    pending: Dict[str, Dict] = {}
    episodes: Dict[str, List[Dict]] = collections.defaultdict(list)
    open_episode: Dict[str, Dict] = {}
    intervals: List[Dict] = []
    stats = collections.Counter()

    def close_episode(object_id: str, transition: Dict) -> None:
        episode = open_episode.pop(object_id, None)
        if episode is None:
            raise TraceRefusal("OWNER_TERMINAL_WITHOUT_ACQUIRE", "owner terminal has no active acquisition", {
                "transition_sequence": transition["transition_sequence"],
                "transition_type": transition["grasp_transition"],
                "object_id": object_id,
            })
        episode["end_time_s"] = transition["decision_time_s"]
        episode["end_transition_sequence"] = transition["transition_sequence"]
        intervals.append(dict(episode))

    for transition in sorted(transitions, key=lambda item: (
            item["decision_time_s"], item["transition_sequence"])):
        kind = transition["grasp_transition"]
        object_id = transition["object_id"]
        sequence = transition["transition_sequence"]
        owner = transition["owner_hand"]
        if kind == "GraspAcquired":
            if object_id in current:
                raise TraceRefusal("OWNER_OVERLAP", "new grasp acquired while another hand still owns the same object", {
                    "transition_sequence": sequence,
                    "object_id": object_id,
                    "current_owner": current[object_id],
                    "new_owner": owner,
                    "triggering_event_sequence": transition["triggering_event_sequence"],
                })
            if owner is None:
                raise TraceRefusal("OWNER_IDENTITY_MISSING", "GraspAcquired lacks owner identity", sequence)
            current[object_id] = owner
            episode = {
                "object_id": object_id,
                "hand": owner,
                "source_epoch": transition["source_epoch"],
                "start_time_s": transition["decision_time_s"],
                "end_time_s": None,
                "start_transition_sequence": sequence,
                "end_transition_sequence": None,
            }
            episodes[object_id].append(episode)
            open_episode[object_id] = episode
            stats["grasp_acquired"] += 1
            continue
        if kind == "HandoverPending":
            receiver = transition["receiver_hand"]
            if current.get(object_id) != owner or receiver is None or receiver == owner:
                raise TraceRefusal("INVALID_HANDOVER_PENDING", "pending transfer identities do not match active ownership", {
                    "transition_sequence": sequence, "object_id": object_id,
                    "active_owner": current.get(object_id), "declared_owner": owner,
                    "receiver": receiver,
                })
            if object_id in pending:
                raise TraceRefusal("DUPLICATE_HANDOVER_PENDING", "object already has a pending transfer", sequence)
            pending[object_id] = {
                "owner": owner,
                "receiver": receiver,
                "source_epoch": transition["source_epoch"],
                "decision_time_s": transition["decision_time_s"],
                "transition_sequence": sequence,
                "triggering_event_sequence": transition["triggering_event_sequence"],
            }
            stats["handover_pending"] += 1
            continue
        if kind == "HandoverCompleted":
            pending_record = pending.get(object_id)
            if pending_record is None:
                raise TraceRefusal("COMPLETION_WITHOUT_PENDING", "handover completed without a pending state", {
                    "transition_sequence": sequence,
                    "triggering_event_sequence": transition["triggering_event_sequence"],
                    "object_id": object_id,
                })
            new_owner = transition["receiver_hand"] or owner
            if current.get(object_id) != pending_record["owner"] or new_owner != pending_record["receiver"] or owner != new_owner:
                raise TraceRefusal("HANDOVER_OWNER_MISMATCH", "completion does not transfer the pending object to its receiver", {
                    "transition_sequence": sequence,
                    "pending": pending_record,
                    "active_owner": current.get(object_id),
                    "declared_owner": owner,
                    "declared_receiver": new_owner,
                })
            close_episode(object_id, transition)
            current[object_id] = new_owner
            episode = {
                "object_id": object_id,
                "hand": new_owner,
                "source_epoch": transition["source_epoch"],
                "start_time_s": transition["decision_time_s"],
                "end_time_s": None,
                "start_transition_sequence": sequence,
                "end_transition_sequence": None,
            }
            episodes[object_id].append(episode)
            open_episode[object_id] = episode
            pending.pop(object_id, None)
            stats["handover_completed"] += 1
            continue
        if kind == "HandoverAborted":
            pending.pop(object_id, None)
            stats["handover_aborted"] += 1
            continue
        if kind in ("GraspReleased", "GraspCancelled"):
            terminal_owner = owner or _hand(transition.get("hand"), "hand", allow_empty=True)
            if current.get(object_id) != terminal_owner:
                raise TraceRefusal("TERMINAL_NOT_CURRENT_OWNER", "terminal transition targets a hand without current object authority", {
                    "transition_sequence": sequence,
                    "object_id": object_id,
                    "current_owner": current.get(object_id),
                    "terminal_owner": terminal_owner,
                    "triggering_event_sequence": transition["triggering_event_sequence"],
                })
            close_episode(object_id, transition)
            current.pop(object_id, None)
            pending.pop(object_id, None)
            stats["grasp_terminal"] += 1

    for object_id, episode in list(open_episode.items()):
        intervals.append(dict(episode))
    interval_rows = sorted(intervals, key=lambda item: (
        item["object_id"], item["start_time_s"], item["start_transition_sequence"]))
    episode_rows = {object_id: list(rows) for object_id, rows in sorted(episodes.items())}
    stats["open_handover_pending"] = len(pending)
    return episode_rows, interval_rows, dict(sorted(stats.items()))


def _validate_transfer_commands(transitions: Sequence[Dict], commands: Sequence[Dict]) -> List[Dict]:
    command_index = {
        (row["object_id"], row["source_epoch"], row["transition_sequence"]): row
        for row in commands
    }
    pending: Dict[str, Dict] = {}
    checks = []
    for transition in sorted(transitions, key=lambda item: (
            item["decision_time_s"], item["transition_sequence"])):
        kind = transition["grasp_transition"]
        object_id = transition["object_id"]
        if kind == "HandoverPending":
            pending[object_id] = transition
            continue
        if kind == "HandoverAborted":
            pending.pop(object_id, None)
            continue
        if kind != "HandoverCompleted":
            continue
        command = command_index.get((object_id, transition["source_epoch"],
                                     transition["transition_sequence"]))
        prior = pending.pop(object_id, None)
        if prior is None:
            raise TraceRefusal("TRANSFER_WITHOUT_PENDING", "executor transfer has no matching pending handover", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": transition["triggering_event_sequence"],
            })
        if command is None:
            raise TraceRefusal("TRANSFER_COMMAND_MISSING", "completed handover has no executor command", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": transition["triggering_event_sequence"],
            })
        expected_receiver = prior["receiver_hand"]
        if command["command_type"] != "Transfer" or not command["accepted"] \
                or command["hand"] != expected_receiver \
                or command["previous_owner_hand"] != prior["owner_hand"] \
                or transition["owner_hand"] != expected_receiver:
            raise TraceRefusal("TRANSFER_COMMAND_IDENTITY_MISMATCH", "executor Transfer does not match the completed owner transition", {
                "transition_sequence": transition["transition_sequence"],
                "triggering_event_sequence": transition["triggering_event_sequence"],
                "expected_previous_owner": prior["owner_hand"],
                "expected_receiver": expected_receiver,
                "command": command,
            })
        checks.append({
            "transition_sequence": transition["transition_sequence"],
            "triggering_event_sequence": transition["triggering_event_sequence"],
            "command_type": command["command_type"],
            "previous_owner_hand": command["previous_owner_hand"],
            "new_owner_hand": command["hand"],
            "accepted": command["accepted"],
            "matches_transition": True,
        })
    transfer_commands = [row for row in commands if row["command_type"] == "Transfer"]
    if len(transfer_commands) != len(checks):
        raise TraceRefusal("ORPHAN_TRANSFER_COMMAND", "executor Transfer count differs from completed handovers", {
            "transfer_commands": len(transfer_commands),
            "completed_handover_checks": len(checks),
        })
    return checks


def _expected_episode_rows(scenario: str) -> Dict[str, List[Dict]]:
    return {
        object_id: [
            {"hand": hand, "source_epoch": epoch}
            for hand, epoch in episodes
        ]
        for object_id, episodes in EXPECTED_OWNER_EPISODES[scenario].items()
    }


def _episode_projection(episodes: Mapping[str, Sequence[Dict]]) -> Dict[str, List[Dict]]:
    return {
        object_id: [{"hand": item["hand"], "source_epoch": item["source_epoch"]}
                    for item in rows]
        for object_id, rows in sorted(episodes.items())
    }


def _handover_timings(transitions: Sequence[Dict]) -> List[Dict]:
    pending: Dict[str, Dict] = {}
    result = []
    for transition in sorted(transitions, key=lambda item: (
            item["decision_time_s"], item["transition_sequence"])):
        kind = transition["grasp_transition"]
        object_id = transition["object_id"]
        if kind == "HandoverPending":
            pending[object_id] = transition
        elif kind == "HandoverCompleted" and object_id in pending:
            before = pending.pop(object_id)
            result.append({
                "object_id": object_id,
                "from_hand": before["owner_hand"],
                "to_hand": transition["receiver_hand"] or transition["owner_hand"],
                "pending_transition_sequence": before["transition_sequence"],
                "completed_transition_sequence": transition["transition_sequence"],
                "pending_event_sequence": before["triggering_event_sequence"],
                "completion_event_sequence": transition["triggering_event_sequence"],
                "duration_s": round(transition["decision_time_s"] - before["decision_time_s"], 9),
                "time_basis": "decision_time_s",
            })
        elif kind == "HandoverAborted":
            pending.pop(object_id, None)
    return result


def _recovery_timings(transitions: Sequence[Dict], target_phases: Sequence[str]) -> List[Dict]:
    result = []
    for index, transition in enumerate(transitions):
        if transition["grasp_transition"] != "GraspCancelled" or transition["phase"] not in target_phases:
            continue
        candidates = [candidate for candidate in transitions[index + 1:]
                      if candidate["grasp_transition"] == "GraspAcquired"
                      and candidate["object_id"] == transition["object_id"]
                      and candidate["decision_time_s"] >= transition["decision_time_s"]]
        if candidates:
            acquired = min(candidates, key=lambda item: (item["decision_time_s"], item["transition_sequence"]))
            result.append({
                "object_id": transition["object_id"],
                "cancel_transition_sequence": transition["transition_sequence"],
                "cancel_event_sequence": transition["triggering_event_sequence"],
                "cancel_source_epoch": transition["source_epoch"],
                "reacquire_transition_sequence": acquired["transition_sequence"],
                "reacquire_event_sequence": acquired["triggering_event_sequence"],
                "reacquire_source_epoch": acquired["source_epoch"],
                "epoch_advanced": acquired["source_epoch"] > transition["source_epoch"],
                "recovery_duration_s": round(acquired["decision_time_s"] - transition["decision_time_s"], 9),
                "time_basis": "decision_time_s",
            })
    return result


def _oracle_summary(events: Sequence[co.ContactEvent],
                    expected: Mapping[str, Sequence[Dict]]) -> Dict:
    oracle = bo.BimanualOracle()
    result = oracle.arbitrate(events)
    metrics = oracle.score(result, events)
    authorities = sorted(result.authorities, key=lambda item: (
        item.object_id, item.since_s, item.hand, item.channel))
    sequence_by_object: Dict[str, List[str]] = collections.defaultdict(list)
    authority_rows = []
    for record in authorities:
        obj = str(record.object_id)
        sequence_by_object[obj].append(str(record.hand).lower())
        authority_rows.append({
            "object_id": obj,
            "hand": str(record.hand).lower(),
            "channel": record.channel,
            "finger": record.finger,
            "since_s": record.since_s,
            "until_s": record.until_s,
            "ended_by": record.ended_by,
        })
    expected_hands = {
        object_id: [item["hand"] for item in episodes]
        for object_id, episodes in expected.items()
    }
    actual_hands = {key: list(value) for key, value in sorted(sequence_by_object.items())}
    if set(actual_hands) != set(expected_hands):
        matches = False
    else:
        matches = all(actual_hands[key] == expected_hands[key] for key in expected_hands)
    reasons = collections.Counter(action.reason for action in result.actions if not action.admitted)
    refused = [action for action in result.actions if not action.admitted]
    first_refusals = [{
        "event_sequence": action.sequence,
        "object_id": action.object_id,
        "hand": action.hand,
        "finger": action.finger,
        "kind": action.kind,
        "reason": action.reason,
        "timestamp_s": action.timestamp_s,
    } for action in refused[:20]]
    return {
        "score": metrics,
        "authority_records": authority_rows,
        "authority_hand_sequences_by_object": actual_hands,
        "expected_hand_sequences_by_object": expected_hands,
        "owner_sequence_matches_r19": matches,
        "refusal_counts": dict(sorted(reasons.items())),
        "first_refused_actions": first_refusals,
        "deterministic_action_digest": result.digest(),
    }


def _validate_result_label(scenario: str, label: str) -> None:
    expected_label = EXPECTED_RESULT_LABELS[scenario]
    if label != expected_label:
        raise TraceRefusal("RESULTS_OWNER_EXPECTATION_CHANGED", "pinned Results.md owner label differs from frozen case expectation", {
            "scenario": scenario, "expected": expected_label, "actual": label,
        })


def analyze_scenario(scenario: str, rows: Sequence[Dict], executor_rows: Sequence[Dict],
                     result_label: str, source_hashes: Optional[Mapping[str, str]] = None,
                     include_private: bool = False) -> Dict:
    if scenario not in SCENARIOS:
        raise TraceRefusal("UNKNOWN_SCENARIO", "scenario is outside the task's pinned allowlist", scenario)
    _validate_result_label(scenario, result_label)
    events, event_rows, row_stats, transitions = _parse_contact_records(rows, scenario)
    trigger_events, trigger_joins = _validate_trigger_joins(event_rows, transitions)
    commands, executor_stats = _parse_executor(executor_rows, scenario, transitions)
    transfer_command_checks = _validate_transfer_commands(transitions, commands)
    snapshots, contact_diagnostics = _active_snapshots(event_rows)
    stability_checks = _validate_grasp_stability(transitions, trigger_events, snapshots)
    owner_episodes, owner_intervals, owner_stats = _derive_owner_episodes(transitions)
    expected = _expected_episode_rows(scenario)
    actual_projection = _episode_projection(owner_episodes)
    expected_match = actual_projection == expected
    if not expected_match:
        raise TraceRefusal("EXPECTED_OWNER_SEQUENCE_MISMATCH", "transition-derived ownership differs from the frozen expected sequence", {
            "scenario": scenario, "expected": expected, "actual": actual_projection,
        })
    oracle = _oracle_summary(events, expected)
    transition_counts = collections.Counter(item["grasp_transition"] for item in transitions)
    phases = collections.Counter(item["phase"] for item in transitions if item["phase"])
    contact_event_phases = collections.Counter(item["phase"] for item in event_rows if item["phase"])
    executor_transfer_commands = [row for row in commands if row["command_type"] == "Transfer"]
    accepted_transfers = [row for row in executor_transfer_commands if row["accepted"]]
    owner_hand_overlaps = 0  # _derive_owner_episodes refuses on the first overlap.
    if scenario in ("LeftToRightHandover", "RightToLeftHandover"):
        completed = transition_counts["HandoverCompleted"]
        if len(accepted_transfers) != completed:
            raise TraceRefusal("TRANSFER_COMMAND_COUNT_MISMATCH", "each completed handover must have one accepted executor Transfer", {
                "scenario": scenario, "completed": completed,
                "accepted_transfer_commands": len(accepted_transfers),
            })
    result = {
        "scenario_id": scenario,
        "source_type": "REPLAY",
        "measurement_level": "UNITY_SIMULATION_TRACE_REPLAY",
        "expected_owner_label_from_results_md": result_label,
        "expected_owner_episodes": expected,
        "observed_owner_episodes": actual_projection,
        "owner_sequence_matches": expected_match,
        "owner_intervals": owner_intervals,
        "owner_transition_counts": owner_stats,
        "same_object_owner_overlap_violations": owner_hand_overlaps,
        "handover_counts": {
            "attempts_started": transition_counts["HandoverPending"],
            "completed": transition_counts["HandoverCompleted"],
            "aborted": transition_counts["HandoverAborted"],
            "pending_unresolved": owner_stats.get("open_handover_pending", 0),
        },
        "handover_durations": _handover_timings(transitions),
        "tracking_loss_recovery": _recovery_timings(transitions, ("tracking_loss",)),
        "fresh_epoch_recovery": _recovery_timings(transitions, ("epoch_regression_attempt",)),
        "receiver_grasp_stability_at_transitions": stability_checks,
        "contact_state_diagnostics": contact_diagnostics,
        "source_row_counts": row_stats,
        "transition_counts": dict(sorted(transition_counts.items())),
        "transition_phase_counts": dict(sorted(phases.items())),
        "contact_event_phase_counts": dict(sorted(contact_event_phases.items())),
        "transition_trigger_joins": trigger_joins,
        "executor": executor_stats,
        "executor_commands": commands,
        "executor_transfer_checks": transfer_command_checks,
        "accepted_transfer_command_count": len(accepted_transfers),
        "bimanual_oracle_contact_only_replay": oracle,
        "source_hashes_sha256": dict(sorted((source_hashes or {}).items())),
        "time_alignment": {
            "oracle_timestamp_field": "decision_time_s",
            "source_timestamp_field": "source_timestamp_s",
            "source_timestamp_is_replaced": False,
            "all_contact_event_timestamps_use_same_clock": True,
            "null_source_timestamps_preserved": sum(row["source_timestamp_s"] is None for row in event_rows),
            "units": "seconds",
        },
        "physics_force_inference": False,
    }
    if include_private:
        result.update({
            "_events": events,
            "_event_rows": event_rows,
            "_transitions": transitions,
            "_snapshots": snapshots,
        })
    return result


def _expect_refusal(label: str, expected_code: str, operation) -> Dict:
    try:
        operation()
    except TraceRefusal as exc:
        if exc.code != expected_code:
            return {"mutation_id": label, "detected": False,
                    "expected_refusal": expected_code, "actual_refusal": exc.as_dict()}
        detail = exc.detail if isinstance(exc.detail, Mapping) else {}
        return {"mutation_id": label, "detected": True,
                "refusal_code": exc.code,
                "first_failing_transition_sequence": detail.get("transition_sequence"),
                "first_failing_event_sequence": detail.get(
                    "triggering_event_sequence", detail.get("event_sequence")),
                "first_failing_sample_id": detail.get("sample_id")}
    return {"mutation_id": label, "detected": False,
            "expected_refusal": expected_code, "actual_refusal": None}


def _synthetic_late_cancel_check() -> Dict:
    def event(kind, hand, finger, t, sequence):
        return co.ContactEvent(kind, hand, finger, "synthetic-object", t, sequence,
                               None, None, co.TRUTH_INFERRED, None)
    events = [
        event(co.EVENT_DOWN, "left", "Thumb", 0.0, 1),
        event(co.EVENT_DOWN, "right", "Index", 0.1, 2),  # busy object; refused
        event(co.EVENT_UP, "left", "Thumb", 0.2, 3),
        event(co.EVENT_DOWN, "right", "Index", 0.3, 4),  # fresh acquisition
        event(co.EVENT_CANCEL, "left", "Thumb", 0.4, 5),  # stale old-owner terminal
        event(co.EVENT_HELD, "right", "Index", 0.5, 6),
    ]
    oracle = bo.BimanualOracle()
    result = oracle.arbitrate(events)
    old_cancel = next(action for action in result.actions if action.sequence == 5)
    right_held = next(action for action in result.actions if action.sequence == 6)
    active_right = [record for record in result.authorities
                    if record.object_id == "synthetic-object" and record.hand == "right"
                    and record.until_s is None]
    detected = old_cancel.reason == bo.R_NOT_AUTHORITY and not old_cancel.admitted \
        and right_held.admitted and right_held.authority and len(active_right) == 1
    return {
        "mutation_id": "late_old_owner_cancel_after_fresh_receiver_acquire",
        "provenance": "SYNTHETIC_MUTATION",
        "detected": detected,
        "first_failing_event_sequence": old_cancel.sequence,
        "expected_refusal": bo.R_NOT_AUTHORITY,
        "right_held_remains_authoritative": right_held.authority,
        "action_digest": result.digest(),
    }


def _mutation_checks(scenario_rows: Mapping[str, Dict]) -> List[Dict]:
    primary = scenario_rows["LeftToRightHandover"]
    transitions = primary["_transitions"]
    event_rows = primary["_event_rows"]
    snaps = primary["_snapshots"]
    checks = []

    duplicated = [dict(row) for row in transitions]
    duplicate_row = dict(duplicated[-1])
    duplicate_row["sample_id"] = "SYNTHETIC-DUPLICATE-TRANSITION"
    duplicate_row["transition_sequence"] = duplicated[0]["transition_sequence"]
    duplicated.append(duplicate_row)
    checks.append(_expect_refusal("duplicate_transition_sequence", "DUPLICATE_TRANSITION_SEQUENCE",
                                  lambda: _validate_transition_sequence(duplicated)))

    duplicate_events = [dict(row) for row in event_rows]
    duplicate_event = dict(duplicate_events[0])
    duplicate_event["sample_id"] = "SYNTHETIC-DUPLICATE-EVENT"
    duplicate_events.append(duplicate_event)
    checks.append(_expect_refusal("duplicate_contact_event_sequence", "DUPLICATE_EVENT_SEQUENCE",
                                  lambda: _validate_event_sequence_ids(duplicate_events)))

    rewound = [dict(row) for row in transitions]
    rewound[0]["transition_sequence"], rewound[1]["transition_sequence"] = \
        rewound[1]["transition_sequence"], rewound[0]["transition_sequence"]
    checks.append(_expect_refusal("rewound_transition_sequence", "TRANSITION_SEQUENCE_REWOUND",
                                  lambda: _validate_transition_sequence(rewound)))

    broken_trigger = [dict(row) for row in transitions]
    broken_trigger[0]["triggering_event_sequence"] = 999999
    checks.append(_expect_refusal("missing_trigger_event_identity", "TRIGGER_EVENT_MISSING",
                                  lambda: _validate_trigger_joins(event_rows, broken_trigger)))

    completed = next(row for row in transitions if row["grasp_transition"] == "HandoverCompleted")
    mutated_snapshots = dict(snaps)
    # Power requires Thumb plus at least three additional fingers in the pinned
    # coordinator defaults. Keep Pinch-valid Thumb+Index to isolate premature
    # completion, rather than deleting the pending transition itself.
    receiver = completed["receiver_hand"] or completed["owner_hand"]
    mutated_snapshots[(completed["object_id"], completed["triggering_event_sequence"], receiver)] = ["Thumb", "Index"]
    trigger_index, _ = _validate_trigger_joins(event_rows, transitions)
    checks.append(_expect_refusal("handover_completed_before_receiver_power_grasp",
                                  "GRASP_CONTACTS_INSUFFICIENT",
                                  lambda: _validate_grasp_stability(transitions, trigger_index, mutated_snapshots)))

    owner_mutation = [dict(row) for row in transitions if row["grasp_transition"] == "GraspAcquired"]
    first_acquire = owner_mutation[0]
    overlap = dict(first_acquire)
    overlap.update({
        "sample_id": "SYNTHETIC-OWNER-OVERLAP",
        "transition_sequence": 999999,
        "owner_hand": "right" if first_acquire["owner_hand"] != "right" else "left",
        "source_epoch": first_acquire["source_epoch"] + 1,
        "decision_time_s": first_acquire["decision_time_s"] + 0.01,
    })
    # Insert the second acquire immediately after the real acquire, before any
    # release/transfer, so it is an explicit same-object owner-overlap mutation.
    overlap_transitions = [first_acquire, overlap]
    checks.append(_expect_refusal("simultaneous_same_object_owner_acquire", "OWNER_OVERLAP",
                                  lambda: _derive_owner_episodes(overlap_transitions)))
    checks.append(_synthetic_late_cancel_check())

    source_events = primary["_events"]
    oracle = bo.BimanualOracle()
    original_digest = oracle.arbitrate(source_events).digest()
    reordered_digest = oracle.arbitrate(list(reversed(source_events))).digest()
    checks.append({
        "mutation_id": "reverse_input_arrival_order",
        "provenance": "PINNED_SOURCE_ORDER_MUTATION",
        "detected": original_digest == reordered_digest,
        "result": "DETERMINISTIC" if original_digest == reordered_digest else "ORDER_DEPENDENT",
        "event_identity_witness": min((event.sequence for event in source_events if event.is_edge), default=None),
        "original_action_digest": original_digest,
        "reordered_action_digest": reordered_digest,
    })
    return checks


def _scenario_input(repo: Path, revision: str, scenario: str,
                    sums: Mapping[str, str], results_text: str) -> Dict:
    contact_rel = "traces/{}.contacts.ndjson".format(scenario)
    executor_rel = "traces/{}.executor.ndjson".format(scenario)
    contact_raw, contact_sha = _checked_blob(repo, revision, contact_rel, sums)
    executor_raw, executor_sha = _checked_blob(repo, revision, executor_rel, sums)
    rows = _json_lines(contact_raw, contact_rel)
    executor_rows = _json_lines(executor_raw, executor_rel)
    source_hashes = {contact_rel: contact_sha, executor_rel: executor_sha}
    result = analyze_scenario(scenario, rows, executor_rows,
                              _owner_label(results_text, scenario),
                              source_hashes, include_private=True)
    # Keep mutation fixtures private to the exported result; they are used only
    # for deterministic negative checks and are never confused with source rows.
    return result


def build_result(unity_repo: Path, revision: str = PINNED_REVISION) -> Dict:
    repo = Path(unity_repo)
    resolved = verify_revision(repo, revision)
    manifest_raw = _git_blob(repo, resolved, "SHA256SUMS.txt")
    sums = _parse_sums(manifest_raw)
    results_raw, results_sha = _checked_blob(repo, resolved, "Results.md", sums)
    results_text = results_raw.decode("utf-8-sig")
    coordinator_path = "Assets/VirtualHand/Scripts/Runtime/Interaction/Grasp/BimanualGraspCoordinator.cs"
    coordinator_sha = _sha256(_git_blob(repo, resolved, coordinator_path))
    oracle_module_sha = _sha256(Path(bo.__file__).read_bytes())
    contact_module_sha = _sha256(Path(co.__file__).read_bytes())

    scenario_inputs = {}
    scenario_results = []
    for scenario in SCENARIOS:
        current = _scenario_input(repo, resolved, scenario, sums, results_text)
        scenario_inputs[scenario] = current
        public = {key: value for key, value in current.items() if not key.startswith("_")}
        scenario_results.append(public)

    mutations = _mutation_checks(scenario_inputs)
    required_mutations = {
        "duplicate_transition_sequence",
        "duplicate_contact_event_sequence",
        "rewound_transition_sequence",
        "missing_trigger_event_identity",
        "handover_completed_before_receiver_power_grasp",
        "simultaneous_same_object_owner_acquire",
        "late_old_owner_cancel_after_fresh_receiver_acquire",
        "reverse_input_arrival_order",
    }
    missing = required_mutations - {row["mutation_id"] for row in mutations}
    failed = [row for row in mutations if not row.get("detected")]
    if missing or failed:
        raise TraceRefusal("MUTATION_GATES_FAILED", "one or more seeded mutation checks were not detected", {
            "missing": sorted(missing), "failed": failed,
        })

    all_transitions = [row for item in scenario_inputs.values() for row in item["_transitions"]]
    transition_counts = collections.Counter(row["grasp_transition"] for row in all_transitions)
    handover_attempts = transition_counts["HandoverPending"]
    completed = transition_counts["HandoverCompleted"]
    aborted = transition_counts["HandoverAborted"]
    accepted_transfers = sum(item["accepted_transfer_command_count"] for item in scenario_results)
    oracle_matches = sum(bool(item["bimanual_oracle_contact_only_replay"]["owner_sequence_matches_r19"])
                         for item in scenario_results)

    return {
        "schema_version": "neuralife.ds-h11-110.r19-handover/1.0.0",
        "task_id": TASK_ID,
        "source_repository": "ZZX0109/UnityGame-for-BCI",
        "source_revision": resolved,
        "source_evidence": {
            "results_md_sha256": results_sha,
            "checksum_manifest_path": "evidence/R19/SHA256SUMS.txt",
            "checksum_manifest_sha256": _sha256(manifest_raw),
            "grasp_policy_source": {
                "path": coordinator_path,
                "revision": resolved,
                "sha256": coordinator_sha,
                "defaults": GRASP_POLICIES,
            },
            "accepted_reference_code": {
                "bimanual_oracle_path": "research/virtual_hand/bimanual_oracle.py",
                "bimanual_oracle_sha256": oracle_module_sha,
                "contact_oracle_path": "research/virtual_hand/contact_oracle.py",
                "contact_oracle_sha256": contact_module_sha,
            },
        },
        "measurement_level": "UNITY_SIMULATION_TRACE_REPLAY",
        "provenance": {
            "source_type": "REPLAY",
            "physics_source": "UNITY_SIMULATION",
            "contact_truth_source": "InferredContact",
            "device_measurement": False,
            "human_or_clinical_data": False,
            "force_or_torque_inference": False,
        },
        "timestamp_policy": {
            "oracle_time_field": "decision_time_s",
            "raw_source_timestamp_preserved": True,
            "mixed_timestamp_clocks": False,
            "unit": "s",
        },
        "summary": {
            "scenarios_processed": len(scenario_results),
            "owner_sequence_matches_frozen_expectation": sum(bool(row["owner_sequence_matches"]) for row in scenario_results),
            "same_object_owner_overlap_violations": sum(row["same_object_owner_overlap_violations"] for row in scenario_results),
            "handover_attempts_started": handover_attempts,
            "handover_completed": completed,
            "handover_aborted": aborted,
            "handover_attempt_denominator": "count of HandoverPending transitions in the pinned R19 transition stream",
            "accepted_transfer_commands": accepted_transfers,
            "transition_contact_join_count": sum(len(row["transition_trigger_joins"]) for row in scenario_results),
            "existing_contact_only_oracle_owner_sequence_matches": oracle_matches,
            "existing_oracle_diverges_on_explicit_transfer": any(
                row["owner_sequence_matches"] and not row["bimanual_oracle_contact_only_replay"]["owner_sequence_matches_r19"]
                for row in scenario_results if row["handover_counts"]["completed"] > 0),
            "negative_mutations_detected": sum(bool(row.get("detected")) for row in mutations),
            "negative_mutations_total": len(mutations),
        },
        "scenarios": scenario_results,
        "mutation_checks": mutations,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unity-repo", type=Path, required=True,
                        help="local Unity repository containing the pinned immutable Git commit")
    parser.add_argument("--revision", default=PINNED_REVISION,
                        help="must exactly equal the R19 task-pinned commit")
    parser.add_argument("--out", type=Path, required=True,
                        help="deterministic JSON result path")
    args = parser.parse_args(argv)
    try:
        result = build_result(args.unity_repo, args.revision)
        # Export only public evidence; private in-memory mutation inputs never
        # enter the result JSON.
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(canonical_json(result) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": "OK",
            "task_id": TASK_ID,
            "revision": result["source_revision"],
            "scenarios": result["summary"]["scenarios_processed"],
            "owner_sequence_matches": result["summary"]["owner_sequence_matches_frozen_expectation"],
            "mutations_detected": result["summary"]["negative_mutations_detected"],
            "mutations_total": result["summary"]["negative_mutations_total"],
            "out": str(args.out),
        }, ensure_ascii=False, sort_keys=True))
        return 0
    except TraceRefusal as exc:
        print(json.dumps({"status": "REFUSED", "task_id": TASK_ID,
                          "refusal": exc.as_dict()}, ensure_ascii=False,
                         sort_keys=True), file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "ERROR", "task_id": TASK_ID,
                          "error": str(exc)}, ensure_ascii=False,
                         sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
