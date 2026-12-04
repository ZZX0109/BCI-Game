# DS-H04-020 — Codex rework evidence

- Blackboard Owner: `deepseek` (unchanged); work authored by Codex under the current user authorization.
- Blackboard disposition requested: `REVIEW_PENDING`; no ACCEPTED transition made.
- Worktree: `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h04-reconstruction`
- Branch: `agent/deepseek-h04-020`
- Rework base: `f357f14`; commit: `2e2e6594c301e7a0c6729be0639ed45142bd9ffa`
- Worktree state after commit: clean.

## Changes

- Corrected root-relative MPJPE, PA-MPJPE and temporal displacement from coordinate RMSE to mean per-joint Euclidean distance. Recalibrated the synthetic gold bounds and removed the incorrect invariant that PA-MPJPE must never exceed root-relative MPJPE: Kabsch minimizes squared residual, while the reported metric averages Euclidean distances.
- Applied each input's own metres/mm factor before comparison. The scale-mismatch fixture now uses metre-valued prediction joints against millimetre truth and verifies zero error plus 2 mm temporal displacement.
- Added typed rejection for missing prediction joints (including wrist), unknown truth joints, non-monotone prediction time, timestamp mismatch, contradictory units, unsupported scale/unit, malformed documents and empty sequences.
- Corrected the FreiHAND asset identifier, bone description (5 root links + 15 finger links = 20), asset/license notes and source metadata. Kept external data/weights uninstalled and blocked without an accepted local license record.
- Preserved the historical DeepSeek implementation route as provenance. This revision reports `codex/current-session` and does not claim DeepSeek authorship or invocation.

## Verification

Command:

```text
python -B -X dev -W error::ResourceWarning -m unittest research.virtual_hand.test_reconstruction_benchmark -v
```

Result: `Ran 49 tests ... OK`, process exit code 0.

Command:

```text
python -B research/virtual_hand/reconstruction_benchmark.py --cases --out research/virtual_hand/results/DS-H04-020.json --quiet
```

Run twice: 24/24 cases matched; output bytes were deterministic. JSON SHA-256:

```text
6fb2be8af050651b97278bfc0fe072f9b2e12d3caa234cdd94813633621486e6
```

`git diff --check` passed; post-commit worktree is clean. Six public primary/project sources were checked online for citation metadata or explicitly stated terms. No weights, datasets or MANO files were downloaded; `citations_locally_verified` remains 0. No GitHub push or merge was performed, as forbidden by the task spec.

## Remaining independent review

This rework fixes the defects in the first review and is submitted for independent review. It does not claim real-data reconstruction performance. HaMeR checkpoint-specific license terms remain unverified and its checkpoint remains blocked by default.
