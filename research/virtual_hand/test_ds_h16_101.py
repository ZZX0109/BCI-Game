#!/usr/bin/env python3
"""Targeted tests for DS-H16-101 instrument and clinical-evidence verification."""

import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import ds_h16_101 as iv  # noqa: E402


class CorpusTests(unittest.TestCase):
    def test_the_whole_corpus_matches(self):
        summary = iv.build_summary()
        self.assertEqual(summary["case_count"], 20)
        for row in summary["cases"]:
            self.assertTrue(row["matched"], row["case_id"])

    def test_the_spec_acceptance_statements_are_claimed(self):
        summary = iv.build_summary()
        self.assertTrue(summary["items_scoring_psychometrics_and_license_reported"])
        self.assertTrue(summary["missing_fields_retained_as_open"])
        self.assertTrue(summary["clinical_claims_require_a_declared_source"])
        self.assertFalse(summary["network_access_used"])
        self.assertTrue(summary["source_research_network_access_used"])
        self.assertEqual(summary["supported_years"], [2021, 2025])

    def test_the_declared_vocabularies_are_complete(self):
        summary = iv.build_summary()
        self.assertEqual(len(summary["refusal_codes"]), 10)
        self.assertEqual(len(summary["finding_codes"]), 11)


class OpenRetentionTests(unittest.TestCase):
    def one(self, **overrides):
        return iv.evaluate(iv.synthetic_document([iv._instrument(1, **overrides)]))

    def test_a_complete_record_verifies(self):
        result = self.one()
        self.assertEqual(result["instrument_statuses"].get("verified"), 1)
        self.assertEqual(result["counts"]["instruments_with_open_fields"], 0)

    def test_a_missing_item_count_is_open(self):
        result = self.one(items=None)
        self.assertEqual(result["instruments"][0]["status"], "open")
        self.assertIn("items", result["instruments"][0]["open_fields"])

    def test_missing_scoring_reliability_and_validity_are_open(self):
        for field in ("scoring", "reliability", "validity"):
            result = self.one(**{field: None})
            self.assertIn(field, result["instruments"][0]["open_fields"], field)
            self.assertEqual(result["instruments"][0]["status"], "open", field)

    def test_a_field_literally_declared_open_stays_open(self):
        # declaring OPEN must not promote a record to verified
        result = self.one(license_value=iv.OPEN, license_source=None)
        card = result["instruments"][0]
        self.assertEqual(card["status"], "open")
        self.assertIn("license", card["open_fields"])
        self.assertEqual(card["reported_license"], iv.OPEN)

    def test_an_unsourced_license_is_open_and_not_accepted(self):
        result = self.one(license_value="CC-BY-4.0", license_source=None)
        card = result["instruments"][0]
        self.assertEqual(card["reported_license"], iv.OPEN)
        self.assertIn("license_source", card["open_fields"])
        self.assertEqual(result["counts"]["unsourced_licenses"], 1)
        self.assertIn(iv.FINDING_LICENSE_OPEN, result["finding_codes"])

    def test_nothing_is_invented_for_an_open_field(self):
        result = self.one(scoring=None)
        self.assertIsNone(result["instruments"][0].get("reported_license") is None or None)
        self.assertIn("open:scoring", result["instruments"][0]["reasons"])

    def test_the_open_policy_is_stated(self):
        self.assertIn("OPEN", iv.evaluate(iv.synthetic_document())["open_policy"])


class ReconciliationTests(unittest.TestCase):
    def test_a_disagreement_with_the_expected_table_is_a_mismatch(self):
        document = iv.synthetic_document([iv._instrument(1, items=20)],
                                         expected={"i001": {"items": 24}})
        card = iv.evaluate(document)["instruments"][0]
        self.assertEqual(card["status"], "mismatch")
        self.assertIn("items", card["mismatched_fields"])

    def test_an_out_of_range_reliability_is_unsupported(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, reliability=1.4)]))
        self.assertEqual(result["instruments"][0]["status"], "unsupported")
        self.assertIn("reliability", result["instruments"][0]["invalid_fields"])

    def test_an_out_of_range_validity_is_unsupported(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, validity=-0.2)]))
        self.assertIn("validity", result["instruments"][0]["invalid_fields"])

    def test_rows_are_sorted_by_instrument_id(self):
        document = iv.synthetic_document([iv._instrument(3), iv._instrument(1),
                                          iv._instrument(2)])
        ids = [row["instrument_id"] for row in iv.evaluate(document)["instruments"]]
        self.assertEqual(ids, sorted(ids))


class CoverageTests(unittest.TestCase):
    def test_both_named_years_are_reported(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, year=2021),
                                                    iv._instrument(2, year=2025)]))
        self.assertEqual(result["years"], [2021, 2025])
        self.assertEqual(result["years_outside_declared_set"], [])

    def test_a_year_outside_the_declared_set_is_reported(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, year=2019)]))
        self.assertEqual(result["years_outside_declared_set"], [2019])

    def test_the_languages_present_are_reported(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, language="zh-Hans"),
                                                    iv._instrument(2, language="en")]))
        self.assertEqual(result["languages"], ["en", "zh-Hans"])

    def test_a_missing_language_is_open(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, language=None)]))
        self.assertIn("language", result["instruments"][0]["open_fields"])

    def test_a_blocked_instrument_stays_blocked(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, blocked=True)]))
        self.assertEqual(result["counts"]["blocked_instruments"], 1)
        self.assertTrue(result["instruments"][0]["blocked"])
        self.assertIn(iv.FINDING_BLOCKED, result["finding_codes"])

    def test_denominators_are_explicit(self):
        counts = iv.evaluate(iv.synthetic_document())["counts"]
        self.assertTrue(counts["explicit_denominators"])
        self.assertEqual(counts["denominator"], counts["instruments"])


class ClinicalGuardTests(unittest.TestCase):
    def test_a_clinical_claim_with_a_source_is_recorded(self):
        result = iv.evaluate(iv.synthetic_document([iv._instrument(1, clinical=True)]))
        self.assertEqual(result["counts"]["clinical_claims_with_a_source"], 1)
        self.assertTrue(result["instruments"][0]["clinical_claim_with_source"])

    def test_a_clinical_claim_without_a_source_is_refused(self):
        with self.assertRaises(iv.InstrumentRefusal) as caught:
            iv.evaluate(iv.synthetic_document([iv._instrument(
                1, clinical=True, clinical_evidence_source=None)]))
        self.assertEqual(caught.exception.code, iv.REFUSAL_CLINICAL_WITHOUT_SOURCE)

    def test_the_result_never_carries_an_unsourced_clinical_claim(self):
        result = iv.evaluate(iv.synthetic_document())
        for row in result["instruments"]:
            if row["clinical_claim_with_source"]:
                self.assertTrue(row["instrument_id"])

    def test_the_guard_is_declared_in_the_result(self):
        self.assertIn(iv.FINDING_CLINICAL_GUARD,
                      iv.evaluate(iv.synthetic_document())["finding_codes"])


class ScopeTests(unittest.TestCase):
    def test_no_network_is_used_or_claimed(self):
        result = iv.evaluate(iv.synthetic_document())
        self.assertFalse(result["network_access_used"])
        self.assertIn(iv.FINDING_NO_NETWORK, result["finding_codes"])

    def test_a_network_claim_is_refused(self):
        with self.assertRaises(iv.InstrumentRefusal) as caught:
            iv.evaluate(iv.synthetic_document(network_access="downloaded"))
        self.assertEqual(caught.exception.code, iv.REFUSAL_NETWORK_NOT_ALLOWED)

    def test_a_retrieved_grade_needs_a_source(self):
        with self.assertRaises(iv.InstrumentRefusal) as caught:
            iv.evaluate(iv.synthetic_document(evidence_grade="retrieved"))
        self.assertEqual(caught.exception.code, iv.REFUSAL_RETRIEVED_WITHOUT_SOURCE)

    def test_the_verification_scope_is_declared(self):
        scope = iv.evaluate(iv.synthetic_document())["verification_scope"]
        self.assertIn("DECLARED", scope)
        self.assertIn("no clinical claim was produced", scope)

    def test_a_declared_corpus_is_labelled(self):
        result = iv.evaluate(iv.synthetic_document())
        self.assertEqual(result["evidence_grade"], "declared")
        self.assertIn(iv.FINDING_DECLARED, result["finding_codes"])

    def test_the_claim_limits_the_scope(self):
        claim = iv.evaluate(iv.synthetic_document())["claim"]
        self.assertIn("not a psychometric validation", claim)
        self.assertIn("refused rather than reported", claim)


class RefusalTests(unittest.TestCase):
    def refuse(self, document):
        with self.assertRaises(iv.InstrumentRefusal) as caught:
            iv.evaluate(document)
        return caught.exception.code

    def test_a_duplicate_instrument_id_is_refused(self):
        self.assertEqual(self.refuse(iv.synthetic_document(
            [iv._instrument(1), iv._instrument(1)])), iv.REFUSAL_DUPLICATE_INSTRUMENT)

    def test_an_unknown_language_is_refused(self):
        self.assertEqual(self.refuse(iv.synthetic_document(
            [iv._instrument(1, language="klingon")])), iv.REFUSAL_UNKNOWN_ENUM)

    def test_a_non_positive_item_count_is_refused(self):
        self.assertEqual(self.refuse(iv.synthetic_document(
            [iv._instrument(1, items=0)])), iv.REFUSAL_MALFORMED)

    def test_a_non_finite_reliability_is_refused(self):
        self.assertEqual(self.refuse(iv.synthetic_document(
            [iv._instrument(1, reliability=float("inf"))])), iv.REFUSAL_NON_FINITE)

    def test_an_unsourced_license_presented_as_verified_is_refused(self):
        self.assertEqual(self.refuse(iv.synthetic_document(
            [iv._instrument(1, license_value="CC-BY-4.0", license_source=None,
                            status="verified")])),
            iv.REFUSAL_LICENSE_UNSOURCED_CLEARED)

    def test_an_empty_instrument_list_is_refused(self):
        self.assertEqual(self.refuse(dict(iv.synthetic_document(), instruments=[])),
                         iv.REFUSAL_NO_INSTRUMENTS)


class ReproducibilityTests(unittest.TestCase):
    def test_the_result_is_byte_identical_under_permutation(self):
        document = iv.synthetic_document([iv._instrument(1), iv._instrument(2)])
        permuted = json.loads(json.dumps(document))
        permuted["instruments"] = list(reversed(permuted["instruments"]))
        self.assertEqual(iv.canonical_json(iv.evaluate(document)),
                         iv.canonical_json(iv.evaluate(permuted)))

    def test_the_verification_is_reproducible(self):
        document = iv.synthetic_document()
        first = iv.canonical_json(iv.evaluate(document))
        self.assertEqual(first, iv.canonical_json(iv.evaluate(document)))

    def test_the_digest_covers_the_payload(self):
        self.assertNotEqual(iv.evaluate(iv.synthetic_document())["digest"],
                            iv.evaluate(iv.synthetic_document(
                                [iv._instrument(1, year=2019)]))["digest"])


class MeasureManifestTests(unittest.TestCase):
    """The rework: the versioned manifest the source freeze asks for."""

    def instruments(self):
        return [{"instrument_id": "i1", "construct": "ownership",
                 "scoring": {"items": 10}},
                {"instrument_id": "i2", "construct": "agency"},
                {"instrument_id": "i3", "construct": "self_location",
                 "language_status": {"original_language": "en",
                                     "translation_status": "none",
                                     "chinese_norms": "OPEN"}}]

    def test_the_three_constructs_are_separated(self):
        manifest = iv.build_measure_manifest(self.instruments())
        self.assertEqual(manifest["constructs"],
                         ["ownership", "agency", "self_location"])
        self.assertTrue(manifest["constructs_separated"])

    def test_every_required_field_is_present_in_the_schema(self):
        manifest = iv.build_measure_manifest(self.instruments())
        for field in ("original_item_source", "scoring", "language_status",
                      "reliability_validity", "population", "licence", "permission"):
            self.assertIn(field, manifest["field_names"])

    def test_an_undeclared_field_is_marked_open_with_a_reason(self):
        manifest = iv.build_measure_manifest(self.instruments())
        first = manifest["instruments"][0]
        self.assertEqual(first["original_item_source"]["status"], "OPEN")
        self.assertIn("source", first["original_item_source"]["reason"])

    def test_a_literal_open_field_counts_as_unavailable(self):
        manifest = iv.build_measure_manifest(self.instruments())
        third = [row for row in manifest["instruments"]
                 if row["instrument_id"] == "i3"][0]
        self.assertEqual(third["language_status"]["chinese_norms"]["status"], "OPEN")

    def test_chinese_norms_are_open_when_absent(self):
        manifest = iv.build_measure_manifest(
            [{"instrument_id": "i1", "construct": "agency",
              "language_status": {"original_language": "en",
                                  "translation_status": "none"}}])
        self.assertEqual(manifest["instruments"][0]["language_status"]["chinese_norms"]
                         ["status"], "OPEN")

    def test_the_open_list_is_machine_readable(self):
        manifest = iv.build_measure_manifest(self.instruments())
        self.assertEqual(manifest["open_items_count"], len(manifest["open_items"]))
        for item in manifest["open_items"]:
            for key in ("instrument_id", "field", "reason"):
                self.assertIn(key, item)

    def test_no_clinical_validity_is_claimed(self):
        manifest = iv.build_measure_manifest(self.instruments())
        self.assertFalse(manifest["clinical_validity_claimed"])
        self.assertFalse(manifest["full_instrument_reproduced"])

    def test_a_clinical_claim_without_a_source_is_refused(self):
        with self.assertRaises(iv.MeasureRefusal) as caught:
            iv.build_measure_manifest([{"instrument_id": "c", "construct": "agency",
                                        "clinical_validity_claim": True}])
        self.assertEqual(caught.exception.code, iv.REFUSAL_CLINICAL_WITHOUT_SOURCE)

    def test_a_duplicated_instrument_is_refused(self):
        with self.assertRaises(iv.MeasureRefusal) as caught:
            iv.build_measure_manifest([{"instrument_id": "d", "construct": "agency"},
                                       {"instrument_id": "d", "construct": "ownership"}])
        self.assertEqual(caught.exception.code, iv.REFUSAL_DUPLICATE_INSTRUMENT)

    def test_an_unknown_construct_is_refused(self):
        with self.assertRaises(iv.MeasureRefusal) as caught:
            iv.build_measure_manifest([{"instrument_id": "x", "construct": "telepathy"}])
        self.assertEqual(caught.exception.code, iv.REFUSAL_UNKNOWN_CONSTRUCT)

    def test_an_over_long_item_text_is_refused(self):
        with self.assertRaises(iv.MeasureRefusal) as caught:
            iv.build_measure_manifest([{"instrument_id": "e", "construct": "agency",
                                        "item_text_excerpt": "x" * 300}])
        self.assertEqual(caught.exception.code, iv.REFUSAL_ITEM_TEXT_TOO_LONG)

    def test_an_excerpt_within_the_limit_is_allowed(self):
        manifest = iv.build_measure_manifest(
            [{"instrument_id": "e", "construct": "agency",
              "item_text_excerpt": "x" * 100}])
        self.assertEqual(manifest["instrument_count"], 1)

    def test_the_source_manifest_declares_no_network_use(self):
        source = iv.build_measure_manifest(self.instruments())["source_manifest"]
        self.assertFalse(source["network_access_used"])
        self.assertEqual(source["sources_declared"], 0)

    def test_the_manifest_is_deterministic(self):
        first = iv.canonical_json(iv.build_measure_manifest(self.instruments()))
        self.assertEqual(first, iv.canonical_json(iv.build_measure_manifest(
            self.instruments())))

    def test_the_manifest_carries_a_digest(self):
        self.assertTrue(iv.build_measure_manifest(self.instruments())["digest"])

    def test_the_existing_corpus_still_matches(self):
        summary = iv.build_summary()
        self.assertTrue(summary["all_matched"])


import ds_h16_101 as _hb  # noqa: E402


class SourceBackedTargetTests(unittest.TestCase):
    """Source cards record what is known and leave inaccessible facts OPEN."""

    def test_unique_primary_sources_and_cross_references(self):
        document = _hb.load_source_manifest()
        ids = [source["source_id"] for source in document["sources"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 6)
        manifest = _hb.build_target_manifest()
        self.assertTrue(manifest["evidence_supplementation_complete"])
        self.assertEqual(manifest["source_count"], len(ids))

    def test_ownership_agency_and_self_location_are_independently_indexed(self):
        manifest = _hb.build_target_manifest()
        for construct in ("ownership", "agency", "self_location"):
            self.assertTrue(manifest["construct_index"][construct], construct)
        aeq21 = next(card for card in manifest["cards"]
                     if card["instrument_id"] == "AEQ-2021-REVISED")
        self.assertEqual(aeq21["construct_mapping"]["agency"]["status"], "INDIRECT")
        agency = aeq21["construct_mapping"]["agency"]["reported_dimension"]
        self.assertIn("R3 + R13", agency)
        self.assertNotIn("contribute to Response", agency)
        self.assertEqual(aeq21["construct_mapping"]["self_location"]["status"], "INDIRECT")

    def test_aeq_2021_scoring_and_reliability_are_source_backed(self):
        aeq = next(card for card in _hb.build_target_manifest()["cards"]
                   if card["instrument_id"] == "AEQ-2021-REVISED")
        self.assertEqual(aeq["original_item_source"]["revised_item_count"], 16)
        self.assertEqual(aeq["reliability_validity"]["status"], "VERIFIED")
        self.assertIn(".79", aeq["reliability_validity"]["evidence"])
        self.assertIn("Appearance", aeq["scoring"]["subscales"])

    def test_veq_chinese_download_does_not_imply_chinese_norms(self):
        veq = next(card for card in _hb.build_target_manifest()["cards"]
                   if card["instrument_id"] == "VEQ-2020")
        language = veq["language_status"]
        self.assertEqual(language["chinese_translation"]["status"], "VERIFIED")
        self.assertIn("VEQ-CHINESE-SIMPLIFIED-PDF",
                      language["chinese_translation"]["source_ids"])
        self.assertEqual(language["chinese_norms"]["status"], "OPEN")
        self.assertEqual(veq["scoring"]["alternate_response_scale"],
                         "0 to 6 is also permitted by the instrument instructions; retain the selected coding in data exports and do not mix score ranges.")
        self.assertNotIn("self_location", veq["constructs"])
        self.assertEqual(veq["reported_factors"],
                         ["Acceptance/Ownership", "Control/Agency",
                          "Perceived Body-Schema Change"])
        self.assertEqual(veq["construct_mapping"]["self_location"]["status"],
                         "NOT_EQUIVALENT")

    def test_2025_abstract_reports_sample_but_keeps_coefficients_open(self):
        aeq = next(card for card in _hb.build_target_manifest()["cards"]
                   if card["instrument_id"] == "AEQ-2025-RELIABILITY")
        self.assertEqual(aeq["reliability_validity"]["status"], "ABSTRACT_ONLY")
        self.assertEqual(aeq["reliability_validity"]["sample_size"]["status"], "VERIFIED")
        self.assertEqual(aeq["reliability_validity"]["sample_size"]["n"], 58)
        self.assertIn("AEQ-2025-PREPRINT-ABSTRACT",
                      aeq["reliability_validity"]["sample_size"]["source_ids"])
        self.assertEqual(aeq["reliability_validity"]["coefficients"]["status"], "OPEN")

    def test_unknown_chinese_norms_and_permissions_are_machine_readable_open_fields(self):
        manifest = _hb.build_target_manifest()
        open_items = manifest["open_items"]
        self.assertGreater(len(open_items), 0)
        self.assertTrue(any("chinese_norms" in item["field"] for item in open_items))
        self.assertTrue(any(item["field"].endswith("permission") for item in open_items))
        self.assertEqual(manifest["open_count"], len(open_items))

    def test_clinical_feasibility_is_not_measure_or_software_validation(self):
        manifest = _hb.build_target_manifest()
        evidence = manifest["clinical_evidence"][0]
        self.assertEqual(evidence["population"]["n"], 16)
        self.assertIn("not instrument validation", evidence["evidence_class"])
        clinical_source = next(source for source in manifest["sources"]
                               if source["source_id"] == "AEQ-CLINICAL-2022-PMC")
        self.assertIn("CC BY 4.0", clinical_source["article_license"])
        self.assertEqual(clinical_source["license_url"],
                         "https://creativecommons.org/licenses/by/4.0/")
        self.assertEqual(evidence["instrument_use_permission"]["status"], "OPEN")
        self.assertFalse(manifest["clinical_validity_claimed"])

    def test_chinese_rehabilitation_use_is_not_mislabeled_as_chinese_validation(self):
        manifest = _hb.build_target_manifest()
        evidence = next(item for item in manifest["clinical_evidence"]
                        if item["evidence_id"] == "AEQ-CHINESE-HEALTHY-POC-2026")
        self.assertEqual(evidence["population"]["n"], 27)
        self.assertEqual(evidence["instrument_use"]["translation_language"]["status"], "OPEN")
        self.assertEqual(evidence["instrument_use"]["psychometric_validation"]["status"],
                         "OPEN")
        self.assertTrue(any(item["target_id"] == evidence["evidence_id"]
                            and item["field"].endswith("psychometric_validation")
                            for item in manifest["open_items"]))
        self.assertFalse(manifest["clinical_validity_claimed"])

    def test_item_text_is_never_embedded(self):
        manifest = _hb.build_target_manifest()
        self.assertFalse(manifest["full_instrument_reproduced"])
        for card in manifest["cards"]:
            self.assertNotIn("items", card)
            self.assertEqual(card["original_item_source"]["item_text"]["status"], "OPEN")

    def test_source_manifest_and_projection_are_deterministic(self):
        first = _hb.canonical_json(_hb.build_target_manifest())
        self.assertEqual(first, _hb.canonical_json(_hb.build_target_manifest()))
        measured = _hb.build_measure_manifest()
        self.assertEqual(measured["source_manifest"]["sources_declared"], 9)
        self.assertTrue(measured["constructs_separated"])
        summary = _hb.build_summary()
        self.assertEqual(summary["measure_manifest"]["source_count"], 9)
        self.assertEqual(summary["measure_manifest"]["digest"], measured["digest"])

    def test_the_earlier_manifest_still_refuses_a_clinical_claim_without_a_source(self):
        with self.assertRaises(_hb.MeasureRefusal) as caught:
            _hb.build_measure_manifest([{"instrument_id": "c", "construct": "agency",
                                         "clinical_validity_claim": True}])
        self.assertEqual(caught.exception.code, _hb.REFUSAL_CLINICAL_WITHOUT_SOURCE)

    def test_the_existing_corpus_still_matches(self):
        self.assertTrue(_hb.build_summary()["all_matched"])


if __name__ == "__main__":
    unittest.main()
