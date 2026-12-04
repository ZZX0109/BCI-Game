# Codex hourly review — 2026-12-05 00:13–00:18 +08

## Scope and cycle

- Canonical Blackboard at start: v2526; 247 tasks, 6 `REVIEW_PENDING`, 5 `READY`, 158 `ACCEPTED`; formal scheduler `SAFE_STOP` (deadline 2026-12-03 10:51:17 +08). This review does not launch GLM or Luna or reset the cycle.
- BCI-Game `codex/virtual-hand` local and remote baseline: `f75c1fabfc60ee67fadc29df8bf8de1c447a2cbe`.
- The six items below are every item in `REVIEW_PENDING` at the start of this review. Test receipts are evidence of the tested cases, not proof that omitted cases work.

## Item decisions

| Task | Submitted SHA / evidence | Decision | Source-level reason and next acceptance gate |
| --- | --- | --- | --- |
| GLM-H01-103 | `44f9477d7d6424502a7a61adbc2a1790698aa3ed`; clean isolated worktree; `evidence/targeted.xml` 13/13 | `REWORK` | `CorrectRealStretchOnMesh` treats `SkinnedMeshRenderer.BakeMesh(posed, true)` vertices as world coordinates while segment endpoints use `Transform.position` in world coordinates. Unity's 2022.3 API says baked vertices are relative to the SkinnedMeshRenderer Transform; `true` controls scale handling, not world-space output. The test helper repeats that same false assumption, so its 13 passes do not test the correct world/local conversion. Fix by explicitly converting vertices with the renderer transform, or running all calculations in renderer-local coordinates; add an independent test comparing baked-local-to-world positions against world bone endpoints under nonidentity translation and rotation. Then supply the specified local mesh distortion metric and posture evidence before feature acceptance. Official API: https://docs.unity3d.com/cn/2022.3/ScriptReference/SkinnedMeshRenderer.BakeMesh.html |
| GLM-H15-102 | `d24e0cf2f00e64cfe867ce96533b429dd9b591d5`; clean isolated worktree; `evidence/GLM-H15-102/rework2.xml` 21/21 | `REWORK` | The new model-frame path increments `sample.Sequence`, while legacy `TrySubmit` accepts only `sequence > sample.Sequence`. Counterexample: manual sequence 100 accepted; model frame increments shared revision to 101; next valid manual sequence 101 is rejected. The existing test uses only manual 100 after one model frame, then never submits the next manual frame. Keep a separate manual ordering watermark and a shared Router revision, or equivalent; test both interleavings (`manual→model→manual`, `model→manual→model`) through the Router with distinct outputs and monotonically increasing published revisions. The old-epoch refusal and second model-frame Router test are useful, but do not close this regression. |
| DS-H04-020 | `be092c90748acec33833c571e374710fc386e014`; clean local HEAD | Remain `REVIEW_PENDING` | Codex authored this submission; independent review required before acceptance. No self-acceptance. |
| DS-H07-101 | `bfca5d0771431781077b5d6e8fa2d5ed5e9e19aa`; clean local HEAD | Remain `REVIEW_PENDING` | Codex authored this submission; independent review required before acceptance. No self-acceptance. |
| DS-H18-101 | `f4e26cbb9042a7ed45a876e7419cf636910baf79`; clean local HEAD | Remain `REVIEW_PENDING` | Codex authored this submission; independent review required before acceptance. No self-acceptance. |
| EXT-R19-STAGE2-INHAND | `d4b1692f6227ad1652f54a9b680d492a0d0d2cc8`; isolated worktree has 87 dirty paths | Remain `REVIEW_PENDING` | Submitted tree is not frozen at the claimed SHA; independent Stage 2 integration review must use a clean, reproducible source/traces snapshot and physical execution evidence. |

## Queue and collaboration

- Current five `READY` tasks are the existing Luna executor queue: `DS-H02-110`, `DS-H06-110`, `DS-H09-110`, `DS-H11-110`, `DS-H16-101`. The Blackboard records eligibility; this review found no proof of a fresh Luna model call. The formal scheduler remains `SAFE_STOP`.
- GLM has the two concrete `REWORK` items above. Do not publish them as production-ready; the defects concern coordinate correctness and the shared Router revision contract.
- The separate active two-hour Chrome consultation automation `neuralife-chrome` is attached to this conversation and fixed to the user-designated “脑机康复能力覆盖分析” chat. Its configuration is not evidence of an actual Chrome reply; each run must keep a send/reply/verification record.
