"""Tests for the DS-H15-001 deterministic synergy / shared-control baseline.

Run with either of:

    python -m unittest research.virtual_hand.test_synergy_decoder -v
    python -m unittest discover -s research/virtual_hand -p "test_*.py" -v

The suite is adversarial. In particular it verifies the eigen-solver against
hand-checkable cases before trusting any PCA number, it checks that the
zero-assistance equality is BIT-exact rather than approximate, and it checks
that the holdout metric actually responds to noise (a holdout that ignores its
noise argument would otherwise pass the acceptance bar vacuously).

Every test is deterministic: fixed seeds, no wall clock, no network, no
third-party package.
"""

import dataclasses
import math
import os
import random
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.virtual_hand import reference_kinematics as rk  # noqa: E402
from research.virtual_hand import synergy_decoder as sd  # noqa: E402

BASIS_SEEDS = (20261130, 1, 7, 42, 2026)
SIGMAS = (0.01, 0.02, 0.04)


def train_data(basis_seed=20261130, samples=200, rank=4):
    return sd.rank4_dataset(sample_count=samples, rank=rank,
                            basis_seed=basis_seed, sample_seed=basis_seed + 1)


def fitted(rank=4, basis_seed=20261130, samples=200):
    decoder = sd.SynergyDecoder()
    decoder.fit(train_data(basis_seed, samples, rank), rank=rank)
    return decoder


# --------------------------------------------------------------- eigen-solver ---

class JacobiTests(unittest.TestCase):
    def test_diagonal_matrix_gives_its_diagonal_sorted_descending(self):
        matrix = [[3.0, 0.0, 0.0], [0.0, 7.0, 0.0], [0.0, 0.0, 1.0]]
        values, vectors = sd.jacobi_eigen_symmetric(matrix)
        self.assertEqual([round(v, 9) for v in values], [7.0, 3.0, 1.0])
        self.assertEqual(len(vectors), 3)

    def test_two_by_two_known_case(self):
        # [[2,1],[1,2]] has eigenvalues 3 and 1 with (1,1)/sqrt2 and (1,-1)/sqrt2.
        values, vectors = sd.jacobi_eigen_symmetric([[2.0, 1.0], [1.0, 2.0]])
        self.assertAlmostEqual(values[0], 3.0, places=12)
        self.assertAlmostEqual(values[1], 1.0, places=12)
        self.assertAlmostEqual(abs(vectors[0][0]), 1.0 / math.sqrt(2.0), places=12)
        self.assertAlmostEqual(abs(vectors[0][1]), 1.0 / math.sqrt(2.0), places=12)

    def test_eigenvectors_are_orthonormal(self):
        rng = random.Random(5)
        n = 8
        raw = [[rng.gauss(0.0, 1.0) for _ in range(n)] for _ in range(n)]
        matrix = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                matrix[i][j] = (raw[i][j] + raw[j][i]) / 2.0
        _values, vectors = sd.jacobi_eigen_symmetric(matrix)
        for i in range(n):
            norm = math.sqrt(sum(c * c for c in vectors[i]))
            self.assertAlmostEqual(norm, 1.0, places=10)
            for j in range(i + 1, n):
                dot = sum(a * b for a, b in zip(vectors[i], vectors[j]))
                self.assertAlmostEqual(dot, 0.0, places=9)

    def test_eigenpairs_satisfy_the_defining_equation(self):
        rng = random.Random(9)
        n = 6
        raw = [[rng.gauss(0.0, 1.0) for _ in range(n)] for _ in range(n)]
        matrix = [[(raw[i][j] + raw[j][i]) / 2.0 for j in range(n)] for i in range(n)]
        values, vectors = sd.jacobi_eigen_symmetric(matrix)
        for value, vector in zip(values, vectors):
            for i in range(n):
                lhs = sum(matrix[i][j] * vector[j] for j in range(n))
                self.assertAlmostEqual(lhs, value * vector[i], places=8)

    def test_reconstruction_rebuilds_the_original_matrix(self):
        rng = random.Random(13)
        n = 7
        raw = [[rng.gauss(0.0, 1.0) for _ in range(n)] for _ in range(n)]
        matrix = [[(raw[i][j] + raw[j][i]) / 2.0 for j in range(n)] for i in range(n)]
        values, vectors = sd.jacobi_eigen_symmetric(matrix)
        for i in range(n):
            for j in range(n):
                rebuilt = sum(values[k] * vectors[k][i] * vectors[k][j]
                              for k in range(n))
                self.assertAlmostEqual(rebuilt, matrix[i][j], places=9)

    def test_sign_convention_is_pinned(self):
        # The largest-magnitude entry of every component is positive, so two
        # runs cannot disagree on an eigenvector's sign.
        rng = random.Random(21)
        n = 5
        raw = [[rng.gauss(0.0, 1.0) for _ in range(n)] for _ in range(n)]
        matrix = [[(raw[i][j] + raw[j][i]) / 2.0 for j in range(n)] for i in range(n)]
        first = sd.jacobi_eigen_symmetric(matrix)
        second = sd.jacobi_eigen_symmetric(matrix)
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[1], second[1])
        for component in first[1]:
            pivot = max(range(n), key=lambda i: (abs(component[i]), -i))
            self.assertGreaterEqual(component[pivot], 0.0)

    def test_non_square_and_non_symmetric_are_rejected(self):
        with self.assertRaises(ValueError):
            sd.jacobi_eigen_symmetric([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        with self.assertRaises(ValueError):
            sd.jacobi_eigen_symmetric([[1.0, 5.0], [2.0, 1.0]])

    def test_empty_matrix(self):
        self.assertEqual(sd.jacobi_eigen_symmetric([]), ([], []))


# ------------------------------------------------------------------- fitting ---

class FitTests(unittest.TestCase):
    def test_rank_four_data_reconstructs_exactly(self):
        decoder = fitted(rank=4)
        basis = decoder.basis
        self.assertEqual(basis.rank, 4)
        self.assertEqual(basis.data_rank, 4)
        self.assertLess(decoder.reconstruction_error(train_data()), 1e-6)

    def test_train_nrmse_has_orders_of_margin(self):
        for seed in BASIS_SEEDS:
            decoder = fitted(rank=4, basis_seed=seed)
            error = decoder.reconstruction_error(train_data(seed))
            self.assertLess(error, 1e-9,
                            "seed {}: NRMSE {:.3e} is too close to the 1e-6 bar".format(
                                seed, error))

    def test_explained_variance_is_descending_and_normalised(self):
        basis = fitted().basis
        ratios = basis.explained_variance_ratio
        self.assertEqual(ratios, sorted(ratios, reverse=True))
        self.assertAlmostEqual(sum(ratios), 1.0, places=9)

    def test_eigenvalues_are_descending_and_positive(self):
        basis = fitted().basis
        self.assertEqual(basis.eigenvalues, sorted(basis.eigenvalues, reverse=True))
        for value in basis.eigenvalues:
            self.assertGreater(value, 0.0)

    def test_fit_is_deterministic(self):
        first = fitted()
        second = fitted()
        self.assertEqual(first.basis.mean, second.basis.mean)
        self.assertEqual(first.basis.components, second.basis.components)
        self.assertEqual(first.basis.eigenvalues, second.basis.eigenvalues)

    def test_rank_deficiency_is_handled_explicitly(self):
        # Data that only spans two dimensions, asked for rank four.
        samples = sd.rank4_dataset(sample_count=100, rank=2, basis_seed=3,
                                   sample_seed=4)
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(samples, rank=4)
        self.assertEqual(basis.rank, 2, "the basis must not invent components")
        self.assertEqual(basis.data_rank, 2)
        self.assertLess(decoder.reconstruction_error(samples), 1e-9)
        # Decoding still works; a longer intent is refused rather than ignored.
        self.assertEqual(len(decoder.decode([1.0, 0.5]).final_output), sd.CONTROL_COUNT)
        with self.assertRaises(ValueError):
            decoder.decode([1.0, 0.5, 0.0, 0.0])

    def test_constant_data_yields_an_empty_basis(self):
        samples = [[0.4] * sd.CONTROL_COUNT for _ in range(20)]
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(samples, rank=4)
        self.assertEqual(basis.rank, 0)
        self.assertEqual(basis.data_rank, 0)
        result = decoder.decode([])
        self.assertEqual(result.final_output, [0.4] * sd.CONTROL_COUNT)

    def test_fit_validates_its_input(self):
        decoder = sd.SynergyDecoder()
        with self.assertRaises(ValueError):
            decoder.fit([])
        with self.assertRaises(ValueError):
            decoder.fit([[0.0] * 19])
        with self.assertRaises(ValueError):
            decoder.fit([[0.0] * 19 + [float("nan")]])
        with self.assertRaises(ValueError):
            decoder.fit(train_data(), rank=-1)

    def test_decode_before_fit_is_refused(self):
        decoder = sd.SynergyDecoder()
        with self.assertRaises(RuntimeError):
            decoder.decode([0.0])
        with self.assertRaises(RuntimeError):
            decoder.reconstruction_error([[0.5] * sd.CONTROL_COUNT])

    def test_encoding_round_trips_through_the_basis(self):
        decoder = fitted()
        basis = decoder.basis
        for row in train_data()[:20]:
            latent = basis.encode(row)
            self.assertLessEqual(len(latent), basis.rank)
            rebuilt = basis.decode(latent)
            self.assertLess(max(abs(a - b) for a, b in zip(row, rebuilt)), 1e-9)


# ------------------------------------------------------- intent/assist separation ---

class SeparationTests(unittest.TestCase):
    def test_the_four_outputs_are_separate_fields(self):
        decoder = fitted()
        result = decoder.decode([1.0, 0.0, 0.0, 0.0], assistance=[0.5, 0.0, 0.0, 0.0])
        self.assertEqual(len(result.user_only), sd.CONTROL_COUNT)
        self.assertEqual(len(result.assistance_command), sd.CONTROL_COUNT)
        self.assertEqual(len(result.final_output), sd.CONTROL_COUNT)
        self.assertEqual(len(result.counterfactual_no_assistance), sd.CONTROL_COUNT)
        self.assertNotEqual(result.assistance_command, [0.0] * sd.CONTROL_COUNT)
        self.assertNotEqual(result.final_output, result.user_only)

    def test_provenance_tags_are_distinct_and_correct(self):
        decoder = fitted()
        result = decoder.decode([1.0, 0.0, 0.0, 0.0], assistance=[0.5, 0.0, 0.0, 0.0])
        self.assertEqual(result.user_only_provenance, sd.PROV_MODEL_PREDICTION)
        self.assertEqual(result.assistance_provenance, sd.PROV_ASSISTANCE_COMMAND)
        self.assertNotEqual(result.user_only_provenance,
                            result.assistance_provenance)

    def test_dict_export_keeps_the_fields_separate(self):
        decoder = fitted()
        payload = decoder.decode([1.0, 0.0, 0.0, 0.0],
                                 assistance=[0.5, 0.0, 0.0, 0.0]).as_dict()
        for key in ("user_only", "assistance_command", "final_output",
                    "counterfactual_no_assistance", "user_only_provenance",
                    "assistance_provenance"):
            self.assertIn(key, payload)

    def test_intent_is_echoed(self):
        decoder = fitted()
        intent = [0.25, -0.5, 0.75, 0.125]
        self.assertEqual(decoder.decode(intent).intent, intent)


class ZeroAssistanceTests(unittest.TestCase):
    """The acceptance property that matters most: exactness at zero."""

    def test_none_and_zero_assistance_both_give_bit_identical_final(self):
        decoder = fitted()
        intent = [1.0, -0.5, 0.25, 0.0]
        for assistance in (None, [0.0] * 4):
            result = decoder.decode(intent, assistance=assistance)
            self.assertEqual(result.assistance_command, [0.0] * sd.CONTROL_COUNT)
            self.assertEqual(result.final_output, result.user_only,
                             "final_output must be BIT-identical to user_only")
            self.assertIsNot(result.final_output, result.user_only,
                             "the fields must be separate objects, not aliases")

    def test_zero_assistance_holds_for_many_intents_and_seeds(self):
        for seed in BASIS_SEEDS:
            decoder = fitted(rank=4, basis_seed=seed)
            rng = random.Random(seed)
            for _ in range(25):
                intent = [rng.gauss(0.0, 1.5) for _ in range(4)]
                result = decoder.decode(intent, assistance=[0.0] * 4)
                self.assertEqual(result.final_output, result.user_only)

    def test_zero_authority_gives_the_counterfactual(self):
        decoder = fitted()
        result = decoder.decode([1.0, 0.0, 0.0, 0.0],
                                assistance=[1.0, 1.0, 1.0, 1.0], authority=0.0)
        self.assertEqual(result.final_output, result.counterfactual_no_assistance)
        self.assertEqual(result.final_output, result.user_only)

    def test_counterfactual_is_computed_not_copied(self):
        # With in-bounds inputs the counterfactual equals user_only, but it must
        # come from the arbitration path: changing the authority to 0 must give
        # the same answer as the counterfactual field.
        decoder = fitted()
        result = decoder.decode([0.5, 0.5, 0.0, 0.0], assistance=[0.5] * 4)
        explicit = decoder.arbitrate(result.user_only, result.assistance_command, 0.0)
        self.assertEqual(result.counterfactual_no_assistance, explicit)

    def test_assist_effect_is_zero_when_assistance_is_zero(self):
        decoder = fitted()
        result = decoder.decode([1.0, 0.0, 0.0, 0.0], assistance=[0.0] * 4)
        self.assertEqual(result.assist_effect(), [0.0] * sd.CONTROL_COUNT)

    def test_assist_effect_is_nonzero_when_assistance_bites(self):
        # Guard against a decoder that silently drops the assistance term.
        decoder = fitted()
        result = decoder.decode([0.0, 0.0, 0.0, 0.0], assistance=[2.0, 0.0, 0.0, 0.0])
        self.assertGreater(max(abs(v) for v in result.assist_effect()), 1e-6)


class ArbitrationTests(unittest.TestCase):
    def test_authority_scales_the_command_linearly_before_projection(self):
        # Bounds are opened wide so nothing is clamped and the raw linear
        # scaling is observable. The sweep stays inside the frozen authority
        # range [0, 1]; out-of-range values are covered by
        # AuthorityRangeTests, which require them to be refused.
        decoder = sd.SynergyDecoder(bounds=[(-10.0, 10.0)] * sd.CONTROL_COUNT)
        user = [0.0] * sd.CONTROL_COUNT
        command = [1.0] * sd.CONTROL_COUNT
        for authority in (0.0, 0.25, 0.5, 0.75, 1.0):
            final = decoder.arbitrate(user, command, authority)
            for value in final:
                self.assertAlmostEqual(value, authority, places=12)

    def test_clamping_keeps_the_result_in_bounds(self):
        decoder = fitted()
        final = decoder.arbitrate([0.5] * sd.CONTROL_COUNT,
                                  [100.0] * sd.CONTROL_COUNT, 1.0)
        self.assertEqual(final, [1.0] * sd.CONTROL_COUNT)
        final = decoder.arbitrate([0.5] * sd.CONTROL_COUNT,
                                  [-100.0] * sd.CONTROL_COUNT, 1.0)
        self.assertEqual(final, [0.0] * sd.CONTROL_COUNT)

    def test_arbitrate_validates_its_inputs(self):
        decoder = fitted()
        with self.assertRaises(ValueError):
            decoder.arbitrate([float("nan")] * sd.CONTROL_COUNT,
                              [0.0] * sd.CONTROL_COUNT)
        with self.assertRaises(ValueError):
            decoder.arbitrate([0.0] * 19, [0.0] * sd.CONTROL_COUNT)
        with self.assertRaises(ValueError):
            decoder.arbitrate([0.0] * sd.CONTROL_COUNT,
                              [0.0] * sd.CONTROL_COUNT, float("inf"))

    def test_assistance_command_uses_the_same_basis(self):
        decoder = fitted()
        basis = decoder.basis
        command = decoder.assistance_command([1.0, 0.0, 0.0, 0.0])
        expected = [basis.latent_scale[0] * c for c in basis.components[0]]
        self.assertLess(max(abs(a - b) for a, b in zip(command, expected)), 1e-12)

    def test_assistance_command_is_zero_for_none(self):
        decoder = fitted()
        self.assertEqual(decoder.assistance_command(None), [0.0] * sd.CONTROL_COUNT)

    def test_assistance_command_is_unclamped_by_design(self):
        # It is a command delta, not an output: it may exceed the bounds, and
        # the arbitration is what brings the final value back inside them.
        decoder = fitted()
        huge = decoder.assistance_command([50.0, 50.0, 50.0, 50.0])
        self.assertTrue(any(v < 0.0 or v > 1.0 for v in huge),
                        "the fixture did not produce an out-of-bounds command")
        result = decoder.decode([0.0, 0.0, 0.0, 0.0], assistance=[50.0] * 4)
        self.assertEqual(result.bound_violations, [])


# -------------------------------------------------------------------- bounds ---

class BoundTests(unittest.TestCase):
    def test_no_bound_violations_across_a_wide_sweep(self):
        for seed in BASIS_SEEDS:
            decoder = fitted(rank=4, basis_seed=seed)
            rng = random.Random(seed)
            for _ in range(40):
                intent = [rng.gauss(0.0, 3.0) for _ in range(4)]
                assistance = [rng.gauss(0.0, 3.0) for _ in range(4)]
                authority = rng.choice((0.0, 0.25, 0.5, 0.75, 1.0))
                result = decoder.decode(intent, assistance=assistance,
                                        authority=authority)
                for name in ("user_only", "final_output",
                             "counterfactual_no_assistance"):
                    values = getattr(result, name)
                    for value in values:
                        self.assertGreaterEqual(value, 0.0, name)
                        self.assertLessEqual(value, 1.0, name)
                self.assertEqual(result.bound_violations, [])

    def test_deeply_out_of_range_intent_is_clamped_not_rejected(self):
        decoder = fitted()
        result = decoder.decode([1e6, -1e6, 1e6, -1e6])
        for value in result.final_output:
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)
        self.assertEqual(result.bound_violations, [])

    def test_custom_bounds_are_respected(self):
        bounds = [(-2.0, 2.0)] * sd.CONTROL_COUNT
        decoder = sd.SynergyDecoder(bounds=bounds)
        decoder.fit(train_data(), rank=4)
        result = decoder.decode([1e6, 1e6, 1e6, 1e6])
        for value in result.final_output:
            self.assertGreaterEqual(value, -2.0)
            self.assertLessEqual(value, 2.0)

    def test_bound_violations_reports_bad_channels(self):
        problems = sd.bound_violations([0.5] * sd.CONTROL_COUNT)
        self.assertEqual(problems, [])
        bad = [0.5] * sd.CONTROL_COUNT
        bad[3] = 1.5
        bad[7] = -0.25
        problems = sd.bound_violations(bad)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any(p.startswith("3:") for p in problems))
        self.assertTrue(any(p.startswith("7:") for p in problems))

    def test_bounds_are_validated(self):
        with self.assertRaises(ValueError):
            sd.SynergyDecoder(bounds=[(0.0, 1.0)] * 19)
        with self.assertRaises(ValueError):
            sd.SynergyDecoder(bounds=[(1.0, 0.0)] + [(0.0, 1.0)] * 19)
        with self.assertRaises(ValueError):
            sd.SynergyDecoder(bounds=[(0.0, float("nan"))] + [(0.0, 1.0)] * 19)
        with self.assertRaises(ValueError):
            sd.SynergyDecoder(authority=float("nan"))

    def test_projection_is_idempotent(self):
        decoder = fitted()
        once = decoder.project([1.5, -0.5] + [0.5] * 18)
        twice = decoder.project(once)
        self.assertEqual(once, twice)


# ------------------------------------------------------------------- holdout ---

class HoldoutTests(unittest.TestCase):
    @staticmethod
    def _in_bounds_rank4(seed=20261130, samples=200, rank=4, latent_scale=0.03):
        """Exactly rank-``rank`` data that also stays inside [0, 1].

        The default synthetic scale leaves the bounds, and clamping raises the
        data's rank, so a test that needs both properties at once uses a
        smaller scale.
        """
        return sd.rank4_dataset(sample_count=samples, rank=rank, basis_seed=seed,
                                sample_seed=seed + 1, latent_scale=latent_scale)

    def test_in_bounds_fixture_really_stays_in_bounds(self):
        rows = self._in_bounds_rank4()
        for row in rows:
            for value in row:
                self.assertGreaterEqual(value, 0.0)
                self.assertLessEqual(value, 1.0)

    def test_holdout_nrmse_is_within_the_acceptance_bar(self):
        worst = 0.0
        for seed in BASIS_SEEDS:
            decoder = fitted(rank=4, basis_seed=seed)
            for sigma in SIGMAS:
                _clean, noisy = sd.noisy_holdout(
                    sample_count=120, rank=4, basis_seed=seed,
                    sample_seed=seed + 900001, noise_sigma=sigma)
                error = decoder.reconstruction_error(noisy)
                self.assertLessEqual(
                    error, 0.1,
                    "seed {} sigma {}: holdout NRMSE {:.4f}".format(seed, sigma, error))
                worst = max(worst, error)
        self.assertLess(worst, 0.05, "the margin under the 0.1 bar collapsed")

    def test_holdout_error_responds_to_the_noise_level(self):
        # A holdout that ignored its noise argument would pass the bar
        # vacuously. The error must grow with sigma.
        decoder = fitted(rank=4, basis_seed=20261130)
        errors = []
        for sigma in SIGMAS:
            _clean, noisy = sd.noisy_holdout(sample_count=120, rank=4,
                                             basis_seed=20261130,
                                             sample_seed=999001, noise_sigma=sigma)
            errors.append(decoder.reconstruction_error(noisy))
        self.assertLess(errors[0], errors[1])
        self.assertLess(errors[1], errors[2])
        self.assertGreater(errors[2] - errors[0], 0.004)

    def test_holdout_shares_the_training_subspace(self):
        # If the holdout were drawn from a different basis the error would be
        # dominated by subspace mismatch; assert the clean holdout is nearly
        # free of error, which is only true when the subspaces agree.
        decoder = fitted(rank=4, basis_seed=20261130)
        clean, _noisy = sd.noisy_holdout(sample_count=120, rank=4,
                                         basis_seed=20261130,
                                         sample_seed=999001, noise_sigma=0.02)
        self.assertLess(decoder.reconstruction_error(clean), 1e-9)

    def test_offsubspace_error_is_larger_and_is_reported(self):
        decoder = fitted(rank=4, basis_seed=20261130)
        _clean, noisy = sd.noisy_holdout(sample_count=120, rank=4,
                                         basis_seed=20261130,
                                         sample_seed=999001, noise_sigma=0.02)
        off = sd.offsubspace_dataset(sample_count=120, rank=4,
                                     basis_seed=20261130, sample_seed=999002,
                                     extra_scale=0.25)
        self.assertGreater(decoder.reconstruction_error(off),
                           decoder.reconstruction_error(noisy),
                           "the off-subspace case must be the harder one")

    def test_nrmse_metric_edge_cases(self):
        self.assertEqual(sd.reconstruction_nrmse([], []), 0.0)
        self.assertEqual(sd.reconstruction_nrmse([[0.0, 1.0]], [[0.0, 1.0]]), 0.0)
        # A constant target with a perfect reconstruction scores 0 ...
        self.assertEqual(sd.reconstruction_nrmse([[0.5, 0.5]], [[0.5, 0.5]]), 0.0)
        # ... and with an imperfect one scores infinite rather than looking good.
        self.assertEqual(sd.reconstruction_nrmse([[0.5, 0.5]], [[0.5, 0.6]]),
                         float("inf"))
        with self.assertRaises(ValueError):
            sd.reconstruction_nrmse([[0.0]], [[0.0], [0.0]])
        with self.assertRaises(ValueError):
            sd.reconstruction_nrmse([[0.0, 0.0]], [[0.0]])

    def test_max_abs_error(self):
        self.assertAlmostEqual(
            sd.max_abs_error([[0.0, 0.0]], [[0.1, -0.2]]), 0.2)

    def test_evaluate_reports_the_documented_keys(self):
        decoder = fitted()
        # evaluate() measures the full decode-then-project pipeline, so feed it
        # samples that are already inside the bounds AND still exactly rank 4;
        # clamping is non-linear and would otherwise raise the data's rank.
        in_bounds = self._in_bounds_rank4()
        decoder.fit(in_bounds, rank=4)
        report = decoder.evaluate(in_bounds[:50])
        for key in ("nrmse", "max_abs_error", "sample_count", "rank"):
            self.assertIn(key, report)
        self.assertLess(report["nrmse"], 1e-9)
        self.assertEqual(report["rank"], 4.0)
        # With nothing to clamp, the projected pipeline and the pure basis
        # round-trip must agree.
        self.assertAlmostEqual(report["nrmse"],
                               decoder.reconstruction_error(in_bounds[:50]), places=12)

    def test_evaluate_differs_from_the_basis_round_trip_when_clamping_bites(self):
        decoder = fitted()
        raw = train_data()
        self.assertTrue(any(c < 0.0 or c > 1.0 for row in raw for c in row),
                        "the fixture never left the bounds, so this proves nothing")
        self.assertNotAlmostEqual(decoder.evaluate(raw)["nrmse"],
                                  decoder.reconstruction_error(raw), places=9,
                                  msg="evaluate() must include the bounds projection")


# -------------------------------------------------- H05 20-control integration ---

class H05IntegrationTests(unittest.TestCase):
    def test_control_order_matches_the_h05_oracle(self):
        self.assertEqual(len(sd.CONTROL_NAMES), 20)
        expected = tuple("{}.{}".format(joint, axis)
                         for _i, joint, axis in rk.UNITY_CONTROL_TO_JOINT_AXIS)
        self.assertEqual(sd.CONTROL_NAMES, expected)
        self.assertEqual(sd.control_label(0), sd.CONTROL_NAMES[0])
        with self.assertRaises(IndexError):
            sd.control_label(20)

    def _sample_family(self):
        """A genuine 2-D affine family built from the three H05 sample poses.

        Blending OPEN->FIST alone is a LINE, which spans rank 1 after
        centering; the bilinear blend with PINCH spans rank 2, so a rank-2
        basis must reconstruct it.
        """
        open_pose = list(rk.UNITY_SAMPLE_OPEN)
        fist = list(rk.UNITY_SAMPLE_FIST)
        pinch = list(rk.UNITY_SAMPLE_PINCH)
        samples = []
        for a in range(11):
            for b in range(11):
                ta = a / 10.0
                tb = b / 10.0
                row = [(1.0 - ta) * o + ta * f for o, f in zip(open_pose, fist)]
                row = [(1.0 - tb) * r + tb * p for r, p in zip(row, pinch)]
                samples.append(row)
        return samples

    def test_basis_fits_a_family_built_from_the_h05_sample_poses(self):
        samples = self._sample_family()
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(samples, rank=3)
        self.assertLessEqual(basis.rank, 3)
        self.assertGreaterEqual(basis.rank, 2)
        self.assertLess(decoder.reconstruction_error(samples), 1e-6)

    def test_decoded_controls_are_accepted_by_the_h05_adapter(self):
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(self._sample_family(), rank=2)
        self.assertEqual(basis.rank, 2)
        result = decoder.decode([0.5, -0.5])
        # The controls must be usable by the existing 20-control adapter.
        rotations = rk.unity_controls_to_rotations(result.final_output)
        self.assertGreater(len(rotations), 0)
        for quaternion in rotations.values():
            norm = math.sqrt(sum(c * c for c in quaternion))
            self.assertAlmostEqual(norm, 1.0, places=9)

    def test_assisted_output_is_still_valid_for_the_adapter(self):
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(self._sample_family(), rank=2)
        self.assertEqual(basis.rank, 2)
        result = decoder.decode([0.0, 0.0], assistance=[3.0, 3.0], authority=1.0)
        self.assertEqual(result.bound_violations, [])
        rk.unity_controls_to_rotations(result.final_output)


# ----------------------------------------------------------- claim discipline ---

class ClaimDisciplineTests(unittest.TestCase):
    """The acceptance criterion forbids any real-data superiority claim."""

    SUPERIORITY = ("improve", "superior", "outperform", "benefit", "efficacy",
                   "therapeutic", "clinical", "patient", "faster", "better")

    def test_no_superiority_claim_in_any_public_name(self):
        for name in sd.__all__:
            lowered = name.lower()
            for word in self.SUPERIORITY:
                self.assertNotIn(word, lowered,
                                 "public name {!r} implies a claim".format(name))

    def test_no_superiority_field_on_the_results(self):
        for cls in (sd.DecodeResult, sd.SynergyBasis):
            for field in dataclasses.fields(cls):
                lowered = field.name.lower()
                for word in self.SUPERIORITY:
                    self.assertNotIn(word, lowered,
                                     "{} field {!r} implies a claim".format(
                                         cls.__name__, field.name))

    def test_no_superiority_parameter_on_the_constructor(self):
        import inspect
        for name in inspect.signature(sd.SynergyDecoder.__init__).parameters:
            lowered = name.lower()
            for word in self.SUPERIORITY:
                self.assertNotIn(word, lowered)

    def test_module_states_that_it_is_synthetic(self):
        text = sd.__doc__.lower()
        self.assertIn("synthetic", text)
        self.assertIn("no claim", text)

    def test_provenance_marks_outputs_as_model_prediction(self):
        # Nothing here may be labelled as a measurement.
        decoder = fitted()
        result = decoder.decode([1.0, 0.0, 0.0, 0.0])
        self.assertEqual(result.user_only_provenance, "MODEL_PREDICTION")
        self.assertNotIn("MEASURED", (result.user_only_provenance,
                                      result.assistance_provenance))


# ------------------------------------------------- REWORK regressions (v4 review) ---
#
# Four contract defects were found by independent diff review despite the 166
# tests above passing. Each test below fails on the pre-rework implementation
# and pins the corrected behaviour.


class AuthorityRangeTests(unittest.TestCase):
    """Authority is a SHARE of control, so its range is frozen at [0, 1]."""

    def test_the_frozen_range_is_declared(self):
        self.assertEqual(sd.AUTHORITY_MIN, 0.0)
        self.assertEqual(sd.AUTHORITY_MAX, 1.0)

    def test_arbitrate_rejects_authority_above_one(self):
        decoder = sd.SynergyDecoder()
        with self.assertRaises(ValueError):
            decoder.arbitrate([0.0] * sd.CONTROL_COUNT,
                              [1.0] * sd.CONTROL_COUNT, 1.5)

    def test_arbitrate_rejects_negative_authority(self):
        # Negative authority makes assistance oppose the user, which is not a
        # share of control.
        decoder = sd.SynergyDecoder()
        with self.assertRaises(ValueError):
            decoder.arbitrate([0.0] * sd.CONTROL_COUNT,
                              [1.0] * sd.CONTROL_COUNT, -0.5)

    def test_decode_rejects_out_of_range_authority(self):
        decoder = fitted()
        for bad in (-0.1, 1.1, 5.0):
            with self.assertRaises(ValueError):
                decoder.decode([0.0] * 4, assistance=[1.0] * 4, authority=bad)

    def test_the_constructor_rejects_out_of_range_authority(self):
        for bad in (-0.1, 1.1, 5.0):
            with self.assertRaises(ValueError):
                sd.SynergyDecoder(authority=bad)

    def test_non_finite_authority_is_still_rejected(self):
        decoder = sd.SynergyDecoder()
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                decoder.arbitrate([0.0] * sd.CONTROL_COUNT,
                                  [1.0] * sd.CONTROL_COUNT, bad)

    def test_the_boundary_values_are_accepted(self):
        decoder = sd.SynergyDecoder(bounds=[(-10.0, 10.0)] * sd.CONTROL_COUNT)
        for good in (0.0, 1.0):
            final = decoder.arbitrate([0.0] * sd.CONTROL_COUNT,
                                      [1.0] * sd.CONTROL_COUNT, good)
            for value in final:
                self.assertAlmostEqual(value, good, places=12)


class AssistanceLengthTests(unittest.TestCase):
    """An over-long assistance latent must be refused, not truncated."""

    def test_a_latent_longer_than_rank_is_rejected(self):
        decoder = fitted(rank=4)
        with self.assertRaises(ValueError):
            decoder.assistance_command([1.0, 0.0, 0.0, 0.0, 7.0, 7.0])

    def test_decode_rejects_an_over_long_assistance_latent(self):
        decoder = fitted(rank=4)
        with self.assertRaises(ValueError):
            decoder.decode([0.0] * 4, assistance=[1.0] * 6)

    def test_a_short_latent_is_still_zero_padded(self):
        # The documented direction of leniency is unchanged.
        decoder = fitted(rank=4)
        self.assertEqual(len(decoder.assistance_command([1.0])),
                         sd.CONTROL_COUNT)
        self.assertEqual(len(decoder.assistance_command([])), sd.CONTROL_COUNT)

    def test_a_latent_exactly_at_rank_is_accepted(self):
        decoder = fitted(rank=4)
        command = decoder.assistance_command([1.0, 0.0, 0.0, 0.0])
        self.assertTrue(any(abs(v) > 0.0 for v in command))

    def test_the_extra_entries_are_not_silently_ignored(self):
        # The truncated call used to return the same command as the 4-entry
        # one, quietly dropping the tail.
        decoder = fitted(rank=4)
        with self.assertRaises(ValueError):
            decoder.assistance_command([0.0, 0.0, 0.0, 0.0, 99.0])

    def test_decode_and_assistance_command_agree_on_the_limit(self):
        decoder = fitted(rank=4)
        over = [1.0] * 5
        with self.assertRaises(ValueError):
            decoder.assistance_command(over)
        with self.assertRaises(ValueError):
            decoder.decode([0.0] * 4, assistance=over)


class BoundVectorLengthTests(unittest.TestCase):
    """A partial bounds check that reports clean is worse than none."""

    def test_a_short_control_vector_is_rejected(self):
        with self.assertRaises(ValueError):
            sd.bound_violations([5.0])

    def test_an_over_long_control_vector_is_rejected(self):
        with self.assertRaises(ValueError):
            sd.bound_violations([0.5] * (sd.CONTROL_COUNT + 1))

    def test_the_decoder_method_rejects_a_short_vector(self):
        decoder = fitted()
        with self.assertRaises(ValueError):
            decoder.bound_violations([5.0])

    def test_a_short_bounds_list_is_rejected(self):
        with self.assertRaises(ValueError):
            sd.bound_violations([0.5] * sd.CONTROL_COUNT, bounds=[(0.0, 1.0)])

    def test_a_wrong_length_vector_can_no_longer_report_clean(self):
        # One out-of-range value used to report NO violations because zip
        # stopped immediately.
        with self.assertRaises(ValueError):
            sd.bound_violations([5.0])

    def test_a_correct_length_vector_is_still_checked(self):
        self.assertEqual(sd.bound_violations([0.5] * sd.CONTROL_COUNT), [])
        problems = sd.bound_violations([5.0] + [0.5] * (sd.CONTROL_COUNT - 1))
        self.assertEqual(len(problems), 1)
        self.assertIn("0:", problems[0])


class RequestedRankMetadataTests(unittest.TestCase):
    """``requested_rank`` must record what was asked for, not a default."""

    def test_no_rank_requested_is_recorded_as_none(self):
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(sd.rank4_dataset(sample_count=120, rank=4))
        self.assertIsNone(basis.requested_rank,
                          "fit(rank=None) claimed a rank was requested")

    def test_an_explicit_rank_is_recorded(self):
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(sd.rank4_dataset(sample_count=120, rank=4), rank=2)
        self.assertEqual(basis.requested_rank, 2)

    def test_requested_rank_does_not_contradict_the_data_rank(self):
        # Data of rank 8 with no rank requested used to report
        # requested_rank=4 while carrying 8 components.
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(sd.rank4_dataset(sample_count=200, rank=8))
        self.assertEqual(basis.rank, 8)
        self.assertEqual(basis.data_rank, 8)
        self.assertIsNone(basis.requested_rank)

    def test_a_rank_above_the_control_count_is_rejected(self):
        decoder = sd.SynergyDecoder()
        with self.assertRaises(ValueError):
            decoder.fit(sd.rank4_dataset(sample_count=120, rank=4),
                        rank=sd.CONTROL_COUNT + 1)

    def test_a_negative_rank_is_still_rejected(self):
        decoder = sd.SynergyDecoder()
        with self.assertRaises(ValueError):
            decoder.fit(sd.rank4_dataset(sample_count=120, rank=4), rank=-1)

    def test_rank_deficiency_is_still_reported_not_crashed(self):
        # Requesting more than the data carries remains a supported case; it is
        # recorded honestly rather than padded with invented components.
        decoder = sd.SynergyDecoder()
        basis = decoder.fit(sd.rank4_dataset(sample_count=120, rank=2), rank=4)
        self.assertEqual(basis.rank, 2)
        self.assertEqual(basis.requested_rank, 4)
        self.assertLess(basis.rank, basis.requested_rank)


if __name__ == "__main__":
    unittest.main(verbosity=2)
