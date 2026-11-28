"""Engine-independent bimanual hand kinematics and joint-validity reference oracle.

Task: DS-H05-001  (H05, phase R0-REFERENCE-IMPLEMENTATION, owner deepseek)

WHY THIS MODULE EXISTS
---------------------
The committed Unity baseline exposes ``HandMotionFrame.leftJoints`` /
``rightJoints`` as 20 normalized *rig controls*, not measured joint degrees, and a
27-entry ``TrackedJoint`` mirror of Unity's ``XRHandJointID``.  Nothing in the
repository currently provides an independently recomputable mathematical oracle
for forward kinematics, anatomical bounds, handedness, partial-joint validity or
derivative consistency.  Without such an oracle there is no way to tell a Unity
retargeting bug from a data bug.  This module is that oracle.

It is deliberately:
  * dependency-free (Python standard library only; NumPy is NOT installed and
    this task forbids installing packages),
  * deterministic (no randomness, no wall-clock, no I/O at import time),
  * engine-independent (no Unity types, no floats-vs-doubles assumptions),
  * and explicit about every coordinate and unit assumption.

WHAT THIS MODULE IS NOT
-----------------------
It is NOT a device-performance claim, NOT a learned model, NOT a calibrated
subject model, and NOT a clinical or anatomical authority.  The bundled bone
offsets are SYNTHETIC placeholders.  Nothing here has been validated against a
real hand, a real tracker or a real subject.

PUBLIC CONTRACT STATUS: PROVISIONAL
-----------------------------------
The public H18 data contract is not frozen (see task
``DS-H05-001.json`` dependency note: "mark public contract fields PROVISIONAL
until Codex freezes H18").  Every symbol in :data:`PROVISIONAL_SYMBOLS` may be
renamed, re-united or re-ordered when H18 is frozen.  The module raises
``ProvisionalContractError`` if a caller asks it to pin a frozen contract
version, to make accidental dependence on an unfrozen interface loud.

COORDINATES AND UNITS (all explicit)
------------------------------------
Canonical hand frame, right-handed, used for BOTH the root/world space and each
joint's animation frame:

    +X  radial      (toward the thumb side)
    +Y  distal      (from the wrist toward the fingertips)
    +Z  dorsal      (out of the back of the hand)

with the basis right-handed by definition: ``Z = X cross Y``.

Units: metres for all lengths and positions, radians for every angle taken or
returned by the mathematics.  Degrees appear ONLY in adapter helpers whose names
end in ``_deg`` or that explicitly document a degree input (the Unity rig profile
authors its scales in degrees).  Seconds for timestamps.

The canonical frame is NOT Unity's frame and NOT a device frame.  Adapters are
required; see :func:`unity_controls_to_rotations` and the mapping-conflict list in
``research/virtual_hand/DS-H05-001.md``.
"""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "PROVISIONAL_CONTRACT_VERSION",
    "PROVISIONAL_SYMBOLS",
    "ProvisionalContractError",
    "TRACKED_JOINT_ORDER",
    "JOINT_INDEX",
    "JOINT_PARENT",
    "JOINT_COUNT",
    "TRACKED_JOINT_COUNT",
    "XRHAND_JOINT_ID_VALUE",
    "NEURALIFE_BASELINE_JOINT_VALUE",
    "NEURALIFE_BASELINE_END_MARKER",
    "NEURALIFE_BASELINE_JOINT_COUNT",
    "joint_contract_conflicts",
    "require_frozen_contract",
    "PLANNED_PUBLIC_CONTRACT_VERSION",
    "DofSpec",
    "HandKinematicModel",
    "FkResult",
    "ValidationReport",
    "forward_kinematics",
    "forward_kinematics_batch",
    "validate_joint_frame",
    "validate_bone_lengths",
    "finite_difference_jacobian",
    "analytic_jacobian",
    "jacobian_relative_error",
    "mirror_quaternion",
    "mirror_offset",
    "mirror_point",
    "mirror_rotations",
    "mirror_offsets",
    "propagate_validity",
    "unity_controls_to_rotations",
    "default_bone_offsets",
    "default_dof_specs",
    "quat_from_axes",
    "quat_from_euler_xyz",
    "quat_mul",
    "quat_rotate",
    "quat_conjugate",
    "vec_norm",
    "vec_sub",
    "vec_add",
    "vec_cross",
]


# ---------------------------------------------------------------------------
# Contract status
# ---------------------------------------------------------------------------

#: Provisional contract version for everything this module defines.
PROVISIONAL_CONTRACT_VERSION = "PROVISIONAL-0.1.0"

#: The contract version that will replace it once H18 is frozen.  Code that
#: wants to depend on a frozen interface must pass this value explicitly and
#: will be refused until H18 is actually frozen.
PLANNED_PUBLIC_CONTRACT_VERSION = "H18-1.0.0"

#: Every public name whose shape/semantics are not yet frozen by H18.
PROVISIONAL_SYMBOLS: Tuple[str, ...] = (
    "HandKinematicModel",
    "forward_kinematics",
    "validate_joint_frame",
    "validate_bone_lengths",
    "finite_difference_jacobian",
    "analytic_jacobian",
    "unity_controls_to_rotations",
    "default_bone_offsets",
    "DofSpec",
)


class ProvisionalContractError(RuntimeError):
    """Raised when a caller tries to pin an unfrozen public contract."""


def require_frozen_contract(version: str) -> None:
    """Refuse to serve a caller that believes the contract is already frozen.

    The oracle is only legitimate while it is labelled PROVISIONAL.  A caller
    that asks for :data:`PLANNED_PUBLIC_CONTRACT_VERSION` is told, loudly, that
    H18 has not frozen it yet, instead of silently receiving the provisional
    shape and building a false dependency on it.
    """
    if version == PLANNED_PUBLIC_CONTRACT_VERSION:
        raise ProvisionalContractError(
            "public contract {!r} is not frozen by H18 yet; the reference oracle "
            "is still {!r}. Do not build a frozen dependency on it. See "
            "research/virtual_hand/DS-H05-001.md, section 'Contract status'.".format(
                PLANNED_PUBLIC_CONTRACT_VERSION, PROVISIONAL_CONTRACT_VERSION
            )
        )


# ---------------------------------------------------------------------------
# Tracked joint layout
# ---------------------------------------------------------------------------
# This tuple intentionally follows the AUTHORITATIVE Unity XR Hands ordering, not
# the ordering the committed Neuralife mirror claims to have.  Verified against
# com.unity.xr.hands 1.4.3, Runtime/Enums.cs (official package source):
#
#     Invalid = 0
#     BeginMarker = 1
#     Wrist = BeginMarker = 1        <-- WRIST is the entry at 1
#     Palm = 2                       <-- PALM is at 2
#     ThumbMetacarpal = 3 ... LittleTip = 26
#     EndMarker = 27                 <-- 27, and NOT a usable count
#
# with XRHandJointIDUtility.ToIndex(id) = id - 1 and FromIndex(i) = i + 1, so a
# layout array holds 26 entries indexed 0..25 for joint ids 1..26.
#
# CONFLICT (see DS-H05-001.md "Unity mapping conflicts", item C1): the committed
# baseline Assets/VirtualHand/Scripts/Runtime/Tracking/HandJointRetargeter.cs
# declares `Palm = 1, Wrist = 2` and `EndMarker = 26`.  Indices 3..26 agree with
# Unity; indices 1 and 2 are swapped.  This module follows Unity, because the
# oracle must match the sensor contract it is meant to adjudicate.
#
# Because index 0 is the `Invalid` sentinel, this tuple has 27 slots (0..26) and
# exactly 26 REAL joints (1..26), which is the documented XR Hands joint count
# ("The 26 tracked points of the hand").  JOINT_COUNT below is the SLOT count,
# matching Neuralife's TrackedJoint.JointCount, and is not a joint count.

TRACKED_JOINT_ORDER: Tuple[str, ...] = (
    "Invalid",              # 0  -- sentinel, never a real joint
    "Wrist",                # 1  -- XRHandJointID.Wrist == BeginMarker == 1
    "Palm",                 # 2  -- XRHandJointID.Palm == 2
    "ThumbMetacarpal",      # 3
    "ThumbProximal",        # 4
    "ThumbDistal",          # 5
    "ThumbTip",             # 6
    "IndexMetacarpal",      # 7
    "IndexProximal",        # 8
    "IndexIntermediate",    # 9
    "IndexDistal",          # 10
    "IndexTip",             # 11
    "MiddleMetacarpal",     # 12
    "MiddleProximal",       # 13
    "MiddleIntermediate",   # 14
    "MiddleDistal",         # 15
    "MiddleTip",            # 16
    "RingMetacarpal",       # 17
    "RingProximal",         # 18
    "RingIntermediate",     # 19
    "RingDistal",           # 20
    "RingTip",              # 21
    "LittleMetacarpal",     # 22
    "LittleProximal",       # 23
    "LittleIntermediate",   # 24
    "LittleDistal",         # 25
    "LittleTip",            # 26
)

JOINT_INDEX: Dict[str, int] = {name: i for i, name in enumerate(TRACKED_JOINT_ORDER)}

#: Authoritative Unity XRHandJointID integer value per joint name, verified
#: against com.unity.xr.hands 1.4.3 Runtime/Enums.cs.  Identical to JOINT_INDEX
#: here by construction; kept as a separate, explicitly-cited table so that a
#: test can compare it against the committed Neuralife mirror and fail loudly if
#: either side drifts.
XRHAND_JOINT_ID_VALUE: Dict[str, int] = dict(JOINT_INDEX)

#: The integer values the COMMITTED Neuralife baseline claims, transcribed from
#: Assets/VirtualHand/Scripts/Runtime/Tracking/HandJointRetargeter.cs at the VH72
#: gitlink b7f6a04 (blob 8bf5c8941829d1b6604062636ee994bf424c1859, identical to
#: main's Game04 gitlink fab911f).  Only entries that DIFFER from Unity are
#: listed; everything else agrees.  See conflict C1 in DS-H05-001.md.
NEURALIFE_BASELINE_JOINT_VALUE: Dict[str, int] = {
    "Palm": 1,        # Unity says 2
    "Wrist": 2,       # Unity says 1
}

#: The value the committed baseline gives TrackedJoint.EndMarker (Unity: 27).
NEURALIFE_BASELINE_END_MARKER: int = 26

#: The value the committed baseline gives TrackedJoint.JointCount (an array slot
#: count, not a joint count; Unity's EndMarker is 27 and its joint count is 26).
NEURALIFE_BASELINE_JOINT_COUNT: int = 27

#: Number of array slots, including the Invalid sentinel
#: (== Neuralife's TrackedJoint.JointCount == 27).
JOINT_COUNT = len(TRACKED_JOINT_ORDER)

#: Number of REAL tracked joints, i.e. excluding the Invalid sentinel.  Matches
#: the XR Hands documentation's "26 tracked points of the hand".
TRACKED_JOINT_COUNT = JOINT_COUNT - 1


def joint_contract_conflicts() -> List[str]:
    """Human-readable differences between this oracle and the committed baseline.

    Empty when the committed Neuralife ``TrackedJoint`` mirror agrees with the
    authoritative Unity ``XRHandJointID`` ordering.  The test suite asserts this
    returns exactly the two known index swaps, so that the conflict cannot be
    silently "fixed" in one place and forgotten in the other.
    """
    conflicts: List[str] = []
    for name, baseline_value in sorted(NEURALIFE_BASELINE_JOINT_VALUE.items()):
        unity_value = XRHAND_JOINT_ID_VALUE[name]
        if baseline_value != unity_value:
            conflicts.append(
                "C1 joint index: {} is {} in Neuralife TrackedJoint but {} in "
                "Unity XRHandJointID".format(name, baseline_value, unity_value)
            )
    if NEURALIFE_BASELINE_END_MARKER != TRACKED_JOINT_COUNT + 1:
        conflicts.append(
            "C2 EndMarker: Neuralife declares {} but Unity EndMarker is {}, and "
            "the documented (TrackedJoint)(int)xrJointId cast is therefore out "
            "of range for the last joint".format(
                NEURALIFE_BASELINE_END_MARKER, TRACKED_JOINT_COUNT + 1
            )
        )
    return conflicts


#: Real tracked joints are indices 1..26 inclusive.
REAL_JOINT_INDICES: Tuple[int, ...] = tuple(range(1, JOINT_COUNT))

#: The four non-thumb fingers, in ulnar-to-radial-agnostic source order.
FINGER_NAMES: Tuple[str, ...] = ("Index", "Middle", "Ring", "Little")

#: Root joint.  The wrist carries the root pose supplied by tracking.
ROOT_JOINT = JOINT_INDEX["Wrist"]

#: Explicit parent graph, index -> parent index (None for the root).
#:
#: Topology (PROVISIONAL):
#:
#:   Wrist -> Palm -> {Thumb,Index,Middle,Ring,Little}Metacarpal -> phalanges
#:
#: The thumb has FOUR joints (Metacarpal, Proximal, Distal, Tip) while each other
#: finger has FIVE (Metacarpal, Proximal, Intermediate, Distal, Tip).  That
#: asymmetry is real, not a bug: the thumb has no separate intermediate phalanx.
JOINT_PARENT: Dict[int, Optional[int]] = {
    JOINT_INDEX["Palm"]: ROOT_JOINT,
    ROOT_JOINT: None,
    JOINT_INDEX["ThumbMetacarpal"]: JOINT_INDEX["Palm"],
    JOINT_INDEX["ThumbProximal"]: JOINT_INDEX["ThumbMetacarpal"],
    JOINT_INDEX["ThumbDistal"]: JOINT_INDEX["ThumbProximal"],
    JOINT_INDEX["ThumbTip"]: JOINT_INDEX["ThumbDistal"],
}

for _finger in FINGER_NAMES:
    _mc = JOINT_INDEX[_finger + "Metacarpal"]
    _prox = JOINT_INDEX[_finger + "Proximal"]
    _inter = JOINT_INDEX[_finger + "Intermediate"]
    _dist = JOINT_INDEX[_finger + "Distal"]
    _tip = JOINT_INDEX[_finger + "Tip"]
    JOINT_PARENT[_mc] = JOINT_INDEX["Palm"]
    JOINT_PARENT[_prox] = _mc
    JOINT_PARENT[_inter] = _prox
    JOINT_PARENT[_dist] = _inter
    JOINT_PARENT[_tip] = _dist

del _finger, _mc, _prox, _inter, _dist, _tip

#: Every non-root joint has exactly one parent edge with a rest offset.
PARENT_EDGE_JOINTS: Tuple[int, ...] = tuple(
    sorted(i for i, p in JOINT_PARENT.items() if p is not None)
)


def _children_map() -> Dict[int, List[int]]:
    out: Dict[int, List[int]] = {i: [] for i in range(JOINT_COUNT)}
    for joint, parent in JOINT_PARENT.items():
        if parent is not None:
            out[parent].append(joint)
    for v in out.values():
        v.sort()
    return out


JOINT_CHILDREN: Dict[int, List[int]] = _children_map()


# ---------------------------------------------------------------------------
# Minimal vector / quaternion algebra (doubles, tuple-based, no NumPy)
# ---------------------------------------------------------------------------
# A quaternion is a 4-tuple (w, x, y, z).  A vector is a 3-tuple (x, y, z).

Vec3 = Tuple[float, float, float]
Quat = Tuple[float, float, float, float]

IDENTITY_QUAT: Quat = (1.0, 0.0, 0.0, 0.0)
ZERO_VEC: Vec3 = (0.0, 0.0, 0.0)


def vec_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vec_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vec_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def vec_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vec_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vec_norm(a: Vec3) -> float:
    return math.sqrt(vec_dot(a, a))


def vec_length(a: Vec3) -> float:
    """Euclidean length of a 3-vector."""
    return vec_norm(a)


def quat_mul(a: Quat, b: Quat) -> Quat:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_conjugate(q: Quat) -> Quat:
    return (q[0], -q[1], -q[2], -q[3])


def quat_norm(q: Quat) -> float:
    return math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])


def quat_is_finite(q: Quat) -> bool:
    return all(math.isfinite(c) for c in q)


def quat_normalize(q: Quat, tol: float = 1e-9) -> Quat:
    """Return ``q`` scaled to unit length.

    Raises:
        ValueError: if the quaternion is non-finite or (numerically) zero.
    """
    if not quat_is_finite(q):
        raise ValueError("non-finite quaternion rejected: {!r}".format(q))
    n = quat_norm(q)
    if n <= tol:
        raise ValueError(
            "degenerate (near-zero norm {:.3e}) quaternion rejected: {!r}".format(n, q)
        )
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def quat_rotate(q: Quat, v: Vec3) -> Vec3:
    """Rotate vector ``v`` by unit quaternion ``q``.

    Uses the cross-product form ``v + 2 w (u x v) + 2 (u x (u x v))`` with
    ``u = (x, y, z)``, which is cheaper and numerically steadier than building a
    full rotation matrix for a single vector.
    """
    w, x, y, z = q
    u = (x, y, z)
    uv = vec_cross(u, v)
    uuv = vec_cross(u, uv)
    return vec_add(v, vec_add(vec_scale(uv, 2.0 * w), vec_scale(uuv, 2.0)))


def quat_from_axis_angle(axis: Vec3, angle_rad: float) -> Quat:
    """Unit quaternion for a rotation of ``angle_rad`` about ``axis``."""
    n = vec_norm(axis)
    if n <= 1e-15:
        raise ValueError("rotation axis must be non-zero; got {!r}".format(axis))
    ax, ay, az = axis[0] / n, axis[1] / n, axis[2] / n
    h = 0.5 * angle_rad
    s = math.sin(h)
    return (math.cos(h), ax * s, ay * s, az * s)


def quat_from_euler_xyz(a: float, b: float, c: float) -> Quat:
    """Local rotation ``Rz(c) * Ry(b) * Rx(a)`` (radians).

    This is exactly the composition order Unity's ``HandRigDriver.ProfileDelta``
    documents ("Composed in Blender XYZ order Rz(sz) * Ry(sy) * Rx(sx)"), so the
    three angles keep the intuitive meaning of the rig profile's per-axis scales:

        a  rotation about the local X axis  (finger flex / curl)
        b  rotation about the local Y axis  (twist / thumb opposition)
        c  rotation about the local Z axis  (lateral spread)

    The axes are the FIXED axes of the joint's rest frame, which is what makes the
    analytic Jacobian in :func:`analytic_jacobian` simple and exact.

    Gimbal note: this parameterisation is singular when ``|b| = pi/2`` (a and c
    then describe the same rotation).  Adapters that read Euler angles out of a
    quaternion are gimbal-sensitive near that pose; see
    :func:`validate_joint_frame`, which warns when |b| approaches pi/2.
    """
    qx = quat_from_axis_angle((1.0, 0.0, 0.0), a)
    qy = quat_from_axis_angle((0.0, 1.0, 0.0), b)
    qz = quat_from_axis_angle((0.0, 0.0, 1.0), c)
    return quat_mul(quat_mul(qz, qy), qx)


def quat_from_axes(rotations: Sequence[Tuple[str, float]]) -> Quat:
    """Compose ``(axis_letter, angle_rad)`` pairs in the given order.

    ``axis_letter`` is one of ``"x"``, ``"y"``, ``"z"``.  Pairs are composed
    left-to-right in the matrix sense, so ``[("x", a), ("z", c)]`` means
    ``Rz(c) * Rx(a)``.
    """
    q = IDENTITY_QUAT
    for axis, angle in rotations:
        key = axis.strip().lower()
        if key == "x":
            axis_vec: Vec3 = (1.0, 0.0, 0.0)
        elif key == "y":
            axis_vec = (0.0, 1.0, 0.0)
        elif key == "z":
            axis_vec = (0.0, 0.0, 1.0)
        else:
            raise ValueError("axis must be 'x', 'y' or 'z'; got {!r}".format(axis))
        q = quat_mul(q, quat_from_axis_angle(axis_vec, angle))
    return q


# ---------------------------------------------------------------------------
# Handedness / mirror
# ---------------------------------------------------------------------------
# The left hand is the mirror image of the right hand.  A mirror is a reflection,
# i.e. an orthogonal transform with determinant -1, so it CANNOT be represented by
# a quaternion and joint rotations cannot simply be copied between hands.  They
# must be CONJUGATED by the reflection.
#
# Canonical mirror plane: the Y-Z plane of the canonical hand frame (normal = +X,
# the radial axis).  The reflection is therefore
#
#     S = diag(-1, +1, +1)          p -> S p = (-p_x, p_y, p_z)
#
# Conjugating a rotation by this reflection has a very simple closed form.  For a
# unit quaternion q = (cos(t/2), sin(t/2) n) representing a rotation of t about n,
# S R S is a rotation about S n by -t (the angle flips because det S = -1), which
# equals a rotation about -S n by +t.  Working it through:
#
#     S q S = (w, +x, -y, -z)
#
# So mirroring a rotation is "keep X, negate Y and Z" -- which is exactly the
# relationship between the two anatomical sides of Unity's HandRigDriver
# (``anatomicalSide`` negates the Y and Z Euler components only and leaves X
# curl's sign alone).  That agreement is verified numerically in the test suite.

#: Index of the canonical mirror-plane normal inside the (x, y, z) triple.
MIRROR_AXIS = 0  # +X, the radial axis


def mirror_quaternion(q: Quat) -> Quat:
    """Conjugate rotation ``q`` by the canonical mirror ``S = diag(-1, 1, 1)``.

    Returns ``(w, x, -y, -z)``.  The result is still a proper rotation, so a
    mirrored chain remains a valid kinematic chain.
    """
    return (q[0], q[1], -q[2], -q[3])


def mirror_offset(o: Vec3) -> Vec3:
    """Reflect a rest offset across the canonical mirror plane."""
    return (-o[0], o[1], o[2])


def mirror_point(p: Vec3) -> Vec3:
    """Reflect a world position across the canonical mirror plane."""
    return (-p[0], p[1], p[2])


def mirror_rotations(rotations: Dict[int, Quat]) -> Dict[int, Quat]:
    """Mirror a whole joint-rotation dictionary.  See :func:`mirror_quaternion`."""
    return {joint: mirror_quaternion(q) for joint, q in rotations.items()}


def mirror_offsets(offsets: Dict[int, Vec3]) -> Dict[int, Vec3]:
    """Mirror a whole rest-offset dictionary.  See :func:`mirror_offset`."""
    return {joint: mirror_offset(o) for joint, o in offsets.items()}


# ---------------------------------------------------------------------------
# Default (SYNTHETIC) bone offsets
# ---------------------------------------------------------------------------
# These are hand-written, plausible adult values in METRES.  They are NOT
# anthropometric measurements, NOT derived from a subject, and NOT device data.
# They exist so the oracle is runnable and so the arithmetic is exercised; a real
# deployment must supply measured or reference-table offsets.
#
# The metacarpal fan (Palm -> each Metacarpal) requires a full 3-vector offset,
# because the four metacarpals are separated laterally as well as distally.  A
# single scalar "bone length" cannot place them.  This is a genuine refinement of
# the task's stated input list ("bone lengths in metres") and is reported in the
# mapping-conflict list.

#: Palm fan lateral (X, radial) / distal (Y) placement of each metacarpal base.
_METACARPAL_ANCHORS: Dict[str, Vec3] = {
    "Thumb": (0.0240, 0.0090, -0.0060),
    "Index": (0.0170, 0.0630, 0.0000),
    "Middle": (0.0030, 0.0660, 0.0000),
    "Ring": (-0.0100, 0.0620, 0.0000),
    "Little": (-0.0210, 0.0540, -0.0020),
}

#: Phalanx lengths (metres), applied along the parent joint's +Y (distal) axis.
_PHALANX_LENGTHS: Dict[str, float] = {
    # thumb: Metacarpal->Proximal, Proximal->Distal, Distal->Tip
    "ThumbMetacarpal": 0.0330,
    "ThumbProximal": 0.0310,
    "ThumbDistal": 0.0230,
    # other fingers: Metacarpal->Proximal, ->Intermediate, ->Distal, ->Tip
    "IndexMetacarpal": 0.0080,
    "IndexProximal": 0.0390,
    "IndexIntermediate": 0.0230,
    "IndexDistal": 0.0180,
    "MiddleMetacarpal": 0.0070,
    "MiddleProximal": 0.0430,
    "MiddleIntermediate": 0.0260,
    "MiddleDistal": 0.0190,
    "RingMetacarpal": 0.0060,
    "RingProximal": 0.0390,
    "RingIntermediate": 0.0240,
    "RingDistal": 0.0180,
    "LittleMetacarpal": 0.0050,
    "LittleProximal": 0.0310,
    "LittleIntermediate": 0.0190,
    "LittleDistal": 0.0160,
}

#: Distance from the wrist joint to the palm (metacarpal head) joint.
PALM_FROM_WRIST_M: Vec3 = (0.0, 0.0220, 0.0)


def default_bone_offsets() -> Dict[int, Vec3]:
    """Rest offset of every non-root joint, in its parent's rest frame (metres).

    SYNTHETIC placeholders.  Deterministic and dependency-free.  Keyed by the
    child joint index (the joint whose parent edge this offset describes), which
    makes the dictionary directly indexable during forward kinematics.
    """
    offsets: Dict[int, Vec3] = {JOINT_INDEX["Palm"]: PALM_FROM_WRIST_M}

    for finger, anchor in _METACARPAL_ANCHORS.items():
        offsets[JOINT_INDEX[finger + "Metacarpal"]] = anchor

    offsets[JOINT_INDEX["ThumbProximal"]] = (0.0, _PHALANX_LENGTHS["ThumbMetacarpal"], 0.0)
    offsets[JOINT_INDEX["ThumbDistal"]] = (0.0, _PHALANX_LENGTHS["ThumbProximal"], 0.0)
    offsets[JOINT_INDEX["ThumbTip"]] = (0.0, _PHALANX_LENGTHS["ThumbDistal"], 0.0)

    for finger in FINGER_NAMES:
        offsets[JOINT_INDEX[finger + "Proximal"]] = (
            0.0,
            _PHALANX_LENGTHS[finger + "Metacarpal"],
            0.0,
        )
        offsets[JOINT_INDEX[finger + "Intermediate"]] = (
            0.0,
            _PHALANX_LENGTHS[finger + "Proximal"],
            0.0,
        )
        offsets[JOINT_INDEX[finger + "Distal"]] = (
            0.0,
            _PHALANX_LENGTHS[finger + "Intermediate"],
            0.0,
        )
        offsets[JOINT_INDEX[finger + "Tip"]] = (
            0.0,
            _PHALANX_LENGTHS[finger + "Distal"],
            0.0,
        )
    return offsets


def average_bone_length(offsets: Dict[int, Vec3]) -> float:
    """Mean rest-offset length over all non-root joints (metres)."""
    if not offsets:
        return 0.0
    return sum(vec_norm(o) for o in offsets.values()) / float(len(offsets))


def validate_bone_lengths(lengths_m: Dict[str, float]) -> List[str]:
    """Reject zero, negative or non-finite SCALAR bone lengths (metres).

    A true bone length is a magnitude and cannot be negative, so a caller who
    supplies a negative number has a units or sign bug.  This is checked on the
    scalar input because once a length has been folded into a 3-vector offset its
    sign is no longer recoverable: ``vec_norm`` is always >= 0, so a "negative
    length" offset like ``(0, -0.02, 0)`` has a perfectly positive norm and would
    slip through a norm-only check.  Both checks are therefore applied:

      * this function on scalar lengths, and
      * the positive-norm check inside :func:`forward_kinematics`.

    Args:
        lengths_m: name -> length in metres.

    Returns:
        A list of human-readable problems; empty when every length is usable.
    """
    problems: List[str] = []
    for name, length in lengths_m.items():
        if not isinstance(length, (int, float)) or isinstance(length, bool):
            problems.append("bone length {} is not a number: {!r}".format(name, length))
            continue
        if not math.isfinite(float(length)):
            problems.append("non-finite bone length {}: {!r}".format(name, length))
            continue
        if float(length) <= 0.0:
            problems.append(
                "zero or negative bone length rejected: {} = {!r} m".format(name, length)
            )
    return problems


# ---------------------------------------------------------------------------
# Anatomical bounds
# ---------------------------------------------------------------------------
# Bounds are given in DEGREES here because their authoritative source authors them
# in degrees, and are converted to radians by the model.  Source: the committed
# Unity rig calibration asset
#
#     Assets/VirtualHand/Resources/Rig/hand_rig_profile.json   (version 2)
#
# whose channel ``scale`` field is documented in-file as "degrees at
# |control - rest| = 1.0".  Using that asset ties the oracle's limits to the same
# numbers the Unity rig actually bends with, instead of inventing limits.
#
# CAVEAT (reported in the conflict list): the rig profile's own channel-to-bone
# placement is authored for visual calibration and is not verified anatomy.  The
# bounds below are therefore PROVISIONAL and are marked as engineering-derived
# from that asset, not as clinical ranges of motion.

#: (min_deg, max_deg) per (joint name, axis letter).
PROVISIONAL_ANATOMICAL_BOUNDS_DEG: Dict[Tuple[str, str], Tuple[float, float]] = {
    # Thumb -- profile: Thumb1 X (90), Thumb2 X (90), Thumb3 X (114), Thumb1 Y twist (160, rest 0.5)
    ("ThumbMetacarpal", "x"): (0.0, 90.0),
    ("ThumbMetacarpal", "y"): (-80.0, 80.0),   # +-0.5 control * 160 deg
    ("ThumbProximal", "x"): (0.0, 90.0),
    ("ThumbDistal", "x"): (0.0, 114.0),
    # The thumb has no spread channel in the profile; abduction is carried by the
    # CMC (Thumb1).  These are additive allowances, not profile-sourced.
    ("ThumbMetacarpal", "z"): (-45.0, 45.0),
}

#: Per-finger MCP / PIP / DIP flex bounds and spread half-range,
#: transcribed from hand_rig_profile.json channel scales.
_FINGER_PROFILE_DEG: Dict[str, Tuple[float, float, float, float]] = {
    # finger:  (MCP flex, PIP flex, DIP flex, spread scale)
    "Index":  (75.0, 85.0, 109.0, 80.0),
    "Middle": (75.0, 88.0, 90.0, 80.0),
    "Ring":   (75.0, 85.0, 87.0, 80.0),
    "Little": (110.0, 117.0, 119.0, 128.0),
}

for _finger, (_mcp, _pip, _dip, _spread) in _FINGER_PROFILE_DEG.items():
    PROVISIONAL_ANATOMICAL_BOUNDS_DEG[(_finger + "Proximal", "x")] = (0.0, _mcp)
    PROVISIONAL_ANATOMICAL_BOUNDS_DEG[(_finger + "Intermediate", "x")] = (0.0, _pip)
    PROVISIONAL_ANATOMICAL_BOUNDS_DEG[(_finger + "Distal", "x")] = (0.0, _dip)
    # Spread sits at the spread channel's own bone in the profile (the middle
    # phalanx); see the conflict list.  Half-range = 0.5 control * scale.
    PROVISIONAL_ANATOMICAL_BOUNDS_DEG[(_finger + "Intermediate", "z")] = (
        -0.5 * _spread,
        0.5 * _spread,
    )

del _finger, _mcp, _pip, _dip, _spread


# ---------------------------------------------------------------------------
# Degrees of freedom
# ---------------------------------------------------------------------------


class DofSpec:
    """A single rotational degree of freedom: one joint, one local axis.

    Attributes:
        joint: tracked-joint index.
        axis: ``"x"`` (flex), ``"y"`` (twist) or ``"z"`` (spread).
        name: stable human-readable name, e.g. ``"IndexProximal.flex"``.
        bounds_rad: ``(min, max)`` in radians, or ``None`` when unbounded.
    """

    __slots__ = ("joint", "axis", "name", "bounds_rad")

    def __init__(
        self,
        joint: int,
        axis: str,
        name: str,
        bounds_rad: Optional[Tuple[float, float]] = None,
    ) -> None:
        self.joint = joint
        self.axis = axis
        self.name = name
        self.bounds_rad = bounds_rad

    def clamp(self, angle_rad: float) -> float:
        """Clamp ``angle_rad`` into this DOF's anatomical bounds."""
        if self.bounds_rad is None:
            return angle_rad
        lo, hi = self.bounds_rad
        return lo if angle_rad < lo else (hi if angle_rad > hi else angle_rad)

    def is_within_bounds(self, angle_rad: float, tol: float = 1e-12) -> bool:
        if self.bounds_rad is None:
            return True
        lo, hi = self.bounds_rad
        return (lo - tol) <= angle_rad <= (hi + tol)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "DofSpec(joint={!r}, axis={!r}, name={!r})".format(
            self.joint, self.axis, self.name
        )


_AXIS_LONG_NAME = {"x": "flex", "y": "twist", "z": "spread"}


def default_dof_specs() -> List[DofSpec]:
    """The default per-joint DOF set, with bounds from the rig profile.

    PROVISIONAL.  The set mirrors the axes the committed Unity rig profile
    actually drives: flexion on every phalanx, spread on the four fingers, and
    twist on the thumb's CMC.  Joints with no profile channel (metacarpals,
    fingertips, palm) contribute no DOF, because the rig never bends them.
    """
    specs: List[DofSpec] = []

    def add(joint_name: str, axis: str) -> None:
        key = (joint_name, axis)
        degrees = PROVISIONAL_ANATOMICAL_BOUNDS_DEG.get(key)
        bounds_rad = None
        if degrees is not None:
            bounds_rad = (math.radians(degrees[0]), math.radians(degrees[1]))
        specs.append(
            DofSpec(
                joint=JOINT_INDEX[joint_name],
                axis=axis,
                name="{}.{}".format(joint_name, _AXIS_LONG_NAME[axis]),
                bounds_rad=bounds_rad,
            )
        )

    add("ThumbMetacarpal", "x")
    add("ThumbMetacarpal", "y")
    add("ThumbMetacarpal", "z")
    add("ThumbProximal", "x")
    add("ThumbDistal", "x")

    for finger in FINGER_NAMES:
        add(finger + "Proximal", "x")
        add(finger + "Intermediate", "x")
        add(finger + "Distal", "x")
        add(finger + "Intermediate", "z")

    return specs


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class HandKinematicModel:
    """Explicit parent-graph kinematic model of ONE hand.

    The model owns topology, rest offsets, bounds and DOF ordering.  It is
    side-agnostic: a left hand is produced by mirroring the inputs (see
    :func:`mirror_quaternion` / :func:`mirror_offset`), not by a separate model.

    Args:
        bone_offsets: child-joint index -> rest offset in the parent's rest frame,
            metres.  Defaults to :func:`default_bone_offsets`.
        rest_rotations: joint index -> fixed bind rotation applied before the
            animated rotation.  Defaults to identity everywhere, which matches
            the canonical frame being the bind frame.
        dof_specs: ordered DOF list.  Defaults to :func:`default_dof_specs`.
        name: label used in reports.

    All inputs are copied; the model never mutates caller data.
    """

    def __init__(
        self,
        bone_offsets: Optional[Dict[int, Vec3]] = None,
        rest_rotations: Optional[Dict[int, Quat]] = None,
        dof_specs: Optional[Sequence[DofSpec]] = None,
        name: str = "provisional-hand",
    ) -> None:
        self.name = name
        self.contract_version = PROVISIONAL_CONTRACT_VERSION
        self.bone_offsets: Dict[int, Vec3] = dict(
            default_bone_offsets() if bone_offsets is None else bone_offsets
        )
        self.rest_rotations: Dict[int, Quat] = dict(rest_rotations or {})
        self.dof_specs: List[DofSpec] = list(dof_specs or default_dof_specs())

    # -- topology helpers ---------------------------------------------------

    @staticmethod
    def parent_of(joint: int) -> Optional[int]:
        return JOINT_PARENT.get(joint)

    @staticmethod
    def ancestors_of(joint: int) -> List[int]:
        """Ancestors of ``joint``, nearest parent first, excluding ``joint``."""
        out: List[int] = []
        cur = JOINT_PARENT.get(joint)
        guard = 0
        while cur is not None:
            out.append(cur)
            cur = JOINT_PARENT.get(cur)
            guard += 1
            if guard > JOINT_COUNT:
                raise RuntimeError("parent graph contains a cycle at joint {}".format(joint))
        return out

    @staticmethod
    def is_ancestor(ancestor: int, joint: int) -> bool:
        return ancestor in HandKinematicModel.ancestors_of(joint)

    def dof_layout(self) -> List[Tuple[DofSpec, int]]:
        """``(spec, parameter_index)`` pairs in deterministic parameter order."""
        return [(spec, i) for i, spec in enumerate(self.dof_specs)]

    def dof_index_by_name(self) -> Dict[str, int]:
        return {spec.name: i for i, spec in enumerate(self.dof_specs)}

    def bounds_violations(
        self, params_rad: Sequence[float], tol: float = 1e-9
    ) -> List[str]:
        """Names of DOFs whose parameter lies outside its anatomical bounds."""
        bad: List[str] = []
        for spec, idx in self.dof_layout():
            if idx < len(params_rad) and not spec.is_within_bounds(params_rad[idx], tol):
                lo, hi = spec.bounds_rad  # type: ignore[misc]
                bad.append(
                    "{}={:.6f} rad outside [{:.6f}, {:.6f}]".format(
                        spec.name, params_rad[idx], lo, hi
                    )
                )
        return bad

    def clamp_params(self, params_rad: Sequence[float]) -> List[float]:
        """Clamp every parameter into its anatomical bounds."""
        out = list(params_rad)
        for spec, idx in self.dof_layout():
            if idx < len(out):
                out[idx] = spec.clamp(out[idx])
        return out

    def rotations_from_params(self, params_rad: Sequence[float]) -> Dict[int, Quat]:
        """Build per-joint local rotations from a flat parameter vector.

        A joint with no DOF, or with all-zero parameters, gets the identity
        rotation.  Missing trailing parameters are treated as zero.

        Composition per joint is ``Rz(c) * Ry(b) * Rx(a)`` (see
        :func:`quat_from_euler_xyz`), where ``a``/``b``/``c`` are the flex /
        twist / spread parameters assigned to that joint.
        """
        angles: Dict[int, Dict[str, float]] = {}
        for spec, idx in self.dof_layout():
            angle = params_rad[idx] if idx < len(params_rad) else 0.0
            angles.setdefault(spec.joint, {})[spec.axis] = angle

        rotations: Dict[int, Quat] = {}
        for joint, axes in angles.items():
            rotations[joint] = quat_from_euler_xyz(
                axes.get("x", 0.0), axes.get("y", 0.0), axes.get("z", 0.0)
            )
        return rotations


# ---------------------------------------------------------------------------
# Forward kinematics
# ---------------------------------------------------------------------------


class FkResult:
    """Output of :func:`forward_kinematics`.

    Attributes:
        positions: joint index -> world position (metres).
        orientations: joint index -> world orientation quaternion.
        anim_frame_rotations: joint index -> world rotation of the frame the
            joint's local X/Y/Z rotation axes live in.  This is the "F_k" of the
            analytic Jacobian derivation.
        validity_in: joint index -> caller-supplied validity.
        validity: joint index -> propagated validity (self AND all ancestors).
        invalid_ancestors: joint index -> ancestors that were invalid.
        handedness: ``"right"`` or ``"left"``.
        contract_version: always PROVISIONAL.
    """

    __slots__ = (
        "positions",
        "orientations",
        "anim_frame_rotations",
        "validity_in",
        "validity",
        "invalid_ancestors",
        "handedness",
        "contract_version",
    )

    def __init__(
        self,
        positions: Dict[int, Vec3],
        orientations: Dict[int, Quat],
        anim_frame_rotations: Dict[int, Quat],
        validity_in: Dict[int, bool],
        validity: Dict[int, bool],
        invalid_ancestors: Dict[int, List[int]],
        handedness: str,
    ) -> None:
        self.positions = positions
        self.orientations = orientations
        self.anim_frame_rotations = anim_frame_rotations
        self.validity_in = validity_in
        self.validity = validity
        self.invalid_ancestors = invalid_ancestors
        self.handedness = handedness
        self.contract_version = PROVISIONAL_CONTRACT_VERSION

    def position(self, joint_name_or_index) -> Vec3:
        idx = (
            joint_name_or_index
            if isinstance(joint_name_or_index, int)
            else JOINT_INDEX[joint_name_or_index]
        )
        return self.positions[idx]

    def valid(self, joint_name_or_index) -> bool:
        idx = (
            joint_name_or_index
            if isinstance(joint_name_or_index, int)
            else JOINT_INDEX[joint_name_or_index]
        )
        return self.validity[idx]

    def all_valid(self) -> bool:
        return all(self.validity[i] for i in REAL_JOINT_INDICES)

    def valid_positions(self) -> Dict[int, Vec3]:
        """Only the positions whose propagated validity is true."""
        return {j: p for j, p in self.positions.items() if self.validity[j]}


def propagate_validity(
    validity_in: Dict[int, bool],
) -> Tuple[Dict[int, bool], Dict[int, List[int]]]:
    """Propagate joint validity down the kinematic tree.

    A joint is valid only if IT AND EVERY ANCESTOR is valid.  This is the
    "100% invalid ancestors propagate invalidity" acceptance metric: a fingertip
    cannot be trusted when the wrist it hangs from was not measured, because its
    world position depends on an unmeasured parent transform.

    Returns:
        ``(validity_out, invalid_ancestors)`` where ``invalid_ancestors[j]`` is
        the list of ``j``'s ancestors that were invalid, nearest first.
    """
    validity_out: Dict[int, bool] = {}
    invalid_ancestors: Dict[int, List[int]] = {}

    for joint in range(JOINT_COUNT):
        bad: List[int] = []
        for anc in HandKinematicModel.ancestors_of(joint):
            if not validity_in.get(anc, True):
                bad.append(anc)
        invalid_ancestors[joint] = bad
        validity_out[joint] = bool(validity_in.get(joint, True)) and not bad

    return validity_out, invalid_ancestors


def forward_kinematics(
    model: HandKinematicModel,
    root_position: Vec3 = ZERO_VEC,
    root_rotation: Quat = IDENTITY_QUAT,
    joint_rotations: Optional[Dict[int, Quat]] = None,
    bone_offsets: Optional[Dict[int, Vec3]] = None,
    validity: Optional[Dict[int, bool]] = None,
    handedness: str = "right",
    clamp_to_bounds: bool = False,
) -> FkResult:
    """Batched-homogeneous-transform forward kinematics for ONE hand.

    Each joint's world transform is the parent's world transform composed with
    the joint's rest offset and local rotation:

        p_j = p_parent + Q_parent * o_j
        Q_j = Q_parent * R_rest_j * R_local_j
        F_j = Q_parent * R_rest_j                (rotation axes of R_local_j)

    The root joint (the wrist) takes ``root_position`` / ``root_rotation``
    directly and contributes no offset.

    Args:
        model: the kinematic model.
        root_position: wrist position in metres, canonical frame.
        root_rotation: wrist orientation, canonical frame.
        joint_rotations: joint index -> local rotation quaternion.  Joints absent
            from the mapping get identity.  Non-finite quaternions are REJECTED.
        bone_offsets: overrides ``model.bone_offsets`` for this call.
        validity: joint index -> bool.  Missing entries default to ``True``.
        handedness: ``"right"`` or ``"left"``; recorded in the result and used to
            label provenance.  It does NOT silently transform geometry -- pass
            already-mirrored rotations/offsets (use :func:`mirror_rotations` and
            :func:`mirror_offsets`) so that the mirror is an explicit, testable
            choice rather than a hidden convention.
        clamp_to_bounds: when True, ``joint_rotations`` is ignored and the caller
            must go through :meth:`HandKinematicModel.rotations_from_params`.
            Provided so that clamping can never be silently applied to quaternion
            input which has no bound representation.

    Returns:
        :class:`FkResult`.

    Raises:
        ValueError: on a non-finite root pose, a non-finite joint quaternion, or a
            non-positive rest offset on a REACHABLE edge.
    """
    if handedness not in ("right", "left"):
        raise ValueError("handedness must be 'right' or 'left'; got {!r}".format(handedness))
    if clamp_to_bounds:
        raise ValueError(
            "clamp_to_bounds is not meaningful for quaternion input; build "
            "rotations with HandKinematicModel.rotations_from_params and clamp "
            "the parameter vector instead."
        )

    if not all(math.isfinite(c) for c in root_position):
        raise ValueError("non-finite root position rejected: {!r}".format(root_position))
    root_rotation = quat_normalize(root_rotation)

    offsets = model.bone_offsets if bone_offsets is None else bone_offsets
    rotations = joint_rotations or {}

    clean_rotations: Dict[int, Quat] = {}
    for joint, q in rotations.items():
        if not quat_is_finite(q):
            raise ValueError(
                "non-finite joint rotation rejected at joint {} ({!r})".format(joint, q)
            )
        clean_rotations[joint] = quat_normalize(q)

    positions: Dict[int, Vec3] = {}
    orientations: Dict[int, Quat] = {}
    anim_frames: Dict[int, Quat] = {}

    # ---- root ----
    positions[ROOT_JOINT] = (root_position[0], root_position[1], root_position[2])
    orientations[ROOT_JOINT] = root_rotation
    anim_frames[ROOT_JOINT] = root_rotation

    # ---- remaining joints, parents before children ----
    for joint in _topological_order():
        if joint == ROOT_JOINT:
            continue
        parent = JOINT_PARENT[joint]
        assert parent is not None  # only the root has no parent

        offset = offsets.get(joint)
        if offset is None:
            raise ValueError(
                "no rest offset supplied for joint {} ({})".format(
                    joint, TRACKED_JOINT_ORDER[joint]
                )
            )
        if not all(math.isfinite(c) for c in offset):
            raise ValueError(
                "non-finite rest offset rejected at joint {} ({!r})".format(joint, offset)
            )
        # A zero-length phalanx is degenerate; a zero-length palm->metacarpal
        # offset is legal (a metacarpal base may coincide with the palm origin).
        if vec_norm(offset) <= 0.0 and joint in _MUST_HAVE_LENGTH:
            raise ValueError(
                "zero or negative bone length rejected at joint {} ({}): {!r}".format(
                    joint, TRACKED_JOINT_ORDER[joint], offset
                )
            )

        q_parent = orientations[parent]
        positions[joint] = vec_add(positions[parent], quat_rotate(q_parent, offset))

        rest = model.rest_rotations.get(joint, IDENTITY_QUAT)
        frame = quat_mul(q_parent, rest)
        anim_frames[joint] = frame

        local = clean_rotations.get(joint, IDENTITY_QUAT)
        orientations[joint] = quat_mul(frame, local)

    validity_in: Dict[int, bool] = {
        j: bool(validity.get(j, True)) if validity is not None else True
        for j in range(JOINT_COUNT)
    }
    validity_in[0] = False  # the sentinel slot is never valid
    validity_out, invalid_ancestors = propagate_validity(validity_in)

    return FkResult(
        positions=positions,
        orientations=orientations,
        anim_frame_rotations=anim_frames,
        validity_in=validity_in,
        validity=validity_out,
        invalid_ancestors=invalid_ancestors,
        handedness=handedness,
    )


def _topological_order() -> List[int]:
    """Joint indices such that every parent precedes its children."""
    out: List[int] = []
    stack: List[int] = [ROOT_JOINT]
    while stack:
        joint = stack.pop(0)
        out.append(joint)
        for child in JOINT_CHILDREN.get(joint, ()):
            stack.append(child)
    # Any joint unreachable from the root (should not happen) is appended so that
    # a malformed graph surfaces as a missing-offset error rather than silence.
    for joint in range(JOINT_COUNT):
        if joint != 0 and joint not in out:
            out.append(joint)
    return out


#: Joints whose parent edge must have strictly positive length.
_MUST_HAVE_LENGTH = frozenset(
    j
    for j in PARENT_EDGE_JOINTS
    if TRACKED_JOINT_ORDER[j] not in ("Palm",)
)


def forward_kinematics_batch(
    model: HandKinematicModel,
    frames: Iterable[dict],
) -> List[FkResult]:
    """Run :func:`forward_kinematics` over a batch of per-hand frame dicts.

    Each frame dict accepts the keyword arguments of :func:`forward_kinematics`
    minus ``model``.  This is the "batch x hand x joint rotations" entry point.
    """
    return [forward_kinematics(model, **frame) for frame in frames]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class ValidationReport:
    """Result of :func:`validate_joint_frame`.

    Attributes:
        ok: True when there are no errors (warnings may still be present).
        errors: hard, reject-the-frame problems.
        warnings: problems that do not reject the frame.
        stats: numeric diagnostics (counts, spread, etc.).
    """

    __slots__ = ("ok", "errors", "warnings", "stats")

    def __init__(
        self,
        errors: Sequence[str],
        warnings: Sequence[str],
        stats: Dict[str, float],
    ) -> None:
        self.errors: List[str] = list(errors)
        self.warnings: List[str] = list(warnings)
        self.stats: Dict[str, float] = dict(stats)
        self.ok = not self.errors

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "ValidationReport(ok={}, errors={}, warnings={})".format(
            self.ok, len(self.errors), len(self.warnings)
        )


def validate_joint_frame(
    model: HandKinematicModel,
    root_position: Vec3 = ZERO_VEC,
    root_rotation: Quat = IDENTITY_QUAT,
    joint_rotations: Optional[Dict[int, Quat]] = None,
    bone_offsets: Optional[Dict[int, Vec3]] = None,
    validity: Optional[Dict[int, bool]] = None,
    timestamp: Optional[float] = None,
    previous_timestamp: Optional[float] = None,
    timestamp_tolerance_s: float = 0.0,
    handedness: str = "right",
    gimbal_warn_rad: float = math.radians(80.0),
) -> ValidationReport:
    """Validate one hand's joint frame before it is trusted or retargeted.

    Checks, in order:

    1. ``handedness`` is known.
    2. Root position and rotation are finite; rotation is normalisable.
    3. Every supplied joint rotation is finite and has a normalisable norm
       (rejects an all-zero quaternion).
    4. Every supplied rest offset is finite and every REQUIRED one is
       strictly positive (rejects zero or negative bone length).
    5. Every required rest offset is present.
    6. The validity mask has no out-of-range indices.
    7. ``timestamp`` is finite; a discontinuity versus ``previous_timestamp`` is
       flagged.  A non-monotonic or over-large step is an ERROR (time going
       backwards or a >1 s jump makes derivative estimates meaningless);
       a repeated timestamp is only a warning.
    8. Gimbal sensitivity: the composed local rotation's twist angle near
       ``+-pi/2`` is reported as a warning, because an Euler adapter fed from it
       is ill-conditioned there.

    Args:
        timestamp_tolerance_s: allowed backward slack before a timestamp is an
            error rather than a warning.  Zero means any backward step is an error.
        gimbal_warn_rad: twist magnitude at which the gimbal warning fires.

    Returns:
        :class:`ValidationReport`.
    """
    errors: List[str] = []
    warnings: List[str] = []
    stats: Dict[str, float] = {}

    if handedness not in ("right", "left"):
        errors.append("handedness must be 'right' or 'left'; got {!r}".format(handedness))

    if not all(math.isfinite(c) for c in root_position):
        errors.append("non-finite root position: {!r}".format(root_position))

    if not quat_is_finite(root_rotation):
        errors.append("non-finite root rotation: {!r}".format(root_rotation))
    else:
        try:
            quat_normalize(root_rotation)
        except ValueError as exc:
            errors.append("root rotation: {}".format(exc))

    rotations = joint_rotations or {}
    for joint, q in rotations.items():
        if not (0 <= joint < JOINT_COUNT):
            errors.append("joint rotation index out of range: {}".format(joint))
            continue
        if not quat_is_finite(q):
            errors.append(
                "non-finite joint rotation at {} (index {}): {!r}".format(
                    TRACKED_JOINT_ORDER[joint], joint, q
                )
            )
            continue
        try:
            quat_normalize(q)
        except ValueError as exc:
            errors.append(
                "joint {} (index {}): {}".format(TRACKED_JOINT_ORDER[joint], joint, exc)
            )

    offsets = model.bone_offsets if bone_offsets is None else bone_offsets
    for joint in PARENT_EDGE_JOINTS:
        offset = offsets.get(joint)
        name = TRACKED_JOINT_ORDER[joint]
        if offset is None:
            errors.append("missing rest offset for joint {} (index {})".format(name, joint))
            continue
        if not all(math.isfinite(c) for c in offset):
            errors.append("non-finite rest offset at {}: {!r}".format(name, offset))
            continue
        length = vec_norm(offset)
        if joint in _MUST_HAVE_LENGTH and length <= 0.0:
            errors.append(
                "zero or negative bone length rejected at {} (index {}): {!r}".format(
                    name, joint, offset
                )
            )

    if validity is not None:
        for joint in validity:
            if not (0 <= joint < JOINT_COUNT):
                errors.append("validity mask index out of range: {}".format(joint))

    if timestamp is not None:
        if not math.isfinite(timestamp):
            errors.append("non-finite timestamp: {!r}".format(timestamp))
        elif previous_timestamp is not None:
            if not math.isfinite(previous_timestamp):
                errors.append(
                    "non-finite previous_timestamp: {!r}".format(previous_timestamp)
                )
            else:
                delta = timestamp - previous_timestamp
                stats["timestamp_delta_s"] = delta
                if delta < -abs(timestamp_tolerance_s):
                    errors.append(
                        "timestamp discontinuity: time went backwards by {:.6f} s "
                        "({:.6f} -> {:.6f})".format(-delta, previous_timestamp, timestamp)
                    )
                elif delta == 0.0:
                    warnings.append("repeated timestamp {:.6f} s".format(timestamp))
                elif delta > 1.0:
                    errors.append(
                        "timestamp discontinuity: step of {:.6f} s exceeds 1 s".format(delta)
                    )

    # Gimbal sensitivity through the Euler parameterisation.
    worst_twist = 0.0
    worst_joint: Optional[int] = None
    for joint, q in rotations.items():
        if not (0 <= joint < JOINT_COUNT) or not quat_is_finite(q):
            continue
        n = quat_norm(q)
        if n <= 1e-9:
            continue
        w, x, y, z = (c / n for c in q)
        # Angle of the local Y component = 2*asin(clamped |y|) for Rz*Ry*Rx.
        y_clamped = max(-1.0, min(1.0, y))
        twist = 2.0 * math.asin(abs(y_clamped))
        if twist > worst_twist:
            worst_twist = twist
            worst_joint = joint
    stats["max_twist_rad"] = worst_twist
    if worst_joint is not None and worst_twist >= gimbal_warn_rad:
        warnings.append(
            "gimbal-sensitive pose: joint {} (index {}) twist {:.3f} rad "
            "({:.1f} deg) is within {:.1f} deg of the +-90 deg singularity; an "
            "Euler adapter is ill-conditioned here".format(
                TRACKED_JOINT_ORDER[worst_joint],
                worst_joint,
                worst_twist,
                math.degrees(worst_twist),
                math.degrees(math.pi / 2.0 - gimbal_warn_rad),
            )
        )

    valid_count = 0
    if validity is not None:
        valid_count = sum(1 for v in validity.values() if v)
    stats["joints_supplied"] = float(len(rotations))
    stats["validity_true_count"] = float(valid_count)
    stats["bone_offset_count"] = float(len(offsets))
    stats["mean_bone_length_m"] = average_bone_length(offsets)

    return ValidationReport(errors, warnings, stats)


# ---------------------------------------------------------------------------
# Jacobians
# ---------------------------------------------------------------------------


def _angles_per_joint(
    model: HandKinematicModel, params_rad: Sequence[float]
) -> Dict[int, Dict[str, float]]:
    angles: Dict[int, Dict[str, float]] = {}
    for spec, idx in model.dof_layout():
        angles.setdefault(spec.joint, {})[spec.axis] = (
            params_rad[idx] if idx < len(params_rad) else 0.0
        )
    return angles


def _fk_positions_from_params(
    model: HandKinematicModel,
    params_rad: Sequence[float],
    root_rotation: Quat,
    bone_offsets: Optional[Dict[int, Vec3]],
) -> Dict[int, Vec3]:
    """Joint positions for a parameter vector, in the ROOT-CENTRED frame.

    The forward kinematics is deliberately evaluated with the root at the origin,
    i.e. joint positions are measured relative to the wrist.  This is exact, not
    an approximation: ``p_i = root + Q_root * c_i(params)`` where the chain term
    ``c_i`` depends only on the parameters and the root ROTATION, never on the root
    POSITION.  Therefore

        d p_i / d theta == d c_i / d theta

    for every parameter, so the root position is irrelevant to the Jacobian and can
    be dropped from the evaluation.

    Dropping it is also what makes the finite-difference oracle numerically sound.
    Differencing two absolute world positions of order 100 m loses about
    ``100 * 2e-16 = 2e-14`` m per subtraction; against a true derivative of order
    1e-7 that is a relative error of order 1e-7...1e-3, which breached the 1e-4
    acceptance bound in a randomized sweep at large world coordinates.  Root-relative
    SUBTRACTION after an absolute FK is not enough, because the rounding has already
    happened inside the ``root + offset`` accumulation; the root must not be added
    at all.  This was found by adversarial review of the first version of this
    module.
    """
    rotations = model.rotations_from_params(params_rad)
    result = forward_kinematics(
        model,
        root_position=ZERO_VEC,
        root_rotation=root_rotation,
        joint_rotations=rotations,
        bone_offsets=bone_offsets,
    )
    return result.positions


def finite_difference_jacobian(
    model: HandKinematicModel,
    params_rad: Sequence[float],
    root_position: Vec3 = ZERO_VEC,
    root_rotation: Quat = IDENTITY_QUAT,
    bone_offsets: Optional[Dict[int, Vec3]] = None,
    joints: Optional[Sequence[int]] = None,
    step_rad: float = 1e-6,
    central: bool = True,
) -> Tuple[List[int], List[List[Vec3]]]:
    """Numerical ``d(position)/d(parameter)`` Jacobian by finite differences.

    This is the ground-truth derivative oracle.  It makes NO assumption about how
    rotation is composed, so it can independently adjudicate an analytic
    derivative.  It is the reason the acceptance metric "analytic versus
    finite-difference relative error <= 1e-4" is a real check and not a tautology:
    the two implementations share only the forward-kinematics call.

    Args:
        params_rad: the parameter vector, ordered as
            :meth:`HandKinematicModel.dof_layout`.
        root_position: accepted for call-signature symmetry, and deliberately NOT
            used.  ``d position / d theta`` is exactly independent of root
            translation, and evaluating at the origin is what keeps the difference
            quotient accurate at large world coordinates (see
            :func:`_fk_positions_from_params`).
        joints: joints whose positions are differentiated.  Defaults to every
            real joint (1..26).
        step_rad: perturbation size in radians.
        central: central difference (2 evaluations, truncation error O(h^2)) when
            True, otherwise a forward difference (O(h)).

    Returns:
        ``(row_joints, matrix)`` where ``matrix[r][c]`` is the 3-vector
        ``d position(row_joints[r]) / d parameter[c]``.
    """
    if step_rad <= 0.0:
        raise ValueError("step_rad must be positive; got {!r}".format(step_rad))
    del root_position  # intentionally unused; see the docstring above

    row_joints = list(joints) if joints is not None else list(REAL_JOINT_INDICES)
    base = list(params_rad)
    n_params = len(model.dof_specs)
    matrix: List[List[Vec3]] = [[ZERO_VEC] * n_params for _ in row_joints]

    for col in range(n_params):
        plus = list(base)
        minus = list(base)
        plus[col] += step_rad
        if central:
            minus[col] -= step_rad
            denom = 2.0 * step_rad
        else:
            denom = step_rad

        p_plus = _fk_positions_from_params(model, plus, root_rotation, bone_offsets)
        p_minus = _fk_positions_from_params(model, minus, root_rotation, bone_offsets)

        for row, joint in enumerate(row_joints):
            a = p_plus[joint]
            b = p_minus[joint]
            matrix[row][col] = (
                (a[0] - b[0]) / denom,
                (a[1] - b[1]) / denom,
                (a[2] - b[2]) / denom,
            )

    return row_joints, matrix


def _dof_world_axes(
    model: HandKinematicModel,
    params_rad: Sequence[float],
    fk: FkResult,
) -> List[Vec3]:
    """World rotation axis of each parameter, at a specific pose.

    A parameter ``theta`` belonging to joint ``k`` produces
    ``d Q_k / d theta = Q_k [omega]x`` for an axis ``omega`` expressed in ``k``'s
    OWN animated frame, so the world axis is ``Q_k * omega``.

    ``omega`` is NOT simply the local unit axis.  Because the local rotation is
    composed as ``Rz(c) Ry(b) Rx(a)`` about the FIXED axes of the rest frame,
    differentiating gives (with ``dR/dtheta = R [omega]x``)

        theta = a  ->  omega = (1, 0, 0)
        theta = b  ->  omega = Rx(-a) * (0, 1, 0)
                             = (0, cos a, -sin a)
        theta = c  ->  omega = Rx(-a) Ry(-b) * (0, 0, 1)
                             = (-sin b, sin a cos b, cos a cos b)

    Each is a unit vector.  Only at ``a = b = 0`` do these collapse to the plain
    local axes, which is exactly why the naive "columns of Q'' frame''" form is
    correct on a neutral hand and wrong on a flexed one.
    """
    angles = _angles_per_joint(model, params_rad)
    axes: List[Vec3] = []
    for spec in model.dof_specs:
        joint_angles = angles.get(spec.joint, {})
        a = joint_angles.get("x", 0.0)
        b = joint_angles.get("y", 0.0)

        if spec.axis == "x":
            omega: Vec3 = (1.0, 0.0, 0.0)
        elif spec.axis == "y":
            omega = (0.0, math.cos(a), -math.sin(a))
        else:  # "z"
            omega = (
                -math.sin(b),
                math.sin(a) * math.cos(b),
                math.cos(a) * math.cos(b),
            )

        axes.append(quat_rotate(fk.orientations[spec.joint], omega))
    return axes


def analytic_jacobian(
    model: HandKinematicModel,
    params_rad: Sequence[float],
    root_position: Vec3 = ZERO_VEC,
    root_rotation: Quat = IDENTITY_QUAT,
    bone_offsets: Optional[Dict[int, Vec3]] = None,
    joints: Optional[Sequence[int]] = None,
) -> Tuple[List[int], List[List[Vec3]]]:
    """Analytic ``d(position)/d(parameter)`` Jacobian.

    Derivation.  Write the chain as ``p_j = p_parent + Q_parent o_j``.  A
    parameter ``theta`` belonging to joint ``k`` rigidly rotates everything in
    ``k``'s subtree about an axis through ``p_k``, with world direction ``w``:

        d p_i / d theta = w cross (p_i - p_k)     if k is an ancestor of i (or k == i)
                        = 0                       otherwise

    The axis ``w`` is derived in :func:`_dof_world_axes`; note that it is NOT the
    plain local axis except at a neutral pose, because the fixed-axis Euler
    composition ``Rz Ry Rx`` makes the outer axes depend on the inner angles.

    Returns:
        ``(row_joints, matrix)`` with 3-vector entries, directly comparable with
        :func:`finite_difference_jacobian`.
    """
    row_joints = list(joints) if joints is not None else list(REAL_JOINT_INDICES)
    rotations = model.rotations_from_params(params_rad)
    fk = forward_kinematics(
        model,
        root_position=root_position,
        root_rotation=root_rotation,
        joint_rotations=rotations,
        bone_offsets=bone_offsets,
    )

    world_axes = _dof_world_axes(model, params_rad, fk)

    matrix: List[List[Vec3]] = []
    for joint in row_joints:
        row: List[Vec3] = []
        p_i = fk.positions[joint]
        for col, spec in enumerate(model.dof_specs):
            k = spec.joint
            if k != joint and not HandKinematicModel.is_ancestor(k, joint):
                row.append(ZERO_VEC)
                continue
            lever = vec_sub(p_i, fk.positions[k])
            row.append(vec_cross(world_axes[col], lever))
        matrix.append(row)

    return row_joints, matrix


def jacobian_relative_error(
    analytic: Sequence[Sequence[Vec3]],
    numeric: Sequence[Sequence[Vec3]],
    floor: float = 1e-6,
) -> Tuple[float, Optional[Tuple[int, int]]]:
    """Worst relative error between two 3-vector Jacobians.

    Uses ``|a - n| / max(|n|, floor)`` so that an entry whose true derivative is
    ~0 does not produce a spurious huge relative error from floating-point noise.

    Returns:
        ``(worst_relative_error, (row, col) or None)``.  ``(0.0, None)`` when both
        matrices are empty.
    """
    worst = 0.0
    where: Optional[Tuple[int, int]] = None
    for r, (a_row, n_row) in enumerate(zip(analytic, numeric)):
        for c, (a, n) in enumerate(zip(a_row, n_row)):
            diff = vec_norm(vec_sub(a, n))
            scale = max(vec_norm(n), floor)
            rel = diff / scale
            if rel > worst:
                worst = rel
                where = (r, c)
    return worst, where


# ---------------------------------------------------------------------------
# Unity 20-control adapter  (PROVISIONAL, adapter only)
# ---------------------------------------------------------------------------
# The 20-control array is a rig-control interface, NOT anatomical ground truth.
# Layout, from the committed Assets/VirtualHand/Resources/Rig/hand_rig_profile.json
# version 2 ("20 controls finger-major: thumb CMC/MCP/IP/opposition then
# index..little MCP/PIP/DIP/spread"):
#
#   finger-major, 4 controls per finger:
#     finger 0 (thumb):  [0] CMC flex  [1] MCP flex  [2] IP flex  [3] opposition
#     fingers 1..4:      [o] MCP flex  [o+1] PIP flex  [o+2] DIP flex  [o+3] spread
#
# Each control maps to degrees as ``(control - rest) * scale * sign``, with
# ``rest`` 0 for flexion and 0.5 for spread/opposition.  This adapter applies the
# profile's angle semantics but deliberately does NOT reproduce the rig's FBX
# basis conversion (which negates Y and Z for both hands); see the conflict list.

#: (control_index, joint_name, axis) triples, in profile channel order.
UNITY_CONTROL_TO_JOINT_AXIS: Tuple[Tuple[int, str, str], ...] = (
    (0, "ThumbMetacarpal", "x"),
    (1, "ThumbProximal", "x"),
    (2, "ThumbDistal", "x"),
    (3, "ThumbMetacarpal", "y"),
    (4, "IndexProximal", "x"),
    (5, "IndexIntermediate", "x"),
    (6, "IndexDistal", "x"),
    (7, "IndexIntermediate", "z"),
    (8, "MiddleProximal", "x"),
    (9, "MiddleIntermediate", "x"),
    (10, "MiddleDistal", "x"),
    (11, "MiddleIntermediate", "z"),
    (12, "RingProximal", "x"),
    (13, "RingIntermediate", "x"),
    (14, "RingDistal", "x"),
    (15, "RingIntermediate", "z"),
    (16, "LittleProximal", "x"),
    (17, "LittleIntermediate", "x"),
    (18, "LittleDistal", "x"),
    (19, "LittleIntermediate", "z"),
)

#: Degrees at |control - rest| = 1.0, per control index 0..19
#: (transcribed from hand_rig_profile.json v2 channel ``scale``).
UNITY_CONTROL_SCALE_DEG: Tuple[float, ...] = (
    90.0, 90.0, 114.0, 160.0,
    75.0, 85.0, 109.0, 80.0,
    75.0, 88.0, 90.0, 80.0,
    75.0, 85.0, 87.0, 80.0,
    110.0, 117.0, 119.0, 128.0,
)

#: Control value meaning "at rest" (0 flex, 0.5 twist/spread).
UNITY_CONTROL_REST: Tuple[float, ...] = (
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
)

#: Sign of each control (all +1 in profile v2).
UNITY_CONTROL_SIGN: Tuple[int, ...] = (1,) * 20


def unity_controls_to_rotations(
    controls: Sequence[float],
    clamp_to_unit: bool = True,
) -> Dict[int, Quat]:
    """Convert a Unity 20-control array into joint local rotations.

    PROVISIONAL ADAPTER.  The 20-control representation is a visual rig-control
    interface.  It is NOT measured joint anatomy, it cannot express coupled
    flexion, and its opposition channel is explicitly not recoverable from a
    joint chain (the committed ``HandJointRetargeter`` comment says so).  Do not
    treat its output as ground truth; use it only to make the oracle comparable
    with the shipped rig.

    Args:
        controls: 20 values.  Values outside [0, 1] are clamped when
            ``clamp_to_unit`` is true, otherwise they are taken as-is.
        clamp_to_unit: see above.

    Returns:
        joint index -> local rotation, composed as ``Rz(spread) * Ry(twist) * Rx(flex)``.
    """
    if len(controls) != 20:
        raise ValueError("expected 20 controls; got {}".format(len(controls)))

    per_joint: Dict[int, Dict[str, float]] = {}
    for index, joint_name, axis in UNITY_CONTROL_TO_JOINT_AXIS:
        value = float(controls[index])
        if not math.isfinite(value):
            raise ValueError(
                "non-finite control at index {}: {!r}".format(index, controls[index])
            )
        if clamp_to_unit:
            value = 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)
        deg = (
            (value - UNITY_CONTROL_REST[index])
            * UNITY_CONTROL_SCALE_DEG[index]
            * UNITY_CONTROL_SIGN[index]
        )
        joint = JOINT_INDEX[joint_name]
        per_joint.setdefault(joint, {})[axis] = math.radians(deg)

    return {
        joint: quat_from_euler_xyz(
            axes.get("x", 0.0), axes.get("y", 0.0), axes.get("z", 0.0)
        )
        for joint, axes in per_joint.items()
    }


#: The neutral/open control sample from hand_rig_profile.json v2 ``samples.open``.
UNITY_SAMPLE_OPEN: Tuple[float, ...] = (
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
    0.0, 0.0, 0.0, 0.5,
)

#: The fist control sample from hand_rig_profile.json v2 ``samples.fist``.
UNITY_SAMPLE_FIST: Tuple[float, ...] = (
    0.6444, 0.7333, 0.3070, 0.2750,
    1.0, 1.0, 0.5505, 0.4,
    1.0, 1.0, 0.6889, 0.4375,
    1.0, 1.0, 0.6897, 0.4375,
    0.7091, 0.7692, 0.4622, 0.4375,
)

#: The pinch control sample from hand_rig_profile.json v2 ``samples.pinch``.
UNITY_SAMPLE_PINCH: Tuple[float, ...] = (
    0.4222, 0.8, 0.3158, 0.1125,
    0.6933, 0.7529, 0.2936, 0.4625,
    0.2933, 0.3182, 0.1333, 0.5,
    0.3333, 0.3529, 0.1609, 0.5,
    0.2545, 0.2735, 0.1345, 0.5,
)
