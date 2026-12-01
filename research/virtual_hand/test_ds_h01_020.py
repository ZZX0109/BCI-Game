"""Tests for the DS-H01-020 anatomical constraint manifest and validator.

Run with either of:

    python -m unittest research.virtual_hand.test_ds_h01_020 -v
    python -m unittest discover -s research/virtual_hand -p "test_ds_h01_020.py" -v

Two things are not taken on trust.

**The mirror check is asserted to have content.** An earlier version compared
each manifest against its own mirror. Because mirroring is *defined* by
negation, that comparison is true by construction and could never fail -- a
vacuous check that reported "no mirror problems" for every input, including
deliberately broken ones. The fault matrix caught it by showing a 0.00 detection
rate for a fault family that was definitely being injected.
``MirrorCheckHasContentTests`` now asserts the check FIRES on an asymmetric
axis interval, so the tautology cannot come back.

**The baselines are scored on the same matrix as the full validator.** A
comparison where the baselines are credited with a check they do not perform is
not a comparison, so every family -- including scale -- is scored by asking each
validator rather than by scoring the fault directly.

Every test is deterministic: no randomness, no clock, no network, no
third-party package.
"""

import json
import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_HERE))
for _candidate in (_HERE, _REPO_ROOT):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import anatomy_constraints as ac  # noqa: E402
import anatomy_scenarios as sc  # noqa: E402


def refusal_code(callable_, *args, **kwargs):
    try:
        callable_(*args, **kwargs)
    except ac.ConstraintRefusal as exc:
        return exc.code
    raise AssertionError("expected a ConstraintRefusal, got a result")


def base_payload():
    return {
        "manifest_id": "test-manifest",
        "version": "1.0.0",
        "sources": {
            "s1": {"grade": ac.EVIDENCE_SYNTHETIC, "population": "synthetic_ref"},
        },
        "constraints": [
            {"joint_id": 1, "kind": ac.KIND_BONE_LENGTH, "unit": "m",
             "nominal": 0.05, "interval": [0.04, 0.06], "source": "s1"},
        ],
    }


# ------------------------------------------------------------------ sources ---

class SourceRefTests(unittest.TestCase):
    def test_every_grade_is_declared_and_distinct(self):
        self.assertEqual(len(set(ac.ALL_EVIDENCE_GRADES)), 4)
        self.assertEqual(set(ac.ALLOWED_USE), set(ac.ALL_EVIDENCE_GRADES))

    def test_synthetic_may_regress_but_never_admit(self):
        source = ac.SourceRef("s", ac.EVIDENCE_SYNTHETIC, "synthetic_ref")
        self.assertTrue(source.permits(ac.USE_REGRESSION))
        self.assertFalse(source.permits(ac.USE_ADMISSION))

    def test_inferred_may_justify_nothing(self):
        source = ac.SourceRef("s", ac.EVIDENCE_INFERRED, "synthetic_ref")
        self.assertFalse(source.permits(ac.USE_REGRESSION))
        self.assertFalse(source.permits(ac.USE_ADMISSION))

    def test_published_may_admit_and_needs_a_citation(self):
        self.assertTrue(ac.SourceRef("s", ac.EVIDENCE_PUBLISHED, "adult_ref",
                                     citation="c").permits(ac.USE_ADMISSION))
        self.assertEqual(
            refusal_code(ac.SourceRef, "s", ac.EVIDENCE_PUBLISHED, "adult_ref"),
            ac.REFUSAL_UNSOURCED)

    def test_measured_may_admit(self):
        self.assertTrue(ac.SourceRef("s", ac.EVIDENCE_MEASURED, "subject_ref")
                        .permits(ac.USE_ADMISSION))

    def test_an_unknown_grade_is_refused(self):
        self.assertEqual(
            refusal_code(ac.SourceRef, "s", "GUESSED", "adult_ref"),
            ac.REFUSAL_UNKNOWN_GRADE)

    def test_a_universal_population_claim_is_refused(self):
        # No anatomical dataset describes every human.
        self.assertEqual(
            refusal_code(ac.SourceRef, "s", ac.EVIDENCE_PUBLISHED,
                         ac.UNIVERSAL_SCOPE, citation="c"),
            ac.REFUSAL_UNIVERSAL_POPULATION)

    def test_a_blank_source_id_is_refused(self):
        self.assertEqual(refusal_code(ac.SourceRef, "", ac.EVIDENCE_SYNTHETIC,
                                      "synthetic_ref"),
                         ac.REFUSAL_UNSOURCED)

    def test_a_missing_population_scope_is_refused(self):
        self.assertEqual(refusal_code(ac.SourceRef, "s", ac.EVIDENCE_SYNTHETIC, ""),
                         ac.REFUSAL_MALFORMED)


# --------------------------------------------------------------- constraints ---

class ConstraintTests(unittest.TestCase):
    def _source(self):
        return ac.SourceRef("s", ac.EVIDENCE_SYNTHETIC, "synthetic_ref")

    def test_a_well_formed_constraint_constructs(self):
        c = ac.Constraint(1, ac.KIND_BONE_LENGTH, "m", 0.05, (0.04, 0.06),
                          self._source())
        self.assertAlmostEqual(c.width, 0.02, places=12)
        self.assertTrue(c.contains(0.05))
        self.assertFalse(c.contains(0.07))

    def test_the_wrong_unit_for_a_kind_is_refused(self):
        # A ROM in metres is a unit error, not a convertible quantity.
        self.assertEqual(
            refusal_code(ac.Constraint, 1, ac.KIND_ROM, "m", 0.0, (-1.0, 1.0),
                         self._source()),
            ac.REFUSAL_UNIT_MISMATCH)

    def test_an_unknown_unit_is_refused(self):
        self.assertEqual(
            refusal_code(ac.Constraint, 1, ac.KIND_BONE_LENGTH, "cm", 5.0,
                         (4.0, 6.0), self._source()),
            ac.REFUSAL_UNKNOWN_UNIT)

    def test_an_unknown_kind_is_refused(self):
        self.assertEqual(
            refusal_code(ac.Constraint, 1, "vibes", "m", 0.05, (0.04, 0.06),
                         self._source()),
            ac.REFUSAL_MALFORMED)

    def test_a_nominal_outside_its_own_interval_is_refused(self):
        self.assertEqual(
            refusal_code(ac.Constraint, 1, ac.KIND_BONE_LENGTH, "m", 0.5,
                         (0.04, 0.06), self._source()),
            ac.REFUSAL_MALFORMED)

    def test_an_inverted_interval_is_refused(self):
        self.assertEqual(
            refusal_code(ac.Constraint, 1, ac.KIND_BONE_LENGTH, "m", 0.05,
                         (0.06, 0.04), self._source()),
            ac.REFUSAL_MALFORMED)

    def test_non_finite_values_are_refused(self):
        for bad in (float("nan"), float("inf")):
            self.assertEqual(
                refusal_code(ac.Constraint, 1, ac.KIND_BONE_LENGTH, "m", bad,
                             (0.04, 0.06), self._source()),
                ac.REFUSAL_MALFORMED)

    def test_a_missing_interval_is_refused(self):
        self.assertEqual(
            refusal_code(ac.Constraint, 1, ac.KIND_BONE_LENGTH, "m", 0.05, None,
                         self._source()),
            ac.REFUSAL_MISSING_UNCERTAINTY)

    def test_every_kind_has_exactly_one_admissible_unit(self):
        self.assertEqual(set(ac.REQUIRED_UNIT), set(ac.ALL_KINDS))
        self.assertEqual(ac.REQUIRED_UNIT[ac.KIND_BONE_LENGTH], "m")
        self.assertEqual(ac.REQUIRED_UNIT[ac.KIND_ROM], "rad")
        self.assertEqual(ac.REQUIRED_UNIT[ac.KIND_AXIS], "1")


# ------------------------------------------------------------------ loading ---

class LoadManifestTests(unittest.TestCase):
    def test_a_minimal_manifest_loads(self):
        manifest = ac.load_manifest(base_payload())
        self.assertEqual(manifest.manifest_id, "test-manifest")
        self.assertEqual(len(manifest.constraints), 1)

    def test_a_json_string_loads(self):
        manifest = ac.load_manifest(json.dumps(base_payload()))
        self.assertEqual(len(manifest.for_joint(1)), 1)
        # One bone length is not full coverage: a joint needs every required
        # kind, so a partial joint is deliberately NOT counted as covered.
        self.assertFalse(manifest.kinds_for_joint(1) >= set(ac.ALL_KINDS))
        self.assertEqual(manifest.coverage, 0.0)
        self.assertIn(1, manifest.missing_joints())

    def test_required_keys_are_enforced(self):
        for key in ("manifest_id", "version", "sources", "constraints"):
            payload = base_payload()
            del payload[key]
            self.assertEqual(refusal_code(ac.load_manifest, payload),
                             ac.REFUSAL_MALFORMED, key)

    def test_a_constraint_without_a_source_is_refused(self):
        payload = base_payload()
        del payload["constraints"][0]["source"]
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_UNSOURCED)

    def test_a_constraint_citing_an_undeclared_source_is_refused(self):
        payload = base_payload()
        payload["constraints"][0]["source"] = "not-declared"
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_UNKNOWN_SOURCE)

    def test_a_constraint_without_an_interval_is_refused(self):
        payload = base_payload()
        del payload["constraints"][0]["interval"]
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_MISSING_UNCERTAINTY)

    def test_a_joint_outside_the_frozen_layout_is_refused(self):
        for bad in (0, 27, 100, -1):
            payload = base_payload()
            payload["constraints"][0]["joint_id"] = bad
            self.assertEqual(refusal_code(ac.load_manifest, payload),
                             ac.REFUSAL_UNKNOWN_JOINT, bad)

    def test_a_non_integer_joint_id_is_refused(self):
        payload = base_payload()
        payload["constraints"][0]["joint_id"] = "1"
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_UNKNOWN_JOINT)

    def test_an_unknown_layout_is_refused(self):
        payload = base_payload()
        payload["layout_id"] = "some.other.layout"
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_MALFORMED)

    def test_a_bad_payload_type_is_refused(self):
        self.assertEqual(refusal_code(ac.load_manifest, 42),
                         ac.REFUSAL_MALFORMED)

    def test_round_trip_through_the_document_form(self):
        manifest = ac.synthetic_manifest()
        again = ac.load_manifest(manifest.as_dict())
        self.assertEqual(again.as_dict(), manifest.as_dict())


# -------------------------------------------------------------------- corpus ---

class CorpusTests(unittest.TestCase):
    def test_the_synthetic_manifest_covers_all_26_joints(self):
        manifest = ac.synthetic_manifest()
        self.assertEqual(manifest.coverage, 1.0)
        self.assertEqual(len(manifest.covered_joints()), 26)
        self.assertEqual(manifest.missing_joints(), [])

    def test_coverage_uses_the_26_joint_denominator_not_a_caller_length(self):
        # Supplying 27 joints must not be possible; the manifest refuses ids
        # outside 1..26 rather than widening its own denominator.
        self.assertEqual(ac.REAL_JOINT_COUNT, 26)
        self.assertEqual(ac.LEGACY_SLOT_COUNT, 27)
        self.assertEqual(ac.JOINT_IDS, tuple(range(1, 27)))
        self.assertEqual(len(ac.JOINT_NAMES), 27)
        self.assertEqual(ac.JOINT_NAMES[0], "Invalid")

    def test_joint_names_match_the_frozen_h18_layout(self):
        self.assertEqual(ac.JOINT_NAMES[1], "Wrist")
        self.assertEqual(ac.JOINT_NAMES[2], "Palm")
        self.assertEqual(ac.JOINT_NAMES[26], "LittleTip")

    def test_coverage_falls_as_joints_are_dropped(self):
        for kept in (26, 20, 13, 1, 0):
            manifest = ac.synthetic_manifest(joint_count=kept)
            self.assertAlmostEqual(manifest.coverage, kept / 26.0, places=12)

    def test_the_corpus_is_synthetic_and_nothing_else(self):
        manifest = ac.synthetic_manifest()
        grades = {c.source.grade for c in manifest.constraints}
        self.assertEqual(grades, {ac.EVIDENCE_SYNTHETIC})
        # A synthetic corpus must not be admissible as an engineering bound.
        self.assertEqual(
            refusal_code(manifest.require_use, ac.USE_ADMISSION),
            ac.REFUSAL_GRADE_USE_MISMATCH)

    def test_the_published_corpus_carries_a_citation_and_a_scope(self):
        manifest = ac.published_manifest()
        source = manifest.sources["published-anatomy-v1"]
        self.assertEqual(source.grade, ac.EVIDENCE_PUBLISHED)
        self.assertTrue(source.citation)
        self.assertNotEqual(source.population, ac.UNIVERSAL_SCOPE)


# ------------------------------------------------------------------ mirror ---

class MirrorCheckHasContentTests(unittest.TestCase):
    """The regression that matters: the mirror check must be able to fail."""

    def test_a_symmetric_axis_interval_passes(self):
        validator = ac.ConstraintValidator()
        self.assertEqual(validator.check_axis_mirror(ac.synthetic_manifest()), [])

    def test_an_asymmetric_axis_interval_is_flagged(self):
        # (0.1, 1.0) admits no negated value, so the manifest cannot describe
        # the mirrored hand. The pre-fix check could never report this.
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MIRROR,
                           target_joint=1)
        problems = ac.ConstraintValidator().check_axis_mirror(broken)
        self.assertTrue(problems, "the mirror check reported no problems")
        self.assertTrue(any("joint 1" in p for p in problems), problems)
        self.assertTrue(any("symmetric" in p for p in problems), problems)

    def test_the_broken_manifest_is_otherwise_internally_consistent(self):
        # If the construction itself raised, the check would be untested.
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MIRROR,
                           target_joint=1)
        axis = [c for c in broken.for_joint(1) if c.kind == ac.KIND_AXIS][0]
        self.assertLessEqual(axis.interval[0], axis.nominal)
        self.assertLessEqual(axis.nominal, axis.interval[1])

    def test_validate_all_reports_the_mirror_fault(self):
        # The check must run as part of validation, not only when asked for.
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MIRROR,
                           target_joint=5)
        results = ac.ConstraintValidator().validate_all(broken)
        joint5 = [r for r in results if r.joint_id == 5][0]
        self.assertFalse(joint5.ok)
        self.assertIn(ac.REFUSAL_MIRROR_MISMATCH, joint5.refusals)

    def test_involution_holds_and_is_documented_as_non_detecting(self):
        # It is a structural check, and the docstring says so: it holds even for
        # a broken manifest, which is exactly why it cannot be the fault check.
        validator = ac.ConstraintValidator()
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MIRROR)
        self.assertTrue(validator.check_mirror_involution(broken))
        self.assertTrue(validator.check_axis_mirror(broken))


class MirrorGeometryTests(unittest.TestCase):
    def test_mirroring_flips_handedness(self):
        manifest = ac.synthetic_manifest()
        self.assertEqual(manifest.mirrored().handedness, ac.HANDEDNESS_LEFT)
        self.assertEqual(manifest.mirrored().mirrored().handedness,
                         ac.HANDEDNESS_RIGHT)

    def test_bone_lengths_are_invariant_under_mirroring(self):
        manifest = ac.synthetic_manifest()
        original = {c.joint_id: c.nominal for c in manifest.constraints
                    if c.kind == ac.KIND_BONE_LENGTH}
        mirrored = {c.joint_id: c.nominal for c in manifest.mirrored().constraints
                    if c.kind == ac.KIND_BONE_LENGTH}
        self.assertEqual(original, mirrored)

    def test_rom_intervals_are_invariant_under_mirroring(self):
        manifest = ac.synthetic_manifest()
        original = {c.joint_id: c.interval for c in manifest.constraints
                    if c.kind == ac.KIND_ROM}
        mirrored = {c.joint_id: c.interval for c in manifest.mirrored().constraints
                    if c.kind == ac.KIND_ROM}
        self.assertEqual(original, mirrored)

    def test_axis_nominals_negate_and_intervals_swap(self):
        manifest = ac.synthetic_manifest()
        mirrored = {c.joint_id: c for c in manifest.mirrored().constraints
                    if c.kind == ac.KIND_AXIS}
        for constraint in manifest.constraints:
            if constraint.kind != ac.KIND_AXIS:
                continue
            other = mirrored[constraint.joint_id]
            self.assertAlmostEqual(other.nominal, -constraint.nominal, places=12)
            self.assertAlmostEqual(other.interval[0], -constraint.interval[1],
                                   places=12)
            self.assertAlmostEqual(other.interval[1], -constraint.interval[0],
                                   places=12)

    def test_mirroring_does_not_mutate_the_original(self):
        manifest = ac.synthetic_manifest()
        before = manifest.as_dict()
        manifest.mirrored()
        self.assertEqual(manifest.as_dict(), before)

    def test_an_unknown_handedness_is_refused(self):
        self.assertEqual(
            refusal_code(ac.AnatomyConstraintManifest, "m", "1.0.0",
                         handedness="either"),
            ac.REFUSAL_HANDEDNESS_MISMATCH)


# ------------------------------------------------------------------ validate ---

class ValidateJointTests(unittest.TestCase):
    def _validator(self, **kwargs):
        return ac.ConstraintValidator(use=ac.USE_REGRESSION,
                                      population=ac.SYNTHETIC_POPULATION, **kwargs)

    def test_a_complete_synthetic_manifest_validates_for_regression(self):
        results = self._validator().validate_all(ac.synthetic_manifest())
        self.assertTrue(all(r.ok for r in results))
        self.assertEqual(len(results), 26)

    def test_the_same_manifest_is_refused_for_admission(self):
        results = ac.ConstraintValidator(
            use=ac.USE_ADMISSION, population=ac.SYNTHETIC_POPULATION
        ).validate_all(ac.synthetic_manifest())
        self.assertFalse(any(r.ok for r in results))
        self.assertTrue(all(ac.REFUSAL_GRADE_USE_MISMATCH in r.refusals
                            for r in results))

    def test_a_published_manifest_validates_for_admission(self):
        results = ac.ConstraintValidator(
            use=ac.USE_ADMISSION, population="adult_general_reference"
        ).validate_all(ac.published_manifest())
        self.assertTrue(all(r.ok for r in results))

    def test_a_wrong_subject_population_is_refused(self):
        results = ac.ConstraintValidator(
            use=ac.USE_REGRESSION, population="paediatric_reference"
        ).validate_all(ac.synthetic_manifest())
        self.assertFalse(any(r.ok for r in results))
        self.assertTrue(all(ac.REFUSAL_POPULATION_MISMATCH in r.refusals
                            for r in results))

    def test_an_unsourced_constraint_is_refused_at_validation_time(self):
        # It must not be possible to bypass provenance by constructing the
        # object directly and never calling load_manifest.
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_UNSOURCE,
                           target_joint=3)
        result = self._validator().validate_joint(broken, 3)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_UNKNOWN_SOURCE, result.refusals)

    def test_a_missing_joint_is_reported(self):
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MISSING_JOINT,
                           target_joint=7)
        result = self._validator().validate_joint(broken, 7)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_MISSING_JOINT, result.refusals)

    def test_an_unknown_joint_is_reported_not_raised(self):
        result = self._validator().validate_joint(ac.synthetic_manifest(), 99)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_UNKNOWN_JOINT, result.refusals)

    def test_a_unit_mutation_cannot_even_be_constructed(self):
        # A wrong unit is refused by Constraint.__post_init__, so this fault is
        # caught by the type before any validator sees it. Comparing validators
        # on it would be meaningless, which is why the matrix reports it at the
        # construction stage instead.
        self.assertEqual(
            refusal_code(ac.mutate, ac.synthetic_manifest(), ac.MUTATION_UNIT,
                         target_joint=4),
            ac.REFUSAL_UNIT_MISMATCH)

    def test_a_bad_unit_is_refused_by_the_loader(self):
        payload = ac.synthetic_manifest().as_dict()
        payload["constraints"][0]["unit"] = "cm"
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_UNKNOWN_UNIT)

    def test_an_axis_declared_in_metres_is_refused_by_the_loader(self):
        payload = ac.synthetic_manifest().as_dict()
        for entry in payload["constraints"]:
            if entry["kind"] == ac.KIND_AXIS:
                entry["unit"] = "m"
                break
        self.assertEqual(refusal_code(ac.load_manifest, payload),
                         ac.REFUSAL_UNIT_MISMATCH)

    def test_an_unknown_use_is_refused(self):
        self.assertEqual(refusal_code(ac.ConstraintValidator, use="whatever"),
                         ac.REFUSAL_MALFORMED)


# --------------------------------------------------------------------- scale ---

class NormalizeScaleTests(unittest.TestCase):
    def test_a_matching_span_gives_one(self):
        self.assertAlmostEqual(ac.normalize_scale(0.18, 0.18), 1.0, places=12)

    def test_the_ratio_is_measured_over_population(self):
        self.assertAlmostEqual(ac.normalize_scale(0.27, 0.18), 1.5, places=12)

    def test_an_outlier_is_refused_not_clamped(self):
        self.assertEqual(
            refusal_code(ac.normalize_scale, 0.72, 0.18, (0.5, 2.0)),
            ac.REFUSAL_SCALE_OUTLIER)

    def test_a_low_outlier_is_refused(self):
        self.assertEqual(
            refusal_code(ac.normalize_scale, 0.045, 0.18, (0.5, 2.0)),
            ac.REFUSAL_SCALE_OUTLIER)

    def test_a_zero_population_span_is_refused(self):
        self.assertEqual(refusal_code(ac.normalize_scale, 0.18, 0.0),
                         ac.REFUSAL_MALFORMED)

    def test_a_negative_span_is_refused(self):
        self.assertEqual(refusal_code(ac.normalize_scale, -0.18, 0.18),
                         ac.REFUSAL_MALFORMED)

    def test_non_finite_spans_are_refused(self):
        for bad in (float("nan"), float("inf")):
            self.assertEqual(refusal_code(ac.normalize_scale, bad, 0.18),
                             ac.REFUSAL_MALFORMED)

    def test_an_inferred_source_may_not_justify_a_normalisation(self):
        source = ac.SourceRef("s", ac.EVIDENCE_INFERRED, "synthetic_ref")
        self.assertEqual(
            refusal_code(ac.normalize_scale, 0.18, 0.18, (0.5, 2.0), source),
            ac.REFUSAL_GRADE_USE_MISMATCH)

    def test_a_synthetic_source_may_justify_a_normalisation(self):
        source = ac.SourceRef("s", ac.EVIDENCE_SYNTHETIC, "synthetic_ref")
        self.assertAlmostEqual(
            ac.normalize_scale(0.18, 0.18, (0.5, 2.0), source), 1.0, places=12)

    def test_the_scale_case_helper_never_raises(self):
        manifest = ac.synthetic_manifest()
        self.assertTrue(ac.scale_case(manifest, 0.18, 0.18)["ok"])
        bad = ac.scale_case(manifest, 0.72, 0.18)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["refusal"], ac.REFUSAL_SCALE_OUTLIER)


# ----------------------------------------------------------------- baselines ---

class BaselineTests(unittest.TestCase):
    def test_the_baselines_are_distinct_and_named(self):
        names = {v.name for v in sc._validators(ac.USE_REGRESSION)}
        self.assertEqual(names, {"accept_all", "bounds_only", "coverage_only",
                                 "full"})

    def test_accept_all_accepts_an_unsourced_manifest(self):
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_UNSOURCE)
        validator = ac.AcceptAllValidator(use=ac.USE_REGRESSION,
                                          population=ac.SYNTHETIC_POPULATION)
        self.assertTrue(validator.validate_joint(broken, 1).ok)

    def test_bounds_only_accepts_an_unsourced_manifest(self):
        # This is the point of the baseline: it looks diligent and still waves
        # a value with no declared provenance through.
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_UNSOURCE,
                           target_joint=1)
        validator = ac.BoundsOnlyValidator(use=ac.USE_REGRESSION,
                                           population=ac.SYNTHETIC_POPULATION)
        self.assertTrue(validator.validate_joint(broken, 1).ok)

    def test_bounds_only_accepts_a_joint_with_no_constraints(self):
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MISSING_JOINT,
                           target_joint=1)
        validator = ac.BoundsOnlyValidator(use=ac.USE_REGRESSION,
                                           population=ac.SYNTHETIC_POPULATION)
        self.assertTrue(validator.validate_joint(broken, 1).ok)

    def test_coverage_only_finds_a_missing_joint(self):
        broken = ac.mutate(ac.synthetic_manifest(), ac.MUTATION_MISSING_JOINT,
                           target_joint=1)
        validator = ac.CoverageOnlyValidator(use=ac.USE_REGRESSION,
                                             population=ac.SYNTHETIC_POPULATION)
        self.assertFalse(validator.validate_joint(broken, 1).ok)

    def test_the_baselines_do_not_claim_checks_they_lack(self):
        for factory in (ac.AcceptAllValidator, ac.BoundsOnlyValidator,
                        ac.CoverageOnlyValidator):
            instance = factory(use=ac.USE_REGRESSION)
            self.assertFalse(instance.applies_mirror_check, factory.__name__)
            self.assertFalse(instance.applies_scale_check, factory.__name__)
        full = ac.ConstraintValidator(use=ac.USE_REGRESSION)
        self.assertTrue(full.applies_mirror_check)
        self.assertTrue(full.applies_scale_check)


# ------------------------------------------------------------------ results ---

class ScenarioMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = sc.build_results()

    def _validation_families(self):
        return [f for f, entry in self.results["fault_summary"].items()
                if entry["stage"] == "validation"]

    def _construction_families(self):
        return [f for f, entry in self.results["fault_summary"].items()
                if entry["stage"] == "construction"]

    def test_every_fault_family_is_present(self):
        self.assertEqual(set(self.results["fault_summary"]),
                         set(ac.ALL_MUTATIONS))
        self.assertEqual(set(self.results["fault_stage"]), set(ac.ALL_MUTATIONS))

    def test_at_least_three_ablation_families(self):
        self.assertGreaterEqual(len(self.results["ablations"]), 3)

    def test_there_are_at_least_four_validation_families(self):
        self.assertGreaterEqual(len(self._validation_families()), 4)

    def test_the_full_validator_detects_every_validation_family(self):
        for family in self._validation_families():
            entry = self.results["fault_summary"][family]
            self.assertEqual(entry["rate_full"], 1.0, family)
            self.assertGreater(entry["cases"], 0, family)

    def test_construction_families_are_caught_by_the_type(self):
        self.assertTrue(self._construction_families())
        for family in self._construction_families():
            entry = self.results["fault_summary"][family]
            self.assertEqual(entry["caught_at_construction"], entry["cases"],
                             family)
            # Validators are not compared on this family, and the entry says so
            # rather than reporting a zero that would look like a miss.
            self.assertIsNone(entry["rate_full"], family)
            self.assertIn("compar", entry["note"], family)

    def test_the_baselines_are_scored_on_the_same_matrix(self):
        # If a baseline were credited with a check it does not perform, the
        # comparison would be meaningless. accept_all must catch nothing at all.
        for family in self._validation_families():
            entry = self.results["fault_summary"][family]
            self.assertEqual(entry["detected_accept_all"], 0, family)

    def test_bounds_only_catches_none_of_the_provenance_families(self):
        for family in (ac.MUTATION_UNSOURCE, ac.MUTATION_POPULATION,
                       ac.MUTATION_MIRROR, ac.MUTATION_SCALE):
            entry = self.results["fault_summary"][family]
            self.assertEqual(entry["stage"], "validation", family)
            self.assertEqual(entry["rate_bounds_only"], 0.0, family)

    def test_coverage_only_catches_only_the_missing_joint_family(self):
        for family in self._validation_families():
            entry = self.results["fault_summary"][family]
            expected = 1.0 if family == ac.MUTATION_MISSING_JOINT else 0.0
            self.assertEqual(entry["rate_coverage_only"], expected, family)

    def test_the_loader_refusal_contract_matches_every_case(self):
        cases = self.results["loader_refusal_scenarios"]
        self.assertGreaterEqual(len(cases), 8)
        for case in cases:
            self.assertTrue(case["matches"],
                            "{}: expected {}, got {}".format(
                                case["case_id"], case["expected"], case["got"]))

    def test_the_full_validator_strictly_dominates_every_baseline(self):
        acceptance = self.results["acceptance"]
        self.assertGreater(acceptance["full_detection_total"],
                           acceptance["bounds_only_detection_total"])
        self.assertGreater(acceptance["full_detection_total"],
                           acceptance["coverage_only_detection_total"]
                           if "coverage_only_detection_total" in acceptance
                           else acceptance["accept_all_detection_total"])
        self.assertEqual(acceptance["accept_all_detection_total"], 0)

    def test_every_ablation_shows_its_capability_contributes(self):
        for row in self.results["ablations"]:
            self.assertTrue(row["detects_with_capability"], row["ablation"])
            self.assertFalse(row["detects_without_capability"], row["ablation"])

    def test_the_acceptance_metrics_are_all_true(self):
        acceptance = self.results["acceptance"]
        self.assertTrue(acceptance["full_validator_catches_every_family"])
        self.assertTrue(acceptance["unsourced_values_refused"])
        self.assertTrue(acceptance["mirror_mutations_detected"])
        self.assertTrue(acceptance["scale_mutations_detected"])
        self.assertTrue(acceptance["synthetic_refused_for_admission"])
        self.assertEqual(acceptance["coverage_at_full_corpus"], 1.0)
        self.assertEqual(acceptance["joint_count_covered"], 26)

    def test_a_synthetic_manifest_is_refused_for_admission(self):
        rows = [c for c in self.results["nominal_scenarios"]
                if c["case_id"] == "synthetic_manifest_admission"]
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["full_accepts"])

    def test_no_result_contains_a_non_finite_number(self):
        def walk(node):
            if isinstance(node, float):
                self.assertTrue(math.isfinite(node), node)
            elif isinstance(node, dict):
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(self.results)

    def test_the_results_are_deterministic(self):
        first = sc.canonical_json(sc.build_results())
        second = sc.canonical_json(sc.build_results())
        self.assertEqual(first, second)

    def test_the_canonical_json_is_canonical(self):
        payload = sc.canonical_json(self.results)
        self.assertNotIn("\r", payload)
        self.assertTrue(payload.endswith("\n"))
        self.assertEqual(sc.canonical_json(json.loads(payload)), payload)

    def test_the_results_state_their_limitations(self):
        self.assertTrue(self.results["limitations"])
        joined = " ".join(self.results["limitations"]).lower()
        self.assertIn("synthetic", joined)
        self.assertIn("no device", joined)

    def test_the_layout_in_the_results_is_the_frozen_one(self):
        layout = self.results["layout"]
        self.assertEqual(layout["real_joint_count"], 26)
        self.assertEqual(layout["legacy_slot_count"], 27)
        self.assertEqual(layout["layout_version"], "1.4.3")


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# Three reproducible admission/provenance bypasses were found by independent
# review despite the 91 tests above passing. Each test below fails on the
# pre-rework implementation and pins the corrected behaviour.


class SourceLinkageBypassTests(unittest.TestCase):
    """Sharing a source ID must not be enough to inherit its provenance."""

    def _manifest_with_carried_source(self, carried):
        """A manifest declaring a SYNTHETIC source but carrying ``carried``."""
        manifest = ac.synthetic_manifest()
        constraints = [c for c in manifest.constraints
                       if not (c.joint_id == 1
                               and c.kind == ac.KIND_BONE_LENGTH)]
        constraints.append(ac.Constraint(1, ac.KIND_BONE_LENGTH, "m", 0.05,
                                         (0.04, 0.06), carried))
        return ac.AnatomyConstraintManifest(
            manifest_id=manifest.manifest_id, version=manifest.version,
            sources=dict(manifest.sources), constraints=constraints,
            handedness=manifest.handedness,
            scale_interval=manifest.scale_interval,
            scale_source=manifest.scale_source)

    def test_a_published_source_smuggled_under_a_synthetic_id_is_refused(self):
        # The pre-fix check only asked whether the ID was declared, so a
        # constraint could carry its own PUBLISHED grade under the SYNTHETIC
        # source's ID and reach an admission decision on a grade the manifest
        # never declared.
        smuggled = ac.SourceRef(ac.SYNTHETIC_SOURCE_ID, ac.EVIDENCE_PUBLISHED,
                                ac.SYNTHETIC_POPULATION, citation="forged")
        manifest = self._manifest_with_carried_source(smuggled)
        result = ac.ConstraintValidator(
            use=ac.USE_ADMISSION,
            population=ac.SYNTHETIC_POPULATION).validate_joint(manifest, 1)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_SOURCE_MISMATCH, result.refusals)

    def test_an_inferred_source_smuggled_under_a_synthetic_id_is_refused(self):
        smuggled = ac.SourceRef(ac.SYNTHETIC_SOURCE_ID, ac.EVIDENCE_INFERRED,
                                ac.SYNTHETIC_POPULATION)
        manifest = self._manifest_with_carried_source(smuggled)
        result = ac.ConstraintValidator(
            use=ac.USE_REGRESSION,
            population=ac.SYNTHETIC_POPULATION).validate_joint(manifest, 1)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_SOURCE_MISMATCH, result.refusals)

    def test_a_population_change_under_the_same_id_is_refused(self):
        # Same grade, different scope: still not the declared source.
        smuggled = ac.SourceRef(ac.SYNTHETIC_SOURCE_ID, ac.EVIDENCE_SYNTHETIC,
                                "some_other_population")
        manifest = self._manifest_with_carried_source(smuggled)
        result = ac.ConstraintValidator(
            use=ac.USE_REGRESSION,
            population=ac.SYNTHETIC_POPULATION).validate_joint(manifest, 1)
        self.assertFalse(result.ok)
        self.assertIn(ac.REFUSAL_SOURCE_MISMATCH, result.refusals)

    def test_a_field_equal_source_is_accepted(self):
        # The positive control: exact linkage must still pass.
        declared = ac.synthetic_manifest().sources[ac.SYNTHETIC_SOURCE_ID]
        manifest = self._manifest_with_carried_source(declared)
        result = ac.ConstraintValidator(
            use=ac.USE_REGRESSION,
            population=ac.SYNTHETIC_POPULATION).validate_joint(manifest, 1)
        self.assertTrue(result.ok, result.detail)

    def test_a_scale_source_not_field_equal_is_refused_at_construction(self):
        manifest = ac.synthetic_manifest()
        forged = ac.SourceRef(ac.SYNTHETIC_SOURCE_ID, ac.EVIDENCE_PUBLISHED,
                              ac.SYNTHETIC_POPULATION, citation="forged")
        with self.assertRaises(ac.ConstraintRefusal) as ctx:
            ac.AnatomyConstraintManifest(
                manifest_id="m", version="1.0.0", sources=dict(manifest.sources),
                constraints=list(manifest.constraints),
                scale_interval=(0.5, 2.0), scale_source=forged)
        self.assertEqual(ctx.exception.code, ac.REFUSAL_SOURCE_MISMATCH)


class ScaleUseBypassTests(unittest.TestCase):
    """Scale permission must follow the caller's use, not a hard-coded one."""

    def test_a_synthetic_scale_source_is_refused_for_admission(self):
        # normalize_scale hard-coded USE_REGRESSION, so this passed.
        manifest = ac.synthetic_manifest()
        validator = ac.ConstraintValidator(
            use=ac.USE_ADMISSION, population=ac.SYNTHETIC_POPULATION)
        ok, code = validator.check_scale(manifest, 0.18, 0.18)
        self.assertFalse(ok)
        self.assertEqual(code, ac.REFUSAL_GRADE_USE_MISMATCH)

    def test_a_synthetic_scale_source_still_passes_regression(self):
        manifest = ac.synthetic_manifest()
        validator = ac.ConstraintValidator(
            use=ac.USE_REGRESSION, population=ac.SYNTHETIC_POPULATION)
        ok, code = validator.check_scale(manifest, 0.18, 0.18)
        self.assertTrue(ok, code)

    def test_normalize_scale_honours_its_use_argument(self):
        source = ac.SourceRef("s", ac.EVIDENCE_SYNTHETIC, "synthetic_ref")
        self.assertAlmostEqual(
            ac.normalize_scale(0.18, 0.18, (0.5, 2.0), source,
                               use=ac.USE_REGRESSION), 1.0, places=12)
        self.assertEqual(
            refusal_code(ac.normalize_scale, 0.18, 0.18, (0.5, 2.0), source,
                         use=ac.USE_ADMISSION),
            ac.REFUSAL_GRADE_USE_MISMATCH)

    def test_normalize_scale_rejects_an_unknown_use(self):
        self.assertEqual(
            refusal_code(ac.normalize_scale, 0.18, 0.18, (0.5, 2.0), None,
                         use="whatever"),
            ac.REFUSAL_MALFORMED)

    def test_require_scale_use_refuses_synthetic_for_admission(self):
        manifest = ac.synthetic_manifest()
        self.assertEqual(
            refusal_code(manifest.require_scale_use, ac.USE_ADMISSION),
            ac.REFUSAL_GRADE_USE_MISMATCH)
        manifest.require_scale_use(ac.USE_REGRESSION)

    def test_a_published_scale_source_passes_admission(self):
        # The positive control for the scale path.
        manifest = ac.published_manifest()
        ok, code = ac.ConstraintValidator(
            use=ac.USE_ADMISSION,
            population="adult_general_reference").check_scale(manifest, 0.18, 0.18)
        self.assertTrue(ok, code)


class ScaleSourceRoundTripTests(unittest.TestCase):
    """Saving and loading must not drop scale provenance."""

    def test_as_dict_carries_the_scale_source_id(self):
        manifest = ac.synthetic_manifest()
        document = manifest.as_dict()
        self.assertIn("scale_source", document)
        self.assertEqual(document["scale_source"], ac.SYNTHETIC_SOURCE_ID)

    def test_load_manifest_restores_the_scale_source(self):
        manifest = ac.synthetic_manifest()
        restored = ac.load_manifest(manifest.as_dict())
        self.assertIsNotNone(restored.scale_source,
                            "scale provenance was dropped on round-trip")
        self.assertEqual(restored.scale_source, manifest.scale_source)

    def test_a_round_trip_preserves_admission_refusal_for_scale(self):
        # If the round-trip dropped scale_source, the grade check would be
        # skipped (no source means no permission check) and this would pass.
        manifest = ac.synthetic_manifest()
        restored = ac.load_manifest(manifest.as_dict())
        ok, code = ac.ConstraintValidator(
            use=ac.USE_ADMISSION,
            population=ac.SYNTHETIC_POPULATION).check_scale(restored, 0.18, 0.18)
        self.assertFalse(ok)
        self.assertEqual(code, ac.REFUSAL_GRADE_USE_MISMATCH)

    def test_a_null_scale_source_survives_the_round_trip(self):
        manifest = ac.synthetic_manifest()
        stripped = ac.AnatomyConstraintManifest(
            manifest_id=manifest.manifest_id, version=manifest.version,
            sources=dict(manifest.sources), constraints=list(manifest.constraints),
            scale_interval=manifest.scale_interval, scale_source=None)
        document = stripped.as_dict()
        self.assertIsNone(document["scale_source"])
        restored = ac.load_manifest(document)
        self.assertIsNone(restored.scale_source)

    def test_an_undeclared_scale_source_is_refused_by_the_loader(self):
        document = ac.synthetic_manifest().as_dict()
        document["scale_source"] = "ghost-source"
        self.assertEqual(refusal_code(ac.load_manifest, document),
                         ac.REFUSAL_UNKNOWN_SOURCE)


class ScaleAdmissionControlTests(unittest.TestCase):
    """The machine matrix must contain a scale admission POSITIVE control."""

    @classmethod
    def setUpClass(cls):
        cls.results = sc.build_results()

    def test_the_controls_are_present(self):
        controls = self.results["scale_admission_controls"]
        self.assertGreaterEqual(len(controls), 4)
        ids = {c["case_id"] for c in controls}
        self.assertIn("published_scale_admission_allowed", ids)
        self.assertIn("synthetic_scale_admission_refused", ids)

    def test_every_control_matches_its_expectation(self):
        for control in self.results["scale_admission_controls"]:
            self.assertTrue(control["matches_expectation"],
                            "{}: accepted={} expected={} refusal={}".format(
                                control["case_id"], control["accepted"],
                                control["expected_accepted"], control["refusal"]))

    def test_there_is_a_positive_control_as_well_as_a_negative_one(self):
        controls = self.results["scale_admission_controls"]
        self.assertTrue(any(c["expected_accepted"] and c["accepted"]
                            for c in controls),
                        "a validator that refused every admission scale check "
                        "would score perfectly")
        self.assertTrue(any((not c["expected_accepted"]) and not c["accepted"]
                            for c in controls))

    def test_the_acceptance_block_records_the_controls(self):
        acceptance = self.results["acceptance"]
        self.assertTrue(acceptance["scale_admission_controls_all_match"])
        self.assertGreaterEqual(acceptance["scale_admission_controls_count"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
