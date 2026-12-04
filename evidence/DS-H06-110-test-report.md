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

## Forearm identity-alignment follow-up (2026-12-04)

The earlier implementation paired an optional forearm orientation to a wrist frame by timestamp only. Two samples from different hands, sources, source IDs, epochs, or revisions could therefore be combined if their timestamps happened to fall within the 5 ms tolerance. This was unsafe across source changes and epoch resets.

- The forearm reference now requires and compares `side`, `source`, `source_id`, `epoch`, `revision`, and `timestamp_s` against the wrist frame. Identity mismatches fail closed with typed `FOREARM_*_MISMATCH` errors; missing identity is refused. The output records the matched forearm identity and alignment error.
- The additive output fields are versioned as `neuralife.wrist-forearm-reference/1.1.0`. A distinct tracker/source still needs an explicit calibrated mapping to the same tracking-origin frame; this module does not silently fuse different authorities.
- Implementation commit: `99bea598635a9add26d9b3d95afb17d08ff469df`.
- Targeted command: `python -B -X dev -W error::ResourceWarning -m unittest research.virtual_hand.test_wrist_forearm_reference -v` — exit 0, 15 tests passed. New checks cover same-timestamp side/source/source-ID/epoch/revision mismatches and missing source identity.
- Deterministic export command: `python -B research/virtual_hand/wrist_forearm_reference.py --out research/virtual_hand/results/DS-H06-110.json` — exit 0, 26 samples, 24 forearm-reference rows, zero rows missing identity. Two consecutive runs produced the same SHA-256: `134AF69C40F78496A49CE78E469551D74BB136E05F1F8E1872C3F5BB681A0077`.
- Updated hashes: runtime `69D78A9488BBA36D22708C69B35BCEC89096DE3F967A21173D4C4A7592180089`; tests `54A89C221E8136F48072BCE809DD23F056F506F02BFAA6461928A93C8382685A`; task note `4FCF09A938936AA3EAA48A10E70765994BD98436D0E03E5A732A1F99928A09B7`.

This is an incremental software-reference correction, not a production Unity change or device measurement. The actual Luna provider/session remains unverified and Blackboard task state/Owner were not changed.

## Incremental numeric-type validation (2026-12-04)

The shared finite-number adapter now accepts only JSON/Python integer and float
values, excluding booleans and numeric strings. This makes malformed timestamps,
vectors, axes, limits and tolerances fail with `INVALID_NUMBER` instead of
being silently coerced. Valid Unity-style numeric fields continue to parse.

- Targeted malformed-input test: `python -B -m unittest research.virtual_hand.test_wrist_forearm_reference -k numeric_strings` — exit 0, 1 test passed (timestamp and vector string cases).
- Valid-field regression: `python -B -m unittest research.virtual_hand.test_wrist_forearm_reference -k unity_authorized_frame_fields` — exit 0, 1 test passed.
- Deterministic exporter: `python -B research/virtual_hand/wrist_forearm_reference.py --out research/virtual_hand/results/DS-H06-110.json` — exit 0; output SHA-256 unchanged at `134AF69C40F78496A49CE78E469551D74BB136E05F1F8E1872C3F5BB681A0077`.
- `git diff --check` — exit 0. The previous 15-test suite was not rerun.

This is a typed-input safety correction to the offline reference only; it does
not change Unity runtime code, provenance, or task status/Owner.
