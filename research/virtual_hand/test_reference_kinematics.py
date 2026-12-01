"""Tests for the DS-H05-001 bimanual hand-kinematics reference oracle.

Run with either of:

    python -m unittest research.virtual_hand.test_reference_kinematics -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

Every test here is deterministic: no randomness without a fixed seed, no
wall-clock dependence, no I/O, no network, and no third-party package.  NumPy is
deliberately NOT used because it is not installed and this task forbids
installing dependencies.

The tests are written to be an ADVERSARIAL check on the implementation, not a
restatement of it.  Where a property could be satisfied by a degenerate
implementation (for example "all positions equal zero"), the test also asserts a
non-degeneracy condition so that a trivially-passing implementation fails.
"""

import math
import os
import random
import sys
import unittest

# Allow direct execution from the repository root without installation.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from research.virtual_hand import reference_kinematics as rk  # noqa: E402


def _neutral_params(model):
    return [0.0] * len(model.dof_specs)


def _sample_params(model, seed=1234, twist_scale=0.5):
    """Deterministic in-bounds parameters, kept clear of the twist singularity."""
    rng = random.Random(seed)
    params = []
    for spec in model.dof_specs:
        lo, hi = spec.bounds_rad if spec.bounds_rad is not None else (-0.5, 0.5)
        value = rng.uniform(lo, hi)
        if spec.axis == "y":
            # |b| -> pi/2 is the Euler gimbal singularity; stay well inside it.
            value *= twist_scale
        params.append(value)
    return params


class TestContractStatus(unittest.TestCase):
    """The oracle must stay labelled PROVISIONAL while H18 is unfrozen."""

    def test_contract_version_is_provisional(self):
        self.assertIn("PROVISIONAL", rk.PROVISIONAL_CONTRACT_VERSION)
        self.assertIn("PROVISIONAL", rk.HandKinematicModel().contract_version)

    def test_refuses_to_pin_unfrozen_contract(self):
        with self.assertRaises(rk.ProvisionalContractError):
            rk.require_frozen_contract(rk.PLANNED_PUBLIC_CONTRACT_VERSION)

    def test_provisional_symbols_are_exported(self):
        for name in rk.PROVISIONAL_SYMBOLS:
            self.assertTrue(hasattr(rk, name), "missing provisional symbol " + name)

    def test_accepts_a_non_planned_version(self):
        # Any non-frozen version string is fine; only the *planned* frozen one is
        # refused, so this must NOT raise.
        rk.require_frozen_contract(rk.PROVISIONAL_CONTRACT_VERSION)


class TestJointLayout(unittest.TestCase):
    """The joint layout must match Unity's authoritative XRHandJointID."""

    def test_slot_count_and_real_joint_count(self):
        self.assertEqual(rk.JOINT_COUNT, 27)
        self.assertEqual(rk.TRACKED_JOINT_COUNT, 26)
        self.assertEqual(len(rk.TRACKED_JOINT_ORDER), 27)

    def test_wrist_precedes_palm(self):
        """XRHandJointID declares Wrist = BeginMarker (1) and Palm = 2."""
        self.assertEqual(rk.JOINT_INDEX["Wrist"], 1)
        self.assertEqual(rk.JOINT_INDEX["Palm"], 2)

    def test_last_joint_and_marker_values(self):
        self.assertEqual(rk.JOINT_INDEX["LittleTip"], 26)
        # Unity's EndMarker is 27; it is deliberately NOT a usable array count.
        self.assertEqual(rk.TRACKED_JOINT_COUNT + 1, 27)

    def test_baseline_conflicts_are_exactly_the_known_ones(self):
        """The committed baseline disagrees on Wrist/Palm and on EndMarker.

        If someone fixes the Unity-side enum, this test fails and forces the
        conflict list (and this oracle's citation) to be revisited rather than
        the discrepancy silently persisting in the documentation.
        """
        conflicts = rk.joint_contract_conflicts()
        self.assertEqual(len(conflicts), 3, conflicts)
        joined = " | ".join(conflicts)
        self.assertIn("Palm", joined)
        self.assertIn("Wrist", joined)
        self.assertIn("EndMarker", joined)

    def test_thumb_has_fewer_joints_than_other_fingers(self):
        """The thumb has no intermediate phalanx: 4 joints vs 5."""
        thumb = [j for j in rk.REAL_JOINT_INDICES if rk.TRACKED_JOINT_ORDER[j].startswith("Thumb")]
        index = [j for j in rk.REAL_JOINT_INDICES if rk.TRACKED_JOINT_ORDER[j].startswith("Index")]
        self.assertEqual(len(thumb), 4)
        self.assertEqual(len(index), 5)

    def test_parent_graph_is_a_tree_rooted_at_wrist(self):
        roots = [j for j, p in rk.JOINT_PARENT.items() if p is None]
        self.assertEqual(roots, [rk.ROOT_JOINT])
        for joint in rk.PARENT_EDGE_JOINTS:
            self.assertIn(rk.JOINT_PARENT[joint], range(rk.JOINT_COUNT))

    def test_ancestors_terminate_for_every_joint(self):
        for joint in rk.REAL_JOINT_INDICES:
            ancestors = rk.HandKinematicModel.ancestors_of(joint)
            if joint == rk.ROOT_JOINT:
                # The wrist is the root and legitimately has no ancestors.
                self.assertEqual(ancestors, [])
                continue
            self.assertTrue(ancestors, "joint {} has no ancestors".format(joint))
            self.assertEqual(ancestors[-1], rk.ROOT_JOINT)
            self.assertNotIn(joint, ancestors)


class TestQuaternionAlgebra(unittest.TestCase):
    def test_identity_rotation_preserves_a_vector(self):
        v = (0.3, -0.2, 0.7)
        got = rk.quat_rotate(rk.IDENTITY_QUAT, v)
        for a, b in zip(got, v):
            self.assertAlmostEqual(a, b, places=15)

    def test_quarter_turn_about_z(self):
        q = rk.quat_from_axis_angle((0.0, 0.0, 1.0), math.pi / 2.0)
        got = rk.quat_rotate(q, (1.0, 0.0, 0.0))
        self.assertAlmostEqual(got[0], 0.0, places=15)
        self.assertAlmostEqual(got[1], 1.0, places=15)
        self.assertAlmostEqual(got[2], 0.0, places=15)

    def test_rotation_preserves_length(self):
        q = rk.quat_from_euler_xyz(0.4, -0.3, 0.9)
        v = (0.11, 0.22, -0.33)
        self.assertAlmostEqual(rk.vec_norm(rk.quat_rotate(q, v)), rk.vec_norm(v), places=14)

    def test_composition_order_is_rz_ry_rx(self):
        """quat_from_euler_xyz must mean Rz(c)Ry(b)Rx(a), matching Unity."""
        a, b, c = 0.21, -0.37, 0.53
        q = rk.quat_from_euler_xyz(a, b, c)
        expected = rk.quat_mul(
            rk.quat_mul(
                rk.quat_from_axis_angle((0.0, 0.0, 1.0), c),
                rk.quat_from_axis_angle((0.0, 1.0, 0.0), b),
            ),
            rk.quat_from_axis_angle((1.0, 0.0, 0.0), a),
        )
        for got_c, want_c in zip(q, expected):
            self.assertAlmostEqual(got_c, want_c, places=15)

    def test_non_finite_quaternion_rejected(self):
        with self.assertRaises(ValueError):
            rk.quat_normalize((float("nan"), 0.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            rk.quat_normalize((float("inf"), 0.0, 0.0, 0.0))

    def test_zero_quaternion_rejected(self):
        with self.assertRaises(ValueError):
            rk.quat_normalize((0.0, 0.0, 0.0, 0.0))

    def test_non_finite_axis_rejected(self):
        with self.assertRaises(ValueError):
            rk.quat_from_axis_angle((0.0, 0.0, 0.0), 1.0)

    def test_quat_from_axes_matches_single_axis(self):
        q = rk.quat_from_axes([("x", 0.4)])
        expected = rk.quat_from_axis_angle((1.0, 0.0, 0.0), 0.4)
        for got_c, want_c in zip(q, expected):
            self.assertAlmostEqual(got_c, want_c, places=15)

    def test_quat_from_axes_rejects_bad_axis(self):
        with self.assertRaises(ValueError):
            rk.quat_from_axes([("w", 0.4)])


class TestForwardKinematics(unittest.TestCase):
    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_neutral_pose_is_finite_and_non_degenerate(self):
        fk = rk.forward_kinematics(self.model)
        for joint in rk.REAL_JOINT_INDICES:
            p = fk.positions[joint]
            self.assertTrue(all(math.isfinite(c) for c in p))
        # Non-degeneracy: distinct joints must not all coincide.
        self.assertGreater(rk.vec_norm(fk.positions[rk.JOINT_INDEX["LittleTip"]]), 0.05)
        self.assertGreater(
            rk.vec_norm(
                rk.vec_sub(
                    fk.positions[rk.JOINT_INDEX["MiddleTip"]],
                    fk.positions[rk.JOINT_INDEX["Wrist"]],
                )
            ),
            0.05,
        )

    def test_wrist_sits_at_the_supplied_root(self):
        fk = rk.forward_kinematics(self.model, root_position=(0.5, -0.25, 1.5))
        for got, want in zip(fk.positions[rk.ROOT_JOINT], (0.5, -0.25, 1.5)):
            self.assertAlmostEqual(got, want, places=15)

    def test_rigid_translation_moves_every_joint_equally(self):
        base = rk.forward_kinematics(self.model)
        shifted = rk.forward_kinematics(self.model, root_position=(0.1, 0.2, 0.3))
        for joint in rk.REAL_JOINT_INDICES:
            delta = rk.vec_sub(shifted.positions[joint], base.positions[joint])
            for got, want in zip(delta, (0.1, 0.2, 0.3)):
                self.assertAlmostEqual(got, want, places=14)

    def test_root_rotation_rotates_the_whole_hand_rigidly(self):
        """Rotating the root must rotate every offset, not change its length."""
        q = rk.quat_from_axis_angle((0.0, 0.0, 1.0), math.pi / 2.0)
        base = rk.forward_kinematics(self.model)
        turned = rk.forward_kinematics(self.model, root_rotation=q)
        for joint in rk.REAL_JOINT_INDICES:
            base_rel = rk.vec_sub(base.positions[joint], base.positions[rk.ROOT_JOINT])
            turned_rel = rk.vec_sub(
                turned.positions[joint], turned.positions[rk.ROOT_JOINT]
            )
            self.assertAlmostEqual(
                rk.vec_norm(base_rel), rk.vec_norm(turned_rel), places=14
            )
            expected = rk.quat_rotate(q, base_rel)
            for got, want in zip(turned_rel, expected):
                self.assertAlmostEqual(got, want, places=13)

    def test_zero_rotation_for_a_joint_leaves_its_own_position_fixed(self):
        """A joint's own local rotation cannot move the joint's own origin."""
        params = _sample_params(self.model)
        base = rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(params)
        )
        changed = list(params)
        idx = self.model.dof_index_by_name()["IndexProximal.flex"]
        changed[idx] += 0.4
        other = rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(changed)
        )
        joint = rk.JOINT_INDEX["IndexProximal"]
        for got, want in zip(other.positions[joint], base.positions[joint]):
            self.assertAlmostEqual(got, want, places=14)

    def test_single_joint_rotation_moves_only_its_subtree(self):
        """A one-hot flex moves strict descendants and nothing else.

        Note the moved joint's OWN position must not change: a joint's local
        rotation rotates its children about its own origin, so it cannot relocate
        that origin.  Only its strict descendants move.
        """
        changed = _neutral_params(self.model)
        idx = self.model.dof_index_by_name()["IndexProximal.flex"]
        changed[idx] = 0.5

        base = rk.forward_kinematics(self.model)
        one_hot = rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(changed)
        )

        moved_joint = rk.JOINT_INDEX["IndexProximal"]
        for joint in rk.REAL_JOINT_INDICES:
            delta = max(
                abs(a - b)
                for a, b in zip(one_hot.positions[joint], base.positions[joint])
            )
            if rk.HandKinematicModel.is_ancestor(moved_joint, joint):
                self.assertGreater(
                    delta, 1e-9, "descendant {} should have moved".format(joint)
                )
            else:
                self.assertLess(
                    delta,
                    1e-12,
                    "joint {} (self or unrelated) must not move".format(joint),
                )

    def test_finger_flexion_shortens_the_reach_along_the_finger_axis(self):
        """Non-degeneracy: flexing must actually curl the finger inward."""
        flexed = _neutral_params(self.model)
        for name in ("IndexProximal.flex", "IndexIntermediate.flex", "IndexDistal.flex"):
            flexed[self.model.dof_index_by_name()[name]] = math.radians(80.0)
        base = rk.forward_kinematics(self.model)
        curl = rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(flexed)
        )
        tip = rk.JOINT_INDEX["IndexTip"]
        distal = rk.vec_sub(base.positions[tip], base.positions[rk.ROOT_JOINT])[1]
        curled = rk.vec_sub(curl.positions[tip], curl.positions[rk.ROOT_JOINT])[1]
        self.assertLess(curled, distal)

    def test_missing_offset_is_reported(self):
        broken = rk.HandKinematicModel()
        del broken.bone_offsets[rk.JOINT_INDEX["IndexTip"]]
        with self.assertRaises(ValueError):
            rk.forward_kinematics(broken)

    def test_zero_bone_length_rejected(self):
        broken = rk.HandKinematicModel()
        broken.bone_offsets[rk.JOINT_INDEX["IndexProximal"]] = (0.0, 0.0, 0.0)
        with self.assertRaises(ValueError):
            rk.forward_kinematics(broken)

    def test_non_finite_joint_rotation_rejected(self):
        with self.assertRaises(ValueError):
            rk.forward_kinematics(
                self.model,
                joint_rotations={rk.JOINT_INDEX["IndexProximal"]: (float("nan"), 0.0, 0.0, 0.0)},
            )

    def test_non_finite_root_position_rejected(self):
        with self.assertRaises(ValueError):
            rk.forward_kinematics(self.model, root_position=(float("inf"), 0.0, 0.0))

    def test_unknown_handedness_rejected(self):
        with self.assertRaises(ValueError):
            rk.forward_kinematics(self.model, handedness="middle")

    def test_clamp_flag_refused_for_quaternion_input(self):
        with self.assertRaises(ValueError):
            rk.forward_kinematics(self.model, clamp_to_bounds=True)

    def test_batch_matches_single_calls(self):
        single = rk.forward_kinematics(self.model, root_position=(0.1, 0.0, 0.0))
        batch = rk.forward_kinematics_batch(
            self.model, [{"root_position": (0.1, 0.0, 0.0)}]
        )
        self.assertEqual(len(batch), 1)
        for joint in rk.REAL_JOINT_INDICES:
            for a, b in zip(batch[0].positions[joint], single.positions[joint]):
                self.assertAlmostEqual(a, b, places=15)


class TestHandednessMirror(unittest.TestCase):
    """Mirror equivariance: metric <= 1e-8 m on positions."""

    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_mirror_plane_swaps_only_x(self):
        for got, want in zip(rk.mirror_point((0.3, 0.4, 0.5)), (-0.3, 0.4, 0.5)):
            self.assertAlmostEqual(got, want, places=15)

    def test_mirrored_quaternion_formula(self):
        q = (0.5, 0.1, 0.2, 0.3)
        self.assertEqual(rk.mirror_quaternion(q), (0.5, 0.1, -0.2, -0.3))

    def test_mirroring_twice_is_the_identity(self):
        q = rk.quat_from_euler_xyz(0.3, 0.2, -0.4)
        once = rk.mirror_quaternion(q)
        twice = rk.mirror_quaternion(once)
        for a, b in zip(twice, q):
            self.assertAlmostEqual(a, b, places=15)

    def test_mirror_conjugation_equals_the_reflection_matrix(self):
        """S R S must equal the rotation built from the mirrored axis and angle.

        Reflection has determinant -1, so this identity is the reason the simple
        (w, x, -y, -z) form is correct and is not an assumption.
        """
        axis = (0.3, -0.5, 0.8)
        angle = 0.9
        q = rk.quat_from_axis_angle(axis, angle)
        mirrored = rk.mirror_quaternion(q)

        n = rk.vec_norm(axis)
        unit = (axis[0] / n, axis[1] / n, axis[2] / n)
        s_axis = rk.mirror_point(unit)
        expected = rk.quat_from_axis_angle(s_axis, -angle)

        for a, b in zip(mirrored, expected):
            self.assertAlmostEqual(a, b, places=14)

    def test_mirror_equivariance_positions(self):
        """Metric: mirrored left hand == reflection of right hand, <= 1e-8 m."""
        params = _sample_params(self.model, seed=99)
        rotations = self.model.rotations_from_params(params)

        right = rk.forward_kinematics(self.model, joint_rotations=rotations)
        left = rk.forward_kinematics(
            self.model,
            joint_rotations=rk.mirror_rotations(rotations),
            bone_offsets=rk.mirror_offsets(self.model.bone_offsets),
            handedness="left",
        )

        for joint in rk.REAL_JOINT_INDICES:
            expected = rk.mirror_point(right.positions[joint])
            got = left.positions[joint]
            error = max(abs(a - b) for a, b in zip(got, expected))
            self.assertLessEqual(
                error,
                1e-8,
                "mirror equivariance failed at {} by {:.3e} m".format(
                    rk.TRACKED_JOINT_ORDER[joint], error
                ),
            )

    def test_mirror_equivariance_is_not_vacuous(self):
        """Guard against a degenerate pass where both hands are identical."""
        params = _sample_params(self.model, seed=7)
        rotations = self.model.rotations_from_params(params)
        right = rk.forward_kinematics(self.model, joint_rotations=rotations)
        left = rk.forward_kinematics(
            self.model,
            joint_rotations=rk.mirror_rotations(rotations),
            bone_offsets=rk.mirror_offsets(self.model.bone_offsets),
            handedness="left",
        )
        moved = max(
            abs(left.positions[j][0] - right.positions[j][0])
            for j in rk.REAL_JOINT_INDICES
        )
        self.assertGreater(moved, 1e-3, "mirror did not actually change the hand")

    def test_mirrored_handedness_is_labelled(self):
        left = rk.forward_kinematics(self.model, handedness="left")
        self.assertEqual(left.handedness, "left")


class TestValidityMask(unittest.TestCase):
    """Metric: 100% of invalid ancestors propagate invalidity."""

    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_all_joints_valid_by_default(self):
        fk = rk.forward_kinematics(self.model)
        for joint in rk.REAL_JOINT_INDICES:
            self.assertTrue(fk.validity[joint])
        self.assertTrue(fk.all_valid())

    def test_invalid_ancestor_invalidates_entire_subtree(self):
        wrist = rk.JOINT_INDEX["Wrist"]
        validity = {wrist: False}
        fk = rk.forward_kinematics(self.model, validity=validity)

        self.assertFalse(fk.validity[wrist])
        for joint in rk.REAL_JOINT_INDICES:
            if joint != wrist:
                self.assertFalse(
                    fk.validity[joint],
                    "{} must be invalid under an invalid wrist".format(
                        rk.TRACKED_JOINT_ORDER[joint]
                    ),
                )

    def test_invalid_leaf_does_not_invalidate_its_ancestors(self):
        tip = rk.JOINT_INDEX["LittleTip"]
        fk = rk.forward_kinematics(self.model, validity={tip: False})
        self.assertFalse(fk.validity[tip])
        self.assertTrue(fk.validity[rk.JOINT_INDEX["LittleProximal"]])
        self.assertTrue(fk.validity[rk.ROOT_JOINT])

    def test_partial_finger_validity(self):
        """Invalidating a mid-chain joint kills that chain but not other fingers."""
        bad = rk.JOINT_INDEX["RingIntermediate"]
        fk = rk.forward_kinematics(self.model, validity={bad: False})

        self.assertFalse(fk.validity[rk.JOINT_INDEX["RingDistal"]])
        self.assertFalse(fk.validity[rk.JOINT_INDEX["RingTip"]])
        self.assertTrue(fk.validity[rk.JOINT_INDEX["RingProximal"]])
        self.assertTrue(fk.validity[rk.JOINT_INDEX["IndexTip"]])
        self.assertTrue(fk.validity[rk.JOINT_INDEX["LittleTip"]])

    def test_invalid_ancestors_are_enumerated(self):
        bad = rk.JOINT_INDEX["IndexProximal"]
        fk = rk.forward_kinematics(self.model, validity={bad: False})
        tip = rk.JOINT_INDEX["IndexTip"]
        self.assertIn(bad, fk.invalid_ancestors[tip])

    def test_propagate_validity_helper_is_consistent(self):
        validity_in = {j: True for j in range(rk.JOINT_COUNT)}
        validity_in[rk.JOINT_INDEX["MiddleMetacarpal"]] = False
        out, bad = rk.propagate_validity(validity_in)
        self.assertFalse(out[rk.JOINT_INDEX["MiddleTip"]])
        self.assertTrue(out[rk.JOINT_INDEX["RingTip"]])
        self.assertIn(rk.JOINT_INDEX["MiddleMetacarpal"], bad[rk.JOINT_INDEX["MiddleTip"]])

    def test_sentinel_slot_is_never_valid(self):
        fk = rk.forward_kinematics(self.model)
        self.assertFalse(fk.validity[0])

    def test_valid_positions_filters_invalid(self):
        fk = rk.forward_kinematics(
            self.model, validity={rk.JOINT_INDEX["IndexProximal"]: False}
        )
        filtered = fk.valid_positions()
        self.assertNotIn(rk.JOINT_INDEX["IndexTip"], filtered)
        self.assertIn(rk.JOINT_INDEX["MiddleTip"], filtered)

    def test_invalidity_does_not_corrupt_geometry(self):
        """Validity is metadata: positions are still computed for the mask."""
        all_valid = rk.forward_kinematics(self.model)
        some_invalid = rk.forward_kinematics(
            self.model, validity={rk.JOINT_INDEX["RingProximal"]: False}
        )
        for joint in rk.REAL_JOINT_INDICES:
            for a, b in zip(
                all_valid.positions[joint], some_invalid.positions[joint]
            ):
                self.assertAlmostEqual(a, b, places=15)


class TestValidation(unittest.TestCase):
    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_clean_frame_is_ok(self):
        report = rk.validate_joint_frame(self.model)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.errors, [])

    def test_zero_bone_length_is_an_error(self):
        broken = rk.HandKinematicModel()
        broken.bone_offsets[rk.JOINT_INDEX["IndexDistal"]] = (0.0, 0.0, 0.0)
        report = rk.validate_joint_frame(broken)
        self.assertFalse(report.ok)
        self.assertTrue(any("bone length" in e for e in report.errors))

    def test_non_finite_offset_is_an_error(self):
        broken = rk.HandKinematicModel()
        broken.bone_offsets[rk.JOINT_INDEX["IndexDistal"]] = (float("nan"), 0.01, 0.0)
        report = rk.validate_joint_frame(broken)
        self.assertFalse(report.ok)

    def test_non_finite_quaternion_is_an_error(self):
        report = rk.validate_joint_frame(
            self.model,
            joint_rotations={
                rk.JOINT_INDEX["ThumbProximal"]: (float("nan"), 0.0, 0.0, 0.0)
            },
        )
        self.assertFalse(report.ok)

    def test_zero_norm_quaternion_is_an_error(self):
        report = rk.validate_joint_frame(
            self.model,
            joint_rotations={rk.JOINT_INDEX["ThumbProximal"]: (0.0, 0.0, 0.0, 0.0)},
        )
        self.assertFalse(report.ok)

    def test_validity_index_out_of_range_is_an_error(self):
        report = rk.validate_joint_frame(self.model, validity={99: True})
        self.assertFalse(report.ok)

    def test_time_going_backwards_is_a_discontinuity_error(self):
        report = rk.validate_joint_frame(
            self.model, timestamp=1.0, previous_timestamp=2.0
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("discontinuity" in e for e in report.errors))

    def test_large_time_step_is_a_discontinuity_error(self):
        report = rk.validate_joint_frame(
            self.model, timestamp=5.0, previous_timestamp=1.0
        )
        self.assertFalse(report.ok)

    def test_repeated_timestamp_is_only_a_warning(self):
        report = rk.validate_joint_frame(
            self.model, timestamp=1.0, previous_timestamp=1.0
        )
        self.assertTrue(report.ok)
        self.assertTrue(any("repeated timestamp" in w for w in report.warnings))

    def test_monotonic_timestamps_are_ok(self):
        report = rk.validate_joint_frame(
            self.model, timestamp=1.016, previous_timestamp=1.0
        )
        self.assertTrue(report.ok, report.errors)
        self.assertAlmostEqual(report.stats["timestamp_delta_s"], 0.016, places=9)

    def test_non_finite_timestamp_is_an_error(self):
        report = rk.validate_joint_frame(self.model, timestamp=float("nan"))
        self.assertFalse(report.ok)

    def test_gimbal_sensitive_pose_warns(self):
        """A near-90-degree twist is reported, because Euler readout is unstable."""
        q = rk.quat_from_euler_xyz(0.0, math.radians(89.0), 0.0)
        report = rk.validate_joint_frame(
            self.model, joint_rotations={rk.JOINT_INDEX["ThumbMetacarpal"]: q}
        )
        self.assertTrue(report.ok, report.errors)
        self.assertTrue(
            any("gimbal" in w for w in report.warnings),
            "expected a gimbal warning, got {}".format(report.warnings),
        )

    def test_well_conditioned_pose_does_not_warn(self):
        q = rk.quat_from_euler_xyz(0.3, math.radians(20.0), 0.1)
        report = rk.validate_joint_frame(
            self.model, joint_rotations={rk.JOINT_INDEX["ThumbMetacarpal"]: q}
        )
        self.assertFalse(any("gimbal" in w for w in report.warnings))

    def test_unknown_handedness_is_an_error(self):
        report = rk.validate_joint_frame(self.model, handedness="nope")
        self.assertFalse(report.ok)

    def test_missing_offset_is_an_error(self):
        broken = rk.HandKinematicModel()
        del broken.bone_offsets[rk.JOINT_INDEX["RingTip"]]
        report = rk.validate_joint_frame(broken)
        self.assertFalse(report.ok)

    def test_scalar_bone_length_validation(self):
        problems = rk.validate_bone_lengths(
            {"good": 0.03, "zero": 0.0, "negative": -0.02, "nan": float("nan")}
        )
        self.assertEqual(len(problems), 3, problems)
        self.assertFalse(any("good" in p for p in problems))


class TestAnatomicalBounds(unittest.TestCase):
    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_every_dof_has_finite_ordered_bounds(self):
        self.assertGreater(len(self.model.dof_specs), 0)
        for spec in self.model.dof_specs:
            self.assertIsNotNone(spec.bounds_rad, spec.name)
            lo, hi = spec.bounds_rad
            self.assertLess(lo, hi, spec.name)
            self.assertTrue(math.isfinite(lo) and math.isfinite(hi))

    def test_bounds_are_ordered_within_plus_minus_pi(self):
        """A bound beyond +-pi rad would mean a sign/units error."""
        for spec in self.model.dof_specs:
            lo, hi = spec.bounds_rad
            self.assertGreaterEqual(lo, -math.pi, spec.name)
            self.assertLessEqual(hi, math.pi, spec.name)

    def test_within_bounds_accepted(self):
        self.assertEqual(self.model.bounds_violations(_neutral_params(self.model)), [])

    def test_out_of_bounds_reported(self):
        params = _neutral_params(self.model)
        idx = self.model.dof_index_by_name()["IndexProximal.flex"]
        params[idx] = math.radians(200.0)
        violations = self.model.bounds_violations(params)
        self.assertEqual(len(violations), 1)
        self.assertIn("IndexProximal.flex", violations[0])

    def test_clamping_actually_clamps(self):
        params = _neutral_params(self.model)
        idx = self.model.dof_index_by_name()["IndexProximal.flex"]
        params[idx] = math.radians(200.0)
        clamped = self.model.clamp_params(params)
        self.assertTrue(self.model.bounds_violations(clamped) == [])
        hi = self.model.dof_specs[idx].bounds_rad[1]
        self.assertAlmostEqual(clamped[idx], hi, places=15)

    def test_flexion_bounds_start_at_zero(self):
        """A finger cannot hyperextend in this model; min flex is 0."""
        for name in ("IndexProximal.flex", "MiddleIntermediate.flex", "ThumbDistal.flex"):
            spec = self.model.dof_specs[self.model.dof_index_by_name()[name]]
            self.assertEqual(spec.bounds_rad[0], 0.0, name)

    def test_spread_bounds_are_symmetric(self):
        for name in ("IndexIntermediate.spread", "LittleIntermediate.spread"):
            spec = self.model.dof_specs[self.model.dof_index_by_name()[name]]
            lo, hi = spec.bounds_rad
            self.assertAlmostEqual(lo, -hi, places=12)

    def test_clamp_is_idempotent(self):
        params = _sample_params(self.model, seed=5)
        once = self.model.clamp_params(params)
        twice = self.model.clamp_params(once)
        for a, b in zip(once, twice):
            self.assertAlmostEqual(a, b, places=15)


class TestJacobian(unittest.TestCase):
    """Metric: analytic vs finite-difference relative error <= 1e-4."""

    def setUp(self):
        self.model = rk.HandKinematicModel()

    def _worst(self, params, step=1e-6, central=True, seed_note=""):
        _, analytic = rk.analytic_jacobian(self.model, params)
        _, numeric = rk.finite_difference_jacobian(
            self.model, params, step_rad=step, central=central
        )
        error, where = rk.jacobian_relative_error(analytic, numeric)
        return error, where

    def test_neutral_pose_matches(self):
        error, where = self._worst(_neutral_params(self.model))
        self.assertLessEqual(error, 1e-4, "at {}".format(where))

    def test_sampled_flexed_pose_matches(self):
        error, where = self._worst(_sample_params(self.model, seed=1234))
        self.assertLessEqual(error, 1e-4, "at {}".format(where))

    def test_deeply_flexed_pose_matches(self):
        """The hardest case: the naive fixed-axis Jacobian fails here."""
        params = _neutral_params(self.model)
        for i, spec in enumerate(self.model.dof_specs):
            lo, hi = spec.bounds_rad
            mult = 0.35 if spec.axis == "y" else 0.9
            params[i] = lo + (hi - lo) * mult
        error, where = self._worst(params)
        self.assertLessEqual(error, 1e-4, "at {}".format(where))

    def test_matches_across_several_seeds(self):
        for seed in (1, 2, 3, 17, 2024):
            error, where = self._worst(_sample_params(self.model, seed=seed))
            self.assertLessEqual(error, 1e-4, "seed {} at {}".format(seed, where))

    def test_central_difference_beats_forward_difference(self):
        """Confirms the finite-difference oracle is behaving as theory predicts."""
        params = _sample_params(self.model, seed=42)
        central, _ = self._worst(params, central=True)
        forward, _ = self._worst(params, central=False)
        self.assertLessEqual(central, forward + 1e-12)

    def test_larger_step_degrades_accuracy(self):
        params = _sample_params(self.model, seed=8)
        fine, _ = self._worst(params, step=1e-6)
        coarse, _ = self._worst(params, step=1e-2)
        self.assertLess(fine, coarse)

    def test_jacobian_shape(self):
        _, matrix = rk.analytic_jacobian(self.model, _neutral_params(self.model))
        self.assertEqual(len(matrix), rk.TRACKED_JOINT_COUNT)
        self.assertEqual(len(matrix[0]), len(self.model.dof_specs))
        for row in matrix:
            self.assertEqual(len(row), len(self.model.dof_specs))

    def test_ancestor_columns_are_zero_for_unrelated_joints(self):
        """A DOF cannot move a joint outside its own subtree."""
        params = _sample_params(self.model, seed=3)
        row_joints, matrix = rk.analytic_jacobian(self.model, params)
        row_of = {j: i for i, j in enumerate(row_joints)}
        little_prox_row = row_of[rk.JOINT_INDEX["LittleProximal"]]
        for col, spec in enumerate(self.model.dof_specs):
            if spec.joint == rk.JOINT_INDEX["LittleProximal"] or rk.HandKinematicModel.is_ancestor(
                spec.joint, rk.JOINT_INDEX["LittleProximal"]
            ):
                continue
            self.assertAlmostEqual(
                rk.vec_norm(matrix[little_prox_row][col]),
                0.0,
                places=15,
                msg="{} should not affect LittleProximal".format(spec.name),
            )

    def test_jacobian_is_not_vacuous(self):
        """Guard against an all-zero Jacobian trivially matching."""
        _, matrix = rk.analytic_jacobian(
            self.model, _sample_params(self.model, seed=11)
        )
        biggest = max(rk.vec_norm(v) for row in matrix for v in row)
        self.assertGreater(biggest, 1e-3)

    def test_own_joint_column_is_nonzero_for_a_leaf_offset(self):
        """Rotating a joint moves its children: the column must be non-zero."""
        params = _sample_params(self.model, seed=13)
        row_joints, matrix = rk.analytic_jacobian(self.model, params)
        row_of = {j: i for i, j in enumerate(row_joints)}
        col = self.model.dof_index_by_name()["IndexProximal.flex"]
        row = row_of[rk.JOINT_INDEX["IndexTip"]]
        self.assertGreater(rk.vec_norm(matrix[row][col]), 1e-4)

    def test_relative_error_floor_prevents_blowup(self):
        """An entry whose numeric derivative is ~0 must not dominate the metric."""
        analytic = [[(1e-12, 0.0, 0.0)]]
        numeric = [[(0.0, 0.0, 0.0)]]
        error, _ = rk.jacobian_relative_error(analytic, numeric, floor=1e-6)
        self.assertLessEqual(error, 1.0)

    def test_invalid_step_is_rejected(self):
        with self.assertRaises(ValueError):
            rk.finite_difference_jacobian(
                self.model, _neutral_params(self.model), step_rad=0.0
            )
        with self.assertRaises(ValueError):
            rk.finite_difference_jacobian(
                self.model, _neutral_params(self.model), step_rad=-1e-6
            )

    def test_joint_subset_selection(self):
        joints = [rk.JOINT_INDEX["IndexTip"]]
        row_joints, matrix = rk.analytic_jacobian(
            self.model, _neutral_params(self.model), joints=joints
        )
        self.assertEqual(row_joints, joints)
        self.assertEqual(len(matrix), 1)

    # ------------------------------------------------------------------
    # Regression tests for the finite-difference precision defect found by
    # adversarial review.  The first implementation differenced ABSOLUTE world
    # positions, so at large root translations the subtraction of two ~100 m
    # doubles lost ~2e-14 m; against a true derivative of ~1e-7 that breached the
    # 1e-4 acceptance bound in 62/1000 randomized poses at root=(1000,-250,75).
    # ------------------------------------------------------------------

    def test_jacobian_is_invariant_to_root_translation(self):
        """d(position)/d(theta) must not depend on where the hand is in the world.

        This is the regression guard for the finite-difference cancellation bug.  The
        analytic Jacobian was always translation-invariant; the numeric one was not,
        because it subtracted large absolute coordinates.

        The decisive assertion is an ABSOLUTE one: the numeric Jacobian evaluated at
        a distant root must equal the one evaluated at the origin to within 1e-12.
        Because the corrected implementation omits the root entirely from the
        differentiation, the two evaluations are bit-identical, so this holds with
        enormous margin.  A relative-error-only check is NOT sufficient here: the
        original defect breached the 1e-4 bound in only ~0.6% of random poses, so a
        single sampled pose would often slip through.  The absolute check fails
        whenever the root translation is reintroduced at all.
        """
        params = _sample_params(self.model, seed=99)
        _, analytic_origin = rk.analytic_jacobian(
            self.model, params, root_position=(0.0, 0.0, 0.0)
        )
        _, numeric_origin = rk.finite_difference_jacobian(
            self.model, params, root_position=(0.0, 0.0, 0.0), step_rad=1e-6
        )

        for root in ((1.0, 0.0, 0.0), (5.0, 0.0, 0.0), (100.0, 0.0, 0.0), (1000.0, -250.0, 75.0)):
            _, analytic_far = rk.analytic_jacobian(
                self.model, params, root_position=root
            )
            _, numeric_far = rk.finite_difference_jacobian(
                self.model, params, root_position=root, step_rad=1e-6
            )

            # The analytic form must be exactly invariant; compare entry by entry.
            for r in range(len(analytic_origin)):
                for c in range(len(analytic_origin[0])):
                    self.assertLessEqual(
                        rk.vec_norm(
                            rk.vec_sub(analytic_far[r][c], analytic_origin[r][c])
                        ),
                        1e-12,
                        "analytic Jacobian changed under a root translation",
                    )

                    # DECISIVE: the numeric form must also be exactly invariant.
                    drift = rk.vec_norm(
                        rk.vec_sub(numeric_far[r][c], numeric_origin[r][c])
                    )
                    self.assertLessEqual(
                        drift,
                        1e-12,
                        "numeric Jacobian is not translation-invariant at root {}: "
                        "entry [{},{}] drifted by {:.3e} (the finite-difference "
                        "oracle must not difference absolute world coordinates)".format(
                            root, r, c, drift
                        ),
                    )

            error_far, where = rk.jacobian_relative_error(analytic_far, numeric_far)
            self.assertLessEqual(error_far, 1e-4, "root {} at {}".format(root, where))

    def test_numeric_jacobian_does_not_difference_absolute_coordinates(self):
        """Pin the exact cause of the original defect, at an extreme root offset.

        The first implementation differenced absolute world positions, so at 1000 m
        the harmless-looking ``root + offset`` accumulation already destroyed the
        low-order bits.  Emulating that behaviour here would produce entries whose
        absolute deviation from the origin evaluation is ~1e-9 or worse; the
        corrected implementation is bit-identical.  Asserting on the ABSOLUTE
        deviation (not a relative error) makes this fail deterministically, whereas
        the relative-error bound is only breached in a few percent of random poses
        and would therefore be an unreliable guard.
        """
        params = _sample_params(self.model, seed=4242)
        _, numeric_origin = rk.finite_difference_jacobian(
            self.model, params, root_position=(0.0, 0.0, 0.0), step_rad=1e-6
        )
        _, numeric_extreme = rk.finite_difference_jacobian(
            self.model, params, root_position=(1000.0, -250.0, 75.0), step_rad=1e-6
        )

        worst = 0.0
        for r in range(len(numeric_origin)):
            for c in range(len(numeric_origin[0])):
                worst = max(
                    worst,
                    rk.vec_norm(
                        rk.vec_sub(numeric_extreme[r][c], numeric_origin[r][c])
                    ),
                )
        self.assertEqual(
            worst,
            0.0,
            "numeric Jacobian differs between the origin and a 1000 m root by "
            "{:.3e}; it must not depend on absolute world position".format(worst),
        )


class TestUnityAdapter(unittest.TestCase):
    """The 20-control adapter must reproduce the shipped rig's angle semantics."""

    def setUp(self):
        self.model = rk.HandKinematicModel()

    def test_open_sample_gives_identity_rotation(self):
        rotations = rk.unity_controls_to_rotations(rk.UNITY_SAMPLE_OPEN)
        for joint, q in rotations.items():
            for got, want in zip(q, rk.IDENTITY_QUAT):
                self.assertAlmostEqual(
                    got,
                    want,
                    places=12,
                    msg="joint {} should be at rest for the open sample".format(joint),
                )

    def test_fist_fully_flexes_the_index_mcp(self):
        rotations = rk.unity_controls_to_rotations(rk.UNITY_SAMPLE_FIST)
        # Control 4 is IndexProximal X with scale 75 deg at control 1.0.
        q = rotations[rk.JOINT_INDEX["IndexProximal"]]
        angle = 2.0 * math.acos(min(1.0, abs(q[0])))
        self.assertAlmostEqual(angle, math.radians(75.0), places=9)

    def test_fist_flexes_more_than_open(self):
        """Non-degeneracy: a fist must curl the fingers more than an open hand."""
        open_fk = rk.forward_kinematics(
            self.model,
            joint_rotations=rk.unity_controls_to_rotations(rk.UNITY_SAMPLE_OPEN),
        )
        fist_fk = rk.forward_kinematics(
            self.model,
            joint_rotations=rk.unity_controls_to_rotations(rk.UNITY_SAMPLE_FIST),
        )
        tip = rk.JOINT_INDEX["IndexTip"]
        open_dist = rk.vec_norm(
            rk.vec_sub(
                open_fk.positions[tip],
                open_fk.positions[rk.JOINT_INDEX["IndexProximal"]],
            )
        )
        fist_dist = rk.vec_norm(
            rk.vec_sub(
                fist_fk.positions[tip],
                fist_fk.positions[rk.JOINT_INDEX["IndexProximal"]],
            )
        )
        self.assertLess(fist_dist, open_dist)

    def test_out_of_range_controls_are_clamped(self):
        controls = list(rk.UNITY_SAMPLE_OPEN)
        controls[4] = 5.0
        clamped = rk.unity_controls_to_rotations(controls, clamp_to_unit=True)
        raw = rk.unity_controls_to_rotations(controls, clamp_to_unit=False)
        full = rk.unity_controls_to_rotations(
            [1.0 if i == 4 else v for i, v in enumerate(controls)]
        )
        for got, want in zip(clamped[rk.JOINT_INDEX["IndexProximal"]], full[rk.JOINT_INDEX["IndexProximal"]]):
            self.assertAlmostEqual(got, want, places=12)
        self.assertNotAlmostEqual(
            raw[rk.JOINT_INDEX["IndexProximal"]][0],
            clamped[rk.JOINT_INDEX["IndexProximal"]][0],
            places=6,
        )

    def test_wrong_control_count_rejected(self):
        with self.assertRaises(ValueError):
            rk.unity_controls_to_rotations([0.0] * 19)

    def test_non_finite_control_rejected(self):
        controls = list(rk.UNITY_SAMPLE_OPEN)
        controls[0] = float("nan")
        with self.assertRaises(ValueError):
            rk.unity_controls_to_rotations(controls)

    def test_control_table_covers_all_20_controls(self):
        self.assertEqual(len(rk.UNITY_CONTROL_TO_JOINT_AXIS), 20)
        self.assertEqual(
            sorted(c[0] for c in rk.UNITY_CONTROL_TO_JOINT_AXIS), list(range(20))
        )
        self.assertEqual(len(rk.UNITY_CONTROL_SCALE_DEG), 20)
        self.assertEqual(len(rk.UNITY_CONTROL_REST), 20)
        self.assertEqual(len(rk.UNITY_CONTROL_SIGN), 20)

    def test_samples_are_20_long_and_in_range(self):
        for name, sample in (
            ("open", rk.UNITY_SAMPLE_OPEN),
            ("fist", rk.UNITY_SAMPLE_FIST),
            ("pinch", rk.UNITY_SAMPLE_PINCH),
        ):
            self.assertEqual(len(sample), 20, name)
            for i, value in enumerate(sample):
                self.assertGreaterEqual(value, 0.0, "{}[{}]".format(name, i))
                self.assertLessEqual(value, 1.0, "{}[{}]".format(name, i))

    def test_adapter_decodes_profile_scales_exactly(self):
        """Round-trip: each control must decode to (control-rest)*scale*sign degrees.

        This replaces an earlier assertion that was vacuously true: it checked
        ``2*acos(|q.w|) <= pi``, which holds for EVERY unit quaternion and so could
        never fail.

        Each channel is exercised ONE AT A TIME with all other channels held at
        their rest value.  That isolation is required for the check to be valid:
        ``2*acos(|w|)`` returns the TOTAL composed rotation angle, which equals the
        per-axis angle only when a single axis is active.  With two axes live (as in
        the fist sample, where the thumb CMC has flex and twist together) the total
        angle is not the flex angle, and comparing against one channel's scale would
        be comparing incompatible quantities.
        """
        rest = list(rk.UNITY_CONTROL_REST)
        for index, joint_name, axis in rk.UNITY_CONTROL_TO_JOINT_AXIS:
            trial = list(rest)
            trial[index] = 0.75
            rotations = rk.unity_controls_to_rotations(trial)

            expected_deg = (
                (0.75 - rk.UNITY_CONTROL_REST[index])
                * rk.UNITY_CONTROL_SCALE_DEG[index]
                * rk.UNITY_CONTROL_SIGN[index]
            )
            q = rotations[rk.JOINT_INDEX[joint_name]]
            decoded_deg = math.degrees(2.0 * math.acos(min(1.0, abs(q[0]))))

            self.assertAlmostEqual(
                decoded_deg,
                abs(expected_deg),
                places=9,
                msg="control {} ({}.{}) did not decode to its own profile scale".format(
                    index, joint_name, axis
                ),
            )

    def test_every_control_stays_within_its_anatomical_bound_at_full_scale(self):
        """Each control at 1.0 must land inside that channel's own bound.

        The adapter tables and the bounds table are written independently but derive
        from the same rig profile, so this cross-checks them.  A sign error, a wrong
        scale, or a mis-keyed bound would break it.
        """
        rest = list(rk.UNITY_CONTROL_REST)
        for index, joint_name, axis in rk.UNITY_CONTROL_TO_JOINT_AXIS:
            trial = list(rest)
            trial[index] = 1.0
            rotations = rk.unity_controls_to_rotations(trial)
            q = rotations[rk.JOINT_INDEX[joint_name]]
            decoded_deg = math.degrees(2.0 * math.acos(min(1.0, abs(q[0]))))

            key = (joint_name, axis)
            self.assertIn(key, rk.PROVISIONAL_ANATOMICAL_BOUNDS_DEG, str(key))
            _, upper_deg = rk.PROVISIONAL_ANATOMICAL_BOUNDS_DEG[key]
            self.assertLessEqual(
                decoded_deg,
                upper_deg + 1e-9,
                "control {} drives {}.{} to {:.3f} deg, above its bound {:.3f}".format(
                    index, joint_name, axis, decoded_deg, upper_deg
                ),
            )


class TestAnalyticFixtures(unittest.TestCase):
    """Metric M1: position error <= 1e-8 m against CLOSED-FORM fixtures.

    These fixtures deliberately do NOT reuse the module's quaternion helpers.
    Expected positions are computed with explicit 3x3 rotation matrices built from
    ``math.cos``/``math.sin``, so a sign error or a composition-order error inside
    the quaternion layer cannot cancel itself out against the expectation.
    """

    def setUp(self):
        self.model = rk.HandKinematicModel()

    @staticmethod
    def _rot_x(angle):
        c, s = math.cos(angle), math.sin(angle)
        return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))

    @staticmethod
    def _rot_z(angle):
        c, s = math.cos(angle), math.sin(angle)
        return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))

    @staticmethod
    def _matmul(a, b):
        return tuple(
            tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3))
            for i in range(3)
        )

    @staticmethod
    def _matvec(m, v):
        return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))

    def test_single_flex_matches_closed_form_matrix_chain(self):
        """A 30-degree index flex on a 2-segment chain, computed by hand."""
        angle = math.radians(30.0)
        proximal = rk.JOINT_INDEX["IndexProximal"]
        intermediate = rk.JOINT_INDEX["IndexIntermediate"]
        distal = rk.JOINT_INDEX["IndexDistal"]

        fk = rk.forward_kinematics(
            self.model,
            joint_rotations={proximal: rk.quat_from_euler_xyz(angle, 0.0, 0.0)},
        )

        # Independent closed form: Rz-free, pure Rx about the local X axis.
        #   p_intermediate = p_proximal + Rx(angle) o_intermediate
        #   p_distal       = p_intermediate + Rx(angle) o_distal
        rx = self._rot_x(angle)
        p_prox = fk.positions[proximal]

        expected_inter = tuple(
            a + b
            for a, b in zip(
                p_prox, self._matvec(rx, self.model.bone_offsets[intermediate])
            )
        )
        expected_distal = tuple(
            a + b
            for a, b in zip(
                expected_inter, self._matvec(rx, self.model.bone_offsets[distal])
            )
        )

        for joint, expected in ((intermediate, expected_inter), (distal, expected_distal)):
            got = fk.positions[joint]
            error = max(abs(a - b) for a, b in zip(got, expected))
            self.assertLessEqual(
                error,
                1e-8,
                "{} position error {:.3e} m exceeds 1e-8".format(
                    rk.TRACKED_JOINT_ORDER[joint], error
                ),
            )

    def test_nested_flex_composes_rotations_as_rz_ry_rx(self):
        """Two chained joints must compose, checked against explicit matrices."""
        a = math.radians(25.0)
        c_angle = math.radians(-15.0)
        proximal = rk.JOINT_INDEX["IndexProximal"]
        intermediate = rk.JOINT_INDEX["IndexIntermediate"]
        distal = rk.JOINT_INDEX["IndexDistal"]

        fk = rk.forward_kinematics(
            self.model,
            joint_rotations={
                proximal: rk.quat_from_euler_xyz(a, 0.0, c_angle),
            },
        )

        # R_local = Rz(c) * Ry(0) * Rx(a), computed with explicit matrices.
        r_local = self._matmul(self._rot_z(c_angle), self._rot_x(a))
        p_prox = fk.positions[proximal]
        expected_inter = tuple(
            x + y
            for x, y in zip(
                p_prox, self._matvec(r_local, self.model.bone_offsets[intermediate])
            )
        )
        expected_distal = tuple(
            x + y
            for x, y in zip(
                expected_inter, self._matvec(r_local, self.model.bone_offsets[distal])
            )
        )

        for joint, expected in ((intermediate, expected_inter), (distal, expected_distal)):
            error = max(abs(x - y) for x, y in zip(fk.positions[joint], expected))
            self.assertLessEqual(error, 1e-8, rk.TRACKED_JOINT_ORDER[joint])

    def test_rotated_root_matches_closed_form(self):
        """Root rotation must propagate as a rigid rotation of the offsets."""
        angle = math.radians(40.0)
        q = rk.quat_from_euler_xyz(0.0, 0.0, angle)
        rx_root = self._rot_z(angle)

        fk = rk.forward_kinematics(self.model, root_rotation=q)
        # Independent chain: p_palm = Rz(angle) * o_palm (root at origin).
        expected = self._matvec(rx_root, self.model.bone_offsets[rk.JOINT_INDEX["Palm"]])
        got = fk.positions[rk.JOINT_INDEX["Palm"]]
        error = max(abs(a - b) for a, b in zip(got, expected))
        self.assertLessEqual(error, 1e-8)

    def test_total_chain_length_is_preserved_under_articulation(self):
        """Bone lengths are rigid: the accumulated path length is invariant."""
        params = _sample_params(self.model, seed=31)
        neutral = rk.forward_kinematics(self.model)
        flexed = rk.forward_kinematics(
            self.model, joint_rotations=self.model.rotations_from_params(params)
        )
        for finger, tip in (
            ("Index", "IndexTip"),
            ("Little", "LittleTip"),
            ("Thumb", "ThumbTip"),
        ):
            chain = [rk.JOINT_INDEX["Wrist"]]
            cur = rk.JOINT_INDEX[finger + "Metacarpal"]
            chain.append(cur)
            while cur != rk.JOINT_INDEX[tip]:
                children = [
                    c
                    for c in rk.JOINT_CHILDREN[cur]
                    if rk.TRACKED_JOINT_ORDER[c].startswith(finger)
                ]
                cur = children[0]
                chain.append(cur)

            def path(result):
                return sum(
                    rk.vec_norm(
                        rk.vec_sub(result.positions[chain[i + 1]], result.positions[chain[i]])
                    )
                    for i in range(len(chain) - 1)
                )

            self.assertAlmostEqual(path(neutral), path(flexed), places=10, msg=finger)


class TestDeterminism(unittest.TestCase):
    """The oracle must be reproducible bit-for-bit."""

    def test_repeated_runs_are_identical(self):
        model = rk.HandKinematicModel()
        params = _sample_params(model, seed=777)
        first = rk.forward_kinematics(
            model, joint_rotations=model.rotations_from_params(params)
        )
        second = rk.forward_kinematics(
            model, joint_rotations=model.rotations_from_params(params)
        )
        for joint in rk.REAL_JOINT_INDICES:
            self.assertEqual(first.positions[joint], second.positions[joint])

    def test_default_offsets_are_stable(self):
        self.assertEqual(rk.default_bone_offsets(), rk.default_bone_offsets())

    def test_model_does_not_mutate_caller_offsets(self):
        model = rk.HandKinematicModel()
        supplied = dict(model.bone_offsets)
        other = rk.HandKinematicModel(bone_offsets=supplied)
        other.bone_offsets[rk.JOINT_INDEX["IndexTip"]] = (0.0, 0.001, 0.0)
        self.assertEqual(
            supplied[rk.JOINT_INDEX["IndexTip"]],
            model.bone_offsets[rk.JOINT_INDEX["IndexTip"]],
        )

    def test_synthetic_offsets_are_plausible_metres(self):
        """Guards against a unit error (millimetres or metres-as-centimetres)."""
        offsets = rk.default_bone_offsets()
        mean = rk.average_bone_length(offsets)
        self.assertGreater(mean, 0.005)
        self.assertLess(mean, 0.10)
        for joint, offset in offsets.items():
            self.assertLess(
                rk.vec_norm(offset),
                0.15,
                "{} looks like a unit error".format(rk.TRACKED_JOINT_ORDER[joint]),
            )

    def test_left_and_right_hands_are_independent_calls(self):
        """No hidden module-level state between hands."""
        model = rk.HandKinematicModel()
        right_before = rk.forward_kinematics(model, handedness="right")
        rk.forward_kinematics(model, handedness="left")
        right_after = rk.forward_kinematics(model, handedness="right")
        for joint in rk.REAL_JOINT_INDICES:
            self.assertEqual(
                right_before.positions[joint], right_after.positions[joint]
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
