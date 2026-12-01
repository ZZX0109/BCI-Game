#!/usr/bin/env python3
"""Neutral differential gate for GLM and DeepSeek contact event traces.

This tool compares event semantics, not engine-specific object layouts.  It
does not infer force, measurement quality, or intent.  ``Contact`` is a state
mirror; Down/Held/Up/Cancel form the edge grammar.  A provider may map its
declared provenance vocabulary to the canonical grades below, but event kinds
are never silently rewritten.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

SCHEMA = "neuralife.virtual-hand.contact-trace/1.0.0"
KINDS = {"Contact", "Down", "Held", "Up", "Cancel"}
TERMINALS = {"Up", "Cancel"}
TRUTH_ALIASES = {
    "EngineCollision": "SYNTHETIC",
    "ExternalTruth": "MEASURED",
    "InferredContact": "INFERRED",
    "SYNTHETIC": "SYNTHETIC",
    "MEASURED": "MEASURED",
    "INFERRED": "INFERRED",
}
REQUIRED = ("kind", "hand", "finger", "object_id", "timestamp_s", "sequence", "truth_grade")


class TraceError(ValueError):
    pass


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TraceError(f"{name} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise TraceError(f"{name} must be finite")
    return result


def canonical_event(raw: dict[str, Any]) -> dict[str, Any]:
    missing = [field for field in REQUIRED if field not in raw]
    if missing:
        raise TraceError("event missing fields: " + ",".join(missing))
    kind = str(raw["kind"])
    if kind not in KINDS:
        raise TraceError(f"unknown event kind: {kind}")
    hand = str(raw["hand"]).lower()
    if hand not in {"left", "right"}:
        raise TraceError(f"unknown hand: {hand}")
    finger = str(raw["finger"]).title()
    if finger not in {"Thumb", "Index", "Middle", "Ring", "Little"}:
        raise TraceError(f"unknown finger: {finger}")
    truth = TRUTH_ALIASES.get(str(raw["truth_grade"]))
    if truth is None:
        raise TraceError(f"unknown truth grade: {raw['truth_grade']}")
    sequence = raw["sequence"]
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise TraceError("sequence must be an integer >= 1")
    reason = raw.get("reason")
    # Unity serializes a missing reason as an empty string, while the Python
    # oracle uses null. Both mean "no cancellation reason"; preserve all
    # non-empty reasons because OBJECT_SWITCH/TRACKING_LOST are semantic.
    if reason == "":
        reason = None
    return {
        "kind": kind,
        "hand": hand,
        "finger": finger,
        "object_id": str(raw["object_id"]),
        "timestamp_s": _finite_number(raw["timestamp_s"], "timestamp_s"),
        "sequence": sequence,
        "truth_grade": truth,
        "reason": None if reason is None else str(reason),
    }


def load_trace(path: str | Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if raw.get("schema") != SCHEMA:
        raise TraceError(f"unsupported trace schema: {raw.get('schema')}")
    if not isinstance(raw.get("events"), list):
        raise TraceError("events must be an array")
    return {"schema": SCHEMA, "source": str(raw.get("source", "UNKNOWN")),
            "scenario": str(raw.get("scenario", "UNKNOWN")),
            "events": [canonical_event(event) for event in raw["events"]]}


def validate_event_stream(events: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    open_channels: dict[tuple[str, str], str] = {}
    previous_sequence = 0
    previous_time = -math.inf
    for index, event in enumerate(events):
        sequence = event["sequence"]
        timestamp = event["timestamp_s"]
        channel = (event["hand"], event["finger"])
        kind = event["kind"]
        if sequence <= previous_sequence:
            problems.append(f"event[{index}] sequence did not increase")
        if timestamp < previous_time:
            problems.append(f"event[{index}] timestamp moved backwards")
        previous_sequence, previous_time = sequence, timestamp
        if kind == "Contact":
            continue
        if kind == "Down":
            if channel in open_channels:
                problems.append(f"event[{index}] duplicate Down on {channel}")
            else:
                open_channels[channel] = event["object_id"]
        elif kind == "Held":
            if channel not in open_channels:
                problems.append(f"event[{index}] Held without open Down on {channel}")
        elif kind in TERMINALS:
            if channel not in open_channels:
                problems.append(f"event[{index}] {kind} without open Down on {channel}")
            else:
                del open_channels[channel]
    for channel in sorted(open_channels):
        problems.append(f"channel {channel} Down never terminated")
    return problems


def compare_traces(left: dict[str, Any], right: dict[str, Any], *,
                   timestamp_tolerance_s: float = 1e-6,
                   include_contact: bool = True) -> dict[str, Any]:
    if timestamp_tolerance_s < 0 or not math.isfinite(timestamp_tolerance_s):
        raise TraceError("timestamp tolerance must be finite and non-negative")
    left_events = [canonical_event(x) for x in left["events"]]
    right_events = [canonical_event(x) for x in right["events"]]
    if not include_contact:
        left_events = [x for x in left_events if x["kind"] != "Contact"]
        right_events = [x for x in right_events if x["kind"] != "Contact"]
    divergences: list[dict[str, Any]] = []
    for side, events in (("left", left_events), ("right", right_events)):
        for problem in validate_event_stream(events):
            divergences.append({"type": "grammar", "side": side, "detail": problem})
    if len(left_events) != len(right_events):
        divergences.append({"type": "length", "left": len(left_events), "right": len(right_events)})
    # Sequence is a provider-local monotonic identifier.  Contact mirrors may
    # consume ids in one implementation but not another, so equality is not a
    # cross-provider invariant; validate monotonicity above instead.
    fields = ("kind", "hand", "finger", "object_id", "truth_grade", "reason")
    for index, (a, b) in enumerate(zip(left_events, right_events)):
        for field in fields:
            if a[field] != b[field]:
                divergences.append({"type": "field", "index": index, "field": field,
                                    "left": a[field], "right": b[field]})
        delta = abs(a["timestamp_s"] - b["timestamp_s"])
        if delta > timestamp_tolerance_s:
            divergences.append({"type": "timestamp", "index": index, "delta_s": delta,
                                "left": a["timestamp_s"], "right": b["timestamp_s"]})
    return {
        "schema": "neuralife.virtual-hand.contact-diff/1.0.0",
        "equivalent": not divergences,
        "left_source": left.get("source", "UNKNOWN"),
        "right_source": right.get("source", "UNKNOWN"),
        "left_count": len(left_events),
        "right_count": len(right_events),
        "timestamp_tolerance_s": timestamp_tolerance_s,
        "include_contact": include_contact,
        "divergence_count": len(divergences),
        "divergences": divergences,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("left")
    parser.add_argument("right")
    parser.add_argument("--timestamp-tolerance-s", type=float, default=1e-6)
    parser.add_argument("--edges-only", action="store_true")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = compare_traces(load_trace(args.left), load_trace(args.right),
                            timestamp_tolerance_s=args.timestamp_tolerance_s,
                            include_contact=not args.edges_only)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if result["equivalent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
