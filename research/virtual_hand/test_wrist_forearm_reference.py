"""Targeted wrist/forearm quaternion reference tests for DS-H06-110."""

from __future__ import annotations

import math
import unittest

from research.virtual_hand import wrist_forearm_reference as wf


class WristForearmReferenceTests(unittest.TestCase):
    def setUp(self):
        self.oracle = wf.WristForearmReference.laboratory_default()

    def _frame_for(self, side, source="REPLAY", timestamp=1.0, pronation=0.0,
                   flexion=0.0, deviation=0.0, epoch=1, revision=1):
        calibration = self.oracle.calibrations[side]
        wrist_wxyz, forearm_wxyz = wf._quaternion_for_angles(
            calibration, pronation, flexion, deviation)
        frame = wf._sample_frame(side, source, "fixture", timestamp, wrist_wxyz,
                                 epoch=epoch, revision=revision)
        forearm = wf._forearm_reference_for_frame(frame, wf._to_xyzw(forearm_wxyz))
        return frame, forearm

    def test_both_sides_compose_decompose_three_anatomical_components(self):
        values = {"forearm_pronation": math.radians(20),
                  "wrist_flexion": math.radians(15),
                  "wrist_deviation": math.radians(-10)}
        for side in ("Left", "Right"):
            frame, forearm = self._frame_for(
                side, pronation=values["forearm_pronation"],
                flexion=values["wrist_flexion"], deviation=values["wrist_deviation"])
            result = self.oracle.analyze(frame, forearm)
            self.assertEqual(result["status"], "VALID")
            self.assertEqual(result["forearm_reference"]["source_id"], frame["source_id"])
            self.assertEqual(result["forearm_reference"]["source_epoch"], frame["epoch"])
            self.assertEqual(result["forearm_reference"]["revision"], frame["revision"])
            for name, expected in values.items():
                self.assertAlmostEqual(result["components_rad"][name], expected, places=12)
            self.assertLessEqual(result["residual_angles_rad"]["spatial_composition"], 1e-6)
            self.assertLessEqual(result["residual_angles_rad"]["wrist_component_fit"], 1e-6)

    def test_unity_xyzw_boundary_converts_to_reference_wxyz(self):
        s = math.sqrt(0.5)
        q_wxyz = wf._quaternion((0.0, 0.0, s, s), "z90_xyzw")
        rotated = wf.rk.quat_rotate(q_wxyz, (1.0, 0.0, 0.0))
        self.assertAlmostEqual(rotated[0], 0.0, places=12)
        self.assertAlmostEqual(rotated[1], 1.0, places=12)
        self.assertAlmostEqual(rotated[2], 0.0, places=12)

    def test_q_and_minus_q_are_equivalent_as_whole_rotations(self):
        frame, forearm = self._frame_for(
            "Left", pronation=0.3, flexion=-0.2, deviation=0.15)
        negated_frame = dict(frame)
        negated_frame["wrist_rotation_xyzw"] = tuple(-v for v in frame["wrist_rotation_xyzw"])
        negated_forearm = dict(forearm)
        negated_forearm["rotation_xyzw"] = tuple(-v for v in forearm["rotation_xyzw"])
        a = self.oracle.analyze(frame, forearm)
        b = self.oracle.analyze(negated_frame, negated_forearm)
        for name in wf.ANGLE_NAMES:
            self.assertAlmostEqual(a["components_rad"][name], b["components_rad"][name], places=12)
        self.assertAlmostEqual(a["residual_angles_rad"]["spatial_composition"],
                               b["residual_angles_rad"]["spatial_composition"], places=12)

    def test_public_swing_twist_accepts_xyzw_and_roundtrips(self):
        s = math.sin(math.pi / 4.0)
        q_xyzw = (0.0, 0.0, s, s)
        swing_xyzw, twist_xyzw, error = wf.swing_twist(q_xyzw, (0.0, 0.0, 1.0))
        self.assertLessEqual(error, 1e-12)
        self.assertAlmostEqual(wf._geodesic_error_rad(
            wf._quaternion(q_xyzw, "q"), wf._quaternion(twist_xyzw, "twist")), 0.0, places=12)
        self.assertAlmostEqual(wf._geodesic_error_rad(
            wf._quaternion(swing_xyzw, "swing"), wf.rk.IDENTITY_QUAT), 0.0, places=12)

    def test_missing_forearm_is_estimated_and_never_marked_measured(self):
        frame, _ = self._frame_for("Right", source="MANUAL", pronation=math.radians(15))
        result = self.oracle.analyze(frame)
        self.assertEqual(result["status"], "VALID")
        self.assertEqual(result["forearm_reference"]["present"], False)
        self.assertEqual(result["forearm_reference"]["pronation_provenance"],
                         "SOFTWARE_REFERENCE_ESTIMATE")
        self.assertTrue(all(v == "SOFTWARE_REFERENCE_ESTIMATE_FROM_WRIST_ONLY"
                            for v in result["component_provenance"].values()))
        self.assertAlmostEqual(result["components_rad"]["forearm_pronation"], math.radians(15), places=12)

    def test_timestamp_mismatch_refuses_forearm_pair(self):
        frame, forearm = self._frame_for("Left", pronation=0.1)
        forearm["timestamp_s"] += 0.01
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame, forearm)
        self.assertEqual(caught.exception.code, "FOREARM_TIME_MISMATCH")

    def test_forearm_identity_mismatches_refuse_even_when_timestamp_matches(self):
        frame, forearm = self._frame_for("Left", pronation=0.1)
        cases = (
            ("side", "Right", "FOREARM_SIDE_MISMATCH"),
            ("source", "DEVICE", "FOREARM_SOURCE_MISMATCH"),
            ("source_id", "another-stream", "FOREARM_SOURCE_ID_MISMATCH"),
            ("epoch", frame["epoch"] + 1, "FOREARM_EPOCH_MISMATCH"),
            ("revision", frame["revision"] + 1, "FOREARM_REVISION_MISMATCH"),
        )
        for field, value, expected_code in cases:
            with self.subTest(field=field):
                mismatched = dict(forearm)
                mismatched[field] = value
                with self.assertRaises(wf.WristRefusal) as caught:
                    self.oracle.analyze(frame, mismatched)
                self.assertEqual(caught.exception.code, expected_code)

    def test_forearm_identity_is_required(self):
        frame, forearm = self._frame_for("Right", pronation=0.1)
        del forearm["source_id"]
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame, forearm)
        self.assertEqual(caught.exception.code, "MISSING_FOREARM_METADATA")

    def test_zero_quaternion_and_nonfinite_frame_are_refused(self):
        frame, forearm = self._frame_for("Left")
        frame["wrist_rotation_xyzw"] = (0.0, 0.0, 0.0, 0.0)
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame, forearm)
        self.assertEqual(caught.exception.code, "INVALID_QUATERNION")
        frame, _ = self._frame_for("Left")
        frame["timestamp_s"] = float("nan")
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame)
        self.assertEqual(caught.exception.code, "NONFINITE_VALUE")

    def test_numeric_strings_are_refused_for_timestamp_and_vector_fields(self):
        frame, _ = self._frame_for("Left")
        frame["timestamp_s"] = "1.5"
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame)
        self.assertEqual(caught.exception.code, "INVALID_NUMBER")

        frame, _ = self._frame_for("Left")
        frame["wrist_position_m"] = (0.1, "0.2", 0.3)
        with self.assertRaises(wf.WristRefusal) as caught:
            self.oracle.analyze(frame)
        self.assertEqual(caught.exception.code, "INVALID_NUMBER")

    def test_singular_twist_axis_is_refused(self):
        q_180_x_xyzw = (1.0, 0.0, 0.0, 0.0)
        with self.assertRaises(wf.WristRefusal) as caught:
            wf.swing_twist(q_180_x_xyzw, (0.0, 1.0, 0.0), "singular_fixture")
        self.assertEqual(caught.exception.code, "SINGULAR_SWING_TWIST")

    def test_rom_limit_violation_refuses_without_clamping(self):
        calibrations = wf.laboratory_default_calibrations()
        calibrations["Left"]["rom_limits_rad"] = {"wrist_flexion": [-0.1, 0.1]}
        oracle = wf.WristForearmReference(calibrations)
        cal = oracle.calibrations["Left"]
        wrist_q, forearm_q = wf._quaternion_for_angles(cal, 0.0, 0.2, 0.0)
        frame = wf._sample_frame("Left", "REPLAY", "limit", 0.0, wrist_q)
        result = oracle.analyze(
            frame, wf._forearm_reference_for_frame(frame, wf._to_xyzw(forearm_q)))
        self.assertEqual(result["status"], "REFUSED")
        self.assertEqual(result["invalid_reason"], "JOINT_LIMIT_EXCEEDED")
        self.assertAlmostEqual(result["components_rad"]["wrist_flexion"], 0.2, places=12)
        self.assertEqual(len(result["joint_limit_violations"]), 1)

    def test_nonorthogonal_wrist_axes_are_refused(self):
        calibrations = wf.laboratory_default_calibrations()
        calibrations["Right"]["wrist_deviation_axis_local"] = (-1.0, 0.0, 0.0)
        with self.assertRaises(wf.WristRefusal) as caught:
            wf.WristForearmReference(calibrations)
        self.assertEqual(caught.exception.code, "INVALID_AXIS_CONFIGURATION")

    def test_neutral_reset_is_per_side_and_source_switch_metadata_is_preserved(self):
        left_cal = self.oracle.calibrations["Left"]
        reset_f = wf._multiply(left_cal.neutral_forearm_rotation_wxyz,
                               wf._axis_angle(left_cal.forearm_long_axis_local, 0.1))
        reset_w = wf._multiply(reset_f,
                               wf._multiply(wf._inverse(left_cal.neutral_forearm_rotation_wxyz),
                                            left_cal.neutral_wrist_rotation_wxyz))
        self.oracle.reset_neutral("Left", wf._to_xyzw(reset_f), wf._to_xyzw(reset_w))
        left = wf._sample_frame("Left", "INFERENCE", "switch", 3.0, reset_w, epoch=4, revision=1)
        left_result = self.oracle.analyze(
            left, wf._forearm_reference_for_frame(left, wf._to_xyzw(reset_f)))
        self.assertEqual(left_result["source_tag"], "INFERENCE")
        self.assertEqual(left_result["source_epoch"], 4)
        for value in left_result["components_rad"].values():
            self.assertAlmostEqual(value, 0.0, places=12)

        right, right_f = self._frame_for("Right", source="MANUAL")
        right_result = self.oracle.analyze(right, right_f)
        for value in right_result["components_rad"].values():
            self.assertAlmostEqual(value, 0.0, places=12)

    def test_unity_authorized_frame_fields_and_vector_objects_are_accepted(self):
        qz = (0.0, 0.0, math.sin(math.pi / 4.0), math.cos(math.pi / 4.0))
        frame = {
            "Side": 1,
            "Source": 3,
            "SourceId": "authorized-device-lane",
            "Epoch": 2,
            "Revision": 5,
            "TimestampS": 1.5,
            "HasWrist": True,
            "WristPositionM": {"x": 0.1, "y": 0.2, "z": 0.3},
            "WristRotationXyzw": {"x": qz[0], "y": qz[1], "z": qz[2], "w": qz[3]},
        }
        result = self.oracle.analyze(frame)
        self.assertEqual(result["side"], "Left")
        self.assertEqual(result["source_tag"], "DEVICE")
        self.assertEqual(result["spatial_wrist_pose"]["position_m"], (0.1, 0.2, 0.3))

    def test_twenty_control_array_does_not_change_wrist_decomposition(self):
        frame, forearm = self._frame_for("Right", pronation=0.2, flexion=-0.1, deviation=0.08)
        a = self.oracle.analyze(frame, forearm)
        changed = dict(frame)
        changed["controls20"] = [float(i) for i in range(20)]
        b = self.oracle.analyze(changed, forearm)
        self.assertEqual(a["components_rad"], b["components_rad"])
        self.assertEqual(a["spatial_wrist_pose"]["position_m"], b["spatial_wrist_pose"]["position_m"])


if __name__ == "__main__":
    unittest.main()
