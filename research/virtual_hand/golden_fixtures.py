#!/usr/bin/env python3
"""Deterministic cross-language golden fixtures for the H05 hand-kinematics oracle.

Builds an immutable corpus of reference poses so a Unity (or any other
language) implementation can be validated against fixed numbers instead of
against a second implementation of the same maths.

Design rules
------------
* **Deterministic.** No randomness, no clock, no filesystem-order dependence.
  Every float is rounded to ``FLOAT_DIGITS`` decimals and serialised by a
  canonical encoder, so two runs are byte-identical.
* **Self-describing.** Each fixture carries its units, coordinate frame,
  tolerances, contract version and provenance hashes.
* **Oracle-derived.** Expected values come from
  ``research/virtual_hand/reference_kinematics.py`` (DS-H05-001) and nothing
  else. This module never re-implements the kinematics.
* **Synthetic only.** No device, patient or clinical data is involved or
  implied.

What a fixture pins
-------------------
For each of the 26 real joints: world position (m) and world orientation
(unit quaternion, w-x-y-z), plus propagated validity and the invalid
ancestors that caused it.

CLI
---
    python golden_fixtures.py --out research/virtual_hand/fixtures/h05
    python golden_fixtures.py --check research/virtual_hand/fixtures/h05

``--check`` regenerates into a temporary directory and compares every byte
against the committed corpus, then verifies each recorded SHA-256.
Exit code 0 on success, 1 on any mismatch, 2 on usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

if __package__:
    # Imported as research.virtual_hand.golden_fixtures: use the package
    # module so the oracle is one object shared with the tests.
    from . import reference_kinematics as rk  # noqa: E402
else:
    # Run directly as a script.
    import reference_kinematics as rk  # noqa: E402

# ---------------------------------------------------------------- constants ---

FIXTURE_SCHEMA = "neuralife.h05.golden-fixture/1"
CORPUS_SCHEMA = "neuralife.h05.golden-corpus/1"
CORPUS_VERSION = "H05-GOLDEN-1.0.0"

#: Decimals kept for every emitted float. Doubles carry ~15-17 significant
#: digits, so 12 decimals preserve the value well inside any Unity tolerance
#: while making the text stable across platforms.
FLOAT_DIGITS = 12

UNITS = {"length": "m", "angle": "rad"}

#: Canonical frame, taken from the oracle's own contract.
COORDINATE_FRAME = {
    "handedness": "right-handed",
    "x": "+X radial, little finger towards thumb",
    "y": "+Y distal, wrist towards fingertip",
    "z": "+Z dorsal, palm towards back of hand",
    "origin": "wrist joint centre",
    "quaternion_order": "w, x, y, z",
    "source": "reference_kinematics.HandKinematicModel + default_bone_offsets()",
}

#: Tolerances a consumer should compare with. Position and orientation are
#: absolute; orientation comparison must be sign-insensitive because q and -q
#: denote the same rotation (fixtures H05-019/H05-020 pin exactly that).
TOLERANCES = {
    "position_m": 1e-6,
    "orientation_rad": 1e-6,
    "orientation_compare": "sign-insensitive: min(|a-b|, |a+b|) per component",
    "validity": "exact boolean",
    "invalid_ancestors": "exact set of joint names",
}

CORPUS_HASH_RULE = (
    "sha256 of UTF-8 bytes of '<id> <file_sha256>' lines, sorted by id, "
    "LF-joined, with a trailing LF"
)


# ------------------------------------------------------------------ helpers ---

def canon_float(value, digits=FLOAT_DIGITS):
    """Round to a fixed number of decimals and normalise negative zero."""
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("non-finite value cannot be serialised: {!r}".format(value))
    rounded = round(x, digits)
    if rounded == 0.0:
        return 0.0
    return rounded


def canon_vec3(v, digits=FLOAT_DIGITS):
    return [canon_float(c, digits) for c in v]


def canon_quat(q, digits=FLOAT_DIGITS):
    return [canon_float(c, digits) for c in q]


def canonical_json(obj):
    """Canonical text: sorted keys, two-space indent, ASCII, trailing LF."""
    return json.dumps(
        obj, sort_keys=True, indent=2, ensure_ascii=True, separators=(",", ": ")
    ) + "\n"


def canonical_bytes(obj):
    return canonical_json(obj).encode("utf-8")


def sha256_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dof_index_map():
    return {spec.name: i for i, spec in enumerate(rk.default_dof_specs())}


def params_from_names(**named):
    """Build a full parameter vector from ``DofSpec.name`` values, zero elsewhere."""
    index = dof_index_map()
    vector = [0.0] * len(index)
    for name, value in named.items():
        if name not in index:
            raise ValueError("unknown DOF name: {!r}".format(name))
        vector[index[name]] = float(value)
    return vector


def frac_bounds(name, frac):
    """Value ``frac`` of the way from a DOF's lower bound to its upper bound.

    ``frac=0.5`` is the midpoint, which is ZERO for every symmetric DOF (all
    the spread and twist channels). Using only midpoints therefore produces
    fixtures that silently coincide with the neutral pose, so cases that are
    meant to exercise a symmetric channel must pass an explicit non-mid
    fraction.
    """
    for spec in rk.default_dof_specs():
        if spec.name == name:
            lo, hi = spec.bounds_rad
            return lo + float(frac) * (hi - lo)
    raise ValueError("unknown DOF name: {!r}".format(name))


def mid_bounds(name):
    """Mid-point of a DOF's anatomical range (zero for symmetric DOFs)."""
    return frac_bounds(name, 0.5)


def positive_bounds(name, frac=0.8):
    """A clearly non-zero in-bounds value, for symmetric spread/twist channels."""
    return frac_bounds(name, frac)


def bounds_vectors():
    specs = rk.default_dof_specs()
    return (
        [spec.bounds_rad[0] for spec in specs],
        [spec.bounds_rad[1] for spec in specs],
    )


# ------------------------------------------------------------------- cases ----
#
# Each case is a pure description of inputs. Expected values are always
# produced by the oracle at generation time, never transcribed by hand.

def build_cases():
    lo, hi = bounds_vectors()
    cases = []

    def add(cid, family, description, invariants, *, params=None, controls=None,
            root_position=(0.0, 0.0, 0.0), root_rotation=(1.0, 0.0, 0.0, 0.0),
            validity=None, handedness="right", mirror=False, clamp=False,
            duplicate_of=None, duplicate_reason=None):
        cases.append({
            "id": cid,
            "family": family,
            "description": description,
            "invariants": invariants,
            "params": params,
            "controls": controls,
            "root_position": tuple(float(v) for v in root_position),
            "root_rotation": tuple(float(v) for v in root_rotation),
            "validity_in": validity,
            "handedness": handedness,
            "mirror": bool(mirror),
            "clamp": bool(clamp),
            "duplicate_of": duplicate_of,
            "duplicate_reason": duplicate_reason,
        })

    # --- neutral / open / fist -------------------------------------------
    add("H05-001", "neutral",
        "All 21 DOFs at zero, identity root: every joint at its rest pose.",
        ["rest pose is reproduced exactly",
         "Wrist sits at the root position",
         "all 26 joints valid"],
        params=params_from_names())

    add("H05-002", "neutral",
        "Left hand at rest: mirrored rotations and mirrored rest offsets.",
        ["mirror_point(right neutral) == left neutral when paired with H05-001"],
        params=params_from_names(), handedness="left", mirror=True)

    add("H05-003", "open",
        "Rig profile v2 'open' sample driven through the 20-control adapter.",
        ["20-control adapter is exercised end to end",
         "every channel of the open sample sits at ITS rest value, so the "
         "resulting pose is exactly the neutral H05-001 pose; that equality is "
         "the assertion, and it is declared rather than hidden"],
        controls=list(rk.UNITY_SAMPLE_OPEN),
        duplicate_of="H05-001",
        duplicate_reason=(
            "the 'open' control sample equals the rest value on all 20 channels, "
            "so it resolves to zero rotation on every DOF and reproduces the "
            "neutral pose; the fixture exists to pin the 20-control adapter path, "
            "not to add a new pose"))

    add("H05-004", "fist",
        "Rig profile v2 'fist' sample driven through the 20-control adapter.",
        ["full flexion pose is pinned",
         "no DOF leaves its anatomical bounds"],
        controls=list(rk.UNITY_SAMPLE_FIST))

    add("H05-005", "pinch",
        "Rig profile v2 'pinch' sample driven through the 20-control adapter.",
        ["thumb-index pinch pose is pinned"],
        controls=list(rk.UNITY_SAMPLE_PINCH))

    # --- individual fingers ----------------------------------------------
    add("H05-006", "finger",
        "Index finger only: proximal/intermediate/distal flexion at mid-range.",
        ["only the index chain moves",
         "middle/ring/little tips are unchanged from rest"],
        params=params_from_names(**{
            "IndexProximal.flex": mid_bounds("IndexProximal.flex"),
            "IndexIntermediate.flex": mid_bounds("IndexIntermediate.flex"),
            "IndexDistal.flex": mid_bounds("IndexDistal.flex"),
            "IndexIntermediate.spread": mid_bounds("IndexIntermediate.spread"),
        }))

    add("H05-007", "finger",
        "Middle finger only: proximal/intermediate/distal flexion at mid-range.",
        ["only the middle chain moves"],
        params=params_from_names(**{
            "MiddleProximal.flex": mid_bounds("MiddleProximal.flex"),
            "MiddleIntermediate.flex": mid_bounds("MiddleIntermediate.flex"),
            "MiddleDistal.flex": mid_bounds("MiddleDistal.flex"),
            "MiddleIntermediate.spread": mid_bounds("MiddleIntermediate.spread"),
        }))

    add("H05-008", "finger",
        "Ring finger only: proximal/intermediate/distal flexion at mid-range.",
        ["only the ring chain moves"],
        params=params_from_names(**{
            "RingProximal.flex": mid_bounds("RingProximal.flex"),
            "RingIntermediate.flex": mid_bounds("RingIntermediate.flex"),
            "RingDistal.flex": mid_bounds("RingDistal.flex"),
            "RingIntermediate.spread": mid_bounds("RingIntermediate.spread"),
        }))

    add("H05-009", "finger",
        "Little finger only: proximal/intermediate/distal flexion at mid-range.",
        ["only the little chain moves"],
        params=params_from_names(**{
            "LittleProximal.flex": mid_bounds("LittleProximal.flex"),
            "LittleIntermediate.flex": mid_bounds("LittleIntermediate.flex"),
            "LittleDistal.flex": mid_bounds("LittleDistal.flex"),
            "LittleIntermediate.spread": mid_bounds("LittleIntermediate.spread"),
        }))

    add("H05-010", "finger",
        "Thumb flexion only, no twist or spread.",
        ["thumb flexion chain moves without opposition"],
        params=params_from_names(**{
            "ThumbMetacarpal.flex": mid_bounds("ThumbMetacarpal.flex"),
            "ThumbProximal.flex": mid_bounds("ThumbProximal.flex"),
            "ThumbDistal.flex": mid_bounds("ThumbDistal.flex"),
        }))

    # --- thumb opposition -------------------------------------------------
    add("H05-011", "thumb-opposition",
        "Thumb opposition as the oracle models it: CMC flexion + twist + spread.",
        ["opposition is a 3-DOF CMC pose, not a single opposition channel",
         "twist and spread carry non-mid values: their mid-point is zero, so a "
         "mid-point opposition pose would be indistinguishable from H05-010",
         "thumb tip travels towards the index side of the frame"],
        params=params_from_names(**{
            "ThumbMetacarpal.flex": mid_bounds("ThumbMetacarpal.flex"),
            "ThumbMetacarpal.twist": positive_bounds("ThumbMetacarpal.twist"),
            "ThumbMetacarpal.spread": positive_bounds("ThumbMetacarpal.spread"),
            "ThumbProximal.flex": mid_bounds("ThumbProximal.flex"),
            "ThumbDistal.flex": mid_bounds("ThumbDistal.flex"),
        }))

    add("H05-012", "thumb-opposition",
        "Left-hand mirror of the H05-011 opposition pose.",
        ["mirror_point(H05-011 position) == H05-012 position, joint by joint",
         "Y components are preserved by the mirror, X flips sign"],
        params=params_from_names(**{
            "ThumbMetacarpal.flex": mid_bounds("ThumbMetacarpal.flex"),
            "ThumbMetacarpal.twist": positive_bounds("ThumbMetacarpal.twist"),
            "ThumbMetacarpal.spread": positive_bounds("ThumbMetacarpal.spread"),
            "ThumbProximal.flex": mid_bounds("ThumbProximal.flex"),
            "ThumbDistal.flex": mid_bounds("ThumbDistal.flex"),
        }), handedness="left", mirror=True)

    add("H05-013", "spread",
        "All four finger spreads driven towards the upper bound, flexions at zero.",
        ["spread-only pose isolates the Z-axis DOFs",
         "every spread channel carries a non-mid value, because the mid-point of "
         "a symmetric spread channel is zero and would reproduce the neutral pose",
         "finger tips separate in X"],
        params=params_from_names(**{
            "IndexIntermediate.spread": positive_bounds("IndexIntermediate.spread"),
            "MiddleIntermediate.spread": positive_bounds("MiddleIntermediate.spread"),
            "RingIntermediate.spread": positive_bounds("RingIntermediate.spread"),
            "LittleIntermediate.spread": positive_bounds("LittleIntermediate.spread"),
        }))

    add("H05-014", "all-flex",
        "Every flexion DOF at mid-range simultaneously; spreads and twist zero.",
        ["a maximally-flexed but in-bounds composite pose",
         "no DOF leaves its anatomical bounds"],
        params=params_from_names(**{
            name: mid_bounds(name)
            for name in (
                "ThumbMetacarpal.flex", "ThumbProximal.flex", "ThumbDistal.flex",
                "IndexProximal.flex", "IndexIntermediate.flex", "IndexDistal.flex",
                "MiddleProximal.flex", "MiddleIntermediate.flex", "MiddleDistal.flex",
                "RingProximal.flex", "RingIntermediate.flex", "RingDistal.flex",
                "LittleProximal.flex", "LittleIntermediate.flex", "LittleDistal.flex",
            )
        }))

    # --- root transforms --------------------------------------------------
    add("H05-015", "root-transform",
        "Rest pose translated by a non-trivial root offset, no rotation.",
        ["every joint shifts by exactly the root translation",
         "orientations are unchanged from the neutral case"],
        params=params_from_names(), root_position=(0.1, -0.05, 0.2))

    add("H05-016", "root-transform",
        "Rest pose rotated 90 degrees about +Y at the root.",
        ["positions rotate rigidly with the root",
         "quaternion is normalised after generation"],
        params=params_from_names(),
        root_rotation=rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(90.0)))

    add("H05-017", "root-transform",
        "Composite pose: index flexion plus a combined root translation and rotation.",
        ["root transform and local DOFs compose without interference"],
        params=params_from_names(**{
            "IndexProximal.flex": mid_bounds("IndexProximal.flex"),
            "IndexIntermediate.flex": mid_bounds("IndexIntermediate.flex"),
        }),
        root_position=(0.05, 0.02, -0.03),
        root_rotation=rk.quat_from_euler_xyz(0.3, -0.4, 0.15))

    add("H05-018", "root-transform",
        "Left-hand mirror of the H05-017 composite pose, root transform included.",
        ["mirror_point(H05-017 position) == H05-018 position, joint by joint",
         "the mirror covers the root position and root rotation as well as the "
         "joint rotations and rest offsets; mirroring only the joints would "
         "offset the pair by twice the root X"],
        params=params_from_names(**{
            "IndexProximal.flex": mid_bounds("IndexProximal.flex"),
            "IndexIntermediate.flex": mid_bounds("IndexIntermediate.flex"),
        }),
        root_position=(0.05, 0.02, -0.03),
        root_rotation=rk.quat_from_euler_xyz(0.3, -0.4, 0.15),
        handedness="left", mirror=True)

    # --- quaternion sign --------------------------------------------------
    add("H05-019", "quaternion-sign",
        "Rest pose with root rotation q (the 'positive' representative).",
        ["paired with H05-020: positions agree exactly, orientations agree "
         "only under sign-insensitive comparison"],
        params=params_from_names(),
        root_rotation=rk.quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(120.0)))

    add("H05-020", "quaternion-sign",
        "Same physical rotation as H05-019 but expressed as -q.",
        ["positions are byte-identical to H05-019",
         "orientations are the exact negation of H05-019 per component"],
        params=params_from_names(),
        root_rotation=tuple(-c for c in rk.quat_from_axis_angle(
            (0.0, 1.0, 0.0), math.radians(120.0))))

    # --- partial invalid --------------------------------------------------
    add("H05-021", "partial-invalid",
        "Wrist marked invalid: invalidity propagates to all 26 joints.",
        ["no joint is valid when the root is invalid",
         "every joint lists Wrist as an invalid ancestor"],
        params=params_from_names(), validity={"Wrist": False})

    add("H05-022", "partial-invalid",
        "IndexIntermediate invalid: the index chain below it goes invalid.",
        ["joints above and beside the index chain stay valid",
         "IndexDistal and IndexTip carry IndexIntermediate as an invalid ancestor"],
        params=params_from_names(**{
            "IndexProximal.flex": mid_bounds("IndexProximal.flex"),
            "IndexIntermediate.flex": mid_bounds("IndexIntermediate.flex"),
        }),
        validity={"IndexIntermediate": False})

    add("H05-023", "partial-invalid",
        "Three leaf joints invalid: invalidity must not propagate sideways.",
        ["only the named leaves and their descendants are invalid",
         "sibling fingers stay valid"],
        params=params_from_names(), validity={
            "IndexTip": False, "RingTip": False, "LittleDistal": False,
        })

    # --- joint limits -----------------------------------------------------
    add("H05-024", "limits",
        "Every DOF at its lower anatomical bound.",
        ["the lower corner of the joint space is representable",
         "no bounds violation is reported"],
        params=list(lo))

    add("H05-025", "limits",
        "Every DOF at its upper anatomical bound.",
        ["the upper corner of the joint space is representable",
         "no bounds violation is reported"],
        params=list(hi))

    add("H05-026", "limits",
        "Out-of-range parameters with clamp_params applied before FK.",
        ["clamping precedes FK; forward_kinematics rejects clamp_to_bounds for "
         "quaternion input, so clamping is an explicit parameter step",
         "clamped parameters report no bounds violation",
         "expected pose equals the pose of params_clamped_rad"],
        params=[lo[i] - 0.5 if i % 2 == 0 else hi[i] + 0.5 for i in range(len(lo))],
        clamp=True)

    return cases


# ---------------------------------------------------------------- evaluation ---

def evaluate(case, model, offsets):
    """Run the oracle for one case and build its canonical payload."""
    if case["controls"] is not None:
        source = "unity_controls_20"
        controls = [canon_float(c) for c in case["controls"]]
        rotations = rk.unity_controls_to_rotations(case["controls"])
        params = None
        params_clamped = None
    else:
        source = "params_rad"
        controls = None
        raw = list(case["params"])
        if case["clamp"]:
            params_clamped = model.clamp_params(raw)
            rotations_used = model.rotations_from_params(params_clamped)
        else:
            params_clamped = None
            rotations_used = model.rotations_from_params(raw)
        params = [canon_float(v) for v in raw]
        rotations = rotations_used

    offsets_used = offsets
    root_position = tuple(case["root_position"])
    root_rotation = tuple(case["root_rotation"])
    if case["mirror"]:
        # A left hand is the mirror of the WHOLE pose, not just of the joint
        # rotations: the root position and root rotation must be mirrored too,
        # or the two hands are not related by mirror_point at all (verified:
        # leaving the root unmirrored offsets the pair by twice the root X).
        rotations = rk.mirror_rotations(rotations)
        offsets_used = rk.mirror_offsets(offsets)
        root_position = rk.mirror_point(root_position)
        root_rotation = rk.mirror_quaternion(root_rotation)

    validity_by_index = None
    if case["validity_in"]:
        validity_by_index = {
            rk.JOINT_INDEX[name]: bool(flag)
            for name, flag in case["validity_in"].items()
        }

    result = rk.forward_kinematics(
        model,
        root_position=root_position,
        root_rotation=root_rotation,
        joint_rotations=rotations,
        bone_offsets=offsets_used,
        validity=validity_by_index,
        handedness=case["handedness"],
    )

    joints = []
    for index in rk.REAL_JOINT_INDICES:
        name = rk.TRACKED_JOINT_ORDER[index]
        joints.append({
            "name": name,
            "index": index,
            "position_m": canon_vec3(result.positions[index]),
            "orientation_wxyz": canon_quat(result.orientations[index]),
            "valid": bool(result.validity[index]),
            "invalid_ancestors": sorted(
                rk.TRACKED_JOINT_ORDER[a] for a in result.invalid_ancestors[index]
            ),
        })

    return {
        "schema": FIXTURE_SCHEMA,
        "corpus_version": CORPUS_VERSION,
        "id": case["id"],
        "family": case["family"],
        "description": case["description"],
        "handedness": case["handedness"],
        "contract_version": rk.PROVISIONAL_CONTRACT_VERSION,
        "units": dict(UNITS),
        "coordinate_frame": dict(COORDINATE_FRAME),
        "inputs": {
            "source": source,
            "params_rad": params,
            "params_clamped_rad": None if params_clamped is None
                                  else [canon_float(v) for v in params_clamped],
            "unity_controls_20": controls,
            "root_position_m": canon_vec3(root_position),
            "root_rotation_wxyz": canon_quat(rk.quat_normalize(root_rotation)),
            "validity_in": (
                {k: bool(v) for k, v in sorted(case["validity_in"].items())}
                if case["validity_in"] else None
            ),
            "clamp_applied": bool(case["clamp"]),
            "mirrored": bool(case["mirror"]),
            "mirrored_scope": (
                "root position, root rotation, joint rotations and rest offsets"
                if case["mirror"] else None
            ),
        },
        "expected": {
            "joint_count": len(joints),
            "valid_count": sum(1 for j in joints if j["valid"]),
            "joints": joints,
        },
        "invariants": list(case["invariants"]),
        "tolerances": dict(TOLERANCES),
        "duplicate_of": case["duplicate_of"],
        "duplicate_reason": case["duplicate_reason"],
    }


def build_schema_document():
    """JSON Schema (2020-12) describing one fixture file."""
    joint = {
        "type": "object",
        "additionalProperties": False,
        "required": ["name", "index", "position_m", "orientation_wxyz",
                     "valid", "invalid_ancestors"],
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "index": {"type": "integer", "minimum": 1, "maximum": 26},
            "position_m": {
                "type": "array", "minItems": 3, "maxItems": 3,
                "items": {"type": "number"},
            },
            "orientation_wxyz": {
                "type": "array", "minItems": 4, "maxItems": 4,
                "items": {"type": "number"},
            },
            "valid": {"type": "boolean"},
            "invalid_ancestors": {"type": "array", "items": {"type": "string"}},
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "neuralife.h05.golden-fixture/1",
        "title": "Neuralife H05 golden hand-kinematics fixture",
        "description": (
            "One deterministic reference pose for cross-language parity testing "
            "of the H05 hand-kinematics oracle. Synthetic values only; no device, "
            "patient or clinical data."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": ["schema", "corpus_version", "id", "family", "description",
                     "handedness", "contract_version", "units", "coordinate_frame",
                     "inputs", "expected", "invariants", "tolerances",
                     "duplicate_of", "duplicate_reason"],
        "properties": {
            "schema": {"const": FIXTURE_SCHEMA},
            "corpus_version": {"const": CORPUS_VERSION},
            "id": {"type": "string", "pattern": "^H05-[0-9]{3}$"},
            "family": {
                "type": "string",
                "enum": ["neutral", "open", "fist", "pinch", "finger",
                         "thumb-opposition", "spread", "all-flex",
                         "root-transform", "quaternion-sign",
                         "partial-invalid", "limits"],
            },
            "description": {"type": "string", "minLength": 1},
            "handedness": {"type": "string", "enum": ["right", "left"]},
            "contract_version": {"type": "string", "minLength": 1},
            "units": {
                "type": "object", "additionalProperties": False,
                "required": ["length", "angle"],
                "properties": {"length": {"const": "m"}, "angle": {"const": "rad"}},
            },
            "coordinate_frame": {"type": "object"},
            "inputs": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "params_rad", "params_clamped_rad",
                             "unity_controls_20", "root_position_m",
                             "root_rotation_wxyz", "validity_in",
                             "clamp_applied", "mirrored", "mirrored_scope"],
                "properties": {
                    "source": {"type": "string",
                               "enum": ["params_rad", "unity_controls_20"]},
                    "params_rad": {
                        "oneOf": [
                            {"type": "null"},
                            {"type": "array", "minItems": 21, "maxItems": 21,
                             "items": {"type": "number"}},
                        ]
                    },
                    "params_clamped_rad": {
                        "oneOf": [
                            {"type": "null"},
                            {"type": "array", "minItems": 21, "maxItems": 21,
                             "items": {"type": "number"}},
                        ]
                    },
                    "unity_controls_20": {
                        "oneOf": [
                            {"type": "null"},
                            {"type": "array", "minItems": 20, "maxItems": 20,
                             "items": {"type": "number"}},
                        ]
                    },
                    "root_position_m": {
                        "type": "array", "minItems": 3, "maxItems": 3,
                        "items": {"type": "number"},
                    },
                    "root_rotation_wxyz": {
                        "type": "array", "minItems": 4, "maxItems": 4,
                        "items": {"type": "number"},
                    },
                    "validity_in": {
                        "oneOf": [
                            {"type": "null"},
                            {"type": "object", "additionalProperties": {"type": "boolean"}},
                        ]
                    },
                    "clamp_applied": {"type": "boolean"},
                    "mirrored": {"type": "boolean"},
                    "mirrored_scope": {
                        "oneOf": [
                            {"type": "null"},
                            {"type": "string", "minLength": 1},
                        ]
                    },
                },
            },
            "expected": {
                "type": "object",
                "additionalProperties": False,
                "required": ["joint_count", "valid_count", "joints"],
                "properties": {
                    "joint_count": {"const": 26},
                    "valid_count": {"type": "integer", "minimum": 0, "maximum": 26},
                    "joints": {"type": "array", "minItems": 26, "maxItems": 26,
                               "items": joint},
                },
            },
            "invariants": {"type": "array", "items": {"type": "string"},
                           "minItems": 1},
            "tolerances": {"type": "object"},
            "duplicate_of": {
                "oneOf": [
                    {"type": "null"},
                    {"type": "string", "pattern": "^H05-[0-9]{3}$"},
                ]
            },
            "duplicate_reason": {
                "oneOf": [
                    {"type": "null"},
                    {"type": "string", "minLength": 1},
                ]
            },
        },
    }


# ---------------------------------------------------------------- generation ---

def fixture_filename(case_id):
    return "{}.json".format(case_id)


def generate(out_dir, fixture_files=None):
    """Write schema, fixtures and manifest. Returns the manifest dict."""
    model = rk.HandKinematicModel()
    offsets = rk.default_bone_offsets()
    cases = build_cases()

    ids = [c["id"] for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate fixture ids: {}".format(sorted(ids)))
    for case in cases:
        if case["params"] is not None and len(case["params"]) != len(
                rk.default_dof_specs()):
            raise ValueError("{}: wrong parameter count".format(case["id"]))

    os.makedirs(out_dir, exist_ok=True)

    schema_bytes = canonical_bytes(build_schema_document())
    _write_bytes(os.path.join(out_dir, "schema.json"), schema_bytes)

    entries = []
    for case in cases:
        payload = evaluate(case, model, offsets)
        # The oracle must never be handed a non-finite result silently.
        for joint in payload["expected"]["joints"]:
            for value in joint["position_m"] + joint["orientation_wxyz"]:
                if not math.isfinite(value):
                    raise ValueError("{}: non-finite value for {}".format(
                        case["id"], joint["name"]))
        name = fixture_filename(case["id"])
        data = canonical_bytes(payload)
        _write_bytes(os.path.join(out_dir, name), data)
        entries.append({
            "id": case["id"],
            "family": case["family"],
            "file": name,
            "sha256": sha256_bytes(data),
            "handedness": case["handedness"],
            "joint_count": payload["expected"]["joint_count"],
            "valid_count": payload["expected"]["valid_count"],
            "synthetic_only": True,
        })

    entries.sort(key=lambda e: e["id"])
    corpus_lines = "".join(
        "{} {}\n".format(e["id"], e["sha256"]) for e in entries
    )
    corpus_sha = sha256_bytes(corpus_lines.encode("utf-8"))

    manifest = {
        "schema": CORPUS_SCHEMA,
        "corpus_version": CORPUS_VERSION,
        "fixture_count": len(entries),
        "families": sorted({e["family"] for e in entries}),
        "contract_version": rk.PROVISIONAL_CONTRACT_VERSION,
        "units": dict(UNITS),
        "coordinate_frame": dict(COORDINATE_FRAME),
        "tolerances": dict(TOLERANCES),
        "oracle": {
            "module": "research/virtual_hand/reference_kinematics.py",
            "sha256": sha256_file(os.path.join(HERE, "reference_kinematics.py")),
            "dof_count": len(rk.default_dof_specs()),
            "joint_count": rk.JOINT_COUNT,
            "real_joint_count": len(rk.REAL_JOINT_INDICES),
        },
        "generator": {
            "module": "research/virtual_hand/golden_fixtures.py",
            "sha256": sha256_file(os.path.abspath(__file__)),
            "float_digits": FLOAT_DIGITS,
            "canonical_encoding": "json.dumps(sort_keys=True, indent=2, "
                                  "ensure_ascii=True, separators=(',', ': ')) + '\\n'",
        },
        "schema_file": "schema.json",
        "schema_sha256": sha256_bytes(schema_bytes),
        "corpus_sha256": corpus_sha,
        "corpus_sha256_rule": CORPUS_HASH_RULE,
        "synthetic_only": True,
        "fixtures": entries,
    }
    _write_bytes(os.path.join(out_dir, "manifest.json"),
                 canonical_bytes(manifest))
    return manifest


def _write_bytes(path, data):
    """Write bytes with no newline translation, so hashes are platform-stable."""
    with open(path, "wb") as handle:
        handle.write(data)


# ------------------------------------------------------------------ verify ----

def verify(out_dir):
    """Verify the committed corpus. Returns a list of problem strings."""
    problems = []
    manifest_path = os.path.join(out_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        return ["manifest.json missing from {}".format(out_dir)]

    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    if manifest.get("synthetic_only") is not True:
        problems.append("manifest does not declare synthetic_only")

    seen = set()
    for entry in manifest.get("fixtures", []):
        path = os.path.join(out_dir, entry["file"])
        if not os.path.isfile(path):
            problems.append("{}: file missing".format(entry["id"]))
            continue
        with open(path, "rb") as handle:
            raw = handle.read()
        actual = sha256_bytes(raw)
        if actual != entry["sha256"]:
            problems.append("{}: sha256 mismatch (manifest {}, file {})".format(
                entry["id"], entry["sha256"][:12], actual[:12]))
        if seen and entry["id"] in seen:
            problems.append("{}: duplicate id".format(entry["id"]))
        seen.add(entry["id"])

        payload = json.loads(raw.decode("utf-8"))
        if canonical_bytes(payload) != raw:
            problems.append("{}: file is not in canonical form".format(entry["id"]))
        if payload.get("expected", {}).get("joint_count") != 26:
            problems.append("{}: joint_count is not 26".format(entry["id"]))
        names = [j["name"] for j in payload.get("expected", {}).get("joints", [])]
        if names != list(rk.TRACKED_JOINT_ORDER[1:]):
            problems.append("{}: joint order does not match the contract".format(
                entry["id"]))

    lines = "".join("{} {}\n".format(e["id"], e["sha256"])
                    for e in manifest.get("fixtures", []))
    recomputed = sha256_bytes(lines.encode("utf-8"))
    if recomputed != manifest.get("corpus_sha256"):
        problems.append("corpus_sha256 mismatch ({} vs {})".format(
            manifest.get("corpus_sha256", "")[:12], recomputed[:12]))

    schema_path = os.path.join(out_dir, manifest.get("schema_file", "schema.json"))
    if os.path.isfile(schema_path):
        with open(schema_path, "rb") as handle:
            if sha256_bytes(handle.read()) != manifest.get("schema_sha256"):
                problems.append("schema.json sha256 mismatch")
    else:
        problems.append("schema.json missing")

    if manifest.get("fixture_count") != len(manifest.get("fixtures", [])):
        problems.append("fixture_count does not match the fixture list")
    return problems


def check_byte_identity(out_dir):
    """Regenerate into a temp dir and compare every byte with ``out_dir``."""
    problems = []
    tmp = tempfile.mkdtemp(prefix="h05-golden-")
    try:
        generate(tmp)
        expected = sorted(os.listdir(out_dir))
        actual = sorted(os.listdir(tmp))
        # bin/obj and other locals are not part of the corpus.
        expected = [f for f in expected if f.endswith(".json")]
        actual = [f for f in actual if f.endswith(".json")]
        if expected != actual:
            problems.append("file set differs: only-in-corpus={} only-in-regen={}".format(
                sorted(set(expected) - set(actual)), sorted(set(actual) - set(expected))))
        for name in expected:
            with open(os.path.join(out_dir, name), "rb") as handle:
                committed = handle.read()
            with open(os.path.join(tmp, name), "rb") as handle:
                regenerated = handle.read()
            if committed != regenerated:
                problems.append("{}: regeneration is not byte-identical".format(name))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    problems.extend(verify(out_dir))
    return problems


# --------------------------------------------------------------------- main ---

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="H05 golden hand-kinematics fixture generator")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", help="write the corpus into this directory")
    group.add_argument("--check", help="verify this committed corpus byte-for-byte")
    group.add_argument("--verify", help="verify hashes and structure only")
    args = parser.parse_args(argv)

    if args.out:
        manifest = generate(args.out)
        print("wrote {} fixtures to {}".format(
            manifest["fixture_count"], args.out))
        print("families: {}".format(", ".join(manifest["families"])))
        print("corpus_sha256: {}".format(manifest["corpus_sha256"]))
        return 0

    target = args.check or args.verify
    if not os.path.isdir(target):
        sys.stderr.write("not a directory: {}\n".format(target))
        return 2

    problems = check_byte_identity(target) if args.check else verify(target)
    if problems:
        for problem in problems:
            print("PROBLEM: {}".format(problem))
        return 1
    print("OK: {}".format(target))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
