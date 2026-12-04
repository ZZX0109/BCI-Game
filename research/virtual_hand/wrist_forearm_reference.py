#!/usr/bin/env python3
"""Offline wrist/forearm quaternion reference for DS-H06-110.

The module consumes the spatial wrist pose carried by R20
``AuthorizedHandInputFrame`` and an optional identity-aligned forearm
orientation. It reuses the quaternion primitives in ``reference_kinematics``;
it adds no Unity driver, IK solver, source authority, or control mapping.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import reference_kinematics as rk  # noqa: E402

SCHEMA_VERSION = "neuralife.wrist-forearm-reference/1.1.0"
R20_AUTHORIZED_FRAME_SOURCE = "UnityGame-for-BCI/Assets/VirtualHand/Scripts/Runtime/Input/HandInputRouter.cs"
UPPER_LIMB_COMPOSITION_SOURCE = "UnityGame-for-BCI/Assets/VirtualHand/Scripts/Runtime/UpperLimbCore/UpperLimbKinematics.cs"
SIDE_SIGN = {"Left": -1.0, "Right": 1.0}
SOURCE_ENUM = {1: "MANUAL", 2: "REPLAY", 3: "DEVICE", 4: "INFERENCE", 5: "ASSISTANCE", 6: "FINAL_OUTPUT"}
SOURCE_TAGS = frozenset(SOURCE_ENUM.values())
ANGLE_NAMES = ("forearm_pronation", "wrist_flexion", "wrist_deviation")
FOREARM_ALIGNMENT_TOLERANCE_S = 0.005
ORTHOGONAL_AXIS_TOLERANCE = 1e-6
TWIST_SINGULAR_TOLERANCE = 1e-12
COMPOSE_DECOMPOSE_TOLERANCE_RAD = 1e-6
TAU = 2.0 * math.pi

Vec3 = Tuple[float, float, float]
Quat = Tuple[float, float, float, float]


class WristRefusal(ValueError):
    """Fail-closed refusal with a stable machine-readable code."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class SideCalibration:
    side: str
    neutral_forearm_rotation_wxyz: Quat
    neutral_wrist_rotation_wxyz: Quat
    forearm_long_axis_local: Vec3
    wrist_flexion_axis_local: Vec3
    wrist_deviation_axis_local: Vec3
    forearm_pronation_side_sign: float
    rom_limits_rad: Mapping[str, Tuple[float, float]]
    rom_limit_source: str


def _finite_float(value, label: str) -> float:
    if isinstance(value, bool):
        raise WristRefusal("INVALID_NUMBER", "{} must be finite numeric".format(label))
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise WristRefusal("INVALID_NUMBER", "{} must be finite numeric".format(label)) from exc
    if not math.isfinite(result):
        raise WristRefusal("NONFINITE_VALUE", "{} must be finite".format(label))
    return result


def _vector3(value, label: str) -> Vec3:
    if isinstance(value, Mapping):
        value = (value.get("x"), value.get("y"), value.get("z"))
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise WristRefusal("INVALID_VECTOR", "{} must be XYZ".format(label))
    return tuple(_finite_float(v, label) for v in value)  # type: ignore[return-value]


def _normalize_axis(value, label: str) -> Vec3:
    axis = _vector3(value, label)
    length = math.sqrt(sum(v * v for v in axis))
    if length <= 1e-12:
        raise WristRefusal("INVALID_AXIS", "{} has zero or near-zero norm".format(label))
    return tuple(v / length for v in axis)  # type: ignore[return-value]


def _quaternion(value, label: str) -> Quat:
    if isinstance(value, Mapping):
        value = (value.get("x"), value.get("y"), value.get("z"), value.get("w"))
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise WristRefusal("INVALID_QUATERNION", "{} must be XYZW".format(label))
    x, y, z, w = tuple(_finite_float(v, label) for v in value)
    if rk.quat_norm((w, x, y, z)) <= 1e-12:
        raise WristRefusal("INVALID_QUATERNION", "{} has zero norm".format(label))
    return rk.quat_normalize((w, x, y, z))


def _to_xyzw(q_wxyz: Sequence[float]) -> Quat:
    q = rk.quat_normalize(tuple(float(v) for v in q_wxyz))
    return (q[1], q[2], q[3], q[0])


def _canonical_quaternion(q: Quat) -> Quat:
    """Choose one representative of q/-q for signed-angle extraction only."""
    # Lexicographic sign makes the exact-pi tie deterministic too.
    for component in (q[0], q[1], q[2], q[3]):
        if abs(component) > 1e-15:
            return tuple(-v for v in q) if component < 0.0 else q  # type: ignore[return-value]
    raise WristRefusal("INVALID_QUATERNION", "zero quaternion is not a rotation")


def _inverse(q: Quat) -> Quat:
    return rk.quat_conjugate(rk.quat_normalize(q))


def _multiply(a: Quat, b: Quat) -> Quat:
    return rk.quat_normalize(rk.quat_mul(a, b))


def _geodesic_error_rad(a: Quat, b: Quat) -> float:
    relative = _multiply(_inverse(a), b)
    vector_norm = math.sqrt(relative[1] ** 2 + relative[2] ** 2 + relative[3] ** 2)
    return 2.0 * math.atan2(vector_norm, min(1.0, abs(relative[0])))


def _axis_angle(axis: Vec3, angle_rad: float) -> Quat:
    return rk.quat_normalize(rk.quat_from_axis_angle(axis, angle_rad))


def _signed_twist_angle(twist: Quat, axis: Vec3) -> float:
    q = _canonical_quaternion(rk.quat_normalize(twist))
    signed_vector = sum(q[i + 1] * axis[i] for i in range(3))
    angle = 2.0 * math.atan2(signed_vector, q[0])
    wrapped = math.remainder(angle, TAU)
    # Preserve the deterministic sign chosen by _canonical_quaternion at pi.
    if abs(abs(wrapped) - math.pi) <= 1e-14:
        return math.copysign(math.pi, angle)
    return wrapped


def _swing_twist_wxyz(rotation_wxyz: Sequence[float], axis_local: Sequence[float],
                      label: str = "rotation") -> Tuple[Quat, Quat, float]:
    """Return ``(swing, twist, roundtrip_error_rad)`` with q = swing * twist.

    Twist is the right factor about ``axis_local``. A zero projected twist is a
    real singularity (180-degree swing perpendicular to the requested axis) and
    is refused instead of assigning an arbitrary angle.
    """
    q = _canonical_quaternion(rk.quat_normalize(tuple(float(v) for v in rotation_wxyz)))
    axis = _normalize_axis(axis_local, label + ".axis")
    projection = sum(q[i + 1] * axis[i] for i in range(3))
    raw_twist = (q[0], axis[0] * projection,
                 axis[1] * projection, axis[2] * projection)
    twist_norm = rk.quat_norm(raw_twist)
    if twist_norm <= TWIST_SINGULAR_TOLERANCE:
        raise WristRefusal("SINGULAR_SWING_TWIST", "{} has no observable twist around calibrated axis".format(label))
    twist = _canonical_quaternion(rk.quat_normalize(raw_twist))
    swing = _canonical_quaternion(_multiply(q, _inverse(twist)))
    error = _geodesic_error_rad(q, _multiply(swing, twist))
    if error > COMPOSE_DECOMPOSE_TOLERANCE_RAD:
        raise WristRefusal("DECOMPOSITION_NUMERIC_FAILURE", "{} roundtrip error {:.9g} rad".format(label, error))
    return swing, twist, error


def swing_twist(rotation_xyzw: Sequence[float], axis_local: Sequence[float],
                label: str = "rotation") -> Tuple[Quat, Quat, float]:
    """Public XYZW adapter returning swing/twist quaternions in XYZW order."""
    swing, twist, error = _swing_twist_wxyz(_quaternion(rotation_xyzw, label), axis_local, label)
    return _to_xyzw(swing), _to_xyzw(twist), error


def _default_limits() -> Dict[str, Tuple[float, float]]:
    # These are the broad Unity upper-limb software controller limits. They are
    # not a human normal-ROM table or a clinical prescription.
    return {
        "forearm_pronation": (math.radians(-90.0), math.radians(90.0)),
        "wrist_flexion": (math.radians(-70.0), math.radians(70.0)),
        "wrist_deviation": (math.radians(-35.0), math.radians(35.0)),
    }


def _validate_limits(value: Optional[Mapping[str, Sequence[float]]], side: str):
    limits = _default_limits()
    if value is not None:
        unknown = sorted(set(value) - set(ANGLE_NAMES))
        if unknown:
            raise WristRefusal("UNKNOWN_ROM_COMPONENT", "{} unknown ROM components: {}".format(side, unknown))
        for name, pair in value.items():
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise WristRefusal("INVALID_ROM_LIMIT", "{} {} limit must be [min,max] radians".format(side, name))
            low = _finite_float(pair[0], side + "." + name + ".min")
            high = _finite_float(pair[1], side + "." + name + ".max")
            if low >= high:
                raise WristRefusal("INVALID_ROM_LIMIT", "{} {} limit must increase".format(side, name))
            limits[name] = (low, high)
    return limits


def _make_calibration(side: str, data: Mapping) -> SideCalibration:
    if side not in SIDE_SIGN or data.get("side", side) != side:
        raise WristRefusal("INVALID_SIDE", "calibration side must match Left or Right")
    neutral_forearm = _quaternion(data.get("neutral_forearm_rotation_xyzw", (0.0, 0.0, 0.0, 1.0)), side + ".neutral_forearm")
    neutral_wrist = _quaternion(data.get("neutral_wrist_rotation_xyzw", (0.0, 0.0, 0.0, 1.0)), side + ".neutral_wrist")
    forearm_axis = _normalize_axis(data.get("forearm_long_axis_local", (0.0, -1.0, 0.0)), side + ".forearm_axis")
    flex_axis = _normalize_axis(data.get("wrist_flexion_axis_local", (-1.0, 0.0, 0.0)), side + ".wrist_flexion_axis")
    deviation_axis = _normalize_axis(data.get("wrist_deviation_axis_local", (0.0, 0.0, SIDE_SIGN[side])), side + ".wrist_deviation_axis")
    dot = sum(flex_axis[i] * deviation_axis[i] for i in range(3))
    if abs(dot) > ORTHOGONAL_AXIS_TOLERANCE:
        raise WristRefusal("INVALID_AXIS_CONFIGURATION", "wrist flexion/deviation axes must be orthogonal; dot={:.9g}".format(dot))
    pronation_sign = _finite_float(data.get("forearm_pronation_side_sign", SIDE_SIGN[side]), side + ".pronation_sign")
    if pronation_sign not in (-1.0, 1.0):
        raise WristRefusal("INVALID_SIDE_SIGN", "{} pronation sign must be -1 or +1".format(side))
    limits = _validate_limits(data.get("rom_limits_rad"), side)
    source = str(data.get("rom_limit_source", "Unity full controller profile; software only"))
    if not source.strip():
        raise WristRefusal("INVALID_ROM_LIMIT_SOURCE", "{} ROM limit source cannot be empty".format(side))
    return SideCalibration(side, neutral_forearm, neutral_wrist, forearm_axis,
                           flex_axis, deviation_axis, pronation_sign, limits, source)


def laboratory_default_calibrations(neutral_by_side: Optional[Mapping[str, Mapping]] = None):
    """Build deterministic axis defaults matching Unity's laboratory geometry.

    Identity neutral quaternions are software fixtures. Real integration should
    replace them with separately sourced per-side neutral frames.
    """
    neutral_by_side = neutral_by_side or {}
    result = {}
    for side in ("Left", "Right"):
        custom = dict(neutral_by_side.get(side, {}))
        custom.setdefault("side", side)
        custom.setdefault("forearm_long_axis_local", (0.0, -1.0, 0.0))
        custom.setdefault("wrist_flexion_axis_local", (-1.0, 0.0, 0.0))
        custom.setdefault("wrist_deviation_axis_local", (0.0, 0.0, SIDE_SIGN[side]))
        custom.setdefault("forearm_pronation_side_sign", SIDE_SIGN[side])
        custom.setdefault("rom_limit_source", "Unity FullUpperLimbRomProfile software bounds; not clinical ROM")
        result[side] = custom
    return result


def _frame_value(frame: Mapping, snake_name: str, unity_name: str, required: bool = True):
    if snake_name in frame:
        return frame[snake_name]
    if unity_name in frame:
        return frame[unity_name]
    if required:
        raise WristRefusal("MISSING_FRAME_FIELD", "{} / {} is required".format(snake_name, unity_name))
    return None


def _source_tag(value) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        if value not in SOURCE_ENUM:
            raise WristRefusal("INVALID_SOURCE", "unknown AuthorizedHandInputSource value {}".format(value))
        return SOURCE_ENUM[value]
    tag = str(value).split(".")[-1].strip().upper()
    if tag not in SOURCE_TAGS:
        raise WristRefusal("INVALID_SOURCE", "unsupported source tag {!r}".format(value))
    return tag


def _metadata(frame: Mapping) -> Dict:
    side = _frame_value(frame, "side", "Side")
    if isinstance(side, bool):
        raise WristRefusal("INVALID_SIDE", "boolean is not a hand side")
    if side == 1:
        side = "Left"
    elif side == 2:
        side = "Right"
    if side not in SIDE_SIGN:
        raise WristRefusal("INVALID_SIDE", "frame side must be Left or Right")
    source = _source_tag(_frame_value(frame, "source", "Source"))
    source_id = _frame_value(frame, "source_id", "SourceId")
    if not isinstance(source_id, str) or not source_id.strip():
        raise WristRefusal("INVALID_SOURCE_ID", "SourceId must be non-empty")
    epoch = _frame_value(frame, "epoch", "Epoch")
    revision = _frame_value(frame, "revision", "Revision")
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        raise WristRefusal("INVALID_EPOCH", "Epoch must be a non-negative integer")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise WristRefusal("INVALID_REVISION", "Revision must be a non-negative integer")
    timestamp = _finite_float(_frame_value(frame, "timestamp_s", "TimestampS"), "TimestampS")
    return {"side": side, "source_tag": source, "source_id": source_id,
            "source_epoch": epoch, "revision": revision, "timestamp_s": timestamp}


def _aligned_forearm_metadata(reference: Mapping, wrist_meta: Mapping,
                              alignment_tolerance_s: float) -> Dict:
    """Validate the forearm sample belongs to the same wrist-frame identity.

    Timestamp proximity alone is insufficient across source switches or epoch
    resets. A separate tracker must first be explicitly mapped into the same
    source identity and tracking-origin frame before this reference combines it.
    """
    raw_side = _frame_value(reference, "side", "Side", required=False)
    if raw_side is None:
        raise WristRefusal("MISSING_FOREARM_METADATA", "forearm reference requires side")
    if isinstance(raw_side, bool):
        raise WristRefusal("INVALID_FOREARM_SIDE", "boolean is not a hand side")
    if raw_side == 1:
        raw_side = "Left"
    elif raw_side == 2:
        raw_side = "Right"
    if raw_side not in SIDE_SIGN:
        raise WristRefusal("INVALID_FOREARM_SIDE", "forearm side must be Left or Right")
    if raw_side != wrist_meta["side"]:
        raise WristRefusal("FOREARM_SIDE_MISMATCH", "forearm and wrist sides differ")

    source_value = _frame_value(reference, "source", "Source", required=False)
    if source_value is None:
        raise WristRefusal("MISSING_FOREARM_METADATA", "forearm reference requires source")
    source = _source_tag(source_value)
    if source != wrist_meta["source_tag"]:
        raise WristRefusal("FOREARM_SOURCE_MISMATCH", "forearm and wrist source tags differ")

    source_id = _frame_value(reference, "source_id", "SourceId", required=False)
    if not isinstance(source_id, str) or not source_id.strip():
        raise WristRefusal("MISSING_FOREARM_METADATA", "forearm reference requires non-empty source_id")
    if source_id != wrist_meta["source_id"]:
        raise WristRefusal("FOREARM_SOURCE_ID_MISMATCH", "forearm and wrist source IDs differ")

    epoch = _frame_value(reference, "epoch", "Epoch", required=False)
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        raise WristRefusal("INVALID_FOREARM_EPOCH", "forearm Epoch must be a non-negative integer")
    if epoch != wrist_meta["source_epoch"]:
        raise WristRefusal("FOREARM_EPOCH_MISMATCH", "forearm and wrist epochs differ")

    revision = _frame_value(reference, "revision", "Revision", required=False)
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise WristRefusal("INVALID_FOREARM_REVISION", "forearm Revision must be a non-negative integer")
    if revision != wrist_meta["revision"]:
        raise WristRefusal("FOREARM_REVISION_MISMATCH", "forearm and wrist revisions differ")

    timestamp_value = _frame_value(reference, "timestamp_s", "TimestampS", required=False)
    if timestamp_value is None:
        raise WristRefusal("MISSING_FOREARM_METADATA", "forearm reference requires timestamp_s")
    timestamp = _finite_float(timestamp_value, "forearm_reference.timestamp_s")
    time_error = abs(timestamp - wrist_meta["timestamp_s"])
    if time_error > alignment_tolerance_s:
        raise WristRefusal(
            "FOREARM_TIME_MISMATCH",
            "forearm/wrist differ by {:.9g} s (limit {:.9g} s)".format(
                time_error, alignment_tolerance_s),
        )
    return {
        "side": raw_side,
        "source_tag": source,
        "source_id": source_id,
        "source_epoch": epoch,
        "revision": revision,
        "timestamp_s": timestamp,
        "time_error_s": time_error,
    }


class WristForearmReference:
    """Pure two-sided orientation decomposition; one result per input frame."""

    def __init__(self, calibrations: Optional[Mapping[str, Mapping]] = None,
                 forearm_alignment_tolerance_s: float = FOREARM_ALIGNMENT_TOLERANCE_S):
        raw = calibrations or laboratory_default_calibrations()
        if set(raw) != {"Left", "Right"}:
            raise WristRefusal("MISSING_SIDE_CALIBRATION", "calibrations must include Left and Right")
        tolerance = _finite_float(forearm_alignment_tolerance_s, "forearm alignment tolerance")
        if tolerance < 0.0:
            raise WristRefusal("INVALID_TIME_TOLERANCE", "time tolerance must be non-negative")
        self.forearm_alignment_tolerance_s = tolerance
        self._calibrations = {side: _make_calibration(side, raw[side]) for side in ("Left", "Right")}

    @classmethod
    def laboratory_default(cls, neutral_by_side: Optional[Mapping[str, Mapping]] = None,
                           forearm_alignment_tolerance_s: float = FOREARM_ALIGNMENT_TOLERANCE_S):
        return cls(laboratory_default_calibrations(neutral_by_side), forearm_alignment_tolerance_s)

    @property
    def calibrations(self) -> Dict[str, SideCalibration]:
        return dict(self._calibrations)

    def reset_neutral(self, side: str, neutral_forearm_rotation_xyzw: Sequence[float],
                      neutral_wrist_rotation_xyzw: Sequence[float]) -> None:
        """Replace one side's neutral orientations; axes/limits remain unchanged."""
        if side not in SIDE_SIGN:
            raise WristRefusal("INVALID_SIDE", "side must be Left or Right")
        old = self._calibrations[side]
        data = {
            "side": side,
            "neutral_forearm_rotation_xyzw": neutral_forearm_rotation_xyzw,
            "neutral_wrist_rotation_xyzw": neutral_wrist_rotation_xyzw,
            "forearm_long_axis_local": old.forearm_long_axis_local,
            "wrist_flexion_axis_local": old.wrist_flexion_axis_local,
            "wrist_deviation_axis_local": old.wrist_deviation_axis_local,
            "forearm_pronation_side_sign": old.forearm_pronation_side_sign,
            "rom_limits_rad": old.rom_limits_rad,
            "rom_limit_source": old.rom_limit_source,
        }
        self._calibrations[side] = _make_calibration(side, data)

    def analyze(self, frame: Mapping, forearm_reference: Optional[Mapping] = None) -> Dict:
        if not isinstance(frame, Mapping):
            raise WristRefusal("INVALID_FRAME", "frame must be a field mapping")
        meta = _metadata(frame)
        side = meta["side"]
        calibration = self._calibrations[side]
        has_wrist = _frame_value(frame, "has_wrist", "HasWrist")
        if not isinstance(has_wrist, bool) or not has_wrist:
            raise WristRefusal("MISSING_WRIST_POSE", "HasWrist must be true to decompose orientation")
        wrist_position = _vector3(_frame_value(frame, "wrist_position_m", "WristPositionM"), "WristPositionM")
        wrist_rotation = _quaternion(_frame_value(frame, "wrist_rotation_xyzw", "WristRotationXyzw"), "WristRotationXyzw")

        neutral_forearm = calibration.neutral_forearm_rotation_wxyz
        neutral_wrist = calibration.neutral_wrist_rotation_wxyz
        neutral_relative = _multiply(_inverse(neutral_forearm), neutral_wrist)
        forearm_present = forearm_reference is not None
        if forearm_present:
            if not isinstance(forearm_reference, Mapping):
                raise WristRefusal("INVALID_FOREARM_REFERENCE", "forearm_reference must be a field mapping")
            forearm_meta = _aligned_forearm_metadata(
                forearm_reference, meta, self.forearm_alignment_tolerance_s)
            forearm_rotation_value = _frame_value(
                forearm_reference, "rotation_xyzw", "RotationXyzw")
            forearm_rotation = _quaternion(forearm_rotation_value, "forearm_reference.rotation_xyzw")
            forearm_source = forearm_meta["source_tag"]
            forearm_delta = _multiply(_inverse(neutral_forearm), forearm_rotation)
            forearm_swing, forearm_twist, forearm_roundtrip = _swing_twist_wxyz(
                forearm_delta, calibration.forearm_long_axis_local, "forearm_delta")
            raw_pronation = _signed_twist_angle(forearm_twist, calibration.forearm_long_axis_local)
            pronation = raw_pronation * calibration.forearm_pronation_side_sign
            current_relative = _multiply(_inverse(forearm_rotation), wrist_rotation)
            wrist_delta = _multiply(_inverse(neutral_relative), current_relative)
            forearm_residual_source = "FOREARM_REFERENCE_INPUT"
            forearm_observability = "INPUT_ORIENTATION_AVAILABLE"
            aligned_forearm_time = forearm_meta["timestamp_s"]
            forearm_time_error = forearm_meta["time_error_s"]
        else:
            # The public R20 frame contains HasWrist/WristRotation but no
            # forearm transform. Estimate a forearm-twist component from wrist
            # motion only, preserving the explicit non-measured provenance.
            total_delta = _multiply(_inverse(neutral_wrist), wrist_rotation)
            forearm_axis_in_neutral_wrist = rk.quat_rotate(
                _inverse(neutral_relative), calibration.forearm_long_axis_local)
            forearm_swing, forearm_twist, forearm_roundtrip = _swing_twist_wxyz(
                total_delta, forearm_axis_in_neutral_wrist, "wrist_only_forearm_estimate")
            raw_pronation = _signed_twist_angle(forearm_twist, forearm_axis_in_neutral_wrist)
            pronation = raw_pronation * calibration.forearm_pronation_side_sign
            wrist_delta = forearm_swing
            forearm_source = None
            forearm_residual_source = "SOFTWARE_REFERENCE_ESTIMATE"
            forearm_observability = "NOT_OBSERVED_FROM_AUTHORIZED_HAND_INPUT_FRAME"
            aligned_forearm_time = None
            forearm_meta = None
            forearm_time_error = None

        # Existing Unity FK composes wrist motion as qFlex * qDeviation.
        # With calibrated orthogonal local axes, extracting the rightmost
        # deviation twist first recovers that exact order without Euler angles.
        _, deviation_twist, deviation_extract_error = _swing_twist_wxyz(
            wrist_delta, calibration.wrist_deviation_axis_local, "wrist_deviation")
        wrist_without_deviation = _multiply(wrist_delta, _inverse(deviation_twist))
        _, flexion_twist, flexion_extract_error = _swing_twist_wxyz(
            wrist_without_deviation, calibration.wrist_flexion_axis_local, "wrist_flexion")
        deviation = _signed_twist_angle(deviation_twist, calibration.wrist_deviation_axis_local)
        flexion = _signed_twist_angle(flexion_twist, calibration.wrist_flexion_axis_local)
        reconstructed_wrist_delta = _multiply(flexion_twist, deviation_twist)
        wrist_roundtrip = _geodesic_error_rad(wrist_delta, reconstructed_wrist_delta)
        wrist_residual = _multiply(wrist_delta, _inverse(reconstructed_wrist_delta))

        components = {
            "forearm_pronation": pronation,
            "wrist_flexion": flexion,
            "wrist_deviation": deviation,
        }
        violations = []
        for name, value in components.items():
            low, high = calibration.rom_limits_rad[name]
            if value < low - 1e-12 or value > high + 1e-12:
                violations.append({"component": name, "value_rad": value,
                                   "limit_rad": [low, high],
                                   "excess_rad": max(low - value, value - high, 0.0)})
        status = "VALID" if not violations else "REFUSED"
        invalid_reason = None if not violations else "JOINT_LIMIT_EXCEEDED"

        if forearm_present:
            reconstructed_forearm_delta = _multiply(forearm_swing, forearm_twist)
            forearm_roundtrip = _geodesic_error_rad(forearm_delta, reconstructed_forearm_delta)
            reconstructed_forearm = _multiply(neutral_forearm, reconstructed_forearm_delta)
            reconstructed_relative = _multiply(neutral_relative, reconstructed_wrist_delta)
            reconstructed_wrist = _multiply(reconstructed_forearm, reconstructed_relative)
            composition_error = _geodesic_error_rad(wrist_rotation, reconstructed_wrist)
        else:
            forearm_roundtrip = forearm_roundtrip
            composition_error = None

        return {
            "schema_version": SCHEMA_VERSION,
            "status": status,
            "invalid_reason": invalid_reason,
            **meta,
            "timestamp_unit": "s",
            "position_unit": "m",
            "angle_unit": "rad",
            "coordinate_frame": "Unity tracking-origin coordinates; WristPositionM and WristRotationXyzw copied as spatial pose",
            "spatial_wrist_pose": {
                "position_m": wrist_position,
                "rotation_xyzw": _to_xyzw(wrist_rotation),
                "has_wrist": True,
            },
            "forearm_reference": {
                "present": forearm_present,
                "source_tag": forearm_source,
                "source_id": forearm_meta["source_id"] if forearm_meta else None,
                "source_epoch": forearm_meta["source_epoch"] if forearm_meta else None,
                "revision": forearm_meta["revision"] if forearm_meta else None,
                "side": forearm_meta["side"] if forearm_meta else None,
                "timestamp_s": aligned_forearm_time,
                "alignment_error_s": forearm_time_error,
                "alignment_tolerance_s": self.forearm_alignment_tolerance_s,
                "observability": forearm_observability,
                "pronation_provenance": forearm_residual_source,
            },
            "component_provenance": {
                name: ("SEPARATE_FOREARM_AND_WRIST_INPUTS" if forearm_present
                       else "SOFTWARE_REFERENCE_ESTIMATE_FROM_WRIST_ONLY")
                for name in ANGLE_NAMES
            },
            "components_rad": components,
            "component_limits_rad": {name: list(calibration.rom_limits_rad[name]) for name in ANGLE_NAMES},
            "rom_limit_source": calibration.rom_limit_source,
            "joint_limit_violations": violations,
            "orientation_swing_residual_xyzw": _to_xyzw(forearm_swing),
            "orientation_swing_residual_frame": "FOREARM" if forearm_present else "NEUTRAL_WRIST_ESTIMATE",
            "wrist_rotation_residual_xyzw": _to_xyzw(wrist_residual),
            "residual_angles_rad": {
                "forearm_swing": _geodesic_error_rad(rk.IDENTITY_QUAT, forearm_swing),
                "wrist_component_fit": wrist_roundtrip,
                "wrist_deviation_extraction": deviation_extract_error,
                "wrist_flexion_extraction": flexion_extract_error,
                "forearm_decomposition": forearm_roundtrip,
                "spatial_composition": composition_error,
            },
            "decomposition_order": "forearm q = swing * pronation_twist; wrist delta = flexion_twist * deviation_twist",
            "side_signs": {"forearm_pronation": calibration.forearm_pronation_side_sign,
                           "wrist_flexion_axis_local": calibration.wrist_flexion_axis_local,
                           "wrist_deviation_axis_local": calibration.wrist_deviation_axis_local},
            "q_minus_q_equivalence": "rotation errors use shortest geodesic; q and -q are equivalent as whole rotations",
        }


def _quaternion_for_angles(calibration: SideCalibration, forearm_pronation_rad: float,
                           wrist_flexion_rad: float, wrist_deviation_rad: float):
    qf0 = calibration.neutral_forearm_rotation_wxyz
    qw0 = calibration.neutral_wrist_rotation_wxyz
    relative_neutral = _multiply(_inverse(qf0), qw0)
    q_pronation = _axis_angle(
        calibration.forearm_long_axis_local,
        forearm_pronation_rad * calibration.forearm_pronation_side_sign,
    )
    qf = _multiply(qf0, q_pronation)
    q_flex = _axis_angle(calibration.wrist_flexion_axis_local, wrist_flexion_rad)
    q_deviation = _axis_angle(calibration.wrist_deviation_axis_local, wrist_deviation_rad)
    q_relative = _multiply(_multiply(relative_neutral, q_flex), q_deviation)
    return _multiply(qf, q_relative), qf


def _sample_frame(side: str, source: str, sample_id: str, timestamp_s: float,
                  wrist_rotation: Quat, epoch: int = 1, revision: int = 1):
    return {
        "side": side,
        "source": source,
        "source_id": "ds-h06-110-" + sample_id,
        "epoch": epoch,
        "revision": revision,
        "timestamp_s": timestamp_s,
        "has_wrist": True,
        "wrist_position_m": (0.31, 0.52, 0.18),
        "wrist_rotation_xyzw": _to_xyzw(wrist_rotation),
    }


def _forearm_reference_for_frame(frame: Mapping, rotation_xyzw: Sequence[float]) -> Dict:
    """Build an explicitly identity-aligned forearm sample for software fixtures."""
    return {
        "rotation_xyzw": tuple(rotation_xyzw),
        "side": frame["side"],
        "source": frame["source"],
        "source_id": frame["source_id"],
        "epoch": frame["epoch"],
        "revision": frame["revision"],
        "timestamp_s": frame["timestamp_s"],
    }


def generate_reference() -> Dict:
    oracle = WristForearmReference.laboratory_default()
    samples = []
    target = {"forearm_pronation": math.radians(20.0),
              "wrist_flexion": math.radians(15.0),
              "wrist_deviation": math.radians(-10.0)}
    cases = (
        ("neutral", 0.0, 0.0, 0.0),
        ("isolated_flexion", 0.0, math.radians(20.0), 0.0),
        ("isolated_deviation", 0.0, 0.0, math.radians(12.0)),
        ("isolated_pronation", math.radians(25.0), 0.0, 0.0),
        ("combined", target["forearm_pronation"], target["wrist_flexion"], target["wrist_deviation"]),
    )
    for side in ("Left", "Right"):
        calibration = oracle.calibrations[side]
        for index, (name, pronation, flexion, deviation) in enumerate(cases):
            wrist_q, forearm_q = _quaternion_for_angles(calibration, pronation, flexion, deviation)
            frame = _sample_frame(side, "REPLAY", name, float(index), wrist_q,
                                  epoch=1, revision=index + 1)
            result = oracle.analyze(
                frame, _forearm_reference_for_frame(frame, _to_xyzw(forearm_q)))
            result["sample_id"] = name
            result["expected_components_rad"] = {
                "forearm_pronation": pronation,
                "wrist_flexion": flexion,
                "wrist_deviation": deviation,
            }
            result["component_error_rad"] = {
                component: result["components_rad"][component] - expected
                for component, expected in result["expected_components_rad"].items()
            }
            samples.append(result)

        for step in range(5):
            alpha = step / 4.0
            values = {name: target[name] * alpha for name in ANGLE_NAMES}
            wrist_q, forearm_q = _quaternion_for_angles(
                calibration, values["forearm_pronation"],
                values["wrist_flexion"], values["wrist_deviation"])
            sample_time = 5.0 + step * 0.25
            frame = _sample_frame(side, "REPLAY", "continuous_combined", sample_time,
                                  wrist_q, epoch=2, revision=step + 1)
            result = oracle.analyze(
                frame, _forearm_reference_for_frame(frame, _to_xyzw(forearm_q)))
            result["sample_id"] = "continuous_combined_{:02d}".format(step)
            result["trajectory_id"] = "{}-combined-0-to-target".format(side.lower())
            result["trajectory_alpha"] = alpha
            result["expected_components_rad"] = values
            result["component_error_rad"] = {
                component: result["components_rad"][component] - expected
                for component, expected in values.items()
            }
            samples.append(result)

        # AuthorizedHandInputFrame has no forearm orientation field. Keep this
        # sample explicitly estimated to make that observability limit visible.
        wrist_q, _ = _quaternion_for_angles(calibration, math.radians(15.0), 0.0, 0.0)
        missing_frame = _sample_frame(side, "MANUAL", "wrist_only_pronation_estimate", 10.0, wrist_q,
                                      epoch=3, revision=1)
        estimated = oracle.analyze(missing_frame)
        estimated["sample_id"] = "wrist_only_pronation_estimate"
        samples.append(estimated)

        # Source switch is a metadata transition only; this pure reference does
        # not arbitrate authority or rewrite the caller's epoch.
        switch_q, switch_f = _quaternion_for_angles(
            calibration, math.radians(5.0), math.radians(3.0), math.radians(-2.0))
        switched_frame = _sample_frame(side, "INFERENCE", "source_switch", 11.0,
                                       switch_q, epoch=4, revision=1)
        switched = oracle.analyze(
            switched_frame, _forearm_reference_for_frame(switched_frame, _to_xyzw(switch_f)))
        switched["sample_id"] = "source_switch"
        switched["previous_source_tag"] = "MANUAL"
        switched["previous_epoch"] = 3
        samples.append(switched)

        reset_forearm = _multiply(
            calibration.neutral_forearm_rotation_wxyz,
            _axis_angle(calibration.forearm_long_axis_local,
                        math.radians(5.0) * calibration.forearm_pronation_side_sign),
        )
        reset_relative = _multiply(
            _inverse(calibration.neutral_forearm_rotation_wxyz),
            calibration.neutral_wrist_rotation_wxyz,
        )
        reset_wrist = _multiply(reset_forearm, reset_relative)
        oracle.reset_neutral(side, _to_xyzw(reset_forearm), _to_xyzw(reset_wrist))
        reset_frame = _sample_frame(side, "REPLAY", "neutral_reset", 30.0,
                                    reset_wrist, epoch=5, revision=1)
        reset_result = oracle.analyze(
            reset_frame, _forearm_reference_for_frame(reset_frame, _to_xyzw(reset_forearm)))
        reset_result["sample_id"] = "neutral_reset_roundtrip"
        samples.append(reset_result)

    return {
        "schema_version": SCHEMA_VERSION,
        "measurement_level": "SOFTWARE_REFERENCE_SYNTHETIC_FIXTURE",
        "source_type": "DETERMINISTIC_QUATERNION_REFERENCE",
        "source_contract": R20_AUTHORIZED_FRAME_SOURCE,
        "composition_source": UPPER_LIMB_COMPOSITION_SOURCE,
        "coordinates": {"rotation": "Unity XYZW", "position": "tracking-origin metres",
                        "angles": "radians", "time": "seconds"},
        "limits": "Unity full software controller profile defaults; not human ROM or clinical limits",
        "forearm_alignment_tolerance_s": FOREARM_ALIGNMENT_TOLERANCE_S,
        "samples": samples,
    }


def _normalise_json(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite value reached JSON output")
        value = round(value, 12)
        return 0.0 if value == 0.0 else value
    if isinstance(value, tuple):
        return [_normalise_json(item) for item in value]
    if isinstance(value, list):
        return [_normalise_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _normalise_json(item) for key, item in value.items()}
    return value


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(_HERE / "results" / "DS-H06-110.json"))
    args = parser.parse_args(argv)
    output = Path(args.out)
    result = _normalise_json(generate_reference())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, sort_keys=True, ensure_ascii=False,
                                 indent=2, allow_nan=False) + "\n",
                      encoding="utf-8", newline="\n")
    print(json.dumps({"status": "OK", "out": str(output)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
