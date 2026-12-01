#!/usr/bin/env python3
"""Grasp/contact quality evaluation over synthetic episodes (DS-H09-020).

What it is for
--------------
``contact_oracle.py`` (DS-H08-001, ACCEPTED) answers *when* a finger is in
contact and emits the ``Down``/``Held``/``Up``/``Cancel`` grammar. It says
nothing about whether a *grasp* went well. This module evaluates whole episodes:
penetration, slip, hold duration, drops, event identity and the invariants that
survive two hands, an object switch, a late ``Up``, a loss ``Cancel`` and a
teleport.

What it refuses to do
---------------------
It reports **no force or torque metric**, and it refuses an episode that
declares one. A synthetic geometric trajectory cannot support a newton, so the
honest output is a distance in metres plus a typed refusal, not a plausible
force number. It also refuses to carry a penetration or slip reading across a
``Cancel`` gap without marking that reading degraded, because the object was not
being tracked there.

Frozen decisions
----------------
1. **The event grammar is the accepted one.** Kinds and cancel reasons come from
   ``contact_oracle`` and are imported, not re-declared.
2. **Pairing is strict and its violations are typed.** A terminal event without
   an open ``Down`` is ``UNPAIRED_UP`` (the "late Up" case), an open ``Down`` at
   the end is ``UNPAIRED_DOWN``, two ``Down`` events without a terminal are
   ``DOUBLE_DOWN``. Nothing is silently repaired.
3. **Penetration is a declared geometric proxy.** ``max(0, radius - |grip -
   centre|)`` for a declared spherical object, in metres. It is not a contact
   force and is not reported as one.
4. **Slip is relative displacement, not friction.** The path length of the
   gripper-to-object offset over the interval; a drop is declared when that
   offset exceeds the declared threshold at the terminal event.
5. **Degraded readings are marked.** Any interval that contains a ``Cancel``, a
   teleport or a tracking gap carries ``degraded=True`` with the reason, and is
   excluded from the clean aggregate rather than averaged in.
6. **Mutations must be detectable.** ``summarize`` applies the declared
   mutations (identity swap, timestamp shift, event deletion, truth-grade
   falsification, force injection) and reports whether each one changed the
   episode digest and fired the named check.

Scope: offline synthetic episodes, standard library only; no device, patient or
clinical claim, and no statement about real grip strength.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import contact_oracle as co  # accepted DS-H08-001 module, read-only reuse

__all__ = [
    "SCHEMA_ID",
    "RESULT_SCHEMA",
    "VERSION",
    "ALL_FINDINGS",
    "GraspEvaluator",
    "pair_events",
    "evaluate",
    "summarize",
    "build_episodes",
    "canonical_json",
]

SCHEMA_ID = "grasp-episode/v1"
RESULT_SCHEMA = "grasp-results/v1"
VERSION = "1.0.0"

EVENT_KINDS = co.ALL_EVENT_KINDS
TERMINAL_KINDS = co.TERMINAL_EVENT_KINDS
CANCEL_REASONS = (co.CANCEL_TRACKING_LOST, co.CANCEL_OBJECT_SWITCH,
                  co.CANCEL_EXPLICIT, co.CANCEL_RESET)
TRUTH_GRADES = co.ALL_TRUTH_GRADES

FINDING_UNPAIRED_UP = "UNPAIRED_UP"
FINDING_UNPAIRED_DOWN = "UNPAIRED_DOWN"
FINDING_DOUBLE_DOWN = "DOUBLE_DOWN"
FINDING_OBJECT_SWITCH = "OBJECT_SWITCH"
FINDING_DROP = "DROP"
FINDING_TELEPORT = "TELEPORT"
FINDING_DEGRADED = "DEGRADED_READING"
FINDING_NO_COMPARABLE_SAMPLE = "NO_COMPARABLE_SAMPLE"
FINDING_INTERPOLATED = "INTERPOLATED_SAMPLE"
ALL_FINDINGS = (FINDING_UNPAIRED_UP, FINDING_UNPAIRED_DOWN, FINDING_DOUBLE_DOWN,
                FINDING_OBJECT_SWITCH, FINDING_DROP, FINDING_TELEPORT,
                FINDING_DEGRADED, FINDING_NO_COMPARABLE_SAMPLE, FINDING_INTERPOLATED)

REFUSAL_MALFORMED = "MALFORMED_EPISODE"
REFUSAL_EMPTY = "EMPTY_EVENTS"
REFUSAL_UNKNOWN_KIND = "UNKNOWN_EVENT_KIND"
REFUSAL_UNKNOWN_HAND = "UNKNOWN_HAND"
REFUSAL_UNKNOWN_OBJECT = "UNKNOWN_OBJECT"
REFUSAL_NON_MONOTONE = "NON_MONOTONE_TIME"
REFUSAL_NON_MONOTONE_TRACK = "NON_MONOTONE_TRACK"
REFUSAL_FORCE = "FORCE_NOT_SUPPORTED"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNKNOWN_KIND,
                REFUSAL_UNKNOWN_HAND, REFUSAL_UNKNOWN_OBJECT,
                REFUSAL_NON_MONOTONE, REFUSAL_NON_MONOTONE_TRACK, REFUSAL_FORCE)

DROP_OFFSET_M = 0.05
TELEPORT_STEP_M = 0.25
#: Object and grip series are matched by TIME, never by list position. An exact
#: match must fall inside this tolerance; a gap no wider than the declared
#: maximum may be bridged by linear interpolation; otherwise the object frame is
#: unmatched and the interval is marked degraded rather than paired with a
#: sample from a different moment.
MATCH_TOLERANCE_S = 1e-9
MAX_INTERPOLATION_GAP_S = 0.05
FORCE_KEY_MARKERS = ("force", "torque", "newton")


class GraspRefusal(ValueError):
    """Typed refusal with a stable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


def _normalise(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        out = round(float(value), 12)
        return 0.0 if out == 0.0 else out
    if isinstance(value, int) or isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def _digest(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GraspRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise GraspRefusal(REFUSAL_MALFORMED, "{} must be finite".format(what), value)
    return number


def _position(value, what: str) -> List[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise GraspRefusal(REFUSAL_MALFORMED, "{} needs three coordinates".format(what), value)
    return [_number(entry, what) for entry in value]


def _distance(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _validate_monotone(frames: Sequence[Dict], what: str) -> None:
    """Each series must increase strictly in time before anything is matched."""
    previous: Optional[float] = None
    for frame in frames:
        if previous is not None and frame["t_s"] <= previous:
            raise GraspRefusal(REFUSAL_NON_MONOTONE_TRACK,
                               "{} must increase strictly in time".format(what),
                               [previous, frame["t_s"]])
        previous = frame["t_s"]


def _assert_no_force(payload, path: str = "$") -> None:
    """Refuse a force or torque field anywhere in the episode."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            lowered = str(key).lower()
            if any(marker in lowered for marker in FORCE_KEY_MARKERS):
                raise GraspRefusal(
                    REFUSAL_FORCE,
                    "no force or torque metric is supported; refusing the declared field",
                    "{}.{}".format(path, key))
            _assert_no_force(value, "{}.{}".format(path, key))
    elif isinstance(payload, (list, tuple)):
        for index, item in enumerate(payload):
            _assert_no_force(item, "{}[{}]".format(path, index))


class GraspEvaluator:
    """Grasp episode evaluation with typed pairing findings."""

    def __init__(self, drop_offset_m: float = DROP_OFFSET_M,
                 teleport_step_m: float = TELEPORT_STEP_M,
                 match_tolerance_s: float = MATCH_TOLERANCE_S,
                 max_gap_s: float = MAX_INTERPOLATION_GAP_S) -> None:
        for name, value in (("drop_offset_m", drop_offset_m),
                            ("teleport_step_m", teleport_step_m)):
            if not math.isfinite(value) or value <= 0.0:
                raise ValueError("{} must be finite and positive".format(name))
        for name, value in (("match_tolerance_s", match_tolerance_s),
                            ("max_gap_s", max_gap_s)):
            if not math.isfinite(value) or value < 0.0:
                raise ValueError("{} must be finite and non-negative".format(name))
        self.drop_offset_m = float(drop_offset_m)
        self.teleport_step_m = float(teleport_step_m)
        self.match_tolerance_s = float(match_tolerance_s)
        self.max_gap_s = float(max_gap_s)

    # -- parsing ------------------------------------------------------------

    def _parse(self, episode) -> Dict:
        if not isinstance(episode, dict):
            raise GraspRefusal(REFUSAL_MALFORMED, "an episode must be an object")
        _assert_no_force(episode)
        declared = episode.get("schema")
        if declared is not None and declared != SCHEMA_ID:
            raise GraspRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
        hands = episode.get("hands")
        if not isinstance(hands, list) or not hands:
            raise GraspRefusal(REFUSAL_MALFORMED, "hands must be a non-empty list", hands)
        hand_names = sorted(str(hand) for hand in hands)
        objects_raw = episode.get("objects")
        if not isinstance(objects_raw, dict) or not objects_raw:
            raise GraspRefusal(REFUSAL_MALFORMED, "objects must be a non-empty mapping")
        objects: Dict[str, Dict] = {}
        for name, spec in objects_raw.items():
            if not isinstance(spec, dict):
                raise GraspRefusal(REFUSAL_MALFORMED,
                                   "object {} must be an object".format(name), spec)
            radius = _number(spec.get("radius_m", 0.0), "objects.{}.radius_m".format(name))
            if radius < 0.0:
                raise GraspRefusal(REFUSAL_MALFORMED,
                                   "object {} has a negative radius".format(name), radius)
            objects[str(name)] = {"radius_m": radius}

        events_raw = episode.get("events")
        if not isinstance(events_raw, list) or not events_raw:
            raise GraspRefusal(REFUSAL_EMPTY, "an episode needs events")
        events: List[Dict] = []
        previous: Optional[float] = None
        for index, raw in enumerate(events_raw):
            if not isinstance(raw, dict):
                raise GraspRefusal(REFUSAL_MALFORMED, "event {} must be an object".format(index))
            kind = str(raw.get("kind"))
            if kind not in EVENT_KINDS:
                raise GraspRefusal(REFUSAL_UNKNOWN_KIND, "unknown event kind", kind)
            hand = str(raw.get("hand"))
            if hand not in hand_names:
                raise GraspRefusal(REFUSAL_UNKNOWN_HAND, "undeclared hand", hand)
            obj = str(raw.get("object"))
            if obj not in objects:
                raise GraspRefusal(REFUSAL_UNKNOWN_OBJECT, "undeclared object", obj)
            t_s = _number(raw.get("t_s"), "events[{}].t_s".format(index))
            if previous is not None and t_s < previous:
                raise GraspRefusal(REFUSAL_NON_MONOTONE,
                                   "event timestamps must not go backwards", [previous, t_s])
            previous = t_s
            reason = raw.get("cancel_reason")
            if kind == co.EVENT_CANCEL and reason is not None and str(reason) not in CANCEL_REASONS:
                raise GraspRefusal(REFUSAL_MALFORMED, "unknown cancel reason", reason)
            truth = str(raw.get("truth", co.TRUTH_SYNTHETIC))
            if truth not in TRUTH_GRADES:
                raise GraspRefusal(REFUSAL_MALFORMED, "unknown truth grade", truth)
            events.append({"index": index, "t_s": t_s, "hand": hand, "object": obj,
                           "kind": kind, "cancel_reason": (str(reason) if reason else None),
                           "truth": truth})

        tracks: Dict[str, List[Dict]] = {}
        tracks_raw = episode.get("object_tracks") or {}
        for name, series in tracks_raw.items():
            if str(name) not in objects:
                raise GraspRefusal(REFUSAL_UNKNOWN_OBJECT, "track for an undeclared object", name)
            if not isinstance(series, list):
                raise GraspRefusal(REFUSAL_MALFORMED, "a track must be a list", name)
            frames = []
            for frame_index, frame in enumerate(series):
                if not isinstance(frame, dict):
                    raise GraspRefusal(REFUSAL_MALFORMED,
                                       "track frame must be an object", name)
                frames.append({"t_s": _number(frame.get("t_s"),
                                              "{}.t_s".format(name)),
                               "position_m": _position(frame.get("position_m"),
                                                       "{}.position_m".format(name))})
            tracks[str(name)] = frames
            _validate_monotone(frames, "object track {}".format(name))
        grips: Dict[str, List[Dict]] = {}
        grips_raw = episode.get("grip_points") or {}
        for name, series in grips_raw.items():
            if str(name) not in hand_names:
                raise GraspRefusal(REFUSAL_UNKNOWN_HAND, "grip track for an undeclared hand", name)
            frames = []
            for frame in series:
                frames.append({"t_s": _number(frame.get("t_s"), "grip.t_s"),
                               "position_m": _position(frame.get("position_m"),
                                                       "grip.position_m")})
            grips[str(name)] = frames
            _validate_monotone(frames, "grip track {}".format(name))

        return {"case_id": episode.get("case_id"), "hands": hand_names,
                "objects": objects, "events": events, "tracks": tracks, "grips": grips,
                "truth_grade": str(episode.get("truth_grade", co.TRUTH_SYNTHETIC))}

    # -- pairing ------------------------------------------------------------

    def pair_events(self, episode) -> Dict:
        """Pair Down with its terminal event, reporting typed violations."""
        parsed = self._parse(episode)
        open_by_key: Dict[Tuple[str, str], Dict] = {}
        intervals: List[Dict] = []
        findings: List[Dict] = []
        for event in parsed["events"]:
            key = (event["hand"], event["object"])
            if event["kind"] == co.EVENT_DOWN:
                if key in open_by_key:
                    findings.append({"code": FINDING_DOUBLE_DOWN, "t_s": event["t_s"],
                                     "hand": event["hand"], "object": event["object"],
                                     "detail": "Down while a Down is already open"})
                open_by_key[key] = event
            elif event["kind"] in TERMINAL_KINDS:
                opening = open_by_key.pop(key, None)
                if opening is None:
                    findings.append({"code": FINDING_UNPAIRED_UP, "t_s": event["t_s"],
                                     "hand": event["hand"], "object": event["object"],
                                     "detail": "{} without an open Down".format(event["kind"])})
                    continue
                intervals.append({
                    "hand": event["hand"], "object": event["object"],
                    "start_s": opening["t_s"], "end_s": event["t_s"],
                    "terminal": event["kind"], "cancel_reason": event["cancel_reason"],
                    "truth": opening["truth"],
                })
        for (hand, obj), opening in sorted(open_by_key.items()):
            findings.append({"code": FINDING_UNPAIRED_DOWN, "t_s": opening["t_s"],
                             "hand": hand, "object": obj,
                             "detail": "episode ends with an open Down"})
        intervals.sort(key=lambda item: (item["start_s"], item["hand"], item["object"]))
        return {"case_id": parsed["case_id"], "intervals": intervals,
                "findings": findings, "parsed": parsed}

    # -- per-interval metrics ----------------------------------------------

    def _track_between(self, frames, start_s, end_s) -> List[Dict]:
        return [frame for frame in frames if start_s <= frame["t_s"] <= end_s]

    def _grip_between(self, frames, start_s, end_s) -> List[Dict]:
        return [frame for frame in frames if start_s <= frame["t_s"] <= end_s]

    def _match_by_time(self, track, grip) -> Dict:
        """Pair object and grip frames by TIME, not by list position.

        Exact matches must fall inside the declared tolerance; a gap no wider
        than the declared maximum is bridged by linear interpolation and counted
        separately; every other object frame is left unmatched, which degrades
        the interval instead of being paired with a sample from another moment.
        """
        pairs: List[Tuple[Dict, List[float]]] = []
        exact = 0
        interpolated = 0
        unmatched = 0
        for frame in track:
            t_s = frame["t_s"]
            best: Optional[Tuple[float, Dict]] = None
            for candidate in grip:
                delta = abs(candidate["t_s"] - t_s)
                if delta <= self.match_tolerance_s and (best is None or delta < best[0]):
                    best = (delta, candidate)
            if best is not None:
                pairs.append((frame, best[1]["position_m"]))
                exact += 1
                continue
            before: Optional[Dict] = None
            after: Optional[Dict] = None
            for candidate in grip:
                if candidate["t_s"] <= t_s and (before is None
                                                or candidate["t_s"] > before["t_s"]):
                    before = candidate
                if candidate["t_s"] >= t_s and (after is None
                                                or candidate["t_s"] < after["t_s"]):
                    after = candidate
            if before is not None and after is not None and before is not after:
                span = after["t_s"] - before["t_s"]
                if 0.0 < span <= self.max_gap_s:
                    weight = (t_s - before["t_s"]) / span
                    point = [before["position_m"][index]
                             + weight * (after["position_m"][index]
                                         - before["position_m"][index])
                             for index in range(3)]
                    pairs.append((frame, point))
                    interpolated += 1
                    continue
            unmatched += 1
        return {"pairs": pairs, "exact": exact, "interpolated": interpolated,
                "unmatched_object_frames": unmatched}

    def _evaluate_interval(self, parsed, interval) -> Dict:
        obj = interval["object"]
        hand = interval["hand"]
        radius = parsed["objects"][obj]["radius_m"]
        track = self._track_between(parsed["tracks"].get(obj, []),
                                    interval["start_s"], interval["end_s"])
        grip = self._grip_between(parsed["grips"].get(hand, []),
                                  interval["start_s"], interval["end_s"])
        findings: List[Dict] = []
        degraded_reasons: List[str] = []

        penetration = 0.0
        offsets: List[float] = []
        matched = self._match_by_time(track, grip)
        for frame, point in matched["pairs"]:
            distance = _distance(frame["position_m"], point)
            offsets.append(distance)
            penetration = max(penetration, max(0.0, radius - distance))
        if matched["unmatched_object_frames"]:
            findings.append({"code": FINDING_NO_COMPARABLE_SAMPLE, "hand": hand,
                             "object": obj, "detail": matched["unmatched_object_frames"]})
            degraded_reasons.append(
                "{} object frame(s) had no comparable grip sample".format(
                    matched["unmatched_object_frames"]))
        if matched["interpolated"]:
            findings.append({"code": FINDING_INTERPOLATED, "hand": hand, "object": obj,
                             "detail": matched["interpolated"]})
        pairs = len(matched["pairs"])

        teleports = 0
        for before, after in zip(track, track[1:]):
            if _distance(before["position_m"], after["position_m"]) > self.teleport_step_m:
                teleports += 1
        if teleports:
            findings.append({"code": FINDING_TELEPORT, "hand": hand, "object": obj,
                             "detail": teleports})
            degraded_reasons.append("teleport in the object track")

        slip = 0.0
        for before, after in zip(offsets, offsets[1:]):
            slip += abs(after - before)
        final_offset = offsets[-1] if offsets else 0.0
        dropped = bool(final_offset > self.drop_offset_m)
        if dropped:
            findings.append({"code": FINDING_DROP, "hand": hand, "object": obj,
                             "detail": round(final_offset, 9)})

        if interval["terminal"] == co.EVENT_CANCEL:
            degraded_reasons.append("interval ended with Cancel ({})".format(
                interval["cancel_reason"] or "unspecified"))
        if not pairs:
            degraded_reasons.append("no comparable object and grip samples in time")
        if degraded_reasons:
            findings.append({"code": FINDING_DEGRADED, "hand": hand, "object": obj,
                             "detail": "; ".join(degraded_reasons)})

        return {
            "hand": hand, "object": obj, "start_s": interval["start_s"],
            "end_s": interval["end_s"], "terminal": interval["terminal"],
            "cancel_reason": interval["cancel_reason"], "truth": interval["truth"],
            "hold_duration_s": interval["end_s"] - interval["start_s"],
            "sample_pairs": pairs,
            "exact_matches": matched["exact"],
            "interpolated_matches": matched["interpolated"],
            "unmatched_object_frames": matched["unmatched_object_frames"],
            "match_tolerance_s": self.match_tolerance_s,
            "max_interpolation_gap_s": self.max_gap_s,
            "penetration_depth_m": penetration,
            "slip_distance_m": slip,
            "final_offset_m": final_offset,
            "dropped": dropped,
            "teleports": teleports,
            "findings": findings,
            "degraded": bool(degraded_reasons),
            "degraded_reasons": degraded_reasons,
        }

    def evaluate(self, episode) -> Dict:
        """One deterministic evaluation document for one episode."""
        paired = self.pair_events(episode)
        parsed = paired["parsed"]
        segments = [self._evaluate_interval(parsed, interval)
                    for interval in paired["intervals"]]
        findings = list(paired["findings"])
        for segment in segments:
            findings.extend(segment["findings"])

        clean = [segment for segment in segments if not segment["degraded"]]
        summary = {
            "interval_count": len(segments),
            "clean_interval_count": len(clean),
            "dropped_intervals": sum(1 for segment in segments if segment["dropped"]),
            "hold_duration_s": sum(segment["hold_duration_s"] for segment in segments),
            "max_penetration_depth_m": (max(segment["penetration_depth_m"]
                                            for segment in segments) if segments else 0.0),
            "max_slip_distance_m": (max(segment["slip_distance_m"]
                                        for segment in segments) if segments else 0.0),
            "clean_hold_duration_s": sum(segment["hold_duration_s"] for segment in clean),
            "clean_max_slip_distance_m": (max(segment["slip_distance_m"]
                                              for segment in clean) if clean else 0.0),
        }
        document = {
            "schema": RESULT_SCHEMA,
            "version": VERSION,
            "case_id": parsed["case_id"],
            "hands": parsed["hands"],
            "objects": sorted(parsed["objects"]),
            "truth_grade": parsed["truth_grade"],
            "segments": segments,
            "summary": summary,
            "findings": findings,
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "claim": "geometric proxies only: no force, torque or grip-strength quantity is reported",
        }
        document["digest"] = _digest(document)
        return document


# -------------------------------------------------------------------- facade ---

def pair_events(episode) -> Dict:
    return GraspEvaluator().pair_events(episode)


def evaluate(episode) -> Dict:
    return GraspEvaluator().evaluate(episode)


def summarize(episodes: Sequence[Dict]) -> Dict:
    """Evaluate many episodes and prove the declared mutations are detectable."""
    evaluator = GraspEvaluator()
    rows: List[Dict] = []
    for episode in episodes:
        document = evaluator.evaluate(episode)
        rows.append({"case_id": document["case_id"],
                     "digest": document["digest"],
                     "finding_codes": document["finding_codes"],
                     "summary": document["summary"]})

    mutations: List[Dict] = []
    for episode in episodes:
        base = evaluator.evaluate(episode)
        for label, mutated, expected in _mutations(episode):
            try:
                result = evaluator.evaluate(mutated)
                changed = result["digest"] != base["digest"]
                if expected is None:
                    # No specific finding is claimed for a pure content change;
                    # the requirement is that the document digest moves.
                    detected = changed
                    detail = {"digest_changed": changed, "expected_finding": None,
                              "observed": result["finding_codes"]}
                else:
                    detected = changed and expected in result["finding_codes"]
                    detail = {"digest_changed": changed, "expected_finding": expected,
                              "observed": result["finding_codes"]}
            except GraspRefusal as refusal:
                detected = refusal.code == expected
                detail = {"refused": refusal.code, "expected_finding": expected}
            mutations.append({"case_id": base["case_id"], "mutation": label,
                              "expected": expected, "detected": detected,
                              "detail": detail})

    return {
        "schema": RESULT_SCHEMA,
        "version": VERSION,
        "task": "DS-H09-020",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/grasp_metrics.py",
        "dependency": "research/virtual_hand/contact_oracle.py (DS-H08-001 ACCEPTED): the Down/Held/Up/Cancel vocabulary, terminal kinds, cancel reasons and truth grades are imported, not re-declared",
        "input_contract": SCHEMA_ID,
        "refusal_codes": list(ALL_REFUSALS),
        "finding_codes": list(ALL_FINDINGS),
        "force_policy": "no force, torque or grip-strength quantity is emitted, and an episode declaring one is refused",
        "episodes": rows,
        "episode_count": len(rows),
        "deterministic_episodes": all(evaluator.evaluate(episode)["digest"] == row["digest"]
                                      for episode, row in zip(episodes, rows)),
        "mutations": mutations,
        "mutations_detected": all(entry["detected"] for entry in mutations),
        "mutation_count": len(mutations),
    }


def _mutations(episode) -> List[Tuple[str, Dict, str]]:
    """Declared mutations of one episode, with the finding each must produce.

    ``expected is None`` means the mutation is a pure content change: the only
    requirement is that the document digest moves, and no finding is claimed.
    """
    import copy
    out: List[Tuple[str, Dict, str]] = []
    events = episode.get("events") or []
    terminals = [index for index, event in enumerate(events)
                 if event.get("kind") in TERMINAL_KINDS]
    openings = [index for index, event in enumerate(events)
                if event.get("kind") == co.EVENT_DOWN]

    # 1. delete an opening Down -> the terminal event loses its partner.
    if openings:
        mutated = copy.deepcopy(episode)
        del mutated["events"][openings[0]]
        out.append(("opening_down_deleted", mutated, FINDING_UNPAIRED_UP))

    # 2. delete EVERY terminal event for the first opening Down's key -> that
    #    Down is left open at the end of the episode. Deleting only the first
    #    terminal is not enough: a later Up can legitimately pair with it.
    if openings:
        opening = events[openings[0]]
        key = (opening.get("hand"), opening.get("object"))
        mutated = copy.deepcopy(episode)
        mutated["events"] = [event for event in mutated["events"]
                             if not (event.get("kind") in TERMINAL_KINDS
                                     and (event.get("hand"), event.get("object")) == key)]
        out.append(("terminal_event_deleted", mutated, FINDING_UNPAIRED_DOWN))
    elif terminals:
        mutated = copy.deepcopy(episode)
        del mutated["events"][terminals[0]]
        out.append(("terminal_event_deleted", mutated, FINDING_UNPAIRED_DOWN))

    # 3. duplicate a Down -> two openings without a terminal.
    if openings:
        mutated = copy.deepcopy(episode)
        duplicate = copy.deepcopy(mutated["events"][openings[0]])
        duplicate["t_s"] = duplicate["t_s"] + 0.001
        mutated["events"].insert(openings[0] + 1, duplicate)
        out.append(("duplicate_down_inserted", mutated, FINDING_DOUBLE_DOWN))

    # 4. shift one timestamp -> pure content change, digest must move.
    if events:
        mutated = copy.deepcopy(episode)
        mutated["events"][0]["t_s"] = mutated["events"][0]["t_s"] + 0.017
        out.append(("timestamp_shift", mutated, None))

    # 5. forge the truth grade -> pure content change, digest must move.
    mutated = copy.deepcopy(episode)
    mutated["truth_grade"] = co.TRUTH_MEASURED
    out.append(("truth_grade_forged", mutated, None))

    # 6. relabel two objects consistently -> pure content change.
    objects = sorted(episode.get("objects") or {})
    if len(objects) >= 2:
        first, second = objects[0], objects[1]
        mutated = copy.deepcopy(episode)
        mutated["objects"][first], mutated["objects"][second] = (
            mutated["objects"][second], mutated["objects"][first])
        for event in mutated.get("events", []):
            if event.get("object") == first:
                event["object"] = second
            elif event.get("object") == second:
                event["object"] = first
        out.append(("identity_swap", mutated, None))

    # 7. teleport a held object between two tracked frames.
    tracks = episode.get("object_tracks") or {}
    for name, series in tracks.items():
        if len(series) >= 3:
            mutated = copy.deepcopy(episode)
            frame = mutated["object_tracks"][name][len(series) // 2]
            frame["position_m"] = [value + TELEPORT_STEP_M * 2.0 for value in frame["position_m"]]
            out.append(("object_teleport", mutated, FINDING_TELEPORT))
            break

    # 8. pull the grip away from the object near the end -> reported as a drop.
    grips = episode.get("grip_points") or {}
    for hand, series in grips.items():
        if len(series) >= 2:
            mutated = copy.deepcopy(episode)
            frame = mutated["grip_points"][hand][-1]
            frame["position_m"] = [value + DROP_OFFSET_M * 4.0 for value in frame["position_m"]]
            out.append(("grip_pull_away", mutated, FINDING_DROP))
            break

    # 9. inject a force field -> typed refusal, never a metric.
    mutated = copy.deepcopy(episode)
    mutated["force_n"] = 12.5
    out.append(("force_injection", mutated, REFUSAL_FORCE))
    return out


# -------------------------------------------------------------------- corpus ---

def _hold(events, tracks, grips, hand, obj, start_s, end_s, radius,
          slip_m=0.0, penetration_m=0.0, frames=5, terminal=co.EVENT_UP,
          cancel_reason=None, teleport_m=0.0) -> None:
    """Append a declared hold: events plus object and grip samples."""
    events.append({"t_s": start_s, "hand": hand, "object": obj, "kind": co.EVENT_DOWN,
                   "truth": co.TRUTH_SYNTHETIC})
    events.append({"t_s": start_s + 0.5 * (end_s - start_s), "hand": hand,
                   "object": obj, "kind": co.EVENT_HELD, "truth": co.TRUTH_SYNTHETIC})
    terminal_event = {"t_s": end_s, "hand": hand, "object": obj, "kind": terminal,
                      "truth": co.TRUTH_SYNTHETIC}
    if cancel_reason:
        terminal_event["cancel_reason"] = cancel_reason
    events.append(terminal_event)

    object_track = tracks.setdefault(obj, [])
    grip_track = grips.setdefault(hand, [])
    for index in range(frames):
        fraction = index / float(frames - 1) if frames > 1 else 0.0
        t_s = start_s + fraction * (end_s - start_s)
        drift = slip_m * fraction
        centre = [0.30 + drift, 0.05, 0.02]
        if teleport_m and index == frames // 2 and frames >= 3:
            centre = [centre[0] + teleport_m, centre[1], centre[2]]
        object_track.append({"t_s": t_s, "position_m": centre})
        # the grip sits on the declared sphere surface minus the injected depth
        offset = max(0.0, radius - penetration_m)
        grip_track.append({"t_s": t_s,
                           "position_m": [centre[0] + offset, centre[1], centre[2]]})


def build_episodes() -> List[Dict]:
    """Synthetic episodes covering the specification's edge cases."""
    episodes: List[Dict] = []

    def episode(case_id, note, hands, objects, events, tracks, grips, **extra):
        # A declared event stream is time-ordered; several holds are appended
        # out of order above, so order them here. At one timestamp a Down must
        # still precede its terminal event.
        rank = {co.EVENT_DOWN: 0, co.EVENT_HELD: 1, co.EVENT_UP: 2, co.EVENT_CANCEL: 2}
        ordered = sorted(events, key=lambda item: (item["t_s"], rank.get(item["kind"], 3)))
        payload = {"schema": SCHEMA_ID, "case_id": case_id, "note": note,
                   "fixture_kind": "synthetic", "truth_grade": co.TRUTH_SYNTHETIC,
                   "hands": hands, "objects": objects, "events": ordered,
                   "object_tracks": tracks, "grip_points": grips}
        payload.update(extra)
        episodes.append(payload)

    # E1: one clean single-hand grasp, no slip, no penetration.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.50, 0.02)
    episode("E1_clean_single_hand", "clean hold with the grip exactly on the surface",
            ["left"], {"cube": {"radius_m": 0.02}}, events, tracks, grips)

    # E2: two hands, each with its own object.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.40, 0.02)
    _hold(events, tracks, grips, "right", "ball", 0.12, 0.62, 0.03, slip_m=0.004)
    episode("E2_two_hands", "two independent holds, one with a small slip",
            ["left", "right"], {"cube": {"radius_m": 0.02}, "ball": {"radius_m": 0.03}},
            events, tracks, grips)

    # E3: a late Up with no Down before it.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.30, 0.02)
    events.append({"t_s": 0.45, "hand": "left", "object": "cube", "kind": co.EVENT_UP,
                   "truth": co.TRUTH_SYNTHETIC})
    episode("E3_late_up", "an Up arrives with no open Down", ["left"],
            {"cube": {"radius_m": 0.02}}, events, tracks, grips)

    # E4: loss Cancel during a hold plus a Down left open at the end.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.40, 0.02, slip_m=0.010,
          terminal=co.EVENT_CANCEL, cancel_reason=co.CANCEL_TRACKING_LOST)
    events.append({"t_s": 0.50, "hand": "left", "object": "cube", "kind": co.EVENT_DOWN,
                   "truth": co.TRUTH_SYNTHETIC})
    episode("E4_loss_cancel_and_open_down",
            "Cancel on tracking loss, then a Down that never closes", ["left"],
            {"cube": {"radius_m": 0.02}}, events, tracks, grips)

    # E5: the object switches mid-episode.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.30, 0.02,
          terminal=co.EVENT_CANCEL, cancel_reason=co.CANCEL_OBJECT_SWITCH)
    _hold(events, tracks, grips, "left", "ball", 0.32, 0.60, 0.03)
    episode("E5_object_switch", "Cancel with OBJECT_SWITCH then a hold on the new object",
            ["left"], {"cube": {"radius_m": 0.02}, "ball": {"radius_m": 0.03}},
            events, tracks, grips)

    # E6: teleport plus a declared 3 mm penetration.
    events, tracks, grips = [], {}, {}
    _hold(events, tracks, grips, "left", "cube", 0.10, 0.50, 0.02,
          penetration_m=0.003, teleport_m=0.60)
    episode("E6_teleport_and_penetration",
            "the held object jumps 0.6 m and the grip sits 3 mm inside the surface",
            ["left"], {"cube": {"radius_m": 0.02}}, events, tracks, grips)

    # E7: unequal sampling rates. The object is sampled five times while the
    # grip is sampled only at the ends, so three object frames have no
    # comparable sample and the interval must be marked degraded rather than
    # paired by list position.
    events = [{"t_s": 0.0, "hand": "left", "object": "cube", "kind": co.EVENT_DOWN,
               "truth": co.TRUTH_SYNTHETIC},
              {"t_s": 0.4, "hand": "left", "object": "cube", "kind": co.EVENT_UP,
               "truth": co.TRUTH_SYNTHETIC}]
    tracks = {"cube": [{"t_s": 0.1 * index, "position_m": [0.30 + 0.01 * index, 0.0, 0.0]}
                       for index in range(5)]}
    grips = {"left": [{"t_s": 0.0, "position_m": [0.31, 0.0, 0.0]},
                      {"t_s": 0.4, "position_m": [0.35, 0.0, 0.0]}]}
    episode("E7_unequal_sampling",
            "five object frames but only two grip frames: the middle ones are unmatched",
            ["left"], {"cube": {"radius_m": 0.02}}, events, tracks, grips)

    # E8: a half-step misalignment inside the declared interpolation gap.
    events = [{"t_s": 0.0, "hand": "left", "object": "cube", "kind": co.EVENT_DOWN,
               "truth": co.TRUTH_SYNTHETIC},
              {"t_s": 0.2, "hand": "left", "object": "cube", "kind": co.EVENT_UP,
               "truth": co.TRUTH_SYNTHETIC}]
    tracks = {"cube": [{"t_s": 0.1, "position_m": [0.30, 0.0, 0.0]}]}
    grips = {"left": [{"t_s": 0.08, "position_m": [0.32, 0.0, 0.0]},
                      {"t_s": 0.12, "position_m": [0.32, 0.0, 0.0]}]}
    episode("E8_interpolated_alignment",
            "the grip samples bracket the object frame inside the declared gap, so interpolation is used",
            ["left"], {"cube": {"radius_m": 0.02}}, events, tracks, grips)
    return episodes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H09-020 grasp metrics")
    parser.add_argument("--episode", default=None)
    parser.add_argument("--cases", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if args.episode:
        with open(args.episode, "r", encoding="utf-8") as handle:
            payload = evaluate(json.load(handle))
    elif args.cases or args.json or args.out:
        payload = summarize(build_episodes())
    else:
        parser.error("nothing to do: pass --episode or --cases")

    text = canonical_json(payload)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    if args.emit_json or not args.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
