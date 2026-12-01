#!/usr/bin/env python3
"""Timestamp-aware tracking-stability reference oracle (H07).

Provides a falsifiable, engine-independent baseline that separates three
things a downstream hand-tracking pipeline must never conflate:

* **what the device reported** -- ``RAW_DEVICE_ESTIMATE``
* **what the filter believes from measurements** -- ``FILTERED``
* **what the motion model extrapolated with no measurement** -- ``MODEL_PREDICTION``

and four mutually exclusive tracking states:

=============  ===========================================================
``TRACKED``    an accepted measurement arrived this frame
``PREDICTED``  no accepted measurement, still inside the prediction window
``LOST``       no accepted measurement, past the prediction window
``REACQUIRED`` an accepted measurement resumed after a gap
=============  ===========================================================

Design rules
------------
* **Measured is measured.** A pose produced by extrapolation is *never*
  reported as valid. ``valid`` is true only on a frame that carried an
  accepted measurement, so a stale pose cannot be mistaken for a live one.
* **One filter per joint per hand.** Joints and hands share no state, so a
  dropout on the thumb cannot move the little finger, and a dropout on the
  left hand cannot move the right.
* **Timestamps are inputs, not assumptions.** Duplicate, reversed and
  discontinuous timestamps are classified rather than silently absorbed.
* **Deterministic.** No randomness, no clock, no global state. Given the same
  frames the oracle produces the same numbers.

Maths
-----
Position uses an alpha-beta (constant-velocity) tracker, per joint::

    p_pred = p + v * dt
    r      = z - p_pred
    p_new  = p_pred + alpha * r
    v_new  = v + (beta / dt) * r

Orientation uses the same structure on the rotation group, with
shortest-path spherical interpolation for the correction and a rotation
vector for the rate::

    q_pred = exp(omega * dt) * q
    q_new  = slerp(q_pred, z, alpha_rot)
    omega_new = omega + (beta_rot / dt) * log(q_pred^-1 * z)

``slerp`` negates one input when the quaternion dot product is negative, so
``q`` and ``-q`` -- the same rotation -- are never interpolated the long way
round.

Units: metres, seconds, radians. Quaternions are ``(w, x, y, z)``.

Limits
------
This is a *synthetic reference baseline*. It is not a device driver, it makes
no claim about any real tracker's latency or accuracy, and its default gains
are chosen so the H07 acceptance metrics are reproducible, not so they are
optimal for any hardware.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

if __package__:
    from . import reference_kinematics as rk
else:
    import reference_kinematics as rk

Vec3 = Tuple[float, float, float]
Quat = Tuple[float, float, float, float]

__all__ = [
    "STATE_TRACKED", "STATE_PREDICTED", "STATE_LOST", "STATE_REACQUIRED",
    "PROV_RAW", "PROV_FILTERED", "PROV_PREDICTED",
    "FRAME_ACCEPTED", "FRAME_NO_MEASUREMENT", "FRAME_DUPLICATE",
    "FRAME_REVERSED", "FRAME_JUMP",
    "JointObservation", "JointEstimate", "FrameResult",
    "TrackingStabilityOracle",
    "slerp", "quat_log_vector", "quat_exp_vector", "quat_angle",
    "rms_jitter", "rms_error", "estimate_lag_frames",
    "add_jitter_constant_velocity", "constant_velocity_truth",
]

# ------------------------------------------------------------------- states ---

STATE_TRACKED = "TRACKED"
STATE_PREDICTED = "PREDICTED"
STATE_LOST = "LOST"
STATE_REACQUIRED = "REACQUIRED"

ALL_STATES = (STATE_TRACKED, STATE_PREDICTED, STATE_LOST, STATE_REACQUIRED)

PROV_RAW = "RAW_DEVICE_ESTIMATE"
PROV_FILTERED = "FILTERED"
PROV_PREDICTED = "MODEL_PREDICTION"

ALL_PROVENANCE = (PROV_RAW, PROV_FILTERED, PROV_PREDICTED)

FRAME_ACCEPTED = "ACCEPTED"
FRAME_NO_MEASUREMENT = "NO_MEASUREMENT"
FRAME_DUPLICATE = "DUPLICATE_TIMESTAMP"
FRAME_REVERSED = "REVERSED_TIMESTAMP"
FRAME_JUMP = "TIMESTAMP_JUMP"

ALL_FRAME_STATUSES = (FRAME_ACCEPTED, FRAME_NO_MEASUREMENT, FRAME_DUPLICATE,
                      FRAME_REVERSED, FRAME_JUMP)

IDENTITY_QUAT: Quat = (1.0, 0.0, 0.0, 0.0)
ZERO_VEC: Vec3 = (0.0, 0.0, 0.0)


# ------------------------------------------------------- quaternion helpers ---

def _clamp(value, low, high):
    return low if value < low else (high if value > high else value)


def slerp(a: Quat, b: Quat, t: float) -> Quat:
    """Shortest-path spherical interpolation from ``a`` to ``b``.

    One input is negated when the dot product is negative, so interpolating a
    quaternion with its own negation returns the rotation itself rather than
    taking the long way round. Falls back to normalised linear interpolation
    when the two are nearly parallel, where ``sin(theta)`` loses precision.
    """
    qa = rk.quat_normalize(a)
    qb = rk.quat_normalize(b)
    dot = sum(x * y for x, y in zip(qa, qb))
    if dot < 0.0:
        qb = tuple(-c for c in qb)
        dot = -dot
    dot = _clamp(dot, -1.0, 1.0)
    t = _clamp(float(t), 0.0, 1.0)
    if dot > 0.9995:
        blended = tuple(x + t * (y - x) for x, y in zip(qa, qb))
        return rk.quat_normalize(blended)
    theta = math.acos(dot)
    sin_theta = math.sin(theta)
    wa = math.sin((1.0 - t) * theta) / sin_theta
    wb = math.sin(t * theta) / sin_theta
    return rk.quat_normalize(tuple(wa * x + wb * y for x, y in zip(qa, qb)))


def quat_angle(q: Quat) -> float:
    """Rotation angle in radians, taking the shortest representative."""
    w = abs(_clamp(rk.quat_normalize(q)[0], -1.0, 1.0))
    return 2.0 * math.acos(w)


def quat_log_vector(q: Quat) -> Vec3:
    """Rotation vector (axis * angle) of a quaternion, shortest path.

    The vector part is negated when ``w < 0`` so the returned rotation is the
    short one; ``log(q)`` and ``log(-q)`` are therefore identical.
    """
    qn = rk.quat_normalize(q)
    w, x, y, z = qn
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    sin_half = math.sqrt(x * x + y * y + z * z)
    if sin_half < 1e-12:
        return (2.0 * x, 2.0 * y, 2.0 * z)
    angle = 2.0 * math.atan2(sin_half, w)
    scale = angle / sin_half
    return (x * scale, y * scale, z * scale)


def quat_exp_vector(rotvec: Vec3) -> Quat:
    """Quaternion of a rotation vector (axis * angle)."""
    angle = math.sqrt(sum(c * c for c in rotvec))
    if angle < 1e-12:
        return IDENTITY_QUAT
    axis = tuple(c / angle for c in rotvec)
    return rk.quat_from_axis_angle(axis, angle)


# ------------------------------------------------------------------- records ---

@dataclass
class JointObservation:
    """One joint's measurement for one frame.

    ``confidence`` is a device-supplied quality in ``[0, 1]``. ``valid`` is the
    device's own claim that the sample is usable; both must be satisfied for a
    measurement to be accepted.
    """

    position_m: Vec3
    orientation_wxyz: Quat = IDENTITY_QUAT
    confidence: float = 1.0
    valid: bool = True


@dataclass
class JointEstimate:
    """One joint's output for one frame."""

    joint: int
    state: str
    provenance: str
    position_m: Vec3
    orientation_wxyz: Quat
    valid: bool
    has_pose: bool
    timestamp_s: float
    age_s: float
    confidence: float

    @property
    def is_measured(self) -> bool:
        """True only when this pose came from an accepted measurement."""
        return self.valid and self.provenance in (PROV_RAW, PROV_FILTERED)


@dataclass
class FrameResult:
    """Result of one ``update``/``predict`` call for one hand."""

    hand: str
    timestamp_s: float
    frame_status: str
    dt_s: Optional[float]
    estimates: Dict[int, JointEstimate] = field(default_factory=dict)

    def state_counts(self) -> Dict[str, int]:
        counts = {state: 0 for state in ALL_STATES}
        for estimate in self.estimates.values():
            counts[estimate.state] = counts.get(estimate.state, 0) + 1
        return counts

    def provenance_counts(self) -> Dict[str, int]:
        counts = {prov: 0 for prov in ALL_PROVENANCE}
        for estimate in self.estimates.values():
            counts[estimate.provenance] = counts.get(estimate.provenance, 0) + 1
        return counts


class _JointTracker:
    """Private per-joint filter state. Never shared between joints or hands."""

    __slots__ = ("initialized", "position", "velocity", "orientation",
                 "angular_velocity", "last_measurement_s", "last_update_s",
                 "miss_count", "state", "confidence", "reacquire_frames_left")

    def __init__(self) -> None:
        self.initialized = False
        self.position: Vec3 = ZERO_VEC
        self.velocity: Vec3 = ZERO_VEC
        self.orientation: Quat = IDENTITY_QUAT
        self.angular_velocity: Vec3 = ZERO_VEC
        self.last_measurement_s: Optional[float] = None
        self.last_update_s: Optional[float] = None
        self.miss_count = 0
        self.state = STATE_LOST
        self.confidence = 0.0
        self.reacquire_frames_left = 0


# -------------------------------------------------------------------- oracle ---

class TrackingStabilityOracle:
    """Alpha-beta tracking filter with explicit provenance and state.

    Args:
        joint_count: number of joints tracked per hand (default 27, matching
            the H02 joint contract, index 0 being the unused sentinel).
        alpha: position correction gain, ``0 < alpha <= 1``.
        beta: velocity correction gain, ``0 <= beta <= 2 - alpha`` for
            stability.
        alpha_rot: orientation correction gain, ``0 < alpha_rot <= 1``.
        beta_rot: angular-rate correction gain.
        max_prediction_s: how long extrapolation may continue after the last
            accepted measurement before the joint is declared ``LOST``.
        max_gap_s: a timestamp step longer than this is treated as a
            discontinuity (velocity resets) rather than as elapsed motion.
        enter_confidence: confidence required to acquire or re-acquire a joint.
        exit_confidence: confidence required to keep an already-acquired joint.
            Must be ``<= enter_confidence``; the gap is the hysteresis band.
        reacquired_frames: how many frames the ``REACQUIRED`` state is held
            after a measurement resumes. ``1`` makes it a one-frame marker.
    """

    def __init__(
        self,
        joint_count: int = 27,
        alpha: float = 0.35,
        beta: float = 0.08,
        alpha_rot: float = 0.35,
        beta_rot: float = 0.08,
        max_prediction_s: float = 0.1,
        max_gap_s: float = 0.5,
        enter_confidence: float = 0.6,
        exit_confidence: float = 0.3,
        reacquired_frames: int = 1,
    ) -> None:
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]; got {!r}".format(alpha))
        if not 0.0 <= beta <= 2.0 - alpha:
            raise ValueError(
                "beta must be in [0, 2 - alpha] for stability; got {!r}".format(beta))
        if not 0.0 < alpha_rot <= 1.0:
            raise ValueError("alpha_rot must be in (0, 1]; got {!r}".format(alpha_rot))
        if not 0.0 <= beta_rot <= 2.0 - alpha_rot:
            raise ValueError(
                "beta_rot must be in [0, 2 - alpha_rot]; got {!r}".format(beta_rot))
        if max_prediction_s <= 0.0:
            raise ValueError("max_prediction_s must be positive")
        if max_gap_s <= 0.0:
            raise ValueError("max_gap_s must be positive")
        if not 0.0 <= exit_confidence <= enter_confidence <= 1.0:
            raise ValueError(
                "require 0 <= exit_confidence <= enter_confidence <= 1")

        self.joint_count = int(joint_count)
        self.alpha = float(alpha)
        self.beta = float(beta)
        self.alpha_rot = float(alpha_rot)
        self.beta_rot = float(beta_rot)
        self.max_prediction_s = float(max_prediction_s)
        self.max_gap_s = float(max_gap_s)
        self.enter_confidence = float(enter_confidence)
        self.exit_confidence = float(exit_confidence)
        self.reacquired_frames = int(reacquired_frames)
        if self.reacquired_frames < 1:
            raise ValueError("reacquired_frames must be >= 1")

        self._hands: Dict[str, Dict[int, _JointTracker]] = {}
        self._last_timestamp: Dict[str, float] = {}

    # -- lifecycle ---------------------------------------------------------

    def reset(self, hand: Optional[str] = None) -> None:
        """Forget all filter state for one hand, or for every hand."""
        if hand is None:
            self._hands.clear()
            self._last_timestamp.clear()
            return
        self._hands.pop(hand, None)
        self._last_timestamp.pop(hand, None)

    def state_of(self, hand: str, joint: int) -> str:
        tracker = self._hands.get(hand, {}).get(joint)
        return STATE_LOST if tracker is None else tracker.state

    def is_initialized(self, hand: str, joint: int) -> bool:
        tracker = self._hands.get(hand, {}).get(joint)
        return bool(tracker and tracker.initialized)

    def last_timestamp(self, hand: str) -> Optional[float]:
        return self._last_timestamp.get(hand)

    # -- main entry points -------------------------------------------------

    def update(
        self,
        hand: str,
        timestamp_s: float,
        observations: Optional[Dict[int, JointObservation]] = None,
    ) -> FrameResult:
        """Advance one hand to ``timestamp_s`` with this frame's measurements.

        Args:
            hand: hand identity; state is kept per hand and never mixed.
            timestamp_s: frame timestamp in seconds.
            observations: joint index -> measurement. A joint absent from the
                mapping had no measurement this frame.

        Returns:
            :class:`FrameResult` with one :class:`JointEstimate` per joint.
        """
        if not math.isfinite(timestamp_s):
            raise ValueError("non-finite timestamp: {!r}".format(timestamp_s))
        observations = observations or {}
        trackers = self._hands.setdefault(hand, {})

        previous_t = self._last_timestamp.get(hand)
        dt = None if previous_t is None else timestamp_s - previous_t

        # --- classify the timestamp before touching any filter state ------
        if dt is not None and dt < 0.0:
            # A reversed frame cannot be trusted: report the previous state
            # unchanged, leave the filter untouched, and mark the output as
            # NOT measured. The tracker may still be TRACKED from the previous
            # frame, but nothing was measured on THIS frame, so reporting it as
            # a live measurement would be a stale pose wearing a fresh label.
            return self._frame(hand, timestamp_s, FRAME_REVERSED, dt,
                               observations, measured_allowed=False)

        jump = dt is not None and dt > self.max_gap_s
        duplicate = dt is not None and dt == 0.0

        # Record the frame time on every non-duplicate frame, INCLUDING the
        # first one. Skipping the first frame here would leave the timestamp
        # unset forever, so every later frame would also see dt is None and the
        # velocity term would never activate.
        if not duplicate:
            self._last_timestamp[hand] = timestamp_s

        accepted_count = self._advance(hand, trackers, timestamp_s, dt,
                                       observations, jump, duplicate)

        # The frame status reflects what actually happened, not what was
        # offered: a frame whose observations were all rejected (invalid flag,
        # missing confidence, below the hysteresis bar) is NO_MEASUREMENT, not
        # ACCEPTED. Deriving this from the caller's dict alone reported
        # ACCEPTED for frames that produced nothing.
        if duplicate:
            status = FRAME_DUPLICATE
        elif jump:
            status = FRAME_JUMP
        elif accepted_count > 0:
            status = FRAME_ACCEPTED
        else:
            status = FRAME_NO_MEASUREMENT
        return self._frame(hand, timestamp_s, status, dt, observations,
                           measured_allowed=(accepted_count > 0
                                             and status in (FRAME_ACCEPTED,
                                                            FRAME_JUMP,
                                                            FRAME_DUPLICATE)))

    def predict(self, hand: str, timestamp_s: float) -> FrameResult:
        """Extrapolate one hand to ``timestamp_s`` with no measurements.

        Semantically identical to ``update`` with an empty observation set, but
        named so that a caller extrapolating on purpose is visible in the call
        site. Output is always ``MODEL_PREDICTION`` and never valid.
        """
        return self.update(hand, timestamp_s, {})

    # -- internals ---------------------------------------------------------

    def _advance(self, hand, trackers, timestamp_s, dt, observations, jump,
                 duplicate):
        """Advance one hand; return how many observations were ACCEPTED.

        The count is what makes the frame status truthful: a frame carrying
        only rejected observations must not be reported as ACCEPTED.
        """
        accepted_count = 0
        for joint in range(self.joint_count):
            tracker = trackers.get(joint)
            if tracker is None:
                tracker = _JointTracker()
                trackers[joint] = tracker

            observation = observations.get(joint)
            accepted = self._is_accepted(observation, tracker)

            # A joint we have never seen, with nothing usable this frame:
            # there is no pose to report and nothing to predict from.
            if not tracker.initialized and not accepted:
                tracker.state = STATE_LOST
                tracker.miss_count += 1
                continue

            if accepted:
                accepted_count += 1
                self._apply_measurement(tracker, observation, timestamp_s, dt,
                                        jump, duplicate)
                continue

            # ---- no accepted measurement this frame ----------------------
            tracker.miss_count += 1

            # Extrapolate only as far as the prediction window still allows.
            # Advancing the FULL gap and then declaring LOST would fling the
            # pose across the whole dropout and hold it there, which is an
            # invented position rather than a bounded prediction.
            age_before = max(0.0, self._prev_age(tracker, timestamp_s, dt))
            age_after = max(0.0, timestamp_s - tracker.last_measurement_s)
            allowed_before = min(age_before, self.max_prediction_s)
            allowed_after = min(age_after, self.max_prediction_s)
            step = max(0.0, allowed_after - allowed_before)
            self._extrapolate(tracker, step)

            if age_after <= self.max_prediction_s:
                tracker.state = STATE_PREDICTED
            else:
                # Past the window the pose is stale. It is HELD, never
                # extrapolated further, and it is never reported as valid.
                tracker.state = STATE_LOST
                tracker.velocity = ZERO_VEC
                tracker.angular_velocity = ZERO_VEC
                tracker.reacquire_frames_left = 0
        return accepted_count

    @staticmethod
    def _prev_age(tracker, timestamp_s, dt):
        """The tracker's age BEFORE this frame advanced the clock."""
        if tracker.last_measurement_s is None:
            return 0.0
        previous_frame_t = timestamp_s if dt is None else timestamp_s - max(dt, 0.0)
        return previous_frame_t - tracker.last_measurement_s

    def _is_accepted(self, observation, tracker) -> bool:
        """Confidence hysteresis plus the device's own validity claim.

        While a joint is being tracked the low ``exit_confidence`` bar applies;
        to acquire or re-acquire it the higher ``enter_confidence`` bar must be
        met. The gap between them is the hysteresis band, which prevents a
        joint hovering near the threshold from flapping in and out of TRACKED.
        """
        if observation is None or not observation.valid:
            return False
        confidence = float(observation.confidence)
        if not math.isfinite(confidence):
            return False
        tracking = tracker.state in (STATE_TRACKED, STATE_REACQUIRED)
        threshold = self.exit_confidence if tracking else self.enter_confidence
        return confidence >= threshold

    def _apply_measurement(self, tracker, observation, timestamp_s, dt, jump,
                           duplicate):
        z = tuple(float(c) for c in observation.position_m)
        if not all(math.isfinite(c) for c in z):
            raise ValueError("non-finite measured position: {!r}".format(z))
        q = rk.quat_normalize(tuple(float(c) for c in observation.orientation_wxyz))

        first_acquisition = not tracker.initialized
        was_tracking = tracker.state in (STATE_TRACKED, STATE_REACQUIRED)
        confidence = float(observation.confidence)

        # A first sample or a real discontinuity has no usable dt, so the pose
        # is seeded directly and the rate estimate starts from rest. A
        # DUPLICATE timestamp is different: it is a second sample at the same
        # instant, so the pose is corrected but the rate estimate is preserved
        # -- zeroing it would let one repeated frame erase a good velocity.
        seed_directly = first_acquisition or jump

        if duplicate and not first_acquisition:
            tracker.position = tuple(
                p + self.alpha * (a - p) for p, a in zip(tracker.position, z))
            tracker.orientation = slerp(tracker.orientation, q, self.alpha_rot)
        elif not seed_directly:
            step = 0.0 if dt is None else dt
            if step < 0.0:
                step = 0.0

            predicted_position = tuple(
                p + v * step for p, v in zip(tracker.position, tracker.velocity))
            predicted_orientation = rk.quat_mul(
                quat_exp_vector(tuple(w * step for w in tracker.angular_velocity)),
                tracker.orientation)

            residual = tuple(a - b for a, b in zip(z, predicted_position))
            tracker.position = tuple(
                p + self.alpha * r for p, r in zip(predicted_position, residual))
            tracker.orientation = slerp(predicted_orientation, q, self.alpha_rot)
            if step > 0.0:
                tracker.velocity = tuple(
                    v + (self.beta / step) * r
                    for v, r in zip(tracker.velocity, residual))
                # WORLD-frame residual, matching the WORLD-frame prediction
                # above. The prediction pre-multiplies by exp(omega*dt), so the
                # correction must be measured in the same frame:
                #   R_world = q_measured * conjugate(q_predicted)
                # Taking conjugate(q_predicted) * q_measured instead would give
                # the LOCAL-frame residual and add it to a world-frame rate,
                # which is inconsistent whenever the two rotations do not
                # commute -- i.e. for essentially every real motion.
                residual_rotation = rk.quat_mul(
                    q, rk.quat_conjugate(predicted_orientation))
                rotvec = quat_log_vector(residual_rotation)
                tracker.angular_velocity = tuple(
                    w + (self.beta_rot / step) * r
                    for w, r in zip(tracker.angular_velocity, rotvec))
        else:
            tracker.position = z
            tracker.orientation = q
            tracker.velocity = ZERO_VEC
            tracker.angular_velocity = ZERO_VEC

        tracker.initialized = True
        tracker.last_measurement_s = timestamp_s
        tracker.miss_count = 0
        tracker.confidence = confidence

        # --- state after an accepted measurement --------------------------
        if first_acquisition:
            tracker.state = STATE_TRACKED
            tracker.reacquire_frames_left = 0
        elif jump:
            # Time jumped: continuity was broken even though a sample arrived,
            # so the joint is re-acquired rather than treated as continuously
            # tracked across the discontinuity.
            tracker.state = STATE_REACQUIRED
            tracker.reacquire_frames_left = self.reacquired_frames - 1
        elif tracker.reacquire_frames_left > 0:
            # Still inside the re-acquisition hold begun on an earlier frame.
            tracker.reacquire_frames_left -= 1
            tracker.state = (STATE_REACQUIRED if tracker.reacquire_frames_left > 0
                             else STATE_TRACKED)
        elif was_tracking:
            tracker.state = STATE_TRACKED
        else:
            tracker.state = STATE_REACQUIRED
            tracker.reacquire_frames_left = self.reacquired_frames - 1

    def _extrapolate(self, tracker, step):
        tracker.position = tuple(
            p + v * step for p, v in zip(tracker.position, tracker.velocity))
        tracker.orientation = rk.quat_mul(
            quat_exp_vector(tuple(w * step for w in tracker.angular_velocity)),
            tracker.orientation)

    def _frame(self, hand, timestamp_s, status, dt, observations,
               measured_allowed=True):
        """Build the public per-joint estimates for this frame.

        ``measured_allowed=False`` forces every estimate to be non-measured
        (provenance ``MODEL_PREDICTION``, ``valid=False``). It is required for a
        frame whose timestamp was rejected: the tracker still holds a state
        from an earlier frame, but nothing was measured on THIS frame, so the
        held pose must not carry a measured label.
        """
        trackers = self._hands.get(hand, {})
        estimates: Dict[int, JointEstimate] = {}
        for joint in range(self.joint_count):
            tracker = trackers.get(joint)
            if tracker is None or not tracker.initialized:
                estimates[joint] = JointEstimate(
                    joint=joint, state=STATE_LOST, provenance=PROV_PREDICTED,
                    position_m=tracker.position if tracker else ZERO_VEC,
                    orientation_wxyz=tracker.orientation if tracker else IDENTITY_QUAT,
                    valid=False, has_pose=False, timestamp_s=timestamp_s,
                    age_s=0.0, confidence=0.0)
                continue

            age = (0.0 if tracker.last_measurement_s is None
                   else max(0.0, timestamp_s - tracker.last_measurement_s))
            measured = (measured_allowed
                        and tracker.state in (STATE_TRACKED, STATE_REACQUIRED)
                        and tracker.miss_count == 0)
            estimates[joint] = JointEstimate(
                joint=joint,
                state=tracker.state,
                provenance=PROV_FILTERED if measured else PROV_PREDICTED,
                position_m=tracker.position,
                orientation_wxyz=tracker.orientation,
                valid=measured,
                has_pose=True,
                timestamp_s=timestamp_s,
                age_s=age,
                confidence=tracker.confidence,
            )
        return FrameResult(hand=hand, timestamp_s=timestamp_s,
                           frame_status=status, dt_s=dt, estimates=estimates)


# ------------------------------------------------------------------- metrics ---

def rms_jitter(samples: Sequence[Vec3]) -> float:
    """RMS of the second difference of a trajectory.

    On a constant-velocity ground truth the true second difference is exactly
    zero, so this measures noise rather than motion. Higher means jerkier.
    """
    if len(samples) < 3:
        return 0.0
    total = 0.0
    count = 0
    for i in range(1, len(samples) - 1):
        for axis in range(3):
            second = (samples[i + 1][axis] - 2.0 * samples[i][axis]
                      + samples[i - 1][axis])
            total += second * second
            count += 1
    if count == 0:
        return 0.0
    return math.sqrt(total / count)


def rms_error(estimate: Sequence[Vec3], truth: Sequence[Vec3]) -> float:
    """RMS of the per-sample Euclidean position error."""
    n = min(len(estimate), len(truth))
    if n == 0:
        return 0.0
    total = 0.0
    for i in range(n):
        total += sum((a - b) ** 2 for a, b in zip(estimate[i], truth[i]))
    return math.sqrt(total / n)


def estimate_lag_frames(truth: Sequence[Vec3], estimate: Sequence[Vec3],
                        max_lag: int = 10) -> Tuple[int, float]:
    """Lag, in frames, that best aligns ``estimate`` with ``truth``.

    Returns ``(lag, rms_at_lag)``. A positive lag means the estimate is
    DELAYED: ``estimate[i]`` resembles ``truth[i - lag]``, so the filter is
    reporting where the hand was ``lag`` frames ago.
    """
    n = min(len(truth), len(estimate))
    if n == 0:
        return 0, 0.0
    best_lag = 0
    best_rms = None
    for lag in range(-max_lag, max_lag + 1):
        total = 0.0
        count = 0
        for i in range(n):
            j = i - lag
            if 0 <= j < n:
                total += sum((a - b) ** 2 for a, b in zip(estimate[i], truth[j]))
                count += 1
        if count == 0:
            continue
        value = math.sqrt(total / count)
        if best_rms is None or value < best_rms:
            best_rms = value
            best_lag = lag
    return best_lag, (0.0 if best_rms is None else best_rms)


# ------------------------------------------------- synthetic data generation ---

def constant_velocity_truth(
    frames: int,
    dt_s: float,
    start_m: Vec3 = (0.0, 0.0, 0.0),
    velocity_mps: Vec3 = (0.15, -0.10, 0.05),
) -> List[Vec3]:
    """A straight, constant-velocity ground-truth trajectory.

    Chosen because its true second difference is exactly zero, which makes
    :func:`rms_jitter` a pure noise measure.
    """
    return [tuple(s + v * (i * dt_s) for s, v in zip(start_m, velocity_mps))
            for i in range(frames)]


def add_jitter_constant_velocity(
    truth: Sequence[Vec3],
    sigma_m: float,
    seed: int,
) -> List[Vec3]:
    """Add fixed-seed Gaussian jitter to a trajectory.

    Uses a private :class:`random.Random` instance so the caller's global
    random state is neither read nor written, and the same ``seed`` always
    produces the same samples.
    """
    import random

    rng = random.Random(seed)
    return [tuple(c + rng.gauss(0.0, sigma_m) for c in sample) for sample in truth]


# ---------------------------------------------------------------- self-check ---

def _demo():  # pragma: no cover - manual diagnostics only
    dt = 1.0 / 60.0
    frames = 180
    truth = constant_velocity_truth(frames, dt)
    noisy = add_jitter_constant_velocity(truth, 0.004, seed=7)
    oracle = TrackingStabilityOracle()
    filtered: List[Vec3] = []
    for i, sample in enumerate(noisy):
        result = oracle.update("right", i * dt, {1: JointObservation(position_m=sample)})
        filtered.append(result.estimates[1].position_m)
    jitter_raw = rms_jitter(noisy)
    jitter_filt = rms_jitter(filtered)
    lag, _ = estimate_lag_frames(truth, filtered)
    print("jitter raw      {:.6f}".format(jitter_raw))
    print("jitter filtered {:.6f}  ({:.1f}% reduction)".format(
        jitter_filt, 100.0 * (1.0 - jitter_filt / jitter_raw)))
    print("lag frames      {}".format(lag))
    print("rms err raw     {:.6f}".format(rms_error(noisy, truth)))
    print("rms err filt    {:.6f}".format(rms_error(filtered, truth)))


if __name__ == "__main__":
    _demo()
