# DS-H02-110 Targeted Verification

Authoring route: Codex desktop session; actual Luna route/session was not
available or claimed. Worktree task ownership and Blackboard state were not
modified.

## Commands and results

```text
$env:NEURALIFE_ELENA_EXPORT_ROOT='C:\Users\Ait\Desktop\Neuralife-worktrees\VH72-dev-20261201\codex-elena-skeleton-export-r15\Assets\VirtualHand\Exports\ElenaSkeleton'
python -B -m unittest research.virtual_hand.test_thumb_opposition_reference
exit code: 0
Ran 11 tests ... OK
```

The integration suite loaded the actual pinned left/right exports and checked
the bind-pose FK round trip, all eight real tip targets, deterministic reruns,
joint-limit overrides, q/-q invariant wrist-frame geometry, missing/ambiguous
mapping refusals, zero-norm quaternion refusal, non-finite neutral/target
refusal, and invalid joint-limit refusal.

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

Generated result SHA-256: `295995a3e4609eea399e5700fe05d25d074513d3f54398f0770638130f532a0a`.

The JSON contains only deterministic values derived from pinned software
exports and fixed solver settings. It has no wall-clock timestamps and no
device or human data.
