#!/usr/bin/env python3
"""Deterministic scenario matrix for the DS-H01-020 anatomy constraint manifest.

Runs the nominal corpus, the two graded corpora, the full fault matrix and the
scale/ablation families through four validators, and emits one canonical JSON
document. Nothing here is random: every case is enumerated, so two runs produce
byte-identical output.

Why four validators rather than one
-----------------------------------
"The validator agrees with itself" is not evidence. Each baseline is a real
alternative implementation of the same job, and the comparison is only
interesting where they disagree:

``accept_all``    no refusal contract at all. Catches nothing.
``bounds_only``   numeric ranges only -- the state the task spec describes as
                  the current one. Catches a gross outlier while accepting a
                  fully unsourced or wrongly scoped bound, which is worse than
                  catching nothing because it looks diligent.
``coverage_only`` every joint present, nothing about values or provenance.
``full``          provenance, unit, scope, uncertainty, mirror and scale.

The reported quantity is therefore **detection rate per fault family**, not a
single accuracy number, so a baseline cannot hide behind a good average.

Synthetic values only. No device, patient or clinical claim is made.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import anatomy_constraints as ac  # noqa: E402

RESULTS_SCHEMA = "neuralife.virtual-hand.anatomy-constraint-results/1.0.0"
RESULTS_VERSION = "DS-H01-020-1.0.0"
FLOAT_DIGITS = 12

#: The subject population the validator is asked about. A constraint scoped to
#: a different population is a mismatch; that is how "adult mean used as
#: universal" becomes detectable rather than merely regrettable.
SUBJECT_POPULATION = ac.SYNTHETIC_POPULATION

#: Fault families, in a fixed order so the JSON is stable.
FAULT_FAMILIES = (
    ac.MUTATION_UNSOURCE,
    ac.MUTATION_POPULATION,
    ac.MUTATION_MIRROR,
    ac.MUTATION_MISSING_JOINT,
    ac.MUTATION_UNIT,
    ac.MUTATION_SCALE,
)

#: Where each family is caught. ``construction`` means the type system refuses
#: the fault before any validator can even see it, which is strictly stronger
#: than detecting it later -- but it also means comparing validators on that
#: family would be meaningless, so the matrix reports it separately instead of
#: pretending all four started from the same line.
FAULT_STAGE = {
    ac.MUTATION_UNIT: "construction",
    ac.MUTATION_UNSOURCE: "validation",
    ac.MUTATION_POPULATION: "validation",
    ac.MUTATION_MIRROR: "validation",
    ac.MUTATION_MISSING_JOINT: "validation",
    ac.MUTATION_SCALE: "validation",
}

#: Nominal scenario grid. Joints are sampled across the whole hand, not just
#: the wrist, so a validator that only ever looks at joint 1 cannot pass.
SCENARIO_JOINTS = (1, 2, 6, 11, 16, 21, 26)


def _round(value, digits=FLOAT_DIGITS):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite value cannot be serialised: {!r}".format(value))
    rounded = round(number, digits)
    return 0.0 if rounded == 0.0 else rounded


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True,
                      separators=(",", ":")) + "\n"


def _validators(use):
    """Instantiate every validator with the same use and subject scope."""
    return [
        ac.AcceptAllValidator(use=use, population=SUBJECT_POPULATION),
        ac.BoundsOnlyValidator(use=use, population=SUBJECT_POPULATION),
        ac.CoverageOnlyValidator(use=use, population=SUBJECT_POPULATION),
        ac.ConstraintValidator(use=use, population=SUBJECT_POPULATION),
    ]


def _run_validators(manifest, use=ac.USE_REGRESSION):
    """Return per-validator outcome for one manifest."""
    outcome = {}
    for validator in _validators(use):
        try:
            results = validator.validate_all(manifest)
        except ac.ConstraintRefusal as refusal:
            outcome[validator.name] = {"accepted": False,
                                      "refused_at": refusal.code,
                                      "rejected_joints": len(ac.JOINT_IDS)}
            continue
        rejected = [r for r in results if not r.ok]
        codes = sorted({code for r in rejected for code in r.refusals})
        outcome[validator.name] = {
            "accepted": not rejected,
            "refused_at": None,
            "rejected_joints": len(rejected),
            "codes": codes,
        }
    return outcome


def _detects(outcome, name):
    return not outcome[name]["accepted"]


def nominal_scenarios():
    """Corpus scenarios: the manifest as built, plus the graded variants."""
    rows = []
    synthetic = ac.synthetic_manifest()
    published = ac.published_manifest()
    cases = [
        ("synthetic_manifest", synthetic, ac.USE_REGRESSION),
        ("published_manifest_regression", published, ac.USE_REGRESSION),
        ("published_manifest_admission", published, ac.USE_ADMISSION),
        ("synthetic_manifest_admission", synthetic, ac.USE_ADMISSION),
    ]
    for case_id, manifest, use in cases:
        outcome = _run_validators(manifest, use)
        rows.append({
            "case_id": case_id,
            "use": use,
            "coverage": _round(manifest.coverage),
            "missing_joints": manifest.missing_joints(),
            "outcome": outcome,
            "full_accepts": outcome["full"]["accepted"],
            "note": ("a SYNTHETIC manifest may pass a regression check and must "
                     "still be refused for an admission decision"
                     if case_id == "synthetic_manifest_admission"
                     else None),
        })
    return rows


def coverage_scenarios():
    """Coverage must fall when joints are dropped, against the 26-joint layout."""
    rows = []
    for kept in (26, 25, 20, 13, 1, 0):
        manifest = ac.synthetic_manifest(joint_count=kept)
        rows.append({
            "joints_supplied": kept,
            "coverage": _round(manifest.coverage),
            "covered_joints": len(manifest.covered_joints()),
            "missing_joints": manifest.missing_joints(),
            "missing_count": len(manifest.missing_joints()),
        })
    return rows


def hand_and_layout_scenarios():
    """Both hands, and the refusal of anything outside the frozen layout."""
    rows = []
    for handedness in ac.ALL_HANDEDNESS:
        manifest = ac.synthetic_manifest(handedness=handedness)
        validator = ac.ConstraintValidator(use=ac.USE_REGRESSION,
                                           population=SUBJECT_POPULATION)
        mirrored = manifest.mirrored()
        rows.append({
            "handedness": handedness,
            "coverage": _round(manifest.coverage),
            "mirror_involution": validator.check_mirror_involution(manifest),
            "axis_mirror_problems": validator.check_axis_mirror(manifest),
            "mirrored_handedness": mirrored.handedness,
            "mirroring_twice_restores": mirrored.mirrored().as_dict() == manifest.as_dict(),
        })
    return rows


def fault_matrix():
    """One row per (fault family, scenario), with every validator scored.

    Scale faults are not per-joint, so that family contributes one row per
    scale case rather than one row per joint. Every family -- including scale --
    is scored by asking each VALIDATOR, so the baselines cannot be credited
    with a check they do not perform.
    """
    rows = []
    reference = ac.synthetic_manifest()
    validators = _validators(ac.USE_REGRESSION)

    for family in FAULT_FAMILIES:
        if family == ac.MUTATION_SCALE:
            for label, measured, population in (
                    ("nominal", 0.18, 0.18),
                    ("outlier_high", 0.72, 0.18),
                    ("outlier_low", 0.045, 0.18),
                    ("zero_population", 0.18, 0.0)):
                row = {"family": family, "joint_id": None, "case": label}
                for validator in validators:
                    ok, code = validator.check_scale(reference, measured,
                                                     population)
                    row["detects_" + validator.name] = not ok
                    row["refusal_" + validator.name] = code
                row["full_detects"] = row["detects_full"]
                rows.append(row)
            continue

        for joint in SCENARIO_JOINTS:
            if FAULT_STAGE[family] == "construction":
                # The type refuses this before a manifest exists, so there is no
                # validator comparison to make. Recording it as detected by
                # every validator would overstate them; recording it as missed
                # would understate the design. It is reported as what it is.
                try:
                    ac.mutate(reference, family, target_joint=joint)
                    raised = None
                except ac.ConstraintRefusal as refusal:
                    raised = refusal.code
                rows.append({
                    "family": family, "joint_id": joint, "case": "construct",
                    "stage": "construction",
                    "refused_by": "Constraint.__post_init__",
                    "refusal": raised,
                    "caught_at_construction": raised is not None,
                    "detects_accept_all": None,
                    "detects_bounds_only": None,
                    "detects_coverage_only": None,
                    "detects_full": None,
                })
                continue

            try:
                mutated = ac.mutate(reference, family, target_joint=joint)
            except ac.ConstraintRefusal as refusal:
                rows.append({"family": family, "joint_id": joint,
                             "case": "construct", "stage": "construction",
                             "refused_by": "mutate",
                             "refusal": refusal.code,
                             "caught_at_construction": True,
                             "detects_accept_all": None,
                             "detects_bounds_only": None,
                             "detects_coverage_only": None,
                             "detects_full": None})
                continue
            outcome = _run_validators(mutated)
            row = {"family": family, "joint_id": joint, "case": "joint",
                   "stage": "validation", "outcome": outcome}
            for name in ("accept_all", "bounds_only", "coverage_only", "full"):
                row["detects_" + name] = _detects(outcome, name)
            row["full_detects"] = row["detects_full"]
            rows.append(row)
    return rows


def fault_summary(fault_rows):
    """Detection rate per family, split by the stage that catches it."""
    summary = {}
    for family in FAULT_FAMILIES:
        family_rows = [r for r in fault_rows if r["family"] == family]
        active = [r for r in family_rows if r.get("case") != "nominal"]
        stage = FAULT_STAGE[family]
        entry = {"cases": len(active), "stage": stage}
        if stage == "construction":
            caught = sum(1 for r in active if r.get("caught_at_construction"))
            entry["caught_at_construction"] = caught
            entry["refusal"] = active[0].get("refusal") if active else None
            entry["note"] = ("refused by the type before any validator runs, so "
                             "the four validators are not comparable on this "
                             "family")
            for name in ("accept_all", "bounds_only", "coverage_only", "full"):
                entry["detected_" + name] = None
                entry["rate_" + name] = None
            summary[family] = entry
            continue
        for name in ("accept_all", "bounds_only", "coverage_only", "full"):
            detected = sum(1 for r in active if r.get("detects_" + name))
            entry["detected_" + name] = detected
            entry["rate_" + name] = _round(detected / len(active)) if active else 0.0
        summary[family] = entry
    return summary


def payload_refusal_scenarios():
    """The loader's own refusal contract, tested at the payload level.

    The unit family cannot be built as an object at all, so the check that a bad
    unit is refused has to be exercised through ``load_manifest`` on a raw
    document. A loader that accepted these would make every downstream
    guarantee meaningless.
    """
    good = ac.synthetic_manifest().as_dict()
    cases = []

    def attempt(case_id, payload, expected):
        try:
            ac.load_manifest(payload)
            got = None
        except ac.ConstraintRefusal as refusal:
            got = refusal.code
        cases.append({"case_id": case_id, "expected": expected, "got": got,
                      "matches": got == expected})

    attempt("nominal_document", copy.deepcopy(good), None)

    bad_unit = copy.deepcopy(good)
    bad_unit["constraints"][0]["unit"] = "cm"
    attempt("unit_centimetres", bad_unit, ac.REFUSAL_UNKNOWN_UNIT)

    axis_in_metres = copy.deepcopy(good)
    for entry in axis_in_metres["constraints"]:
        if entry["kind"] == ac.KIND_AXIS:
            entry["unit"] = "m"
            break
    attempt("axis_in_metres", axis_in_metres, ac.REFUSAL_UNIT_MISMATCH)

    no_source = copy.deepcopy(good)
    del no_source["constraints"][0]["source"]
    attempt("missing_source", no_source, ac.REFUSAL_UNSOURCED)

    undeclared = copy.deepcopy(good)
    undeclared["constraints"][0]["source"] = "ghost-source"
    attempt("undeclared_source", undeclared, ac.REFUSAL_UNKNOWN_SOURCE)

    no_interval = copy.deepcopy(good)
    del no_interval["constraints"][0]["interval"]
    attempt("missing_interval", no_interval, ac.REFUSAL_MISSING_UNCERTAINTY)

    bad_joint = copy.deepcopy(good)
    bad_joint["constraints"][0]["joint_id"] = 27
    attempt("joint_27_outside_layout", bad_joint, ac.REFUSAL_UNKNOWN_JOINT)

    universal = copy.deepcopy(good)
    universal["sources"][ac.SYNTHETIC_SOURCE_ID]["population"] = ac.UNIVERSAL_SCOPE
    attempt("universal_population", universal, ac.REFUSAL_UNIVERSAL_POPULATION)

    uncited = copy.deepcopy(good)
    uncited["sources"][ac.SYNTHETIC_SOURCE_ID]["grade"] = ac.EVIDENCE_PUBLISHED
    uncited["sources"][ac.SYNTHETIC_SOURCE_ID]["citation"] = None
    attempt("published_without_citation", uncited, ac.REFUSAL_UNSOURCED)

    return cases


def ablation_families():
    """What each single check contributes, by removing it from the full one.

    An ablation here is a validator with exactly one capability switched off,
    so the drop in detection is attributable to that capability rather than to
    a general weakening.
    """
    reference = ac.synthetic_manifest()
    adults = ac.mutate(reference, ac.MUTATION_POPULATION, target_joint=1)
    unsourced = ac.mutate(reference, ac.MUTATION_UNSOURCE, target_joint=1)
    mirrored = ac.mutate(reference, ac.MUTATION_MIRROR, target_joint=1)
    missing = ac.mutate(reference, ac.MUTATION_MISSING_JOINT, target_joint=1)

    rows = []
    # scope off: validate without a subject population
    no_scope = ac.ConstraintValidator(use=ac.USE_REGRESSION, population=None)
    rows.append({
        "ablation": "population_scope_disabled",
        "fault": ac.MUTATION_POPULATION,
        "detects_with_capability": ac.ConstraintValidator(
            use=ac.USE_REGRESSION,
            population=SUBJECT_POPULATION).validate_joint(adults, 1).ok is False,
        "detects_without_capability": no_scope.validate_joint(adults, 1).ok is False,
    })
    # provenance off: bounds_only
    bounds = ac.BoundsOnlyValidator(use=ac.USE_REGRESSION,
                                    population=SUBJECT_POPULATION)
    full = ac.ConstraintValidator(use=ac.USE_REGRESSION,
                                  population=SUBJECT_POPULATION)
    rows.append({
        "ablation": "provenance_declaration_disabled",
        "fault": ac.MUTATION_UNSOURCE,
        "detects_with_capability": full.validate_joint(unsourced, 1).ok is False,
        "detects_without_capability": bounds.validate_joint(unsourced, 1).ok is False,
    })
    # coverage off: a validator that treats a joint with no constraints as fine
    # (BoundsOnlyValidator does exactly that), so the drop is attributable to
    # the coverage requirement rather than to a general weakening.
    rows.append({
        "ablation": "coverage_requirement_disabled",
        "fault": ac.MUTATION_MISSING_JOINT,
        "detects_with_capability": full.validate_joint(missing, 1).ok is False,
        "detects_without_capability": bounds.validate_joint(missing, 1).ok is False,
    })
    # mirror off: the symmetry check on axis intervals
    mirrored_full = full.check_axis_mirror(mirrored)
    rows.append({
        "ablation": "mirror_symmetry_check_disabled",
        "fault": ac.MUTATION_MIRROR,
        "detects_with_capability": len(mirrored_full) > 0,
        "detects_without_capability": ac.BoundsOnlyValidator(
            use=ac.USE_REGRESSION,
            population=SUBJECT_POPULATION).applies_mirror_check,
    })
    return rows


def scale_admission_controls():
    """Positive AND negative controls for the scale path under ADMISSION.

    The machine matrix previously had no case where a scale normalisation was
    legitimately allowed to justify an admission, so a validator that refused
    every admission scale check would have scored perfectly. A positive control
    is what makes the negative one mean something.
    """
    published = ac.published_manifest()
    synthetic = ac.synthetic_manifest()
    rows = []
    for case_id, manifest, use, expect_ok in (
            ("published_scale_admission_allowed", published, ac.USE_ADMISSION, True),
            ("synthetic_scale_admission_refused", synthetic, ac.USE_ADMISSION, False),
            ("synthetic_scale_regression_allowed", synthetic,
             ac.USE_REGRESSION, True),
            ("published_scale_regression_allowed", published,
             ac.USE_REGRESSION, True)):
        validator = ac.ConstraintValidator(use=use, population=(
            "adult_general_reference" if manifest is published
            else SUBJECT_POPULATION))
        ok, code = validator.check_scale(manifest, 0.18, 0.18)
        rows.append({
            "case_id": case_id, "use": use,
            "scale_source_grade": (manifest.scale_source.grade
                                   if manifest.scale_source else None),
            "accepted": ok, "refusal": code,
            "expected_accepted": expect_ok,
            "matches_expectation": ok == expect_ok,
        })
    return rows


def build_results():
    fault_rows = fault_matrix()
    nominal = nominal_scenarios()
    coverage = coverage_scenarios()
    hands = hand_and_layout_scenarios()
    summary = fault_summary(fault_rows)

    # Acceptance metrics the spec names explicitly.
    validation_families = [f for f in FAULT_FAMILIES
                           if FAULT_STAGE[f] == "validation"]
    construction_families = [f for f in FAULT_FAMILIES
                             if FAULT_STAGE[f] == "construction"]
    full_catches_all = all(summary[f]["rate_full"] == 1.0
                           for f in validation_families)
    construction_all_caught = all(
        summary[f]["caught_at_construction"] == summary[f]["cases"]
        for f in construction_families)
    unsourced_refused = (
        summary[ac.MUTATION_UNSOURCE]["rate_full"] == 1.0
        and summary[ac.MUTATION_UNSOURCE]["rate_accept_all"] == 0.0)
    mirror_detected = summary[ac.MUTATION_MIRROR]["rate_full"] == 1.0
    scale_detected = summary[ac.MUTATION_SCALE]["rate_full"] == 1.0
    admission_case = [c for c in nominal
                      if c["case_id"] == "synthetic_manifest_admission"][0]
    loader_cases = payload_refusal_scenarios()
    loader_all_match = all(c["matches"] for c in loader_cases)
    scale_controls = scale_admission_controls()
    scale_controls_match = all(c["matches_expectation"] for c in scale_controls)

    return {
        "schema": RESULTS_SCHEMA,
        "version": RESULTS_VERSION,
        "units": {"length": "m", "angle": "rad", "scale": "1"},
        "seed_policy": "no randomness; every case is enumerated",
        "layout": {"layout_id": ac.LAYOUT_ID, "layout_version": ac.LAYOUT_VERSION,
                   "real_joint_count": ac.REAL_JOINT_COUNT,
                   "legacy_slot_count": ac.LEGACY_SLOT_COUNT,
                   "first_joint_id": ac.FIRST_JOINT_ID,
                   "last_joint_id": ac.LAST_JOINT_ID},
        "subject_population": SUBJECT_POPULATION,
        "fault_families": list(FAULT_FAMILIES),
        "fault_stage": dict(FAULT_STAGE),
        "scenario_joints": list(SCENARIO_JOINTS),
        "nominal_scenarios": nominal,
        "coverage_scenarios": coverage,
        "hand_scenarios": hands,
        "loader_refusal_scenarios": loader_cases,
        "scale_admission_controls": scale_controls,
        "fault_matrix": fault_rows,
        "fault_summary": summary,
        "ablations": ablation_families(),
        "acceptance": {
            "coverage_at_full_corpus": _round(
                ac.synthetic_manifest().coverage),
            "joint_count_covered": len(ac.synthetic_manifest().covered_joints()),
            "full_validator_catches_every_family": full_catches_all,
            "construction_families_all_caught": construction_all_caught,
            "validation_family_count": len(validation_families),
            "construction_family_count": len(construction_families),
            "loader_refusals_all_match": loader_all_match,
            "scale_admission_controls_all_match": scale_controls_match,
            "scale_admission_controls_count": len(scale_controls),
            "loader_refusal_case_count": len(loader_cases),
            "unsourced_values_refused": unsourced_refused,
            "mirror_mutations_detected": mirror_detected,
            "scale_mutations_detected": scale_detected,
            "synthetic_refused_for_admission": not admission_case["full_accepts"],
            "accept_all_detection_total": sum(
                summary[f]["detected_accept_all"] or 0 for f in validation_families),
            "bounds_only_detection_total": sum(
                summary[f]["detected_bounds_only"] or 0
                for f in validation_families),
            "coverage_only_detection_total": sum(
                summary[f]["detected_coverage_only"] or 0
                for f in validation_families),
            "full_detection_total": sum(
                summary[f]["detected_full"] or 0 for f in validation_families),
            "total_validation_fault_cases": sum(
                summary[f]["cases"] for f in validation_families),
            "total_construction_fault_cases": sum(
                summary[f]["cases"] for f in construction_families),
        },
        "limitations": [
            "All constraint values are SYNTHETIC placeholders. Nothing here is "
            "an anthropometric measurement and none of it may be reported as a "
            "population bound.",
            "The PUBLISHED corpus carries a placeholder citation. A real "
            "deployment must supply the actual source and population scope.",
            "No device, patient or clinical claim is made; no human data was "
            "used and nothing was downloaded.",
            "The fault matrix tests the refusal contract, not the accuracy of "
            "any anatomical value: a validator that refuses everything would "
            "score perfectly on it, which is why the nominal scenarios are "
            "reported alongside.",
            "Unit errors are caught at construction rather than by any "
            "validator, so that family is reported separately and the four "
            "validators are not compared on it.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run the DS-H01-020 anatomy constraint scenario matrix")
    parser.add_argument("--output", default=None,
                        help="write the canonical JSON results here")
    parser.add_argument("--print", dest="do_print", action="store_true")
    args = parser.parse_args(argv)

    results = build_results()
    payload = canonical_json(results)

    if args.output:
        directory = os.path.dirname(os.path.abspath(args.output))
        os.makedirs(directory, exist_ok=True)
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        print("wrote {} ({} bytes)".format(args.output,
                                           len(payload.encode("utf-8"))))

    if args.do_print or not args.output:
        acc = results["acceptance"]
        print("coverage            : {:.4f} ({}/26 joints)".format(
            acc["coverage_at_full_corpus"], acc["joint_count_covered"]))
        print("validation fault cases : {} over {} families".format(
            acc["total_validation_fault_cases"], acc["validation_family_count"]))
        print("construction fault cases: {} over {} families (caught by the type)".format(
            acc["total_construction_fault_cases"], acc["construction_family_count"]))
        print("detections accept_all / bounds_only / coverage_only / full : "
              "{} / {} / {} / {}".format(
                  acc["accept_all_detection_total"],
                  acc["bounds_only_detection_total"],
                  acc["coverage_only_detection_total"],
                  acc["full_detection_total"]))
        print("loader refusals all match : {} ({} cases)".format(
            acc["loader_refusals_all_match"], acc["loader_refusal_case_count"]))
        print("full catches all validation families : {}".format(
            acc["full_validator_catches_every_family"]))
        print("construction families all caught     : {}".format(
            acc["construction_families_all_caught"]))
        print("unsourced refused   : {}".format(acc["unsourced_values_refused"]))
        print("mirror detected     : {}".format(acc["mirror_mutations_detected"]))
        print("scale detected      : {}".format(acc["scale_mutations_detected"]))
        print("synthetic refused for admission : {}".format(
            acc["synthetic_refused_for_admission"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
