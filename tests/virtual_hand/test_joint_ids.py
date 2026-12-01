from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "virtual_hand" / "check_joint_ids.py"
REGISTRY_PATH = ROOT / "contracts" / "virtual_hand" / "joint_ids.json"
SPEC = importlib.util.spec_from_file_location("check_joint_ids", SCRIPT)
assert SPEC and SPEC.loader
joint_ids = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = joint_ids
SPEC.loader.exec_module(joint_ids)


class RegistryValidationTests(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))

    def test_registry_is_valid_and_complete(self):
        self.assertEqual(joint_ids.validate_registry(self.raw), [])
        self.assertEqual(
            [item["id"] for item in self.raw["canonical_joints"]],
            list(range(1, 27)),
        )
        self.assertEqual(
            len({item["name"] for item in self.raw["canonical_joints"]}), 26
        )

    def test_missing_joint_and_non_bijective_layout_are_rejected(self):
        bad = copy.deepcopy(self.raw)
        bad["canonical_joints"].pop()
        bad["layouts"][joint_ids.TARGET_LAYOUT]["mapping_to_canonical"][26] = 25
        errors = joint_ids.validate_registry(bad)
        self.assertTrue(any("exactly 26" in item for item in errors))
        self.assertTrue(any("bijectively" in item for item in errors))

    def test_legacy_26_must_remain_explicitly_lossy(self):
        bad = copy.deepcopy(self.raw)
        bad["layouts"]["neuralife.tracked-joint.palm-first/1"][
            "ambiguities"
        ]["26"]["joint_context_status"] = "EXACT"
        errors = joint_ids.validate_registry(bad)
        self.assertTrue(
            any("legacy numeric ID 26" in item for item in errors)
        )
        no_reason = copy.deepcopy(self.raw)
        no_reason["layouts"]["neuralife.tracked-joint.palm-first/1"][
            "ambiguities"
        ]["26"].pop("reason")
        errors = joint_ids.validate_registry(no_reason)
        self.assertTrue(any("non-empty reason" in item for item in errors))

    def test_bool_mapping_and_alias_candidate_drift_are_rejected(self):
        bad = copy.deepcopy(self.raw)
        bad["layouts"][joint_ids.TARGET_LAYOUT]["mapping_to_canonical"][1] = True
        bad["layouts"]["unity.xr.hands/1.4-enum"]["ambiguities"]["1"][
            "candidates"
        ] = ["Wrist", "BeginMarker"]
        errors = joint_ids.validate_registry(bad)
        self.assertTrue(any("bijectively" in item for item in errors))
        self.assertTrue(any("candidates must equal" in item for item in errors))

    def test_official_ambiguity_and_description_are_required(self):
        no_ambiguity = copy.deepcopy(self.raw)
        no_ambiguity["layouts"]["unity.xr.hands/1.4-enum"][
            "ambiguities"
        ].pop("1")
        errors = joint_ids.validate_registry(no_ambiguity)
        self.assertTrue(
            any("official XR Hands 1.4 layout facts" in item for item in errors)
        )
        no_description = copy.deepcopy(self.raw)
        no_description["layouts"][joint_ids.TARGET_LAYOUT].pop("description")
        errors = joint_ids.validate_registry(no_description)
        self.assertTrue(any("non-empty description" in item for item in errors))

    def test_canonical_names_and_alias_sets_are_frozen(self):
        renamed = copy.deepcopy(self.raw)
        renamed["canonical_joints"][2]["name"] = "BogusJoint"
        errors = joint_ids.validate_registry(renamed)
        self.assertTrue(any("names and order" in item for item in errors))

        extra_official_alias = copy.deepcopy(self.raw)
        official = extra_official_alias["layouts"]["unity.xr.hands/1.4-enum"]
        official["marker_aliases"]["3"] = ["BogusMarker", "ThumbMetacarpal"]
        official["ambiguities"]["3"] = {
            "candidates": ["BogusMarker", "ThumbMetacarpal"],
            "joint_context_name": "ThumbMetacarpal",
            "joint_context_status": "EXACT",
            "reason": "mutation",
        }
        errors = joint_ids.validate_registry(extra_official_alias)
        self.assertTrue(
            any("official XR Hands 1.4 layout facts" in item for item in errors)
        )

        extra_legacy_alias = copy.deepcopy(self.raw)
        legacy = extra_legacy_alias["layouts"][
            "neuralife.tracked-joint.palm-first/1"
        ]
        legacy["marker_aliases"]["3"] = ["BogusMarker", "ThumbMetacarpal"]
        legacy["ambiguities"]["3"] = {
            "candidates": ["BogusMarker", "ThumbMetacarpal"],
            "joint_context_name": "ThumbMetacarpal",
            "joint_context_status": "LOSSY",
            "reason": "mutation",
        }
        errors = joint_ids.validate_registry(extra_legacy_alias)
        self.assertTrue(any("legacy Palm-first layout" in item for item in errors))

    def test_non_string_canonical_name_returns_validation_error_not_exception(self):
        for bad_name in ({"not": "hashable"}, ["not", "hashable"]):
            mutated = copy.deepcopy(self.raw)
            mutated["canonical_joints"][2]["name"] = bad_name
            errors = joint_ids.validate_registry(mutated)
            self.assertTrue(any("unique non-empty strings" in item for item in errors))

    def test_nested_layout_type_mutations_return_errors_not_exceptions(self):
        bad_values = (None, True, 0, "", [], ["x"])
        for layout_name in self.raw["layouts"]:
            for field in ("marker_aliases", "ambiguities"):
                for bad_value in bad_values:
                    mutated = copy.deepcopy(self.raw)
                    mutated["layouts"][layout_name][field] = bad_value
                    errors = joint_ids.validate_registry(mutated)
                    self.assertTrue(errors, (layout_name, field, bad_value))
        for layout_name in self.raw["layouts"]:
            for bad_value in bad_values:
                mutated = copy.deepcopy(self.raw)
                mutated["layouts"][layout_name] = bad_value
                errors = joint_ids.validate_registry(mutated)
                self.assertTrue(errors, (layout_name, bad_value))

    def test_unverified_extra_layout_and_malformed_evidence_are_rejected(self):
        extra_layout = copy.deepcopy(self.raw)
        extra_layout["layouts"]["unverified/layout"] = copy.deepcopy(
            extra_layout["layouts"][joint_ids.TARGET_LAYOUT]
        )
        errors = joint_ids.validate_registry(extra_layout)
        self.assertTrue(any("exactly the three verified layouts" in item for item in errors))

        mutations = [
            ("kind", True),
            ("verified_claim", {"not": "text"}),
            ("path", ""),
            ("sha256", "not-a-hash"),
        ]
        for field, value in mutations:
            bad = copy.deepcopy(self.raw)
            bad["evidence"][0][field] = value
            errors = joint_ids.validate_registry(bad)
            self.assertTrue(errors, (field, value))
        for field, value in (("url", ""), ("url", 7), ("package_family", [])):
            bad = copy.deepcopy(self.raw)
            bad["evidence"][1][field] = value
            errors = joint_ids.validate_registry(bad)
            self.assertTrue(errors, (field, value))


class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = joint_ids.JointIdRegistry.load()

    def test_public_ids_are_exact_and_identity_mapped(self):
        for value in range(1, 27):
            result = self.registry.convert(
                joint_ids.TARGET_LAYOUT, value, "joint_sample"
            )
            self.assertEqual(result.status, "EXACT")
            self.assertEqual(result.target_id, value)

    def test_official_joint_context_maps_all_26_real_joints(self):
        for value in range(1, 27):
            result = self.registry.convert(
                "unity.xr.hands/1.4-enum", value, "joint_sample"
            )
            self.assertEqual(result.status, "EXACT", value)
            self.assertEqual(result.target_id, value)
        self.assertEqual(
            self.registry.convert(
                "unity.xr.hands/1.4-enum", 1, "joint_sample"
            ).joint_name,
            "Wrist",
        )
        self.assertEqual(
            self.registry.convert(
                "unity.xr.hands/1.4-enum", 2, "joint_sample"
            ).joint_name,
            "Palm",
        )

    def test_official_bare_one_is_ambiguous_but_name_resolves_marker(self):
        bare = self.registry.convert("unity.xr.hands/1.4-enum", 1)
        self.assertEqual(bare.status, "AMBIGUOUS")
        self.assertEqual(set(bare.candidates), {"BeginMarker", "Wrist"})
        wrist = self.registry.convert(
            "unity.xr.hands/1.4-enum", 1, source_name="Wrist"
        )
        self.assertEqual((wrist.status, wrist.joint_name), ("EXACT", "Wrist"))
        marker = self.registry.convert(
            "unity.xr.hands/1.4-enum", 1, source_name="BeginMarker"
        )
        self.assertEqual(marker.status, "REJECTED")

    def test_legacy_swaps_only_palm_and_wrist(self):
        expected = {1: (2, "Palm"), 2: (1, "Wrist")}
        for value in range(1, 26):
            result = self.registry.convert(
                "neuralife.tracked-joint.palm-first/1",
                value,
                "joint_sample",
            )
            self.assertEqual(result.status, "EXACT", value)
            target = expected.get(
                value, (value, self.registry.joint_name_by_id[value])
            )
            self.assertEqual((result.target_id, result.joint_name), target)

    def test_legacy_26_is_ambiguous_or_explicitly_lossy_never_silent(self):
        layout = "neuralife.tracked-joint.palm-first/1"
        bare = self.registry.convert(layout, 26)
        self.assertEqual(bare.status, "AMBIGUOUS")
        self.assertIsNone(bare.target_id)
        sample = self.registry.convert(layout, 26, "joint_sample")
        self.assertEqual(
            (sample.status, sample.target_id, sample.joint_name),
            ("LOSSY", 26, "LittleTip"),
        )
        self.assertTrue(sample.assumptions)
        named = self.registry.convert(layout, 26, source_name="LittleTip")
        self.assertEqual(named.status, "EXACT")
        marker = self.registry.convert(layout, 26, source_name="EndMarker")
        self.assertEqual(marker.status, "REJECTED")

    def test_sentinels_unknown_versions_types_and_names_reject(self):
        cases = [
            self.registry.convert("unity.xr.hands/1.4-enum", 0),
            self.registry.convert("unity.xr.hands/1.4-enum", 27),
            self.registry.convert("unity.xr.hands/1.4-enum", -1),
            self.registry.convert("unity.xr.hands/1.4-enum", 28),
            self.registry.convert("unknown/layout", 1),
            self.registry.convert(joint_ids.TARGET_LAYOUT, True),
            self.registry.convert(
                joint_ids.TARGET_LAYOUT, 1, source_name="Palm"
            ),
            self.registry.convert([], 1),
            self.registry.convert({}, 1),
            self.registry.convert(joint_ids.TARGET_LAYOUT, 1, source_name=[]),
            self.registry.convert(joint_ids.TARGET_LAYOUT, 1, source_name={}),
        ]
        self.assertTrue(all(item.status == "REJECTED" for item in cases))

    def test_full_integer_sweep_contains_no_silent_legacy_26(self):
        layout = "neuralife.tracked-joint.palm-first/1"
        results = {
            value: self.registry.convert(layout, value)
            for value in range(-2, 31)
        }
        self.assertEqual(results[26].status, "AMBIGUOUS")
        for value, result in results.items():
            if value == 26:
                continue
            if 1 <= value <= 25:
                self.assertEqual(result.status, "EXACT")
            else:
                self.assertEqual(result.status, "REJECTED")


CLEAN_CSHARP = """
public enum TrackedJoint {
    Invalid = 0, BeginMarker = 1, Wrist = BeginMarker, Palm,
    ThumbMetacarpal, ThumbProximal, ThumbDistal, ThumbTip,
    IndexMetacarpal, IndexProximal, IndexIntermediate, IndexDistal, IndexTip,
    MiddleMetacarpal, MiddleProximal, MiddleIntermediate, MiddleDistal, MiddleTip,
    RingMetacarpal, RingProximal, RingIntermediate, RingDistal, RingTip,
    LittleMetacarpal, LittleProximal, LittleIntermediate, LittleDistal, LittleTip,
    EndMarker
}
public static class Storage { public const int JointCount = 27; }
"""


class CSharpAuditTests(unittest.TestCase):
    def audit(self, source):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Mirror.cs"
            path.write_text(source, encoding="utf-8")
            return joint_ids.audit_csharp_mirror(path)

    def test_official_shape_with_external_count_passes(self):
        result = self.audit(CLEAN_CSHARP)
        self.assertEqual(result["decision"], "ACCEPT", result["issues"])

    def test_joint_count_alias_and_missing_beginmarker_fail(self):
        aliased = CLEAN_CSHARP.replace(
            "BeginMarker = 1, Wrist = BeginMarker, ", "Wrist = 1, "
        ).replace(
            "EndMarker\n}", "EndMarker, JointCount = 27\n}"
        ).replace(
            "public static class Storage { public const int JointCount = 27; }",
            "",
        )
        result = self.audit(aliased)
        codes = {item["code"] for item in result["issues"]}
        self.assertEqual(result["decision"], "REWORK")
        self.assertIn("ID_VALUE", codes)
        self.assertIn("ENUM_ALIAS", codes)
        self.assertIn("COUNT_IN_ENUM", codes)
        self.assertIn("COUNT_CONST_MISSING", codes)

    def test_all_joint_names_values_and_declaration_order_are_checked(self):
        swapped_values = CLEAN_CSHARP.replace(
            "ThumbMetacarpal, ThumbProximal,",
            "ThumbProximal = 3, ThumbMetacarpal = 4,",
        )
        result = self.audit(swapped_values)
        codes = {item["code"] for item in result["issues"]}
        self.assertIn("ID_VALUE", codes)
        self.assertIn("ENUM_SEQUENCE", codes)

        reversed_alias = CLEAN_CSHARP.replace(
            "BeginMarker = 1, Wrist = BeginMarker,",
            "Wrist = 1, BeginMarker = Wrist,",
        )
        result = self.audit(reversed_alias)
        self.assertIn(
            "ENUM_SEQUENCE", {item["code"] for item in result["issues"]}
        )

    def test_string_literal_cannot_fake_external_count_constant(self):
        bait = CLEAN_CSHARP.replace(
            "public static class Storage { public const int JointCount = 27; }",
            'public static class Storage { public string Text = "const int JointCount = 27"; }',
        )
        result = self.audit(bait)
        self.assertIn(
            "COUNT_CONST_MISSING",
            {item["code"] for item in result["issues"]},
        )

    def test_method_local_count_constant_cannot_satisfy_storage_contract(self):
        bait = CLEAN_CSHARP.replace(
            "public static class Storage { public const int JointCount = 27; }",
            "public static class Storage { public static void M() { const int JointCount = 27; } }",
        )
        result = self.audit(bait)
        self.assertIn(
            "COUNT_CONST_MISSING",
            {item["code"] for item in result["issues"]},
        )

    def test_underlying_int_enum_and_hex_literals_are_supported(self):
        source = CLEAN_CSHARP.replace(
            "enum TrackedJoint {", "enum TrackedJoint : int {"
        ).replace(
            "Invalid = 0, BeginMarker = 1,",
            "Invalid = 0x0, BeginMarker = 0x1,",
        )
        result = self.audit(source)
        self.assertEqual(result["decision"], "ACCEPT", result["issues"])

    def test_cli_invalid_registry_returns_structured_error(self):
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        raw["layouts"][joint_ids.TARGET_LAYOUT].pop("description")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            run = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--registry",
                    str(path),
                    "validate",
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertEqual(run.returncode, 5)
        self.assertEqual(json.loads(run.stdout)["status"], "INVALID_REGISTRY")


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_validate_and_status_exit_codes(self):
        valid = self.run_cli("validate")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout)["status"], "VALID")
        exact = self.run_cli(
            "convert",
            "--source-layout",
            "unity.xr.hands/1.4-enum",
            "--source-id",
            "2",
            "--context",
            "joint_sample",
        )
        self.assertEqual(exact.returncode, 0)
        lossy = self.run_cli(
            "convert",
            "--source-layout",
            "neuralife.tracked-joint.palm-first/1",
            "--source-id",
            "26",
            "--context",
            "joint_sample",
        )
        self.assertEqual(lossy.returncode, 4)
        ambiguous = self.run_cli(
            "convert",
            "--source-layout",
            "neuralife.tracked-joint.palm-first/1",
            "--source-id",
            "26",
        )
        self.assertEqual(ambiguous.returncode, 3)
        rejected = self.run_cli(
            "convert",
            "--source-layout",
            "unity.xr.hands/1.4-enum",
            "--source-id",
            "27",
        )
        self.assertEqual(rejected.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
