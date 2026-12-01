"""Validate and canonicalize Neuralife public bimanual joint frames.

The module is deliberately dependency-free.  The JSON Schema is useful to
consumers with a Draft 2020-12 implementation, while this validator enforces
the cross-field rules that JSON Schema cannot express portably.
"""

from __future__ import annotations

import argparse
import copy
import hmac
import hashlib
import json
import math
import os
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence


SCHEMA_VERSION = "neuralife.virtual-hand.joint-frame/1.0.0"
LAYOUT_ID = "unity.xr.hands"
LAYOUT_VERSION = "1.4.3"
REAL_JOINT_COUNT = 26
LEGACY_SLOT_COUNT = 27
INVALID_JOINT_ID = 0
BEGIN_MARKER_ID = 1
END_MARKER_ID = 27
MAX_SAFE_INTEGER = (1 << 53) - 1

JOINT_NAMES: Sequence[str] = (
    "Invalid",
    "Wrist",
    "Palm",
    "ThumbMetacarpal",
    "ThumbProximal",
    "ThumbDistal",
    "ThumbTip",
    "IndexMetacarpal",
    "IndexProximal",
    "IndexIntermediate",
    "IndexDistal",
    "IndexTip",
    "MiddleMetacarpal",
    "MiddleProximal",
    "MiddleIntermediate",
    "MiddleDistal",
    "MiddleTip",
    "RingMetacarpal",
    "RingProximal",
    "RingIntermediate",
    "RingDistal",
    "RingTip",
    "LittleMetacarpal",
    "LittleProximal",
    "LittleIntermediate",
    "LittleDistal",
    "LittleTip",
)

PARENT_BY_ID: Mapping[int, Optional[int]] = {
    1: None,
    2: 1,
    3: 2,
    4: 3,
    5: 4,
    6: 5,
    7: 2,
    8: 7,
    9: 8,
    10: 9,
    11: 10,
    12: 2,
    13: 12,
    14: 13,
    15: 14,
    16: 15,
    17: 2,
    18: 17,
    19: 18,
    20: 19,
    21: 20,
    22: 2,
    23: 22,
    24: 23,
    25: 24,
    26: 25,
}

POSE_PROVENANCE = frozenset(
    {
        "RAW_SENSOR",
        "DEVICE_ESTIMATE",
        "FILTERED",
        "MODEL_PREDICTION",
        "MIRRORED",
        "PRESET",
        "KINEMATIC_INFERENCE",
    }
)
OBSERVED_PROVENANCE = frozenset({"RAW_SENSOR", "DEVICE_ESTIMATE", "FILTERED"})
ALL_PROVENANCE = POSE_PROVENANCE | {
    "ASSISTANCE_COMMAND",
    "FINAL_OUTPUT",
    "NO_POSE",
}
CHANNEL_NAMES = ("measurement", "active_user", "assistance", "final")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    path: str
    message: str

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message}


class JointFrameValidator:
    """Strict semantic validator for one public joint-frame document."""

    ROOT_KEYS = {
        "schema_version",
        "session_id",
        "frame_id",
        "sequence",
        "timestamp_s",
        "clock_domain",
        "canonical_origin_id",
        "layout",
        "coordinate_frame",
        "hands",
    }
    LAYOUT_KEYS = {
        "id",
        "version",
        "real_joint_count",
        "legacy_slot_count",
        "payload_joint_count",
        "invalid_id",
        "begin_marker_id",
        "end_marker_id",
        "wrist_id",
        "palm_id",
        "index_rule",
    }
    COORDINATE_KEYS = {
        "id",
        "handedness",
        "x_axis",
        "y_axis",
        "z_axis",
        "length_unit",
        "orientation",
        "pose_space",
    }
    HAND_KEYS = {
        "handedness",
        "active_contribution",
        "assistance_authority",
        "channels",
    }
    CHANNEL_KEYS = {
        "timestamp_s",
        "source_timestamp_s",
        "source_id",
        "source_origin_id",
        "source_clock_domain",
        "source_to_canonical",
        "joints",
    }
    JOINT_KEYS = {
        "id",
        "name",
        "parent_id",
        "position_m",
        "orientation_xyzw",
        "has_pose",
        "valid",
        "measured",
        "confidence",
        "provenance",
    }

    def __init__(self, quaternion_tolerance: float = 1e-3):
        if not _is_finite_number(quaternion_tolerance) or quaternion_tolerance <= 0:
            raise ValueError("quaternion_tolerance must be a finite positive number")
        self.quaternion_tolerance = float(quaternion_tolerance)
        self.issues: List[ValidationIssue] = []

    def validate(
        self,
        frame: Any,
        previous_frame: Optional[Mapping[str, Any]] = None,
    ) -> List[ValidationIssue]:
        self.issues = []
        root = self._object(frame, "$", "root.type")
        if root is None:
            return list(self.issues)

        self._keys(root, self.ROOT_KEYS, "$", "root")
        self._constant(root.get("schema_version"), SCHEMA_VERSION,
                       "$.schema_version", "schema.version")
        self._identifier(root.get("session_id"), "$.session_id", "session.id")
        self._identifier(root.get("frame_id"), "$.frame_id", "frame.id")
        self._nonnegative_integer(root.get("sequence"), "$.sequence", "sequence.type")
        self._nonnegative_number(root.get("timestamp_s"), "$.timestamp_s",
                                 "timestamp.value")
        self._identifier(root.get("clock_domain"), "$.clock_domain",
                         "clock_domain.id")
        self._identifier(root.get("canonical_origin_id"),
                         "$.canonical_origin_id", "canonical_origin.id")

        self._validate_layout(root.get("layout"))
        self._validate_coordinate_frame(root.get("coordinate_frame"))
        self._validate_hands(root.get("hands"), root.get("timestamp_s"))
        if previous_frame is not None:
            previous_validator = JointFrameValidator(self.quaternion_tolerance)
            previous_issues = previous_validator.validate(previous_frame)
            if previous_issues:
                for issue in previous_issues:
                    previous_path = "$previous" + issue.path[1:]
                    self._add("previous." + issue.code, previous_path,
                              issue.message)
            else:
                self._validate_monotonic(root, previous_frame)
        return list(self.issues)

    def _add(self, code: str, path: str, message: str) -> None:
        self.issues.append(ValidationIssue(code, path, message))

    def _object(self, value: Any, path: str, code: str) -> Optional[Mapping[str, Any]]:
        if not isinstance(value, dict):
            self._add(code, path, "must be an object")
            return None
        return value

    def _keys(self, value: Mapping[str, Any], expected: Iterable[str],
              path: str, prefix: str) -> None:
        expected_set = set(expected)
        string_keys = {key for key in value if isinstance(key, str)}
        for key in value:
            if not isinstance(key, str):
                self._add(prefix + ".key_type", path + "[" + repr(key) + "]",
                          "object keys must be strings")
        missing = sorted(expected_set - string_keys)
        extra = sorted(string_keys - expected_set)
        for key in missing:
            self._add(prefix + ".missing", path + "." + key,
                      "required field is missing")
        for key in extra:
            self._add(prefix + ".unknown", path + "." + key,
                      "unknown field is forbidden")

    def _constant(self, value: Any, expected: Any, path: str, code: str) -> None:
        same_type = type(value) is type(expected)
        if isinstance(expected, int) and not isinstance(expected, bool):
            same_type = _is_integer(value)
        if value != expected or not same_type:
            self._add(code, path, "must equal {!r}".format(expected))

    def _identifier(self, value: Any, path: str, code: str) -> None:
        if not isinstance(value, str) or not SESSION_ID_RE.fullmatch(value):
            self._add(code, path,
                      "must contain 1-128 ASCII letters, digits, dot, underscore or hyphen")

    def _nonnegative_integer(self, value: Any, path: str, code: str) -> None:
        if (not _is_integer(value) or value < 0
                or value > MAX_SAFE_INTEGER):
            self._add(code, path,
                      "must be an integer in 0..{}".format(MAX_SAFE_INTEGER))

    def _nonnegative_number(self, value: Any, path: str, code: str) -> None:
        if not _is_finite_number(value) or value < 0:
            self._add(code, path, "must be a finite non-negative number")

    def _unit_interval(self, value: Any, path: str, code: str) -> None:
        if not _is_finite_number(value) or not 0.0 <= float(value) <= 1.0:
            self._add(code, path, "must be a finite number in [0, 1]")

    def _validate_layout(self, value: Any) -> None:
        path = "$.layout"
        layout = self._object(value, path, "layout.type")
        if layout is None:
            return
        self._keys(layout, self.LAYOUT_KEYS, path, "layout")
        constants = {
            "id": LAYOUT_ID,
            "version": LAYOUT_VERSION,
            "real_joint_count": REAL_JOINT_COUNT,
            "legacy_slot_count": LEGACY_SLOT_COUNT,
            "payload_joint_count": REAL_JOINT_COUNT,
            "invalid_id": INVALID_JOINT_ID,
            "begin_marker_id": BEGIN_MARKER_ID,
            "end_marker_id": END_MARKER_ID,
            "wrist_id": BEGIN_MARKER_ID,
            "palm_id": 2,
            "index_rule": "array_index=joint_id-1",
        }
        for key, expected in constants.items():
            self._constant(layout.get(key), expected, path + "." + key,
                           "layout." + key)

    def _validate_coordinate_frame(self, value: Any) -> None:
        path = "$.coordinate_frame"
        coordinate = self._object(value, path, "coordinate.type")
        if coordinate is None:
            return
        self._keys(coordinate, self.COORDINATE_KEYS, path, "coordinate")
        constants = {
            "id": "tracking-origin-local",
            "handedness": "right",
            "x_axis": "right",
            "y_axis": "up",
            "z_axis": "backward",
            "length_unit": "m",
            "orientation": "quaternion_xyzw",
            "pose_space": "canonical-origin-absolute",
        }
        for key, expected in constants.items():
            self._constant(coordinate.get(key), expected, path + "." + key,
                           "coordinate." + key)

    def _validate_hands(self, value: Any, frame_timestamp: Any) -> None:
        path = "$.hands"
        hands = self._object(value, path, "hands.type")
        if hands is None:
            return
        self._keys(hands, {"left", "right"}, path, "hands")
        seen_joint_arrays: Dict[int, str] = {}
        for handedness in ("left", "right"):
            if handedness in hands:
                self._validate_hand(hands[handedness], handedness, frame_timestamp,
                                    seen_joint_arrays)

    def _validate_hand(self, value: Any, handedness: str, frame_timestamp: Any,
                       seen_joint_arrays: Dict[int, str]) -> None:
        path = "$.hands." + handedness
        hand = self._object(value, path, "hand.type")
        if hand is None:
            return
        self._keys(hand, self.HAND_KEYS, path, "hand")
        self._constant(hand.get("handedness"), handedness, path + ".handedness",
                       "hand.handedness")
        self._unit_interval(hand.get("active_contribution"),
                            path + ".active_contribution",
                            "active_contribution.range")
        self._unit_interval(hand.get("assistance_authority"),
                            path + ".assistance_authority",
                            "assistance_authority.range")
        channels_path = path + ".channels"
        channels = self._object(hand.get("channels"), channels_path, "channels.type")
        if channels is None:
            return
        self._keys(channels, CHANNEL_NAMES, channels_path, "channels")
        for channel_name in CHANNEL_NAMES:
            if channel_name in channels:
                self._validate_channel(channels[channel_name], channel_name,
                                       channels_path + "." + channel_name,
                                       frame_timestamp, seen_joint_arrays)

    def _validate_channel(self, value: Any, channel_name: str, path: str,
                          frame_timestamp: Any,
                          seen_joint_arrays: Dict[int, str]) -> None:
        channel = self._object(value, path, "channel.type")
        if channel is None:
            return
        self._keys(channel, self.CHANNEL_KEYS, path, "channel")
        timestamp = channel.get("timestamp_s")
        self._nonnegative_number(timestamp, path + ".timestamp_s",
                                 "channel.timestamp")
        if _is_finite_number(timestamp) and _is_finite_number(frame_timestamp):
            if float(timestamp) > float(frame_timestamp):
                self._add("channel.timestamp_after_frame", path + ".timestamp_s",
                          "canonical channel timestamp cannot be later than frame timestamp")
        source_timestamp = channel.get("source_timestamp_s")
        self._nonnegative_number(source_timestamp,
                                 path + ".source_timestamp_s",
                                 "channel.source_timestamp")
        self._identifier(channel.get("source_id"), path + ".source_id",
                         "channel.source_id")
        self._identifier(channel.get("source_origin_id"),
                         path + ".source_origin_id", "channel.source_origin_id")
        self._identifier(channel.get("source_clock_domain"),
                         path + ".source_clock_domain",
                         "channel.source_clock_domain")
        self._validate_transform(channel.get("source_to_canonical"),
                                 path + ".source_to_canonical")
        joints = channel.get("joints")
        if isinstance(joints, list):
            identity = id(joints)
            if identity in seen_joint_arrays:
                self._add("joints.alias", path + ".joints",
                          "joint arrays must not alias {}".format(
                              seen_joint_arrays[identity]))
            else:
                seen_joint_arrays[identity] = path + ".joints"
        self._validate_joints(joints, path + ".joints", channel_name)

    def _validate_transform(self, value: Any, path: str) -> None:
        transform = self._object(value, path, "transform.type")
        if transform is None:
            return
        self._keys(transform, {
            "origin_translation_m", "origin_orientation_xyzw",
            "basis_row_major",
        }, path,
                   "transform")
        self._vector(transform.get("origin_translation_m"), 3,
                     path + ".origin_translation_m", "transform.translation")
        origin_orientation = self._vector(
            transform.get("origin_orientation_xyzw"), 4,
            path + ".origin_orientation_xyzw", "transform.orientation")
        if origin_orientation is not None:
            norm = math.hypot(*(float(component)
                                for component in origin_orientation))
            if abs(norm - 1.0) > self.quaternion_tolerance:
                self._add("transform.quaternion_norm",
                          path + ".origin_orientation_xyzw",
                          "origin orientation must be unit length")
            elif not _has_canonical_quaternion_sign(origin_orientation):
                self._add("transform.quaternion_sign",
                          path + ".origin_orientation_xyzw",
                          "origin orientation must use the canonical sign")
        basis = self._vector(transform.get("basis_row_major"), 9,
                             path + ".basis_row_major", "transform.basis")
        if basis is not None:
            rows = [tuple(float(value) for value in basis[index:index + 3])
                    for index in (0, 3, 6)]
            for index, row in enumerate(rows):
                if abs(math.hypot(*row) - 1.0) > self.quaternion_tolerance:
                    self._add("transform.basis_norm",
                              path + ".basis_row_major",
                              "basis row {} must be unit length".format(index))
            for first, second in ((0, 1), (0, 2), (1, 2)):
                dot = sum(rows[first][axis] * rows[second][axis]
                          for axis in range(3))
                if abs(dot) > self.quaternion_tolerance:
                    self._add("transform.basis_orthogonal",
                              path + ".basis_row_major",
                              "basis rows must be orthogonal")
                    break
            determinant = (
                rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
                - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
                + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0])
            )
            if abs(abs(determinant) - 1.0) > self.quaternion_tolerance:
                self._add("transform.basis_determinant",
                          path + ".basis_row_major",
                          "basis determinant must be +1 or -1")

    def _validate_joints(self, value: Any, path: str,
                         channel_name: str) -> None:
        if not isinstance(value, list):
            self._add("joints.type", path, "must be an array")
            return
        if len(value) != REAL_JOINT_COUNT:
            self._add("joints.length", path, "must contain exactly 26 real joints")

        actual_ids: List[int] = []
        parent_map: Dict[int, Optional[int]] = {}
        for index, raw_joint in enumerate(value):
            joint_path = "{}[{}]".format(path, index)
            joint = self._object(raw_joint, joint_path, "joint.type")
            if joint is None:
                continue
            self._keys(joint, self.JOINT_KEYS, joint_path, "joint")
            joint_id = joint.get("id")
            if isinstance(joint_id, bool) or not isinstance(joint_id, int):
                self._add("joint.id_type", joint_path + ".id",
                          "must be an integer in 1..26")
                continue
            actual_ids.append(joint_id)
            parent = joint.get("parent_id")
            if parent is not None and (isinstance(parent, bool) or not isinstance(parent, int)):
                self._add("joint.parent_type", joint_path + ".parent_id",
                          "must be null or an integer")
            else:
                parent_map[joint_id] = parent
            if not 1 <= joint_id <= REAL_JOINT_COUNT:
                self._add("joint.id_range", joint_path + ".id",
                          "sentinels 0 and 27 are forbidden; real joint IDs are 1..26")
            else:
                expected_name = JOINT_NAMES[joint_id]
                self._constant(joint.get("name"), expected_name,
                               joint_path + ".name", "joint.name")
                expected_parent = PARENT_BY_ID[joint_id]
                if parent != expected_parent:
                    self._add("joint.parent", joint_path + ".parent_id",
                              "must equal {!r}".format(expected_parent))
            has_pose = joint.get("has_pose")
            if not isinstance(has_pose, bool):
                self._add("joint.has_pose_type", joint_path + ".has_pose",
                          "must be a boolean")
            if has_pose is True:
                self._vector(joint.get("position_m"), 3,
                             joint_path + ".position_m", "joint.position")
                quaternion = self._vector(joint.get("orientation_xyzw"), 4,
                                          joint_path + ".orientation_xyzw",
                                          "joint.orientation")
                if quaternion is not None:
                    norm = math.hypot(*(float(component)
                                        for component in quaternion))
                    if abs(norm - 1.0) > self.quaternion_tolerance:
                        self._add("joint.quaternion_norm",
                                  joint_path + ".orientation_xyzw",
                                  "quaternion norm must be within {} of 1".format(
                                      self.quaternion_tolerance))
                    elif not _has_canonical_quaternion_sign(quaternion):
                        self._add("joint.quaternion_sign",
                                  joint_path + ".orientation_xyzw",
                                  "equivalent quaternions must use the canonical sign")
            else:
                if joint.get("position_m") is not None:
                    self._add("joint.pose_without_flag",
                              joint_path + ".position_m",
                              "position must be null when has_pose is false")
                if joint.get("orientation_xyzw") is not None:
                    self._add("joint.pose_without_flag",
                              joint_path + ".orientation_xyzw",
                              "orientation must be null when has_pose is false")
            valid = joint.get("valid")
            if not isinstance(valid, bool):
                self._add("joint.valid_type", joint_path + ".valid",
                          "must be a boolean")
            elif valid and has_pose is not True:
                self._add("joint.valid_without_pose", joint_path + ".valid",
                          "valid=true requires has_pose=true")
            provenance = joint.get("provenance")
            if not isinstance(provenance, str) or provenance not in ALL_PROVENANCE:
                self._add("joint.provenance", joint_path + ".provenance",
                          "unknown provenance")
            elif has_pose is False and provenance != "NO_POSE":
                self._add("joint.provenance_without_pose",
                          joint_path + ".provenance",
                          "has_pose=false requires NO_POSE provenance")
            elif has_pose is True and provenance == "NO_POSE":
                self._add("joint.pose_without_provenance",
                          joint_path + ".provenance",
                          "a present pose requires its actual provenance")
            elif channel_name in ("measurement", "active_user"):
                allowed = POSE_PROVENANCE
                if channel_name == "active_user":
                    allowed = OBSERVED_PROVENANCE | {
                        "MODEL_PREDICTION", "KINEMATIC_INFERENCE"
                    }
                if provenance not in allowed:
                    self._add("joint.provenance_conflation",
                              joint_path + ".provenance",
                              "source channels cannot claim assistance or final output")
            elif channel_name == "assistance" and provenance != "ASSISTANCE_COMMAND":
                self._add("joint.provenance_conflation",
                          joint_path + ".provenance",
                          "assistance joints must use ASSISTANCE_COMMAND")
            elif channel_name == "final" and provenance != "FINAL_OUTPUT":
                self._add("joint.provenance_conflation",
                          joint_path + ".provenance",
                          "final joints must use FINAL_OUTPUT")
            measured = joint.get("measured")
            if not isinstance(measured, bool):
                self._add("joint.measured_type", joint_path + ".measured",
                          "must be a boolean")
            elif measured:
                if valid is not True or has_pose is not True:
                    self._add("joint.measured_invalid", joint_path + ".measured",
                              "a measured joint must have a current valid pose")
                if channel_name not in ("measurement", "active_user"):
                    self._add("joint.measured_channel", joint_path + ".measured",
                              "assistance and final-output channels are never measurements")
                if (not isinstance(provenance, str)
                        or provenance not in OBSERVED_PROVENANCE):
                    self._add("joint.measured_provenance", joint_path + ".measured",
                              "measured=true requires RAW_SENSOR, DEVICE_ESTIMATE or FILTERED")
            confidence = joint.get("confidence")
            if confidence is not None:
                self._unit_interval(confidence, joint_path + ".confidence",
                                    "joint.confidence")
            if has_pose is False and confidence is not None:
                self._add("joint.confidence_without_pose",
                          joint_path + ".confidence",
                          "confidence must be null when no pose exists")

        expected_ids = list(range(1, REAL_JOINT_COUNT + 1))
        if len(set(actual_ids)) != len(actual_ids):
            self._add("joints.duplicate_id", path, "joint IDs must be unique")
        if actual_ids != expected_ids:
            self._add("joints.order", path,
                      "joint IDs must appear exactly once in ascending order 1..26")
        if _has_parent_cycle(parent_map):
            self._add("joints.parent_cycle", path,
                      "parent graph must be acyclic and rooted at Wrist")

    def _vector(self, value: Any, length: int, path: str,
                code: str) -> Optional[Sequence[float]]:
        if not isinstance(value, list) or len(value) != length:
            self._add(code, path, "must be an array of {} finite numbers".format(length))
            return None
        if any(not _is_finite_number(component) for component in value):
            self._add(code + "_finite", path, "all components must be finite numbers")
            return None
        return value

    def _validate_monotonic(self, frame: Mapping[str, Any],
                            previous: Mapping[str, Any]) -> None:
        path = "$"
        if not isinstance(previous, dict):
            self._add("previous.type", path, "previous_frame must be an object")
            return
        if frame.get("session_id") != previous.get("session_id"):
            self._add("sequence.session", "$.session_id",
                      "previous frame must belong to the same anonymous session")
            return
        if frame.get("frame_id") == previous.get("frame_id"):
            self._add("frame_id.duplicate", "$.frame_id",
                      "frame_id must be unique inside a session")
        sequence = frame.get("sequence")
        previous_sequence = previous.get("sequence")
        if _is_integer(sequence) and _is_integer(previous_sequence):
            if sequence <= previous_sequence:
                self._add("sequence.nonmonotonic", "$.sequence",
                          "sequence must strictly increase")
        timestamp = frame.get("timestamp_s")
        previous_timestamp = previous.get("timestamp_s")
        if _is_finite_number(timestamp) and _is_finite_number(previous_timestamp):
            if float(timestamp) <= float(previous_timestamp):
                self._add("timestamp.nonmonotonic", "$.timestamp_s",
                          "timestamp must strictly increase")
        if frame.get("layout") != previous.get("layout"):
            self._add("sequence.layout_changed", "$.layout",
                      "layout cannot change inside one session")
        if frame.get("coordinate_frame") != previous.get("coordinate_frame"):
            self._add("sequence.coordinate_frame_changed", "$.coordinate_frame",
                      "coordinate frame cannot change inside one session")
        for stable_root in ("clock_domain", "canonical_origin_id"):
            if frame.get(stable_root) != previous.get(stable_root):
                self._add("sequence.{}_changed".format(stable_root),
                          "$." + stable_root,
                          "{} cannot change inside one session".format(stable_root))
        for hand in ("left", "right"):
            for channel in CHANNEL_NAMES:
                current_value = _nested(frame, "hands", hand, "channels", channel,
                                        "timestamp_s")
                previous_value = _nested(previous, "hands", hand, "channels", channel,
                                         "timestamp_s")
                if _is_finite_number(current_value) and _is_finite_number(previous_value):
                    if float(current_value) < float(previous_value):
                        self._add(
                            "channel.timestamp_nonmonotonic",
                            "$.hands.{}.channels.{}.timestamp_s".format(hand, channel),
                            "channel timestamp cannot move backwards",
                        )
                current_source_time = _nested(
                    frame, "hands", hand, "channels", channel,
                    "source_timestamp_s")
                previous_source_time = _nested(
                    previous, "hands", hand, "channels", channel,
                    "source_timestamp_s")
                if (_is_finite_number(current_source_time)
                        and _is_finite_number(previous_source_time)
                        and float(current_source_time) < float(previous_source_time)):
                    self._add(
                        "channel.source_timestamp_nonmonotonic",
                        "$.hands.{}.channels.{}.source_timestamp_s".format(
                            hand, channel),
                        "source timestamp cannot move backwards in one source clock",
                    )
                for stable_field in (
                    "source_id", "source_origin_id", "source_clock_domain",
                    "source_to_canonical",
                ):
                    current_field = _nested(frame, "hands", hand, "channels",
                                            channel, stable_field)
                    previous_field = _nested(previous, "hands", hand, "channels",
                                             channel, stable_field)
                    if (current_field is not None and previous_field is not None
                            and current_field != previous_field):
                        self._add(
                            "sequence.{}_changed".format(stable_field),
                            "$.hands.{}.channels.{}.{}".format(
                                hand, channel, stable_field),
                            "{} cannot change inside one session".format(
                                stable_field),
                        )


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        converted = float(value)
        return (math.isfinite(converted)
                and abs(converted) <= float(MAX_SAFE_INTEGER))
    except (OverflowError, TypeError, ValueError):
        return False


def _has_canonical_quaternion_sign(value: Sequence[float]) -> bool:
    # q and -q encode the same rotation.  Freeze one representation so replay
    # checksums and interpolation do not change when a provider flips signs.
    for index in (3, 2, 1, 0):  # w, then z/y/x for the 180-degree tie case
        component = float(value[index])
        if component > 0.0:
            return True
        if component < 0.0:
            return False
    return False


def _nested(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _has_parent_cycle(parent_map: Mapping[int, Optional[int]]) -> bool:
    for start in parent_map:
        seen = set()
        current: Optional[int] = start
        while current is not None and current in parent_map:
            if current in seen:
                return True
            seen.add(current)
            current = parent_map[current]
    return False


def validate_joint_frame(
    frame: Any,
    previous_frame: Optional[Mapping[str, Any]] = None,
) -> List[ValidationIssue]:
    return JointFrameValidator().validate(frame, previous_frame=previous_frame)


def public_to_legacy_slots(joints: Sequence[Mapping[str, Any]]) -> List[Any]:
    """Convert 26 public id-1 entries to an enum-indexed 27-slot table."""
    if len(joints) != REAL_JOINT_COUNT:
        raise ValueError("public joint array must contain 26 entries")
    for index, joint in enumerate(joints, 1):
        if (not isinstance(joint, dict) or not _is_integer(joint.get("id"))
                or joint.get("id") != index):
            raise ValueError("public joints must be ordered by IDs 1..26")
    return [None] + copy.deepcopy(list(joints))


def legacy_slots_to_public(slots: Sequence[Any]) -> List[Any]:
    """Remove the legacy Invalid slot 0; EndMarker 27 is never an entry."""
    if len(slots) != LEGACY_SLOT_COUNT:
        raise ValueError("legacy joint table must contain slots 0..26")
    if slots[0] is not None:
        raise ValueError("legacy slot 0 must be the explicit Invalid sentinel None")
    result = copy.deepcopy(list(slots[1:]))
    for index, joint in enumerate(result, 1):
        if (not isinstance(joint, dict) or not _is_integer(joint.get("id"))
                or joint.get("id") != index):
            raise ValueError("legacy slots 1..26 must contain matching joint IDs")
    return result


def adapt_h05_golden_joints(
    fixture: Mapping[str, Any],
    basis_row_major: Sequence[float] = (1.0, 0.0, 0.0,
                                         0.0, 1.0, 0.0,
                                         0.0, 0.0, 1.0),
    origin_translation_m: Sequence[float] = (0.0, 0.0, 0.0),
    origin_orientation_xyzw: Sequence[float] = (0.0, 0.0, 0.0, 1.0),
) -> List[Dict[str, Any]]:
    """Adapt one accepted DS-H05 golden fixture into public joint objects.

    H05 stores absolute source poses with wxyz quaternions.  This function
    performs the declared convention change C and source-origin rigid pose Q,t
    instead of merely relabelling the numbers.
    """
    expected = fixture.get("expected") if isinstance(fixture, dict) else None
    source_joints = expected.get("joints") if isinstance(expected, dict) else None
    if not isinstance(source_joints, list) or len(source_joints) != REAL_JOINT_COUNT:
        raise ValueError("H05 fixture must contain exactly 26 expected joints")
    if (not isinstance(basis_row_major, (list, tuple))
            or len(basis_row_major) != 9
            or any(not _is_finite_number(item) for item in basis_row_major)):
        raise ValueError("basis_row_major must contain nine finite numbers")
    if (not isinstance(origin_translation_m, (list, tuple))
            or len(origin_translation_m) != 3
            or any(not _is_finite_number(item) for item in origin_translation_m)):
        raise ValueError("origin_translation_m must contain three finite numbers")
    if (not isinstance(origin_orientation_xyzw, (list, tuple))
            or len(origin_orientation_xyzw) != 4
            or any(not _is_finite_number(item)
                   for item in origin_orientation_xyzw)
            or abs(math.hypot(*(float(item)
                                for item in origin_orientation_xyzw)) - 1.0) > 1e-3):
        raise ValueError("origin_orientation_xyzw must be a unit quaternion")

    convention = _matrix3_from_flat(basis_row_major)
    rows = convention
    if any(abs(math.hypot(*row) - 1.0) > 1e-3 for row in rows):
        raise ValueError("basis rows must be unit length")
    if any(abs(sum(rows[first][axis] * rows[second][axis]
                   for axis in range(3))) > 1e-3
           for first, second in ((0, 1), (0, 2), (1, 2))):
        raise ValueError("basis rows must be orthogonal")
    determinant = (
        rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
        - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
        + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0])
    )
    if abs(abs(determinant) - 1.0) > 1e-3:
        raise ValueError("basis determinant must be +1 or -1")
    convention_inverse = _matrix3_transpose(convention)
    origin_rotation = _quaternion_xyzw_to_matrix(origin_orientation_xyzw)
    translation = tuple(float(item) for item in origin_translation_m)
    result: List[Dict[str, Any]] = []
    for expected_id, source in enumerate(source_joints, 1):
        if (not isinstance(source, dict)
                or not _is_integer(source.get("index"))
                or source.get("index") != expected_id
                or source.get("name") != JOINT_NAMES[expected_id]
                or not isinstance(source.get("valid"), bool)):
            raise ValueError("H05 joint identity or validity mismatch at {}".format(
                expected_id))
        position = source.get("position_m")
        wxyz = source.get("orientation_wxyz")
        if (not isinstance(position, list) or len(position) != 3
                or any(not _is_finite_number(item) for item in position)
                or not isinstance(wxyz, list) or len(wxyz) != 4
                or any(not _is_finite_number(item) for item in wxyz)):
            raise ValueError("H05 joint pose is malformed at {}".format(expected_id))
        w, x, y, z = (float(item) for item in wxyz)
        source_rotation = _quaternion_xyzw_to_matrix((x, y, z, w))
        canonical_position = _matrix3_vector(
            origin_rotation, _matrix3_vector(convention, position))
        canonical_position = [canonical_position[index] + translation[index]
                              for index in range(3)]
        canonical_rotation = _matrix3_multiply(
            origin_rotation,
            _matrix3_multiply(
                convention,
                _matrix3_multiply(source_rotation, convention_inverse),
            ),
        )
        quaternion = _matrix_to_quaternion_xyzw(canonical_rotation)
        result.append({
            "id": expected_id,
            "name": JOINT_NAMES[expected_id],
            "parent_id": PARENT_BY_ID[expected_id],
            "position_m": canonical_position,
            "orientation_xyzw": quaternion,
            "has_pose": True,
            "valid": source["valid"],
            "measured": False,
            "confidence": None,
            "provenance": "KINEMATIC_INFERENCE",
        })
    return result


def _matrix3_from_flat(value: Sequence[float]) -> List[List[float]]:
    return [[float(value[row * 3 + column]) for column in range(3)]
            for row in range(3)]


def _matrix3_transpose(value: Sequence[Sequence[float]]) -> List[List[float]]:
    return [[float(value[column][row]) for column in range(3)]
            for row in range(3)]


def _matrix3_multiply(left: Sequence[Sequence[float]],
                      right: Sequence[Sequence[float]]) -> List[List[float]]:
    return [[sum(float(left[row][axis]) * float(right[axis][column])
                 for axis in range(3))
             for column in range(3)] for row in range(3)]


def _matrix3_vector(matrix: Sequence[Sequence[float]],
                    vector: Sequence[float]) -> List[float]:
    return [sum(float(matrix[row][axis]) * float(vector[axis])
                for axis in range(3)) for row in range(3)]


def _quaternion_xyzw_to_matrix(value: Sequence[float]) -> List[List[float]]:
    x, y, z, w = (float(item) for item in value)
    norm = math.hypot(x, y, z, w)
    if not math.isfinite(norm) or abs(norm - 1.0) > 1e-3:
        raise ValueError("quaternion must be finite and unit length")
    x, y, z, w = (item / norm for item in (x, y, z, w))
    return [
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w),
         2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z),
         2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w),
         1.0 - 2.0 * (x * x + y * y)],
    ]


def _matrix_to_quaternion_xyzw(matrix: Sequence[Sequence[float]]) -> List[float]:
    trace = float(matrix[0][0] + matrix[1][1] + matrix[2][2])
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        quaternion = [
            (matrix[2][1] - matrix[1][2]) / scale,
            (matrix[0][2] - matrix[2][0]) / scale,
            (matrix[1][0] - matrix[0][1]) / scale,
            0.25 * scale,
        ]
    else:
        diagonal = [matrix[0][0], matrix[1][1], matrix[2][2]]
        axis = max(range(3), key=lambda index: diagonal[index])
        if axis == 0:
            scale = math.sqrt(1.0 + matrix[0][0] - matrix[1][1] - matrix[2][2]) * 2.0
            quaternion = [0.25 * scale,
                          (matrix[0][1] + matrix[1][0]) / scale,
                          (matrix[0][2] + matrix[2][0]) / scale,
                          (matrix[2][1] - matrix[1][2]) / scale]
        elif axis == 1:
            scale = math.sqrt(1.0 + matrix[1][1] - matrix[0][0] - matrix[2][2]) * 2.0
            quaternion = [(matrix[0][1] + matrix[1][0]) / scale,
                          0.25 * scale,
                          (matrix[1][2] + matrix[2][1]) / scale,
                          (matrix[0][2] - matrix[2][0]) / scale]
        else:
            scale = math.sqrt(1.0 + matrix[2][2] - matrix[0][0] - matrix[1][1]) * 2.0
            quaternion = [(matrix[0][2] + matrix[2][0]) / scale,
                          (matrix[1][2] + matrix[2][1]) / scale,
                          0.25 * scale,
                          (matrix[1][0] - matrix[0][1]) / scale]
    norm = math.hypot(*quaternion)
    quaternion = [float(item) / norm for item in quaternion]
    if not _has_canonical_quaternion_sign(quaternion):
        quaternion = [-item for item in quaternion]
    return [0.0 if item == 0.0 else item for item in quaternion]


def _canonical_value(value: Any) -> Any:
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("canonical JSON requires string object keys")
        return {key: _canonical_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical_value(item) for item in value]
    if isinstance(value, tuple):
        return [_canonical_value(item) for item in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("canonical JSON forbids NaN and Infinity")
        if value == 0.0:
            return 0.0
    return value


def canonical_json_bytes(frame: Mapping[str, Any]) -> bytes:
    """Stable UTF-8 JSON used for committed schemas and fixtures."""
    normalized = _canonical_value(frame)
    return (json.dumps(normalized, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def canonical_bytes(frame: Mapping[str, Any]) -> bytes:
    """Neuralife Semantic Canonical Encoding v1 for cross-engine hashes.

    All JSON numbers inside the shared magnitude limit are encoded as finite
    IEEE-754 binary64, so semantically equal ``10`` and ``10.0`` hash
    identically.  Signed zero is normalized.  The same limit applies to int-
    and float-parsing runtimes.  Containers carry lengths and type tags,
    making the byte stream unambiguous without a JSON number formatter.
    """
    return _semantic_encode(frame)


def _semantic_encode(value: Any) -> bytes:
    if value is None:
        return b"n"
    if isinstance(value, bool):
        return b"t" if value else b"f"
    if isinstance(value, (int, float)):
        if isinstance(value, int) and abs(value) > MAX_SAFE_INTEGER:
            raise ValueError("integer exceeds exact binary64 interoperability range")
        if not _is_finite_number(value):
            raise ValueError("canonical encoding forbids non-finite numbers")
        number = float(value)
        if number == 0.0:
            number = 0.0
        return b"d" + struct.pack(">d", number)
    if isinstance(value, str):
        payload = value.encode("utf-8")
        return b"s" + struct.pack(">Q", len(payload)) + payload
    if isinstance(value, (list, tuple)):
        parts = [b"a", struct.pack(">Q", len(value))]
        parts.extend(_semantic_encode(item) for item in value)
        return b"".join(parts)
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("canonical encoding requires string object keys")
        ordered = sorted(value.items(), key=lambda item: item[0].encode("utf-8"))
        parts = [b"o", struct.pack(">Q", len(ordered))]
        for key, item in ordered:
            parts.append(_semantic_encode(key))
            parts.append(_semantic_encode(item))
        return b"".join(parts)
    raise ValueError("unsupported canonical value type: {}".format(type(value).__name__))


def canonical_checksum(frame: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_bytes(frame)).hexdigest()


def verify_canonical_checksum(frame: Mapping[str, Any], expected: str) -> bool:
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        return False
    return hmac.compare_digest(canonical_checksum(frame), expected.lower())


def contract_schema() -> Dict[str, Any]:
    number = {"type": "number", "minimum": -MAX_SAFE_INTEGER,
              "maximum": MAX_SAFE_INTEGER}
    vec3 = {"type": "array", "minItems": 3, "maxItems": 3, "items": number}
    quat = {"type": "array", "minItems": 4, "maxItems": 4, "items": number}
    basis = {"type": "array", "minItems": 9, "maxItems": 9, "items": number}
    joint = {
        "type": "object",
        "additionalProperties": False,
        "required": sorted(JointFrameValidator.JOINT_KEYS),
        "properties": {
            "id": {"type": "integer", "minimum": 1, "maximum": 26},
            "name": {"type": "string", "enum": list(JOINT_NAMES[1:])},
            "parent_id": {"oneOf": [{"type": "null"},
                                       {"type": "integer", "minimum": 1,
                                        "maximum": 26}]},
            "position_m": {"oneOf": [{"type": "null"}, vec3]},
            "orientation_xyzw": {"oneOf": [{"type": "null"}, quat]},
            "has_pose": {"type": "boolean"},
            "valid": {"type": "boolean"},
            "measured": {"type": "boolean"},
            "provenance": {"type": "string", "enum": sorted(ALL_PROVENANCE)},
            "confidence": {"oneOf": [{"type": "null"},
                                        {"type": "number", "minimum": 0,
                                         "maximum": 1}]},
        },
    }
    channel = {
        "type": "object",
        "additionalProperties": False,
        "required": sorted(JointFrameValidator.CHANNEL_KEYS),
        "properties": {
            "timestamp_s": {"type": "number", "minimum": 0,
                            "maximum": MAX_SAFE_INTEGER},
            "source_timestamp_s": {"type": "number", "minimum": 0,
                                   "maximum": MAX_SAFE_INTEGER},
            "source_id": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "source_origin_id": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "source_clock_domain": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "source_to_canonical": {"$ref": "#/$defs/transform"},
            "joints": {"type": "array", "minItems": 26, "maxItems": 26,
                       "items": {"$ref": "#/$defs/joint"}},
        },
    }
    hand = {
        "type": "object",
        "additionalProperties": False,
        "required": sorted(JointFrameValidator.HAND_KEYS),
        "properties": {
            "handedness": {"type": "string", "enum": ["left", "right"]},
            "active_contribution": {"type": "number", "minimum": 0,
                                    "maximum": 1},
            "assistance_authority": {"type": "number", "minimum": 0,
                                     "maximum": 1},
            "channels": {
                "type": "object",
                "additionalProperties": False,
                "required": list(CHANNEL_NAMES),
                "properties": {name: {"$ref": "#/$defs/channel"}
                               for name in CHANNEL_NAMES},
            },
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://neuralife.local/contracts/virtual-hand/joint-frame-1.0.0.schema.json",
        "title": "Neuralife public bimanual joint frame",
        "description": "Anonymous, engine-neutral 26-joint frames with independent measurement, active-user, assistance and final-output channels.",
        "type": "object",
        "additionalProperties": False,
        "required": sorted(JointFrameValidator.ROOT_KEYS),
        "properties": {
            "schema_version": {"const": SCHEMA_VERSION},
            "session_id": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "frame_id": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "sequence": {"type": "integer", "minimum": 0,
                         "maximum": MAX_SAFE_INTEGER},
            "timestamp_s": {"type": "number", "minimum": 0,
                            "maximum": MAX_SAFE_INTEGER},
            "clock_domain": {"type": "string", "pattern": SESSION_ID_RE.pattern},
            "canonical_origin_id": {"type": "string",
                                    "pattern": SESSION_ID_RE.pattern},
            "layout": {
                "type": "object",
                "additionalProperties": False,
                "required": sorted(JointFrameValidator.LAYOUT_KEYS),
                "properties": {
                    "id": {"const": LAYOUT_ID},
                    "version": {"const": LAYOUT_VERSION},
                    "real_joint_count": {"const": REAL_JOINT_COUNT},
                    "legacy_slot_count": {"const": LEGACY_SLOT_COUNT},
                    "payload_joint_count": {"const": REAL_JOINT_COUNT},
                    "invalid_id": {"const": INVALID_JOINT_ID},
                    "begin_marker_id": {"const": BEGIN_MARKER_ID},
                    "end_marker_id": {"const": END_MARKER_ID},
                    "wrist_id": {"const": BEGIN_MARKER_ID},
                    "palm_id": {"const": 2},
                    "index_rule": {"const": "array_index=joint_id-1"},
                },
            },
            "coordinate_frame": {
                "type": "object",
                "additionalProperties": False,
                "required": sorted(JointFrameValidator.COORDINATE_KEYS),
                "properties": {
                    "id": {"const": "tracking-origin-local"},
                    "handedness": {"const": "right"},
                    "x_axis": {"const": "right"},
                    "y_axis": {"const": "up"},
                    "z_axis": {"const": "backward"},
                    "length_unit": {"const": "m"},
                    "orientation": {"const": "quaternion_xyzw"},
                    "pose_space": {"const": "canonical-origin-absolute"},
                },
            },
            "hands": {
                "type": "object",
                "additionalProperties": False,
                "required": ["left", "right"],
                "properties": {"left": {"$ref": "#/$defs/hand"},
                               "right": {"$ref": "#/$defs/hand"}},
            },
        },
        "$defs": {
            "joint": joint,
            "channel": channel,
            "hand": hand,
            "transform": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "origin_translation_m", "origin_orientation_xyzw",
                    "basis_row_major",
                ],
                "properties": {
                    "origin_translation_m": vec3,
                    "origin_orientation_xyzw": quat,
                    "basis_row_major": basis,
                },
            },
        },
        "x-neuralife-semantic-validator": "tools/virtual_hand/validate_joint_frame.py",
        "x-neuralife-semantic-rules": [
            "joint IDs and names appear exactly once in authoritative order 1..26",
            "parent topology is fixed and acyclic",
            "all numeric values are finite and quaternions are unit length with canonical sign",
            "channel timestamps cannot exceed the frame timestamp or move backwards",
            "per-joint measurement, active-user, assistance and final provenance stay separate",
            "has_pose distinguishes never-observed joints from held or predicted poses",
            "source basis may have determinant +1 or -1 and maps into one shared canonical origin",
        ],
    }


def _example_joint(joint_id: int, handedness: str, channel_name: str,
                   provenance: str, channel_offset: float) -> Dict[str, Any]:
    side = -1.0 if handedness == "left" else 1.0
    finger_column = (joint_id % 5) - 2
    position = [
        side * (0.04 + finger_column * 0.002),
        0.0025 * joint_id,
        channel_offset,
    ]
    available = not (channel_name == "measurement"
                     and handedness == "left" and joint_id == 26)
    observed = channel_name == "measurement" and available
    return {
        "id": joint_id,
        "name": JOINT_NAMES[joint_id],
        "parent_id": PARENT_BY_ID[joint_id],
        "position_m": position,
        "orientation_xyzw": [0.0, 0.0, 0.0, 1.0],
        "has_pose": True,
        "valid": available,
        "measured": observed,
        "confidence": 0.5 if not observed else 1.0,
        "provenance": provenance,
    }


def build_example_frame() -> Dict[str, Any]:
    channel_specs = {
        "measurement": ("synthetic-tracker", "DEVICE_ESTIMATE", 0.0),
        "active_user": ("synthetic-intent", "KINEMATIC_INFERENCE", 0.0001),
        "assistance": ("synthetic-assistance", "ASSISTANCE_COMMAND", 0.0002),
        "final": ("synthetic-compositor", "FINAL_OUTPUT", 0.0003),
    }
    hands: Dict[str, Any] = {}
    for handedness in ("left", "right"):
        channels = {}
        for name, (source_id, provenance, offset) in channel_specs.items():
            channels[name] = {
                "timestamp_s": 10.0,
                "source_timestamp_s": 42.0,
                "source_id": source_id,
                "source_origin_id": "synthetic-source-origin",
                "source_clock_domain": "synthetic-device-clock",
                "source_to_canonical": {
                    "origin_translation_m": [0.0, 0.0, 0.0],
                    "origin_orientation_xyzw": [0.0, 0.0, 0.0, 1.0],
                    "basis_row_major": [
                        1.0, 0.0, 0.0,
                        0.0, 1.0, 0.0,
                        0.0, 0.0, 1.0,
                    ],
                },
                "joints": [_example_joint(joint_id, handedness, name,
                                           provenance, offset)
                           for joint_id in range(1, 27)],
            }
        hands[handedness] = {
            "handedness": handedness,
            "active_contribution": 0.65,
            "assistance_authority": 0.35,
            "channels": channels,
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "session_id": "anonymous-session-001",
        "frame_id": "frame-000010",
        "sequence": 10,
        "timestamp_s": 10.0,
        "clock_domain": "host-monotonic-clock",
        "canonical_origin_id": "neuralife-session-origin",
        "layout": {
            "id": LAYOUT_ID,
            "version": LAYOUT_VERSION,
            "real_joint_count": REAL_JOINT_COUNT,
            "legacy_slot_count": LEGACY_SLOT_COUNT,
            "payload_joint_count": REAL_JOINT_COUNT,
            "invalid_id": INVALID_JOINT_ID,
            "begin_marker_id": BEGIN_MARKER_ID,
            "end_marker_id": END_MARKER_ID,
            "wrist_id": BEGIN_MARKER_ID,
            "palm_id": 2,
            "index_rule": "array_index=joint_id-1",
        },
        "coordinate_frame": {
            "id": "tracking-origin-local",
            "handedness": "right",
            "x_axis": "right",
            "y_axis": "up",
            "z_axis": "backward",
            "length_unit": "m",
            "orientation": "quaternion_xyzw",
            "pose_space": "canonical-origin-absolute",
        },
        "hands": hands,
    }


def fixture_documents() -> Mapping[str, Mapping[str, Any]]:
    valid = build_example_frame()
    invalid_joint = copy.deepcopy(valid)
    invalid_joint["hands"]["right"]["channels"]["measurement"]["joints"].append(
        {
            "id": 27,
            "name": "EndMarker",
            "parent_id": 26,
            "position_m": [0.0, 0.0, 0.0],
            "orientation_xyzw": [0.0, 0.0, 0.0, 1.0],
            "has_pose": True,
            "valid": False,
            "measured": False,
            "confidence": 0.0,
            "provenance": "DEVICE_ESTIMATE",
        }
    )
    invalid_quaternion = copy.deepcopy(valid)
    invalid_quaternion["hands"]["left"]["channels"]["final"]["joints"][0][
        "orientation_xyzw"
    ] = [0.0, 0.0, 0.0, 2.0]
    invalid_provenance = copy.deepcopy(valid)
    invalid_provenance["hands"]["right"]["channels"]["assistance"][
        "joints"
    ][0]["provenance"] = "FINAL_OUTPUT"
    invalid_timestamp = copy.deepcopy(valid)
    invalid_timestamp["hands"]["right"]["channels"]["measurement"][
        "timestamp_s"
    ] = 10.5
    return {
        "valid_bimanual_frame.json": valid,
        "invalid_joint_27.json": invalid_joint,
        "invalid_non_unit_quaternion.json": invalid_quaternion,
        "invalid_provenance_conflation.json": invalid_provenance,
        "invalid_timestamp_after_frame.json": invalid_timestamp,
    }


def write_artifacts(root: os.PathLike[str] | str) -> List[Path]:
    root_path = Path(root)
    schema_path = root_path / "contracts" / "virtual_hand" / "joint_frame.schema.json"
    fixture_dir = root_path / "tests" / "virtual_hand" / "fixtures"
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    fixture_dir.mkdir(parents=True, exist_ok=True)
    schema_path.write_bytes(canonical_json_bytes(contract_schema()))
    written = [schema_path]
    for name, payload in fixture_documents().items():
        path = fixture_dir / name
        path.write_bytes(canonical_json_bytes(payload))
        written.append(path)
    return written


def _reject_duplicate_pairs(pairs: Sequence[tuple[str, Any]]) -> Dict[str, Any]:
    value: Dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key: " + key)
        value[key] = item
    return value


def _load_json(path: os.PathLike[str] | str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(
            handle,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError("non-finite JSON constant: " + value)),
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frame", nargs="?", help="joint-frame JSON to validate")
    parser.add_argument("--previous", help="optional previous frame for monotonic checks")
    parser.add_argument("--checksum", action="store_true",
                        help="print the canonical SHA-256 for a valid frame")
    parser.add_argument("--expected-checksum",
                        help="require the valid frame to match this SHA-256")
    parser.add_argument("--write-artifacts", metavar="REPOSITORY_ROOT",
                        help="write the deterministic schema and fixture corpus")
    args = parser.parse_args(argv)

    if args.write_artifacts:
        paths = write_artifacts(args.write_artifacts)
        for path in paths:
            print(path)
        return 0
    if not args.frame:
        parser.error("frame is required unless --write-artifacts is used")
    try:
        frame = _load_json(args.frame)
        previous = _load_json(args.previous) if args.previous else None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("INVALID JSON: {}".format(exc), file=sys.stderr)
        return 2
    issues = validate_joint_frame(frame, previous_frame=previous)
    if issues:
        print(json.dumps([issue.as_dict() for issue in issues], ensure_ascii=False,
                         sort_keys=True, indent=2))
        return 1
    if args.expected_checksum is not None:
        try:
            matches = verify_canonical_checksum(frame, args.expected_checksum)
        except ValueError as exc:
            print("CHECKSUM ERROR: {}".format(exc), file=sys.stderr)
            return 3
        if not matches:
            print("CHECKSUM MISMATCH: expected={} actual={}".format(
                args.expected_checksum, canonical_checksum(frame)), file=sys.stderr)
            return 3
    message = "OK: {}".format(args.frame)
    if args.checksum:
        message += " sha256=" + canonical_checksum(frame)
    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
