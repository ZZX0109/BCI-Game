# DS-H02-110 Targeted Verification

Authoring route: Codex desktop session; actual Luna route/session was not
available or claimed. Worktree task ownership and Blackboard state were not
modified.

## Commands and results

```text
$env:NEURALIFE_ELENA_EXPORT_ROOT='C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261201\codex-elena-skeleton-export-r15\Assets\VirtualHand\Exports\ElenaSkeleton'
python -B -m unittest research.virtual_hand.test_thumb_opposition_reference
exit code: 0
Ran 13 tests ... OK
```

The integration suite loaded the actual pinned left/right exports and checked
the bind-pose FK round trip, all eight real tip targets, deterministic reruns,
joint-limit overrides, q/-q invariant wrist-frame geometry, missing/ambiguous
mapping refusals, zero-norm quaternion refusal, non-finite neutral/target
refusal, and invalid joint-limit refusal.

The suite also covers the reachable solver path separately from the eight
real fingertip opposition targets: for each pinned side, it generates a test
target by forwarding a bounded 0.15 rad thumb pose through that Elena-derived
FK model, then verifies the constrained solver returns a command within the
1 cm tolerance and with no limit violations. This is a synthetic software
positive control, not a measured or anatomically validated opposition target.

```text
python -B research/virtual_hand/thumb_opposition_reference.py --asset-root C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261201/codex-elena-skeleton-export-r15/Assets/VirtualHand/Exports/ElenaSkeleton --out research/virtual_hand/results/DS-H02-110.json
exit code: 0
```

All eight targets were explicitly refused as `UNREACHABLE_TARGET`: wrist-to-
target distance is 0.174635–0.216385 m; thumb reach bound is 0.132151 m. The
three adjacent transitions per hand are explicitly refused with zero command
samples. Non-target fingertip displacement under the thumb-only candidate solve
is 0 m. No best-effort values from refused targets are exported as usable joint
commands.

## Reproducible inputs

Pinned export revision: `da3b8b1d9bf2d7072ac131aae679d4afa9d009d6`.

| Input | SHA-256 |
|---|---|
| Elena_Left_Skeleton.json | `389b3ab44648d5131cd6f8834992a308d8775127ce5ec8a056f2e81ccff48e07` |
| Elena_Right_Skeleton.json | `e890efa3d6c0b9ed3ba7b3784fe5c07e9ade2fc3499164f9ae07dc7016c523e9` |
| Elena_Rig_Mapping.csv | `c10d21ed42710d5a0d6e53264aa7ac034a26b82dbbc606bce6165dbffca4cbd5` |

Generated result SHA-256: `e299b1955b6aa02e8fc2d367ff7eafd5f1e6a307b6435b34f5befecee70ffb11`.

The JSON contains only deterministic values derived from pinned software
exports and fixed solver settings. It has no wall-clock timestamps and no
device or human data.

## Incremental input-validation follow-up (2026-12-04)

`solve_thumb_target` now accepts only a three-element list/tuple of finite
numeric (non-boolean) coordinates. It returns the stable `INVALID_TARGET`
refusal for `None`, string components, booleans, wrong dimensions, and
non-finite numbers instead of coercing them or leaking a Python `TypeError`.
The pinned asset-derived output is unchanged.

```text
python -B -m unittest research.virtual_hand.test_thumb_opposition_reference.RefusalTests.test_nonfinite_target_is_refused research.virtual_hand.test_thumb_opposition_reference.RefusalTests.test_malformed_target_types_and_shapes_are_typed_refusals
exit code: 0; Ran 2 tests ... OK

python -B research/virtual_hand/thumb_opposition_reference.py --asset-root C:/Users/Ait/Desktop/Neuralife-worktrees/VH72-dev-20261201/codex-elena-skeleton-export-r15/Assets/VirtualHand/Exports/ElenaSkeleton --out research/virtual_hand/results/DS-H02-110.json
exit code: 0; status OK; generated result SHA-256 remains `e299b1955b6aa02e8fc2d367ff7eafd5f1e6a307b6435b34f5befecee70ffb11`

git diff --check
exit code: 0
```

This targeted follow-up does not rerun the prior full 13-test suite.
