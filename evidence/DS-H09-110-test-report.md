# DS-H09-110 targeted verification

## Execution and source

- Worktree: `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261204/luna-h09-110-r19-trace`
- Branch: `agent/luna-h09-110-r19-trace`
- Baseline: `6e013a5c0a244ed4e4451e5bd037a34dcc9d357a` (clean at task registration)
- Unity source revision: `885f5a78d4a706ed5f7273a0da03e4af5cdc6223`
- Unity source access: immutable Git blobs only; Stage 2 working-tree content was not read.
- Execution route: Codex desktop session. Luna provider/model ID, reasoning mode, and session ID were not exposed for verification; no Luna route receipt is claimed.
- Formal Blackboard cycle: `SAFE_STOP`; task state and owner were not modified.

## Commands and results

| Command | Exit code | Result |
| --- | ---: | --- |
| `python -B -m unittest research.virtual_hand.test_r19_grasp_trace_adapter` | 0 | 8 tests passed |
| `python -B -m unittest research.virtual_hand.test_ds_h09_021 research.virtual_hand.test_reference_kinematics` | 0 | 140 accepted-oracle regression tests passed |
| `python -B research/virtual_hand/r19_grasp_trace_adapter.py --unity-repo C:/Users/Ait/Desktop/Neuralife/Unity/Game04-VirtualHand --revision 885f5a78d4a706ed5f7273a0da03e4af5cdc6223 --out research/virtual_hand/results/DS-H09-110.json` | 0 | 5 scenarios loaded; status `OK` |
| `git diff --check` | 0 | No whitespace errors in the tracked diff |

## Generated result

- File: `research/virtual_hand/results/DS-H09-110.json`
- SHA-256: `bda2bf32e903f90ab4358b8b5f3cf1c2daab592bf2e6998e6ec382f9d8e17057`
- Size: 300,474 bytes
- All 5 required scenario streams loaded and all 5 R19 owner coverage checks matched.
- 86 active geometry snapshots were evaluated. The insufficient-contact scenario produced zero active snapshots and explicit `NO_ACTIVE_CONTACTS` evidence.
- Normal removal caused `INSUFFICIENT_INPUT` in all 86 evaluated snapshots.
- Taxonomy mismatches are retained: FinePinch 0/14; CylinderTransport 1/15; LeftToRightHandover 0/25; IndependentObjects 32/32.
- The result has no force/torque measurement fields. Source labels remain `REPLAY`, `UNITY_SIMULATION`, and `InferredContact`.

The result JSON contains the SHA-256 of each of the 15 trace blobs and the
pinned `Results.md`; those hashes were verified against the same commit's
`evidence/R19/SHA256SUMS.txt` before evaluation.

## Incremental owner-witness review (2026-12-04)

The simultaneous-ownership witness grouped rows by `fixed_step_index` but did
not require that field. Missing values therefore shared the `None` key and
could falsely combine left and right ownership observations from different
times. The adapter now refuses owned rows with a missing, boolean, non-integer,
or negative fixed-step index when the pinned expectation requires simultaneous
ownership. The pinned R19 rows continue to produce their valid fixed-step
witness.

- Targeted command: `python -B -m unittest research.virtual_hand.test_r19_grasp_trace_adapter.R19GraspTraceAdapterTests.test_simultaneous_ownership_refuses_missing_fixed_step_identity research.virtual_hand.test_r19_grasp_trace_adapter.R19GraspTraceAdapterTests.test_five_pinned_r19_scenarios_keep_refusals_mismatches_and_source_provenance`
- Result: exit 0, 2 tests passed. The first is a synthetic malformed-input negative control; the second verifies the pinned replay still yields the expected same-step witness and scenario outputs.
- `git diff --check`: exit 0.
- This incremental check does not rerun the previously reported 8-test adapter suite or 140-test oracle regressions.

## Limitations

R19 does not export the physical center of mass, so the geometric span uses an
explicit object-transform-pivot reference. Taxonomy agreement compares the
existing proxy with R19's declared replay pattern through the documented
adapter mapping; it is not empirical classification accuracy. The Codex
independent review and formal task-state transition remain outstanding.
