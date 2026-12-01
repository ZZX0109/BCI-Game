from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.virtual_hand.compare_contact_traces import (
    SCHEMA, TraceError, compare_traces, load_trace, validate_event_stream,
)


def event(kind="Down", sequence=1, timestamp=1.0, **overrides):
    value = {
        "kind": kind, "hand": "right", "finger": "Index",
        "object_id": "101", "timestamp_s": timestamp, "sequence": sequence,
        "truth_grade": "SYNTHETIC", "reason": None,
    }
    value.update(overrides)
    return value


def trace(events, source="test"):
    return {"schema": SCHEMA, "source": source, "scenario": "unit", "events": events}


class ContactTraceComparatorTests(unittest.TestCase):
    def test_identical_complete_episode_is_equivalent(self):
        events = [event("Contact", 1, 1.0), event("Down", 2, 2.0),
                  event("Held", 3, 3.0), event("Up", 4, 4.0)]
        result = compare_traces(trace(events), trace(copy.deepcopy(events)))
        self.assertTrue(result["equivalent"])
        self.assertEqual(result["divergences"], [])

    def test_kind_mutation_is_caught(self):
        left = trace([event("Down", 1), event("Up", 2, 2.0)])
        right = trace([event("Down", 1), event("Cancel", 2, 2.0, reason="OBJECT_SWITCH")])
        result = compare_traces(left, right)
        self.assertFalse(result["equivalent"])
        self.assertTrue(any(x.get("field") == "kind" for x in result["divergences"]))

    def test_finger_identity_mutation_is_caught(self):
        left = trace([event("Down", 1), event("Up", 2, 2.0)])
        right = copy.deepcopy(left)
        right["events"][0]["finger"] = "Middle"
        result = compare_traces(left, right)
        self.assertTrue(any(x.get("field") == "finger" for x in result["divergences"]))

    def test_timestamp_tolerance_is_explicit(self):
        left = trace([event("Down", 1, 1.0), event("Up", 2, 2.0)])
        right = trace([event("Down", 1, 1.0005), event("Up", 2, 2.0005)])
        self.assertTrue(compare_traces(left, right, timestamp_tolerance_s=.001)["equivalent"])
        self.assertFalse(compare_traces(left, right, timestamp_tolerance_s=.0001)["equivalent"])

    def test_engine_truth_alias_maps_without_hiding_event_semantics(self):
        left = trace([event("Down", 1), event("Up", 2, 2.0)])
        right = copy.deepcopy(left)
        for item in right["events"]:
            item["truth_grade"] = "EngineCollision"
        self.assertTrue(compare_traces(left, right)["equivalent"])

    def test_empty_unity_reason_equals_missing_reason(self):
        left = trace([event("Down", 1), event("Up", 2, 2.0)])
        right = copy.deepcopy(left)
        for item in right["events"]:
            item["reason"] = ""
        self.assertTrue(compare_traces(left, right)["equivalent"])

    def test_edge_only_mode_ignores_contact_mirror_only(self):
        left = trace([event("Contact", 1), event("Down", 2, 2.0), event("Up", 3, 3.0)])
        right = trace([event("Down", 2, 2.0), event("Up", 3, 3.0)])
        self.assertFalse(compare_traces(left, right)["equivalent"])
        self.assertTrue(compare_traces(left, right, include_contact=False)["equivalent"])

    def test_provider_local_sequence_numbers_need_only_be_monotonic(self):
        left = trace([event("Down", 3), event("Up", 7, 2.0)])
        right = trace([event("Down", 10), event("Up", 11, 2.0)])
        self.assertTrue(compare_traces(left, right)["equivalent"])

    def test_grammar_detects_duplicate_down_and_missing_terminal(self):
        problems = validate_event_stream([event("Down", 1), event("Down", 2, 2.0)])
        self.assertTrue(any("duplicate Down" in x for x in problems))
        self.assertTrue(any("never terminated" in x for x in problems))

    def test_grammar_detects_sequence_and_time_reversal(self):
        problems = validate_event_stream([event("Down", 2, 2.0), event("Up", 1, 1.0)])
        self.assertTrue(any("sequence" in x for x in problems))
        self.assertTrue(any("backwards" in x for x in problems))

    def test_length_mutation_is_caught(self):
        left = trace([event("Down", 1), event("Up", 2, 2.0)])
        right = trace([event("Down", 1)])
        result = compare_traces(left, right)
        self.assertTrue(any(x["type"] == "length" for x in result["divergences"]))

    def test_loader_rejects_unknown_schema_and_nonfinite_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            path.write_text(json.dumps({"schema": "wrong", "events": []}), encoding="utf-8")
            with self.assertRaises(TraceError):
                load_trace(path)
            path.write_text('{"schema":"' + SCHEMA + '","events":[{"kind":"Down","hand":"right","finger":"Index","object_id":"1","timestamp_s":1e999,"sequence":1,"truth_grade":"SYNTHETIC"}]}', encoding="utf-8")
            with self.assertRaises(TraceError):
                load_trace(path)


class AcceptedImplementationsDifferentialTests(unittest.TestCase):
    def evidence(self, name):
        return Path(__file__).resolve().parents[2] / "evidence" / name

    def test_debounce_trace_exposes_pending_release_semantic_conflict(self):
        result = compare_traces(
            load_trace(self.evidence("CODEX-H08-002-glm-trace.json")),
            load_trace(self.evidence("CODEX-H08-002-ds-trace.json")),
            include_contact=False,
        )
        self.assertFalse(result["equivalent"])
        self.assertEqual((result["left_count"], result["right_count"]), (3, 4))
        self.assertTrue(any(item.get("left") == "Up" and item.get("right") == "Held"
                            for item in result["divergences"]))

    def test_object_switch_trace_exposes_up_vs_cancel_conflict(self):
        result = compare_traces(
            load_trace(self.evidence("CODEX-H08-002-glm-object-switch.json")),
            load_trace(self.evidence("CODEX-H08-002-ds-object-switch.json")),
        )
        self.assertFalse(result["equivalent"])
        self.assertTrue(any(item.get("left") == "Up" and item.get("right") == "Cancel"
                            for item in result["divergences"]))
        self.assertTrue(any(item.get("right") == "OBJECT_SWITCH"
                            for item in result["divergences"]))


if __name__ == "__main__":
    unittest.main()
