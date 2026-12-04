# DS-H18-101 test and delivery receipt

- Task: `DS-H18-101` (owner remains `deepseek`)
- Author: Codex
- Submitted state: `REVIEW_PENDING` via Blackboard operation `codex-dsh18101-review-pending-20261204` (Blackboard version 2197). Not marked accepted.
- Worktree: `C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261130\ds-h18-101`
- Branch: `agent/deepseek-h18-101-r19`
- Commit: `865f1c3977a4eaae61df4b60ce382627671722bd`
- Starting clean HEAD observed before edits: `b787247795fbb85821fc21f48fd5ba54242bf510`.

## Baseline note

The R19 source-freeze note names baseline `99382ba291ea534a6133d247e9d9f9251cf4072b`. The actual task worktree was clean at `b787247795fbb85821fc21f48fd5ba54242bf510`, whose parent history contains the named baseline. Work continued from the newer clean tip so the previous H18 blocked-state record was preserved; independent review should verify this baseline difference against the intended freeze.

## Verification

- Command: `python -B -X dev -W error::ResourceWarning -m unittest research.virtual_hand.test_ds_h18_101`
- Result: exit 0; 64 tests passed.
- Command: `python -B research/virtual_hand/ds_h18_101.py --document research/virtual_hand/data/DS-H18-101-manifest.json --out research/virtual_hand/results/DS-H18-101.json --backfill-out research/virtual_hand/data/DS-H18-101-database-backfill.csv --quiet`
- Result: exit 0. Repeated into a temporary directory and compared byte-for-byte with committed outputs; both outputs were identical.
- `git diff --check`: exit 0. Worktree is clean after commit.

## Output evidence

- Result JSON SHA-256: `0e10d714ae1d8b7d11f1cbe8efb0cac2e849b7f159eab65f4a7c822ed707348f`
- Result content digest: `8416fcd20e2cdbfe4540ffd36306022ffabcd7d75b1072538f68c4d31caf35d1`
- Backfill CSV SHA-256: `7e64921d886362624c09d80d9df0bb4fd69e42bba3890ee85eb5ce1b4be329cd`
- Manifest SHA-256: `2cf53ef7617209f1d3e94c897898408942325a0de7bb293769b52575fb2d79b7`
- Counts: 30 cards / denominator 30; 30 full-text reads reported by frozen S09; 10 current-turn source spot-checks; 20 inherited full-text flags; 27 DOI records and 3 URL-backed arXiv records; 30 quartiles `OPEN`; 17 matched legacy source rows; proposed database actions: 16 `UPDATE`, 1 `CORRECT_VERSION`, 13 `INSERT`.

## Scope and limitations

The R3 S09 report is the source for the 30 reported full-text reads; 20 were not independently reread during this revision. The original R3 database CSV remains unchanged. Public NCBI bibliographic metadata and arXiv primary pages were checked; no full-text files, datasets, model weights, human data, or clinical material were downloaded. Journal quartiles and uncaptured reuse permissions remain `OPEN`. The task-local manifest carries the 17 source rows used by the mapping and a checksum; the generated CSV is a proposed backfill, not an update to the source database.

## Codex review follow-up (2026-12-04)

- Follow-up local commit: `b17dbb5291516ec816bd183674a42dda746b4b30` on `agent/deepseek-h18-101-r19`; worktree clean after commit.
- Corrected R3FT-001 sample wording to distinguish imagined objects from executed hand movement. The source states that five right-handed participants shaped the hand for 57 imagined objects, physically moved the arm/hand as if grasping and using each, signaled a static posture, and completed five trials/object: https://pmc.ncbi.nlm.nih.gov/articles/PMC6793309/.
- Re-ran the targeted suite: 64/64 passed. Deterministic CLI regeneration exited 0; `git diff --check` exited 0. A read-only crosswalk check found 17 unique mapped legacy IDs across the 30-card manifest; no task state or owner was changed.
- Updated manifest SHA-256: `A3DE1D7A089CCC6FC91D5582709C94D83418B6ED94FDBEBC95EA1E3621A2201D`. Updated backfill CSV SHA-256: `9082A0D559C09B6145FD5237A7996C9BFFD878FDCEFC0AD176787AEC4BC3452D`. Updated result JSON SHA-256: `3B86E8672779ADC7268C7A63976DACAD64E645BD26AFA85726CCC4DFAC9FEDED`; result digest: `8864771b16c9e370c8eed986798ee37c6ba80b965b2ea62087fd8c4055fa7a7e`.
- H18-101 remains `REVIEW_PENDING`; all quartiles remain `OPEN`, and 20 inherited full-text flags remain unindependently reread in this follow-up.
