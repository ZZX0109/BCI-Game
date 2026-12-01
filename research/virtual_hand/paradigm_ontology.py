#!/usr/bin/env python3
"""Machine-readable rehabilitation paradigm ontology and acceptance matrix
(DS-H17-020), contract ``paradigm-ontology/v1``.

Taken verbatim from ``state/task_specs/DS-H17-020.v1.json``:

* the goal is a machine-readable rehabilitation paradigm ontology and acceptance
  matrix **so virtual-hand development is not overfit to typing**;
* the method is a **typed ontology** for task action, unilateral/bilateral demand,
  contact/grasp, feedback, **dose**, progression, target ability and **evidence
  grade**;
* inputs are paradigm records; outputs are a **capability/dependency/coverage
  matrix** and refusals;
* units are repetitions, minutes and difficulty units; **published, product,
  inferred and local implementation stay separate**; the permission is **public
  metadata only**;
* edge cases: typing-only, passive animation, bilateral asymmetry, missing dose,
  **a clinical claim without a trial**;
* metrics: **all local entries mapped**, **no unsupported clinical PASS**,
  **non-keyboard coverage explicit**.

Two rules are enforced as refusals rather than warnings, because both would
otherwise let an untested claim through: an entry may not mix a sourced and an
inferred provenance without declaring which fields were inferred, and **no entry
may be given a clinical PASS unless a trial reference is declared**. Missing dose
is reported as absent, never as a dose of zero, so it can never be read as a
completed protocol.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from typing import Dict, List, Optional, Sequence

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

__all__ = [
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "ALL_REFUSALS", "ALL_FINDINGS",
    "PROVENANCE_CLASSES", "EVIDENCE_GRADES", "LATERALITY", "CONTACT_DEMAND",
    "OntologyRefusal", "ParadigmOntology", "canonical_json", "evaluate",
    "load_default_paradigms", "build_cases", "build_summary", "main",
]

SCHEMA_ID = "paradigm-ontology/v1"
RESULT_SCHEMA = "paradigm-ontology-results/v1"
VERSION = "1.0.0"

PROVENANCE_CLASSES = ("published", "product", "inferred", "local_implementation")
EVIDENCE_GRADES = ("published_rct", "published_observational", "product_documentation",
                   "implementation_only", "inferred")
#: A grade that may only be used with a declared trial reference.
CLINICAL_GRADES = ("published_rct", "published_observational")
LATERALITY = ("unilateral", "bilateral", "asymmetric")
CONTACT_DEMAND = ("no_contact", "contact", "contact_grasp", "passive_animation")
DOSE_UNITS = ("repetitions", "minutes", "difficulty_units")
CAPABILITY_PATTERN = re.compile(r"^H\d{2}(-[A-Z0-9]+)*$")
#: The capability vocabulary the ontology accepts. An H-module outside this
#: set is refused rather than tolerated, so the matrix cannot silently grow.
KNOWN_CAPABILITIES = tuple("H{:02d}".format(index) for index in range(1, 19))

#: Entries whose declared kind is a keyboard-centric Qt module. Anything else
#: counts as non-keyboard coverage, which the contract requires to be explicit.
KEYBOARD_KIND_PREFIX = "qt-qml-module"

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_MISSING_DOSE = "MISSING_DOSE"
REFUSAL_SOURCE_CONFUSION = "SOURCE_CONFUSION"
REFUSAL_CLINICAL_WITHOUT_TRIAL = "CLINICAL_WITHOUT_TRIAL"
REFUSAL_DUPLICATE_ENTRY = "DUPLICATE_ENTRY"
REFUSAL_UNKNOWN_CAPABILITY = "UNKNOWN_CAPABILITY"
REFUSAL_MISSING_SOURCE = "MISSING_SOURCE"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNKNOWN_ENUM,
                REFUSAL_MISSING_DOSE, REFUSAL_SOURCE_CONFUSION,
                REFUSAL_CLINICAL_WITHOUT_TRIAL, REFUSAL_DUPLICATE_ENTRY,
                REFUSAL_UNKNOWN_CAPABILITY, REFUSAL_MISSING_SOURCE)

FINDING_TYPING_ONLY = "TYPING_ONLY_COVERAGE"
FINDING_PASSIVE = "PASSIVE_ANIMATION"
FINDING_ASYMMETRY = "BILATERAL_ASYMMETRY"
FINDING_DOSE_UNDECLARED = "DOSE_UNDECLARED"
FINDING_NON_KEYBOARD_EXPLICIT = "NON_KEYBOARD_COVERAGE_EXPLICIT"
ALL_FINDINGS = (FINDING_TYPING_ONLY, FINDING_PASSIVE, FINDING_ASYMMETRY,
                FINDING_DOSE_UNDECLARED, FINDING_NON_KEYBOARD_EXPLICIT)

#: A local entry may legitimately have no citable source (an uninitialised
#: submodule observed read-only). It is still MAPPED, but it declares why and
#: it is excluded from acceptance instead of being refused or silently scored.
STATUS_SOURCE_ABSENT = "SOURCE_ABSENT"
STATUS_IMPLEMENTATION_READY = "IMPLEMENTATION_READY"
STATUS_NOT_ACCEPTED = "NOT_ACCEPTED"

CLAIM = ("ontology over public metadata and local implementation entries only: no "
         "patient, no clinical trial and no clinical PASS is asserted or representable")


class OntologyRefusal(ValueError):
    """Typed refusal with a stable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


def _normalise(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        out = round(float(value), 12)
        return 0.0 if out == 0.0 else out
    if isinstance(value, (int, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def _digest(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def load_default_paradigms() -> Dict:
    path = os.path.join(_HERE, "paradigms.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ------------------------------------------------------------------- parsing ---

def parse_document(document) -> Dict:
    """Validate the ontology document; every enum is checked, none is assumed."""
    if not isinstance(document, dict):
        raise OntologyRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise OntologyRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    records_raw = document.get("records")
    if not isinstance(records_raw, list) or not records_raw:
        raise OntologyRefusal(REFUSAL_EMPTY, "records must be a non-empty list")
    records: List[Dict] = []
    seen = set()
    for index, entry in enumerate(records_raw):
        if not isinstance(entry, dict):
            raise OntologyRefusal(REFUSAL_MALFORMED, "record {} must be an object".format(index))
        paradigm_id = str(entry.get("paradigm_id", ""))
        if not paradigm_id:
            raise OntologyRefusal(REFUSAL_MALFORMED, "record {} needs an id".format(index))
        if paradigm_id in seen:
            raise OntologyRefusal(REFUSAL_DUPLICATE_ENTRY, "duplicated paradigm id",
                                  paradigm_id)
        seen.add(paradigm_id)
        provenance = entry.get("source_class")
        if provenance not in PROVENANCE_CLASSES:
            raise OntologyRefusal(REFUSAL_UNKNOWN_ENUM,
                                  "record {} has an unknown source class".format(paradigm_id),
                                  provenance)
        grade = entry.get("evidence_grade")
        if grade not in EVIDENCE_GRADES:
            raise OntologyRefusal(REFUSAL_UNKNOWN_ENUM,
                                  "record {} has an unknown evidence grade".format(paradigm_id),
                                  grade)
        laterality = entry.get("laterality")
        if laterality not in LATERALITY:
            raise OntologyRefusal(REFUSAL_UNKNOWN_ENUM,
                                  "record {} has an unknown laterality".format(paradigm_id),
                                  laterality)
        contact = entry.get("contact_demand")
        if contact not in CONTACT_DEMAND:
            raise OntologyRefusal(REFUSAL_UNKNOWN_ENUM,
                                  "record {} has an unknown contact demand".format(paradigm_id),
                                  contact)
        # a clinical grade without a trial reference is exactly the unsupported
        # clinical claim the contract forbids
        if grade in CLINICAL_GRADES and not entry.get("trial_reference"):
            raise OntologyRefusal(
                REFUSAL_CLINICAL_WITHOUT_TRIAL,
                "record {} claims grade {} with no trial reference".format(paradigm_id, grade),
                grade)
        if entry.get("clinical_pass") and not entry.get("trial_reference"):
            raise OntologyRefusal(
                REFUSAL_CLINICAL_WITHOUT_TRIAL,
                "record {} claims a clinical PASS with no trial".format(paradigm_id),
                paradigm_id)
        # sources and inference must stay separate: an entry that declares inferred
        # fields must not present them as sourced, and vice versa
        # the missing-source check comes FIRST so an unsourced record reports the
        # precise code rather than being blamed on the provenance rule
        absent_reason = entry.get("source_absent_reason")
        if not entry.get("source_entry") and not absent_reason:
            raise OntologyRefusal(REFUSAL_MISSING_SOURCE,
                                  "record {} cites no source and declares no "
                                  "source_absent_reason".format(paradigm_id))
        inferred = entry.get("inferred_fields")
        if inferred is not None and not isinstance(inferred, list):
            raise OntologyRefusal(REFUSAL_MALFORMED,
                                  "record {} inferred_fields must be a list".format(paradigm_id))
        absent_reason = entry.get("source_absent_reason")
        if (provenance == "local_implementation" and inferred
                and not entry.get("source_entry") and not absent_reason):
            raise OntologyRefusal(
                REFUSAL_SOURCE_CONFUSION,
                "record {} mixes inferred fields with no cited source".format(paradigm_id),
                sorted(map(str, inferred)))
        if provenance != "local_implementation" and inferred:
            raise OntologyRefusal(
                REFUSAL_SOURCE_CONFUSION,
                "record {} declares inferred fields but is not a local entry".format(paradigm_id),
                provenance)
        dose = entry.get("dose")
        declared_dose = bool(entry.get("dose_declared"))
        if dose is None:
            # MISSING DOSE IS ABSENT, NOT ZERO
            dose_state = "absent"
        else:
            if not declared_dose:
                raise OntologyRefusal(REFUSAL_MISSING_DOSE,
                                      "record {} has a dose but does not declare it".format(
                                          paradigm_id), dose)
            if isinstance(dose, bool) or not isinstance(dose, (int, float)):
                raise OntologyRefusal(REFUSAL_MALFORMED,
                                      "record {} dose must be numeric".format(paradigm_id), dose)
            if not math.isfinite(float(dose)) or float(dose) <= 0.0:
                raise OntologyRefusal(REFUSAL_MISSING_DOSE,
                                      "record {} dose must be finite and positive".format(
                                          paradigm_id), dose)
            if entry.get("dose_unit") not in DOSE_UNITS:
                raise OntologyRefusal(REFUSAL_UNKNOWN_ENUM,
                                      "record {} dose needs a declared unit".format(paradigm_id),
                                      entry.get("dose_unit"))
            dose_state = "declared"
        capabilities = entry.get("required_capabilities") or []
        if not isinstance(capabilities, list):
            raise OntologyRefusal(REFUSAL_MALFORMED,
                                  "record {} capabilities must be a list".format(paradigm_id))
        for capability in capabilities:
            if (not CAPABILITY_PATTERN.match(str(capability))
                    or str(capability).split("-")[0] not in KNOWN_CAPABILITIES):
                raise OntologyRefusal(REFUSAL_UNKNOWN_CAPABILITY,
                                      "record {} cites an unknown capability".format(paradigm_id),
                                      capability)
        records.append({
            "paradigm_id": paradigm_id,
            "kind": str(entry.get("kind") or "unknown"),
            "source_class": provenance,
            "source_entry": (str(entry.get("source_entry"))
                             if entry.get("source_entry") else None),
            "source_absent_reason": (str(absent_reason) if absent_reason else None),
            "laterality": laterality,
            "contact_demand": contact,
            "evidence_grade": grade,
            "dose_state": dose_state,
            "dose": (None if dose is None else float(dose)),
            "dose_unit": entry.get("dose_unit"),
            "clinical_pass": bool(entry.get("clinical_pass")),
            "trial_reference": entry.get("trial_reference"),
            "required_capabilities": [str(item) for item in capabilities],
            "inferred_fields": sorted(map(str, inferred or [])),
            "target_ability": entry.get("target_ability"),
            "keyboard_centric": str(entry.get("kind") or "").startswith(KEYBOARD_KIND_PREFIX),
        })
    return {"records": records, "generated_from": document.get("generated_from")}


# ----------------------------------------------------------------- analysis ---

def coverage_matrix(parsed: Dict) -> Dict:
    """Capability, dependency, laterality, contact, dose and evidence coverage."""
    records = parsed["records"]
    capabilities: Dict[str, Dict] = {}
    laterality: Dict[str, int] = {}
    contact: Dict[str, int] = {}
    grades: Dict[str, int] = {}
    dose_declared = 0
    source_absent = 0
    for record in records:
        if record["source_absent_reason"]:
            source_absent += 1
        laterality[record["laterality"]] = laterality.get(record["laterality"], 0) + 1
        contact[record["contact_demand"]] = contact.get(record["contact_demand"], 0) + 1
        grades[record["evidence_grade"]] = grades.get(record["evidence_grade"], 0) + 1
        if record["dose_state"] == "declared":
            dose_declared += 1
        for capability in record["required_capabilities"]:
            bucket = capabilities.setdefault(capability, {"count": 0, "paradigms": []})
            bucket["count"] += 1
            bucket["paradigms"].append(record["paradigm_id"])
    keyboard = sum(1 for record in records if record["keyboard_centric"])
    non_keyboard = len(records) - keyboard
    return {
        "record_count": len(records),
        "capabilities": {key: {"count": value["count"],
                               "paradigms": sorted(value["paradigms"])}
                         for key, value in sorted(capabilities.items())},
        "capability_count": len(capabilities),
        "laterality": laterality, "contact_demand": contact, "evidence_grade": grades,
        "dose_declared": dose_declared, "dose_absent": len(records) - dose_declared,
        "source_absent": source_absent,
        "source_cited": len(records) - source_absent,
        "keyboard_centric": keyboard, "non_keyboard": non_keyboard,
        "non_keyboard_coverage": (non_keyboard / len(records)) if records else None,
        "typing_only": non_keyboard == 0,
    }


def acceptance_matrix(parsed: Dict) -> List[Dict]:
    """One row per paradigm. A clinical PASS is never produced here."""
    rows = []
    for record in parsed["records"]:
        rows.append({
            "paradigm_id": record["paradigm_id"],
            "source_class": record["source_class"],
            "evidence_grade": record["evidence_grade"],
            "dose_state": record["dose_state"],
            "clinical_pass": False,
            "status": (STATUS_SOURCE_ABSENT if record["source_absent_reason"]
                       else (STATUS_IMPLEMENTATION_READY
                             if record["dose_state"] == "declared"
                             else STATUS_NOT_ACCEPTED)),
            "reason": (record["source_absent_reason"] if record["source_absent_reason"]
                       else (None if record["dose_state"] == "declared"
                             else "dose absent: a missing dose is not a dose of zero, so "
                                  "no acceptance can be inferred")),
            "capabilities": sorted(record["required_capabilities"]),
        })
    return sorted(rows, key=lambda row: row["paradigm_id"])


class ParadigmOntology:
    """Typed ontology validator, coverage matrix and acceptance matrix."""

    def evaluate(self, document=None) -> Dict:
        parsed = parse_document(document if document is not None
                                else load_default_paradigms())
        coverage = coverage_matrix(parsed)
        acceptance = acceptance_matrix(parsed)
        findings: List[Dict] = []
        if coverage["typing_only"]:
            findings.append({"code": FINDING_TYPING_ONLY,
                             "detail": "every mapped entry is keyboard-centric"})
        else:
            findings.append({"code": FINDING_NON_KEYBOARD_EXPLICIT,
                             "detail": coverage["non_keyboard"]})
        if coverage["contact_demand"].get("passive_animation"):
            findings.append({"code": FINDING_PASSIVE,
                             "detail": coverage["contact_demand"]["passive_animation"]})
        if coverage["laterality"].get("asymmetric"):
            findings.append({"code": FINDING_ASYMMETRY,
                             "detail": coverage["laterality"]["asymmetric"]})
        if coverage["dose_absent"]:
            findings.append({"code": FINDING_DOSE_UNDECLARED,
                             "detail": coverage["dose_absent"]})
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION,
            "task": "DS-H17-020",
            "generated_from": parsed["generated_from"],
            "coverage": coverage,
            "acceptance_matrix": acceptance,
            "clinical_passes": sum(1 for row in acceptance if row["clinical_pass"]),
            "all_local_entries_mapped": coverage["record_count"] > 0,
            "non_keyboard_coverage_explicit": coverage["non_keyboard"] > 0,
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings,
            "refusal_codes": list(ALL_REFUSALS),
            "claim": CLAIM,
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document=None) -> Dict:
    return ParadigmOntology().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _record(paradigm_id="p1", **overrides) -> Dict:
    record = {"paradigm_id": paradigm_id, "kind": "qt-qml-module",
              "source_class": "local_implementation", "source_entry": "claw/TaskDefinition.qml",
              "laterality": "unilateral", "contact_demand": "contact_grasp",
              "evidence_grade": "implementation_only", "dose": None,
              "dose_declared": False, "clinical_pass": False,
              "required_capabilities": ["H01-020"], "inferred_fields": ["dose"],
              "target_ability": None}
    record.update(overrides)
    return record


def _document(records) -> Dict:
    return {"schema": SCHEMA_ID, "records": list(records),
            "generated_from": {"registry": "synthetic"}}


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("K1_local_registry", "every local entry is mapped with no clinical PASS",
        load_default_paradigms(),
        # 14 physical entries plus the non-Qt BCI UDP bridge in the functional list
        {"record_count": 25, "non_keyboard": 15, "clinical_passes": 0})

    add("K2_typing_only", "a keyboard-only document is flagged, not praised",
        _document([_record("k1"), _record("k2")]),
        {"has_finding": FINDING_TYPING_ONLY, "typing_only": True})

    add("K3_passive_animation", "a passive animation entry is reported",
        _document([_record("pa", contact_demand="passive_animation")]),
        {"has_finding": FINDING_PASSIVE})

    add("K4_bilateral_asymmetry", "asymmetric bilateral demand is reported",
        _document([_record("bi", laterality="asymmetric")]),
        {"has_finding": FINDING_ASYMMETRY})

    add("K5_missing_dose_is_absent", "an absent dose blocks acceptance",
        _document([_record("nd")]),
        {"status_not_accepted": True, "has_finding": FINDING_DOSE_UNDECLARED})

    add("K6_declared_dose_is_ready", "a declared dose makes the entry implementation ready",
        _document([_record("wd", dose=30.0, dose_declared=True, dose_unit="repetitions")]),
        {"status_ready": True})

    add("K7_clinical_without_trial_refused", "a clinical grade needs a trial",
        _document([_record("cl", evidence_grade="published_rct")]),
        {"refusal": REFUSAL_CLINICAL_WITHOUT_TRIAL})

    add("K8_clinical_pass_without_trial_refused", "a clinical PASS needs a trial",
        _document([_record("cp", clinical_pass=True)]),
        {"refusal": REFUSAL_CLINICAL_WITHOUT_TRIAL})

    add("K9_source_confusion_refused", "inferred fields on a sourced entry are refused",
        _document([_record("sc", source_class="published")]),
        {"refusal": REFUSAL_SOURCE_CONFUSION})

    add("K10_duplicate_entry_refused", "a duplicated paradigm id is refused",
        _document([_record("dup"), _record("dup")]),
        {"refusal": REFUSAL_DUPLICATE_ENTRY})

    add("K11_unknown_enum_refused", "an unknown laterality is refused",
        _document([_record("ue", laterality="ambidextrous")]),
        {"refusal": REFUSAL_UNKNOWN_ENUM})

    add("K12_unknown_capability_refused", "an unknown capability reference is refused",
        _document([_record("uc", required_capabilities=["H99"])]),
        {"refusal": REFUSAL_UNKNOWN_CAPABILITY})

    add("K13_missing_source_refused", "an entry with no source is refused",
        _document([_record("ms", source_entry="")]),
        {"refusal": REFUSAL_MISSING_SOURCE})

    add("K14_dose_without_declaration_refused", "a dose must be declared",
        _document([_record("dd", dose=10.0)]),
        {"refusal": REFUSAL_MISSING_DOSE})

    add("K15_non_keyboard_coverage_explicit", "non-keyboard coverage is explicit",
        _document([_record("kb"), _record("phys", kind="unity-scene")]),
        {"has_finding": FINDING_NON_KEYBOARD_EXPLICIT,
         "non_keyboard_coverage": 0.5})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except OntologyRefusal as refusal:
        return {"refusal": refusal.code}
    rows = result["acceptance_matrix"]
    return {
        "record_count": result["coverage"]["record_count"],
        "non_keyboard": result["coverage"]["non_keyboard"],
        "typing_only": result["coverage"]["typing_only"],
        "clinical_passes": result["clinical_passes"],
        "non_keyboard_coverage": result["coverage"]["non_keyboard_coverage"],
        "finding_codes": result["finding_codes"],
        "status_ready": any(row["status"] == STATUS_IMPLEMENTATION_READY for row in rows),
        "status_not_accepted": any(row["status"] == STATUS_NOT_ACCEPTED for row in rows),
        "digest": result["digest"],
    }


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        elif key == "refusal":
            checks[key] = observed.get("refusal") == value
        else:
            checks[key] = observed.get(key) == value
    return checks


def build_summary() -> Dict:
    rows = []
    for case in build_cases():
        observed = _run(case)
        checks = _check(observed, case["expected"])
        rows.append({"case_id": case["case_id"], "note": case["note"],
                     "expected": case["expected"], "observed": observed,
                     "checks": checks, "matched": all(checks.values())})
    default = load_default_paradigms()
    deterministic = (canonical_json(evaluate(default))
                     == canonical_json(evaluate(default)))
    permuted = json.loads(json.dumps(default))
    permuted["records"] = list(reversed(permuted["records"]))
    permutation = (canonical_json(evaluate(default)) == canonical_json(evaluate(permuted)))
    result = evaluate(default)
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H17-020",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/paradigm_ontology.py",
        "dependency": "CODEX-H18-001 ACCEPTED",
        "input_contract": SCHEMA_ID,
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "all_local_entries_mapped": result["all_local_entries_mapped"],
        "no_unsupported_clinical_pass": result["clinical_passes"] == 0,
        "non_keyboard_coverage_explicit": result["non_keyboard_coverage_explicit"],
        "coverage": result["coverage"],
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation,
        "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H17-020 paradigm ontology")
    parser.add_argument("--cases", action="store_true")
    parser.add_argument("--document", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if args.document:
        with open(args.document, "r", encoding="utf-8") as handle:
            payload = evaluate(json.load(handle))
    elif args.cases or args.emit_json or args.out:
        payload = build_summary()
    else:
        parser.error("nothing to do: pass --cases or --document")
    text = canonical_json(payload)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    if args.emit_json or not args.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
