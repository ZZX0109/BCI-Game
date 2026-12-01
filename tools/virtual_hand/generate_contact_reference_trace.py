#!/usr/bin/env python3
"""Export a deterministic DeepSeek contact-oracle trace for CODEX-H08-002."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from research.virtual_hand.contact_oracle import ContactOracle, FingerSample

SCHEMA = "neuralife.virtual-hand.contact-trace/1.0.0"


def generate_debounce() -> dict:
    oracle = ContactOracle(
        down_distance_m=-0.005,
        up_distance_m=0.005,
        down_debounce_frames=2,
        up_debounce_frames=2,
        emit_contact=True,
    )
    events = []
    distances = (-0.02, -0.02, -0.03, 0.02, 0.02)
    for frame, distance in enumerate(distances, start=1):
        result = oracle.step(
            float(frame),
            {("right", "Index"): FingerSample(
                distance_m=distance,
                object_id="101",
                truth_grade="SYNTHETIC",
            )},
        )
        events.extend(result.events)
    return {
        "schema": SCHEMA,
        "source": "DS-H08-001@ec87288/contact_oracle.py",
        "scenario": "right-index-press-hold-release-debounce2",
        "events": [
            {key: value for key, value in asdict(event).items()
             if key in {"kind", "hand", "finger", "object_id", "timestamp_s",
                        "sequence", "truth_grade", "reason"}}
            for event in events
        ],
    }


def generate_object_switch() -> dict:
    oracle = ContactOracle(
        down_distance_m=-0.005,
        up_distance_m=0.005,
        down_debounce_frames=2,
        up_debounce_frames=1,
        emit_contact=True,
    )
    events = []
    for frame, object_id in enumerate(("101", "101", "202"), start=1):
        result = oracle.step(
            float(frame),
            {("right", "Index"): FingerSample(
                distance_m=-0.02,
                object_id=object_id,
                truth_grade="SYNTHETIC",
            )},
        )
        events.extend(result.events)
    return {
        "schema": SCHEMA,
        "source": "DS-H08-001@ec87288/contact_oracle.py",
        "scenario": "right-index-object-switch",
        "events": [
            {key: value for key, value in asdict(event).items()
             if key in {"kind", "hand", "finger", "object_id", "timestamp_s",
                        "sequence", "truth_grade", "reason"}}
            for event in events
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=("debounce", "object-switch"),
                        default="debounce")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(generate_debounce() if args.scenario == "debounce"
                   else generate_object_switch(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
