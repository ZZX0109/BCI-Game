from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.virtual_hand import validate_joint_frame as contract  # noqa: E402


FIXTURE_DIR = ROOT / "tests" / "virtual_hand" / "fixtures"
SCHEMA_PATH = ROOT / "contracts" / "virtual_hand" / "joint_frame.schema.json"
VALID_PATH = FIXTURE_DIR / "valid_bimanual_frame.json"
H05_ACCEPTED_PATH = FIXTURE_DIR / "h05_accepted_H05-001.json"


def load(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def valid_frame():
    return load(VALID_PATH)


def issues(frame, previous=None):
    return contract.validate_joint_frame(frame, previous)


def issue_codes(frame, previous=None):
    return {issue.code for issue in issues(frame, previous)}


def next_frame(previous):
    current = copy.deepcopy(previous)
    current["sequence"] += 1
    current["frame_id"] = "frame-{:06d}".format(current["sequence"])
    current["timestamp_s"] += 1.0
    for hand in current["hands"].values():
        for channel in hand["channels"].values():
            channel["timestamp_s"] += 1.0
            channel["source_timestamp_s"] += 1.0
    return current


class ValidFixtureTests(unittest.TestCase):
    def test_valid_bimanual_fixture_passes_and_can_be_hashed(self):
        frame = valid_frame()
        self.assertEqual(issues(frame), [])
        self.assertRegex(contract.canonical_checksum(frame), r"^[0-9a-f]{64}$")

    def test_layout_uses_26_payload_entries_and_explicit_legacy_boundary(self):
        frame = valid_frame()
        layout = frame["layout"]
        self.assertEqual(layout["invalid_id"], 0)
        self.assertEqual(layout["begin_marker_id"], layout["wrist_id"])
        self.assertEqual(layout["palm_id"], 2)
        self.assertEqual(layout["end_marker_id"], 27)
        self.assertEqual(layout["legacy_slot_count"], 27)
        self.assertEqual(layout["payload_joint_count"], 26)
        for hand in frame["hands"].values():
            for channel in hand["channels"].values():
                self.assertEqual([joint["id"] for joint in channel["joints"]],
                                 list(range(1, 27)))

    def test_shared_coordinate_frame_is_fixed_and_absolute(self):
        coordinate = valid_frame()["coordinate_frame"]
        self.assertEqual((coordinate["x_axis"], coordinate["y_axis"],
                          coordinate["z_axis"]),
                         ("right", "up", "backward"))
        self.assertEqual(coordinate["handedness"], "right")
        self.assertEqual(coordinate["pose_space"],
                         "canonical-origin-absolute")

    def test_four_channels_keep_control_and_provenance_independent(self):
        frame = valid_frame()
        frame["hands"]["right"]["active_contribution"] = 0.95
        frame["hands"]["right"]["assistance_authority"] = 0.95
        joints = frame["hands"]["right"]["channels"]["measurement"]["joints"]
        joints[1]["provenance"] = "FILTERED"
        joints[2]["provenance"] = "MODEL_PREDICTION"
        joints[2]["measured"] = False
        self.assertEqual(issues(frame), [])
        self.assertEqual(set(frame["hands"]["right"]["channels"]),
                         set(contract.CHANNEL_NAMES))

    def test_has_pose_valid_and_measured_are_distinct(self):
        joint = valid_frame()["hands"]["left"]["channels"]["measurement"][
            "joints"][25]
        self.assertTrue(joint["has_pose"])
        self.assertFalse(joint["valid"])
        self.assertFalse(joint["measured"])
        self.assertTrue(all(math.isfinite(value) for value in joint["position_m"]))

    def test_every_channel_declares_two_clocks_origin_and_full_transform(self):
        frame = valid_frame()
        self.assertTrue(frame["clock_domain"])
        self.assertTrue(frame["canonical_origin_id"])
        for hand in frame["hands"].values():
            for channel in hand["channels"].values():
                self.assertTrue(channel["source_id"])
                self.assertTrue(channel["source_origin_id"])
                self.assertTrue(channel["source_clock_domain"])
                self.assertIsInstance(channel["source_timestamp_s"], float)
                transform = channel["source_to_canonical"]
                self.assertEqual(transform["origin_orientation_xyzw"],
                                 [0.0, 0.0, 0.0, 1.0])
                self.assertEqual(len(transform["basis_row_major"]), 9)


class FixtureAndSemanticFailureTests(unittest.TestCase):
    EXPECTED = {
        "invalid_joint_27.json": "joints.length",
        "invalid_non_unit_quaternion.json": "joint.quaternion_norm",
        "invalid_provenance_conflation.json": "joint.provenance_conflation",
        "invalid_timestamp_after_frame.json": "channel.timestamp_after_frame",
    }

    def test_each_invalid_fixture_has_its_intended_failure(self):
        for name, expected in self.EXPECTED.items():
            with self.subTest(name=name):
                self.assertIn(expected, issue_codes(load(FIXTURE_DIR / name)))

    def test_unknown_schema_layout_and_identity_field_are_rejected(self):
        frame = valid_frame()
        frame["schema_version"] = "future"
        frame["layout"]["version"] = "2.0.0"
        frame["patient_id"] = "forbidden"
        codes = issue_codes(frame)
        self.assertIn("schema.version", codes)
        self.assertIn("layout.version", codes)
        self.assertIn("root.unknown", codes)

    def test_exact_json_types_and_safe_integer_range_are_enforced(self):
        frame = valid_frame()
        frame["layout"]["legacy_slot_count"] = 27.0
        frame["sequence"] = True
        frame["timestamp_s"] = float(1 << 53)
        codes = issue_codes(frame)
        self.assertIn("layout.legacy_slot_count", codes)
        self.assertIn("sequence.type", codes)
        self.assertIn("timestamp.value", codes)

    def test_huge_finite_quaternion_is_an_issue_not_an_exception(self):
        frame = valid_frame()
        frame["hands"]["right"]["channels"]["final"]["joints"][0][
            "orientation_xyzw"] = [1e308, 0.0, 0.0, 0.0]
        self.assertIn("joint.orientation_finite", issue_codes(frame))

    def test_zero_end_duplicate_missing_and_ordered_ids_are_rejected(self):
        for bad_id in (0, 27):
            frame = valid_frame()
            frame["hands"]["right"]["channels"]["measurement"]["joints"][0][
                "id"] = bad_id
            with self.subTest(bad_id=bad_id):
                self.assertIn("joint.id_range", issue_codes(frame))
        frame = valid_frame()
        joints = frame["hands"]["right"]["channels"]["measurement"]["joints"]
        joints[1]["id"] = 1
        codes = issue_codes(frame)
        self.assertIn("joints.duplicate_id", codes)
        self.assertIn("joints.order", codes)

    def test_legacy_palm_wrist_endmarker_layout_cannot_pose_as_v1(self):
        frame = valid_frame()
        frame["layout"]["wrist_id"] = 2
        frame["layout"]["palm_id"] = 1
        frame["layout"]["end_marker_id"] = 26
        codes = issue_codes(frame)
        self.assertIn("layout.wrist_id", codes)
        self.assertIn("layout.palm_id", codes)
        self.assertIn("layout.end_marker_id", codes)

    def test_name_parent_cycle_vector_and_quaternion_sign_are_rejected(self):
        frame = valid_frame()
        joints = frame["hands"]["right"]["channels"]["measurement"]["joints"]
        joints[0]["name"] = "Palm"
        joints[0]["parent_id"] = 2
        joints[1]["parent_id"] = 1
        joints[2]["position_m"] = [0.0, float("nan"), 0.0]
        joints[3]["orientation_xyzw"] = [0.0, 0.0, 0.0, -1.0]
        codes = issue_codes(frame)
        self.assertIn("joint.name", codes)
        self.assertIn("joint.parent", codes)
        self.assertIn("joints.parent_cycle", codes)
        self.assertIn("joint.position_finite", codes)
        self.assertIn("joint.quaternion_sign", codes)

    def test_per_joint_provenance_channels_are_enforced(self):
        frame = valid_frame()
        channels = frame["hands"]["right"]["channels"]
        channels["active_user"]["joints"][0]["provenance"] = "PRESET"
        channels["assistance"]["joints"][0]["provenance"] = "FILTERED"
        channels["final"]["joints"][0]["provenance"] = "KINEMATIC_INFERENCE"
        codes = [issue.code for issue in issues(frame)]
        self.assertGreaterEqual(codes.count("joint.provenance_conflation"), 3)

    def test_unhashable_provenance_is_a_structured_issue(self):
        for bad_value in ([], {}):
            frame = valid_frame()
            frame["hands"]["left"]["channels"]["measurement"]["joints"][0][
                "provenance"] = bad_value
            with self.subTest(value=bad_value):
                codes = issue_codes(frame)
                self.assertIn("joint.provenance", codes)
                self.assertIn("joint.measured_provenance", codes)

    def test_pose_presence_valid_measurement_and_confidence_rules(self):
        frame = valid_frame()
        joints = frame["hands"]["right"]["channels"]["measurement"]["joints"]
        no_pose = joints[0]
        no_pose.update({
            "has_pose": False, "position_m": None, "orientation_xyzw": None,
            "valid": False, "measured": False, "confidence": None,
            "provenance": "DEVICE_ESTIMATE",
        })
        bad_valid = joints[1]
        bad_valid.update({
            "has_pose": False, "position_m": None, "orientation_xyzw": None,
            "valid": True, "measured": True, "confidence": 1.0,
            "provenance": "NO_POSE",
        })
        codes = issue_codes(frame)
        self.assertIn("joint.provenance_without_pose", codes)
        self.assertIn("joint.valid_without_pose", codes)
        self.assertIn("joint.measured_invalid", codes)
        self.assertIn("joint.confidence_without_pose", codes)

    def test_reflection_basis_is_allowed_but_nonorthogonal_basis_is_rejected(self):
        frame = valid_frame()
        transform = frame["hands"]["right"]["channels"]["measurement"][
            "source_to_canonical"]
        transform["basis_row_major"] = [-1.0, 0.0, 0.0,
                                         0.0, 1.0, 0.0,
                                         0.0, 0.0, 1.0]
        self.assertEqual(issues(frame), [])
        transform["basis_row_major"] = [1.0, 0.0, 0.0,
                                         1.0, 0.0, 0.0,
                                         0.0, 0.0, 1.0]
        codes = issue_codes(frame)
        self.assertTrue({"transform.basis_orthogonal", "transform.basis_determinant"}
                        & codes)

    def test_origin_quaternion_source_ids_units_and_ranges_are_rejected(self):
        frame = valid_frame()
        channel = frame["hands"]["right"]["channels"]["measurement"]
        channel["source_origin_id"] = ""
        channel["source_to_canonical"]["origin_orientation_xyzw"] = [0, 0, 0, 2]
        frame["coordinate_frame"]["length_unit"] = "mm"
        frame["hands"]["left"]["active_contribution"] = 1.1
        codes = issue_codes(frame)
        self.assertIn("channel.source_origin_id", codes)
        self.assertIn("transform.quaternion_norm", codes)
        self.assertIn("coordinate.length_unit", codes)
        self.assertIn("active_contribution.range", codes)

    def test_shared_joint_array_alias_and_nonstring_key_are_rejected(self):
        frame = valid_frame()
        channels = frame["hands"]["right"]["channels"]
        channels["assistance"]["joints"] = channels["active_user"]["joints"]
        frame[7] = "bad-key"
        codes = issue_codes(frame)
        self.assertIn("joints.alias", codes)
        self.assertIn("root.key_type", codes)

    def test_structural_type_missing_unknown_and_literal_type_paths(self):
        mutations = []
        frame = valid_frame(); del frame["clock_domain"]
        mutations.append((frame, "root.missing"))
        frame = valid_frame(); frame["hands"] = []
        mutations.append((frame, "hands.type"))
        frame = valid_frame(); frame["hands"]["left"]["extra"] = 1
        mutations.append((frame, "hand.unknown"))
        frame = valid_frame(); frame["hands"]["left"]["channels"]["final"]["joints"] = {}
        mutations.append((frame, "joints.type"))
        frame = valid_frame(); frame["hands"]["left"]["channels"]["final"]["joints"][0]["id"] = 1.0
        mutations.append((frame, "joint.id_type"))
        frame = valid_frame(); frame["hands"]["left"]["channels"]["final"]["joints"][1]["parent_id"] = "1"
        mutations.append((frame, "joint.parent_type"))
        frame = valid_frame(); frame["hands"]["left"]["channels"]["final"]["joints"][0]["valid"] = 1
        mutations.append((frame, "joint.valid_type"))
        frame = valid_frame(); frame["hands"]["left"]["channels"]["final"]["joints"][0]["measured"] = 0
        mutations.append((frame, "joint.measured_type"))
        for frame, expected in mutations:
            with self.subTest(expected=expected):
                self.assertIn(expected, issue_codes(frame))


class SequenceTests(unittest.TestCase):
    def test_sequence_frame_and_canonical_timestamp_must_advance(self):
        previous = valid_frame()
        current = copy.deepcopy(previous)
        codes = issue_codes(current, previous)
        self.assertIn("frame_id.duplicate", codes)
        self.assertIn("sequence.nonmonotonic", codes)
        self.assertIn("timestamp.nonmonotonic", codes)

    def test_canonical_and_source_channel_times_cannot_reverse(self):
        previous = valid_frame()
        current = next_frame(previous)
        measurement = current["hands"]["left"]["channels"]["measurement"]
        measurement["timestamp_s"] = 9.0
        measurement["source_timestamp_s"] = 1.0
        codes = issue_codes(current, previous)
        self.assertIn("channel.timestamp_nonmonotonic", codes)
        self.assertIn("channel.source_timestamp_nonmonotonic", codes)

    def test_session_mismatch_stops_cross_session_comparisons(self):
        previous = valid_frame()
        current = next_frame(previous)
        current["session_id"] = "another-session"
        current["layout"]["id"] = "bad-layout"
        codes = issue_codes(current, previous)
        self.assertIn("sequence.session", codes)
        self.assertIn("layout.id", codes)
        self.assertNotIn("sequence.layout_changed", codes)

    def test_layout_coordinates_clock_and_origin_require_new_session(self):
        previous = valid_frame()
        current = next_frame(previous)
        current["layout"]["version"] = "2.0.0"
        current["coordinate_frame"]["z_axis"] = "forward"
        current["clock_domain"] = "new-clock"
        current["canonical_origin_id"] = "new-origin"
        codes = issue_codes(current, previous)
        self.assertIn("sequence.layout_changed", codes)
        self.assertIn("sequence.coordinate_frame_changed", codes)
        self.assertIn("sequence.clock_domain_changed", codes)
        self.assertIn("sequence.canonical_origin_id_changed", codes)

    def test_source_identity_clock_origin_and_transform_require_new_session(self):
        previous = valid_frame()
        current = next_frame(previous)
        channel = current["hands"]["right"]["channels"]["measurement"]
        channel["source_id"] = "new-source"
        channel["source_origin_id"] = "new-source-origin"
        channel["source_clock_domain"] = "new-source-clock"
        channel["source_to_canonical"]["origin_translation_m"][0] = 0.1
        codes = issue_codes(current, previous)
        self.assertIn("sequence.source_id_changed", codes)
        self.assertIn("sequence.source_origin_id_changed", codes)
        self.assertIn("sequence.source_clock_domain_changed", codes)
        self.assertIn("sequence.source_to_canonical_changed", codes)

    def test_malformed_previous_is_reported_before_comparison(self):
        previous = valid_frame()
        del previous["layout"]["payload_joint_count"]
        current = next_frame(valid_frame())
        codes = issue_codes(current, previous)
        self.assertIn("previous.layout.missing", codes)
        self.assertNotIn("sequence.layout_changed", codes)


class CanonicalChecksumTests(unittest.TestCase):
    def test_key_order_and_numeric_spelling_do_not_change_checksum(self):
        frame = valid_frame()
        reversed_frame = dict(reversed(list(frame.items())))
        self.assertEqual(contract.canonical_checksum(frame),
                         contract.canonical_checksum(reversed_frame))
        self.assertEqual(contract.canonical_checksum({"n": 10}),
                         contract.canonical_checksum({"n": 10.0}))
        self.assertEqual(contract.canonical_checksum({"n": -0.0}),
                         contract.canonical_checksum({"n": 0}))

    def test_array_order_and_value_changes_change_checksum(self):
        frame = valid_frame()
        changed = copy.deepcopy(frame)
        changed["hands"]["right"]["channels"]["final"]["joints"].reverse()
        self.assertNotEqual(contract.canonical_checksum(frame),
                            contract.canonical_checksum(changed))

    def test_nonfinite_large_integer_and_nonstring_key_cannot_be_encoded(self):
        for payload in ({"n": float("inf")}, {"n": 1 << 53},
                        {"n": float(1 << 53)}, {"n": 1e20}, {7: "x"}):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    contract.canonical_checksum(payload)

    def test_semantic_encoding_golden_vectors(self):
        vectors = {
            "empty-object": ({},
                             "cf12b9aa38445e4bbff7e768dd4c1513951792683a39fde4bcbdb20ce9d7c1f9"),
            "numbers": ({"a": 1, "b": 1.0, "z": -0.0},
                        "b15c662311a654452c0e3d47ba4481d0add39e40854ec6686bb12e6c3a36ad52"),
            "unicode-array": ({"手": [True, None, "é", 1e-7]},
                              "535b8e50d145d130ef716005c8d20beaef5da62b6b65cf9bd8fe5027a4397ef2"),
        }
        for name, (payload, expected) in vectors.items():
            with self.subTest(name=name):
                self.assertEqual(contract.canonical_checksum(payload), expected)

    def test_expected_checksum_detects_tampering_and_format_errors(self):
        frame = valid_frame()
        digest = contract.canonical_checksum(frame)
        self.assertTrue(contract.verify_canonical_checksum(frame, digest.upper()))
        changed = copy.deepcopy(frame)
        changed["sequence"] += 1
        self.assertFalse(contract.verify_canonical_checksum(changed, digest))
        self.assertFalse(contract.verify_canonical_checksum(frame, "abc"))


class ArtifactAndCliTests(unittest.TestCase):
    def test_committed_schema_matches_executable_source(self):
        self.assertEqual(load(SCHEMA_PATH), contract.contract_schema())
        self.assertEqual(load(SCHEMA_PATH)["$schema"],
                         "https://json-schema.org/draft/2020-12/schema")

    def test_artifacts_regenerate_byte_identically(self):
        with tempfile.TemporaryDirectory() as directory:
            contract.write_artifacts(directory)
            generated_root = Path(directory)
            self.assertEqual(
                (generated_root / "contracts" / "virtual_hand" /
                 "joint_frame.schema.json").read_bytes(),
                SCHEMA_PATH.read_bytes(),
            )
            for name in sorted(contract.fixture_documents()):
                path = FIXTURE_DIR / name
                generated = (generated_root / "tests" / "virtual_hand" /
                             "fixtures" / name)
                self.assertEqual(generated.read_bytes(), path.read_bytes(), name)

    def test_duplicate_keys_and_nonfinite_json_constants_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            duplicate = Path(directory) / "duplicate.json"
            duplicate.write_text('{"a":1,"a":2}', encoding="utf-8")
            with self.assertRaises(ValueError):
                contract._load_json(duplicate)
            nonfinite = Path(directory) / "nan.json"
            nonfinite.write_text('{"a":NaN}', encoding="utf-8")
            with self.assertRaises(ValueError):
                contract._load_json(nonfinite)

    def test_cli_exit_codes_checksum_and_tamper_gate(self):
        script = ROOT / "tools" / "virtual_hand" / "validate_joint_frame.py"
        valid = subprocess.run(
            [sys.executable, str(script), str(VALID_PATH), "--checksum"],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        self.assertEqual(valid.returncode, 0, valid.stderr + valid.stdout)
        digest = valid.stdout.strip().split("sha256=")[-1]
        verified = subprocess.run(
            [sys.executable, str(script), str(VALID_PATH),
             "--expected-checksum", digest],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        self.assertEqual(verified.returncode, 0, verified.stderr)
        mismatch = subprocess.run(
            [sys.executable, str(script), str(VALID_PATH),
             "--expected-checksum", "0" * 64],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        self.assertEqual(mismatch.returncode, 3)
        self.assertIn("CHECKSUM MISMATCH", mismatch.stderr)
        invalid = subprocess.run(
            [sys.executable, str(script),
             str(FIXTURE_DIR / "invalid_provenance_conflation.json")],
            cwd=ROOT, text=True, capture_output=True, check=False,
        )
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("joint.provenance_conflation", invalid.stdout)


class AdapterCompatibilityTests(unittest.TestCase):
    def test_public_26_to_legacy_27_roundtrip_is_explicit(self):
        joints = valid_frame()["hands"]["right"]["channels"]["final"]["joints"]
        slots = contract.public_to_legacy_slots(joints)
        self.assertEqual(len(slots), 27)
        self.assertIsNone(slots[0])
        self.assertEqual(slots[1]["id"], 1)
        self.assertEqual(slots[26]["id"], 26)
        self.assertEqual(contract.legacy_slots_to_public(slots), joints)
        with self.assertRaises(ValueError):
            contract.public_to_legacy_slots([{"id": 0}] + joints[1:])
        bool_id = copy.deepcopy(joints)
        bool_id[0]["id"] = True
        with self.assertRaises(ValueError):
            contract.public_to_legacy_slots(bool_id)
        slots[0] = {"id": 0}
        with self.assertRaises(ValueError):
            contract.legacy_slots_to_public(slots)

    def test_accepted_h05_golden_fixture_uses_real_adapter(self):
        fixture = load(H05_ACCEPTED_PATH)
        self.assertEqual(
            hashlib.sha256(contract.canonical_json_bytes(fixture)).hexdigest(),
            "0993b84479d2f8f141d14eadd4032442faf78e839efbaa41aab36f03ec44aca5",
        )
        joints = contract.adapt_h05_golden_joints(fixture)
        frame = valid_frame()
        frame["hands"]["right"]["channels"]["measurement"]["joints"] = joints
        self.assertEqual(issues(frame), [])
        self.assertTrue(all(not joint["measured"] for joint in joints))
        self.assertTrue(all(joint["provenance"] == "KINEMATIC_INFERENCE"
                            for joint in joints))
        source = fixture["expected"]["joints"][0]["orientation_wxyz"]
        self.assertEqual(joints[0]["orientation_xyzw"],
                         [source[1], source[2], source[3], source[0]])

    def test_h05_adapter_applies_reflection_and_origin_pose(self):
        fixture = load(H05_ACCEPTED_PATH)
        source = fixture["expected"]["joints"][1]["position_m"]
        joints = contract.adapt_h05_golden_joints(
            fixture,
            basis_row_major=(-1, 0, 0, 0, 1, 0, 0, 0, 1),
            origin_translation_m=(0.1, 0.2, 0.3),
        )
        self.assertAlmostEqual(joints[1]["position_m"][0], -source[0] + 0.1)
        self.assertAlmostEqual(joints[1]["position_m"][1], source[1] + 0.2)
        self.assertAlmostEqual(joints[1]["position_m"][2], source[2] + 0.3)
        with self.assertRaises(ValueError):
            contract.adapt_h05_golden_joints(
                fixture,
                basis_row_major=(2, 0, 0, 0, 1, 0, 0, 0, 1),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
