#!/usr/bin/env python3
"""Bimanual coordination oracle (H11) built on the accepted H08 contact oracle.

Why this module exists
----------------------
``contact_oracle.py`` (DS-H08-001, ACCEPTED) freezes the *single-hand* contact
grammar ``Down (Held*) (Up | Cancel)`` for ten independent channels. It says
nothing about what happens when two hands are present at the same time: which
hand owns a shared object, what a handover is allowed to look like, and what
must never be produced (two simultaneous owners, a merged "pointer" that
silently rewrites whose finger touched what).

This module adds exactly that layer and nothing else. It never re-derives
contact from distances and it never re-implements debounce, thresholds or the
cancel semantics; it *consumes* the accepted oracle's events::

    distance streams ──► ContactOracle (H08, accepted) ──► ContactEvent edges
                                                                  │
                                                                  ▼
                                       BimanualOracle (this module)
                                       order()     deterministic partial order
                                       arbitrate() per-object authority + handoff
                                       score()     coordination metrics

Frozen semantics
----------------
1. **Channel identity is never rewritten.** Every action keeps the
   ``(hand, finger)`` of the event it came from. A "merged pointer" that maps
   both hands onto one channel is a *baseline defect* this oracle measures, not
   a behaviour it performs: ``identity_swaps`` counts exactly that.
2. **Total, deterministic order without a clock.** Events are ordered by
   ``(timestamp_s, object_id, hand_rank, finger_rank, kind_rank, sequence)``.
   Nothing depends on dictionary insertion order, hashing or arrival order, so
   shuffling the input cannot change the output (tested).
3. **At most one authority per object.** An object has zero or one authority
   channel at any time. ``Down`` on a free object takes authority. ``Down`` on
   an object whose authority has not terminated is *refused* and counted as an
   ``authority_conflicts`` event -- it is not silently allowed to overwrite the
   owner (that is what the merged/independent baselines do).
4. **Handover requires a terminated episode.** Authority moves only after the
   previous authority emitted ``Up`` (credible release) or ``Cancel``
   (tracking loss / object switch / reset), and each handover is recorded once.
5. **Loss is never a release.** A ``Cancel`` with ``TRACKING_LOST`` ends
   authority but is never reported as an ordinary ``Up``. Treating it as one is
   an ablation this module can switch on so the difference is measurable.
6. **No ghost events.** After a channel's terminal, nothing is emitted for that
   channel until a new ``Down``.

Provenance and limits
---------------------
Inputs are synthetic distance streams. Truth grades come from the H08 oracle and
are carried through unchanged; nothing here promotes ``INFERRED`` or
``SYNTHETIC`` to ``MEASURED``. No force, pressure or stiffness is ever inferred.
This is an offline reference; it makes no claim about a real device, a patient
or a clinical outcome.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import contact_oracle as co  # accepted DS-H08-001 module, imported read-only

__all__ = [
    "SCHEMA",
    "VERSION",
    "DEFAULT_SEED",
    "HAND_RANK",
    "KIND_RANK",
    "Action",
    "AuthorityRecord",
    "ArbitrationResult",
    "Scenario",
    "BimanualOracle",
    "MergedStreamBaseline",
    "IndependentHandsBaseline",
    "build_corpus",
    "scan_invariants",
    "canonical_json",
]

SCHEMA = "bimanual-coordination-results/v1"
VERSION = "1.0.0"
DEFAULT_SEED = 20261201

#: Fixed hand order. "left" sorts before "right" so a same-timestamp tie between
#: the two hands resolves identically on every machine.
HAND_RANK: Dict[str, int] = {"left": 0, "right": 1}

#: Edge ordering inside one channel. ``Contact`` is a state mirror and is not an
#: edge, so it is deliberately absent.
KIND_RANK: Dict[str, int] = {
    co.EVENT_DOWN: 0,
    co.EVENT_HELD: 1,
    co.EVENT_UP: 2,
    co.EVENT_CANCEL: 3,
}

# Admission outcomes recorded on every action.
ADMITTED = "ADMITTED"
REJECTED = "REJECTED"

# Reasons. Only these strings are ever emitted.
R_OK = "OK"
R_NO_OBJECT = "NO_OBJECT"
R_AUTHORITY_BUSY = "AUTHORITY_BUSY"
R_NOT_AUTHORITY = "NOT_AUTHORITY"
R_DUPLICATE_DOWN = "DUPLICATE_DOWN"
R_ALREADY_CLOSED = "ALREADY_CLOSED"
R_GHOST_AFTER_TERMINAL = "GHOST_AFTER_TERMINAL"
R_CONFLICT_OVERWRITE = "CONFLICT_OVERWRITE"
R_UNKNOWN_RELEASE = "UNKNOWN_RELEASE_AS_UP"
R_MERGED_CHANNEL = "MERGED_CHANNEL"
R_INDEPENDENT_HANDS = "INDEPENDENT_HANDS"


# --------------------------------------------------------------------- tools ---

def _round(value: float) -> float:
    """Round to 12 decimals, mapping -0.0 to 0.0 so JSON is canonical."""
    if not math.isfinite(value):
        raise ValueError("cannot serialise a non-finite number: {!r}".format(value))
    out = round(float(value), 12)
    return 0.0 if out == 0.0 else out


def _normalise(value):
    """Recursively map -0.0 to 0.0 and reject anything non-serialisable."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return _round(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _normalise(item) for key, item in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    """Sorted-key, ASCII, LF-terminated JSON, floats rounded to 12 decimals."""
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


# -------------------------------------------------------------------- models ---

@dataclass(frozen=True)
class Action:
    """One arbitrated bimanual action derived from exactly one H08 event."""

    kind: str
    hand: str
    finger: str
    object_id: Optional[str]
    timestamp_s: float
    sequence: int
    admitted: bool
    authority: bool
    reason: str
    source_channel: str
    truth_grade: str

    @property
    def channel(self) -> str:
        return co.channel_key(self.hand, self.finger)

    @property
    def is_terminal(self) -> bool:
        return self.kind in co.TERMINAL_EVENT_KINDS

    def as_row(self) -> Tuple:
        """Canonical, hashable row used for digests and comparisons."""
        return (self.kind, self.hand, self.finger, self.object_id or "",
                _round(self.timestamp_s), self.sequence,
                bool(self.admitted), bool(self.authority), self.reason,
                self.source_channel, self.truth_grade)


@dataclass(frozen=True)
class AuthorityRecord:
    """One closed or open interval of single-channel authority over an object."""

    object_id: str
    channel: str
    hand: str
    finger: str
    since_s: float
    until_s: Optional[float]
    ended_by: Optional[str]

    def as_row(self) -> Tuple:
        return (self.object_id, self.channel, self.hand, self.finger,
                _round(self.since_s),
                None if self.until_s is None else _round(self.until_s),
                self.ended_by)


@dataclass
class ArbitrationResult:
    """Ordered actions plus the authority intervals and handover trace."""

    actions: List[Action] = field(default_factory=list)
    authorities: List[AuthorityRecord] = field(default_factory=list)
    handovers: List[Tuple[str, str, str, float]] = field(default_factory=list)
    objects: List[str] = field(default_factory=list)

    def digest(self) -> str:
        rows = [a.as_row() for a in self.actions]
        blob = canonical_json([[str(x) if not isinstance(x, (int, float, bool, type(None)))
                                else x for x in row] for row in rows])
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Scenario:
    """A named, seeded event stream produced by the accepted H08 oracle."""

    name: str
    events: Tuple[co.ContactEvent, ...]
    objects: Tuple[str, ...]
    note: str = ""

    def edges(self) -> List[co.ContactEvent]:
        return [e for e in self.events if e.is_edge]


# ------------------------------------------------------------------- scanner ---

def scan_invariants(actions: Sequence[Action]) -> Dict[str, int]:
    """Re-derive the grammar counters from the emitted actions themselves.

    This never trusts a counter the arbitration loop kept; it walks the ordered
    actions and applies the H08 grammar per channel. The tests additionally
    cross-check the result against the accepted oracle's own
    :func:`contact_oracle.validate_event_stream`.
    """
    counters = {
        "duplicate_down": 0,
        "terminal_without_down": 0,
        "duplicate_terminals": 0,
        "held_without_down": 0,
        "ghost_events_after_terminal": 0,
        "terminal_without_object": 0,
    }
    open_channel: Dict[str, bool] = {}
    terminated: Dict[str, bool] = {}

    for action in actions:
        channel = action.channel
        is_open = open_channel.get(channel, False)
        is_closed = terminated.get(channel, False)

        if action.kind == co.EVENT_DOWN:
            if is_open:
                counters["duplicate_down"] += 1
                continue
            open_channel[channel] = True
            terminated[channel] = False
            if action.object_id is None:
                counters["terminal_without_object"] += 1
            continue

        if action.kind == co.EVENT_HELD:
            if is_closed:
                counters["ghost_events_after_terminal"] += 1
            elif not is_open:
                counters["held_without_down"] += 1
            continue

        # terminal: Up | Cancel
        if not is_open and not is_closed:
            counters["terminal_without_down"] += 1
        elif is_closed:
            counters["duplicate_terminals"] += 1
        else:
            open_channel[channel] = False
            terminated[channel] = True
        if action.object_id is None:
            counters["terminal_without_object"] += 1

    return counters


# -------------------------------------------------------------------- oracle ---

class BimanualOracle:
    """Deterministic bimanual ordering and per-object authority reference.

    Args:
        require_release_evidence: when True (default), a tracking-loss ``Cancel``
            ends authority but is never reported as an ordinary ``Up``. Setting
            it False enables the ablation that conflates the two.
        authority_arbitration: when True (default) a second ``Down`` on a busy
            object is refused. Setting it False enables last-writer-wins
            overwriting, which the metrics then expose as a conflict.
        deterministic_tie_break: when True (default) events are sorted with the
            frozen total order. Setting it False keeps the caller's arrival
            order, which is how a shuffed replay is detected.
    """

    def __init__(self, require_release_evidence: bool = True,
                 authority_arbitration: bool = True,
                 deterministic_tie_break: bool = True) -> None:
        self.require_release_evidence = bool(require_release_evidence)
        self.authority_arbitration = bool(authority_arbitration)
        self.deterministic_tie_break = bool(deterministic_tie_break)

    # -- 1. order -----------------------------------------------------------

    @staticmethod
    def order_key(event: co.ContactEvent) -> Tuple:
        """Frozen total order key; a pure function of the event's own fields."""
        return (_round(event.timestamp_s),
                event.object_id or "",
                HAND_RANK[event.hand],
                co.FINGERS.index(event.finger),
                KIND_RANK[event.kind],
                int(event.sequence))

    def order(self, events: Iterable[co.ContactEvent]) -> List[co.ContactEvent]:
        """Return the edges in the frozen order (``Contact`` mirrors dropped)."""
        edges = [e for e in events if e.is_edge]
        if not self.deterministic_tie_break:
            return list(edges)
        return sorted(edges, key=self.order_key)

    # -- 2. arbitrate -------------------------------------------------------

    def _action(self, event: co.ContactEvent, admitted: bool, authority: bool,
                reason: str) -> Action:
        return Action(kind=event.kind, hand=event.hand, finger=event.finger,
                      object_id=event.object_id, timestamp_s=event.timestamp_s,
                      sequence=event.sequence, admitted=admitted,
                      authority=authority, reason=reason,
                      source_channel=event.channel, truth_grade=event.truth_grade)

    def arbitrate(self, events: Iterable[co.ContactEvent]) -> ArbitrationResult:
        """Order the events, then resolve per-object authority and handovers.

        Authority is held by a **hand** over an **object**, not by one finger:
        a hand may have several fingers on the same object at once. The hand
        keeps authority until its last contact on that object terminates. A
        refused contact never inherits authority without a fresh ``Down``
        (fail-closed: no silent takeover).
        """
        ordered = self.order(events)
        result = ArbitrationResult()
        authority: Dict[str, str] = {}
        open_record: Dict[str, AuthorityRecord] = {}
        open_channels: Dict[Tuple[str, str], int] = {}
        objects: List[str] = []

        for event in ordered:
            obj = event.object_id
            channel = event.channel
            hand = event.hand
            if obj is not None and obj not in objects:
                objects.append(obj)

            if event.kind == co.EVENT_DOWN:
                if obj is None:
                    result.actions.append(self._action(event, False, False, R_NO_OBJECT))
                    continue
                current = authority.get(obj)
                if current is not None and current != hand and self.authority_arbitration:
                    # Another hand owns the object and has not finished with it.
                    result.actions.append(self._action(event, False, False, R_AUTHORITY_BUSY))
                    continue
                reason = R_OK
                if current is not None and current != hand:
                    # Ablation: overwrite the live owner and record the overlap.
                    previous = open_record.pop(obj, None)
                    if previous is not None:
                        result.authorities.append(AuthorityRecord(
                            previous.object_id, previous.hand, previous.hand,
                            "", previous.since_s, event.timestamp_s,
                            R_CONFLICT_OVERWRITE))
                    reason = R_CONFLICT_OVERWRITE
                if current != hand:
                    authority[obj] = hand
                    open_record[obj] = AuthorityRecord(obj, hand, hand, "", event.timestamp_s,
                                                       None, None)
                open_channels[(hand, obj)] = open_channels.get((hand, obj), 0) + 1
                result.actions.append(self._action(event, True, True, reason))
                continue

            if event.kind == co.EVENT_HELD:
                if obj is not None and authority.get(obj) == hand:
                    result.actions.append(self._action(event, True, True, R_OK))
                else:
                    result.actions.append(self._action(
                        event, False, False,
                        R_NO_OBJECT if obj is None else R_NOT_AUTHORITY))
                continue

            # terminals -----------------------------------------------------
            if event.kind not in co.TERMINAL_EVENT_KINDS:
                raise ValueError("unexpected event kind {!r}".format(event.kind))
            if obj is None:
                result.actions.append(self._action(event, False, False, R_NO_OBJECT))
                continue
            if authority.get(obj) != hand:
                result.actions.append(self._action(event, False, False, R_NOT_AUTHORITY))
                continue

            remaining = open_channels.get((hand, obj), 0) - 1
            open_channels[(hand, obj)] = max(0, remaining)
            result.actions.append(self._action(event, True, False, R_OK))
            if remaining <= 0:
                record = open_record.pop(obj, None)
                if record is not None:
                    ended_by = ("Up" if event.kind == co.EVENT_UP
                                else "Cancel:{}".format(event.reason or ""))
                    result.authorities.append(AuthorityRecord(
                        record.object_id, record.hand, record.hand, "",
                        record.since_s, event.timestamp_s, ended_by))
                authority.pop(obj, None)
            if (not self.require_release_evidence
                    and event.kind == co.EVENT_CANCEL
                    and event.reason == co.CANCEL_TRACKING_LOST):
                # Ablation: pretend the loss was an ordinary release.
                result.actions.append(Action(
                    kind=co.EVENT_UP, hand=hand, finger=event.finger,
                    object_id=obj, timestamp_s=event.timestamp_s,
                    sequence=event.sequence, admitted=True, authority=False,
                    reason=R_UNKNOWN_RELEASE, source_channel=channel,
                    truth_grade=event.truth_grade))

        for record in open_record.values():
            result.authorities.append(record)

        result.objects = objects
        result.handovers = self._handovers(result.authorities)
        return result

    @staticmethod
    def _handovers(authorities: Sequence[AuthorityRecord]) -> List[Tuple[str, str, str, float]]:
        """One entry per object where authority changed from one channel to another."""
        out: List[Tuple[str, str, str, float]] = []
        for obj in sorted({r.object_id for r in authorities}):
            chain = sorted((r for r in authorities if r.object_id == obj),
                           key=lambda r: (_round(r.since_s), r.channel))
            for before, after in zip(chain, chain[1:]):
                if before.channel != after.channel:
                    out.append((obj, before.channel, after.channel,
                                _round(after.since_s)))
        return out

    # -- 3. score -----------------------------------------------------------

    def score(self, result: ArbitrationResult,
              source_events: Optional[Sequence[co.ContactEvent]] = None) -> Dict:
        """Coordination metrics for one arbitration result.

        Every number is re-derived from ``result.actions`` (plus the source
        events when the caller supplies them) so it can be audited rather than
        believed.
        """
        counters = scan_invariants(result.actions)
        by_source = {e.sequence: e for e in (source_events or []) if e.is_edge}

        identity_swaps = 0
        for action in result.actions:
            if action.channel != action.source_channel:
                identity_swaps += 1
            elif action.sequence in by_source:
                if by_source[action.sequence].channel != action.source_channel:
                    identity_swaps += 1

        grades = {}
        for action in result.actions:
            grades[action.truth_grade] = grades.get(action.truth_grade, 0) + 1

        interleavings = 0
        previous_hand = None
        for action in result.actions:
            if action.hand != previous_hand:
                if previous_hand is not None:
                    interleavings += 1
                previous_hand = action.hand

        same_timestamp = 0
        seen_ts: Dict[float, int] = {}
        for action in result.actions:
            key = _round(action.timestamp_s)
            seen_ts[key] = seen_ts.get(key, 0) + 1
        for count in seen_ts.values():
            if count > 1:
                same_timestamp += count - 1

        return {
            "identity_swaps": identity_swaps,
            "duplicate_terminals": counters["duplicate_terminals"],
            "duplicate_down": counters["duplicate_down"],
            "terminal_without_down": counters["terminal_without_down"],
            "held_without_down": counters["held_without_down"],
            "ghost_events_after_terminal": counters["ghost_events_after_terminal"],
            "terminal_without_object": counters["terminal_without_object"],
            "unknown_release_admitted_as_up": sum(
                1 for a in result.actions if a.reason == R_UNKNOWN_RELEASE),
            "authority_conflicts": sum(
                1 for a in result.actions
                if a.reason in (R_AUTHORITY_BUSY, R_CONFLICT_OVERWRITE)),
            "authority_dispossessions": sum(
                1 for r in result.authorities if r.ended_by == R_CONFLICT_OVERWRITE),
            "handoffs": len(result.handovers),
            "objects": len(result.objects),
            "events": len(result.actions),
            "channels": len({a.channel for a in result.actions}),
            "interleavings": interleavings,
            "same_timestamp_pairs": same_timestamp,
            "truth_grades": dict(sorted(grades.items())),
            "authority_records": len(result.authorities),
            "action_digest": result.digest(),
        }


# ----------------------------------------------------------------- baselines ---

class MergedStreamBaseline:
    """Negative control: flatten both hands onto ONE channel.

    This is the classic "one pointer" shortcut. It is included because it is the
    failure the H11 semantics exist to prevent: the second hand's events are
    re-labelled as if the first hand had produced them, so the outcome looks
    plausible while the identity of the touching finger is gone.
    """

    name = "merged_stream"

    def __init__(self, merged_hand: str = "left") -> None:
        self.merged_hand = merged_hand
        self.oracle = BimanualOracle()

    def run(self, events: Iterable[co.ContactEvent]) -> Dict:
        ordered = self.oracle.order(events)
        actions: List[Action] = []
        for event in ordered:
            finger = event.finger
            actions.append(Action(
                kind=event.kind, hand=self.merged_hand, finger=finger,
                object_id=event.object_id, timestamp_s=event.timestamp_s,
                sequence=event.sequence, admitted=True, authority=False,
                reason=R_MERGED_CHANNEL, source_channel=event.channel,
                truth_grade=event.truth_grade))
        result = ArbitrationResult(actions=actions,
                                   objects=sorted({a.object_id for a in actions
                                                   if a.object_id is not None}))
        metrics = self.oracle.score(ArbitrationResult(actions=actions), ordered)
        metrics["handoffs"] = 0
        return metrics


class IndependentHandsBaseline:
    """Negative control: run each hand's authority independently.

    No cross-hand arbitration happens, so two hands can hold the same object at
    the same time. The conflict is real and is counted; it is not an assertion
    about what "should" happen.
    """

    name = "independent_hands"

    def __init__(self) -> None:
        self.oracle = BimanualOracle()

    def run(self, events: Iterable[co.ContactEvent]) -> Dict:
        ordered = self.oracle.order(events)
        actions: List[Action] = []
        for event in ordered:
            actions.append(Action(
                kind=event.kind, hand=event.hand, finger=event.finger,
                object_id=event.object_id, timestamp_s=event.timestamp_s,
                sequence=event.sequence, admitted=True, authority=False,
                reason=R_INDEPENDENT_HANDS, source_channel=event.channel,
                truth_grade=event.truth_grade))
        result = ArbitrationResult(actions=actions,
                                   objects=sorted({a.object_id for a in actions
                                                   if a.object_id is not None}))
        metrics = self.oracle.score(result, ordered)
        # The baseline's own defect signal: a Down that overlaps with the OTHER
        # hand on the same object, which no cross-hand arbitration prevents.
        metrics["cross_hand_overlaps"] = _overlapping_authorities(result)
        metrics["handoffs"] = 0
        return metrics


def _overlapping_authorities(result: ArbitrationResult) -> int:
    """Count cross-hand overlaps: a Down while the OTHER hand is still down.

    Only cross-hand overlap is counted, because that is the failure the
    independent-hands baseline has and the arbitrated oracle must not: several
    fingers of one hand on one object are one owner, not a conflict.
    """
    hands_down: Dict[str, List[str]] = {}
    conflicts = 0
    for action in sorted(result.actions, key=lambda a: (_round(a.timestamp_s), a.sequence)):
        if action.object_id is None:
            continue
        hands = hands_down.setdefault(action.object_id, [])
        if action.kind == co.EVENT_DOWN:
            if any(other != action.hand for other in hands):
                conflicts += 1
            hands.append(action.hand)
        elif action.is_terminal and hands:
            if action.hand in hands:
                hands.remove(action.hand)
            else:
                hands.pop()
    return conflicts


# ------------------------------------------------------------------- corpus ---

def _inside(object_id: str, velocity: float = 0.0) -> co.FingerSample:
    return co.FingerSample(0.001, normal_velocity_mps=velocity, object_id=object_id)


def _outside(object_id: str) -> co.FingerSample:
    return co.FingerSample(0.020, object_id=object_id)


def _drive_with_loss(frames) -> List[co.ContactEvent]:
    """Drive frames where a None sample means "no measurement this frame".

    The accepted oracle takes only the channels present in the mapping, so a
    dropped channel is expressed by simply leaving it out of that frame.
    """
    oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1,
                              loss_cancel_frames=1, emit_contact=True)
    events: List[co.ContactEvent] = []
    for timestamp, samples in frames:
        present = {k: v for k, v in samples.items() if v is not None}
        step = oracle.step(timestamp, present)
        events.extend(step.events)
    return events


def _all_fingers(object_id: str, velocity: float = 0.0) -> Dict[Tuple[str, str], co.FingerSample]:
    return {key: _inside(object_id, velocity) for key in co.ALL_FINGERS}


def build_corpus(seed: int = DEFAULT_SEED) -> List[Scenario]:
    """Deterministic scenario corpus. ``seed`` is recorded, not used to jitter.

    Every scenario is generated by the accepted H08 oracle from explicit frames,
    so the corpus is reproducible without any randomness; the seed exists so the
    result document can declare which corpus instance it scored.
    """
    scenarios: List[Scenario] = []

    # S1 ten fingers, two objects, parallel hold ---------------------------
    frames = []
    frame0 = {}
    for hand in co.HANDS:
        for finger in co.FINGERS:
            frame0[(hand, finger)] = _inside("A" if hand == "left" else "B")
    frames.append((0.0, frame0))
    frames.append((0.1, dict(frame0)))
    frames.append((0.2, {(h, f): _outside("A" if h == "left" else "B")
                         for h in co.HANDS for f in co.FINGERS}))
    scenarios.append(Scenario("S1_ten_finger_two_objects", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "all ten channels, two objects, parallel hold"))

    # S2 same-timestamp tie on one shared object ---------------------------
    frames = [
        (0.0, {("left", "Index"): _inside("A"), ("right", "Index"): _inside("A")}),
        (0.1, {("left", "Index"): _outside("A"), ("right", "Index"): _outside("A")}),
    ]
    scenarios.append(Scenario("S2_same_timestamp_tie", tuple(_drive_with_loss(frames)),
                              ("A",), "both hands claim the same object at one instant"))

    # S3 crossing hands, simultaneous, different objects -------------------
    frames = [
        (0.0, {("left", "Thumb"): _inside("B"), ("right", "Little"): _inside("A")}),
        (0.1, {("left", "Thumb"): _outside("B"), ("right", "Little"): _outside("A")}),
    ]
    scenarios.append(Scenario("S3_crossing_hands", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "hands cross the object midline"))

    # S4 one hand lost mid-contact ----------------------------------------
    frames = [
        (0.0, {("left", "Index"): _inside("A"), ("right", "Index"): _inside("B")}),
        (0.1, {("left", "Index"): None, ("right", "Index"): _inside("B")}),
        (0.2, {("left", "Index"): None, ("right", "Index"): _outside("B")}),
    ]
    scenarios.append(Scenario("S4_one_hand_lost", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "left channel disappears while in contact"))

    # S5 shared object, second hand claims without a release ---------------
    frames = [
        (0.0, {("left", "Middle"): _inside("A")}),
        (0.1, {("left", "Middle"): _inside("A"), ("right", "Middle"): _inside("A")}),
        (0.2, {("left", "Middle"): _outside("A"), ("right", "Middle"): _outside("A")}),
    ]
    scenarios.append(Scenario("S5_shared_object_no_release", tuple(_drive_with_loss(frames)),
                              ("A",), "second Down while the first is still open"))

    # S6 authority handover after a credible release -----------------------
    frames = [
        (0.0, {("left", "Index"): _inside("A")}),
        (0.1, {("left", "Index"): _outside("A")}),
        (0.2, {("right", "Index"): _inside("A")}),
        (0.3, {("right", "Index"): _outside("A")}),
    ]
    scenarios.append(Scenario("S6_authority_handoff", tuple(_drive_with_loss(frames)),
                              ("A",), "left releases, right takes over"))

    # S7 two independent objects in parallel ------------------------------
    frames = [
        (0.0, {("left", "Index"): _inside("A"), ("right", "Index"): _inside("B")}),
        (0.1, {("left", "Index"): _outside("A"), ("right", "Index"): _outside("B")}),
    ]
    scenarios.append(Scenario("S7_two_objects_parallel", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "one authority per object, no contention"))

    # S8 object switch while in contact (fault family) ---------------------
    frames = [
        (0.0, {("left", "Index"): _inside("A")}),
        (0.1, {("left", "Index"): _inside("B")}),
        (0.2, {("left", "Index"): _outside("B")}),
    ]
    scenarios.append(Scenario("S8_object_switch", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "declared object changes while open"))

    # S9 reversed and duplicated frames (fault family) ---------------------
    oracle = co.ContactOracle(down_debounce_frames=1, up_debounce_frames=1,
                              loss_cancel_frames=1, emit_contact=True)
    events: List[co.ContactEvent] = []
    events.extend(oracle.step(0.0, {("left", "Index"): _inside("A")}).events)
    events.extend(oracle.step(0.1, {("left", "Index"): _inside("A")}).events)
    events.extend(oracle.step(0.05, {("left", "Index"): _inside("A")}).events)  # reversed: dropped
    events.extend(oracle.step(0.1, {("left", "Index"): _inside("A")}).events)   # duplicate instant
    events.extend(oracle.step(0.2, {("left", "Index"): _outside("A")}).events)
    scenarios.append(Scenario("S9_reversed_and_duplicate_frames", tuple(events),
                              ("A",), "a reversed frame is dropped, a repeated instant is a no-op"))

    # S10 mirrored copy of S3 (hand labels swapped) ------------------------
    frames = [
        (0.0, {("right", "Thumb"): _inside("B"), ("left", "Little"): _inside("A")}),
        (0.1, {("right", "Thumb"): _outside("B"), ("left", "Little"): _outside("A")}),
    ]
    scenarios.append(Scenario("S10_mirrored_crossing_hands", tuple(_drive_with_loss(frames)),
                              ("A", "B"), "mirror of S3 for label-invariance checks"))

    if not isinstance(seed, int):
        raise ValueError("seed must be an int")
    return scenarios


def mirror_events(events: Sequence[co.ContactEvent]) -> List[co.ContactEvent]:
    """Swap left/right labels while keeping every other field identical."""
    flipped = {"left": "right", "right": "left"}
    return [co.ContactEvent(kind=e.kind, hand=flipped[e.hand], finger=e.finger,
                            object_id=e.object_id, timestamp_s=e.timestamp_s,
                            sequence=e.sequence, distance_m=e.distance_m,
                            normal_velocity_mps=e.normal_velocity_mps,
                            truth_grade=e.truth_grade, reason=e.reason)
            for e in events]


# ---------------------------------------------------------------------- CLI ---

def build_summary(seed: int = DEFAULT_SEED) -> Dict:
    """Full deterministic result document for the CLI and the tests."""
    corpus = build_corpus(seed=seed)
    candidate = BimanualOracle()
    merged = MergedStreamBaseline()
    independent = IndependentHandsBaseline()

    scenarios = []
    totals = {"candidate": {}, "merged_stream": {}, "independent_hands": {}}
    for scenario in corpus:
        events = list(scenario.events)
        cand = candidate.arbitrate(events)
        cand_metrics = candidate.score(cand, events)
        merged_metrics = merged.run(events)
        indep_metrics = independent.run(events)
        scenarios.append({
            "name": scenario.name,
            "note": scenario.note,
            "objects": list(scenario.objects),
            "edges": len(scenario.edges()),
            "candidate": cand_metrics,
            "merged_stream": merged_metrics,
            "independent_hands": indep_metrics,
        })
        for key, metrics in (("candidate", cand_metrics),
                             ("merged_stream", merged_metrics),
                             ("independent_hands", indep_metrics)):
            for metric, value in metrics.items():
                if isinstance(value, int):
                    totals[key][metric] = totals[key].get(metric, 0) + value

    ablations = []
    for name, kwargs, counter in (
        ("A1_authority_arbitration_off", {"authority_arbitration": False}, "authority_dispossessions"),
        ("A2_release_evidence_off", {"require_release_evidence": False}, "unknown_release_admitted_as_up"),
        ("A3_tie_break_off", {"deterministic_tie_break": False}, "arrival_order_dependence"),
    ):
        ablated = BimanualOracle(**kwargs)
        changed = 0
        values = []
        for scenario in corpus:
            events = list(scenario.events)
            if counter == "arrival_order_dependence":
                straight = ablated.arbitrate(events).digest()
                reverse = ablated.arbitrate(list(reversed(events))).digest()
                if straight != reverse:
                    changed += 1
                    values.append((scenario.name, 1))
                continue
            base = candidate.score(candidate.arbitrate(events), events)
            other = ablated.score(ablated.arbitrate(events), events)
            delta = other[counter] - base[counter]
            if delta > 0:
                changed += 1
                values.append((scenario.name, delta))
        ablations.append({"ablation": name, "counter": counter,
                          "scenarios_changed": changed,
                          "deltas": values,
                          "detected": changed > 0})

    # Shuffled replay: the frozen order must be independent of arrival order.
    shuffled_ok = 0
    for scenario in corpus:
        events = list(scenario.events)
        expected = candidate.arbitrate(events).digest()
        rng = random.Random(seed)
        permuted = list(events)
        rng.shuffle(permuted)
        if candidate.arbitrate(permuted).digest() == expected:
            shuffled_ok += 1
    arrival_dependent = next(a["scenarios_changed"] for a in ablations
                             if a["ablation"] == "A3_tie_break_off")

    return {
        "schema": SCHEMA,
        "version": VERSION,
        "task": "DS-H11-020",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/bimanual_oracle.py",
        "oracle_dependency": "research/virtual_hand/contact_oracle.py (DS-H08-001 ACCEPTED)",
        "seed": seed,
        "frozen_order": ["timestamp_s", "object_id", "hand_rank", "finger_rank",
                         "kind_rank", "sequence"],
        "hand_rank": dict(HAND_RANK),
        "scenarios": scenarios,
        "baselines": {"merged_stream": "flattens both hands onto one channel",
                      "independent_hands": "per-hand authority, no cross-hand arbitration"},
        "totals": totals,
        "ablations": ablations,
        "determinism": {
            "shuffled_replay_identical": shuffled_ok,
            "scenarios": len(corpus),
            "arrival_order_dependent_when_tie_break_off": arrival_dependent,
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H11-020 bimanual coordination oracle")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--json", dest="emit_json", action="store_true",
                        help="print the canonical JSON result document")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    summary = build_summary(seed=args.seed)
    if args.emit_json or not args.quiet:
        print(canonical_json(summary), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
