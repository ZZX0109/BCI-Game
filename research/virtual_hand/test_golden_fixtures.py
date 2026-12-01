"""Tests for the DS-H05-002 golden hand-kinematics fixture corpus.

Run with either of:

    python -m unittest research.virtual_hand.test_golden_fixtures -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

The suite is deliberately adversarial rather than a restatement of the
generator.  It checks four independent things:

1. **Determinism** -- two generations are compared byte for byte, and every
   recorded SHA-256 is recomputed from the committed bytes.
2. **Contract shape** -- every fixture validates against the published JSON
   Schema with a validator written here, so a passing test does not depend on
   a third-party schema library being installed.
3. **Golden values** -- the expected numbers are re-derived from the oracle
   and compared, so a fixture that silently drifts from the oracle fails.
4. **Physical invariants** -- mirror pairs, quaternion sign, root rigid
   transforms, validity propagation and clamping, each asserted against the
   committed corpus rather than against the generator's own code.

Every test is deterministic: no randomness, no wall clock, no network, no
third-party package, and no dependency installation.
"""

import json
import math
import os
import shutil
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import golden_fixtures as gf  # noqa: E402
from research.virtual_hand import reference_kinematics as rk  # noqa: E402

CORPUS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "fixtures", "h05")


# ------------------------------------------------------------ mini validator ---

class SchemaError(AssertionError):
    pass


def validate(instance, schema, path="$"):
    """Validate ``instance`` against the subset of JSON Schema used here.

    Supports: type, const, enum, required, properties, additionalProperties,
    items, minItems, maxItems, minimum, maximum, minLength, pattern, oneOf.
    Raises :class:`SchemaError` with a JSON path on the first violation.
    """
    def fail(message):
        raise SchemaError("{}: {}".format(path, message))

    if "const" in schema and instance != schema["const"]:
        fail("expected const {!r}, got {!r}".format(schema["const"], instance))

    if "enum" in schema and instance not in schema["enum"]:
        fail("{!r} is not one of {!r}".format(instance, schema["enum"]))

    if "oneOf" in schema:
        matches = 0
        errors = []
        for option in schema["oneOf"]:
            try:
                validate(instance, option, path)
                matches += 1
            except SchemaError as exc:
                errors.append(str(exc))
        if matches != 1:
            fail("expected exactly one oneOf branch to match, {} did ({})".format(
                matches, "; ".join(errors[:3])))
        return

    if "type" in schema:
        expected = schema["type"]
        allowed = expected if isinstance(expected, list) else [expected]
        ok = False
        for kind in allowed:
            if kind == "object" and isinstance(instance, dict):
                ok = True
            elif kind == "array" and isinstance(instance, list):
                ok = True
            elif kind == "string" and isinstance(instance, str):
                ok = True
            elif kind == "boolean" and isinstance(instance, bool):
                ok = True
            elif kind == "integer" and isinstance(instance, int) and not isinstance(instance, bool):
                ok = True
            elif kind == "number" and isinstance(instance, (int, float)) and not isinstance(instance, bool):
                ok = True
            elif kind == "null" and instance is None:
                ok = True
            if ok:
                break
        if not ok:
            fail("expected type {}, got {}".format(allowed, type(instance).__name__))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                fail("missing required key {!r}".format(key))
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                validate(value, properties[key], "{}.{}".format(path, key))
            else:
                extra = schema.get("additionalProperties", True)
                if extra is False:
                    fail("unexpected key {!r}".format(key))
                elif isinstance(extra, dict):
                    validate(value, extra, "{}.{}".format(path, key))

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            fail("expected >= {} items, got {}".format(schema["minItems"], len(instance)))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            fail("expected <= {} items, got {}".format(schema["maxItems"], len(instance)))
        if "items" in schema:
            for i, item in enumerate(instance):
                validate(item, schema["items"], "{}[{}]".format(path, i))

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            fail("{} < minimum {}".format(instance, schema["minimum"]))
        if "maximum" in schema and instance > schema["maximum"]:
            fail("{} > maximum {}".format(instance, schema["maximum"]))

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            fail("string shorter than minLength {}".format(schema["minLength"]))
        if "pattern" in schema:
            import re
            if not re.search(schema["pattern"], instance):
                fail("{!r} does not match {!r}".format(instance, schema["pattern"]))
    return None


# ------------------------------------------------------------------ helpers ---

def load_manifest():
    with open(os.path.join(CORPUS_DIR, "manifest.json"), encoding="utf-8") as handle:
        return json.load(handle)


def load_fixture(fixture_id):
    with open(os.path.join(CORPUS_DIR, fixture_id + ".json"), encoding="utf-8") as handle:
        return json.load(handle)


def joint_of(payload, name):
    for joint in payload["expected"]["joints"]:
        if joint["name"] == name:
            return joint
    raise AssertionError("{}: joint {} not found".format(payload["id"], name))


def max_abs_diff(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def sign_insensitive_quat_diff(a, b):
    return min(max_abs_diff(a, b), max(abs(x + y) for x, y in zip(a, b)))


class CorpusCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_manifest()
        cls.ids = [e["id"] for e in cls.manifest["fixtures"]]
        cls.model = rk.HandKinematicModel()
        cls.offsets = rk.default_bone_offsets()


# ------------------------------------------------------------- determinism ---

class DeterminismTests(CorpusCase):
    def test_generation_is_byte_identical_across_two_runs(self):
        a = tempfile.mkdtemp(prefix="h05-a-")
        b = tempfile.mkdtemp(prefix="h05-b-")
        try:
            gf.generate(a)
            gf.generate(b)
            names_a = sorted(os.listdir(a))
            names_b = sorted(os.listdir(b))
            self.assertEqual(names_a, names_b, "two runs produced different file sets")
            self.assertGreaterEqual(len(names_a), 16)
            for name in names_a:
                with open(os.path.join(a, name), "rb") as ha:
                    first = ha.read()
                with open(os.path.join(b, name), "rb") as hb:
                    second = hb.read()
                self.assertEqual(first, second, "{} differs between runs".format(name))
        finally:
            shutil.rmtree(a, ignore_errors=True)
            shutil.rmtree(b, ignore_errors=True)

    def test_committed_corpus_matches_fresh_regeneration(self):
        problems = gf.check_byte_identity(CORPUS_DIR)
        self.assertEqual(problems, [], "corpus is not reproducible:\n" + "\n".join(problems))

    def test_every_recorded_sha256_matches_the_file(self):
        for entry in self.manifest["fixtures"]:
            path = os.path.join(CORPUS_DIR, entry["file"])
            with open(path, "rb") as handle:
                self.assertEqual(gf.sha256_bytes(handle.read()), entry["sha256"],
                                 "{}: sha256 mismatch".format(entry["id"]))

    def test_corpus_sha256_follows_the_documented_rule(self):
        lines = "".join("{} {}\n".format(e["id"], e["sha256"])
                        for e in self.manifest["fixtures"])
        self.assertEqual(gf.sha256_bytes(lines.encode("utf-8")),
                         self.manifest["corpus_sha256"])

    def test_schema_document_hash_matches(self):
        path = os.path.join(CORPUS_DIR, "schema.json")
        with open(path, "rb") as handle:
            self.assertEqual(gf.sha256_bytes(handle.read()),
                             self.manifest["schema_sha256"])

    def test_oracle_hash_in_manifest_matches_the_oracle_file(self):
        oracle = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "reference_kinematics.py")
        self.assertEqual(gf.sha256_file(oracle), self.manifest["oracle"]["sha256"])

    def test_generator_hash_in_manifest_matches_the_generator_file(self):
        generator = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "golden_fixtures.py")
        self.assertEqual(gf.sha256_file(generator),
                         self.manifest["generator"]["sha256"])

    def test_files_are_canonical_and_use_lf(self):
        for name in sorted(os.listdir(CORPUS_DIR)):
            if not name.endswith(".json"):
                continue
            path = os.path.join(CORPUS_DIR, name)
            with open(path, "rb") as handle:
                raw = handle.read()
            self.assertNotIn(b"\r", raw, "{}: CRLF line ending".format(name))
            self.assertTrue(raw.endswith(b"\n"), "{}: no trailing newline".format(name))
            self.assertEqual(gf.canonical_bytes(json.loads(raw.decode("utf-8"))), raw,
                             "{}: not in canonical form".format(name))

    def test_canon_float_normalises_negative_zero(self):
        self.assertEqual(gf.canon_float(-0.0), 0.0)
        self.assertEqual(gf.canon_float(-1e-18), 0.0)
        self.assertNotEqual(math.copysign(1.0, gf.canon_float(-0.0)), -1.0)

    def test_canon_float_rejects_non_finite(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                gf.canon_float(bad)

    def test_no_negative_zero_anywhere_in_the_corpus(self):
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            for joint in payload["expected"]["joints"]:
                for value in joint["position_m"] + joint["orientation_wxyz"]:
                    self.assertFalse(
                        value == 0.0 and math.copysign(1.0, value) < 0.0,
                        "{}: {} carries -0.0".format(fixture_id, joint["name"]))


# --------------------------------------------------------------- corpus shape ---

class CorpusShapeTests(CorpusCase):
    def test_at_least_sixteen_fixtures(self):
        self.assertGreaterEqual(self.manifest["fixture_count"], 16)
        self.assertEqual(self.manifest["fixture_count"], len(self.manifest["fixtures"]))

    def test_ids_are_unique_and_well_formed(self):
        self.assertEqual(len(set(self.ids)), len(self.ids))
        for fixture_id in self.ids:
            self.assertRegex(fixture_id, r"^H05-\d{3}$")

    def test_every_required_family_is_present(self):
        families = {e["family"] for e in self.manifest["fixtures"]}
        for required in ("neutral", "open", "fist", "finger", "thumb-opposition",
                         "root-transform", "partial-invalid", "limits",
                         "quaternion-sign"):
            self.assertIn(required, families, "family {} is missing".format(required))

    def test_every_fixture_validates_against_the_published_schema(self):
        with open(os.path.join(CORPUS_DIR, "schema.json"), encoding="utf-8") as handle:
            schema = json.load(handle)
        for fixture_id in self.ids:
            try:
                validate(load_fixture(fixture_id), schema)
            except SchemaError as exc:
                self.fail("{} failed schema validation: {}".format(fixture_id, exc))

    def test_schema_rejects_a_broken_fixture(self):
        # The validator must be able to fail, or a passing test proves nothing.
        with open(os.path.join(CORPUS_DIR, "schema.json"), encoding="utf-8") as handle:
            schema = json.load(handle)
        broken = load_fixture("H05-001")
        del broken["expected"]["joints"][0]["position_m"]
        with self.assertRaises(SchemaError):
            validate(broken, schema)
        broken2 = load_fixture("H05-001")
        broken2["expected"]["joint_count"] = 25
        with self.assertRaises(SchemaError):
            validate(broken2, schema)

    def test_joint_names_and_indices_follow_the_contract(self):
        expected_names = list(rk.TRACKED_JOINT_ORDER[1:])
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            joints = payload["expected"]["joints"]
            self.assertEqual([j["name"] for j in joints], expected_names, fixture_id)
            self.assertEqual([j["index"] for j in joints], list(range(1, 27)), fixture_id)

    def test_all_numbers_are_finite(self):
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            for joint in payload["expected"]["joints"]:
                for value in joint["position_m"] + joint["orientation_wxyz"]:
                    self.assertTrue(math.isfinite(value),
                                    "{}: {} non-finite".format(fixture_id, joint["name"]))

    def test_orientations_are_unit_quaternions(self):
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            for joint in payload["expected"]["joints"]:
                norm = math.sqrt(sum(c * c for c in joint["orientation_wxyz"]))
                self.assertAlmostEqual(
                    norm, 1.0, places=9,
                    msg="{}: {} orientation norm {}".format(fixture_id, joint["name"], norm))

    def test_positions_stay_within_a_plausible_hand_scale(self):
        # A synthetic hand is ~0.2 m across; a position beyond 1 m from the
        # wrist means the frame or the units are wrong.
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            wrist = joint_of(payload, "Wrist")["position_m"]
            for joint in payload["expected"]["joints"]:
                d = math.sqrt(sum((a - b) ** 2
                                  for a, b in zip(joint["position_m"], wrist)))
                self.assertLess(d, 1.0,
                                "{}: {} is {:.3f} m from the wrist".format(
                                    fixture_id, joint["name"], d))

    def test_units_frame_and_tolerances_are_declared(self):
        self.assertEqual(self.manifest["units"], {"length": "m", "angle": "rad"})
        self.assertEqual(self.manifest["coordinate_frame"]["quaternion_order"],
                         "w, x, y, z")
        for key in ("position_m", "orientation_rad", "validity"):
            self.assertIn(key, self.manifest["tolerances"])
        for fixture_id in self.ids:
            payload = load_fixture(fixture_id)
            self.assertEqual(payload["units"], {"length": "m", "angle": "rad"})
            self.assertIn("coordinate_frame", payload)
            self.assertIn("sign-insensitive", payload["tolerances"]["orientation_compare"])

    def test_manifest_declares_synthetic_provenance_only(self):
        self.assertTrue(self.manifest["synthetic_only"])
        for entry in self.manifest["fixtures"]:
            self.assertTrue(entry["synthetic_only"])

    def test_handedness_values_are_valid(self):
        for fixture_id in self.ids:
            self.assertIn(load_fixture(fixture_id)["handedness"], ("right", "left"))

    def test_manifest_hash_rule_is_documented(self):
        self.assertIn("sha256", self.manifest["corpus_sha256_rule"].lower())
        self.assertEqual(gf.CORPUS_HASH_RULE, self.manifest["corpus_sha256_rule"])

    def test_no_undeclared_duplicate_poses(self):
        # A fixture whose expected block duplicates another pins nothing new.
        # One such duplicate is legitimate -- the Unity 'open' sample equals the
        # rest pose -- so a duplicate is allowed only when the fixture declares
        # duplicate_of and a reason.
        groups = {}
        for fixture_id in self.ids:
            key = json.dumps(load_fixture(fixture_id)["expected"], sort_keys=True)
            groups.setdefault(key, []).append(fixture_id)
        for members in groups.values():
            if len(members) == 1:
                continue
            first, rest = members[0], members[1:]
            for fixture_id in rest:
                payload = load_fixture(fixture_id)
                self.assertEqual(
                    payload["duplicate_of"], first,
                    "{} duplicates {} without declaring duplicate_of".format(
                        fixture_id, first))
                self.assertTrue(payload["duplicate_reason"],
                                "{} declares duplicate_of without a reason".format(fixture_id))
                self.assertTrue(any("equal" in inv or "neutral" in inv
                                    for inv in payload["invariants"]),
                                "{}: the duplicate is not documented in its invariants".format(
                                    fixture_id))
            # The first member must NOT claim to duplicate anything.
            self.assertIsNone(load_fixture(first)["duplicate_of"],
                              "{} is the first of its duplicate group".format(first))

    def test_at_least_twenty_five_distinct_poses(self):
        blocks = {json.dumps(load_fixture(i)["expected"], sort_keys=True)
                  for i in self.ids}
        self.assertGreaterEqual(len(blocks), 25,
                                "too many fixtures collapse to the same pose")

    def test_verify_reports_no_problems_on_the_committed_corpus(self):
        self.assertEqual(gf.verify(CORPUS_DIR), [])

    def test_verify_detects_a_tampered_fixture(self):
        # Prove the verifier can fail: corrupt a copy and confirm it is caught.
        tmp = tempfile.mkdtemp(prefix="h05-tamper-")
        try:
            for name in os.listdir(CORPUS_DIR):
                shutil.copy2(os.path.join(CORPUS_DIR, name), os.path.join(tmp, name))
            target = os.path.join(tmp, "H05-003.json")
            with open(target, "a", encoding="utf-8") as handle:
                handle.write("\n")
            problems = gf.verify(tmp)
            self.assertTrue(any("H05-003" in p for p in problems),
                            "tampering was not detected: {}".format(problems))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# -------------------------------------------------------------- golden values ---

class GoldenValueTests(CorpusCase):
    """Re-derive every expected number from the oracle and compare."""

    def _regenerate_payload(self, fixture_id):
        cases = {c["id"]: c for c in gf.build_cases()}
        return gf.evaluate(cases[fixture_id], self.model, self.offsets)

    def test_every_fixture_matches_a_fresh_oracle_evaluation(self):
        for fixture_id in self.ids:
            committed = load_fixture(fixture_id)
            fresh = self._regenerate_payload(fixture_id)
            self.assertEqual(committed["expected"], fresh["expected"],
                             "{}: expected block drifted from the oracle".format(fixture_id))

    def test_neutral_pose_puts_the_wrist_at_the_origin(self):
        payload = load_fixture("H05-001")
        self.assertEqual(joint_of(payload, "Wrist")["position_m"], [0.0, 0.0, 0.0])
        self.assertEqual(joint_of(payload, "Wrist")["orientation_wxyz"], [1.0, 0.0, 0.0, 0.0])
        self.assertEqual(payload["expected"]["valid_count"], 26)

    def test_neutral_pose_is_not_degenerate(self):
        # A generator that emitted zeros everywhere would pass the test above.
        payload = load_fixture("H05-001")
        lengths = [math.sqrt(sum(c * c for c in j["position_m"]))
                   for j in payload["expected"]["joints"]]
        self.assertGreater(max(lengths), 0.05,
                           "every joint sits near the origin: the pose is degenerate")

    def test_fist_flexes_more_than_open(self):
        def mean_tip_distance(fixture_id):
            payload = load_fixture(fixture_id)
            wrist = joint_of(payload, "Wrist")["position_m"]
            tips = ["ThumbTip", "IndexTip", "MiddleTip", "RingTip", "LittleTip"]
            return sum(
                math.sqrt(sum((a - b) ** 2 for a, b in
                              zip(joint_of(payload, t)["position_m"], wrist)))
                for t in tips) / len(tips)

        self.assertLess(mean_tip_distance("H05-004"), mean_tip_distance("H05-003"),
                        "the fist pose must be more closed than the open pose")

    def test_individual_finger_fixtures_move_only_the_driven_subtree(self):
        # A joint's own rotation moves its DESCENDANTS, not itself: its position
        # is fixed by its parent's transform. Measured on H05-006, flexing
        # IndexProximal moves IndexIntermediate/IndexDistal/IndexTip and leaves
        # IndexProximal exactly where it was.
        cases = {
            "H05-006": ("IndexProximal", ["IndexIntermediate", "IndexDistal", "IndexTip"]),
            "H05-007": ("MiddleProximal", ["MiddleIntermediate", "MiddleDistal", "MiddleTip"]),
            "H05-008": ("RingProximal", ["RingIntermediate", "RingDistal", "RingTip"]),
            "H05-009": ("LittleProximal", ["LittleIntermediate", "LittleDistal", "LittleTip"]),
        }
        neutral = load_fixture("H05-001")
        all_names = [j["name"] for j in neutral["expected"]["joints"]]
        for fixture_id, (root, descendants) in cases.items():
            payload = load_fixture(fixture_id)
            # Sanity: the driven joint really is an ancestor of each joint we
            # expect to move, so the expectation comes from the joint graph.
            self.assertTrue(
                rk.HandKinematicModel.is_ancestor(
                    rk.JOINT_INDEX[root], rk.JOINT_INDEX[descendants[-1]]),
                "{}: {} is not an ancestor of {}".format(
                    fixture_id, root, descendants[-1]))
            for name in descendants:
                before = joint_of(neutral, name)["position_m"]
                after = joint_of(payload, name)["position_m"]
                self.assertGreater(max_abs_diff(before, after), 1e-4,
                                   "{}: {} did not move".format(fixture_id, name))
            for name in all_names:
                if name in descendants:
                    continue
                before = joint_of(neutral, name)["position_m"]
                after = joint_of(payload, name)["position_m"]
                self.assertLess(max_abs_diff(before, after), 1e-12,
                                "{}: {} moved but is outside the driven subtree".format(
                                    fixture_id, name))

    def test_finger_fixtures_actually_differ_from_each_other(self):
        blocks = {}
        for fixture_id in ("H05-001", "H05-006", "H05-007", "H05-008", "H05-009"):
            blocks[fixture_id] = json.dumps(load_fixture(fixture_id)["expected"],
                                            sort_keys=True)
        self.assertEqual(len(set(blocks.values())), len(blocks),
                         "two per-finger fixtures produced the same pose")

    def test_thumb_flexion_differs_from_thumb_opposition(self):
        flex = load_fixture("H05-010")
        opposition = load_fixture("H05-011")
        self.assertIsNone(opposition["duplicate_of"])
        self.assertGreater(
            max_abs_diff(joint_of(flex, "ThumbTip")["position_m"],
                         joint_of(opposition, "ThumbTip")["position_m"]),
            1e-3, "opposition must not be the same pose as pure flexion")

    def test_spread_fixture_separates_the_fingertips_in_x(self):
        neutral = load_fixture("H05-001")
        spread = load_fixture("H05-013")
        tips = ["IndexTip", "MiddleTip", "RingTip", "LittleTip"]
        moved = []
        for name in tips:
            before = joint_of(neutral, name)["position_m"]
            after = joint_of(spread, name)["position_m"]
            delta = max_abs_diff(before, after)
            self.assertGreater(delta, 1e-4,
                               "{}: spread channel had no effect".format(name))
            moved.append(delta)
            # Spread is an X-plane separation in this frame.
            self.assertGreater(abs(after[0] - before[0]), 1e-4,
                               "{}: spread did not change X".format(name))
        self.assertGreater(min(moved), 1e-4)

    def test_root_translation_shifts_every_joint_by_exactly_the_offset(self):
        neutral = load_fixture("H05-001")
        translated = load_fixture("H05-015")
        offset = translated["inputs"]["root_position_m"]
        self.assertNotEqual(offset, [0.0, 0.0, 0.0])
        for joint in neutral["expected"]["joints"]:
            shifted = joint_of(translated, joint["name"])["position_m"]
            expected = [a + b for a, b in zip(joint["position_m"], offset)]
            self.assertLess(max_abs_diff(shifted, expected), 1e-12,
                            "{}: root translation not rigid".format(joint["name"]))
            # Orientation must be untouched by a pure translation.
            self.assertLess(sign_insensitive_quat_diff(
                joint_of(translated, joint["name"])["orientation_wxyz"],
                joint["orientation_wxyz"]), 1e-12)

    def test_root_rotation_preserves_distances_from_the_wrist(self):
        neutral = load_fixture("H05-001")
        rotated = load_fixture("H05-016")
        for joint in neutral["expected"]["joints"]:
            before = math.sqrt(sum(c * c for c in joint["position_m"]))
            after = math.sqrt(sum(c * c for c in
                                  joint_of(rotated, joint["name"])["position_m"]))
            self.assertAlmostEqual(before, after, places=9,
                                   msg="{}: rotation changed the radius".format(joint["name"]))

    def test_root_rotation_is_exactly_the_root_quaternion_applied_to_the_neutral_pose(self):
        # Convention-independent: with a zero root translation, rotating the
        # root must send every joint to quat_rotate(root_rotation, neutral).
        # This is stronger than guessing which way +Y maps +X.
        neutral = load_fixture("H05-001")
        rotated = load_fixture("H05-016")
        q = tuple(rotated["inputs"]["root_rotation_wxyz"])
        self.assertNotEqual(q, (1.0, 0.0, 0.0, 0.0))
        for joint in neutral["expected"]["joints"]:
            expected = rk.quat_rotate(q, tuple(joint["position_m"]))
            actual = joint_of(rotated, joint["name"])["position_m"]
            self.assertLess(max_abs_diff(expected, actual), 1e-9,
                            "{}: root rotation is not a rigid rotation".format(joint["name"]))

    def test_root_rotation_y90_maps_plus_x_to_plus_z(self):
        # Empirically established from the oracle for
        # quat_from_axis_angle((0,1,0), +90 deg) in this right-handed frame:
        # (x, y, z) -> (z, y, -x). Recorded so a frame change is caught.
        neutral = load_fixture("H05-001")
        rotated = load_fixture("H05-016")
        for joint in neutral["expected"]["joints"]:
            x, y, z = joint["position_m"]
            actual = joint_of(rotated, joint["name"])["position_m"]
            self.assertLess(max_abs_diff([z, y, -x], actual), 1e-9,
                            "{}: +Y 90deg is not (x,y,z)->(z,y,-x)".format(joint["name"]))


# --------------------------------------------------------- physical invariants ---

class MirrorTests(CorpusCase):
    PAIRS = (("H05-001", "H05-002"), ("H05-011", "H05-012"), ("H05-017", "H05-018"))

    def test_mirror_pairs_are_exact_under_mirror_point(self):
        for right_id, left_id in self.PAIRS:
            right = load_fixture(right_id)
            left = load_fixture(left_id)
            self.assertEqual(right["handedness"], "right")
            self.assertEqual(left["handedness"], "left")
            self.assertTrue(left["inputs"]["mirrored"])
            for joint in right["expected"]["joints"]:
                mirrored = rk.mirror_point(tuple(joint["position_m"]))
                actual = joint_of(left, joint["name"])["position_m"]
                self.assertLess(
                    max_abs_diff(mirrored, actual), 1e-12,
                    "{}/{}: {} is not the mirror".format(right_id, left_id, joint["name"]))

    def test_mirror_pairs_agree_on_orientation_up_to_sign(self):
        for right_id, left_id in self.PAIRS:
            right = load_fixture(right_id)
            left = load_fixture(left_id)
            for joint in right["expected"]["joints"]:
                mirrored = rk.mirror_quaternion(tuple(joint["orientation_wxyz"]))
                actual = joint_of(left, joint["name"])["orientation_wxyz"]
                self.assertLess(sign_insensitive_quat_diff(mirrored, actual), 1e-12,
                                "{}/{}: {} orientation mismatch".format(
                                    right_id, left_id, joint["name"]))

    def test_mirror_flips_x_and_preserves_y(self):
        right = load_fixture("H05-011")
        left = load_fixture("H05-012")
        flips = 0
        for joint in right["expected"]["joints"]:
            x_r = joint["position_m"][0]
            x_l = joint_of(left, joint["name"])["position_m"][0]
            y_r = joint["position_m"][1]
            y_l = joint_of(left, joint["name"])["position_m"][1]
            self.assertAlmostEqual(y_r, y_l, places=12)
            if abs(x_r) > 1e-6:
                self.assertAlmostEqual(x_r, -x_l, places=12)
                flips += 1
        self.assertGreater(flips, 0, "no joint had a non-zero X to flip")

    def test_mirror_point_is_an_involution(self):
        for joint in load_fixture("H05-011")["expected"]["joints"]:
            p = tuple(joint["position_m"])
            self.assertEqual(rk.mirror_point(rk.mirror_point(p)), p)

    def test_mirrored_fixture_records_the_mirrored_root(self):
        # Guard against the failure mode found while building the corpus:
        # mirroring the joints but not the root offsets the pair by 2*root.x.
        right = load_fixture("H05-017")
        left = load_fixture("H05-018")
        self.assertEqual(
            [round(v, 12) for v in rk.mirror_point(tuple(right["inputs"]["root_position_m"]))],
            left["inputs"]["root_position_m"])
        self.assertIn("root position", left["inputs"]["mirrored_scope"])


class QuaternionSignTests(CorpusCase):
    def test_q_and_minus_q_give_byte_identical_positions(self):
        plus = load_fixture("H05-019")
        minus = load_fixture("H05-020")
        for joint in plus["expected"]["joints"]:
            self.assertEqual(joint["position_m"],
                             joint_of(minus, joint["name"])["position_m"],
                             "{}: q and -q disagree on position".format(joint["name"]))

    def test_q_and_minus_q_orientations_are_exact_negations(self):
        plus = load_fixture("H05-019")
        minus = load_fixture("H05-020")
        for joint in plus["expected"]["joints"]:
            negated = [-c for c in joint["orientation_wxyz"]]
            self.assertLess(
                max_abs_diff(negated, joint_of(minus, joint["name"])["orientation_wxyz"]),
                1e-12, "{}: orientation is not the negation".format(joint["name"]))

    def test_the_two_sign_fixtures_are_actually_different_orientations(self):
        # Guards against a generator that normalised the sign away, which
        # would make the fixture pair vacuous.
        plus = load_fixture("H05-019")
        minus = load_fixture("H05-020")
        worst = max(max_abs_diff(j["orientation_wxyz"],
                                 joint_of(minus, j["name"])["orientation_wxyz"])
                    for j in plus["expected"]["joints"])
        self.assertGreater(worst, 1e-3,
                           "the two sign fixtures are identical; the case is vacuous")

    def test_positions_differ_from_the_neutral_pose(self):
        plus = load_fixture("H05-019")
        neutral = load_fixture("H05-001")
        worst = max(max_abs_diff(j["position_m"],
                                 joint_of(neutral, j["name"])["position_m"])
                    for j in plus["expected"]["joints"])
        self.assertGreater(worst, 1e-3, "the root rotation had no effect")


class ValidityTests(CorpusCase):
    def test_invalid_wrist_invalidates_all_twenty_six_joints(self):
        payload = load_fixture("H05-021")
        self.assertEqual(payload["expected"]["valid_count"], 0)
        for joint in payload["expected"]["joints"]:
            self.assertFalse(joint["valid"], "{} stayed valid".format(joint["name"]))
            if joint["name"] != "Wrist":
                self.assertIn("Wrist", joint["invalid_ancestors"])

    def test_index_intermediate_invalidity_propagates_downstream_only(self):
        payload = load_fixture("H05-022")
        self.assertFalse(joint_of(payload, "IndexIntermediate")["valid"])
        self.assertFalse(joint_of(payload, "IndexDistal")["valid"])
        self.assertFalse(joint_of(payload, "IndexTip")["valid"])
        self.assertIn("IndexIntermediate",
                      joint_of(payload, "IndexDistal")["invalid_ancestors"])
        self.assertIn("IndexIntermediate",
                      joint_of(payload, "IndexTip")["invalid_ancestors"])
        for name in ("Wrist", "Palm", "IndexProximal", "MiddleTip",
                     "RingTip", "LittleTip", "ThumbTip"):
            self.assertTrue(joint_of(payload, name)["valid"],
                            "{} should have stayed valid".format(name))

    def test_leaf_invalidity_does_not_propagate_sideways(self):
        payload = load_fixture("H05-023")
        self.assertEqual(payload["expected"]["valid_count"], 22)
        for name in ("IndexTip", "RingTip", "LittleDistal"):
            self.assertFalse(joint_of(payload, name)["valid"], name)
        # LittleTip hangs below LittleDistal, so it inherits the invalidity.
        self.assertFalse(joint_of(payload, "LittleTip")["valid"])
        self.assertIn("LittleDistal",
                      joint_of(payload, "LittleTip")["invalid_ancestors"])
        for name in ("IndexDistal", "RingDistal", "LittleProximal",
                     "MiddleTip", "ThumbTip", "Wrist"):
            self.assertTrue(joint_of(payload, name)["valid"],
                            "{} should have stayed valid".format(name))

    def test_fully_valid_fixtures_report_twenty_six_valid(self):
        for fixture_id in ("H05-001", "H05-003", "H05-004", "H05-006",
                           "H05-017", "H05-019", "H05-024", "H05-025"):
            self.assertEqual(load_fixture(fixture_id)["expected"]["valid_count"], 26,
                             "{}: expected every joint valid".format(fixture_id))

    def test_invalid_ancestor_lists_are_sorted_and_deduplicated(self):
        for fixture_id in self.ids:
            for joint in load_fixture(fixture_id)["expected"]["joints"]:
                names = joint["invalid_ancestors"]
                self.assertEqual(names, sorted(names), fixture_id)
                self.assertEqual(len(names), len(set(names)), fixture_id)


class LimitsTests(CorpusCase):
    def test_lower_and_upper_corners_are_inside_the_bounds(self):
        lo, hi = gf.bounds_vectors()
        self.assertEqual(self.model.bounds_violations(lo), [])
        self.assertEqual(self.model.bounds_violations(hi), [])

    def test_lower_and_upper_corners_differ(self):
        lower = load_fixture("H05-024")
        upper = load_fixture("H05-025")
        worst = max(max_abs_diff(j["position_m"],
                                 joint_of(upper, j["name"])["position_m"])
                    for j in lower["expected"]["joints"])
        self.assertGreater(worst, 1e-2,
                           "the limit corners produced the same pose")

    def test_clamped_fixture_starts_out_of_bounds(self):
        payload = load_fixture("H05-026")
        self.assertTrue(payload["inputs"]["clamp_applied"])
        self.assertTrue(self.model.bounds_violations(payload["inputs"]["params_rad"]),
                        "the raw parameters were already in bounds; the case is vacuous")
        self.assertEqual(
            self.model.bounds_violations(payload["inputs"]["params_clamped_rad"]), [])

    def test_clamped_expected_pose_equals_the_pose_of_the_clamped_parameters(self):
        payload = load_fixture("H05-026")
        rotations = self.model.rotations_from_params(payload["inputs"]["params_clamped_rad"])
        result = rk.forward_kinematics(self.model, joint_rotations=rotations)
        for joint in payload["expected"]["joints"]:
            index = rk.JOINT_INDEX[joint["name"]]
            self.assertLess(
                max_abs_diff(result.positions[index], joint["position_m"]), 1e-9,
                "{}: clamped pose mismatch".format(joint["name"]))

    def test_clamping_preserves_in_bounds_values(self):
        lo, hi = gf.bounds_vectors()
        already = [0.5 * (a + b) for a, b in zip(lo, hi)]
        self.assertEqual(self.model.clamp_params(already), already)

    def test_forward_kinematics_refuses_clamp_to_bounds_for_quaternion_input(self):
        # Documents the contract the corpus relies on: clamping is an explicit
        # parameter step, never a hidden side effect of forward_kinematics.
        with self.assertRaises(ValueError):
            rk.forward_kinematics(self.model, joint_rotations={}, clamp_to_bounds=True)


class CorpusHashStabilityTests(CorpusCase):
    def test_corpus_hash_is_pinned(self):
        # If this changes, every downstream Unity parity check must be re-based
        # deliberately rather than silently.
        self.assertEqual(
            self.manifest["corpus_sha256"],
            "7db73ebce8d0e505e691237b11891b061d4ffa3e083890874f5ef518f983dbec")
        self.assertEqual(self.manifest["corpus_version"], gf.CORPUS_VERSION)
        self.assertEqual(self.manifest["fixture_count"], 26)

    def test_fixture_ids_are_the_expected_set(self):
        self.assertEqual(
            self.ids,
            ["H05-{:03d}".format(n) for n in range(1, 27)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
