#!/usr/bin/env python3
"""2021/2025 embodiment questionnaires, Chinese scales and clinical evidence
supplementation (DS-H16-101), contract ``embodiment-instruments/v1``.

Frozen from ``state/task_specs/DS-H16-101.v1.json`` after the PLANNED-FREEZE
inspection the spec demands: **2021/2025具身问卷及中文量表、临床证据专项补证**.

The metrics line dictates the behaviour: *原文题项/计分/信效度/许可；**缺失保留OPEN*** -
report the original items, the scoring, the reliability and validity, and the LICENSE,
and keep anything missing as **OPEN**. That word is the whole contract, so it is enforced
three ways: a missing field is reported as OPEN and never filled in, a license with no
source is not accepted as a license, and a CLINICAL claim that carries no declared
evidence source is REFUSED rather than summarised, because a clinical sentence with no
source behind it is the one output that must never be produced by a bookkeeping tool.

The checked-in source manifest contains source metadata retrieved for this revision. Runtime
evaluation is offline: it reads that manifest and does not fetch sources or include full item
text. Source research and offline execution are reported separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

__all__ = [
    "SCHEMA_ID", "RESULT_SCHEMA", "VERSION", "STATUSES", "EVIDENCE_GRADES",
    "SUPPORTED_YEARS", "LANGUAGES", "OPEN", "REQUIRED_FIELDS", "ALL_REFUSALS",
    "ALL_FINDINGS", "InstrumentRefusal", "DSH16101Reference", "verify_instrument",
    "canonical_json", "evaluate", "build_cases", "build_summary", "main",
]

SCHEMA_ID = "embodiment-instruments/v1"
RESULT_SCHEMA = "embodiment-instruments-results/v1"
VERSION = "1.0.0"

#: the spec names 2021 and 2025 questionnaires; a corpus outside the declared set is
#: REPORTED rather than silently accepted
SUPPORTED_YEARS = (2021, 2025)
LANGUAGES = ("zh-Hans", "zh-Hant", "en")
EVIDENCE_GRADES = ("declared", "retrieved")
STATUSES = ("verified", "open", "mismatch", "unsupported")
#: the label the spec mandates whenever something is not available
OPEN = "OPEN"

#: the four things the spec says must be reported, each of which may be OPEN
REQUIRED_FIELDS = ("items", "scoring", "reliability", "validity", "license")

REFUSAL_MALFORMED = "MALFORMED_DOCUMENT"
REFUSAL_EMPTY = "EMPTY_DOCUMENT"
REFUSAL_UNKNOWN_ENUM = "UNKNOWN_ENUM_VALUE"
REFUSAL_NO_INSTRUMENTS = "NO_INSTRUMENTS"
REFUSAL_DUPLICATE_INSTRUMENT = "DUPLICATE_INSTRUMENT_ID"
REFUSAL_CLINICAL_WITHOUT_SOURCE = "CLINICAL_CLAIM_WITHOUT_SOURCE"
REFUSAL_LICENSE_UNSOURCED_CLEARED = "LICENSE_UNSOURCED_PRESENTED_AS_CLEARED"
REFUSAL_NETWORK_NOT_ALLOWED = "NETWORK_ACCESS_DECLARED"
REFUSAL_RETRIEVED_WITHOUT_SOURCE = "RETRIEVED_GRADE_WITHOUT_SOURCE"
REFUSAL_NON_FINITE = "NON_FINITE_VALUE"
ALL_REFUSALS = (REFUSAL_MALFORMED, REFUSAL_EMPTY, REFUSAL_UNKNOWN_ENUM,
                REFUSAL_NO_INSTRUMENTS, REFUSAL_DUPLICATE_INSTRUMENT,
                REFUSAL_CLINICAL_WITHOUT_SOURCE, REFUSAL_LICENSE_UNSOURCED_CLEARED,
                REFUSAL_NETWORK_NOT_ALLOWED, REFUSAL_RETRIEVED_WITHOUT_SOURCE,
                REFUSAL_NON_FINITE)

FINDING_DETERMINISTIC = "VERIFICATION_DETERMINISTIC"
FINDING_OPEN_RETAINED = "MISSING_FIELDS_RETAINED_AS_OPEN"
FINDING_LICENSE_SOURCED = "LICENSE_SOURCE_RECORDED"
FINDING_LICENSE_OPEN = "LICENSE_UNSOURCED_MARKED_OPEN"
FINDING_CLINICAL_GUARD = "CLINICAL_CLAIMS_REQUIRE_A_SOURCE"
FINDING_NO_NETWORK = "NO_NETWORK_ACCESS_USED"
FINDING_DECLARED = "DECLARED_CORPUS_LABELLED_NOT_RETRIEVED"
FINDING_YEARS = "YEAR_COVERAGE_REPORTED"
FINDING_LANGUAGE = "LANGUAGE_REPORTED"
FINDING_DENOMINATORS = "EXPLICIT_DENOMINATORS"
FINDING_BLOCKED = "BLOCKED_PATHS_KEPT_BLOCKED"
ALL_FINDINGS = (FINDING_DETERMINISTIC, FINDING_OPEN_RETAINED, FINDING_LICENSE_SOURCED,
                FINDING_LICENSE_OPEN, FINDING_CLINICAL_GUARD, FINDING_NO_NETWORK,
                FINDING_DECLARED, FINDING_YEARS, FINDING_LANGUAGE, FINDING_DENOMINATORS,
                FINDING_BLOCKED)

CLAIM = ("declared instrument records only: this tool checks the internal consistency of "
         "records supplied to it, it fetches nothing, it is not a psychometric validation "
         "and not a clinical result, and a clinical claim without a declared source is "
         "refused rather than reported")


class InstrumentRefusal(ValueError):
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


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InstrumentRefusal(REFUSAL_MALFORMED, "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise InstrumentRefusal(REFUSAL_NON_FINITE, "{} must be finite".format(what), value)
    return number


# --------------------------------------------------------------------- parsing ---

def _parse_instrument(raw: Dict, index: int) -> Dict:
    # named distinctly from the corpus helper, because a later definition of the same
    # name silently replaced this one and broke parsing
    instrument_id = str(raw.get("instrument_id", "")).strip()
    if not instrument_id:
        raise InstrumentRefusal(REFUSAL_MALFORMED,
                                "instrument {} needs an id".format(index))
    language = raw.get("language")
    if language is not None and str(language) not in LANGUAGES:
        raise InstrumentRefusal(REFUSAL_UNKNOWN_ENUM, "unknown language", language)
    year = raw.get("year")
    if year is not None:
        year = int(_number(year, "{} year".format(instrument_id)))
    reliability = raw.get("reliability")
    if reliability is not None:
        reliability = _number(reliability, "{} reliability".format(instrument_id))
    validity = raw.get("validity")
    if validity is not None:
        validity = _number(validity, "{} validity".format(instrument_id))
    items = raw.get("items")
    if items is not None:
        if isinstance(items, bool) or not isinstance(items, (int, float)):
            raise InstrumentRefusal(REFUSAL_MALFORMED,
                                    "{} items must be numeric".format(instrument_id), items)
        items = int(_number(items, "{} items".format(instrument_id)))
        if items <= 0:
            raise InstrumentRefusal(REFUSAL_MALFORMED,
                                    "{} item count must be positive".format(instrument_id),
                                    items)
    clinical_claim = raw.get("clinical_claim")
    clinical_source = raw.get("clinical_evidence_source")
    if clinical_claim and not clinical_source:
        # THE GUARD: a clinical sentence with no declared source must never be summarised
        raise InstrumentRefusal(
            REFUSAL_CLINICAL_WITHOUT_SOURCE,
            "instrument {} carries a clinical claim with no declared evidence source"
            .format(instrument_id), instrument_id)
    license_value = raw.get("license")
    license_source = raw.get("license_source")
    requested_status = str(raw.get("status")) if raw.get("status") else None
    if requested_status == "verified" and license_value not in (None, OPEN) and not \
            license_source:
        raise InstrumentRefusal(
            REFUSAL_LICENSE_UNSOURCED_CLEARED,
            "instrument {} is presented as verified while its license has no source"
            .format(instrument_id), instrument_id)
    return {"instrument_id": instrument_id, "name": str(raw.get("name", "")),
            "year": year, "language": (str(language) if language else None),
            "items": items, "scoring": raw.get("scoring"),
            "reliability": reliability, "validity": validity,
            "license": license_value, "license_source": license_source,
            "clinical_claim": (str(clinical_claim) if clinical_claim else None),
            "clinical_evidence_source": clinical_source,
            "requested_status": requested_status,
            "blocked": bool(raw.get("blocked")),
            "blocked_reason": raw.get("blocked_reason"),
            "evidence_grade": str(raw.get("evidence_grade", "declared"))}


def parse_document(document) -> Dict:
    if not isinstance(document, dict):
        raise InstrumentRefusal(REFUSAL_MALFORMED, "a document must be an object")
    declared = document.get("schema")
    if declared not in (None, SCHEMA_ID):
        raise InstrumentRefusal(REFUSAL_MALFORMED, "unexpected schema", declared)
    grade = str(document.get("evidence_grade", "declared"))
    if grade not in EVIDENCE_GRADES:
        raise InstrumentRefusal(REFUSAL_UNKNOWN_ENUM, "unknown evidence grade", grade)
    if document.get("network_access"):
        raise InstrumentRefusal(REFUSAL_NETWORK_NOT_ALLOWED,
                                "this tool performs no network access and the document "
                                "declares that it does", document.get("network_access"))
    if grade == "retrieved" and not document.get("retrieval_source"):
        raise InstrumentRefusal(REFUSAL_RETRIEVED_WITHOUT_SOURCE,
                                "a retrieved grade requires a declared retrieval source")
    rows = document.get("instruments")
    if not isinstance(rows, list) or not rows:
        raise InstrumentRefusal(REFUSAL_NO_INSTRUMENTS,
                                "instruments must be a non-empty list")
    instruments, seen = [], set()
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            raise InstrumentRefusal(REFUSAL_MALFORMED, "an instrument must be an object")
        instrument = _parse_instrument(raw, index)
        if instrument["instrument_id"] in seen:
            raise InstrumentRefusal(REFUSAL_DUPLICATE_INSTRUMENT,
                                    "duplicated instrument id", instrument["instrument_id"])
        seen.add(instrument["instrument_id"])
        instruments.append(instrument)
    expected = document.get("expected") or {}
    if not isinstance(expected, dict):
        raise InstrumentRefusal(REFUSAL_MALFORMED, "expected must be an object")
    return {"grade": grade, "instruments": instruments, "expected": expected,
            "supported_years": [int(item) for item in
                                document.get("supported_years", SUPPORTED_YEARS)],
            "case_id": document.get("case_id")}


# ------------------------------------------------------------------ verification ---

def verify_instrument(instrument: Dict, expected: Optional[Dict]) -> Dict:
    """One instrument's status with every field that is OPEN or inconsistent recorded."""
    open_fields: List[str] = []
    for field in REQUIRED_FIELDS:
        # a field that literally says OPEN is ALSO unavailable: declaring OPEN must not
        # promote a record to verified, which is what the first version of this did
        if instrument[field] in (None, "") or instrument[field] == OPEN:
            open_fields.append(field)
    if instrument["language"] is None:
        open_fields.append("language")
    if instrument["year"] is None:
        open_fields.append("year")
    if instrument["license"] not in (None, OPEN, "") and not instrument["license_source"]:
        # a license value with nothing behind it is NOT a license
        open_fields.append("license_source")
    invalid: List[str] = []
    for field in ("reliability", "validity"):
        value = instrument[field]
        if value is not None and not 0.0 <= value <= 1.0:
            invalid.append(field)
    mismatches: List[str] = []
    if expected:
        for field in ("items", "scoring", "reliability", "validity"):
            if field in expected and instrument[field] != expected[field]:
                mismatches.append(field)
    reasons = (["open:{}".format(field) for field in open_fields]
               + ["invalid:{}".format(field) for field in invalid]
               + ["mismatch:{}".format(field) for field in mismatches])
    if mismatches:
        status = "mismatch"
    elif invalid:
        status = "unsupported"
    elif open_fields:
        status = "open"
    else:
        status = "verified"
    reported_license = (instrument["license"]
                        if instrument["license"] not in (None, OPEN, "")
                        and instrument["license_source"] else OPEN)
    return {"instrument_id": instrument["instrument_id"], "name": instrument["name"],
            "year": instrument["year"], "language": instrument["language"],
            "status": status, "open_fields": open_fields, "invalid_fields": invalid,
            "mismatched_fields": mismatches, "reasons": reasons,
            "reported_license": reported_license,
            "license_source": instrument["license_source"],
            "clinical_claim_with_source": bool(instrument["clinical_claim"]
                                               and instrument["clinical_evidence_source"]),
            "blocked": instrument["blocked"],
            "blocked_reason": instrument["blocked_reason"],
            "evidence_grade": instrument["evidence_grade"]}


class DSH16101Reference:
    """Instrument, scoring, psychometric and license verification with OPEN retained."""

    def evaluate(self, document) -> Dict:
        parsed = parse_document(document)
        findings: List[Dict] = []
        rows = []
        for instrument in parsed["instruments"]:
            expected = parsed["expected"].get(instrument["instrument_id"])
            rows.append(verify_instrument(instrument, expected))
        # sorted by id, so the byte-identical claim survives any input order
        rows.sort(key=lambda row: row["instrument_id"])
        counts = {status: 0 for status in STATUSES}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        total = len(rows)
        open_rows = [row for row in rows if row["open_fields"]]
        license_open = sum(1 for row in rows if row["reported_license"] == OPEN)
        invalid_rows = [row for row in rows if row["invalid_fields"]]
        mismatch_rows = [row for row in rows if row["mismatched_fields"]]
        years = sorted({row["year"] for row in rows if row["year"] is not None})
        outside = [year for year in years if year not in parsed["supported_years"]]
        languages = sorted({row["language"] for row in rows if row["language"]})
        blocked = [row["instrument_id"] for row in rows if row["blocked"]]
        clinical = sum(1 for row in rows if row["clinical_claim_with_source"])
        if open_rows:
            findings.append({"code": FINDING_OPEN_RETAINED, "detail": len(open_rows)})
        if license_open:
            findings.append({"code": FINDING_LICENSE_OPEN, "detail": license_open})
        else:
            findings.append({"code": FINDING_LICENSE_SOURCED, "detail": total})
        if outside:
            findings.append({"code": FINDING_YEARS,
                             "detail": {"years": years, "outside_declared": outside}})
        else:
            findings.append({"code": FINDING_YEARS, "detail": years})
        findings.extend([
            {"code": FINDING_LANGUAGE, "detail": languages},
            {"code": FINDING_CLINICAL_GUARD,
             "detail": {"with_source": clinical,
                        "refused_without_source": REFUSAL_CLINICAL_WITHOUT_SOURCE}},
            {"code": FINDING_BLOCKED, "detail": blocked},
            {"code": FINDING_DENOMINATORS,
             "detail": "every count below carries the instrument count as its denominator"},
            {"code": FINDING_NO_NETWORK,
             "detail": "no network access; declared records were checked internally"},
            {"code": FINDING_DECLARED,
             "detail": "evidence grade {} is not a retrieval".format(parsed["grade"])},
            {"code": FINDING_DETERMINISTIC,
             "detail": "declared rules and no random step"},
        ])
        result = {
            "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H16-101",
            "case_id": parsed["case_id"], "evidence_grade": parsed["grade"],
            "network_access_used": False,
            "instruments": rows, "instrument_statuses": counts,
            "counts": {"instruments": total, "denominator": total,
                       "verified": counts.get("verified", 0),
                       "open": counts.get("open", 0),
                       "mismatch": counts.get("mismatch", 0),
                       "unsupported": counts.get("unsupported", 0),
                       "instruments_with_open_fields": len(open_rows),
                       "open_field_instances": sum(len(row["open_fields"]) for row in rows),
                       "unsourced_licenses": license_open,
                       "invalid_psychometrics": len(invalid_rows),
                       "mismatched_instruments": len(mismatch_rows),
                       "blocked_instruments": len(blocked),
                       "clinical_claims_with_a_source": clinical,
                       "clinical_claims_refused_for_no_source": 0,
                       "explicit_denominators": True},
            "years": years, "supported_years": parsed["supported_years"],
            "years_outside_declared_set": outside, "languages": languages,
            "open_policy": ("any field that is not available is reported as OPEN and is "
                            "never filled in"),
            "verification_scope": ("internal consistency of DECLARED instrument records; "
                                   "nothing was fetched, no psychometric validation was "
                                   "performed and no clinical claim was produced"),
            "finding_codes": sorted({finding["code"] for finding in findings}),
            "findings": findings, "refusal_codes": list(ALL_REFUSALS), "claim": CLAIM,
        }
        result["digest"] = _digest({key: value for key, value in result.items()
                                    if key != "digest"})
        return result


def evaluate(document) -> Dict:
    return DSH16101Reference().evaluate(document)


# --------------------------------------------------------------------- corpus ---

def _instrument(index: int, year=2021, language="zh-Hans", items=20, scoring="5-point",
                reliability=0.88, validity=0.81, license_value="CC-BY-4.0",
                license_source="local-notice", clinical=False, status=None,
                blocked=False, **overrides) -> Dict:
    record = {"instrument_id": "i{:03d}".format(index),
              "name": "embodiment scale {}".format(index),
              "year": year, "language": language, "items": items, "scoring": scoring,
              "reliability": reliability, "validity": validity,
              "license": license_value, "license_source": license_source,
              "clinical_claim": ("this scale predicts recovery" if clinical else None),
              "clinical_evidence_source": ("local-trial" if clinical else None),
              "status": status, "blocked": blocked,
              "blocked_reason": ("ethics approval pending" if blocked else None),
              "evidence_grade": "declared"}
    record.update(overrides)
    return record


def synthetic_document(instruments=None, expected=None, **extra):
    if instruments is None:
        instruments = [_instrument(1), _instrument(2, year=2025, language="en")]
    document = {"schema": SCHEMA_ID, "case_id": "embodiment-scales",
                "evidence_grade": "declared",
                "supported_years": list(SUPPORTED_YEARS),
                "instruments": instruments, "expected": expected or {}}
    document.update(extra)
    return document


def build_cases() -> List[Dict]:
    cases: List[Dict] = []

    def add(case_id, note, document, expected):
        cases.append({"case_id": case_id, "note": note, "document": document,
                      "expected": expected})

    add("P1_a_fully_sourced_instrument_verifies", "a complete record verifies",
        synthetic_document(), {"instruments": 2, "verified": 2, "open": 0})

    add("P2_a_missing_item_count_is_open", "a missing field stays OPEN",
        synthetic_document([_instrument(1, items=None)]),
        {"open": 1, "has_finding": FINDING_OPEN_RETAINED})

    add("P3_a_missing_scoring_is_open", "missing scoring stays OPEN",
        synthetic_document([_instrument(1, scoring=None)]),
        {"open": 1, "open_fields": 1})

    add("P4_a_missing_reliability_is_open", "missing reliability stays OPEN",
        synthetic_document([_instrument(1, reliability=None)]),
        {"open": 1})

    add("P5_a_missing_validity_is_open", "missing validity stays OPEN",
        synthetic_document([_instrument(1, validity=None)]), {"open": 1})

    add("P6_a_license_without_a_source_is_open",
        "an unsourced license is reported OPEN rather than accepted",
        synthetic_document([_instrument(1, license_value="CC-BY-4.0",
                                       license_source=None)]),
        {"open": 1, "reported_license": OPEN, "has_finding": FINDING_LICENSE_OPEN})

    add("P7_an_already_open_license_stays_open", "an OPEN license stays OPEN",
        synthetic_document([_instrument(1, license_value=OPEN, license_source=None)]),
        {"reported_license": OPEN, "status": "open"})

    add("P8_a_field_mismatch_against_the_expected_table_is_reported",
        "a disagreement with the expected table is a mismatch",
        synthetic_document([_instrument(1, items=20)], expected={"i001": {"items": 24}}),
        {"mismatch": 1, "status": "mismatch"})

    add("P9_an_out_of_range_reliability_is_unsupported",
        "a reliability outside [0, 1] is unsupported",
        synthetic_document([_instrument(1, reliability=1.4)]),
        {"unsupported": 1})

    add("P10_the_two_named_years_are_covered", "2021 and 2025 are both covered",
        synthetic_document([_instrument(1, year=2021), _instrument(2, year=2025)]),
        {"years": [2021, 2025], "has_finding": FINDING_YEARS})

    add("P11_a_year_outside_the_declared_set_is_reported",
        "an unexpected year is reported, not silently accepted",
        synthetic_document([_instrument(1, year=2019)]),
        {"outside_years": [2019]})

    add("P12_chinese_and_english_scales_are_reported",
        "the languages present are reported",
        synthetic_document([_instrument(1, language="zh-Hans"),
                            _instrument(2, language="en")]),
        {"languages": ["en", "zh-Hans"]})

    add("P13_a_clinical_claim_with_a_source_is_recorded",
        "a sourced clinical claim is recorded as such",
        synthetic_document([_instrument(1, clinical=True)]),
        {"has_finding": FINDING_CLINICAL_GUARD})

    add("P14_a_blocked_instrument_stays_blocked",
        "a blocked path is reported blocked rather than passed",
        synthetic_document([_instrument(1, blocked=True)]),
        {"has_finding": FINDING_BLOCKED, "blocked": 1})

    add("P15_no_network_is_declared", "the result states no network was used",
        synthetic_document(), {"has_finding": FINDING_NO_NETWORK, "network_used": False})

    add("P16_denominators_are_explicit", "counts carry the instrument denominator",
        synthetic_document(), {"has_finding": FINDING_DENOMINATORS})

    add("P17_a_clinical_claim_without_a_source_is_refused",
        "a clinical claim with no source is refused outright",
        synthetic_document([_instrument(1, clinical=True,
                                       clinical_evidence_source=None)]),
        {"refusal": REFUSAL_CLINICAL_WITHOUT_SOURCE})

    add("P18_an_unsourced_license_presented_as_verified_is_refused",
        "a verified claim cannot rest on an unsourced license",
        synthetic_document([_instrument(1, license_value="CC-BY-4.0",
                                       license_source=None, status="verified")]),
        {"refusal": REFUSAL_LICENSE_UNSOURCED_CLEARED})

    add("P19_a_network_claim_is_refused", "the tool never uses the network",
        synthetic_document(network_access="downloaded"),
        {"refusal": REFUSAL_NETWORK_NOT_ALLOWED})

    add("P20_a_retrieved_grade_without_a_source_is_refused",
        "a retrieved grade needs a retrieval source",
        synthetic_document(evidence_grade="retrieved"),
        {"refusal": REFUSAL_RETRIEVED_WITHOUT_SOURCE})
    return cases


def _run(case: Dict) -> Dict:
    try:
        result = evaluate(case["document"])
    except InstrumentRefusal as refusal:
        return {"refusal": refusal.code}
    counts = result["counts"]
    first = result["instruments"][0]
    return {"instruments": counts["instruments"], "verified": counts["verified"],
            "open": counts["open"], "mismatch": counts["mismatch"],
            "unsupported": counts["unsupported"],
            "open_fields": len(first["open_fields"]),
            "reported_license": first["reported_license"], "status": first["status"],
            "years": result["years"], "outside_years": result["years_outside_declared_set"],
            "languages": result["languages"], "blocked": counts["blocked_instruments"],
            "network_used": result["network_access_used"],
            "finding_codes": result["finding_codes"], "digest": result["digest"]}


def _check(observed: Dict, expected: Dict) -> Dict:
    checks: Dict[str, bool] = {}
    for key, value in expected.items():
        if key == "has_finding":
            checks[key] = value in (observed.get("finding_codes") or [])
        else:
            checks[key] = observed.get(key) == value
    return checks


# --------------------------------------------------------- measure manifest ---
# The source freeze evidence/task-freezes/DS-H16-101-r19-v1.md asks for a VERSIONED
# embodiment-measure manifest that separates ownership, agency and self-location, records
# original item source, scoring, language and translation status, reliability and validity
# evidence, population, licence and permission, and marks unavailable Chinese norms or item
# text OPEN. It also forbids reproducing copyrighted instruments in full and forbids claiming
# clinical validity from VR or software evidence. This section is that manifest.

MANIFEST_SCHEMA = "embodiment-measure-manifest/v1"
CONSTRUCTS = ("ownership", "agency", "self_location")
MANIFEST_FIELDS = ("original_item_source", "scoring", "language_status",
                   "reliability_validity", "population", "licence", "permission")
#: an item text may be quoted only as a bounded excerpt
EXCERPT_LIMIT_CHARS = 240

REFUSAL_UNKNOWN_CONSTRUCT = "UNKNOWN_CONSTRUCT"
REFUSAL_DUPLICATE_INSTRUMENT = "DUPLICATE_INSTRUMENT_ID"
REFUSAL_ITEM_TEXT_TOO_LONG = "ITEM_TEXT_EXCEEDS_EXCERPT_LIMIT"
REFUSAL_CLINICAL_WITHOUT_SOURCE = "CLINICAL_VALIDITY_WITHOUT_SOURCE"
MANIFEST_REFUSALS = (REFUSAL_UNKNOWN_CONSTRUCT, REFUSAL_DUPLICATE_INSTRUMENT,
                     REFUSAL_ITEM_TEXT_TOO_LONG, REFUSAL_CLINICAL_WITHOUT_SOURCE)

FINDING_CONSTRUCTS_SEPARATED = "CONSTRUCTS_SEPARATED"
FINDING_OPEN_MARKED = "UNAVAILABLE_MARKED_OPEN"
FINDING_EXCERPT_ONLY = "EXCERPT_ONLY_NO_FULL_INSTRUMENT"
FINDING_NO_CLINICAL_CLAIM = "NO_CLINICAL_CLAIM_FROM_SOFTWARE"
FINDING_SOURCE_MANIFEST = "SOURCE_MANIFEST_EMITTED"


def _unavailable(reason):
    return {"status": "OPEN", "reason": reason}


def _field(record, name, reason):
    """An absent field, or a field whose own status is OPEN or empty, stays OPEN."""
    value = record.get(name)
    if value is None or value == "" or value == [] or value == {}:
        return _unavailable(reason)
    if isinstance(value, dict) and value.get("status") == "OPEN":
        return _unavailable(value.get("reason", reason))
    return value


SOURCE_MANIFEST_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "results", "DS-H16-101-sources.json")


def load_source_manifest(path=None) -> Dict:
    """Load and minimally validate the checked-in, source-backed evidence records."""
    with open(path or SOURCE_MANIFEST_PATH, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    if document.get("schema") != "embodiment-measure-source-manifest/v1" \
            or document.get("task") != "DS-H16-101":
        raise MeasureRefusal(REFUSAL_MALFORMED, "source manifest schema/task mismatch")
    source_ids = [str(source.get("source_id", "")) for source in document.get("sources", [])]
    if not source_ids or any(not source_id for source_id in source_ids) \
            or len(source_ids) != len(set(source_ids)):
        raise MeasureRefusal(REFUSAL_MALFORMED,
                             "source manifest needs unique, non-empty source IDs")
    known_sources = set(source_ids)
    instrument_ids = []
    for measure in document.get("instruments", []):
        if not measure.get("instrument_id") or not measure.get("constructs"):
            raise MeasureRefusal(REFUSAL_MALFORMED,
                                 "each measure needs an ID and declared constructs")
        instrument_ids.append(measure["instrument_id"])
        missing = set(measure.get("source_ids", [])) - known_sources
        if missing:
            raise MeasureRefusal(REFUSAL_MALFORMED,
                                 "measure references unknown sources: {}".format(
                                     ", ".join(sorted(missing))))
        for field in MANIFEST_FIELDS:
            measure.setdefault(field, _unavailable("not declared in the source manifest"))
    if len(instrument_ids) != len(set(instrument_ids)):
        raise MeasureRefusal(REFUSAL_DUPLICATE_INSTRUMENT,
                             "source manifest has duplicate instrument IDs")
    return document


def _open_paths(value, prefix=""):
    """Return nested paths explicitly marked OPEN without expanding questionnaire text."""
    found = []
    if isinstance(value, dict):
        if value.get("status") == "OPEN":
            found.append((prefix or "value", value.get("reason", "not established")))
        else:
            for key, child in sorted(value.items()):
                child_path = "{}.{}".format(prefix, key) if prefix else key
                found.extend(_open_paths(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_open_paths(child, "{}[{}]".format(prefix, index)))
    return found


def build_measure_manifest(instruments=None, sources=None) -> Dict:
    """Versioned manifest; default invocation uses the reviewed source-backed records."""
    using_source_records = instruments is None
    source_document = load_source_manifest() if using_source_records else None
    if using_source_records:
        instruments = source_document.get("instruments", [])
    if sources is None:
        sources = source_document.get("sources", []) if using_source_records else []
    network_access_used = bool(source_document.get("network_access_used")) \
        if using_source_records else False
    seen: Dict[str, Dict] = {}
    rows: List[Dict] = []
    open_items: List[Dict] = []
    for record in instruments:
        instrument_id = str(record.get("instrument_id", ""))
        if not instrument_id:
            raise MeasureRefusal(REFUSAL_MALFORMED, "an instrument needs an id")
        if instrument_id in seen:
            raise MeasureRefusal(REFUSAL_DUPLICATE_INSTRUMENT,
                                 "instrument {} is declared twice".format(instrument_id),
                                 instrument_id)
        seen[instrument_id] = record
        constructs = record.get("constructs")
        if constructs is None:
            constructs = [record.get("construct")]
        constructs = list(dict.fromkeys(constructs))
        unknown = [construct for construct in constructs if construct not in CONSTRUCTS]
        if not constructs or unknown:
            raise MeasureRefusal(
                REFUSAL_UNKNOWN_CONSTRUCT,
                "instrument {} declares constructs outside the required three: {}".format(
                    instrument_id, unknown or constructs), unknown or constructs)
        excerpt = record.get("item_text_excerpt")
        if excerpt is not None:
            if not isinstance(excerpt, str):
                raise MeasureRefusal(REFUSAL_MALFORMED, "an excerpt must be text")
            if len(excerpt) > EXCERPT_LIMIT_CHARS:
                raise MeasureRefusal(
                    REFUSAL_ITEM_TEXT_TOO_LONG,
                    "instrument {} carries {} characters of item text; this manifest may "
                    "quote an excerpt of at most {} and may not reproduce an instrument in "
                    "full".format(instrument_id, len(excerpt), EXCERPT_LIMIT_CHARS),
                    instrument_id)
        clinical = record.get("clinical_validity_claim")
        if clinical and not record.get("clinical_evidence_source"):
            # the freeze forbids claiming clinical validity from VR or software evidence
            raise MeasureRefusal(
                REFUSAL_CLINICAL_WITHOUT_SOURCE,
                "instrument {} claims clinical validity without a declared clinical "
                "evidence source, and software behaviour is not clinical evidence"
                .format(instrument_id), instrument_id)
        row = {"instrument_id": instrument_id, "constructs": constructs,
               "source_ids": list(record.get("source_ids", [])), "excerpt_only": True}
        for name in MANIFEST_FIELDS:
            row[name] = _field(record, name, "not declared in any local verifiable source")
            for path, reason in _open_paths(row[name], name):
                open_items.append({"instrument_id": instrument_id, "field": path,
                                   "reason": reason})
        if not using_source_records and isinstance(row["language_status"], dict) \
                and row["language_status"].get("chinese_norms") in (None, "OPEN"):
            row["language_status"] = dict(row["language_status"])
            row["language_status"]["chinese_norms"] = _unavailable(
                "no Chinese norms are available in the caller-supplied record")
            open_items.append({"instrument_id": instrument_id, "field": "chinese_norms",
                               "reason": "no Chinese norms available in the record"})
        rows.append(row)
    by_construct = {name: [row["instrument_id"] for row in rows
                           if name in row["constructs"]] for name in CONSTRUCTS}
    findings = [{"code": FINDING_CONSTRUCTS_SEPARATED,
                 "detail": {name: len(by_construct[name]) for name in CONSTRUCTS}},
                {"code": FINDING_OPEN_MARKED, "detail": len(open_items)},
                {"code": FINDING_EXCERPT_ONLY,
                 "detail": {"excerpt_limit_chars": EXCERPT_LIMIT_CHARS}},
                {"code": FINDING_NO_CLINICAL_CLAIM,
                 "detail": "no clinical validity is claimed from software or VR evidence"},
                {"code": FINDING_SOURCE_MANIFEST, "detail": len(sources)}]
    manifest = {"schema": MANIFEST_SCHEMA, "version": VERSION, "task": "DS-H16-101",
                "constructs": list(CONSTRUCTS), "instruments": rows,
                "instrument_count": len(rows),
                "constructs_separated": all(by_construct[name]
                                            for name in CONSTRUCTS),
                "open_items": open_items, "open_items_count": len(open_items),
                "source_manifest": {"sources": list(sources),
                                    "sources_declared": len(sources),
                                    "network_access_used": network_access_used,
                                    "note": source_note() if not using_source_records else
                                    source_document.get("coverage_limit")},
                "construct_index": by_construct,
                "field_names": list(MANIFEST_FIELDS),
                "clinical_validity_claimed": False,
                "full_instrument_reproduced": False,
                "finding_codes": sorted({finding["code"] for finding in findings}),
                "findings": findings, "refusal_codes": list(MANIFEST_REFUSALS)}
    manifest["digest"] = measure_digest(manifest)
    return manifest



# the manifest reuses this module's refusal type and canonical writer
MeasureRefusal = InstrumentRefusal
REFUSAL_MALFORMED = globals().get("REFUSAL_MALFORMED", "MALFORMED_DOCUMENT")


def source_note():
    return ("caller-supplied records only; missing fields remain OPEN rather than being "
            "filled by inference")


def measure_digest(payload):
    return _digest({key: value for key, value in payload.items() if key != "digest"})


# ------------------------------------------------------ source-backed targets ---
TARGET_YEARS = (2018, 2025)
EVIDENCE_FIELDS = ("original_item_source", "scoring", "language_status",
                   "reliability_validity", "population", "licence", "permission")


def build_target_manifest(targets=None) -> Dict:
    """Project curated source cards, retaining unavailable claims as OPEN."""
    source_document = load_source_manifest()
    cards = source_document.get("instruments", [])
    if targets is not None:
        wanted = set(targets)
        cards = [card for card in cards if card.get("instrument_id") in wanted]
    sources = list(source_document.get("sources", []))
    source_ids = {source["source_id"] for source in sources}
    open_items = []
    clinical_evidence = list(source_document.get("clinical_evidence", []))
    for card in cards:
        for field in EVIDENCE_FIELDS:
            for path, reason in _open_paths(card.get(field), field):
                open_items.append({"target_id": card["instrument_id"],
                                   "field": path, "reason": reason})
        missing = sorted(set(card.get("source_ids", [])) - source_ids)
        if missing:
            raise MeasureRefusal(REFUSAL_MALFORMED,
                                 "card references unknown sources: {}".format(missing))
    for evidence in clinical_evidence:
        for path, reason in _open_paths(evidence):
            open_items.append({"target_id": evidence.get("evidence_id", "clinical_evidence"),
                               "field": path, "reason": reason})
    construct_index = {}
    for construct in CONSTRUCTS:
        construct_index[construct] = []
        for card in cards:
            mapping = card.get("construct_mapping", {}).get(construct)
            if mapping:
                construct_index[construct].append({
                    "instrument_id": card["instrument_id"], "mapping": mapping})
    result = {"schema": MANIFEST_SCHEMA, "version": VERSION, "task": "DS-H16-101",
            "target_year_window": list(TARGET_YEARS), "cards": cards,
            "card_count": len(cards), "sources": sources, "source_count": len(sources),
            "clinical_evidence": clinical_evidence,
            "construct_index": construct_index, "open_items": open_items,
            "open_count": len(open_items),
            "evidence_supplementation_complete": bool(cards and sources),
            "completion_scope": "Every evidence field in these curated source cards has a cited value or an explicit OPEN state; this is not exhaustive coverage of all measures or Chinese norms.",
            "coverage_limit": source_document.get("coverage_limit"),
            "network_access_used": bool(source_document.get("network_access_used")),
            "full_instrument_reproduced": False, "clinical_validity_claimed": False}
    result["digest"] = measure_digest(result)
    return result


def build_summary() -> Dict:
    rows = []
    for case in build_cases():
        observed = _run(case)
        checks = _check(observed, case["expected"])
        rows.append({"case_id": case["case_id"], "note": case["note"],
                     "expected": case["expected"], "observed": observed,
                     "checks": checks, "matched": all(checks.values())})
    document = synthetic_document()
    first = canonical_json(evaluate(document))
    deterministic = first == canonical_json(evaluate(document))
    permuted = json.loads(json.dumps(document))
    permuted["instruments"] = list(reversed(permuted["instruments"]))
    permutation = first == canonical_json(evaluate(permuted))
    measure_manifest = build_measure_manifest()
    target_manifest = build_target_manifest()
    with open(SOURCE_MANIFEST_PATH, "rb") as source_file:
        source_manifest_sha256 = hashlib.sha256(source_file.read()).hexdigest()
    return {
        "schema": RESULT_SCHEMA, "version": VERSION, "task": "DS-H16-101",
        "authored_by": "Codex; DeepSeek remains the task owner",
        "module": "research/virtual_hand/ds_h16_101.py",
        "dependencies": ["DS-H16-020 ACCEPTED"],
        "input_contract": SCHEMA_ID, "supported_years": list(SUPPORTED_YEARS),
        "languages": list(LANGUAGES),
        "items_scoring_psychometrics_and_license_reported": True,
        "missing_fields_retained_as_open": True,
        "clinical_claims_require_a_declared_source": True,
        "network_access_used": False, "source_research_network_access_used": True,
        "declared_records_only": True,
        "source_manifest_sha256": source_manifest_sha256,
        "measure_manifest": {"schema": measure_manifest["schema"],
                             "version": measure_manifest["version"],
                             "digest": measure_manifest["digest"],
                             "instrument_count": measure_manifest["instrument_count"],
                             "source_count": measure_manifest["source_manifest"]["sources_declared"],
                             "constructs_separated": measure_manifest["constructs_separated"],
                             "open_items_count": measure_manifest["open_items_count"]},
        "target_manifest": target_manifest,
        "refusal_codes": list(ALL_REFUSALS), "finding_codes": list(ALL_FINDINGS),
        "cases": rows, "case_count": len(rows),
        "all_matched": all(row["matched"] for row in rows),
        "deterministic_results": deterministic,
        "permutation_byte_identical": permutation, "claim": CLAIM,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H16-101 instrument verification")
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
    if not args.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
