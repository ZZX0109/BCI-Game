"""Targeted tests for the DS-H02-110 Elena thumb opposition adapter."""

from __future__ import annotations

import csv
import json
import math
import os
import unittest
from pathlib import Path

from research.virtual_hand import thumb_opposition_reference as opposition


def _asset_root():
    configured = os.environ.get("NEURALIFE_ELENA_EXPORT_ROOT")
    if configured:
        return Path(configured)
    repo_root = Path(__file__).resolve().parents[2]
    candidate = (repo_root.parents[1] / "VH72-dev-20261201" /
                 "codex-elena-skeleton-export-r15" / "Assets" /
                 "VirtualHand" / "Exports" / "ElenaSkeleton")
    return candidate


ASSET_ROOT = _asset_root()
HAS_PINNED_ASSET = ASSET_ROOT.is_dir()


@unittest.skipUnless(HAS_PINNED_ASSET, "set NEURALIFE_ELENA_EXPORT_ROOT for pinned-asset integration checks")
class PinnedElenaIntegrationTests(unittest.TestCase):
    def test_both_assets_load_and_reconstruct_bind_pose(self):
        hands = opposition.load_pinned_hands(ASSET_ROOT)
        self.assertEqual(set(hands), {"Left", "Right"})
        for side, hand in hands.items():
            self.assertEqual(hand.side, side)
            fk = hand.fk(hand.neutral_pose_rad)
            for joint_id, expected in hand.neutral_positions_m.items():
                actual = fk.position(joint_id)
                self.assertLess(opposition._distance(actual, expected), 1e-7)

    def test_all_eight_real_tip_targets_are_evaluated_and_geometrically_refused(self):
        result = opposition.ThumbOppositionReference(ASSET_ROOT).run()
        self.assertEqual(result["measurement_level"], "SOFTWARE_REFERENCE")
        self.assertEqual(set(result["hands"]), {"Left", "Right"})
        for side in ("Left", "Right"):
            hand = result["hands"][side]
            self.assertEqual(set(hand["target_results"]), {"Index", "Middle", "Ring", "Little"})
            for target in hand["target_results"].values():
                self.assertFalse(target["reachable"])
                self.assertEqual(target["refusal"], "UNREACHABLE_TARGET")
                self.assertTrue(target["certified_unreachable"])
                self.assertGreater(target["wrist_to_target_distance_m"], target["thumb_reach_bound_m"])
                self.assertGreater(target["final_separation_m"], opposition.TARGET_TOLERANCE_M)
                self.assertEqual(target["max_non_target_fingertip_displacement_m"], 0.0)
            transitions = hand["continuous_switching"]["transitions"]
            self.assertEqual(len(transitions), 3)
            self.assertTrue(all(not t["valid"] and not t["samples"] for t in transitions))

    def test_fk_generated_reachable_control_produces_a_bounded_thumb_command(self):
        hands = opposition.load_pinned_hands(ASSET_ROOT)
        for side, hand in hands.items():
            with self.subTest(side=side):
                # A reproducible solver positive control, distinct from the four actual
                # fingertip targets, all of which are outside this rig's thumb reach.
                target_params = [0.15] * len(hand.model.dof_specs)
                target = hand.fk(target_params).position("ThumbTip")
                result = opposition.solve_thumb_target(
                    hand, target, initial_params_rad=hand.neutral_pose_rad)
                self.assertTrue(result["reachable"])
                self.assertLessEqual(result["final_separation_m"],
                                     opposition.TARGET_TOLERANCE_M)
                self.assertIsNotNone(result["joint_command_rad"])
                self.assertIsNone(result["best_effort_candidate_rad_not_for_control"])
                self.assertEqual(result["joint_limit_violations"], [])

    def test_same_input_emits_byte_identical_json(self):
        first = opposition.ThumbOppositionReference(ASSET_ROOT).run()
        second = opposition.ThumbOppositionReference(ASSET_ROOT).run()
        a = json.dumps(first, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        b = json.dumps(second, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        self.assertEqual(a.encode("utf-8"), b.encode("utf-8"))

    def test_declared_joint_limit_override_is_applied_to_both_hands(self):
        override = {"ThumbMetacarpal.flex": [0.0, math.radians(75.0)]}
        hands = opposition.load_pinned_hands(ASSET_ROOT, joint_limits_rad=override)
        for hand in hands.values():
            index = next(i for i, s in enumerate(hand.model.dof_specs)
                         if s.name == "ThumbMetacarpal.flex")
            self.assertAlmostEqual(hand.joint_limits_rad[index][1], math.radians(75.0))

    def test_q_and_minus_q_exports_produce_the_same_wrist_local_geometry(self):
        hands = opposition.load_pinned_hands(ASSET_ROOT)
        skeleton = json.loads((ASSET_ROOT / "Elena_Left_Skeleton.json").read_text(encoding="utf-8"))
        for bone in skeleton["bones"]:
            bone["WorldRotation"] = [-float(v) for v in bone["WorldRotation"]]
        with (ASSET_ROOT / "Elena_Rig_Mapping.csv").open(newline="", encoding="utf-8-sig") as stream:
            rows = list(csv.DictReader(stream))
        mirrored_sign = opposition._build_hand_model(
            "Left", skeleton, rows, hands["Left"].asset_sha256)
        for joint_id, point in hands["Left"].neutral_positions_m.items():
            for a, b in zip(point, mirrored_sign.neutral_positions_m[joint_id]):
                self.assertAlmostEqual(a, b, places=12)


class RefusalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAS_PINNED_ASSET:
            raise unittest.SkipTest("pinned Elena export unavailable")
        root = ASSET_ROOT
        cls.skeleton = json.loads((root / "Elena_Left_Skeleton.json").read_text(encoding="utf-8"))
        with (root / "Elena_Rig_Mapping.csv").open(newline="", encoding="utf-8-sig") as stream:
            cls.rows = list(csv.DictReader(stream))
        cls.hashes = dict(opposition.EXPECTED_EXPORT_SHA256)

    def test_missing_thumb_tip_mapping_is_refused(self):
        rows = [r for r in self.rows if not (r["HandSide"] == "Left" and r["JointId"] == "6:ThumbTip")]
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition._build_hand_model("Left", self.skeleton, rows, self.hashes)
        self.assertEqual(caught.exception.code, "UNMAPPED_JOINT")

    def test_ambiguous_tip_mapping_is_refused(self):
        rows = list(self.rows)
        tip = next(dict(r) for r in rows if r["HandSide"] == "Left" and r["JointId"] == "6:ThumbTip")
        wrong = next(r for r in rows if r["HandSide"] == "Left" and r["JointId"] == "11:IndexTip")
        tip["BonePath"] = wrong["BonePath"]
        tip["ParentPath"] = wrong["ParentPath"]
        rows.append(tip)
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition._build_hand_model("Left", self.skeleton, rows, self.hashes)
        self.assertEqual(caught.exception.code, "AMBIGUOUS_JOINT_MAPPING")

    def test_zero_norm_asset_quaternion_is_refused(self):
        skeleton = json.loads(json.dumps(self.skeleton))
        wrist_path = next(r["BonePath"] for r in self.rows
                          if r["HandSide"] == "Left" and r["JointId"] == "1:Wrist")
        next(b for b in skeleton["bones"] if b["FullPath"] == wrist_path)["WorldRotation"] = [0, 0, 0, 0]
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition._build_hand_model("Left", skeleton, self.rows, self.hashes)
        self.assertEqual(caught.exception.code, "INVALID_QUATERNION")

    def test_nonfinite_neutral_pose_is_refused(self):
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition._build_hand_model(
                "Left", self.skeleton, self.rows, self.hashes,
                neutral_pose_rad={"ThumbMetacarpal.flex": float("nan")},
            )
        self.assertEqual(caught.exception.code, "NONFINITE_NEUTRAL_POSE")

    def test_invalid_joint_limit_is_refused(self):
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition._build_hand_model(
                "Left", self.skeleton, self.rows, self.hashes,
                joint_limits_rad={"ThumbMetacarpal.flex": [1.0, -1.0]},
            )
        self.assertEqual(caught.exception.code, "INVALID_JOINT_LIMIT")

    def test_nonfinite_target_is_refused(self):
        hand = opposition.load_pinned_hands(ASSET_ROOT)["Left"]
        with self.assertRaises(opposition.ReferenceRefusal) as caught:
            opposition.solve_thumb_target(hand, (0.0, float("inf"), 0.0))
        self.assertEqual(caught.exception.code, "INVALID_TARGET")

    def test_malformed_target_types_and_shapes_are_typed_refusals(self):
        hand = opposition.load_pinned_hands(ASSET_ROOT)["Left"]
        for target in (None, (True, 0.0, 0.0), ("0.0", 0.0, 0.0),
                       (0.0, 0.0), (0.0, 0.0, 0.0, 0.0)):
            with self.subTest(target=target):
                with self.assertRaises(opposition.ReferenceRefusal) as caught:
                    opposition.solve_thumb_target(hand, target)
                self.assertEqual(caught.exception.code, "INVALID_TARGET")

    def test_unity_xyzw_is_converted_to_reference_kinematics_wxyz(self):
        s = math.sqrt(0.5)
        unity_z_90_xyzw = (0.0, 0.0, s, s)
        internal = opposition._quat(unity_z_90_xyzw, "test")
        rotated = opposition.rk.quat_rotate(internal, (1.0, 0.0, 0.0))
        self.assertAlmostEqual(rotated[0], 0.0, places=12)
        self.assertAlmostEqual(rotated[1], 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
