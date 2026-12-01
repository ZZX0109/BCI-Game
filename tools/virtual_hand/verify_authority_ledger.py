#!/usr/bin/env python3
"""Independent verifier for virtual-hand authority and assistance ledgers.

The verifier deliberately does not call the decoder that produced a command.
It recomputes the arbitration, safety projection and no-assistance
counterfactual from the four declared layers in ``authority-ledger/v1``.
Only software/synthetic evidence is evaluated; the result never implies that
an intent came from a person or a device.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


SCHEMA = "authority-ledger/v1"
RESULT_SCHEMA = "authority-ledger-verification/v1"
PROVENANCE = {
    "active_user": "MODEL_PREDICTION",
    "assistance_command": "ASSISTANCE_COMMAND",
    "final_output": "FINAL_OUTPUT",
    "counterfactual_no_assistance": "COUNTERFACTUAL_NO_ASSISTANCE",
}


class LedgerRefusal(ValueError):
    """Fail-closed document refusal carrying a stable machine code."""

    def __init__(self, code: str, path: str, detail: str) -> None:
        super().__init__(f"{code} at {path}: {detail}")
        self.code = code
        self.path = path
        self.detail = detail

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "path": self.path, "detail": self.detail}


@dataclass(frozen=True)
class Bounds:
    low: float
    high: float

    def project(self, value: float) -> float:
        return min(self.high, max(self.low, value))


def _finite_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerRefusal("TYPE_MISMATCH", path, "expected a number")
    number = float(value)
    if not math.isfinite(number):
        raise LedgerRefusal("NON_FINITE", path, "numbers must be finite")
    return number


def _vector(value: Any, count: int, path: str) -> List[float]:
    if not isinstance(value, list):
        raise LedgerRefusal("TYPE_MISMATCH", path, "expected an array")
    if len(value) != count:
        raise LedgerRefusal(
            "DIMENSION_MISMATCH", path, f"expected {count} values, got {len(value)}"
        )
    return [_finite_number(item, f"{path}[{index}]") for index, item in enumerate(value)]


def _bounds(value: Any, count: int) -> List[Bounds]:
    if not isinstance(value, list) or len(value) != count:
        actual = len(value) if isinstance(value, list) else "non-array"
        raise LedgerRefusal(
            "DIMENSION_MISMATCH", "$.bounds", f"expected {count} pairs, got {actual}"
        )
    result: List[Bounds] = []
    for index, pair in enumerate(value):
        if not isinstance(pair, list) or len(pair) != 2:
            raise LedgerRefusal(
                "INVALID_BOUNDS", f"$.bounds[{index}]", "expected [low, high]"
            )
        low = _finite_number(pair[0], f"$.bounds[{index}][0]")
        high = _finite_number(pair[1], f"$.bounds[{index}][1]")
        if low > high:
            raise LedgerRefusal(
                "INVALID_BOUNDS", f"$.bounds[{index}]", "low exceeds high"
            )
        result.append(Bounds(low, high))
    return result


def _require_keys(value: Mapping[str, Any], keys: Iterable[str], path: str) -> None:
    for key in keys:
        if key not in value:
            raise LedgerRefusal("MISSING_FIELD", f"{path}.{key}", "field is required")


def _layer(sample: Mapping[str, Any], name: str, count: int, path: str) -> List[float]:
    raw = sample.get(name)
    if not isinstance(raw, dict):
        raise LedgerRefusal("TYPE_MISMATCH", f"{path}.{name}", "expected an object")
    _require_keys(raw, ("values", "provenance"), f"{path}.{name}")
    expected = PROVENANCE[name]
    if raw["provenance"] != expected:
        raise LedgerRefusal(
            "PROVENANCE_CONFLATION",
            f"{path}.{name}.provenance",
            f"expected {expected}, got {raw['provenance']!r}",
        )
    return _vector(raw["values"], count, f"{path}.{name}.values")


def _max_error(actual: Sequence[float], expected: Sequence[float]) -> float:
    return max((abs(a - b) for a, b in zip(actual, expected)), default=0.0)


def _canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _verify_sample(
    sample: Mapping[str, Any],
    index: int,
    count: int,
    limits: Sequence[Bounds],
    tolerance: float,
) -> Dict[str, Any]:
    path = f"$.samples[{index}]"
    _require_keys(
        sample,
        (
            "sample_id",
            "timestamp_s",
            "assistance_authority",
            "active_user",
            "assistance_command",
            "final_output",
            "counterfactual_no_assistance",
        ),
        path,
    )
    sample_id = sample["sample_id"]
    if not isinstance(sample_id, str) or not sample_id.strip():
        raise LedgerRefusal("INVALID_ID", f"{path}.sample_id", "non-empty string required")
    timestamp = _finite_number(sample["timestamp_s"], f"{path}.timestamp_s")
    authority = _finite_number(sample["assistance_authority"], f"{path}.assistance_authority")
    if not 0.0 <= authority <= 1.0:
        raise LedgerRefusal(
            "AUTHORITY_OUT_OF_RANGE",
            f"{path}.assistance_authority",
            "authority must be in [0, 1]",
        )

    active = _layer(sample, "active_user", count, path)
    assistance = _layer(sample, "assistance_command", count, path)
    final = _layer(sample, "final_output", count, path)
    counterfactual = _layer(sample, "counterfactual_no_assistance", count, path)

    pre_projection = [u + authority * a for u, a in zip(active, assistance)]
    expected_final = [bound.project(value) for bound, value in zip(limits, pre_projection)]
    expected_counterfactual = [bound.project(value) for bound, value in zip(limits, active)]
    final_error = _max_error(final, expected_final)
    counterfactual_error = _max_error(counterfactual, expected_counterfactual)
    final_matches = final_error <= tolerance
    counterfactual_matches = counterfactual_error <= tolerance

    requested_assistance = [authority * value for value in assistance]
    realized_assistance = [value - base for value, base in zip(final, counterfactual)]
    projection_delta = [value - raw for value, raw in zip(expected_final, pre_projection)]

    contribution = sample.get("declared_assistance_contribution")
    if contribution is None:
        contribution_verdict: Dict[str, Any] = {
            "status": "UNVERIFIED",
            "reason": "DECLARED_CONTRIBUTION_ABSENT",
        }
    else:
        declared = _vector(contribution, count, f"{path}.declared_assistance_contribution")
        contribution_error = _max_error(declared, realized_assistance)
        contribution_verdict = {
            "status": "PASS" if contribution_error <= tolerance else "FAIL",
            "max_abs_error": contribution_error,
        }

    findings: List[str] = []
    if not final_matches:
        findings.append("FINAL_OUTPUT_MISMATCH")
    if not counterfactual_matches:
        findings.append("COUNTERFACTUAL_MISMATCH")
    if contribution_verdict["status"] == "FAIL":
        findings.append("CONTRIBUTION_MISMATCH")

    return {
        "sample_id": sample_id,
        "timestamp_s": timestamp,
        "authority": authority,
        "layers": {
            "active_user": active,
            "assistance_command": assistance,
            "pre_projection": pre_projection,
            "final_output": final,
            "counterfactual_no_assistance": counterfactual,
        },
        "recomputed": {
            "final_output": expected_final,
            "counterfactual_no_assistance": expected_counterfactual,
            "requested_assistance": requested_assistance,
            "realized_assistance": realized_assistance,
            "safety_projection_delta": projection_delta,
        },
        "checks": {
            "final_output": {"status": "PASS" if final_matches else "FAIL", "max_abs_error": final_error},
            "counterfactual": {
                "status": "PASS" if counterfactual_matches else "FAIL",
                "max_abs_error": counterfactual_error,
            },
            "declared_contribution": contribution_verdict,
        },
        "findings": findings,
        "status": "PASS" if not findings else "FAIL",
    }


def verify_document(document: Any) -> Dict[str, Any]:
    """Verify *document* and return a deterministic, self-contained result."""

    if not isinstance(document, dict):
        raise LedgerRefusal("TYPE_MISMATCH", "$", "expected an object")
    _require_keys(document, ("schema", "control_count", "bounds", "samples"), "$")
    if document["schema"] != SCHEMA:
        raise LedgerRefusal("SCHEMA_MISMATCH", "$.schema", f"expected {SCHEMA}")
    count_raw = document["control_count"]
    if isinstance(count_raw, bool) or not isinstance(count_raw, int) or count_raw <= 0:
        raise LedgerRefusal("INVALID_CONTROL_COUNT", "$.control_count", "positive integer required")
    count = count_raw
    limits = _bounds(document["bounds"], count)
    tolerance = _finite_number(document.get("tolerance", 1e-9), "$.tolerance")
    if tolerance < 0.0:
        raise LedgerRefusal("INVALID_TOLERANCE", "$.tolerance", "must be nonnegative")
    samples = document["samples"]
    if not isinstance(samples, list) or not samples:
        raise LedgerRefusal("EMPTY_LEDGER", "$.samples", "at least one sample is required")

    verified = [_verify_sample(sample, index, count, limits, tolerance) for index, sample in enumerate(samples)]
    ids = [entry["sample_id"] for entry in verified]
    if len(ids) != len(set(ids)):
        raise LedgerRefusal("DUPLICATE_SAMPLE_ID", "$.samples", "sample_id must be unique")
    timestamps = [entry["timestamp_s"] for entry in verified]
    if any(current <= previous for previous, current in zip(timestamps, timestamps[1:])):
        raise LedgerRefusal("NON_MONOTONIC_TIME", "$.samples", "timestamps must strictly increase")

    pass_count = sum(entry["status"] == "PASS" for entry in verified)
    unverified = sum(
        entry["checks"]["declared_contribution"]["status"] == "UNVERIFIED" for entry in verified
    )
    result: Dict[str, Any] = {
        "schema": RESULT_SCHEMA,
        "input_schema": SCHEMA,
        "control_count": count,
        "tolerance": tolerance,
        "method": "final=project(active_user+authority*assistance); counterfactual=project(active_user)",
        "authority_range": [0.0, 1.0],
        "samples": verified,
        "summary": {
            "sample_count": len(verified),
            "pass_count": pass_count,
            "fail_count": len(verified) - pass_count,
            "unverified_contribution_count": unverified,
            "status": "PASS" if pass_count == len(verified) else "FAIL",
        },
        "limits": {
            "evidence_kind": "software_or_synthetic_only",
            "does_not_prove": ["human intent", "device measurement", "clinical performance"],
        },
    }
    result["verification_sha256"] = hashlib.sha256(_canonical_bytes(result)).hexdigest()
    return result


def refusal_result(error: LedgerRefusal) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "schema": RESULT_SCHEMA,
        "summary": {"status": "REFUSED", "sample_count": 0, "pass_count": 0, "fail_count": 0},
        "refusal": error.as_dict(),
    }
    result["verification_sha256"] = hashlib.sha256(_canonical_bytes(result)).hexdigest()
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.input.open("r", encoding="utf-8") as handle:
            result = verify_document(json.load(handle))
    except LedgerRefusal as error:
        result = refusal_result(error)
    payload = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0 if result["summary"]["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
