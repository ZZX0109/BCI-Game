# Wrist and sleeve-free supplement: source review

Date: 2026-12-03 (Asia/Shanghai)
R20 source baseline: `codex/virtual-hand-r20-demo-integration@a0fb6473cadd44de2255b57c502783893540dea2`

## Source findings

- `Assets/VirtualHand/Experiments/PhysicalGrasp/NeuralifeDemoController.cs` owns one `_wristPosition`, `_wristRotation`, `_wristSet` for both hands. The panel exposes XYZ only and submits the same pose to both sides.
- `SubmitManual` emits an `AuthorizedHandInputFrame` without `hasWrist`; after a wrist frame this can clear that side's wrist in the Router. `StreamHeldPose` sends the same shared wrist state to both hands.
- `SavePose` and `RestorePose` preserve only the left/right 20-channel vectors; they omit wrist set-state, position, and rotation.
- `AuthorizedHandInputFrame`, `VirtualHandHost`, and `HandInputRouter` already support side-specific wrist pose frames; reuse them. Wrist position is tracking-origin local (metres), XYZW quaternion; `FirstPersonWrist` converts that pose to world through the tracking space.
- `FirstPersonHandPrefabBuilder.BuildHand` unconditionally calls `FirstPersonWristCuffBuilder.Build`. The R20 `FirstPersonHands.prefab` has two active `Woven wrist cuff` nodes. Preserve the generator and original assets/licenses, bones, weights, colliders, contacts and diagnostics.
- `ElenaWristAligner` is an anchor/bind-pose alignment tool; `WristArmInvariantHarness` covers continuity/geometry. Neither proves bilateral runtime six-DoF or anatomical rotation controls.
- `GLM-H06-101` is already ACCEPTED with its scoped software ROM/provenance model (5/5 EditMode). New `GLM-H06-111` covers the missing runtime quaternion mapping and authorized UI integration; it does not redo that model.
- Existing `GLM-H06-104` v1 included both cuffs and body-camera clipping. v2 is narrowed to body-camera clipping; sleeve/cuff generation and official Prefab changes have separate owners.

## Luna read-only reference review

Subagent model label: `gpt-5.6-luna`, requested effort `max`. It inspected the pinned R20 commit with local `git show/grep`; no external provider/gateway call or code edit was made. This is an internal reference review, not a development run or independent product validation.

Recommendations recorded into `GLM-H06-111`: name tracking-origin `O`, forearm `F`, wrist `W`, palm `P`, joint `J`, and world `X` frames; use per-side neutral pose and calibrated axes; use quaternion axis-angle composition in a fixed documented order; extract forearm pronation/supination by swing-twist and report residual for flexion/extension and radial/ulnar decomposition; do not derive anatomy from Unity Euler angles or world axes. Missing forearm transform requires an explicit software reference with provenance. No clinical ROM numbers were inferred.

Sleeve recommendation: make generator garment creation explicit and default-off; keep diagnostic opt-in if needed; perform official Prefab update under Codex ownership only after generator acceptance; compare hierarchy, mesh/bindposes, skin weights, contacts and wrist opening before/after regeneration.

## Scope limits

No Unity production code was changed and no implementation tests were run in this management pass. This report is source-level scope evidence only. The formal cycle remains `SAFE_STOP`; no GLM or DeepSeek model call was started.
