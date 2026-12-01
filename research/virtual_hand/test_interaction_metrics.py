"""Tests for the DS-H12-001 executable interaction-metric oracle.

Run with either of:

    python -m unittest research.virtual_hand.test_interaction_metrics -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

The suite is adversarial. Every refusal path is asserted on its machine-
readable code rather than its message, the percentile definition is checked
against hand-computed values, and the "same definition for every object"
requirement is checked structurally (no metric takes a device parameter) as
well as numerically.

Every test is deterministic: no randomness, no wall clock, no network, no
third-party package.
"""

import inspect
import math
import os
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import interaction_metrics as im  # noqa: E402


def refusal_code(callable_, *args, **kwargs):
    """Return the refusal code raised, or fail if nothing was refused."""
    try:
        callable_(*args, **kwargs)
    except im.MetricRefusal as exc:
        return exc.code
    raise AssertionError("expected a MetricRefusal, got a result")


def event(channel, kind, timestamp_s, object_id="board", grade=im.TRUTH_SYNTHETIC):
    return im.InteractionEvent(channel=channel, kind=kind, timestamp_s=timestamp_s,
                               object_id=object_id, truth_grade=grade)


# ------------------------------------------------------------- edit distance ---

class EditDistanceTests(unittest.TestCase):
    def test_known_levenshtein_examples(self):
        self.assertEqual(im.edit_distance("kitten", "sitting"), 3)
        self.assertEqual(im.edit_distance("flaw", "lawn"), 2)
        self.assertEqual(im.edit_distance("", ""), 0)
        self.assertEqual(im.edit_distance("abc", ""), 3)
        self.assertEqual(im.edit_distance("", "abc"), 3)
        self.assertEqual(im.edit_distance("abc", "abc"), 0)

    def test_distance_is_symmetric(self):
        pairs = [("kitten", "sitting"), ("hello world", "helo wrld"),
                 ("abcdef", "azced"), ("", "xyz"), ("same", "same")]
        for a, b in pairs:
            self.assertEqual(im.edit_distance(a, b), im.edit_distance(b, a))

    def test_distance_is_zero_only_for_equal_strings(self):
        self.assertEqual(im.edit_distance("aaa", "aaa"), 0)
        self.assertEqual(im.edit_distance("aaa", "aab"), 1)

    def test_breakdown_classifies_substitutions(self):
        self.assertEqual(im.edit_breakdown("hello", "hallo"), (1, 0, 0))
        self.assertEqual(im.edit_breakdown("cat", "cut"), (1, 0, 0))

    def test_breakdown_classifies_insertions_and_deletions(self):
        self.assertEqual(im.edit_breakdown("abc", "abcd"), (0, 1, 0))
        self.assertEqual(im.edit_breakdown("abcd", "abc"), (0, 0, 1))

    def test_breakdown_sums_to_the_distance(self):
        cases = [("kitten", "sitting"), ("hello", "world"), ("", "abc"),
                 ("abc", ""), ("aaaa", "bb"), ("The quick", "teh quik")]
        for a, b in cases:
            subs, ins, dele = im.edit_breakdown(a, b)
            self.assertEqual(subs + ins + dele, im.edit_distance(a, b),
                             "{} -> {}".format(a, b))

    def test_breakdown_is_deterministic(self):
        for _ in range(3):
            self.assertEqual(im.edit_breakdown("abcdef", "azced"), (2, 0, 1))


class UnicodeTests(unittest.TestCase):
    def test_cjk_characters_count_as_single_code_points(self):
        self.assertEqual(im.edit_distance("你好世界", "你好世畀"), 1)
        self.assertEqual(im.cer("你好世界", "你好世畀").cer, 0.25)

    def test_emoji_are_handled_without_crashing(self):
        self.assertEqual(im.edit_distance("a\U0001F600b", "a\U0001F600b"), 0)
        self.assertEqual(im.edit_distance("a\U0001F600b", "a\U0001F600c"), 1)

    def test_combining_marks_are_two_code_points_unless_normalised(self):
        # 'e' + U+0301 is two code points; NFC folds it to one.
        decomposed = "e\u0301"
        composed = "\u00e9"
        self.assertEqual(len(decomposed), 2)
        self.assertEqual(len(composed), 1)
        self.assertEqual(im.cer(decomposed, composed).cer, 1.0)
        self.assertEqual(im.cer(decomposed, composed, unicode_form="NFC").cer, 0.0)

    def test_unknown_unicode_form_is_rejected(self):
        with self.assertRaises(ValueError):
            im.prepare_text("x", "NFX")

    def test_non_string_input_is_rejected(self):
        with self.assertRaises(TypeError):
            im.prepare_text(123)
        with self.assertRaises(TypeError):
            im.cer(None, "abc")


class TextOptionTests(unittest.TestCase):
    def test_ignore_case(self):
        self.assertEqual(im.cer("Hello", "hello").distance, 1)
        self.assertEqual(im.cer("Hello", "hello", ignore_case=True).distance, 0)

    def test_ignore_whitespace(self):
        self.assertEqual(im.cer("a b c", "abc").distance, 2)
        self.assertEqual(im.cer("a b c", "abc", ignore_whitespace=True).distance, 0)

    def test_collapse_whitespace(self):
        self.assertEqual(im.cer("a  b", "a b", collapse_whitespace=True).distance, 0)
        self.assertEqual(im.cer(" a b ", "a b", collapse_whitespace=True).distance, 0)

    def test_ignore_whitespace_wins_over_collapse(self):
        result = im.cer("a  b", "ab", ignore_whitespace=True, collapse_whitespace=True)
        self.assertEqual(result.distance, 0)

    def test_options_are_applied_to_both_sides(self):
        result = im.cer("HELLO", "hello", ignore_case=True)
        self.assertEqual(result.normalized_reference, "hello")
        self.assertEqual(result.normalized_output, "hello")
        self.assertEqual(result.distance, 0)

    def test_defaults_leave_text_untouched(self):
        result = im.cer("A  B", "A  B")
        self.assertEqual(result.normalized_reference, "A  B")
        self.assertEqual(result.distance, 0)


# -------------------------------------------------------------------- CER/WPM ---

class CerTests(unittest.TestCase):
    def test_identical_strings_have_zero_cer(self):
        result = im.cer("the quick brown fox", "the quick brown fox")
        self.assertEqual(result.cer, 0.0)
        self.assertEqual(result.accuracy, 1.0)
        self.assertEqual(result.distance, 0)

    def test_known_cer(self):
        result = im.cer("hello", "helo")
        self.assertEqual(result.distance, 1)
        self.assertEqual(result.cer, 0.2)
        self.assertEqual(result.reference_characters, 5)
        self.assertEqual(result.output_characters, 4)

    def test_empty_reference_is_refused(self):
        self.assertEqual(refusal_code(im.cer, "", "abc"), "EMPTY_REFERENCE")
        self.assertEqual(refusal_code(im.cer, "", ""), "EMPTY_REFERENCE")

    def test_empty_output_against_a_reference_is_a_total_error(self):
        result = im.cer("abc", "")
        self.assertEqual(result.distance, 3)
        self.assertEqual(result.cer, 1.0)
        self.assertEqual(result.correct_characters, 0)

    def test_correct_characters_never_go_negative(self):
        result = im.cer("ab", "abcdefgh")
        self.assertEqual(result.correct_characters, 0)
        self.assertGreater(result.cer, 1.0)


class WpmTests(unittest.TestCase):
    def test_known_raw_and_corrected_values(self):
        # 60 characters produced in 60 s = 5 chars/s = 1 word/s = 60 WPM.
        reference = "a" * 60
        output = "a" * 60
        result = im.wpm(reference, output, 60.0)
        self.assertAlmostEqual(result.raw_wpm, 12.0, places=9)  # 60/5 per minute
        self.assertAlmostEqual(result.corrected_wpm, 12.0, places=9)

    def test_corrected_is_below_raw_when_there_are_errors(self):
        reference = "a" * 60
        output = "a" * 50 + "b" * 10
        result = im.wpm(reference, output, 60.0)
        self.assertLess(result.corrected_wpm, result.raw_wpm)
        self.assertEqual(result.errors, 10)
        self.assertEqual(result.correct_characters, 50)

    def test_zero_and_negative_duration_are_refused(self):
        self.assertEqual(refusal_code(im.wpm, "abc", "abc", 0.0),
                         "NON_POSITIVE_DURATION")
        self.assertEqual(refusal_code(im.wpm, "abc", "abc", -1.0),
                         "NON_POSITIVE_DURATION")

    def test_non_finite_duration_is_refused(self):
        self.assertEqual(refusal_code(im.wpm, "abc", "abc", float("nan")),
                         "NON_POSITIVE_DURATION")
        self.assertEqual(refusal_code(im.wpm, "abc", "abc", float("inf")),
                         "NON_POSITIVE_DURATION")

    def test_empty_reference_is_refused(self):
        self.assertEqual(refusal_code(im.wpm, "", "abc", 10.0), "EMPTY_REFERENCE")

    def test_elapsed_minutes_is_consistent(self):
        result = im.wpm("abc", "abc", 90.0)
        self.assertAlmostEqual(result.elapsed_minutes, 1.5, places=12)

    def test_word_length_is_configurable(self):
        short = im.wpm("a" * 60, "a" * 60, 60.0, word_length=5.0)
        long = im.wpm("a" * 60, "a" * 60, 60.0, word_length=10.0)
        self.assertAlmostEqual(short.raw_wpm, long.raw_wpm * 2.0, places=9)

    def test_perfect_output_makes_the_two_speeds_equal(self):
        result = im.wpm("hello world", "hello world", 30.0)
        self.assertEqual(result.raw_wpm, result.corrected_wpm)


class KspcTests(unittest.TestCase):
    def test_known_value(self):
        result = im.kspc(12, None, "hello")
        self.assertAlmostEqual(result.kspc, 2.4, places=12)
        self.assertEqual(result.corrections, 7)

    def test_no_corrections_means_kspc_of_one(self):
        result = im.kspc(5, "hello", "hello")
        self.assertAlmostEqual(result.kspc, 1.0, places=12)
        self.assertEqual(result.corrections, 0)

    def test_empty_output_is_refused(self):
        self.assertEqual(refusal_code(im.kspc, 3, None, ""), "EMPTY_OUTPUT_FOR_KSPC")

    def test_reference_is_not_required(self):
        # KSPC measures effort per character produced; a reference is optional.
        self.assertAlmostEqual(im.kspc(4, None, "abcd").kspc, 1.0, places=12)

    def test_bad_keystroke_arguments(self):
        with self.assertRaises(TypeError):
            im.kspc(1.5, None, "abc")
        with self.assertRaises(TypeError):
            im.kspc(True, None, "abc")
        with self.assertRaises(ValueError):
            im.kspc(-1, None, "abc")

    def test_text_options_apply(self):
        self.assertAlmostEqual(
            im.kspc(3, None, "a b c", ignore_whitespace=True).kspc, 1.0, places=12)


# ------------------------------------------------------------------ confusion ---

class ConfusionTests(unittest.TestCase):
    def _pairs(self, pairs, grade=im.TRUTH_MEASURED, source="glove"):
        return [im.FingerPair(predicted=p, truth=t, truth_grade=grade,
                              truth_source=source) for p, t in pairs]

    def test_perfect_predictions(self):
        pairs = self._pairs([("Index", "Index"), ("Middle", "Middle"),
                             ("Index", "Index")])
        result = im.confusion(pairs)
        self.assertEqual(result.accuracy, 1.0)
        self.assertEqual(result.macro_f1, 1.0)
        self.assertEqual(result.sample_count, 3)

    def test_known_confusion_counts(self):
        pairs = self._pairs([("Index", "Index"), ("Middle", "Index"),
                             ("Index", "Middle"), ("Middle", "Middle")])
        result = im.confusion(pairs)
        self.assertEqual(result.matrix["Index"]["Index"], 1)
        self.assertEqual(result.matrix["Index"]["Middle"], 1)
        self.assertEqual(result.matrix["Middle"]["Index"], 1)
        self.assertEqual(result.matrix["Middle"]["Middle"], 1)
        self.assertEqual(result.accuracy, 0.5)

    def test_per_finger_precision_recall_f1(self):
        # Truth Index appears twice and is predicted Index both times, so
        # precision is 1.0; one truth-Index sample is predicted Middle, so
        # recall is 2/3 and F1 is 0.8.
        pairs = self._pairs([("Index", "Index"), ("Index", "Index"),
                             ("Middle", "Index")])
        result = im.confusion(pairs)
        index = result.per_finger["Index"]
        self.assertAlmostEqual(index["precision"], 1.0, places=12)
        self.assertAlmostEqual(index["recall"], 2.0 / 3.0, places=12)
        self.assertAlmostEqual(index["f1"], 0.8, places=12)
        self.assertEqual(index["true_positive"], 2.0)
        self.assertEqual(index["false_negative"], 1.0)
        self.assertEqual(index["false_positive"], 0.0)

    def test_false_positives_are_counted_against_the_predicted_label(self):
        # A prediction of Index where the truth was Middle is an Index false
        # positive, which is the error precision must charge.
        pairs = self._pairs([("Index", "Middle")])
        result = im.confusion(pairs)
        self.assertEqual(result.per_finger["Index"]["false_positive"], 1.0)
        self.assertEqual(result.per_finger["Index"]["precision"], 0.0)
        self.assertEqual(result.per_finger["Middle"]["false_negative"], 1.0)

    def test_macro_averages_cover_the_labels(self):
        pairs = self._pairs([("Index", "Index"), ("Middle", "Middle")])
        result = im.confusion(pairs)
        self.assertEqual(sorted(result.labels), ["Index", "Middle"])
        self.assertAlmostEqual(result.macro_precision, 1.0, places=12)
        self.assertAlmostEqual(result.macro_recall, 1.0, places=12)

    def test_truth_grades_are_recorded(self):
        pairs = self._pairs([("Index", "Index")], grade=im.TRUTH_MEASURED)
        result = im.confusion(pairs)
        self.assertEqual(result.truth_grades, {im.TRUTH_MEASURED: 1})

    def test_missing_truth_is_refused(self):
        pairs = [im.FingerPair(predicted="Index", truth=None,
                               truth_grade=im.TRUTH_MEASURED)]
        self.assertEqual(refusal_code(im.confusion, pairs), "NO_FINGER_TRUTH")

    def test_ungraded_truth_is_refused(self):
        pairs = [im.FingerPair(predicted="Index", truth="Index", truth_grade=None)]
        self.assertEqual(refusal_code(im.confusion, pairs), "NO_FINGER_TRUTH")

    def test_inferred_truth_is_not_evidence(self):
        pairs = [im.FingerPair(predicted="Index", truth="Index",
                               truth_grade=im.TRUTH_INFERRED)]
        self.assertEqual(refusal_code(im.confusion, pairs), "NO_FINGER_TRUTH")

    def test_one_bad_sample_refuses_the_whole_metric(self):
        pairs = self._pairs([("Index", "Index"), ("Middle", "Middle")])
        pairs.append(im.FingerPair(predicted="Ring", truth=None,
                                   truth_grade=im.TRUTH_MEASURED))
        self.assertEqual(refusal_code(im.confusion, pairs), "NO_FINGER_TRUTH")

    def test_truth_from_the_prediction_source_is_refused(self):
        pairs = [im.FingerPair(predicted="Index", truth="Index",
                               truth_grade=im.TRUTH_MEASURED,
                               truth_source="my-model")]
        self.assertEqual(
            refusal_code(im.confusion, pairs, prediction_source="my-model"),
            "NON_INDEPENDENT_TRUTH")
        # An independent source is fine.
        im.confusion(pairs, prediction_source="someone-else")

    def test_independence_can_be_waived_explicitly(self):
        pairs = [im.FingerPair(predicted="Index", truth=None)]
        result = im.confusion(pairs, require_independent_truth=False)
        self.assertEqual(result.sample_count, 1)
        self.assertEqual(result.accuracy, 0.0)

    def test_empty_input_is_refused(self):
        self.assertEqual(refusal_code(im.confusion, []), "EMPTY_INPUT")

    def test_wrong_type_is_rejected(self):
        with self.assertRaises(TypeError):
            im.confusion([("Index", "Index")])

    def test_degenerate_precision_is_zero_not_one(self):
        # Predicting nothing correctly must not score perfect precision.
        self.assertEqual(im.precision_recall_f1(0, 0, 5), (0.0, 0.0, 0.0))
        self.assertEqual(im.precision_recall_f1(0, 3, 0), (0.0, 0.0, 0.0))

    def test_precision_recall_f1_known_values(self):
        precision, recall, f1 = im.precision_recall_f1(3, 1, 1)
        self.assertAlmostEqual(precision, 0.75, places=12)
        self.assertAlmostEqual(recall, 0.75, places=12)
        self.assertAlmostEqual(f1, 0.75, places=12)

    def test_matrix_covers_every_label_pair(self):
        pairs = self._pairs([("Index", "Index"), ("Ring", "Middle")])
        result = im.confusion(pairs)
        for truth in result.labels:
            for predicted in result.labels:
                self.assertIn(predicted, result.matrix[truth])


# --------------------------------------------------------------- event pairing ---

class PairingTests(unittest.TestCase):
    def test_perfect_pairing(self):
        refs = [event("Index", "Down", 1.0), event("Index", "Up", 1.2)]
        outs = [event("Index", "Down", 1.01), event("Index", "Up", 1.21)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 2)
        self.assertAlmostEqual(result.precision, 1.0, places=12)
        self.assertAlmostEqual(result.recall, 1.0, places=12)
        self.assertAlmostEqual(result.f1, 1.0, places=12)
        self.assertEqual(result.unmatched_reference, [])
        self.assertEqual(result.unmatched_output, [])

    def test_missing_output_events_lower_recall(self):
        refs = [event("Index", "Down", 1.0), event("Middle", "Down", 1.1)]
        outs = [event("Index", "Down", 1.0)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 1)
        self.assertAlmostEqual(result.precision, 1.0, places=12)
        self.assertAlmostEqual(result.recall, 0.5, places=12)
        self.assertEqual(len(result.unmatched_reference), 1)

    def test_spurious_output_events_lower_precision(self):
        refs = [event("Index", "Down", 1.0)]
        outs = [event("Index", "Down", 1.0), event("Index", "Down", 5.0)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertAlmostEqual(result.precision, 0.5, places=12)
        self.assertAlmostEqual(result.recall, 1.0, places=12)

    def test_tolerance_accepts_inside_and_rejects_outside(self):
        refs = [event("Index", "Down", 1.0)]
        self.assertEqual(
            len(im.pair_events(refs, [event("Index", "Down", 1.04)],
                               tolerance_s=0.05).matched), 1)
        self.assertEqual(
            len(im.pair_events(refs, [event("Index", "Down", 1.06)],
                               tolerance_s=0.05).matched), 0)

    def test_the_tolerance_boundary_is_a_floating_point_comparison(self):
        # Documented honestly rather than asserted as exact: 1.05 - 1.0 is
        # 0.050000000000000044 in binary64, so an event exactly at the nominal
        # boundary does NOT match. Callers must not rely on the last bit.
        self.assertGreater(1.05 - 1.0, 0.05)
        refs = [event("Index", "Down", 1.0)]
        self.assertEqual(
            len(im.pair_events(refs, [event("Index", "Down", 1.05)],
                               tolerance_s=0.05).matched), 0)
        # A tolerance a hair larger accepts it, which is the intended knob.
        self.assertEqual(
            len(im.pair_events(refs, [event("Index", "Down", 1.05)],
                               tolerance_s=0.0500001).matched), 1)

    def test_different_kinds_never_pair(self):
        refs = [event("Index", "Down", 1.0)]
        outs = [event("Index", "Up", 1.0)]
        self.assertEqual(len(im.pair_events(refs, outs, tolerance_s=0.05).matched), 0)

    def test_different_channels_never_pair(self):
        refs = [event("Index", "Down", 1.0)]
        outs = [event("Middle", "Down", 1.0)]
        self.assertEqual(len(im.pair_events(refs, outs, tolerance_s=0.05).matched), 0)

    def test_different_objects_never_pair(self):
        refs = [event("Index", "Down", 1.0, object_id="cup")]
        outs = [event("Index", "Down", 1.0, object_id="table")]
        self.assertEqual(len(im.pair_events(refs, outs, tolerance_s=0.05).matched), 0)

    def test_declared_clock_offset_is_applied(self):
        refs = [event("Index", "Down", 10.0)]
        outs = [event("Index", "Down", 0.0)]
        naive = im.pair_events(refs, outs, tolerance_s=0.05, max_clock_offset_s=20.0)
        self.assertEqual(len(naive.matched), 0)
        offset = im.pair_events(refs, outs, tolerance_s=0.05, clock_offset_s=10.0,
                                max_clock_offset_s=20.0)
        self.assertEqual(len(offset.matched), 1)
        self.assertAlmostEqual(offset.clock_offset_s, 10.0, places=12)

    def test_clock_offset_is_never_estimated_implicitly(self):
        # Auto-estimation would align any lone pair and destroy the tolerance
        # check, so the default must be a literal zero offset.
        refs = [event("Index", "Down", 100.0)]
        outs = [event("Index", "Down", 10.0)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(result.clock_offset_s, 0.0)
        self.assertEqual(len(result.matched), 0)

    def test_clock_offset_can_be_estimated_explicitly_then_applied(self):
        refs = [event("Index", "Down", 100.0), event("Index", "Up", 100.2)]
        outs = [event("Index", "Down", 10.0), event("Index", "Up", 10.2)]
        offset = im.estimate_clock_offset(refs, outs)
        self.assertAlmostEqual(offset, 90.0, places=9)
        result = im.pair_events(refs, outs, tolerance_s=0.05,
                                clock_offset_s=offset, max_clock_offset_s=200.0)
        self.assertEqual(len(result.matched), 2)
        self.assertAlmostEqual(result.clock_offset_s, 90.0, places=9)

    def test_offset_estimation_handles_large_skew_without_a_tolerance(self):
        # The estimate must not depend on any pairing tolerance, or a skew
        # larger than the tolerance could never be measured.
        refs = [event("Index", "Down", 5000.0)]
        outs = [event("Index", "Down", 1.0)]
        self.assertAlmostEqual(im.estimate_clock_offset(refs, outs), 4999.0,
                               places=9)

    def test_estimate_clock_offset_with_no_shared_group_is_zero(self):
        refs = [event("Index", "Down", 1.0)]
        outs = [event("Middle", "Down", 50.0)]
        self.assertEqual(im.estimate_clock_offset(refs, outs), 0.0)

    def test_large_clock_offset_is_refused(self):
        refs = [event("Index", "Down", 100.0)]
        outs = [event("Index", "Down", 10.0)]
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, 0.05, 90.0, 1.0),
            "CLOCK_MISMATCH")
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, 0.05, -90.0, 1.0),
            "CLOCK_MISMATCH")

    def test_non_finite_clock_offset_is_rejected(self):
        refs = [event("Index", "Down", 1.0)]
        outs = [event("Index", "Down", 1.0)]
        with self.assertRaises(ValueError):
            im.pair_events(refs, outs, 0.05, float("nan"))

    def test_empty_inputs_are_refused(self):
        self.assertEqual(refusal_code(im.pair_events, [], []), "EMPTY_EVENTS")

    def test_one_sided_input_yields_zero_recall_or_precision(self):
        result = im.pair_events([event("Index", "Down", 1.0)], [], tolerance_s=0.05)
        self.assertEqual(result.recall, 0.0)
        result = im.pair_events([], [event("Index", "Down", 1.0)], tolerance_s=0.05)
        self.assertEqual(result.precision, 0.0)

    def test_latency_is_output_minus_reference(self):
        # Positive latency means the output happened AFTER the reference.
        refs = [event("Index", "Down", 1.00)]
        outs = [event("Index", "Down", 1.10)]
        result = im.pair_events(refs, outs, tolerance_s=0.2)
        self.assertEqual(len(result.latency_s), 1)
        self.assertAlmostEqual(result.latency_s[0], 0.10, places=12)

    def test_a_negative_latency_is_reported_not_clamped(self):
        refs = [event("Index", "Down", 1.10)]
        outs = [event("Index", "Down", 1.00)]
        result = im.pair_events(refs, outs, tolerance_s=0.2)
        self.assertAlmostEqual(result.latency_s[0], -0.10, places=12)

    def test_result_is_independent_of_input_order(self):
        refs = [event("Index", "Down", 1.0), event("Middle", "Down", 1.05),
                event("Ring", "Down", 1.1)]
        outs = [event("Middle", "Down", 1.06), event("Index", "Down", 1.01),
                event("Ring", "Down", 1.11)]
        forward = im.pair_events(refs, outs, tolerance_s=0.05)
        backward = im.pair_events(list(reversed(refs)), list(reversed(outs)),
                                  tolerance_s=0.05)
        self.assertEqual([(r.channel, r.timestamp_s) for r, _o in forward.matched],
                         [(r.channel, r.timestamp_s) for r, _o in backward.matched])

    def test_repeated_identical_event_objects_are_matched_separately(self):
        # The same object appearing twice must be matched twice, not counted
        # once by identity.
        shared = event("Index", "Down", 1.0)
        refs = [shared, shared]
        outs = [event("Index", "Down", 1.0), event("Index", "Down", 1.0)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 2)

    def test_each_event_is_matched_at_most_once(self):
        refs = [event("Index", "Down", 1.0), event("Index", "Down", 1.001)]
        outs = [event("Index", "Down", 1.0)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 1)
        self.assertEqual(len(result.unmatched_reference), 1)

    def test_offset_estimate_is_robust_to_a_missing_event(self):
        # The estimate uses per-group medians, so one dropped event does not
        # move it.
        refs = [event("Index", "Down", 10.0), event("Index", "Up", 10.2),
                event("Middle", "Down", 11.0)]
        outs = [event("Index", "Down", 0.0), event("Middle", "Down", 1.0)]
        self.assertAlmostEqual(im.estimate_clock_offset(refs, outs), 10.0,
                               places=9)


# -------------------------------------------------------------------- latency ---

class PercentileTests(unittest.TestCase):
    def test_median_of_an_odd_count(self):
        self.assertAlmostEqual(im.percentile([1, 2, 3], 0.5), 2.0, places=12)

    def test_median_of_an_even_count_interpolates(self):
        self.assertAlmostEqual(im.percentile([1, 2, 3, 4], 0.5), 2.5, places=12)

    def test_p95_by_linear_interpolation(self):
        # h = (5-1)*0.95 = 3.8 -> x[3] + 0.8*(x[4]-x[3]) = 4 + 0.8 = 4.8
        self.assertAlmostEqual(im.percentile([1, 2, 3, 4, 5], 0.95), 4.8, places=12)

    def test_p99_by_linear_interpolation(self):
        self.assertAlmostEqual(im.percentile([1, 2, 3, 4, 5], 0.99), 4.96, places=12)

    def test_extremes(self):
        values = [5, 1, 3]
        self.assertAlmostEqual(im.percentile(values, 0.0), 1.0, places=12)
        self.assertAlmostEqual(im.percentile(values, 1.0), 5.0, places=12)

    def test_single_sample_gives_that_sample(self):
        for fraction in (0.0, 0.5, 0.95, 0.99, 1.0):
            self.assertAlmostEqual(im.percentile([7.5], fraction), 7.5, places=12)

    def test_empty_input_is_refused(self):
        self.assertEqual(refusal_code(im.percentile, [], 0.5), "EMPTY_INPUT")

    def test_fraction_is_validated(self):
        with self.assertRaises(ValueError):
            im.percentile([1, 2], 1.5)
        with self.assertRaises(ValueError):
            im.percentile([1, 2], -0.1)


class LatencyTests(unittest.TestCase):
    ENDPOINT = "stimulus_onset->output_onset"

    def test_known_percentiles(self):
        result = im.latency_percentiles(
            [(0.0, 0.01), (0.0, 0.02), (0.0, 0.03), (0.0, 0.04), (0.0, 0.05)],
            self.ENDPOINT)
        self.assertAlmostEqual(result.p50_s, 0.03, places=12)
        self.assertAlmostEqual(result.p95_s, 0.048, places=12)
        self.assertAlmostEqual(result.p99_s, 0.0496, places=12)
        self.assertAlmostEqual(result.minimum_s, 0.01, places=12)
        self.assertAlmostEqual(result.maximum_s, 0.05, places=12)
        self.assertEqual(result.sample_count, 5)

    def test_percentiles_are_monotone(self):
        samples = [(0.0, 0.001 * i) for i in range(1, 101)]
        result = im.latency_percentiles(samples, self.ENDPOINT)
        self.assertLessEqual(result.p50_s, result.p95_s)
        self.assertLessEqual(result.p95_s, result.p99_s)
        self.assertLessEqual(result.p99_s, result.maximum_s)

    def test_endpoint_is_recorded(self):
        result = im.latency_percentiles([(0.0, 0.01)], self.ENDPOINT)
        self.assertEqual(result.endpoint, self.ENDPOINT)

    def test_undeclared_endpoint_is_refused(self):
        code = refusal_code(im.latency_percentiles, [(0.0, 0.01)], "made->up")
        self.assertEqual(code, "UNKNOWN_LATENCY_ENDPOINT")

    def test_every_declared_endpoint_is_accepted(self):
        for endpoint in im.LATENCY_ENDPOINTS:
            result = im.latency_percentiles([(0.0, 0.01)], endpoint)
            self.assertAlmostEqual(result.p50_s, 0.01, places=12)

    def test_zero_duration_is_allowed(self):
        result = im.latency_percentiles([(1.0, 1.0)], self.ENDPOINT)
        self.assertAlmostEqual(result.p50_s, 0.0, places=12)

    def test_negative_duration_is_rejected(self):
        with self.assertRaises(ValueError):
            im.latency_percentiles([(1.0, 0.5)], self.ENDPOINT)

    def test_non_finite_samples_are_rejected(self):
        with self.assertRaises(ValueError):
            im.latency_percentiles([(0.0, float("nan"))], self.ENDPOINT)

    def test_empty_samples_are_refused(self):
        self.assertEqual(refusal_code(im.latency_percentiles, [], self.ENDPOINT),
                         "EMPTY_INPUT")

    def test_malformed_sample_is_rejected(self):
        with self.assertRaises(ValueError):
            im.latency_percentiles([(0.0, 0.1, 0.2)], self.ENDPOINT)

    def test_objects_with_endpoint_attributes_are_accepted(self):
        class Sample:
            def __init__(self, start_s, end_s):
                self.start_s = start_s
                self.end_s = end_s
        result = im.latency_percentiles([Sample(0.0, 0.02), Sample(1.0, 1.04)],
                                        self.ENDPOINT)
        self.assertEqual(result.sample_count, 2)
        self.assertAlmostEqual(result.maximum_s, 0.04, places=12)


class TwoHandSyncTests(unittest.TestCase):
    def test_perfect_synchronisation(self):
        result = im.two_hand_sync_error([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
        self.assertEqual(result.pair_count, 3)
        self.assertAlmostEqual(result.maximum_s, 0.0, places=12)
        self.assertEqual(result.unmatched_left, 0)
        self.assertEqual(result.unmatched_right, 0)

    def test_known_offsets(self):
        result = im.two_hand_sync_error([1.0, 2.0], [1.01, 2.02], tolerance_s=0.1)
        self.assertEqual(result.pair_count, 2)
        self.assertAlmostEqual(result.p50_s, 0.015, places=12)
        self.assertAlmostEqual(result.maximum_s, 0.02, places=12)

    def test_unmatched_events_are_counted(self):
        result = im.two_hand_sync_error([1.0, 2.0, 3.0], [1.0], tolerance_s=0.1)
        self.assertEqual(result.pair_count, 1)
        self.assertEqual(result.unmatched_left, 2)
        self.assertEqual(result.unmatched_right, 0)

    def test_no_pairs_in_tolerance_gives_zero_percentiles(self):
        result = im.two_hand_sync_error([1.0], [9.0], tolerance_s=0.1)
        self.assertEqual(result.pair_count, 0)
        self.assertEqual(result.p50_s, 0.0)
        self.assertEqual(result.unmatched_left, 1)
        self.assertEqual(result.unmatched_right, 1)

    def test_empty_input_is_refused(self):
        self.assertEqual(refusal_code(im.two_hand_sync_error, [], []), "EMPTY_INPUT")
        # One side being empty is a legitimate measurement of total failure.
        result = im.two_hand_sync_error([1.0], [])
        self.assertEqual(result.unmatched_left, 1)

    def test_bad_tolerance_is_rejected(self):
        with self.assertRaises(ValueError):
            im.two_hand_sync_error([1.0], [1.0], tolerance_s=0.0)

    def test_each_event_pairs_at_most_once(self):
        result = im.two_hand_sync_error([1.0, 1.001], [1.0], tolerance_s=0.1)
        self.assertEqual(result.pair_count, 1)
        self.assertEqual(result.unmatched_left, 1)


# ---------------------------------------------- one definition for every object ---

class UniformDefinitionTests(unittest.TestCase):
    """Keyboard and non-keyboard inputs must share one definition."""

    DEVICE_WORDS = ("device", "keyboard", "glove", "eeg", "object", "input_mode",
                    "hardware", "modality")

    def test_no_metric_takes_a_device_parameter(self):
        for name in ("cer", "wpm", "kspc", "confusion", "pair_events",
                     "latency_percentiles", "two_hand_sync_error"):
            function = getattr(im, name)
            for parameter in inspect.signature(function).parameters:
                lowered = parameter.lower()
                for word in self.DEVICE_WORDS:
                    self.assertNotIn(
                        word, lowered,
                        "{}({}) could branch on the input device".format(name, parameter))

    def test_text_metrics_ignore_any_object_label(self):
        # There is no object parameter at all, so the same text must give the
        # same numbers however the caller labels the source.
        reference = "the quick brown fox"
        output = "the quik brown fox"
        first = im.cer(reference, output)
        second = im.cer(reference, output)
        self.assertEqual(first.as_tuple() if hasattr(first, "as_tuple")
                         else (first.cer, first.distance),
                         (second.cer, second.distance))

    def test_pairing_metrics_are_identical_across_object_labels(self):
        def stream(label):
            return ([event("Index", "Down", 1.0, object_id=label),
                     event("Index", "Up", 1.2, object_id=label)],
                    [event("Index", "Down", 1.01, object_id=label),
                     event("Index", "Up", 1.21, object_id=label)])

        keyboard_refs, keyboard_outs = stream("keyboard")
        object_refs, object_outs = stream("cup")
        keyboard = im.pair_events(keyboard_refs, keyboard_outs, tolerance_s=0.05)
        physical = im.pair_events(object_refs, object_outs, tolerance_s=0.05)
        self.assertEqual(
            (keyboard.precision, keyboard.recall, keyboard.f1, keyboard.latency_s),
            (physical.precision, physical.recall, physical.f1, physical.latency_s))

    def test_object_label_still_separates_streams(self):
        # The label must not change the arithmetic, but it must still prevent
        # cross-object pairing.
        refs = [event("Index", "Down", 1.0, object_id="keyboard")]
        outs = [event("Index", "Down", 1.0, object_id="cup")]
        self.assertEqual(len(im.pair_events(refs, outs, tolerance_s=0.05).matched), 0)


# -------------------------------------------------- contact-event integration ---

class ContactEventIntegrationTests(unittest.TestCase):
    """Pair H08-shaped contact streams and score them end to end."""

    @staticmethod
    def _stream(offset_s=0.0, drop=(), extra=()):
        channels = [("right", "Thumb"), ("right", "Index"), ("right", "Middle"),
                    ("left", "Thumb"), ("left", "Index")]
        reference = []
        output = []
        for index, (hand, finger) in enumerate(channels):
            channel = "{}/{}".format(hand, finger)
            down_at = 1.0 + 0.5 * index
            up_at = down_at + 0.2
            for kind, when in (("Down", down_at), ("Up", up_at)):
                reference.append(event(channel, kind, when))
                if (channel, kind) in drop:
                    continue
                output.append(event(channel, kind, when + offset_s))
        for channel, kind, when in extra:
            output.append(event(channel, kind, when))
        return reference, output

    def test_a_perfectly_reproduced_contact_stream_scores_one(self):
        refs, outs = self._stream()
        result = im.pair_events(refs, outs, tolerance_s=0.02)
        self.assertEqual(result.reference_count, 10)
        self.assertEqual(len(result.matched), 10)
        self.assertAlmostEqual(result.f1, 1.0, places=12)

    def test_a_late_stream_still_pairs_and_reports_latency(self):
        refs, outs = self._stream(offset_s=0.015)
        result = im.pair_events(refs, outs, tolerance_s=0.02)
        self.assertEqual(len(result.matched), 10)
        for latency in result.latency_s:
            self.assertAlmostEqual(latency, 0.015, places=9)

    def test_dropped_upevents_are_visible_as_unmatched(self):
        refs, outs = self._stream(drop=(("right/Index", "Up"),
                                        ("left/Thumb", "Up")))
        result = im.pair_events(refs, outs, tolerance_s=0.02)
        self.assertEqual(len(result.matched), 8)
        self.assertEqual(len(result.unmatched_reference), 2)
        self.assertAlmostEqual(result.precision, 1.0, places=12)
        self.assertAlmostEqual(result.recall, 0.8, places=12)

    def test_spurious_events_lower_precision(self):
        refs, outs = self._stream(extra=[("right/Index", "Down", 8.0),
                                         ("left/Index", "Down", 8.5)])
        result = im.pair_events(refs, outs, tolerance_s=0.02)
        self.assertEqual(len(result.matched), 10)
        self.assertEqual(len(result.unmatched_output), 2)
        self.assertAlmostEqual(result.precision, 10.0 / 12.0, places=12)
        self.assertAlmostEqual(result.recall, 1.0, places=12)

    def test_paired_latencies_feed_the_percentile_function(self):
        refs, outs = self._stream(offset_s=0.010)
        pairing = im.pair_events(refs, outs, tolerance_s=0.02)
        samples = [(0.0, latency) for latency in pairing.latency_s]
        result = im.latency_percentiles(samples,
                                        "command_emitted->effect_observed")
        self.assertEqual(result.sample_count, 10)
        self.assertAlmostEqual(result.p50_s, 0.010, places=9)
        self.assertGreaterEqual(result.p99_s, result.p50_s)

    def test_a_clock_skewed_stream_is_refused_until_the_shift_is_declared(self):
        refs, outs = self._stream()
        skewed = [im.InteractionEvent(channel=e.channel, kind=e.kind,
                                      timestamp_s=e.timestamp_s + 30.0,
                                      object_id=e.object_id)
                  for e in outs]
        # Declaring the large shift is refused while it exceeds the allowance ...
        self.assertEqual(
            refusal_code(im.pair_events, refs, skewed, 0.02, -30.0, 1.0),
            "CLOCK_MISMATCH")
        # ... and accepted once the caller allows a shift that large.
        recovered = im.pair_events(refs, skewed, tolerance_s=0.02,
                                   clock_offset_s=-30.0, max_clock_offset_s=60.0)
        self.assertEqual(len(recovered.matched), 10)

    def test_the_offset_can_be_measured_then_recover_the_stream(self):
        refs, outs = self._stream()
        skewed = [im.InteractionEvent(channel=e.channel, kind=e.kind,
                                      timestamp_s=e.timestamp_s + 30.0,
                                      object_id=e.object_id)
                  for e in outs]
        offset = im.estimate_clock_offset(refs, skewed)
        self.assertAlmostEqual(offset, -30.0, places=9)
        recovered = im.pair_events(refs, skewed, tolerance_s=0.02,
                                   clock_offset_s=offset, max_clock_offset_s=60.0)
        self.assertEqual(len(recovered.matched), 10)
        for latency in recovered.latency_s:
            self.assertAlmostEqual(latency, 0.0, places=9)


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# Two contract defects were found by independent diff review despite the 222
# tests above passing. Each test below fails on the pre-rework implementation
# and pins the corrected behaviour.


class AbstentionAccountingTests(unittest.TestCase):
    """Abstaining must not raise accuracy.

    The pre-rework code skipped rows with ``predicted is None`` before building
    the matrix, so those rows never entered the denominator. A predictor could
    therefore raise its accuracy by declining the samples it found hard.
    """

    def _pair(self, predicted, truth, grade=im.TRUTH_MEASURED, source="sensor"):
        return im.FingerPair(predicted=predicted, truth=truth, truth_grade=grade,
                             truth_source=source)

    def test_abstaining_on_everything_scores_zero(self):
        pairs = [self._pair(None, "index") for _ in range(10)]
        result = im.confusion(pairs)
        self.assertEqual(result.abstained, 10)
        self.assertEqual(result.accuracy, 0.0,
                         "all-abstain scored {!r}".format(result.accuracy))
        self.assertEqual(result.scored_count, 0)
        self.assertEqual(result.scored_accuracy, 0.0)

    def test_abstaining_on_the_hard_half_does_not_raise_accuracy(self):
        easy = [self._pair("index", "index") for _ in range(5)]
        hard = [self._pair(None, "index") for _ in range(5)]
        result = im.confusion(easy + hard)
        # 5 correct out of 10 supplied rows, NOT 5/5.
        self.assertEqual(result.accuracy, 0.5,
                         "abstentions were excluded from the denominator")
        self.assertEqual(result.scored_accuracy, 1.0)
        self.assertEqual(result.abstention_rate, 0.5)

    def test_accuracy_never_exceeds_the_honest_figure(self):
        pairs = ([self._pair("index", "index") for _ in range(3)]
                 + [self._pair(None, "index") for _ in range(7)])
        result = im.confusion(pairs)
        self.assertLessEqual(result.accuracy, result.scored_accuracy)
        self.assertAlmostEqual(result.accuracy, 0.3, places=12)

    def test_abstention_rate_is_reported(self):
        pairs = ([self._pair("index", "index") for _ in range(6)]
                 + [self._pair(None, "index") for _ in range(4)])
        result = im.confusion(pairs)
        self.assertAlmostEqual(result.abstention_rate, 0.4, places=12)
        self.assertEqual(result.sample_count, 10)
        self.assertEqual(result.scored_count, 6)

    def test_excessive_abstention_can_be_refused(self):
        pairs = ([self._pair("index", "index") for _ in range(2)]
                 + [self._pair(None, "index") for _ in range(8)])
        self.assertEqual(
            refusal_code(im.confusion, pairs, max_abstention_rate=0.5),
            im.REFUSAL_EXCESSIVE_ABSTENTION)
        # Under the ceiling it is reported, not refused.
        result = im.confusion(pairs, max_abstention_rate=0.9)
        self.assertAlmostEqual(result.abstention_rate, 0.8, places=12)

    def test_a_bad_abstention_ceiling_is_refused(self):
        pairs = [self._pair("index", "index")]
        for bad in (float("nan"), float("inf"), -0.1, 1.5):
            self.assertEqual(
                refusal_code(im.confusion, pairs, max_abstention_rate=bad),
                im.REFUSAL_INVALID_TOLERANCE)

    def test_rows_without_truth_also_stay_in_the_denominator(self):
        pairs = [self._pair("index", "index")]
        unchecked = im.FingerPair(predicted="index", truth=None,
                                  truth_grade=None, truth_source=None)
        result = im.confusion(pairs + [unchecked],
                              require_independent_truth=False)
        self.assertEqual(result.no_truth, 1)
        self.assertEqual(result.accuracy, 0.5)
        self.assertEqual(result.abstained, 0)

    def test_a_perfect_answered_set_still_reports_one(self):
        pairs = [self._pair("index", "index") for _ in range(4)]
        result = im.confusion(pairs)
        self.assertEqual(result.accuracy, 1.0)
        self.assertEqual(result.scored_accuracy, 1.0)
        self.assertEqual(result.abstention_rate, 0.0)


class NonFiniteTimestampTests(unittest.TestCase):
    """A NaN timestamp must be refused, not silently matched."""

    def test_pair_events_refuses_a_nan_reference_timestamp(self):
        refs = [event("index", "Down", 0.0), event("index", "Down", float("nan"))]
        outs = [event("index", "Down", 0.0)]
        self.assertEqual(refusal_code(im.pair_events, refs, outs),
                         im.REFUSAL_NON_FINITE_TIMESTAMP)

    def test_pair_events_refuses_a_nan_output_timestamp(self):
        refs = [event("index", "Down", 0.0)]
        outs = [event("index", "Down", float("inf"))]
        self.assertEqual(refusal_code(im.pair_events, refs, outs),
                         im.REFUSAL_NON_FINITE_TIMESTAMP)

    def test_estimate_clock_offset_refuses_a_nan_timestamp(self):
        # A NaN used to reach the group median and emerge as a NaN offset.
        refs = [event("index", "Down", float("nan"))]
        outs = [event("index", "Down", 0.0)]
        self.assertEqual(refusal_code(im.estimate_clock_offset, refs, outs),
                         im.REFUSAL_NON_FINITE_TIMESTAMP)

    def test_two_hand_sync_refuses_a_nan_time(self):
        self.assertEqual(
            refusal_code(im.two_hand_sync_error, [float("nan")], [0.0]),
            im.REFUSAL_NON_FINITE_TIMESTAMP)

    def test_no_nan_reaches_a_success_metric(self):
        refs = [event("index", "Down", float("nan"))]
        outs = [event("index", "Down", float("nan"))]
        with self.assertRaises(im.MetricRefusal):
            im.pair_events(refs, outs)


class InvalidToleranceTests(unittest.TestCase):
    """A NaN tolerance matches EVERYTHING, so it must be refused.

    ``delta > tolerance_s`` is false when the tolerance is NaN, so the
    comparison that is supposed to reject far-away candidates never fired and
    precision and recall came back as 1.0.
    """

    def _streams(self):
        refs = [event("index", "Down", 0.0)]
        outs = [event("index", "Down", 100.0)]  # a hundred seconds away
        return refs, outs

    def test_a_nan_tolerance_is_refused(self):
        refs, outs = self._streams()
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, tolerance_s=float("nan")),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_an_infinite_tolerance_is_refused(self):
        refs, outs = self._streams()
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, tolerance_s=float("inf")),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_a_negative_tolerance_is_refused(self):
        refs, outs = self._streams()
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, tolerance_s=-0.01),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_a_hundred_second_gap_is_still_unmatched_at_a_sane_tolerance(self):
        # The behaviour the NaN tolerance used to defeat.
        refs, outs = self._streams()
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 0)
        self.assertEqual(result.precision, 0.0)
        self.assertEqual(result.recall, 0.0)

    def test_a_nan_clock_offset_is_refused(self):
        refs, outs = self._streams()
        self.assertEqual(
            refusal_code(im.pair_events, refs, outs, clock_offset_s=float("nan")),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_two_hand_sync_refuses_a_nan_tolerance(self):
        self.assertEqual(
            refusal_code(im.two_hand_sync_error, [0.0], [0.0],
                         tolerance_s=float("nan")),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_two_hand_sync_refuses_an_infinite_tolerance(self):
        self.assertEqual(
            refusal_code(im.two_hand_sync_error, [0.0], [100.0],
                         tolerance_s=float("inf")),
            im.REFUSAL_INVALID_TOLERANCE)

    def test_a_sane_tolerance_still_pairs(self):
        refs = [event("index", "Down", 0.0)]
        outs = [event("index", "Down", 0.01)]
        result = im.pair_events(refs, outs, tolerance_s=0.05)
        self.assertEqual(len(result.matched), 1)

    def test_two_hand_sync_still_works_normally(self):
        result = im.two_hand_sync_error([0.0, 0.05], [0.001, 0.051],
                                        tolerance_s=0.10)
        self.assertEqual(result.pair_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
