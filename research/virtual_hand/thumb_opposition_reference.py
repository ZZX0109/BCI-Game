#!/usr/bin/env python3
"""Deterministic thumb-opposition reference built from the pinned Elena export.

This task adapter reuses ``reference_kinematics.HandKinematicModel`` and the
accepted ``constrained_ik.ConstrainedIKSolver``.  It adds no second FK/IK
implementation and does not modify Unity assets or the 20-channel mapping.
All reported values are an offline software reference, never device or human
measurements.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import constrained_ik as ik  # noqa: E402
import reference_kinematics as rk  # noqa: E402

SCHEMA_VERSION = "neuralife.thumb-opposition-reference/1.0.0"
ASSET_EXPORT_COMMIT = "da3b8b1d9bf2d7072ac131aae679d4afa9d009d6"
TARGET_TIPS = ("IndexTip", "MiddleTip", "RingTip", "LittleTip")
THUMB_JOINTS = frozenset((rk.JOINT_INDEX["ThumbMetacarpal"],
                          rk.JOINT_INDEX["ThumbProximal"],
                          rk.JOINT_INDEX["ThumbDistal"]))
TIP_DIGITS = ("ThumbTip",) + TARGET_TIPS
POSITION_TOLERANCE_M = 1e-7
ZERO_EDGE_EPSILON_M = 1e-12
TARGET_TOLERANCE_M = 0.01
SOLVER_TOLERANCE_M = 1e-5

# These are the hashes recorded by the pinned export's manifest.  Pinning the
# raw files avoids silently accepting a different Elena export or mapping.
EXPECTED_EXPORT_SHA256 = {
    "Elena_Left_Skeleton.json": "389b3ab44648d5131cd6f8834992a308d8775127ce5ec8a056f2e81ccff48e07",
    "Elena_Right_Skeleton.json": "e890efa3d6c0b9ed3ba7b3784fe5c07e9ade2fc3499164f9ae07dc7016c523e9",
    "Elena_Rig_Mapping.csv": "c10d21ed42710d5a0d6e53264aa7ac034a26b82dbbc606bce6165dbffca4cbd5",
}
EXPECTED_PREFAB_GUID = {
    "Left": "714ae2fc76729e34b82899778196734d",
    "Right": "eb7b1c39537c77148bc2751297aee97d",
}

Vec3 = Tuple[float, float, float]
Quat = Tuple[float, float, float, float]


class ReferenceRefusal(ValueError):
    """Typed refusal: ``code`` is stable enough for a consuming tool to gate."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass
class ElenaHandModel:
    side: str
    model: rk.HandKinematicModel
    bone_offsets_m: Dict[int, Vec3]
    neutral_positions_m: Dict[int, Vec3]
    neutral_rotations: Dict[int, Quat]
    joint_paths: Dict[int, str]
    asset_sha256: Dict[str, str]
    topology_differences: List[Dict[str, str]]
    neutral_pose_rad: List[float]
    joint_limits_rad: List[Tuple[float, float]]

    def fk(self, params_rad: Sequence[float]):
        rotations = self.model.rotations_from_params(params_rad)
        return rk.forward_kinematics(
            self.model,
            root_position=(0.0, 0.0, 0.0),
            root_rotation=rk.IDENTITY_QUAT,
            joint_rotations=rotations,
            bone_offsets=self.bone_offsets_m,
            handedness=self.side.lower(),
        )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _vec3(value, label: str) -> Vec3:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ReferenceRefusal("MALFORMED_ASSET", "{} must have 3 components".format(label))
    result = tuple(float(v) for v in value)
    if not all(math.isfinite(v) for v in result):
        raise ReferenceRefusal("NONFINITE_ASSET", "{} contains a non-finite component".format(label))
    return result  # type: ignore[return-value]


def _quat(value, label: str) -> Quat:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ReferenceRefusal("MALFORMED_ASSET", "{} must be XYZW".format(label))
    raw_xyzw = tuple(float(v) for v in value)
    if not all(math.isfinite(v) for v in raw_xyzw):
        raise ReferenceRefusal("NONFINITE_ASSET", "{} contains a non-finite component".format(label))
    if rk.quat_norm(raw_xyzw) <= 1e-12:
        raise ReferenceRefusal("INVALID_QUATERNION", "{} has zero norm".format(label))
    # Elena JSON follows Unity XYZW. reference_kinematics stores WXYZ, so
    # convert at this boundary instead of letting an ordering bug alter axes.
    x, y, z, w = raw_xyzw
    return rk.quat_normalize((w, x, y, z))


def _distance(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _add(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return tuple(float(x) + float(y) for x, y in zip(a, b))  # type: ignore[return-value]


def _scale(a: Sequence[float], value: float) -> Vec3:
    return tuple(float(x) * value for x in a)  # type: ignore[return-value]


def _interpolate(a: Sequence[float], b: Sequence[float], alpha: float) -> Vec3:
    return _add(_scale(a, 1.0 - alpha), _scale(b, alpha))


def _expected_joint_name(joint_id: int) -> Optional[str]:
    return next((name for name, index in rk.JOINT_INDEX.items() if index == joint_id), None)


def _map_joint_rows(side: str, rows: Iterable[Mapping[str, str]],
                    bones_by_path: Mapping[str, Mapping]) -> Dict[int, Mapping]:
    found: Dict[int, Mapping] = {}
    for row in rows:
        if row.get("HandSide") != side:
            continue
        joint_text = row.get("JointId", "")
        try:
            joint_text_id, mapped_name = joint_text.split(":", 1)
            joint_id = int(joint_text_id)
        except (ValueError, TypeError):
            continue
        if joint_id == 0:
            continue
        expected_name = _expected_joint_name(joint_id)
        if expected_name is None or mapped_name != expected_name:
            raise ReferenceRefusal("JOINT_ID_MISMATCH", "{} maps to unexpected joint {!r}".format(joint_text, expected_name))
        path = row.get("BonePath", "")
        if path not in bones_by_path:
            raise ReferenceRefusal("UNMAPPED_JOINT", "{} path is absent from the skeleton export".format(joint_text))
        confidence = row.get("ConfidenceOrStatus", "")
        if "UNMAPPED" in confidence.upper() or "AMBIGUOUS" in confidence.upper():
            raise ReferenceRefusal("UNMAPPED_JOINT", "{} is marked {}".format(joint_text, confidence))
        bone = bones_by_path[path]
        parent_path = row.get("ParentPath", "") or None
        if parent_path != bone.get("ParentPath"):
            raise ReferenceRefusal("PARENT_PATH_MISMATCH", "{} mapping parent disagrees with skeleton".format(joint_text))
        previous = found.get(joint_id)
        if previous is not None:
            if previous.get("BonePath") != path or previous.get("ParentPath") != row.get("ParentPath"):
                raise ReferenceRefusal("AMBIGUOUS_JOINT_MAPPING", "{} maps to multiple paths".format(joint_text))
        else:
            found[joint_id] = row

    missing = ["{}:{}".format(i, _expected_joint_name(i))
               for i in range(1, rk.JOINT_COUNT) if i not in found]
    if missing:
        raise ReferenceRefusal("UNMAPPED_JOINT", "missing explicit joint rows: {}".format(", ".join(missing)))
    return found


def _joint_limits(specs: Sequence[rk.DofSpec], overrides: Optional[Mapping[str, Sequence[float]]]):
    allowed = {spec.name for spec in specs}
    overrides = overrides or {}
    unknown = sorted(set(overrides) - allowed)
    if unknown:
        raise ReferenceRefusal("UNKNOWN_JOINT_LIMIT", "unknown thumb DOF limits: {}".format(unknown))
    bounds: List[Tuple[float, float]] = []
    clean_specs: List[rk.DofSpec] = []
    for spec in specs:
        raw = overrides.get(spec.name, spec.bounds_rad)
        if raw is None or len(raw) != 2:
            raise ReferenceRefusal("INVALID_JOINT_LIMIT", "{} requires [min,max] radians".format(spec.name))
        lo, hi = float(raw[0]), float(raw[1])
        if not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi:
            raise ReferenceRefusal("INVALID_JOINT_LIMIT", "{} limits must be finite and increasing".format(spec.name))
        bounds.append((lo, hi))
        clean_specs.append(rk.DofSpec(spec.joint, spec.axis, spec.name, (lo, hi)))
    return clean_specs, bounds


def _build_hand_model(side: str, skeleton: Mapping, mapping_rows: Sequence[Mapping[str, str]],
                      asset_sha256: Mapping[str, str],
                      joint_limits_rad: Optional[Mapping[str, Sequence[float]]] = None,
                      neutral_pose_rad: Optional[Mapping[str, float]] = None) -> ElenaHandModel:
    if side not in ("Left", "Right"):
        raise ReferenceRefusal("INVALID_HAND_SIDE", "side must be Left or Right")
    if skeleton.get("hand_side") != side:
        raise ReferenceRefusal("SIDE_IDENTITY_MISMATCH", "skeleton says {!r}, requested {!r}".format(skeleton.get("hand_side"), side))
    if skeleton.get("prefab_guid") != EXPECTED_PREFAB_GUID[side]:
        raise ReferenceRefusal("ASSET_IDENTITY_MISMATCH", "unexpected {} prefab GUID".format(side))
    bones = skeleton.get("bones")
    if not isinstance(bones, list) or not bones:
        raise ReferenceRefusal("MALFORMED_ASSET", "skeleton bones must be a non-empty list")
    by_path: Dict[str, Mapping] = {}
    for bone in bones:
        path = bone.get("FullPath")
        if not isinstance(path, str) or path in by_path:
            raise ReferenceRefusal("AMBIGUOUS_SKELETON_PATH", "skeleton paths must be unique strings")
        by_path[path] = bone
    if "." not in by_path:
        raise ReferenceRefusal("MALFORMED_ASSET", "prefab root path '.' is missing")
    root_scale = _vec3(by_path["."]["LocalScale"], "root.LocalScale")
    if (side == "Left" and root_scale[0] >= 0.0) or (side == "Right" and root_scale[0] <= 0.0):
        raise ReferenceRefusal("ASSET_IDENTITY_MISMATCH", "root X scale sign contradicts the declared hand side")

    mapped = _map_joint_rows(side, mapping_rows, by_path)
    paths = {joint_id: str(row["BonePath"]) for joint_id, row in mapped.items()}
    path_to_joint = {path: joint_id for joint_id, path in paths.items()}
    topology_differences: List[Dict[str, str]] = []

    # The pinned rig stores ThumbMetacarpal under Wrist; the 26-joint reference
    # graph stores it under Palm. Both exported pivots coincide at bind pose.
    # We explicitly permit this measured structural difference and reconstruct
    # offsets in the reference graph; any other topology divergence is refused.
    allowed_parent_override = {rk.JOINT_INDEX["ThumbMetacarpal"]: rk.JOINT_INDEX["Wrist"]}
    for joint_id, row in mapped.items():
        expected_parent = rk.JOINT_PARENT.get(joint_id)
        actual_parent_path = row.get("ParentPath") or None
        actual_parent_id = path_to_joint.get(actual_parent_path) if actual_parent_path else None
        if expected_parent is None:
            continue
        if actual_parent_id != expected_parent:
            if allowed_parent_override.get(joint_id) != actual_parent_id:
                raise ReferenceRefusal("SKELETON_TOPOLOGY_MISMATCH", "{} parent id {} != expected {}".format(_expected_joint_name(joint_id), actual_parent_id, expected_parent))
            parent_path = paths[expected_parent]
            joint_bone = by_path[paths[joint_id]]
            parent_bone = by_path[parent_path]
            p_child = _vec3(joint_bone["WorldPosition"], paths[joint_id] + ".WorldPosition")
            p_parent = _vec3(parent_bone["WorldPosition"], parent_path + ".WorldPosition")
            if _distance(p_child, p_parent) > POSITION_TOLERANCE_M:
                raise ReferenceRefusal("SKELETON_TOPOLOGY_MISMATCH", "thumb base/palm pivots no longer coincide")
            topology_differences.append({
                "joint": _expected_joint_name(joint_id) or str(joint_id),
                "asset_parent": _expected_joint_name(actual_parent_id) or str(actual_parent_id),
                "reference_parent": _expected_joint_name(expected_parent) or str(expected_parent),
                "handling": "verified coincident bind pivots; reconstructed reference edge from measured asset transforms",
            })

    root_id = rk.ROOT_JOINT
    root_path = paths[root_id]
    root_bone = by_path[root_path]
    root_world_position = _vec3(root_bone["WorldPosition"], root_path + ".WorldPosition")
    root_world_rotation = _quat(root_bone["WorldRotation"], root_path + ".WorldRotation")
    inverse_root_rotation = rk.quat_conjugate(root_world_rotation)
    neutral_positions: Dict[int, Vec3] = {root_id: (0.0, 0.0, 0.0)}
    neutral_rotations: Dict[int, Quat] = {root_id: rk.IDENTITY_QUAT}
    for joint_id, path in paths.items():
        if joint_id == root_id:
            continue
        bone = by_path[path]
        world_position = _vec3(bone["WorldPosition"], path + ".WorldPosition")
        world_rotation = _quat(bone["WorldRotation"], path + ".WorldRotation")
        neutral_positions[joint_id] = rk.quat_rotate(
            inverse_root_rotation,
            tuple(world_position[i] - root_world_position[i] for i in range(3)),
        )
        neutral_rotations[joint_id] = rk.quat_normalize(rk.quat_mul(inverse_root_rotation, world_rotation))

    offsets: Dict[int, Vec3] = {}
    rest_rotations: Dict[int, Quat] = {}
    for joint_id, parent_id in rk.JOINT_PARENT.items():
        if parent_id is None:
            continue
        if joint_id not in neutral_positions or parent_id not in neutral_positions:
            raise ReferenceRefusal("UNMAPPED_JOINT", "joint {} or its parent is not mapped".format(joint_id))
        parent_inverse = rk.quat_conjugate(neutral_rotations[parent_id])
        delta = tuple(neutral_positions[joint_id][i] - neutral_positions[parent_id][i] for i in range(3))
        offsets[joint_id] = rk.quat_rotate(parent_inverse, delta)
        rest_rotations[joint_id] = rk.quat_normalize(rk.quat_mul(parent_inverse, neutral_rotations[joint_id]))

    # The measured ThumbMetacarpal and Palm pivots coincide exactly in this
    # export, while the shared FK validator requires every non-Palm edge to be
    # positive. Keep the measured pose unchanged to export precision by adding
    # a 1 pm solver epsilon and compensating the following edge in the thumb's
    # local frame. This is numerical regularization, not an anatomical length.
    thumb_meta = rk.JOINT_INDEX["ThumbMetacarpal"]
    thumb_proximal = rk.JOINT_INDEX["ThumbProximal"]
    if rk.vec_norm(offsets[thumb_meta]) <= 0.0:
        epsilon_parent = (ZERO_EDGE_EPSILON_M, 0.0, 0.0)
        offsets[thumb_meta] = epsilon_parent
        correction = rk.quat_rotate(rk.quat_conjugate(rest_rotations[thumb_meta]), epsilon_parent)
        offsets[thumb_proximal] = tuple(
            offsets[thumb_proximal][i] - correction[i] for i in range(3)
        )
        topology_differences.append({
            "joint": "ThumbMetacarpal",
            "handling": "1e-12 m numerical edge epsilon for existing FK positive-length invariant; compensated in ThumbProximal offset; not anatomical",
        })

    thumb_specs = [spec for spec in rk.default_dof_specs() if spec.joint in THUMB_JOINTS]
    thumb_specs, bounds = _joint_limits(thumb_specs, joint_limits_rad)
    model = rk.HandKinematicModel(
        bone_offsets=offsets,
        rest_rotations=rest_rotations,
        dof_specs=thumb_specs,
        name="elena-{}-thumb-opposition-reference".format(side.lower()),
    )

    neutral_pose_rad = neutral_pose_rad or {}
    unknown_pose = sorted(set(neutral_pose_rad) - {spec.name for spec in thumb_specs})
    if unknown_pose:
        raise ReferenceRefusal("UNKNOWN_NEUTRAL_DOF", "unknown neutral thumb DOFs: {}".format(unknown_pose))
    neutral_params = [float(neutral_pose_rad.get(spec.name, 0.0)) for spec in thumb_specs]
    if not all(math.isfinite(value) for value in neutral_params):
        raise ReferenceRefusal("NONFINITE_NEUTRAL_POSE", "neutral pose contains non-finite angles")
    violations = model.bounds_violations(neutral_params)
    if violations:
        raise ReferenceRefusal("NEUTRAL_POSE_OUT_OF_BOUNDS", "; ".join(violations))

    # A bind-pose round trip is mandatory: it catches unit, quaternion-order,
    # topology and left-root-reflection mistakes before any IK result is emitted.
    probe = model.rotations_from_params(neutral_params)
    neutral_fk = rk.forward_kinematics(model, joint_rotations=probe, bone_offsets=offsets,
                                      handedness=side.lower())
    for joint_id, expected_position in neutral_positions.items():
        actual_position = neutral_fk.position(joint_id)
        error = _distance(actual_position, expected_position)
        if error > POSITION_TOLERANCE_M:
            raise ReferenceRefusal("BIND_POSE_RECONSTRUCTION_FAILED", "{} error {:.9g} m".format(_expected_joint_name(joint_id), error))

    return ElenaHandModel(
        side=side, model=model, bone_offsets_m=offsets,
        neutral_positions_m=neutral_positions, neutral_rotations=neutral_rotations,
        joint_paths=paths, asset_sha256=dict(asset_sha256),
        topology_differences=topology_differences,
        neutral_pose_rad=neutral_params, joint_limits_rad=bounds,
    )


def load_pinned_hands(asset_root: os.PathLike,
                      joint_limits_rad: Optional[Mapping[str, Sequence[float]]] = None,
                      neutral_pose_rad: Optional[Mapping[str, float]] = None,
                      verify_pins: bool = True) -> Dict[str, ElenaHandModel]:
    root = Path(asset_root).expanduser().resolve()
    manifest_path = root / "Elena_AssetManifest.json"
    mapping_path = root / "Elena_Rig_Mapping.csv"
    if not manifest_path.is_file() or not mapping_path.is_file():
        raise ReferenceRefusal("ASSET_FILE_MISSING", "manifest or rig mapping is missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReferenceRefusal("MALFORMED_MANIFEST", str(exc)) from exc
    if manifest.get("schema") != "elena-asset-manifest/v1":
        raise ReferenceRefusal("ASSET_SCHEMA_MISMATCH", "unexpected Elena manifest schema")
    units = manifest.get("units", "")
    if "1 unit = 1 metre" not in units:
        raise ReferenceRefusal("UNIT_CONTRACT_MISMATCH", "asset manifest does not declare Unity unit = metre")
    if manifest.get("quaternion_order") != "x,y,z,w; original Unity value retained; q and -q are compared by abs(dot), never component sign rewriting.":
        raise ReferenceRefusal("QUATERNION_CONTRACT_MISMATCH", "unexpected quaternion convention")

    file_hashes: Dict[str, str] = {}
    for filename, expected_hash in EXPECTED_EXPORT_SHA256.items():
        path = root / filename
        if not path.is_file():
            raise ReferenceRefusal("ASSET_FILE_MISSING", "{} is missing".format(filename))
        digest = _sha256(path)
        manifest_digest = manifest.get("output_sha256", {}).get(filename)
        if manifest_digest != digest:
            raise ReferenceRefusal("MANIFEST_HASH_MISMATCH", "manifest digest differs for {}".format(filename))
        if verify_pins and digest != expected_hash:
            raise ReferenceRefusal("ASSET_HASH_MISMATCH", "{} does not match the pinned Elena export".format(filename))
        file_hashes[filename] = digest

    try:
        with mapping_path.open("r", newline="", encoding="utf-8-sig") as stream:
            mapping_rows = list(csv.DictReader(stream))
        skeletons = {
            side: json.loads((root / "Elena_{}_Skeleton.json".format(side)).read_text(encoding="utf-8"))
            for side in ("Left", "Right")
        }
    except (OSError, json.JSONDecodeError, csv.Error) as exc:
        raise ReferenceRefusal("MALFORMED_ASSET", str(exc)) from exc

    return {
        side: _build_hand_model(side, skeletons[side], mapping_rows,
                                {"Elena_{}_Skeleton.json".format(side): file_hashes["Elena_{}_Skeleton.json".format(side)],
                                 "Elena_Rig_Mapping.csv": file_hashes["Elena_Rig_Mapping.csv"]},
                                joint_limits_rad=joint_limits_rad,
                                neutral_pose_rad=neutral_pose_rad)
        for side in ("Left", "Right")
    }


def solve_thumb_target(hand: ElenaHandModel, target_position_m: Sequence[float],
                       initial_params_rad: Optional[Sequence[float]] = None) -> Dict:
    if not isinstance(target_position_m, (list, tuple)) or len(target_position_m) != 3:
        raise ReferenceRefusal("INVALID_TARGET", "target position must be a numeric XYZ sequence in metres")
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           for value in target_position_m):
        raise ReferenceRefusal("INVALID_TARGET", "target position components must be numbers, not booleans or strings")
    target = tuple(float(value) for value in target_position_m)
    if not all(math.isfinite(value) for value in target):
        raise ReferenceRefusal("INVALID_TARGET", "target position must be finite XYZ metres")
    solver = ik.ConstrainedIKSolver(
        model=hand.model,
        method=ik.METHOD_DLS,
        tolerance_m=SOLVER_TOLERANCE_M,
        max_iterations=400,
        bounds=hand.joint_limits_rad,
        bone_offsets=hand.bone_offsets_m,
    )
    seed = list(hand.neutral_pose_rad if initial_params_rad is None else initial_params_rad)
    result = solver.solve({"ThumbTip": target}, initial_params=seed)
    params = list(result.params_rad)
    fk = hand.fk(params)
    tip_position = fk.position("ThumbTip")
    separation = _distance(tip_position, target)
    violations = hand.model.bounds_violations(params)
    candidate_per_dof = {spec.name: params[i] for i, spec in enumerate(hand.model.dof_specs)}
    reachable = bool(result.converged and separation <= TARGET_TOLERANCE_M and not violations)
    certificate = getattr(result, "reach_certificate", {}) or {}
    tip_certificate = certificate.get("per_tip", {}).get("ThumbTip", {})
    return {
        "converged": bool(result.converged),
        "reachable": reachable,
        "refusal": (None if reachable else
                    (result.refusal or ("TARGET_TOLERANCE_NOT_MET" if result.converged else "SOLVER_NO_CONVERGENCE"))),
        "certified_unreachable": bool(getattr(result, "certified_unreachable", False)),
        "solver_residual_m": float(result.residual_m),
        "final_separation_m": separation,
        "wrist_to_target_distance_m": tip_certificate.get("distance_m"),
        "thumb_reach_bound_m": tip_certificate.get("reach_bound_m"),
        "reach_certificate": certificate,
        "target_position_m": target,
        "thumb_tip_position_m": tip_position,
        "joint_command_rad": candidate_per_dof if reachable else None,
        "joint_command_deg": ({name: math.degrees(value) for name, value in candidate_per_dof.items()}
                               if reachable else None),
        "best_effort_candidate_rad_not_for_control": candidate_per_dof if not reachable else None,
        "joint_limit_violations": violations,
        "iterations": int(getattr(result, "iterations", 0)),
        "initial_command_rad": seed,
    }


class ThumbOppositionReference:
    """Small task-owned adapter from pinned Elena exports to the existing IK."""

    def __init__(self, asset_root: os.PathLike, transition_duration_s: float = 0.6,
                 sample_rate_hz: float = 30.0,
                 joint_limits_rad: Optional[Mapping[str, Sequence[float]]] = None,
                 neutral_pose_rad: Optional[Mapping[str, float]] = None,
                 verify_pins: bool = True):
        if not math.isfinite(float(transition_duration_s)) or transition_duration_s <= 0.0:
            raise ReferenceRefusal("INVALID_TRANSITION_DURATION", "duration must be finite and > 0 seconds")
        if not math.isfinite(float(sample_rate_hz)) or sample_rate_hz <= 0.0:
            raise ReferenceRefusal("INVALID_SAMPLE_RATE", "sample rate must be finite and > 0 Hz")
        self.transition_duration_s = float(transition_duration_s)
        self.sample_rate_hz = float(sample_rate_hz)
        self.hands = load_pinned_hands(asset_root, joint_limits_rad, neutral_pose_rad, verify_pins)

    def _target_record(self, hand: ElenaHandModel, digit: str,
                       initial_params: Sequence[float]) -> Dict:
        target_name = digit + "Tip"
        target_position = hand.neutral_positions_m[rk.JOINT_INDEX[target_name]]
        result = solve_thumb_target(hand, target_position, initial_params)
        neutral_fk = hand.fk(hand.neutral_pose_rad)
        candidate = result["joint_command_rad"] or result["best_effort_candidate_rad_not_for_control"]
        solved_fk = hand.fk([candidate[spec.name]
                             for spec in hand.model.dof_specs])
        disturbances = {}
        for other_digit in TARGET_TIPS:
            joint_id = rk.JOINT_INDEX[other_digit]
            disturbances[other_digit] = _distance(neutral_fk.position(joint_id), solved_fk.position(joint_id))
        result.update({
            "target_digit": digit,
            "target_tip_joint": target_name,
            "target_tip_path": hand.joint_paths[rk.JOINT_INDEX[target_name]],
            "thumb_tip_path": hand.joint_paths[rk.JOINT_INDEX["ThumbTip"]],
            "neutral_separation_m": _distance(
                hand.neutral_positions_m[rk.JOINT_INDEX["ThumbTip"]], target_position),
            "non_target_fingertip_displacement_m": disturbances,
            "max_non_target_fingertip_displacement_m": max(disturbances.values()),
        })
        return result

    def _transition(self, hand: ElenaHandModel, start_digit: str, end_digit: str,
                    start: Mapping, end: Mapping) -> Dict:
        if not start.get("reachable") or not end.get("reachable"):
            return {"from_digit": start_digit, "to_digit": end_digit,
                    "valid": False, "invalid_reason": "ENDPOINT_TARGET_REFUSED",
                    "from_refusal": start.get("refusal"), "to_refusal": end.get("refusal"),
                    "samples": []}
        start_params = [float(start["joint_command_rad"][spec.name]) for spec in hand.model.dof_specs]
        end_params = [float(end["joint_command_rad"][spec.name]) for spec in hand.model.dof_specs]
        start_target = tuple(start["target_position_m"])
        end_target = tuple(end["target_position_m"])
        intervals = max(1, int(math.ceil(self.transition_duration_s * self.sample_rate_hz)))
        samples = []
        max_joint_step = 0.0
        max_joint_vector_step = 0.0
        max_target_error = 0.0
        previous_params = None
        for sample_index in range(intervals + 1):
            alpha = sample_index / float(intervals)
            params = [(1.0 - alpha) * a + alpha * b for a, b in zip(start_params, end_params)]
            commanded_target = _interpolate(start_target, end_target, alpha)
            fk = hand.fk(params)
            thumb_position = fk.position("ThumbTip")
            tracking_error = _distance(thumb_position, commanded_target)
            if previous_params is not None:
                deltas = [abs(a - b) for a, b in zip(params, previous_params)]
                max_joint_step = max(max_joint_step, max(deltas, default=0.0))
                max_joint_vector_step = max(
                    max_joint_vector_step,
                    math.sqrt(sum((a - b) ** 2 for a, b in zip(params, previous_params))),
                )
            max_target_error = max(max_target_error, tracking_error)
            samples.append({
                "sample_index": sample_index,
                "time_s": self.transition_duration_s * alpha,
                "alpha": alpha,
                "joint_command_rad": {spec.name: params[i] for i, spec in enumerate(hand.model.dof_specs)},
                "interpolated_target_position_m": commanded_target,
                "thumb_tip_position_m": thumb_position,
                "target_tracking_error_m": tracking_error,
            })
            previous_params = params
        return {
            "from_digit": start_digit, "to_digit": end_digit, "valid": True,
            "transition_duration_s": self.transition_duration_s,
            "sample_rate_hz": self.sample_rate_hz,
            "sample_count": len(samples),
            "max_joint_step_rad": max_joint_step,
            "max_joint_vector_step_rad": max_joint_vector_step,
            "max_path_tracking_error_m": max_target_error,
            "path_target_definition": "linear interpolation between measured neutral fingertip positions",
            "samples": samples,
        }

    def run(self) -> Dict:
        hand_results = {}
        for side in ("Left", "Right"):
            hand = self.hands[side]
            target_results = {}
            seed = list(hand.neutral_pose_rad)
            for digit in TARGET_TIPS:
                record = self._target_record(hand, digit.removesuffix("Tip"), seed)
                target_results[digit.removesuffix("Tip")] = record
                if record["reachable"]:
                    seed = [record["joint_command_rad"][spec.name] for spec in hand.model.dof_specs]
            transitions = []
            ordered_digits = [d.removesuffix("Tip") for d in TARGET_TIPS]
            for start_digit, end_digit in zip(ordered_digits, ordered_digits[1:]):
                transitions.append(self._transition(
                    hand, start_digit, end_digit,
                    target_results[start_digit], target_results[end_digit]))
            hand_results[side] = {
                "hand": side,
                "coordinate_frame": "wrist-local, origin at mapped Wrist, axes aligned to mapped Wrist world rotation",
                "unit": "metre; joint commands radians; transition time seconds",
                "neutral_pose_source": "provided joint pose" if any(hand.neutral_pose_rad) else "Elena exported bind pose with zero thumb command",
                "prefab_guid": EXPECTED_PREFAB_GUID[side],
                "asset_sha256": hand.asset_sha256,
                "target_results": target_results,
                "continuous_switching": {
                    "order": ordered_digits,
                    "transitions": transitions,
                },
                "asset_topology_differences": hand.topology_differences,
                "non_target_control_policy": "Only the five thumb DOFs are present in the solver model; other finger commands remain fixed.",
            }
        return {
            "schema_version": SCHEMA_VERSION,
            "source_revision": ASSET_EXPORT_COMMIT,
            "measurement_level": "SOFTWARE_REFERENCE",
            "source_type": "PINNED_ELENA_EXPORT_AND_DETERMINISTIC_IK",
            "source_asset_sha256": {
                "Elena_Left_Skeleton.json": self.hands["Left"].asset_sha256["Elena_Left_Skeleton.json"],
                "Elena_Right_Skeleton.json": self.hands["Right"].asset_sha256["Elena_Right_Skeleton.json"],
                "Elena_Rig_Mapping.csv": self.hands["Left"].asset_sha256["Elena_Rig_Mapping.csv"],
            },
            "coordinate_frame": "Per-hand wrist-local frame; world positions are transformed by inverse mapped Wrist rotation; positions in metres; quaternions XYZW.",
            "unit": {"position": "m", "joint_angle": "rad", "time": "s"},
            "solver": {"name": "constrained_ik.ConstrainedIKSolver", "method": ik.METHOD_DLS,
                       "tolerance_m": SOLVER_TOLERANCE_M, "max_iterations": 400,
                       "target_acceptance_tolerance_m": TARGET_TOLERANCE_M,
                       "joint_limit_source": "reference_kinematics.default_dof_specs with explicit optional radian overrides"},
            "target_digits": [d.removesuffix("Tip") for d in TARGET_TIPS],
            "transition_config": {"duration_s": self.transition_duration_s, "sample_rate_hz": self.sample_rate_hz},
            "hands": hand_results,
        }


def _load_json_mapping(path: Optional[str], expected_key: str):
    if path is None:
        return None
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReferenceRefusal("INVALID_OVERRIDE_FILE", str(exc)) from exc
    if not isinstance(value, dict):
        raise ReferenceRefusal("INVALID_OVERRIDE_FILE", "override file must contain a JSON object")
    if expected_key in value:
        value = value[expected_key]
    if not isinstance(value, dict):
        raise ReferenceRefusal("INVALID_OVERRIDE_FILE", "override value must be a JSON object")
    return value


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", required=True, help="directory containing the pinned Elena skeleton exports")
    parser.add_argument("--out", default=str(_HERE / "results" / "DS-H02-110.json"))
    parser.add_argument("--transition-duration-s", type=float, default=0.6)
    parser.add_argument("--sample-rate-hz", type=float, default=30.0)
    parser.add_argument("--joint-limits-json", help="optional {joint_limits_rad:{DOF:[min,max]}} overrides")
    parser.add_argument("--neutral-pose-json", help="optional {DOF:angle_rad} thumb neutral command")
    args = parser.parse_args(argv)
    output_path = Path(args.out)
    try:
        limits = _load_json_mapping(args.joint_limits_json, "joint_limits_rad")
        neutral = _load_json_mapping(args.neutral_pose_json, "neutral_pose_rad")
        result = ThumbOppositionReference(
            args.asset_root,
            transition_duration_s=args.transition_duration_s,
            sample_rate_hz=args.sample_rate_hz,
            joint_limits_rad=limits,
            neutral_pose_rad=neutral,
        ).run()
        exit_code = 0
    except ReferenceRefusal as exc:
        result = {"schema_version": SCHEMA_VERSION, "status": "REFUSED",
                  "invalid_reason": exc.code, "detail": exc.detail,
                  "measurement_level": "SOFTWARE_REFERENCE"}
        exit_code = 2
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result = {"schema_version": SCHEMA_VERSION, "status": "REFUSED",
                  "invalid_reason": "INVALID_INPUT", "detail": str(exc),
                  "measurement_level": "SOFTWARE_REFERENCE"}
        exit_code = 2
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    output_path.write_text(payload, encoding="utf-8", newline="\n")
    print(json.dumps({"status": result.get("status", "OK"), "out": str(output_path),
                      "exit_code": exit_code}, ensure_ascii=False, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
