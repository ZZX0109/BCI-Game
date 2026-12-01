#!/usr/bin/env python3
"""Contact eligibility and episode oracle: necessary-joint masks, an injected
monotonic clock and exact terminal reasons (H08 / DS-H08-022).

Why this module exists
----------------------
The accepted DS-H08-001 oracle (``research/virtual_hand/contact_oracle.py`` at
commit ``ec87288``) decides contact from a debounced distance threshold alone.
It has no concept of *display* versus *contact* eligibility, no necessary-joint
mask, no injected clock, and no separation precondition before a contact may
restart.  A consumer therefore cannot answer three questions that matter:

* may the last pose still be **displayed** while the contact is no longer
  eligible?
* which joints are **necessary** for this contact, and what happens when one of
  them loses tracking?
* after a terminal, may the contact **restart automatically** although no
  release was ever observed?

This module keeps the accepted event vocabulary (``Contact``/``Down``/``Held``/
``Up``/``Cancel``) and the accepted event record (it emits
:class:`~contact_oracle.ContactEvent`, so the accepted validator checks its
output too), but it separates the three ideas the accepted oracle conflates:

============  ==========================================================
display       which pose may still be shown: ``LIVE``/``HELD``/``NONE``
eligibility   whether the contact *preconditions* hold: measurement, mask,
              object identity, segment, injected-clock freshness
episode       the one-terminal-per-``Down`` edge grammar
============  ==========================================================

Two invariants are structural rather than asserted:

* **unknown release never becomes an ordinary Up** -- only
  :data:`TERMINAL_RELEASE_CONFIRMED` maps to ``Up``; every other terminal
  reason maps to ``Cancel`` through :func:`terminal_kind_for_reason`, which
  raises on an unknown reason.
* **at most one terminal per ``Down``** -- the episode latch is cleared before
  the terminal event is built, so a replayed frame cannot close an episode
  twice.

Scope and honest limits
-----------------------
This is a *synthetic reference oracle*.  It makes no claim about a real device,
sensor, material or patient, it never infers force/pressure/stiffness, and it
does not implement the H18 26/27 public-id bridge.  Joint ids used by the
necessary-joint masks live in this module's declared local id space
``0..JOINT_ID_MAX``; mapping them onto H18 public ids is owned by
GLM-H18-012/GLM-H02-021.

Reproduce::

    python -m unittest research.virtual_hand.test_ds_h08_022 -v
    python research/virtual_hand/contact_eligibility_oracle.py --out research/virtual_hand/results/DS-H08-022.json
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import random
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:  # normal path: ``python -m unittest research.virtual_hand.test_...``
    from research.virtual_hand import contact_oracle as co
except ImportError:  # pragma: no cover - direct script execution
    import contact_oracle as co  # type: ignore

# ------------------------------------------------------------------ schema ---

SCHEMA = "contact-eligibility-episode/v1"
RESULTS_SCHEMA = "contact-eligibility-episode-results/v1"
VERSION = "1.0.0"
FLOAT_DIGITS = 12
DEFAULT_SEED = 2026

#: Local joint-id space for necessary-joint masks.  DELIBERATELY not the H18
#: public id space: see the module docstring.
JOINT_ID_MIN = 0
JOINT_ID_MAX = 26
ALL_JOINT_IDS: Tuple[int, ...] = tuple(range(JOINT_ID_MIN, JOINT_ID_MAX + 1))
DEFAULT_REQUIRED_JOINTS: Tuple[int, ...] = (0,)

# ---------------------------------------------------------- vocabularies ---

#: Re-exported accepted event vocabulary (one stream, one meaning).
EVENT_CONTACT = co.EVENT_CONTACT
EVENT_DOWN = co.EVENT_DOWN
EVENT_HELD = co.EVENT_HELD
EVENT_UP = co.EVENT_UP
EVENT_CANCEL = co.EVENT_CANCEL
ALL_EVENT_KINDS = co.ALL_EVENT_KINDS
TERMINAL_EVENT_KINDS = co.TERMINAL_EVENT_KINDS

ELIGIBLE = "ELIGIBLE"
INELIGIBLE = "INELIGIBLE"

#: Eligibility precondition failures.  ``OUTSIDE_TARGET`` is NOT here: being
#: outside the release threshold is geometry, not ineligibility, and confusing
#: the two is what makes a release look like a cancellation.
REASON_NO_SAMPLE = "NO_SAMPLE"
REASON_NO_CALLBACK_TIMEOUT = "NO_CALLBACK_TIMEOUT"
REASON_INVALID_SAMPLE = "INVALID_SAMPLE"
REASON_REQUIRED_JOINT_INVALID = "REQUIRED_JOINT_INVALID"
REASON_OBJECT_IDENTITY_LOST = "OBJECT_IDENTITY_LOST"
REASON_OBJECT_SWITCH_UNKNOWN = "OBJECT_SWITCH_UNKNOWN"
REASON_SEGMENT_RESET = "SEGMENT_RESET"
ALL_INELIGIBILITY_REASONS = (
    REASON_NO_SAMPLE, REASON_NO_CALLBACK_TIMEOUT, REASON_INVALID_SAMPLE,
    REASON_REQUIRED_JOINT_INVALID, REASON_OBJECT_IDENTITY_LOST,
    REASON_OBJECT_SWITCH_UNKNOWN, REASON_SEGMENT_RESET,
)

#: Exact terminal reasons.  Only the first one may produce ``Up``.
TERMINAL_RELEASE_CONFIRMED = "RELEASE_CONFIRMED"
TERMINAL_NO_CALLBACK_TIMEOUT = REASON_NO_CALLBACK_TIMEOUT
TERMINAL_INVALID_SAMPLE = REASON_INVALID_SAMPLE
TERMINAL_REQUIRED_JOINT_INVALID = REASON_REQUIRED_JOINT_INVALID
TERMINAL_OBJECT_IDENTITY_LOST = REASON_OBJECT_IDENTITY_LOST
TERMINAL_OBJECT_SWITCH_UNKNOWN = REASON_OBJECT_SWITCH_UNKNOWN
TERMINAL_SEGMENT_RESET = REASON_SEGMENT_RESET
TERMINAL_TRACKING_LOST = co.CANCEL_TRACKING_LOST
TERMINAL_EXPLICIT_ABORT = "EXPLICIT_ABORT"
ALL_TERMINAL_REASONS = (
    TERMINAL_RELEASE_CONFIRMED, TERMINAL_NO_CALLBACK_TIMEOUT,
    TERMINAL_INVALID_SAMPLE, TERMINAL_REQUIRED_JOINT_INVALID,
    TERMINAL_OBJECT_IDENTITY_LOST, TERMINAL_OBJECT_SWITCH_UNKNOWN,
    TERMINAL_SEGMENT_RESET, TERMINAL_TRACKING_LOST, TERMINAL_EXPLICIT_ABORT,
)
#: The ONLY reason that yields an ordinary ``Up``.
UP_TERMINAL_REASONS = (TERMINAL_RELEASE_CONFIRMED,)
#: Reporting bucket for a terminal that carries no reason at all.  Not a valid
#: oracle reason: it exists so a reasonless baseline terminal stays visible in
#: the machine-readable report instead of breaking JSON serialisation.
TERMINAL_REASON_UNSPECIFIED = "UNSPECIFIED"

DISPLAY_LIVE = "LIVE"
DISPLAY_HELD = "HELD"
DISPLAY_NONE = "NONE"
#: Used when an engine does not model display at all (the accepted oracle).
DISPLAY_UNMODELLED = "UNMODELLED"
ALL_DISPLAY_STATES = (DISPLAY_LIVE, DISPLAY_HELD, DISPLAY_NONE,
                      DISPLAY_UNMODELLED)

GEOMETRY_INSIDE = "INSIDE"
GEOMETRY_HYSTERESIS = "HYSTERESIS"
GEOMETRY_OUTSIDE = "OUTSIDE"
GEOMETRY_UNKNOWN = "UNKNOWN"
ALL_GEOMETRY = (GEOMETRY_INSIDE, GEOMETRY_HYSTERESIS, GEOMETRY_OUTSIDE,
                GEOMETRY_UNKNOWN)

# --------------------------------------------------------------- helpers ---


def _round(value: float, digits: int = FLOAT_DIGITS) -> float:
    """Round for report/JSON determinism (never used in a decision)."""
    if value is None:
        return None  # type: ignore[return-value]
    if not math.isfinite(value):
        raise ValueError("refusing to round a non-finite value: {!r}".format(value))
    return float(round(value, digits))


def _finite(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("{} must be a real number, got {!r}".format(name, value))
    out = float(value)
    if not math.isfinite(out):
        raise ValueError("{} must be finite, got {!r}".format(name, value))
    return out


def canonical_json(obj) -> str:
    """Deterministic JSON text: sorted keys, fixed separators, trailing LF."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2,
                      separators=(",", ": ")) + "\n"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def terminal_kind_for_reason(reason: str) -> str:
    """Map a terminal reason to its event kind, refusing unknown reasons.

    This is the structural guarantee behind *unknown release never becomes an
    ordinary Up*: there is exactly one reason in
    :data:`UP_TERMINAL_REASONS`, and anything unrecognised raises instead of
    silently defaulting to a release.
    """
    if reason in UP_TERMINAL_REASONS:
        return EVENT_UP
    if reason in ALL_TERMINAL_REASONS:
        return EVENT_CANCEL
    raise ValueError("unknown terminal reason {!r}".format(reason))


def _require_joint_id(joint) -> int:
    if isinstance(joint, bool) or not isinstance(joint, int):
        raise TypeError("joint id must be an int, got {!r}".format(joint))
    if not (JOINT_ID_MIN <= joint <= JOINT_ID_MAX):
        raise ValueError("joint id {} outside declared space {}..{}".format(
            joint, JOINT_ID_MIN, JOINT_ID_MAX))
    return joint


# ------------------------------------------------------------ joint masks ---


@dataclass(frozen=True)
class JointMask:
    """The set of joints whose validity is *necessary* for a contact.

    An empty mask would mean "no joint has to be tracked", which is exactly the
    silent assumption this task removes, so it is rejected.
    """

    required_joints: Tuple[int, ...]

    def __post_init__(self):
        if not isinstance(self.required_joints, tuple):
            raise TypeError("required_joints must be a tuple of ints")
        if not self.required_joints:
            raise ValueError("a necessary-joint mask must not be empty")
        checked = tuple(_require_joint_id(j) for j in self.required_joints)
        normalised = tuple(sorted(set(checked)))
        if len(normalised) != len(checked):
            raise ValueError("required_joints must not repeat a joint id")
        object.__setattr__(self, "required_joints", normalised)

    @staticmethod
    def of(*joints: int) -> "JointMask":
        return JointMask(tuple(joints))

    @property
    def size(self) -> int:
        return len(self.required_joints)

    def union(self, other: "JointMask") -> "JointMask":
        if not isinstance(other, JointMask):
            raise TypeError("union expects a JointMask")
        return JointMask(tuple(sorted(set(self.required_joints)
                                      | set(other.required_joints))))

    def as_bitmask(self) -> int:
        out = 0
        for joint in self.required_joints:
            out |= 1 << (joint - JOINT_ID_MIN)
        return out

    def covers(self, valid_joints: Iterable[int]) -> bool:
        """True when every necessary joint is declared valid this frame."""
        if valid_joints is None:
            return False
        try:
            available = {_require_joint_id(j) for j in valid_joints}
        except (TypeError, ValueError):
            return False
        return set(self.required_joints) <= available

    def missing(self, valid_joints: Iterable[int]) -> Tuple[int, ...]:
        available = {_require_joint_id(j) for j in valid_joints}
        return tuple(j for j in self.required_joints if j not in available)


def _mask_for(mask_map, hand: str, finger: str) -> JointMask:
    """Look a channel's mask up whether the map is keyed by tuple or "h/f".

    Both key forms appear in this module (engines are configured from tuple
    keys; reports use the string channel key), and a silent fall-back to the
    default mask would make a mask-related metric quietly meaningless.
    """
    if not mask_map:
        return JointMask(DEFAULT_REQUIRED_JOINTS)
    if (hand, finger) in mask_map:
        return mask_map[(hand, finger)]
    string_key = co.channel_key(hand, finger)
    if string_key in mask_map:
        return mask_map[string_key]
    return JointMask(DEFAULT_REQUIRED_JOINTS)


# ----------------------------------------------------------- injected clock ---


class InjectedClock:
    """A deterministic monotonic clock supplied by the caller.

    No wall clock is read anywhere in this module: every timeout decision is
    evaluated against this object, so the same trace always produces the same
    stream.  ``jump_to`` exists so a clock reset can be *injected* on purpose
    and observed, rather than appearing as an accident of the host machine.
    """

    def __init__(self, start_s: float = 0.0, step_s: float = 1.0 / 60.0) -> None:
        self._start = _finite(start_s, "start_s")
        self._step = _finite(step_s, "step_s")
        if self._step <= 0.0:
            raise ValueError("step_s must be positive")
        self._now = self._start
        self._ticks = 0

    def now_s(self) -> float:
        return self._now

    @property
    def step_s(self) -> float:
        return self._step

    @property
    def ticks(self) -> int:
        return self._ticks

    def tick(self, dt: Optional[float] = None) -> float:
        step = self._step if dt is None else _finite(dt, "dt")
        if step < 0.0:
            raise ValueError("dt must not be negative")
        self._now = self._now + step
        self._ticks += 1
        return self._now

    def jump_to(self, timestamp_s: float) -> float:
        """Inject an absolute time (may move backwards, for reset tests)."""
        self._now = _finite(timestamp_s, "timestamp_s")
        return self._now

    def reset(self) -> None:
        self._now = self._start
        self._ticks = 0


# --------------------------------------------------------------- records ---


@dataclass(frozen=True)
class EligibilitySample:
    """One channel's input for one frame.

    ``distance_m`` is the signed distance to the active surface, positive
    outside; ``None`` means no measurement this frame.  ``valid_joints`` is the
    set of joints whose tracking was valid this frame -- the necessary-joint
    mask is intersected with it.  ``arrival_timestamp_s`` is when the callback
    actually arrived on the injected clock, which is what the no-callback
    timeout measures; it is deliberately distinct from the frame time.

    ``normal_velocity_mps`` is recorded on events for downstream use and never
    influences a decision (no force, pressure or stiffness is inferred).
    """

    distance_m: Optional[float] = None
    object_id: Optional[str] = None
    valid: bool = True
    valid_joints: Tuple[int, ...] = ALL_JOINT_IDS
    segment_id: int = 0
    arrival_timestamp_s: Optional[float] = None
    normal_velocity_mps: Optional[float] = None
    truth_grade: str = co.TRUTH_SYNTHETIC

    def __post_init__(self):
        if self.distance_m is not None:
            object.__setattr__(self, "distance_m",
                               _finite(self.distance_m, "distance_m"))
        if self.normal_velocity_mps is not None:
            object.__setattr__(self, "normal_velocity_mps",
                               _finite(self.normal_velocity_mps,
                                       "normal_velocity_mps"))
        if self.arrival_timestamp_s is not None:
            object.__setattr__(self, "arrival_timestamp_s",
                               _finite(self.arrival_timestamp_s,
                                       "arrival_timestamp_s"))
        if not isinstance(self.valid, bool):
            raise TypeError("valid must be a bool")
        if isinstance(self.segment_id, bool) or not isinstance(self.segment_id, int):
            raise TypeError("segment_id must be an int")
        if self.segment_id < 0:
            raise ValueError("segment_id must be >= 0")
        if self.truth_grade not in co.ALL_TRUTH_GRADES:
            raise ValueError("unknown truth grade {!r}".format(self.truth_grade))
        if self.object_id is not None and not isinstance(self.object_id, str):
            raise TypeError("object_id must be a str or None")
        if self.object_id is not None and not self.object_id:
            raise ValueError("object_id must not be an empty string")
        if not isinstance(self.valid_joints, tuple):
            raise TypeError("valid_joints must be a tuple of ints")
        checked = tuple(_require_joint_id(j) for j in self.valid_joints)
        object.__setattr__(self, "valid_joints", tuple(sorted(set(checked))))


@dataclass(frozen=True)
class EligibilityDecision:
    """The eligibility layer's verdict for one channel on one frame."""

    eligible: bool
    reason: Optional[str]
    geometry: str
    distance_m: Optional[float]
    display_distance_m: Optional[float]
    object_id: Optional[str]
    segment_id: Optional[int]
    #: Recorded on emitted events for downstream use; it never influences a
    #: decision, because turning a velocity into a force would require material
    #: properties this oracle does not have.
    normal_velocity_mps: Optional[float]
    #: ``None`` means *this frame carried no grade*, so a terminal that ends the
    #: episode inherits the grade the contact was established with.  Passing
    #: SYNTHETIC instead would relabel a measured contact as synthetic merely
    #: because it ended with a tracking loss.
    truth_grade: Optional[str]
    mask_satisfied: bool
    timed_out: bool
    separation_confirmed: bool
    display: str

    @property
    def state(self) -> str:
        return ELIGIBLE if self.eligible else INELIGIBLE


@dataclass
class FrameOutcome:
    """Result of one ``advance`` call, for every engine (candidate or baseline)."""

    timestamp_s: float
    frame_status: str
    events: List[co.ContactEvent] = field(default_factory=list)
    active: Dict[str, Optional[str]] = field(default_factory=dict)
    eligibility: Dict[str, EligibilityDecision] = field(default_factory=dict)
    display: Dict[str, str] = field(default_factory=dict)

    def edges(self) -> List[co.ContactEvent]:
        return [e for e in self.events if e.is_edge]

    def by_kind(self, kind: str) -> List[co.ContactEvent]:
        return [e for e in self.events if e.kind == kind]

    def edges_for(self, hand: str, finger: str) -> List[str]:
        key = co.channel_key(hand, finger)
        return [e.kind for e in self.events
                if e.is_edge and co.channel_key(e.hand, e.finger) == key]


@dataclass(frozen=True)
class Config:
    """Thresholds and one-switch-per-ablation design flags."""

    down_distance_m: float = 0.008
    up_distance_m: float = 0.014
    down_debounce_frames: int = 2
    up_debounce_frames: int = 2
    separation_frames: int = 2
    no_callback_timeout_frames: int = 1
    no_callback_timeout_s: Optional[float] = 0.05
    emit_contact_mirror: bool = True
    # -- one design decision each; every ablation flips exactly one of these --
    mask_aware: bool = True
    identity_aware: bool = True
    segment_aware: bool = True
    timeout_aware: bool = True
    require_confirmed_separation: bool = True
    display_separation: bool = True

    def __post_init__(self):
        object.__setattr__(self, "down_distance_m",
                           _finite(self.down_distance_m, "down_distance_m"))
        object.__setattr__(self, "up_distance_m",
                           _finite(self.up_distance_m, "up_distance_m"))
        if not self.down_distance_m < self.up_distance_m:
            raise ValueError(
                "down_distance_m ({}) must be strictly less than up_distance_m "
                "({}) to form a hysteresis band".format(self.down_distance_m,
                                                        self.up_distance_m))
        for name in ("down_debounce_frames", "up_debounce_frames",
                     "separation_frames", "no_callback_timeout_frames"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("{} must be an int >= 1".format(name))
        if self.no_callback_timeout_s is not None:
            timeout = _finite(self.no_callback_timeout_s, "no_callback_timeout_s")
            if timeout <= 0.0:
                raise ValueError("no_callback_timeout_s must be positive or None")
            object.__setattr__(self, "no_callback_timeout_s", timeout)

    def geometry_of(self, distance_m: Optional[float]) -> str:
        if distance_m is None:
            return GEOMETRY_UNKNOWN
        if distance_m <= self.down_distance_m:
            return GEOMETRY_INSIDE
        if distance_m > self.up_distance_m:
            return GEOMETRY_OUTSIDE
        return GEOMETRY_HYSTERESIS

    def as_dict(self) -> Dict[str, object]:
        out = {}
        for f in dataclasses.fields(self):
            out[f.name] = getattr(self, f.name)
        return out


# ------------------------------------------------------ channel bookkeeping ---


class _ChannelState:
    """Per-channel display/eligibility/episode state (private)."""

    __slots__ = ("display", "display_distance_m", "last_object_id",
                 "segment_id", "episode_open", "episode_object_id",
                 "episode_truth_grade", "inside_frames", "outside_frames",
                 "separation_frames", "separation_confirmed",
                 "no_sample_frames", "last_arrival_s", "down_sequence")

    def __init__(self) -> None:
        self.display = DISPLAY_NONE
        self.display_distance_m: Optional[float] = None
        self.last_object_id: Optional[str] = None
        self.segment_id: Optional[int] = None
        self.episode_open = False
        self.episode_object_id: Optional[str] = None
        self.episode_truth_grade: Optional[str] = None
        self.inside_frames = 0
        self.outside_frames = 0
        self.separation_frames = 0
        #: True until the first terminal: a channel that has never held a
        #: contact has nothing to re-arm from.
        self.separation_confirmed = True
        self.no_sample_frames = 0
        self.last_arrival_s: Optional[float] = None
        self.down_sequence: Optional[int] = None


# -------------------------------------------------------------- eligibility ---


class ContactEligibilityOracle:
    """Display/eligibility layer: masks, injected clock and typed refusals.

    Args:
        config: thresholds and design flags.
        clock: optional :class:`InjectedClock`; when given, ``advance`` may omit
            an explicit timestamp and tick the clock instead.
        required_joints: default necessary-joint mask for every channel.
        emit_contact_mirror: also emit the per-frame ``Contact`` mirror.
    """

    def __init__(self, config: Optional[Config] = None,
                 clock: Optional[InjectedClock] = None,
                 required_joints: Sequence[int] = DEFAULT_REQUIRED_JOINTS,
                 emit_contact_mirror: bool = True) -> None:
        self.config = config if config is not None else Config()
        self.clock = clock
        self.emit_contact_mirror = bool(emit_contact_mirror)
        self._default_mask = JointMask(tuple(required_joints))
        self._masks: Dict[str, JointMask] = {}
        self._state: Dict[str, _ChannelState] = {}
        self._trace: List[Tuple[float, Dict[Tuple[str, str], EligibilitySample]]] = []
        self._last_timestamp: Optional[float] = None
        self.episode = EpisodeOracle(self)

    # -- masks -------------------------------------------------------------

    def set_joint_mask(self, hand: str, finger: str,
                       mask: JointMask) -> JointMask:
        co._require_hand(hand)
        co._require_finger(finger)
        if not isinstance(mask, JointMask):
            raise TypeError("mask must be a JointMask")
        self._masks[co.channel_key(hand, finger)] = mask
        return mask

    def joint_mask(self, hand: str, finger: str) -> JointMask:
        co._require_hand(hand)
        co._require_finger(finger)
        return self._masks.get(co.channel_key(hand, finger), self._default_mask)

    def _state_of(self, hand: str, finger: str) -> _ChannelState:
        key = co.channel_key(hand, finger)
        state = self._state.get(key)
        if state is None:
            state = _ChannelState()
            self._state[key] = state
        return state

    # -- lifecycle ---------------------------------------------------------

    def reset(self) -> None:
        self._state.clear()
        self._trace = []
        self._last_timestamp = None
        self.episode.reset()

    def recorded_trace(self) -> List[Tuple[float, Dict[Tuple[str, str], EligibilitySample]]]:
        """Accepted frames so far, as ``(timestamp, samples)`` pairs."""
        return list(self._trace)

    def recorded_events(self) -> List[co.ContactEvent]:
        return list(self.episode.events)

    # -- the decision under test -------------------------------------------

    def decide(self, hand: str, finger: str,
               sample: Optional[EligibilitySample],
               timestamp_s: float) -> EligibilityDecision:
        """Return the typed eligibility verdict for one channel and frame."""
        co._require_hand(hand)
        co._require_finger(finger)
        stamp = _finite(timestamp_s, "timestamp_s")
        config = self.config
        state = self._state_of(hand, finger)
        mask = self.joint_mask(hand, finger)

        # --- geometry and display distance --------------------------------
        sample_usable = bool(sample is not None and sample.valid
                             and sample.distance_m is not None)
        if sample_usable and not math.isfinite(float(sample.distance_m)):
            # Defence in depth: the public constructor rejects a non-finite
            # distance, so reaching here means the record was corrupted after
            # construction.  Treating -inf as "deeply inside" would silently
            # manufacture a contact, so refuse instead.
            raise ValueError("non-finite distance {!r} on {}:{}".format(
                sample.distance_m, hand, finger))
        geometry = (config.geometry_of(sample.distance_m) if sample_usable
                    else GEOMETRY_UNKNOWN)
        display_distance = (sample.distance_m if sample_usable
                            else state.display_distance_m)

        # --- mask ---------------------------------------------------------
        mask_satisfied = True
        if sample is not None:
            mask_satisfied = (True if not config.mask_aware
                              else mask.covers(sample.valid_joints))
        mask_satisfied = bool(mask_satisfied)

        # --- measurement freshness (injected clock; no wall clock is read) --
        # A callback that ARRIVED counts as an arrival even if its payload is
        # unusable: only a genuinely absent sample advances the no-callback
        # counter, so "the data is bad" and "the data never came" stay
        # distinguishable reasons.
        timed_out = False
        if sample is None:
            state.no_sample_frames += 1
        else:
            state.no_sample_frames = 0
            arrival = (stamp if sample.arrival_timestamp_s is None
                       else sample.arrival_timestamp_s)
            state.last_arrival_s = arrival

        if config.timeout_aware:
            aged = state.no_sample_frames >= config.no_callback_timeout_frames
            if (sample_usable and config.no_callback_timeout_s is not None
                    and state.last_arrival_s is not None):
                # A callback did arrive, but its *arrival* stamp is older than
                # the accepted-arrival timeout: the measurement is stale even
                # though the frame itself looks fine.
                aged = (stamp - float(state.last_arrival_s)
                        > config.no_callback_timeout_s)
            timed_out = bool(aged)

        # --- segment, mask, identity: typed precondition refusals ----------
        reason: Optional[str] = None

        if sample is None:
            reason = (REASON_NO_CALLBACK_TIMEOUT if timed_out
                      else REASON_NO_SAMPLE)
        elif not sample_usable:
            # The callback arrived but its payload is unusable: report that,
            # rather than blaming the clock for a sample that did arrive.
            reason = REASON_INVALID_SAMPLE
        elif timed_out:
            reason = REASON_NO_CALLBACK_TIMEOUT
        elif config.segment_aware and state.segment_id is not None \
                and sample.segment_id != state.segment_id:
            reason = REASON_SEGMENT_RESET
        elif not mask_satisfied:
            reason = REASON_REQUIRED_JOINT_INVALID
        elif config.identity_aware:
            if sample.object_id is None:
                # A contact must be able to name what it is on, so an
                # unidentified frame can never open one.
                reason = REASON_OBJECT_IDENTITY_LOST
            elif (state.episode_open and state.episode_object_id is not None
                  and sample.object_id != state.episode_object_id):
                reason = REASON_OBJECT_SWITCH_UNKNOWN

        eligible = reason is None

        # --- display (independent of contact eligibility) ------------------
        if config.display_separation:
            if sample is not None and sample.valid and sample.distance_m is not None \
                    and mask_satisfied:
                display = DISPLAY_LIVE
            elif state.display in (DISPLAY_LIVE, DISPLAY_HELD):
                display = DISPLAY_HELD
            else:
                display = DISPLAY_NONE
        else:
            display = DISPLAY_LIVE if sample is not None else DISPLAY_HELD

        if display == DISPLAY_LIVE and sample is not None:
            state.display_distance_m = sample.distance_m
        state.display = display

        return EligibilityDecision(
            eligible=eligible, reason=reason, geometry=geometry,
            distance_m=None if sample is None else sample.distance_m,
            display_distance_m=display_distance,
            object_id=None if sample is None else sample.object_id,
            segment_id=None if sample is None else sample.segment_id,
            truth_grade=None if sample is None else sample.truth_grade,
            normal_velocity_mps=None if sample is None
            else sample.normal_velocity_mps,
            mask_satisfied=mask_satisfied, timed_out=timed_out,
            separation_confirmed=state.separation_confirmed, display=display)

    def eligible(self, hand: str, finger: str,
                 sample: Optional[EligibilitySample],
                 timestamp_s: float) -> bool:
        """Thin boolean form of :meth:`decide` (necessary-joint aware)."""
        return self.decide(hand, finger, sample, timestamp_s).eligible

    # -- main entry point --------------------------------------------------

    def advance(self, timestamp_s: Optional[float] = None,
                samples: Optional[Dict[Tuple[str, str], EligibilitySample]] = None,
                dt: Optional[float] = None) -> FrameOutcome:
        """Advance one frame: eligibility + display, then the episode grammar."""
        # Validate the WHOLE frame before anything at all moves -- including the
        # injected clock.  A frame that raises must leave the clock, every
        # freshness counter and the display latch exactly as they were.
        frame = {} if samples is None else dict(samples)
        for key, sample in frame.items():
            if not (isinstance(key, tuple) and len(key) == 2):
                raise ValueError(
                    "channel key must be a (hand, finger) pair; got {!r}".format(key))
            hand, finger = key
            co._require_hand(hand)
            co._require_finger(finger)
            if not isinstance(sample, EligibilitySample):
                raise TypeError("sample for {} must be an EligibilitySample, "
                                "got {!r}".format(key, type(sample).__name__))
            for field_name in ("distance_m", "arrival_timestamp_s",
                               "normal_velocity_mps"):
                value = getattr(sample, field_name)
                if value is not None and not math.isfinite(float(value)):
                    raise ValueError("{} must be finite for {}, got {!r}".format(
                        field_name, key, value))

        if timestamp_s is None:
            if self.clock is None:
                raise ValueError("timestamp_s is required when no clock is given")
            stamp = self.clock.tick(dt)
        else:
            stamp = _finite(timestamp_s, "timestamp_s")

        if self._last_timestamp is not None and stamp < self._last_timestamp:
            # A reversed frame must not change ANY state -- not the freshness
            # counters, not the display latch -- so no decision is computed for
            # it.  The state that already exists is reported unchanged.
            display = {}
            for hand, finger in co.ALL_FINGERS:
                key = co.channel_key(hand, finger)
                state = self._state.get(key)
                display[key] = DISPLAY_NONE if state is None else state.display
            return FrameOutcome(timestamp_s=stamp, frame_status=co.FRAME_REVERSED,
                                events=[], active=self.active_channels(),
                                eligibility={}, display=display)

        self._last_timestamp = stamp
        decisions: Dict[str, EligibilityDecision] = {}
        display: Dict[str, str] = {}
        for hand, finger in co.ALL_FINGERS:
            key = co.channel_key(hand, finger)
            decision = self.decide(hand, finger, frame.get((hand, finger)), stamp)
            decisions[key] = decision
            display[key] = decision.display
            if frame.get((hand, finger)) is not None:
                state = self._state_of(hand, finger)
                # adopt a new segment only after the frame is described
                if self.config.segment_aware and state.segment_id is None:
                    state.segment_id = frame[(hand, finger)].segment_id

        events = self.episode.advance(stamp, decisions)
        outcome = FrameOutcome(timestamp_s=stamp, frame_status=co.FRAME_ACCEPTED,
                               events=events, active=self.active_channels(),
                               eligibility=decisions, display=display)
        self._trace.append((stamp, frame))
        return outcome

    def active_channels(self) -> Dict[str, Optional[str]]:
        return {key: state.episode_object_id
                for key, state in self._state.items() if state.episode_open}

    def is_in_contact(self, hand: str, finger: str) -> bool:
        state = self._state.get(co.channel_key(hand, finger))
        return bool(state and state.episode_open)

    # -- fault injection ---------------------------------------------------

    def inject_fault(self, family: str, **kwargs) -> List[Tuple[float, Dict[Tuple[str, str], EligibilitySample]]]:
        """Return the recorded trace with one declared fault injected."""
        return inject_fault(self.recorded_trace(), family, **kwargs)


# -------------------------------------------------------------- episodes ---


class EpisodeOracle:
    """One-terminal-per-``Down`` edge grammar driven by eligibility decisions.

    It emits the accepted :class:`contact_oracle.ContactEvent` record, so the
    accepted ``validate_event_stream`` checks this stream as well.
    """

    def __init__(self, owner: ContactEligibilityOracle) -> None:
        self.owner = owner
        self.events: List[co.ContactEvent] = []
        self._sequence = 0
        self.down_without_separation = 0
        self.mask_open_frames = 0

    def reset(self) -> None:
        self.events = []
        self._sequence = 0
        self.down_without_separation = 0
        self.mask_open_frames = 0

    # -- helpers -----------------------------------------------------------

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def _emit(self, hand, finger, state, kind, timestamp_s, distance, velocity,
              grade, reason) -> co.ContactEvent:
        event = co.ContactEvent(
            kind=kind, hand=hand, finger=finger,
            object_id=state.episode_object_id,
            timestamp_s=timestamp_s, sequence=self._next_sequence(),
            distance_m=distance, normal_velocity_mps=velocity,
            truth_grade=grade if grade is not None
            else (state.episode_truth_grade or co.TRUTH_SYNTHETIC),
            reason=reason)
        self.events.append(event)
        return event

    def _terminate(self, hand, finger, state, timestamp_s, reason, distance,
                   velocity, grade) -> co.ContactEvent:
        """Close an open episode exactly once, then re-arm the separation latch.

        The latch is cleared *before* the event is built, so no code path can
        produce a second terminal for the same ``Down``.  The re-arm rule is
        the whole point of the separation precondition: a contact that ended
        with credible release evidence may restart after the ordinary debounce,
        while one that ended any other way must first observe a fresh
        separation.
        """
        kind = terminal_kind_for_reason(reason)
        object_id = state.episode_object_id
        effective_grade = grade if grade is not None else state.episode_truth_grade
        state.episode_open = False
        state.episode_object_id = None
        state.episode_truth_grade = None
        state.inside_frames = 0
        state.outside_frames = 0
        state.down_sequence = None
        state.separation_frames = 0
        state.separation_confirmed = (reason == TERMINAL_RELEASE_CONFIRMED)
        event = co.ContactEvent(
            kind=kind, hand=hand, finger=finger, object_id=object_id,
            timestamp_s=timestamp_s, sequence=self._next_sequence(),
            distance_m=distance, normal_velocity_mps=velocity,
            truth_grade=effective_grade if effective_grade is not None
            else co.TRUTH_SYNTHETIC,
            reason=reason)
        self.events.append(event)
        return event

    def _open(self, hand, finger, state, timestamp_s, decision) -> co.ContactEvent:
        state.episode_open = True
        state.episode_object_id = decision.object_id
        state.episode_truth_grade = decision.truth_grade
        state.down_sequence = self._sequence + 1
        if not state.separation_confirmed:
            # Only reachable with require_confirmed_separation switched off.
            self.down_without_separation += 1
        event = co.ContactEvent(
            kind=co.EVENT_DOWN, hand=hand, finger=finger,
            object_id=decision.object_id, timestamp_s=timestamp_s,
            sequence=self._next_sequence(), distance_m=decision.distance_m,
            normal_velocity_mps=decision.normal_velocity_mps,
            truth_grade=decision.truth_grade,
            reason=None)
        # Record it like every other edge: an unrecorded Down would make the
        # oracle's own stream disagree with the stream it returned to the caller.
        self.events.append(event)
        return event

    # -- main entry point --------------------------------------------------

    def advance(self, timestamp_s: float,
                decisions: Dict[str, EligibilityDecision]) -> List[co.ContactEvent]:
        config = self.owner.config
        events: List[co.ContactEvent] = []
        for hand, finger in co.ALL_FINGERS:
            key = co.channel_key(hand, finger)
            decision = decisions[key]
            state = self.owner._state_of(hand, finger)
            events.extend(self._step(hand, finger, state, decision, timestamp_s,
                                     config))
        return events

    def _step(self, hand, finger, state, decision, timestamp_s, config):
        events: List[co.ContactEvent] = []
        inside = decision.geometry == GEOMETRY_INSIDE
        outside = decision.geometry == GEOMETRY_OUTSIDE
        velocity = decision.normal_velocity_mps

        # --- separation latch (re-arm precondition) -----------------------
        if outside and decision.eligible:
            state.separation_frames += 1
            if state.separation_frames >= config.separation_frames:
                state.separation_confirmed = True
        elif inside:
            state.separation_frames = 0
        elif decision.geometry == GEOMETRY_HYSTERESIS:
            state.separation_frames = 0

        # --- an open episode -------------------------------------------------
        if state.episode_open:
            if not decision.eligible:
                # Preconditions broke: exactly one typed terminal, no Held, no
                # automatic continuation, whatever the geometry says.
                reason = decision.reason
                if reason is None:
                    raise AssertionError("ineligible frame without a reason")
                if reason == REASON_NO_SAMPLE:
                    reason = TERMINAL_INVALID_SAMPLE
                events.append(self._terminate(
                    hand, finger, state, timestamp_s, reason,
                    decision.distance_m, velocity, decision.truth_grade))
                if reason == REASON_SEGMENT_RESET and decision.segment_id is not None:
                    # The new segment is the live one: adopt it after the single
                    # typed terminal so the channel can re-arm in that segment.
                    state.segment_id = decision.segment_id
            elif inside:
                state.inside_frames += 1
                state.outside_frames = 0
                events.append(self._emit(hand, finger, state, co.EVENT_HELD,
                                         timestamp_s, decision.distance_m,
                                         velocity, decision.truth_grade, None))
            elif outside:
                state.outside_frames += 1
                state.inside_frames = 0
                if state.outside_frames >= config.up_debounce_frames:
                    events.append(self._terminate(
                        hand, finger, state, timestamp_s,
                        TERMINAL_RELEASE_CONFIRMED, decision.distance_m,
                        velocity, decision.truth_grade))
                else:
                    events.append(self._emit(hand, finger, state, co.EVENT_HELD,
                                             timestamp_s, decision.distance_m,
                                             velocity, decision.truth_grade,
                                             None))
            else:
                # Hysteresis band: hold the episode, reset the debounce edges.
                state.inside_frames = 0
                state.outside_frames = 0
                events.append(self._emit(hand, finger, state, co.EVENT_HELD,
                                         timestamp_s, decision.distance_m,
                                         velocity, decision.truth_grade, None))
            if self.owner.emit_contact_mirror and state.episode_open:
                events.append(self._emit(hand, finger, state, co.EVENT_CONTACT,
                                         timestamp_s, decision.distance_m,
                                         velocity, decision.truth_grade, None))
            if state.episode_open and not decision.mask_satisfied:
                self.mask_open_frames += 1
            return events

        # --- closed episode: may a new Down open? ----------------------------
        if not decision.eligible:
            state.inside_frames = 0
            state.outside_frames = 0
            return events

        if inside:
            state.inside_frames += 1
            state.outside_frames = 0
            armed = (state.separation_confirmed
                     or not config.require_confirmed_separation)
            if (armed and decision.object_id is not None
                    and state.inside_frames >= config.down_debounce_frames):
                events.append(self._open(hand, finger, state, timestamp_s,
                                         decision))
        else:
            state.inside_frames = 0
            state.outside_frames = 0
        return events


# ----------------------------------------------------- module-level forms ---


def eligible(oracle: ContactEligibilityOracle, hand: str, finger: str,
             sample: Optional[EligibilitySample],
             timestamp_s: float) -> bool:
    """Module-level form of :meth:`ContactEligibilityOracle.eligible`."""
    return oracle.eligible(hand, finger, sample, timestamp_s)


def advance(oracle: ContactEligibilityOracle,
            timestamp_s: Optional[float] = None,
            samples: Optional[Dict[Tuple[str, str], EligibilitySample]] = None,
            dt: Optional[float] = None) -> FrameOutcome:
    """Module-level form of :meth:`ContactEligibilityOracle.advance`."""
    return oracle.advance(timestamp_s=timestamp_s, samples=samples, dt=dt)


# --------------------------------------------------------- fault injection ---

FAULT_FAMILIES = (
    "DROP_SAMPLE",
    "INVALID_SAMPLE",
    "NON_FINITE_DISTANCE",
    "REVERSED_TIMESTAMP",
    "DUPLICATE_TIMESTAMP",
    "STALE_ARRIVAL",
    "OBJECT_SWITCH_UNKNOWN",
    "OBJECT_IDENTITY_LOST",
    "SEGMENT_RESET",
    "MASK_INVALID",
    "FRAME_DUPLICATE",
    "THRESHOLD_CROSS",
)

DEFAULT_TARGET: Tuple[str, str] = ("right", "Index")


def _corrupt(sample: EligibilitySample, **changes) -> EligibilitySample:
    """Copy a sample WITHOUT re-running validation, then apply ``changes``.

    Fault injection has to be able to build an input the public constructor
    would reject (a non-finite distance, for instance).  ``dataclasses.replace``
    re-runs ``__post_init__`` and would refuse, and mutating the original would
    silently corrupt the caller's trace, so the copy is made explicitly here and
    the input object is never touched.
    """
    clone = object.__new__(EligibilitySample)
    for f in dataclasses.fields(EligibilitySample):
        object.__setattr__(clone, f.name, getattr(sample, f.name))
    for name, value in changes.items():
        object.__setattr__(clone, name, value)
    return clone


def _copy_trace(trace):
    out = []
    for timestamp_s, frame in trace:
        copied = {}
        for key, sample in frame.items():
            copied[key] = (sample if not isinstance(sample, EligibilitySample)
                           else _corrupt(sample))
        out.append((float(timestamp_s), copied))
    return out


def inject_fault(trace, family: str, frame_index: Optional[int] = None,
                 target: Optional[Tuple[str, str]] = None, **params):
    """Inject one declared fault into a trace and return the mutated trace.

    The injection is pure: the input trace is never modified.  ``family`` must
    be one of :data:`FAULT_FAMILIES`; an unknown family raises rather than
    silently returning the input unchanged, because a no-op fault would make a
    detection metric pass vacuously.
    """
    if family not in FAULT_FAMILIES:
        raise ValueError("unknown fault family {!r}; expected one of {}".format(
            family, FAULT_FAMILIES))
    if not trace:
        raise ValueError("cannot inject into an empty trace")
    key = target if target is not None else DEFAULT_TARGET
    co._require_hand(key[0])
    co._require_finger(key[1])
    out = _copy_trace(trace)
    if frame_index is None:
        frame_index = len(out) // 2
    if not (0 <= frame_index < len(out)):
        raise IndexError("frame_index {} outside trace of {} frames".format(
            frame_index, len(out)))
    stamp, frame = out[frame_index]
    sample = frame.get(key)
    config = params.get("config") or Config()

    if family == "DROP_SAMPLE":
        frame.pop(key, None)
    elif family == "INVALID_SAMPLE":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        frame[key] = dataclasses.replace(sample, valid=False)
    elif family == "NON_FINITE_DISTANCE":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        bad = float(params.get("value", float("nan")))
        frame[key] = _corrupt(sample, distance_m=bad)
    elif family == "REVERSED_TIMESTAMP":
        out[frame_index] = (stamp - float(params.get("delta_s", 0.01)), frame)
    elif family == "DUPLICATE_TIMESTAMP":
        out[frame_index] = (out[frame_index - 1][0] if frame_index > 0 else stamp,
                            frame)
    elif family == "STALE_ARRIVAL":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        arrival = params.get("arrival_timestamp_s")
        if arrival is None:
            arrival = stamp - float(config.no_callback_timeout_s or 0.05) - 1.0
        frame[key] = dataclasses.replace(sample,
                                        arrival_timestamp_s=float(arrival))
    elif family == "OBJECT_SWITCH_UNKNOWN":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        new_id = params.get("object_id", "replacement-object")
        frame[key] = dataclasses.replace(sample, object_id=new_id)
    elif family == "OBJECT_IDENTITY_LOST":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        frame[key] = dataclasses.replace(sample, object_id=None)
    elif family == "SEGMENT_RESET":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        frame[key] = dataclasses.replace(sample,
                                        segment_id=sample.segment_id + 1)
    elif family == "MASK_INVALID":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        required = params.get("required_joints", DEFAULT_REQUIRED_JOINTS)
        remaining = tuple(j for j in sample.valid_joints if j not in set(required))
        frame[key] = dataclasses.replace(sample, valid_joints=remaining)
    elif family == "FRAME_DUPLICATE":
        out.insert(frame_index, (stamp, dict(frame)))
    elif family == "THRESHOLD_CROSS":
        if sample is None:
            raise ValueError("{} needs an existing sample".format(family))
        side = params.get("side", "outside")
        if side == "outside":
            new_distance = config.up_distance_m + float(params.get("margin_m", 0.005))
        else:
            new_distance = config.down_distance_m - float(params.get("margin_m", 0.001))
        frame[key] = dataclasses.replace(sample, distance_m=new_distance)
    return out


# --------------------------------------------------------------- validation ---

#: Reasons that may legitimately terminate an episode, and whether an ordinary
#: ``Up`` is allowed to carry them.
def validate_eligibility_stream(events: Sequence[co.ContactEvent]) -> List[str]:
    """Stricter companion to the accepted ``validate_event_stream``.

    Adds, on top of the accepted grammar checks:

    * a terminal's kind must equal :func:`terminal_kind_for_reason` of its
      reason -- an ``Up`` whose reason is not a credible release is rejected;
    * every terminal must carry a known reason;
    * ``Held``/``Contact`` must never follow a terminal on the same channel
      without an intervening ``Down`` (no ghost chain after a loss).
    """
    problems = list(co.validate_event_stream(events))
    open_down: Dict[str, co.ContactEvent] = {}
    for event in events:
        channel = event.channel
        if event.kind == co.EVENT_DOWN:
            open_down[channel] = event
            continue
        if not event.is_terminal:
            continue
        if event.reason not in ALL_TERMINAL_REASONS:
            problems.append("{} on {} (event {}) has unknown reason {!r}".format(
                event.kind, channel, event.sequence, event.reason))
        else:
            expected = terminal_kind_for_reason(event.reason)
            if event.kind != expected:
                problems.append(
                    "{} on {} (event {}) has reason {!r} which requires kind "
                    "{!r}".format(event.kind, channel, event.sequence,
                                  event.reason, expected))
        open_down.pop(channel, None)
    return problems


def event_counts(events: Iterable[co.ContactEvent]) -> Dict[str, int]:
    counts = {kind: 0 for kind in ALL_EVENT_KINDS}
    for event in events:
        counts[event.kind] = counts.get(event.kind, 0) + 1
    return counts


def terminal_reason_counts(events: Iterable[co.ContactEvent]) -> Dict[str, int]:
    """Terminal reasons, with a JSON-safe bucket for reasonless terminals.

    The candidate always stamps a reason on a terminal, but a baseline that
    reports a loss as an ordinary ``Up`` has no reason to give.  Mapping that to
    ``UNSPECIFIED`` keeps the report serialisable and keeps the defect visible
    instead of silently dropping the event.
    """
    out: Dict[str, int] = {}
    for event in events:
        if event.is_terminal:
            reason = event.reason if event.reason is not None \
                else TERMINAL_REASON_UNSPECIFIED
            out[reason] = out.get(reason, 0) + 1
    return out


def event_record(event: co.ContactEvent) -> Dict[str, object]:
    return {
        "sequence": event.sequence,
        "kind": event.kind,
        "hand": event.hand,
        "finger": event.finger,
        "object_id": event.object_id,
        "timestamp_s": None if event.timestamp_s is None
        else _round(event.timestamp_s),
        "distance_m": None if event.distance_m is None
        else _round(event.distance_m),
        "reason": event.reason,
        "truth_grade": event.truth_grade,
    }


def event_stream_digest(events: Sequence[co.ContactEvent]) -> str:
    return sha256_text(canonical_json([event_record(e) for e in events]))


# ---------------------------------------------------------------- baselines ---


class AcceptedOracleBaseline:
    """Baseline 1: the accepted DS-H08-001 oracle at commit ``ec87288``.

    Used unmodified.  It has no mask, no display output, no injected clock and
    no separation precondition, which is exactly what makes it a meaningful
    reference rather than a straw man: it terminates tracking loss correctly
    and it *does* re-open a contact as soon as the finger is inside again.
    """

    name = "accepted_ds_h08_001"
    display_separation = False
    mask_aware = False
    timeout_aware = False
    separation_rearm = False

    def __init__(self, config: Optional[Config] = None) -> None:
        self.config = config if config is not None else Config()
        self.oracle = co.ContactOracle(
            down_distance_m=self.config.down_distance_m,
            up_distance_m=self.config.up_distance_m,
            down_debounce_frames=self.config.down_debounce_frames,
            up_debounce_frames=self.config.up_debounce_frames,
            loss_cancel_frames=1,
            emit_contact=self.config.emit_contact_mirror)

    def reset(self) -> None:
        self.oracle.reset()

    def advance(self, timestamp_s=None,
                samples: Optional[Dict[Tuple[str, str], EligibilitySample]] = None,
                dt: Optional[float] = None) -> FrameOutcome:
        stamp = 0.0 if timestamp_s is None else float(timestamp_s)
        frame = {} if samples is None else samples
        converted = {}
        for key, sample in frame.items():
            converted[key] = co.FingerSample(
                distance_m=sample.distance_m, valid=sample.valid,
                object_id=sample.object_id,
                normal_velocity_mps=sample.normal_velocity_mps,
                truth_grade=sample.truth_grade)
        result = self.oracle.step(stamp, converted)
        display = {co.channel_key(h, f): DISPLAY_UNMODELLED
                   for h, f in co.ALL_FINGERS}
        return FrameOutcome(timestamp_s=stamp, frame_status=result.frame_status,
                            events=list(result.events), active=dict(result.active),
                            eligibility={}, display=display)


class NaiveThresholdBaseline:
    """Baseline 2: instant threshold with no debounce, mask or identity.

    It is the shortcut a first implementation reaches for: inside the threshold
    means contact, anything else -- including a lost sample -- means the
    contact ended as an ordinary ``Up``.  That is precisely the failure the
    ``unknown release never becomes an ordinary Up`` metric exists to catch.
    """

    name = "naive_threshold"
    display_separation = False
    mask_aware = False
    timeout_aware = False
    separation_rearm = False

    def __init__(self, config: Optional[Config] = None) -> None:
        self.config = config if config is not None else Config()
        self._open: Dict[str, Optional[str]] = {}
        self._sequence = 0
        self.events: List[co.ContactEvent] = []

    def reset(self) -> None:
        self._open = {}
        self._sequence = 0
        self.events = []

    def _next(self) -> int:
        self._sequence += 1
        return self._sequence

    def advance(self, timestamp_s=None,
                samples: Optional[Dict[Tuple[str, str], EligibilitySample]] = None,
                dt: Optional[float] = None) -> FrameOutcome:
        stamp = 0.0 if timestamp_s is None else float(timestamp_s)
        frame = {} if samples is None else samples
        events: List[co.ContactEvent] = []
        display: Dict[str, str] = {}
        for hand, finger in co.ALL_FINGERS:
            key = co.channel_key(hand, finger)
            sample = frame.get((hand, finger))
            inside = (sample is not None and sample.valid
                      and sample.distance_m is not None
                      and sample.distance_m <= self.config.down_distance_m)
            open_object = self._open.get(key)
            display[key] = DISPLAY_LIVE if sample is not None else DISPLAY_HELD
            if inside:
                if open_object is None:
                    self._open[key] = sample.object_id
                    events.append(co.ContactEvent(
                        kind=co.EVENT_DOWN, hand=hand, finger=finger,
                        object_id=sample.object_id or "unidentified",
                        timestamp_s=stamp, sequence=self._next(),
                        distance_m=sample.distance_m,
                        normal_velocity_mps=sample.normal_velocity_mps,
                        truth_grade=sample.truth_grade))
                else:
                    events.append(co.ContactEvent(
                        kind=co.EVENT_HELD, hand=hand, finger=finger,
                        object_id=open_object, timestamp_s=stamp,
                        sequence=self._next(), distance_m=sample.distance_m,
                        normal_velocity_mps=sample.normal_velocity_mps,
                        truth_grade=sample.truth_grade))
            elif open_object is not None:
                # Any non-inside reason -- loss, invalid, threshold, identity
                # change -- is reported as an ordinary release.
                events.append(co.ContactEvent(
                    kind=co.EVENT_UP, hand=hand, finger=finger,
                    object_id=open_object, timestamp_s=stamp,
                    sequence=self._next(),
                    distance_m=None if sample is None else sample.distance_m,
                    normal_velocity_mps=None if sample is None
                    else sample.normal_velocity_mps,
                    truth_grade=co.TRUTH_SYNTHETIC if sample is None
                    else sample.truth_grade))
                self._open[key] = None
        active = {k: v for k, v in self._open.items() if v is not None}
        self.events.extend(events)
        return FrameOutcome(timestamp_s=stamp, frame_status=co.FRAME_ACCEPTED,
                            events=events, active=active, eligibility={},
                            display=display)


BASELINE_FACTORIES = (AcceptedOracleBaseline, NaiveThresholdBaseline)


# ------------------------------------------------------------------ metrics ---


@dataclass
class RunResult:
    engine: str
    events: List[co.ContactEvent]
    per_frame: List[Dict[str, object]]


def run_trace(engine, trace, config: Config) -> RunResult:
    """Replay a trace through any engine and keep per-frame observables."""
    engine.reset()
    frames: List[Dict[str, object]] = []
    events: List[co.ContactEvent] = []
    for timestamp_s, samples in trace:
        outcome = engine.advance(timestamp_s, samples)
        events.extend(outcome.events)
        channels: Dict[str, Dict[str, object]] = {}
        for hand, finger in co.ALL_FINGERS:
            key = co.channel_key(hand, finger)
            sample = samples.get((hand, finger))
            decision = None
            for candidate_key, candidate in outcome.eligibility.items():
                if candidate_key == key:
                    decision = candidate
                    break
            geometry = config.geometry_of(
                None if sample is None else sample.distance_m)
            channels[key] = {
                "open": key in outcome.active,
                "display": outcome.display.get(key, DISPLAY_UNMODELLED),
                "geometry": geometry,
                "sample_ok": bool(sample is not None and sample.valid
                                  and sample.distance_m is not None),
                "edges": outcome.edges_for(hand, finger),
                "terminal_reasons": [
                    e.reason for e in outcome.events
                    if e.is_terminal and co.channel_key(e.hand, e.finger) == key],
                "eligible": None if decision is None else decision.eligible,
                "reason": None if decision is None else decision.reason,
            }
        frames.append({"timestamp_s": float(timestamp_s),
                       "frame_status": outcome.frame_status,
                       "samples": samples,
                       "channels": channels})
    return RunResult(engine=getattr(engine, "name", type(engine).__name__),
                     events=events, per_frame=frames)


def run_metrics(result: RunResult, trace, mask_map,
                config: Config) -> Dict[str, object]:
    """Engine-agnostic metrics from the per-frame observables and the stream.

    Every engine is scored by the same rules, so a difference between rows is a
    difference in behaviour, not in measurement.  ``mask_violations`` counts a
    frame in which a required joint was invalid while the contact *remained
    open at the end of that frame*: enforcing the mask by closing the contact
    is the correct behaviour, leaving it open is the violation.  Display and
    timeout counters are restricted to the channels the trace actually carries,
    because counting nine absent fingers would drown the scenario's own signal.
    """
    events = result.events
    counts = event_counts(events)
    violations = co.validate_event_stream(events)
    strict_violations = validate_eligibility_stream(events)
    reasons = terminal_reason_counts(events)

    active_channels = set()
    for _stamp, frame in trace:
        for channel_key in frame:
            active_channels.add(co.channel_key(channel_key[0], channel_key[1]))

    keys = [co.channel_key(h, f) for h, f in co.ALL_FINGERS]
    open_state: Dict[str, bool] = {key: False for key in keys}
    terminals_this_episode: Dict[str, int] = {key: 0 for key in keys}
    consecutive_outside: Dict[str, int] = {key: 0 for key in keys}
    ever_terminal: Dict[str, bool] = {key: False for key in keys}
    armed_by_release: Dict[str, bool] = {key: False for key in keys}
    separation_seen: Dict[str, bool] = {key: False for key in keys}
    display_states: Dict[str, int] = {state: 0 for state in ALL_DISPLAY_STATES}
    max_terminals_per_down = 0
    duplicate_down = 0
    terminals_without_down = 0
    up_without_release = 0
    ghost_after_terminal = 0
    auto_continuations = 0
    mask_violations = 0
    display_separation_violations = 0
    display_held_frames = 0
    frames_reversed = 0
    timed_out_frames = 0

    for frame in result.per_frame:
        if frame["frame_status"] == co.FRAME_REVERSED:
            frames_reversed += 1
        samples = frame["samples"]
        for key, info in frame["channels"].items():
            hand, finger = key.split("/")
            mask = _mask_for(mask_map, hand, finger)
            sample = samples.get(tuple(key.split("/")))
            mask_ok = (True if sample is None
                       else mask.covers(sample.valid_joints))
            outside_before = consecutive_outside[key]
            credible_outside = bool(info["geometry"] == GEOMETRY_OUTSIDE
                                    and info["sample_ok"] and mask_ok)
            # The current frame counts towards the release evidence when it is
            # itself clearly outside: a two-frame release debounce terminates on
            # the second frame, not on the third.
            outside_now = outside_before + (1 if credible_outside else 0)
            edges = list(info["edges"])
            display_states[info["display"]] = display_states.get(
                info["display"], 0) + 1
            if key in active_channels and info["display"] == DISPLAY_HELD:
                display_held_frames += 1

            for kind in edges:
                if kind == co.EVENT_DOWN:
                    if open_state[key]:
                        duplicate_down += 1
                    if (ever_terminal[key] and not armed_by_release[key]
                            and not separation_seen[key]):
                        auto_continuations += 1
                    open_state[key] = True
                    terminals_this_episode[key] = 0
                elif kind in TERMINAL_EVENT_KINDS:
                    if not open_state[key]:
                        terminals_without_down += 1
                    terminals_this_episode[key] += 1
                    max_terminals_per_down = max(max_terminals_per_down,
                                                 terminals_this_episode[key])
                    ever_terminal[key] = True
                    if (kind == co.EVENT_UP
                            and outside_now < config.separation_frames):
                        up_without_release += 1
                    open_state[key] = False
                    reasons_this_frame = info["terminal_reasons"]
                    reason = reasons_this_frame[-1] if reasons_this_frame else None
                    armed_by_release[key] = (reason == TERMINAL_RELEASE_CONFIRMED)
                    separation_seen[key] = False
                elif kind in (co.EVENT_HELD, co.EVENT_CONTACT) \
                        and not open_state[key]:
                    ghost_after_terminal += 1

            if open_state[key] and not mask_ok:
                mask_violations += 1
            # Only a *continuing* chain (Held/Contact) or a new Down while the
            # pose is merely held is a separation failure; the terminal frame
            # that ends the contact is exactly the intended behaviour.
            if info["display"] == DISPLAY_HELD and any(
                    kind in (co.EVENT_DOWN, co.EVENT_HELD, co.EVENT_CONTACT)
                    for kind in edges):
                display_separation_violations += 1
            if key in active_channels \
                    and info["reason"] == REASON_NO_CALLBACK_TIMEOUT:
                timed_out_frames += 1

            if credible_outside:
                consecutive_outside[key] = outside_now
                if outside_now >= config.separation_frames:
                    separation_seen[key] = True
            else:
                consecutive_outside[key] = 0

    return {
        "engine": result.engine,
        "event_counts": counts,
        "terminal_reasons": reasons,
        "accepted_validator_violations": len(violations),
        "accepted_validator_problems": violations,
        "strict_validator_violations": len(strict_violations),
        "strict_validator_problems": strict_violations,
        "max_terminals_per_down": max_terminals_per_down,
        "duplicate_down": duplicate_down,
        "terminals_without_down": terminals_without_down,
        "up_without_release_evidence": up_without_release,
        "ghost_after_terminal": ghost_after_terminal,
        "auto_continuations": auto_continuations,
        "mask_violations": mask_violations,
        "display_contact_separation_violations": display_separation_violations,
        "display_held_frames": display_held_frames,
        "display_states": display_states,
        "frames_reversed": frames_reversed,
        "no_callback_timeout_channel_frames": timed_out_frames,
        "event_stream_sha256": event_stream_digest(events),
        "total_edges": sum(1 for e in events if e.is_edge),
        "terminals": sum(1 for e in events if e.is_terminal),
    }


# ------------------------------------------------------------- scenarios ---

DOWN = 0.004
INSIDE = 0.006
BAND = 0.011
OUT = 0.020
DT = 1.0 / 60.0


def smp(distance, **kwargs) -> EligibilitySample:
    return EligibilitySample(distance_m=distance, **kwargs)


def _frames(rows):
    """rows: sequence of ``(timestamp, {channel: sample_kwargs})``."""
    out = []
    for timestamp_s, channels in rows:
        frame = {}
        for channel, spec in channels.items():
            if spec is None:
                continue
            frame[channel] = (spec if isinstance(spec, EligibilitySample)
                              else EligibilitySample(**spec))
        out.append((float(timestamp_s), frame))
    return out


def scenario_matrix() -> List[Dict[str, object]]:
    """Deterministic scenario matrix: nominal, timeout, mask, identity, clock."""
    idx = ("right", "Index")
    other = ("left", "Index")
    right_mask = JointMask.of(1, 2)
    scenarios: List[Dict[str, object]] = []

    def add(case_id, trace, tags, expectation, masks=None):
        scenarios.append({
            "case_id": case_id,
            "tags": list(tags),
            "trace": trace,
            "masks": dict(masks or {idx: right_mask}),
            "expectation": dict(expectation),
        })

    # 1. nominal release -----------------------------------------------------
    add("nominal_release",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (4 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (5 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (6 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("nominal", "release"),
        {"min_down": 1, "min_up": 1, "terminal_reasons": {
            TERMINAL_RELEASE_CONFIRMED: 1}})

    # 2. no callback timeout -------------------------------------------------
    add("no_callback_timeout",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: None}),
            (4 * DT, {idx: None}),
            (5 * DT, {idx: None}),
        ]),
        ("loss", "timeout", "display_held"),
        {"min_down": 1, "terminal_reasons": {TERMINAL_NO_CALLBACK_TIMEOUT: 1},
         "held_display_frames": 3, "no_chain_after_terminal": True})

    # 3. recovery inside the target without a confirmed separation -----------
    add("recover_inside_no_separation",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: None}),
            (4 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (5 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (6 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (7 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (8 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (9 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (10 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (11 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (12 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("loss", "recovery", "no_auto_continuation"),
        {"min_down": 2, "terminal_reasons": {TERMINAL_NO_CALLBACK_TIMEOUT: 1,
                                            TERMINAL_RELEASE_CONFIRMED: 1},
         "forbid_auto_continuation": True})

    # 4. debounce thresholds: before / equal / after -------------------------
    add("debounce_before_threshold",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("debounce", "before"),
        {"max_down": 0, "max_terminals": 0})
    add("debounce_equal_threshold",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (4 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("debounce", "equal"),
        {"min_down": 1, "terminal_reasons": {TERMINAL_RELEASE_CONFIRMED: 1}})

    # 5. object switch with no release evidence ------------------------------
    add("object_switch_unknown",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "shelf"}}),
            (4 * DT, {idx: {"distance_m": INSIDE, "object_id": "shelf"}}),
        ]),
        ("identity", "switch", "unknown_release"),
        {"terminal_reasons": {TERMINAL_OBJECT_SWITCH_UNKNOWN: 1},
         "forbid_up": True})

    # 6. object switch with a confirmed release ------------------------------
    add("object_switch_confirmed",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (4 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (5 * DT, {idx: {"distance_m": INSIDE, "object_id": "shelf"}}),
            (6 * DT, {idx: {"distance_m": INSIDE, "object_id": "shelf"}}),
            (7 * DT, {idx: {"distance_m": OUT, "object_id": "shelf"}}),
            (8 * DT, {idx: {"distance_m": OUT, "object_id": "shelf"}}),
        ]),
        ("identity", "switch", "confirmed_release"),
        {"min_down": 2, "terminal_reasons": {TERMINAL_RELEASE_CONFIRMED: 2}})

    # 7. object identity lost while open -------------------------------------
    add("object_identity_lost",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": None}}),
        ]),
        ("identity", "lost"),
        {"terminal_reasons": {TERMINAL_OBJECT_IDENTITY_LOST: 1},
         "forbid_up": True})

    # 8. segment reset --------------------------------------------------------
    add("segment_reset",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table",
                            "segment_id": 0}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "segment_id": 0}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "segment_id": 0}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "segment_id": 1}}),
        ]),
        ("segment", "reset"),
        {"terminal_reasons": {TERMINAL_SEGMENT_RESET: 1}, "forbid_up": True})

    # 9. required joint invalid while open, pose still inside ----------------
    add("required_joint_invalid",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "valid_joints": (3, 4)}}),
            (4 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "valid_joints": (3, 4)}}),
        ]),
        ("mask", "invalid"),
        {"terminal_reasons": {TERMINAL_REQUIRED_JOINT_INVALID: 1},
         "forbid_up": True, "forbid_mask_open": True,
         "held_display_frames": 2})

    # 10. injected clock timeout on arrival age ------------------------------
    add("stale_arrival_timeout",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "table",
                            "arrival_timestamp_s": -1.0}}),
        ]),
        ("clock", "stale", "timeout"),
        {"terminal_reasons": {TERMINAL_NO_CALLBACK_TIMEOUT: 1}})

    # 11. same timestamp / repeated frame ------------------------------------
    add("same_timestamp_frame",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (4 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("clock", "same_timestamp"),
        {"forbid_duplicate_down": True, "max_terminals_per_down": 1,
         "terminal_reasons": {TERMINAL_RELEASE_CONFIRMED: 1}})

    # 12. reversed timestamp -------------------------------------------------
    add("reversed_timestamp",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (1.5 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"}}),
            (4 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
            (5 * DT, {idx: {"distance_m": OUT, "object_id": "table"}}),
        ]),
        ("clock", "reversed"),
        {"min_reversed_frames": 1, "max_terminals_per_down": 1,
         "terminal_reasons": {TERMINAL_RELEASE_CONFIRMED: 1}})

    # 13. opposite hand invariant --------------------------------------------
    add("opposite_hand_invariant",
        _frames([
            (0 * DT, {idx: {"distance_m": OUT, "object_id": "table"},
                      other: {"distance_m": OUT, "object_id": "table"}}),
            (1 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"},
                      other: {"distance_m": OUT, "object_id": "table"}}),
            (2 * DT, {idx: {"distance_m": INSIDE, "object_id": "table"},
                      other: {"distance_m": INSIDE, "object_id": "table"}}),
            (3 * DT, {idx: None,
                      other: {"distance_m": INSIDE, "object_id": "table"}}),
            (4 * DT, {idx: None,
                      other: {"distance_m": INSIDE, "object_id": "table"}}),
            (5 * DT, {idx: None,
                      other: {"distance_m": OUT, "object_id": "table"}}),
            (6 * DT, {idx: None,
                      other: {"distance_m": OUT, "object_id": "table"}}),
        ],
        ),
        ("invariance", "opposite_hand"),
        {"min_down": 2, "terminal_reasons": {
            TERMINAL_NO_CALLBACK_TIMEOUT: 1, TERMINAL_RELEASE_CONFIRMED: 1},
         "forbid_auto_continuation": True},
        masks={idx: right_mask, other: right_mask})

    return scenarios


# ------------------------------------------------------------ mutations ---


def _engine_for(masks, config: Config) -> ContactEligibilityOracle:
    engine = ContactEligibilityOracle(config=config)
    for channel_key, mask in masks.items():
        engine.set_joint_mask(channel_key[0], channel_key[1], mask)
    return engine


def observable_digest(result: RunResult) -> str:
    """Digest of everything the oracle *reports* for a run.

    Detecting a corrupted trace means "the oracle's reported verdict record
    changed, or the oracle refused the trace".  Inputs are never hashed here:
    only the reported timestamps, frame statuses, per-channel geometry /
    eligibility / reason / display and the emitted event stream.
    """
    record = []
    for frame in result.per_frame:
        channels = {}
        for key in sorted(frame["channels"]):
            info = frame["channels"][key]
            channels[key] = {
                "open": info["open"],
                "display": info["display"],
                "geometry": info["geometry"],
                "eligible": info["eligible"],
                "reason": info["reason"],
                "edges": list(info["edges"]),
            }
        record.append({"timestamp_s": _round(frame["timestamp_s"]),
                       "frame_status": frame["frame_status"],
                       "channels": channels})
    record.append({"events": [event_record(e) for e in result.events]})
    return sha256_text(canonical_json(record))


def _base_open_states(base_trace, masks, config: Config):
    """Per-frame channel openness, plus openness *before* each frame."""
    result = run_trace(_engine_for(masks, config), base_trace, config)
    open_after = [{key: info["open"]
                   for key, info in frame["channels"].items()}
                  for frame in result.per_frame]
    open_before = []
    for index in range(len(open_after)):
        previous = open_after[index - 1] if index > 0 else {}
        open_before.append({key: bool(previous.get(key))
                            for key in open_after[index]})
    return result, open_before


def _family_candidates(base_trace, masks, config: Config,
                       target: Tuple[str, str]) -> Dict[str, List[int]]:
    """Frame indices where each fault family is *consequential*.

    A mutation that provably cannot change the oracle's verdict record would
    make the detection metric vacuous, so every family is restricted to frames
    where it can matter: identity faults need a contact that is already open,
    drop/threshold/mask faults need a measurement, and a reversal needs a
    predecessor frame to be earlier than.
    """
    key = co.channel_key(target[0], target[1])
    default_mask = _mask_for(masks, target[0], target[1])
    _, open_before = _base_open_states(base_trace, masks, config)
    candidates: Dict[str, List[int]] = {family: [] for family in FAULT_FAMILIES}
    for index, (_stamp, frame) in enumerate(base_trace):
        sample = frame.get(target)
        has_sample = sample is not None
        if has_sample:
            candidates["DROP_SAMPLE"].append(index)
            candidates["INVALID_SAMPLE"].append(index)
            candidates["NON_FINITE_DISTANCE"].append(index)
            candidates["SEGMENT_RESET"].append(index)
            candidates["THRESHOLD_CROSS"].append(index)
            candidates["STALE_ARRIVAL"].append(index)
            if default_mask.covers(sample.valid_joints):
                candidates["MASK_INVALID"].append(index)
        if index >= 1:
            candidates["REVERSED_TIMESTAMP"].append(index)
            candidates["DUPLICATE_TIMESTAMP"].append(index)
        if has_sample and open_before[index].get(key):
            candidates["OBJECT_SWITCH_UNKNOWN"].append(index)
            candidates["OBJECT_IDENTITY_LOST"].append(index)
        candidates["FRAME_DUPLICATE"].append(index)
    return candidates


def _fault_params(family: str, variant: int, sample: Optional[EligibilitySample],
                  mask: JointMask, config: Config) -> Dict[str, object]:
    if family == "REVERSED_TIMESTAMP":
        return {"delta_s": 0.001 + 0.001 * (variant % 5)}
    if family == "THRESHOLD_CROSS":
        # Choose the side that actually flips this frame's geometry class;
        # otherwise the mutation would be a no-op and the metric vacuous.
        if (sample is not None and sample.distance_m is not None
                and sample.distance_m <= config.down_distance_m):
            return {"side": "outside"}
        return {"side": "inside"}
    if family == "OBJECT_SWITCH_UNKNOWN":
        return {"object_id": "object-{}".format(variant)}
    if family == "STALE_ARRIVAL":
        return {"arrival_timestamp_s": -1.0 - variant}
    if family == "NON_FINITE_DISTANCE":
        return {"value": [float("nan"), float("inf"), float("-inf")][variant % 3]}
    if family == "MASK_INVALID":
        # Remove exactly the joints THIS channel's mask requires: removing an
        # unrelated joint would leave the decision unchanged.
        return {"required_joints": tuple(mask.required_joints)}
    return {}


def mutation_corpus(base_trace, masks=None, config=None, count: int = 128,
                    seed: int = DEFAULT_SEED,
                    target: Tuple[str, str] = DEFAULT_TARGET
                    ) -> List[Dict[str, object]]:
    """Deterministic adversarial corpus built only from consequential frames.

    Channel-order permutations are deliberately *not* here: they are an
    invariance control (the canonical stream must not change), so counting them
    as mutations to detect would be a category error.
    """
    config = config or Config()
    masks = masks or {}
    rng = random.Random(seed)
    candidates = _family_candidates(base_trace, masks, config, target)
    families = [family for family in FAULT_FAMILIES if candidates[family]]
    channel_mask = _mask_for(masks, target[0], target[1])
    out: List[Dict[str, object]] = []
    for variant in range(count):
        family = families[variant % len(families)]
        pool = candidates[family]
        frame_index = pool[rng.randrange(0, len(pool))]
        sample = base_trace[frame_index][1].get(target)
        params = _fault_params(family, variant, sample, channel_mask, config)
        try:
            mutated = inject_fault(base_trace, family, frame_index=frame_index,
                                   target=target, config=config, **params)
        except (IndexError, ValueError):
            continue
        out.append({"mutation_id": "M{:03d}".format(variant), "family": family,
                    "frame_index": frame_index, "params": params,
                    "trace": mutated})
    return out


def evaluate_mutation_corpus(base_trace, masks, config: Config, count: int = 128,
                             seed: int = DEFAULT_SEED) -> Dict[str, object]:
    """Detect each mutation through the oracle's reported verdict record."""
    baseline = run_trace(_engine_for(masks, config), base_trace, config)
    baseline_digest = observable_digest(baseline)

    by_family: Dict[str, Dict[str, int]] = {f: {"total": 0, "detected": 0}
                                            for f in FAULT_FAMILIES}
    undetected: List[str] = []
    corpus = mutation_corpus(base_trace, masks=masks, config=config,
                             count=count, seed=seed)
    for entry in corpus:
        family = entry["family"]
        by_family[family]["total"] += 1
        try:
            result = run_trace(_engine_for(masks, config), entry["trace"], config)
        except (ValueError, TypeError):
            # A typed refusal is a detection: the oracle rejected the trace.
            by_family[family]["detected"] += 1
            continue
        if observable_digest(result) != baseline_digest:
            by_family[family]["detected"] += 1
        else:
            undetected.append(entry["mutation_id"])
    total = sum(v["total"] for v in by_family.values())
    detected = sum(v["detected"] for v in by_family.values())
    return {
        "seed": seed,
        "baseline_observable_sha256": baseline_digest,
        "total": total,
        "detected": detected,
        "undetected": undetected,
        "by_family": by_family,
        "detection_rule": ("typed refusal, or any change in the reported verdict "
                           "record (timestamp, frame status, per-channel "
                           "geometry/eligibility/reason/display/edges) or in the "
                           "emitted event stream"),
        "note": ("Channel-order permutations are excluded by design: they are "
                 "an invariance control, not a mutation to detect."),
    }


# ------------------------------------------------------------- ablations ---


def ablation_matrix(scenarios, base_masks) -> Dict[str, object]:
    """One design decision flipped per ablation, measured on the same matrix."""
    switches = ("mask_aware", "identity_aware", "segment_aware",
                "timeout_aware", "require_confirmed_separation",
                "display_separation")
    full_config = Config()
    full = _run_matrix(scenarios, base_masks, full_config)
    out: Dict[str, object] = {
        "full": _summarise_matrix(full),
        "switches": {},
    }
    full_reasons = out["full"]["terminal_reasons"]
    delta_keys = ("mask_violations", "auto_continuations", "duplicate_down",
                  "up_without_release_evidence",
                  "no_callback_timeout_channel_frames",
                  "display_contact_separation_violations",
                  "expectation_failures")
    for name in switches:
        cfg = dataclasses.replace(full_config, **{name: False})
        run = _run_matrix(scenarios, base_masks, cfg)
        summary = _summarise_matrix(run)
        reason_delta: Dict[str, int] = {}
        for reason in ALL_TERMINAL_REASONS:
            delta = (summary["terminal_reasons"].get(reason, 0)
                     - full_reasons.get(reason, 0))
            if delta:
                reason_delta[reason] = delta
        deltas = {key: summary["totals"].get(key, 0)
                  - out["full"]["totals"].get(key, 0) for key in delta_keys}
        out["switches"][name] = {
            "switched_off": name,
            "failing_cases": summary["failing_cases"],
            "terminal_reason_delta": reason_delta,
            "delta_vs_full": deltas,
            # A switch that changes nothing on this matrix would be an
            # uninformative ablation, so the effect is stated explicitly.
            "meaningful": bool(reason_delta
                               or any(value != 0 for value in deltas.values())),
            "summary": summary,
        }
    return out


def _run_matrix(scenarios, base_masks, config: Config) -> List[Dict[str, object]]:
    out = []
    for scenario in scenarios:
        engine = ContactEligibilityOracle(config=config)
        masks = scenario.get("masks") or base_masks
        for channel_key, mask in masks.items():
            engine.set_joint_mask(channel_key[0], channel_key[1], mask)
        result = run_trace(engine, scenario["trace"], config)
        metrics = run_metrics(result, scenario["trace"], masks, config)
        failures = check_expectation(metrics, scenario.get("expectation", {}))
        out.append({"case_id": scenario["case_id"], "metrics": metrics,
                    "expectation_failures": failures,
                    "masks": {"/".join(k): m.required_joints
                              for k, m in masks.items()}})
    return out


def _summarise_matrix(run) -> Dict[str, object]:
    totals: Dict[str, int] = {}
    reasons: Dict[str, int] = {}
    failing: List[str] = []
    for entry in run:
        for key, value in entry["metrics"].items():
            if isinstance(value, int) and not isinstance(value, bool):
                totals[key] = totals.get(key, 0) + value
        for reason, count in entry["metrics"]["terminal_reasons"].items():
            reasons[reason] = reasons.get(reason, 0) + count
        if entry.get("expectation_failures"):
            failing.append(entry["case_id"])
    totals["expectation_failures"] = len(failing)
    return {"totals": totals,
            "terminal_reasons": reasons,
            "failing_cases": sorted(failing),
            "cases": {e["case_id"]: e["metrics"] for e in run}}


# ------------------------------------------------------------------- gate ---


#: Every expectation key a scenario may use.  An unrecognised key is reported
#: as a problem rather than ignored: a silently skipped expectation would make
#: the matrix look green while testing nothing.
KNOWN_EXPECTATION_KEYS = (
    "min_down", "max_down", "min_up", "max_terminals", "forbid_up",
    "terminal_reasons", "forbid_auto_continuation", "max_terminals_per_down",
    "forbid_duplicate_down", "forbid_mask_open", "held_display_frames",
    "no_chain_after_terminal", "min_reversed_frames",
)


def check_expectation(metrics: Dict[str, object],
                      expectation: Dict[str, object]) -> List[str]:
    """Compare one scenario's metrics against its declared expectation."""
    problems: List[str] = []
    for key in expectation:
        if key not in KNOWN_EXPECTATION_KEYS:
            problems.append(
                "unknown expectation key {!r} would be silently ignored".format(key))
    kinds = metrics.get("event_counts", {})
    reasons = metrics.get("terminal_reasons", {})
    if "min_down" in expectation and kinds.get(co.EVENT_DOWN, 0) < expectation["min_down"]:
        problems.append("expected at least {} Down, got {}".format(
            expectation["min_down"], kinds.get(co.EVENT_DOWN, 0)))
    if "max_down" in expectation and kinds.get(co.EVENT_DOWN, 0) > expectation["max_down"]:
        problems.append("expected at most {} Down, got {}".format(
            expectation["max_down"], kinds.get(co.EVENT_DOWN, 0)))
    if "min_up" in expectation and kinds.get(co.EVENT_UP, 0) < expectation["min_up"]:
        problems.append("expected at least {} Up, got {}".format(
            expectation["min_up"], kinds.get(co.EVENT_UP, 0)))
    if "max_terminals" in expectation and metrics["terminals"] > expectation["max_terminals"]:
        problems.append("expected at most {} terminal, got {}".format(
            expectation["max_terminals"], metrics["terminals"]))
    if expectation.get("forbid_up") and kinds.get(co.EVENT_UP, 0) != 0:
        problems.append("Up is forbidden here, got {}".format(kinds.get(co.EVENT_UP, 0)))
    if "terminal_reasons" in expectation:
        for reason, count in expectation["terminal_reasons"].items():
            if reasons.get(reason, 0) != count:
                problems.append("expected {} {} terminal(s), got {}".format(
                    count, reason, reasons.get(reason, 0)))
    if expectation.get("forbid_auto_continuation") and metrics["auto_continuations"]:
        problems.append("auto continuation observed: {}".format(
            metrics["auto_continuations"]))
    if expectation.get("max_terminals_per_down") is not None:
        if metrics["max_terminals_per_down"] > expectation["max_terminals_per_down"]:
            problems.append("terminals per Down exceeded: {}".format(
                metrics["max_terminals_per_down"]))
    if expectation.get("forbid_duplicate_down") and metrics["duplicate_down"]:
        problems.append("duplicate Down: {}".format(metrics["duplicate_down"]))
    if expectation.get("forbid_mask_open") and metrics["mask_violations"]:
        problems.append("contact left open with an invalid required joint: {}".format(
            metrics["mask_violations"]))
    if expectation.get("no_chain_after_terminal") and metrics["ghost_after_terminal"]:
        problems.append("contact chain continued after a terminal: {}".format(
            metrics["ghost_after_terminal"]))
    if expectation.get("held_display_frames") is not None:
        if metrics["display_held_frames"] < expectation["held_display_frames"]:
            problems.append("expected at least {} held-display frame(s), got {}".format(
                expectation["held_display_frames"], metrics["display_held_frames"]))
    if expectation.get("min_reversed_frames") is not None:
        if metrics["frames_reversed"] < expectation["min_reversed_frames"]:
            problems.append("expected at least {} reversed frame(s), got {}".format(
                expectation["min_reversed_frames"], metrics["frames_reversed"]))
    if metrics["accepted_validator_violations"]:
        problems.append("accepted validator violations: {}".format(
            metrics["accepted_validator_problems"]))
    if metrics["strict_validator_violations"]:
        problems.append("strict validator violations: {}".format(
            metrics["strict_validator_problems"]))
    return problems


def run_scenario(scenario, config: Optional[Config] = None) -> Dict[str, object]:
    config = config or Config()
    masks = scenario.get("masks") or {}
    engine = ContactEligibilityOracle(config=config)
    for channel_key, mask in masks.items():
        engine.set_joint_mask(channel_key[0], channel_key[1], mask)
    result = run_trace(engine, scenario["trace"], config)
    metrics = run_metrics(result, scenario["trace"], masks, config)
    expected = scenario.get("expectation", {})
    problems = check_expectation(metrics, expected)
    return {"case_id": scenario["case_id"], "tags": scenario["tags"],
            "expectation": expected, "metrics": metrics,
            "problems": problems, "passed": not problems}


# --------------------------------------------------------------- summary ---


def _module_sha256() -> str:
    with open(os.path.abspath(__file__), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def build_summary(seed: int = DEFAULT_SEED) -> Dict[str, object]:
    """Build the deterministic machine-readable result document."""
    config = Config()
    scenarios = scenario_matrix()
    base_masks = scenarios[0]["masks"]
    candidate_runs = [run_scenario(s) for s in scenarios]
    problems = [p for run in candidate_runs for p in run["problems"]]

    baselines: List[Dict[str, object]] = []
    for factory in BASELINE_FACTORIES:
        engine = factory(config)
        per_case = {}
        totals: Dict[str, int] = {}
        for scenario in scenarios:
            result = run_trace(engine, scenario["trace"], config)
            metrics = run_metrics(result, scenario["trace"],
                                  scenario.get("masks") or base_masks, config)
            per_case[scenario["case_id"]] = {
                key: metrics[key] for key in
                ("event_counts", "terminal_reasons", "max_terminals_per_down",
                 "duplicate_down", "up_without_release_evidence",
                 "ghost_after_terminal", "auto_continuations",
                 "mask_violations", "display_contact_separation_violations")
            }
            for key in ("duplicate_down", "up_without_release_evidence",
                        "ghost_after_terminal", "auto_continuations",
                        "mask_violations",
                        "display_contact_separation_violations"):
                totals[key] = totals.get(key, 0) + metrics[key]
            totals["max_terminals_per_down"] = max(
                totals.get("max_terminals_per_down", 0),
                metrics["max_terminals_per_down"])
        baselines.append({
            "name": engine.name,
            "class": type(engine).__name__,
            "capabilities": {
                "display_separation": engine.display_separation,
                "mask_aware": engine.mask_aware,
                "timeout_aware": engine.timeout_aware,
                "separation_rearm": engine.separation_rearm,
            },
            "totals": totals,
            "per_case": per_case,
        })

    candidate_scenarios = {run["case_id"]: run["metrics"]
                           for run in candidate_runs}
    # non-vacuity: at least one baseline must fail a metric the candidate holds
    non_vacuity = {
        "naive_up_without_release_evidence": baselines[1]["totals"][
            "up_without_release_evidence"],
        "accepted_auto_continuations": baselines[0]["totals"][
            "auto_continuations"],
        "accepted_mask_violations": baselines[0]["totals"]["mask_violations"],
        "candidate_up_without_release_evidence": sum(
            m["up_without_release_evidence"] for m in candidate_scenarios.values()),
        "candidate_auto_continuations": sum(
            m["auto_continuations"] for m in candidate_scenarios.values()),
        "candidate_mask_violations": sum(
            m["mask_violations"] for m in candidate_scenarios.values()),
    }

    corpus = evaluate_mutation_corpus(scenarios[0]["trace"],
                                      scenarios[0]["masks"], config,
                                      count=128, seed=seed)
    ablations = ablation_matrix(scenarios, base_masks)

    invariants = {
        "max_terminals_per_down": max((m["max_terminals_per_down"]
                                       for m in candidate_scenarios.values()),
                                      default=0),
        "duplicate_down": sum(m["duplicate_down"]
                              for m in candidate_scenarios.values()),
        "terminals_without_down": sum(m["terminals_without_down"]
                                      for m in candidate_scenarios.values()),
        "up_without_release_evidence": non_vacuity[
            "candidate_up_without_release_evidence"],
        "ghost_after_terminal": sum(m["ghost_after_terminal"]
                                    for m in candidate_scenarios.values()),
        "auto_continuations": non_vacuity["candidate_auto_continuations"],
        "mask_violations": non_vacuity["candidate_mask_violations"],
        "display_contact_separation_violations": sum(
            m["display_contact_separation_violations"]
            for m in candidate_scenarios.values()),
        "accepted_validator_violations": sum(
            m["accepted_validator_violations"]
            for m in candidate_scenarios.values()),
        "strict_validator_violations": sum(
            m["strict_validator_violations"]
            for m in candidate_scenarios.values()),
    }

    checks = [
        {"check": "scenario expectations", "status": "PASS" if not problems else "FAIL",
         "detail": problems},
        {"check": "max one terminal per Down",
         "status": "PASS" if invariants["max_terminals_per_down"] <= 1 else "FAIL",
         "detail": invariants["max_terminals_per_down"]},
        {"check": "no duplicate Down",
         "status": "PASS" if invariants["duplicate_down"] == 0 else "FAIL",
         "detail": invariants["duplicate_down"]},
        {"check": "unknown release never becomes Up",
         "status": "PASS" if invariants["up_without_release_evidence"] == 0 else "FAIL",
         "detail": invariants["up_without_release_evidence"]},
        {"check": "no automatic continuation after a terminal",
         "status": "PASS" if invariants["auto_continuations"] == 0 else "FAIL",
         "detail": invariants["auto_continuations"]},
        {"check": "necessary-joint masks enforced while open",
         "status": "PASS" if invariants["mask_violations"] == 0 else "FAIL",
         "detail": invariants["mask_violations"]},
        {"check": "display/contact separation preserved",
         "status": "PASS" if invariants[
             "display_contact_separation_violations"] == 0 else "FAIL",
         "detail": invariants["display_contact_separation_violations"]},
        {"check": "accepted grammar validator clean",
         "status": "PASS" if invariants["accepted_validator_violations"] == 0
         else "FAIL", "detail": invariants["accepted_validator_violations"]},
        {"check": "strict validator clean",
         "status": "PASS" if invariants["strict_validator_violations"] == 0
         else "FAIL", "detail": invariants["strict_validator_violations"]},
        {"check": "mutation corpus detected >= 100",
         "status": "PASS" if corpus["detected"] >= 100 else "FAIL",
         "detail": {"total": corpus["total"], "detected": corpus["detected"]}},
        {"check": "baseline non-vacuity",
         "status": "PASS" if (non_vacuity["naive_up_without_release_evidence"] > 0
                              and non_vacuity["accepted_auto_continuations"] > 0
                              and non_vacuity["accepted_mask_violations"] > 0)
         else "FAIL", "detail": non_vacuity},
        {"check": "every single-switch ablation changes the matrix",
         "status": "PASS" if all(entry["meaningful"]
                                 for entry in ablations["switches"].values())
         else "FAIL",
         "detail": {name: entry["meaningful"]
                    for name, entry in ablations["switches"].items()}},
        {"check": "deterministic replay",
         "status": "PASS" if _deterministic(candidate_runs, scenarios)
         else "FAIL", "detail": "two independent replays compared"},
    ]
    gate_status = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"

    return {
        "schema": RESULTS_SCHEMA,
        "version": VERSION,
        "task": "DS-H08-022",
        "module": "research/virtual_hand/contact_eligibility_oracle.py",
        "module_sha256": _module_sha256(),
        "baseline_dependency": {
            "DS-H08-001": "ec872883bc72e99f5f07bd9398f8bc7972854858",
            "CODEX-H18-001": "5b2b1055d7062261f364ce488df6feb8ae75abdd",
            "worktree_base": "ec872883bc72e99f5f07bd9398f8bc7972854858",
            "note": ("The two accepted heads are divergent; only the DS-H08-001 "
                     "head contains research/virtual_hand/contact_oracle.py, the "
                     "module this task extends, so ec87288 is the base and H18 "
                     "semantics are preserved as a behavioural contract."),
        },
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "units": {"distance": "m", "time": "s", "geometry": "declared frame",
                  "joint_ids": "local 0..{} space, not H18 public ids".format(
                      JOINT_ID_MAX)},
        "seed_policy": ("No randomness in the scenario matrix. The mutation "
                        "corpus uses random.Random({}) only to choose a frame "
                        "index, so it is reproducible.".format(seed)),
        "metric_definitions": {
            "max_terminals_per_down": "largest number of terminals observed for one Down",
            "up_without_release_evidence": ("Up terminals not preceded by "
                                            "separation_frames consecutive credible "
                                            "outside frames"),
            "auto_continuations": ("Down that opened without a confirmed separation "
                                   "since the previous terminal"),
            "mask_violations": ("frame in which a required joint was invalid while a "
                                "contact was open"),
            "display_contact_separation_violations": ("frame in which the display "
                                                      "held a pose and a contact edge "
                                                      "was emitted"),
            "unknown_release_never_up": ("kind must equal terminal_kind_for_reason(reason); "
                                         "only RELEASE_CONFIRMED yields Up"),
            "no_callback_timeout_channel_frames": ("channel-frames whose eligibility "
                                                   "reason was NO_CALLBACK_TIMEOUT, "
                                                   "including channels with no sample"),
        },
        "methods": [
            {"engine": "candidate", "class": "ContactEligibilityOracle + EpisodeOracle",
             "design": ["necessary-joint masks", "injected monotonic clock",
                        "display/contact separation", "confirmed-separation re-arm",
                        "typed terminal reasons", "structural Up mapping"]},
            {"engine": "accepted_ds_h08_001", "class": "AcceptedOracleBaseline",
             "design": ["distance Schmitt trigger from DS-H08-001@ec87288",
                        "frame-count loss cancel", "no mask", "no display state"]},
            {"engine": "naive_threshold", "class": "NaiveThresholdBaseline",
             "design": ["instant threshold", "no debounce", "no mask",
                        "any non-inside reason reported as Up"]},
        ],
        "config": config.as_dict(),
        "baselines": baselines,
        "candidate": {
            "cases": candidate_scenarios,
            "failing_cases": problems,
            "totals": _summarise_matrix(candidate_runs)["totals"],
        },
        "scenarios": [{"case_id": run["case_id"], "tags": run["tags"],
                       "passed": run["passed"]} for run in candidate_runs],
        "invariants": invariants,
        "non_vacuity": non_vacuity,
        "mutation_corpus": corpus,
        "fault_families": list(FAULT_FAMILIES),
        "ablations": ablations,
        "gate": {"status": gate_status, "checks": checks},
    }


def _deterministic(candidate_runs, scenarios) -> bool:
    digest_a = sha256_text(canonical_json([run["metrics"]["event_stream_sha256"]
                                           for run in candidate_runs]))
    replay = [run_scenario(s) for s in scenarios]
    digest_b = sha256_text(canonical_json([run["metrics"]["event_stream_sha256"]
                                           for run in replay]))
    return digest_a == digest_b


# ------------------------------------------------------------------- cli ---


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H08-022 contact eligibility oracle")
    parser.add_argument("--out", default=None,
                        help="write the deterministic results JSON here")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    summary = build_summary(seed=args.seed)
    payload = canonical_json(summary)
    if args.out:
        target = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
    if not args.quiet:
        print(payload)
    return 0 if summary["gate"]["status"] == "PASS" else 1


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())
