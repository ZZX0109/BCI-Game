# CODEX-H15-002 — Authority ledger verifier

## Outcome

`tools/virtual_hand/verify_authority_ledger.py` independently recomputes, per
control channel:

```
pre_projection = active_user + authority * assistance_command
final_output = project(pre_projection, declared_bounds)
counterfactual_no_assistance = project(active_user, declared_bounds)
```

The verifier preserves active-user, assistance, final-output and
counterfactual layers. It separately reports requested assistance, realised
assistance and safety-projection delta, so saturation is not mislabelled as
patient/user contribution. A missing declared contribution remains
`UNVERIFIED`; it is never filled from the recomputed value.

## Fail-closed rules

- authority outside `[0, 1]`, non-finite values, wrong dimensions, invalid
  bounds, duplicate sample IDs and non-monotonic time are refused;
- the four provenance labels are fixed and cannot be conflated;
- a wrong final output, counterfactual or declared contribution produces
  independent findings;
- results are deterministic and include a canonical SHA-256.

## Reproduction

```powershell
python -W error::ResourceWarning -m unittest tests.virtual_hand.test_codex_h15_002
```

The verifier evaluates software/synthetic records only. It does not prove a
human intent, a device measurement, patient contribution or clinical effect.
