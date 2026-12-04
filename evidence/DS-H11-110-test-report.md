# DS-H11-110 Targeted Verification

## Execution identity and source

- User-assigned collaboration role: Luna Max.
- Local execution surface: Codex desktop. Provider/model ID, reasoning mode,
  native session ID and exact test start/end times were not exposed by the
  process receipts, so no routed Luna execution is claimed.
- Worktree: `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261204/luna-h11-110-r19-handover`
- Branch: `agent/luna-h11-110-r19-handover`
- Registered clean baseline: `65900b8ad14f18f760e16c9e8e5eb0420afa4336`
- Unity input: immutable blobs at
  `885f5a78d4a706ed5f7273a0da03e4af5cdc6223`.
- Blackboard state was not changed. The formal scheduler remains `SAFE_STOP`.

## Commands and results

| Command | Exit | Result |
| --- | ---: | --- |
| `python -B -m unittest research.virtual_hand.test_r19_handover_trace_oracle` | 0 | 12 tests passed |
| `python -B research/virtual_hand/r19_handover_trace_oracle.py --unity-repo C:/Users/Ait/Desktop/Neuralife/Unity/Game04-VirtualHand --revision 885f5a78d4a706ed5f7273a0da03e4af5cdc6223 --out research/virtual_hand/results/DS-H11-110.json` | 0 | 5 scenarios; 5/5 owner sequences; 8/8 mutations detected |
| Source whitespace scan of the adapter, tests and task note | 0 | No trailing whitespace |

The test suite includes a byte-for-byte canonical result comparison across
repeated builds. The exporter reads only Git blobs and performs no network
access. Unity PlayMode/EditMode was not needed because this task is a read-only
trace adapter over the pinned Stage 1 source.

## Result evidence

- Export: `research/virtual_hand/results/DS-H11-110.json`
- SHA-256: `d172d6d58aca13ff8406ec90fcc5dae9cf7f753dbecceb7a9067e7eb1477e57`
- R19 Results.md and all 10 selected contact/executor stream blobs matched the
  same commit's SHA256SUMS manifest.
- 44 transition-to-trigger joins passed. Null terminal epochs and source
  timestamps remain explicitly null; all oracle events use `decision_time`.
- Production transition evidence gives two completed transfers, each paired
  with an accepted executor `Transfer` command naming both owners. There are
  zero same-object owner overlaps.
- Tracking-loss and stale-epoch cases reacquire only in a later source epoch.
- The accepted contact-only BimanualOracle does not model explicit R19
  `Transfer` records; it matches production ownership in 3/5 scenarios and
  refuses the receiver's Down during the two handovers. This difference is
  exported, not hidden by changing the accepted oracle.
- All records remain `REPLAY` / `UNITY_SIMULATION` / `InferredContact`; no
  device, human, force or torque measurement is claimed.

## Remaining review gate

Independent Codex review, verification of the actual Luna execution route and
the formal Blackboard transition remain outstanding. This report does not
claim `REVIEW_PENDING` or `ACCEPTED`.
