# DS-H06-110 targeted verification

## Execution

- Workspace: `C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261204/luna-h06-110-wrist`
- Branch: `agent/luna-h06-110-wrist`
- Baseline: `6d354f613474019f8261d013db2c897b8ddd0113` (registered clean task baseline)
- Runtime/provider: Codex desktop execution. Luna provider, model ID, reasoning mode, and Luna session ID were **not verified**; no Luna execution receipt is claimed.
- Unity production worktree: read-only comparison only; no Unity file was modified.

## Commands and results

| Command | Exit code | Result |
| --- | ---: | --- |
| `python -B -m unittest research.virtual_hand.test_wrist_forearm_reference` | 0 | 13 tests passed (`Ran 13 tests`, `OK`) |
| `python -B research/virtual_hand/wrist_forearm_reference.py --out research/virtual_hand/results/DS-H06-110.json` | 0 | Deterministic exporter returned `status: OK` |
| `git diff --check` | 0 | No whitespace errors in tracked diff |

## Generated data

- File: `research/virtual_hand/results/DS-H06-110.json`
- SHA-256: `7e1f7a42a9baeac32b85e2a4b205f6beffe3501595ef224e567485e1e5078b07`
- Measurement level: `SOFTWARE_REFERENCE_SYNTHETIC_FIXTURE`
- Samples: 26; invalid samples: 0
- Maximum synthetic component error: 0 rad
- Maximum reported residual: 0 rad

These are deterministic software fixtures, not human or device observations.

## Artifact hashes

- `research/virtual_hand/wrist_forearm_reference.py`: `9093f215a2da8a77efba46bf0ac9aa486b0cbc2e5d9192c881db07a927f522fc`
- `research/virtual_hand/test_wrist_forearm_reference.py`: `7ee07e4f2f6828ad282212fb58dfd1198aa18ac51ac657e894e0ab8f04c6845b`
- `research/virtual_hand/DS-H06-110.md`: `625a9e67bd8d46f858c4719f3ccea15e201effb05afe87f2aa78ff50fbe9a476`

## Scope and limitations

The tests cover both sides, XYZW boundary conversion, whole-quaternion `q/-q` equivalence, swing-twist decomposition, missing-forearm provenance, time mismatch refusal, malformed/non-finite inputs, singularity refusal, ROM refusal without clamping, axis validation, neutral reset, Unity frame field compatibility, and independence from `Controls20`. The optional forearm input remains separately timestamped and is refused outside the 5 ms tolerance. The wrist-only pronation path is explicitly a software estimate.

This verification does not compile Unity or claim production integration. The task cannot be truthfully marked as an executed Luna cycle until the routed provider/session receipt is supplied by the authorized scheduler; no Blackboard task state was changed.
