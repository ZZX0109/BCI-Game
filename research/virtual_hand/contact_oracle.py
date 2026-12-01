#!/usr/bin/env python3
"""Engine-independent per-finger contact event oracle (H08).

Turns a stream of per-finger surface distances into a strict contact event
sequence, so a Unity implementation and this oracle can be compared on
*semantics* rather than on numbers that are hard to reproduce.

Event vocabulary
----------------
===========  ==========================================================
``Contact``  per-frame state mirror: the channel is in contact this frame
``Down``     the rising edge, once contact is confirmed
``Held``     a subsequent frame while the contact persists
``Up``       the falling edge, a normal release
``Cancel``   the contact ended without a release: tracking loss, object
             switch, or an explicit abort
===========  ==========================================================

``Contact`` is a state mirror, not part of the edge sequence; ``Down``,
``Held``, ``Up`` and ``Cancel`` are the edges. The intended grammar per
channel is::

    Down  (Held*)  (Up | Cancel)

which gives the two H08 acceptance metrics directly:

* **0 duplicates** -- a ``Down`` never arrives while a contact is already
  open, and a terminal never arrives without an open contact.
* **at most one terminal per Down** -- exactly one of ``Up``/``Cancel``
  closes each ``Down``.

:func:`validate_event_stream` checks that grammar, so the metrics are
verifiable rather than asserted.

Contact decision
----------------
A Schmitt trigger with frame debounce, per channel (hand, finger)::

    distance <= down_distance_m   for down_debounce_frames  -> Down
    distance >  up_distance_m     for up_debounce_frames    -> Up
    otherwise                     -> state unchanged

The band between ``down_distance_m`` and ``up_distance_m`` is the hysteresis
band that stops a finger resting near the threshold from chattering.

No force is inferred -- anywhere, ever
--------------------------------------
The oracle decides purely from the distance threshold crossing. Penetration
depth is **not** converted into force, pressure or stiffness, and no such
field exists on any output. Turning a distance into a force would require
material properties (stiffness, damping, contact area) that this oracle does
not have and must not invent; a number produced that way would look
authoritative while being unfounded. ``normal_velocity_mps`` is accepted and
*recorded* for downstream use but never changes a threshold, which is tested.

Units: metres, metres per second, seconds. Distances are positive OUTSIDE the
surface; a negative distance is penetration. The surface frame is whatever the
caller declares on the surface object -- the oracle only ever compares
distance against a threshold, which is why a plane and a sphere behave
identically.

This is a *synthetic reference baseline*. It makes no claim about any real
device, sensor or material.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

Vec3 = Tuple[float, float, float]

__all__ = [
    "EVENT_CONTACT", "EVENT_DOWN", "EVENT_HELD", "EVENT_UP", "EVENT_CANCEL",
    "ALL_EVENT_KINDS", "EDGE_EVENT_KINDS", "TERMINAL_EVENT_KINDS",
    "TRUTH_MEASURED", "TRUTH_SYNTHETIC", "TRUTH_INFERRED", "ALL_TRUTH_GRADES",
    "CANCEL_TRACKING_LOST", "CANCEL_OBJECT_SWITCH", "CANCEL_EXPLICIT", "CANCEL_RESET",
    "FINGERS", "HANDS", "ALL_FINGERS", "channel_key", "finger_index",
    "PlaneSurface", "SphereSurface",
    "FingerSample", "ContactEvent", "StepResult", "ContactOracle",
    "validate_event_stream", "event_counts",
]

# -------------------------------------------------------------- vocabulary ---

EVENT_CONTACT = "Contact"
EVENT_DOWN = "Down"
EVENT_HELD = "Held"
EVENT_UP = "Up"
EVENT_CANCEL = "Cancel"

ALL_EVENT_KINDS = (EVENT_CONTACT, EVENT_DOWN, EVENT_HELD, EVENT_UP, EVENT_CANCEL)
EDGE_EVENT_KINDS = (EVENT_DOWN, EVENT_HELD, EVENT_UP, EVENT_CANCEL)
TERMINAL_EVENT_KINDS = (EVENT_UP, EVENT_CANCEL)

#: Provenance grades. They must stay distinct: a synthetic fixture must never
#: be reported as a measurement, and an inferred distance must never be
#: reported as either.
TRUTH_MEASURED = "MEASURED"
TRUTH_SYNTHETIC = "SYNTHETIC"
TRUTH_INFERRED = "INFERRED"
ALL_TRUTH_GRADES = (TRUTH_MEASURED, TRUTH_SYNTHETIC, TRUTH_INFERRED)

CANCEL_TRACKING_LOST = "TRACKING_LOST"
CANCEL_OBJECT_SWITCH = "OBJECT_SWITCH"
CANCEL_EXPLICIT = "EXPLICIT"
CANCEL_RESET = "RESET"
ALL_CANCEL_REASONS = (CANCEL_TRACKING_LOST, CANCEL_OBJECT_SWITCH,
                      CANCEL_EXPLICIT, CANCEL_RESET)

#: Finger identity within a hand. Deliberately NOT the Unity joint ids: this
#: oracle is about contact channels, and a consumer maps its own joint ids on.
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")
HANDS = ("left", "right")
ALL_FINGERS = tuple((hand, finger) for hand in HANDS for finger in FINGERS)

FRAME_ACCEPTED = "ACCEPTED"
FRAME_REVERSED = "REVERSED_TIMESTAMP"


def channel_key(hand: str, finger: str) -> str:
    """Stable string key for one contact channel."""
    _require_hand(hand)
    _require_finger(finger)
    return "{}/{}".format(hand, finger)


def finger_index(hand: str, finger: str) -> int:
    """Dense index 0..9 over the ten fingers, left hand first."""
    _require_hand(hand)
    _require_finger(finger)
    return HANDS.index(hand) * len(FINGERS) + FINGERS.index(finger)


def _require_hand(hand):
    if hand not in HANDS:
        raise ValueError("unknown hand {!r}; expected one of {}".format(hand, HANDS))


def _require_finger(finger):
    if finger not in FINGERS:
        raise ValueError("unknown finger {!r}; expected one of {}".format(
            finger, FINGERS))


# ---------------------------------------------------------------- surfaces ---

@dataclass(frozen=True)
class PlaneSurface:
    """A flat surface: signed distance along the outward normal.

    ``normal`` points away from the material, so a point on the outside has a
    positive distance and penetration is negative.
    """

    object_id: str
    point_m: Vec3
    normal: Vec3
    truth_grade: str = TRUTH_SYNTHETIC

    def __post_init__(self):
        length = math.sqrt(sum(c * c for c in self.normal))
        if length <= 0.0:
            raise ValueError("plane normal must be non-zero")
        object.__setattr__(self, "normal",
                           tuple(c / length for c in self.normal))

    def query(self, point_m: Vec3) -> Tuple[float, Vec3]:
        """Return ``(signed_distance_m, outward_normal)`` for a world point."""
        delta = tuple(p - o for p, o in zip(point_m, self.point_m))
        distance = sum(d * n for d, n in zip(delta, self.normal))
        return distance, self.normal


@dataclass(frozen=True)
class SphereSurface:
    """A sphere: distance from the surface, positive outside."""

    object_id: str
    center_m: Vec3
    radius_m: float
    truth_grade: str = TRUTH_SYNTHETIC

    def __post_init__(self):
        if self.radius_m <= 0.0:
            raise ValueError("sphere radius must be positive")

    def query(self, point_m: Vec3) -> Tuple[float, Vec3]:
        """Return ``(signed_distance_m, outward_normal)`` for a world point."""
        delta = tuple(p - c for p, c in zip(point_m, self.center_m))
        length = math.sqrt(sum(c * c for c in delta))
        if length <= 1e-12:
            # Degenerate: the point sits at the centre. Any normal is valid;
            # pick +Z deterministically so the result stays reproducible.
            return -self.radius_m, (0.0, 0.0, 1.0)
        normal = tuple(c / length for c in delta)
        return length - self.radius_m, normal


# ----------------------------------------------------------------- records ---

@dataclass
class FingerSample:
    """One finger's input for one frame.

    ``distance_m`` is the signed distance to the active surface, positive
    outside. ``None`` means no measurement this frame.

    ``normal_velocity_mps`` is recorded on events for downstream use. It is
    deliberately NOT part of the contact decision: using it would be an
    attempt to infer dynamics the oracle has no model for.
    """

    distance_m: Optional[float]
    normal_velocity_mps: Optional[float] = None
    valid: bool = True
    object_id: Optional[str] = None
    truth_grade: str = TRUTH_SYNTHETIC

    def __post_init__(self):
        if self.truth_grade not in ALL_TRUTH_GRADES:
            raise ValueError("unknown truth grade {!r}".format(self.truth_grade))
        if self.distance_m is not None and not math.isfinite(self.distance_m):
            raise ValueError("non-finite distance: {!r}".format(self.distance_m))
        if (self.normal_velocity_mps is not None
                and not math.isfinite(self.normal_velocity_mps)):
            raise ValueError("non-finite normal velocity: {!r}".format(
                self.normal_velocity_mps))


@dataclass(frozen=True)
class ContactEvent:
    """One emitted contact event."""

    kind: str
    hand: str
    finger: str
    object_id: Optional[str]
    timestamp_s: float
    sequence: int
    distance_m: Optional[float]
    normal_velocity_mps: Optional[float]
    truth_grade: str
    reason: Optional[str] = None

    @property
    def channel(self) -> str:
        return channel_key(self.hand, self.finger)

    @property
    def is_edge(self) -> bool:
        return self.kind in EDGE_EVENT_KINDS

    @property
    def is_terminal(self) -> bool:
        return self.kind in TERMINAL_EVENT_KINDS

    @property
    def finger_id(self) -> int:
        return finger_index(self.hand, self.finger)


@dataclass
class StepResult:
    """Result of one :meth:`ContactOracle.step` call."""

    timestamp_s: float
    frame_status: str
    events: List[ContactEvent] = field(default_factory=list)
    active: Dict[str, Optional[str]] = field(default_factory=dict)

    def edges(self) -> List[ContactEvent]:
        return [e for e in self.events if e.is_edge]

    def by_kind(self, kind: str) -> List[ContactEvent]:
        return [e for e in self.events if e.kind == kind]


class _ChannelState:
    """Private per-channel debounce and contact state."""

    __slots__ = ("in_contact", "object_id", "inside_frames", "outside_frames",
                 "down_sequence", "truth_grade")

    def __init__(self) -> None:
        self.in_contact = False
        self.object_id: Optional[str] = None
        self.inside_frames = 0
        self.outside_frames = 0
        self.down_sequence: Optional[int] = None
        # Provenance recorded when the contact opened. A contact established
        # from measurements stays MEASURED when it ends because tracking was
        # lost; the loss must not rewrite what the contact was made of.
        self.truth_grade: Optional[str] = None


# ------------------------------------------------------------------ oracle ---

class ContactOracle:
    """Schmitt-trigger contact event oracle for ten fingers on two hands.

    Args:
        down_distance_m: distance at or below which a finger counts as
            touching. Must be ``< up_distance_m`` to form a hysteresis band.
        up_distance_m: distance above which a finger counts as released.
        down_debounce_frames: consecutive in-range frames required before
            ``Down``. ``1`` means report immediately.
        up_debounce_frames: consecutive out-of-range frames required before
            ``Up``.
        loss_cancel_frames: consecutive frames without a usable sample before
            the contact is cancelled as lost. ``1`` cancels on the first bad
            frame, which is the safe default: a phantom ``Held`` must never be
            reported for a finger that is no longer tracked.
        emit_contact: also emit the per-frame ``Contact`` state mirror.
    """

    def __init__(
        self,
        down_distance_m: float = 0.008,
        up_distance_m: float = 0.014,
        down_debounce_frames: int = 2,
        up_debounce_frames: int = 2,
        loss_cancel_frames: int = 1,
        emit_contact: bool = True,
    ) -> None:
        if not math.isfinite(down_distance_m) or not math.isfinite(up_distance_m):
            raise ValueError("thresholds must be finite")
        if not down_distance_m < up_distance_m:
            raise ValueError(
                "down_distance_m ({}) must be strictly less than up_distance_m "
                "({}) to form a hysteresis band".format(down_distance_m, up_distance_m))
        if down_debounce_frames < 1:
            raise ValueError("down_debounce_frames must be >= 1")
        if up_debounce_frames < 1:
            raise ValueError("up_debounce_frames must be >= 1")
        if loss_cancel_frames < 1:
            raise ValueError("loss_cancel_frames must be >= 1")

        self.down_distance_m = float(down_distance_m)
        self.up_distance_m = float(up_distance_m)
        self.down_debounce_frames = int(down_debounce_frames)
        self.up_debounce_frames = int(up_debounce_frames)
        self.loss_cancel_frames = int(loss_cancel_frames)
        self.emit_contact = bool(emit_contact)

        self._channels: Dict[str, _ChannelState] = {}
        self._sequence = 0
        self._last_timestamp: Optional[float] = None
        self.suppressed_micro_contacts = 0

    # -- lifecycle ---------------------------------------------------------

    def reset(self) -> None:
        """Forget all channel state and restart the event sequence."""
        self._channels.clear()
        self._sequence = 0
        self._last_timestamp = None
        self.suppressed_micro_contacts = 0

    def active_channels(self) -> Dict[str, Optional[str]]:
        """Channels currently in contact, mapped to their object id."""
        return {key: state.object_id
                for key, state in self._channels.items() if state.in_contact}

    def is_in_contact(self, hand: str, finger: str) -> bool:
        state = self._channels.get(channel_key(hand, finger))
        return bool(state and state.in_contact)

    def event_sequence(self) -> int:
        return self._sequence

    # -- main entry point --------------------------------------------------

    def step(
        self,
        timestamp_s: float,
        samples: Dict[Tuple[str, str], FingerSample],
    ) -> StepResult:
        """Advance one frame.

        Args:
            timestamp_s: frame time in seconds. A timestamp earlier than the
                previous frame is rejected: the frame's events are dropped and
                no channel state changes, because a reversed frame cannot be
                trusted to describe the future of a contact.
            samples: ``(hand, finger) -> FingerSample``. A channel absent from
                the mapping had no measurement this frame.

        Returns:
            :class:`StepResult` whose ``events`` are ordered by hand then
            finger, then by the order they were generated within a channel.
        """
        if not math.isfinite(timestamp_s):
            raise ValueError("non-finite timestamp: {!r}".format(timestamp_s))

        if self._last_timestamp is not None and timestamp_s < self._last_timestamp:
            return StepResult(timestamp_s=timestamp_s, frame_status=FRAME_REVERSED,
                              events=[], active=self.active_channels())

        # Validate the WHOLE frame before letting it touch any state. The clock
        # used to advance first, so a frame that raised on a malformed sample
        # had already moved _last_timestamp; a caller catching the error and
        # retrying the same timestamp then faced a clock that had moved for a
        # frame that was never processed.
        for key, sample in samples.items():
            if not (isinstance(key, tuple) and len(key) == 2):
                raise ValueError(
                    "channel key must be a (hand, finger) pair; got {!r}".format(key))
            hand, finger = key
            _require_hand(hand)
            _require_finger(finger)
            if not isinstance(sample, FingerSample):
                raise TypeError(
                    "sample for {} must be a FingerSample, got {!r}".format(
                        key, type(sample).__name__))

        self._last_timestamp = timestamp_s

        events: List[ContactEvent] = []
        for hand, finger in ALL_FINGERS:
            key = channel_key(hand, finger)
            state = self._channels.setdefault(key, _ChannelState())
            sample = samples.get((hand, finger))
            events.extend(self._step_channel(hand, finger, state, sample,
                                             timestamp_s))

        return StepResult(timestamp_s=timestamp_s, frame_status=FRAME_ACCEPTED,
                          events=events, active=self.active_channels())

    def cancel(
        self,
        hand: Optional[str] = None,
        finger: Optional[str] = None,
        reason: str = CANCEL_EXPLICIT,
        timestamp_s: Optional[float] = None,
    ) -> List[ContactEvent]:
        """Cancel active contacts, emitting one ``Cancel`` per open contact.

        Args:
            hand: restrict to one hand; ``None`` means every hand.
            finger: restrict to one finger; ``None`` means every finger.
            reason: one of :data:`ALL_CANCEL_REASONS`.
            timestamp_s: frame time to stamp on the events. Defaults to the
                last observed timestamp.

        Returns:
            The ``Cancel`` events, ordered by hand then finger. Channels that
            were not in contact produce nothing, so this can never emit a
            terminal without an open ``Down``.
        """
        if hand is not None:
            _require_hand(hand)
        if finger is not None:
            _require_finger(finger)
        if reason not in ALL_CANCEL_REASONS:
            raise ValueError("unknown cancel reason {!r}".format(reason))

        stamp = self._last_timestamp if timestamp_s is None else timestamp_s
        if stamp is None:
            return []

        # A Cancel is an event in the stream, so its stamp has to obey the same
        # rules as a frame timestamp. Accepting NaN here poisoned the stream
        # (NaN compares false against everything, so the monotonicity check in
        # validate_event_stream waved it through), and accepting a stamp
        # earlier than the last frame emitted an event that its own validator
        # then rejected.
        if not math.isfinite(stamp):
            raise ValueError("non-finite cancel timestamp: {!r}".format(stamp))
        if self._last_timestamp is not None and stamp < self._last_timestamp:
            raise ValueError(
                "cancel timestamp {} precedes the last frame {}".format(
                    stamp, self._last_timestamp))

        events: List[ContactEvent] = []
        for candidate_hand, candidate_finger in ALL_FINGERS:
            if hand is not None and candidate_hand != hand:
                continue
            if finger is not None and candidate_finger != finger:
                continue
            key = channel_key(candidate_hand, candidate_finger)
            state = self._channels.get(key)
            if state is None or not state.in_contact:
                continue
            events.append(self._terminate(candidate_hand, candidate_finger, state,
                                          stamp, EVENT_CANCEL, None, None,
                                          None, reason))

        # Events emitted at a later stamp advance the clock, otherwise a
        # subsequent step() could be accepted at an earlier time and produce a
        # stream whose timestamps go backwards.
        if timestamp_s is not None and (self._last_timestamp is None
                                        or timestamp_s > self._last_timestamp):
            self._last_timestamp = timestamp_s
        return events

    # -- internals ---------------------------------------------------------

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def _terminate(self, hand, finger, state, timestamp_s, kind, distance,
                   velocity, grade, reason):
        """Close an open contact, recording WHICH object it terminated.

        The latch is cleared first, so a duplicate terminal is impossible even
        if a caller reprocesses the same frame. The contact's identity and
        provenance are captured BEFORE that clearing: without them an ``Up`` or
        a ``Cancel`` could not say what was released, a loss could not be told
        apart from a release, and the validator had no object to check
        continuity against.
        """
        object_id = state.object_id
        # A terminal that carries no grade of its own (tracking loss has no
        # measurement to read one from) inherits the grade the contact was
        # established with. Defaulting to SYNTHETIC instead would relabel a
        # measured contact as synthetic merely because it ended badly.
        effective_grade = grade if grade is not None else state.truth_grade
        if effective_grade is None:
            effective_grade = TRUTH_SYNTHETIC

        state.in_contact = False
        state.object_id = None
        state.truth_grade = None
        state.inside_frames = 0
        state.outside_frames = 0
        state.down_sequence = None
        return ContactEvent(
            kind=kind, hand=hand, finger=finger, object_id=object_id,
            timestamp_s=timestamp_s, sequence=self._next_sequence(),
            distance_m=distance, normal_velocity_mps=velocity,
            truth_grade=effective_grade, reason=reason)

    def _step_channel(self, hand, finger, state, sample, timestamp_s):
        events: List[ContactEvent] = []

        if sample is None or not sample.valid or sample.distance_m is None:
            return self._handle_no_measurement(hand, finger, state, sample,
                                               timestamp_s)

        distance = float(sample.distance_m)
        grade = sample.truth_grade
        object_id = sample.object_id

        # --- object switch while a contact is open -------------------------
        if state.in_contact and object_id != state.object_id:
            events.append(self._terminate(
                hand, finger, state, timestamp_s, EVENT_CANCEL, distance,
                sample.normal_velocity_mps, grade, CANCEL_OBJECT_SWITCH))

        if distance <= self.down_distance_m:
            state.inside_frames += 1
            state.outside_frames = 0
            if state.in_contact:
                events.append(self._emit(hand, finger, state, EVENT_HELD,
                                         timestamp_s, distance,
                                         sample.normal_velocity_mps, grade, None))
            elif state.inside_frames >= self.down_debounce_frames:
                state.in_contact = True
                state.object_id = object_id
                # Remember what the contact was made of, so a later terminal
                # can report the same provenance instead of inventing one.
                state.truth_grade = grade
                events.append(self._emit(hand, finger, state, EVENT_DOWN,
                                         timestamp_s, distance,
                                         sample.normal_velocity_mps, grade, None))
        elif distance > self.up_distance_m:
            if state.in_contact:
                state.outside_frames += 1
                state.inside_frames = 0
                if state.outside_frames >= self.up_debounce_frames:
                    events.append(self._terminate(
                        hand, finger, state, timestamp_s, EVENT_UP, distance,
                        sample.normal_velocity_mps, grade, None))
                else:
                    # Still latched: the release is not yet debounced, so the
                    # contact remains held for these frames.
                    events.append(self._emit(hand, finger, state, EVENT_HELD,
                                             timestamp_s, distance,
                                             sample.normal_velocity_mps, grade, None))
            else:
                if 0 < state.inside_frames < self.down_debounce_frames:
                    # The finger entered range but left again before the down
                    # debounce completed. Such a pass is deliberately NOT
                    # reported as a contact; it is counted so a caller can see
                    # that fast traversal happened rather than silently losing
                    # it.
                    self.suppressed_micro_contacts += 1
                state.inside_frames = 0
                state.outside_frames += 1
        else:
            # Hysteresis band: hold whatever state we are in.
            state.inside_frames = 0
            state.outside_frames = 0
            if state.in_contact:
                events.append(self._emit(hand, finger, state, EVENT_HELD,
                                         timestamp_s, distance,
                                         sample.normal_velocity_mps, grade, None))

        if self.emit_contact and state.in_contact:
            events.append(self._emit(hand, finger, state, EVENT_CONTACT,
                                     timestamp_s, distance,
                                     sample.normal_velocity_mps, grade, None))
        return events

    def _handle_no_measurement(self, hand, finger, state, sample, timestamp_s):
        events: List[ContactEvent] = []
        if not state.in_contact:
            state.inside_frames = 0
            state.outside_frames = 0
            return events

        state.outside_frames += 1
        if state.outside_frames >= self.loss_cancel_frames:
            # No measurement, so no grade comes from a sample; _terminate falls
            # back to the grade the contact was opened with. Passing SYNTHETIC
            # here would overwrite a measured contact's provenance.
            grade = None if sample is None else sample.truth_grade
            velocity = None if sample is None else sample.normal_velocity_mps
            events.append(self._terminate(
                hand, finger, state, timestamp_s, EVENT_CANCEL, None, velocity,
                grade, CANCEL_TRACKING_LOST))
        return events

    def _emit(self, hand, finger, state, kind, timestamp_s, distance, velocity,
              grade, reason):
        return ContactEvent(
            kind=kind, hand=hand, finger=finger, object_id=state.object_id,
            timestamp_s=timestamp_s, sequence=self._next_sequence(),
            distance_m=distance, normal_velocity_mps=velocity,
            truth_grade=grade, reason=reason)


# -------------------------------------------------------------- validation ---

def validate_event_stream(events: Sequence[ContactEvent]) -> List[str]:
    """Check the contact grammar and return a list of violations.

    Only edge events (``Down``/``Held``/``Up``/``Cancel``) participate; the
    ``Contact`` state mirror is ignored by design because it is emitted every
    frame a channel is in contact and carries no edge information.

    Invariants checked, per channel:

    * a ``Down`` never arrives while a contact is open (no duplicates)
    * ``Held`` and terminals never arrive without an open contact
    * exactly one terminal closes each ``Down`` (at most one terminal per Down)
    * sequence numbers strictly increase over the whole stream
    * timestamps never go backwards
    * a ``Down`` names the object it is on, and the terminal that closes it
      names the SAME object -- the object identity is carried across the whole
      contact rather than being dropped at the end
    * a ``Contact`` mirror appears only while a contact is genuinely open, and
      reports the same object as its open ``Down`` (no ghost ``Contact``)
    """
    problems: List[str] = []
    open_down: Dict[str, ContactEvent] = {}
    last_sequence = -1
    last_timestamp = None

    for event in events:
        if event.kind not in ALL_EVENT_KINDS:
            problems.append("event {} has unknown kind {!r}".format(
                event.sequence, event.kind))
            continue
        if event.sequence <= last_sequence:
            problems.append("sequence did not increase at event {} ({})".format(
                event.sequence, event.kind))
        last_sequence = max(last_sequence, event.sequence)

        # A non-finite timestamp is checked explicitly rather than relying on
        # the backwards comparison: NaN compares false against everything, so a
        # NaN stamp slipped through the monotonicity test unnoticed.
        if not math.isfinite(event.timestamp_s):
            problems.append("event {} has a non-finite timestamp {!r}".format(
                event.sequence, event.timestamp_s))
        elif last_timestamp is not None and event.timestamp_s < last_timestamp:
            problems.append("timestamp went backwards at event {} ({})".format(
                event.sequence, event.kind))
        if math.isfinite(event.timestamp_s):
            last_timestamp = event.timestamp_s

        channel = event.channel

        # The Contact state mirror is not an edge, but it still has to be
        # backed by a real open contact: an unbacked mirror is a ghost.
        if event.kind == EVENT_CONTACT:
            if channel not in open_down:
                problems.append(
                    "ghost Contact on {} (event {}): no open Down".format(
                        channel, event.sequence))
            elif (event.object_id is not None
                  and event.object_id != open_down[channel].object_id):
                problems.append(
                    "Contact on {} (event {}) reports object {!r} but its open "
                    "Down (event {}) is on {!r}".format(
                        channel, event.sequence, event.object_id,
                        open_down[channel].sequence, open_down[channel].object_id))
            continue

        if not event.is_edge:
            continue

        if event.kind == EVENT_DOWN:
            if channel in open_down:
                problems.append(
                    "duplicate Down on {}: event {} opened while event {} was "
                    "still open".format(channel, event.sequence,
                                        open_down[channel].sequence))
            if event.object_id is None:
                problems.append(
                    "Down on {} (event {}) does not name the object it is "
                    "on".format(channel, event.sequence))
            open_down[channel] = event
        elif event.kind == EVENT_HELD:
            if channel not in open_down:
                problems.append("Held on {} without an open Down (event {})".format(
                    channel, event.sequence))
        else:
            if channel not in open_down:
                problems.append("{} on {} without an open Down (event {})".format(
                    event.kind, channel, event.sequence))
            else:
                terminated = open_down.pop(channel)
                # Object continuity: the terminal must close the same object
                # the Down opened. Without this the object id could silently
                # change mid-contact and nobody would notice.
                if event.object_id is None:
                    problems.append(
                        "{} on {} (event {}) does not name the object it "
                        "terminated".format(event.kind, channel, event.sequence))
                elif (terminated.object_id is not None
                      and event.object_id != terminated.object_id):
                    problems.append(
                        "{} on {} (event {}) terminated object {!r} but its Down "
                        "(event {}) was on {!r}".format(
                            event.kind, channel, event.sequence, event.object_id,
                            terminated.sequence, terminated.object_id))

    for channel, event in sorted(open_down.items()):
        problems.append("Down on {} (event {}) was never terminated".format(
            channel, event.sequence))
    return problems


def event_counts(events: Iterable[ContactEvent]) -> Dict[str, int]:
    counts = {kind: 0 for kind in ALL_EVENT_KINDS}
    for event in events:
        counts[event.kind] = counts.get(event.kind, 0) + 1
    return counts


# ---------------------------------------------------------------- self-check ---

def _demo():  # pragma: no cover - manual diagnostics only
    oracle = ContactOracle()
    plane = PlaneSurface(object_id="table", point_m=(0.0, 0.0, 0.0),
                         normal=(0.0, 0.0, 1.0))
    all_events = []
    for i in range(45):
        # Approach, penetrate, then leave well past the release threshold.
        height = 0.03 - 0.0015 * i if i < 20 else 0.0015 * (i - 20)
        distance, _normal = plane.query((0.0, 0.0, height))
        result = oracle.step(i * (1.0 / 60.0),
                             {("right", "Index"): FingerSample(distance_m=distance,
                                                               object_id="table")})
        all_events.extend(result.events)
    for event in all_events:
        if event.is_edge:
            print("{:6.3f}s {:8s} {:10s} seq={} dist={}".format(
                event.timestamp_s, event.kind, event.channel, event.sequence,
                "None" if event.distance_m is None
                else "{:.5f}".format(event.distance_m)))
    print("counts:", event_counts(all_events))
    print("violations:", validate_event_stream(all_events))


if __name__ == "__main__":
    _demo()
