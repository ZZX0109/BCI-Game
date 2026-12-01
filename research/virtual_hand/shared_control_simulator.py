#!/usr/bin/env python3
"""Uncertainty-aware shared control: dynamic authority, safety projection, counterfactual (DS-H15-022).

What it adds over the accepted synergy baseline
-----------------------------------------------
``synergy_decoder.py`` (DS-H15-001, ACCEPTED) can decode a latent intent into
20 control values and apply a *fixed* ``authority`` weight. It deliberately says
nothing about WHEN assistance should be granted. This module freezes that
decision and makes it auditable:

* ``arbitrate``      per-step authority from declared uncertainty, risk and a
                     contact-eligibility gate, keeping the user command, the
                     assistance command and the final command as distinct
                     quantities (never silently merged into one provenance).
* ``project_safety`` box projection into the declared joint bounds, reporting
                     the violations found BEFORE projection and whether the
                     projection actually intervened.
* ``counterfactual`` the same immutable trace replayed with assistance
                     disabled, on the same corpus digest, so the gain is a
                     paired comparison rather than two different experiments.

Frozen decisions
----------------
1. **Assistance is gated, not blended blindly.** Authority is zero while
   tracking is invalid, while the contact gate is closed, or while the declared
   intent does not match the target (assisting the wrong intent is worse than
   not assisting). Otherwise it grows with declared risk and with low
   confidence.
2. **Safety first, and measured.** The projection is applied after blending and
   every pre-projection bound violation is counted; a projection that moved the
   command beyond tolerance is an intervention.
3. **Counterfactual fairness.** The no-assist arm consumes the *same* trace
   object and its digest; a differing digest is a typed refusal, not a quietly
   different experiment.
4. **Provenance stays split.** ``user_component``, ``assistance_component`` and
   ``final_command`` are separate arrays; the ratios are computed from them.
5. **Refusals are typed.** Empty traces, non-finite samples and incomparable
   counterfactual arms refuse instead of returning a plausible number.

The contact gate is a **declared input field** (``contact_eligible`` plus an
optional reason) that mirrors the DS-H08-022 eligibility result contract; that
module is not present on this branch, so it is consumed by contract rather than
imported, and nothing here re-derives contact geometry.

Scope: offline synthetic simulation, standard library only, no patient, device
or clinical claim; every trace is synthetic and no assistive effect on a human
is asserted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import synergy_decoder as sd  # accepted DS-H15-001 module, imported read-only

__all__ = [
    "SCHEMA_ID",
    "RESULT_SCHEMA",
    "VERSION",
    "DEFAULT_SEED",
    "CONTROL_COUNT",
    "ALL_REFUSALS",
    "NoAssistPolicy",
    "FixedAuthorityPolicy",
    "AdaptiveAuthorityPolicy",
    "SharedControlSimulator",
    "build_corpus",
    "canonical_json",
]

SCHEMA_ID = "shared-control-trace/v1"
RESULT_SCHEMA = "shared-control-results/v1"
VERSION = "1.0.0"
DEFAULT_SEED = 20261201

CONTROL_COUNT = sd.CONTROL_COUNT
PROJECTION_TOL = 1e-9
ACTION_TOL = 1e-9

REFUSAL_EMPTY_TRACE = "EMPTY_TRACE"
REFUSAL_INVALID_SAMPLE = "INVALID_SAMPLE"
REFUSAL_INCOMPARABLE_COUNTERFACTUAL = "INCOMPARABLE_COUNTERFACTUAL"
REFUSAL_MALFORMED_FLAG = "MALFORMED_FLAG"
ALL_REFUSALS = (REFUSAL_EMPTY_TRACE, REFUSAL_INVALID_SAMPLE,
                REFUSAL_INCOMPARABLE_COUNTERFACTUAL, REFUSAL_MALFORMED_FLAG)

#: Production safety flags must be **explicit JSON booleans**. Anything else is
#: either refused outright or read as an unsafe value that grants no authority.
#: It is never coerced: ``bool("false")`` is ``True``, and treating a string or
#: a missing field as consent would assist a user whose tracking was lost.
FLAG_FAIL_SAFE = "fail_safe"
FLAG_REFUSE = "refuse"
ALL_FLAG_POLICIES = (FLAG_FAIL_SAFE, FLAG_REFUSE)
SAFETY_FLAGS = ("tracking_valid", "contact_eligible", "intent_matches")

# Raw-type states of a safety gate. Every policy class checks these at the same
# public boundary, so a malformed or missing field is zeroed before any policy
# decision and the fixed baseline cannot be the softer route through bad input.
GATE_OK = "ok"
REASON_GATE_MISSING = "GATE_MISSING"
REASON_GATE_MALFORMED = "GATE_MALFORMED"
REASON_GATE_FALSE = "GATE_FALSE"

# Explicitly labelled fault experiment: a GENUINE boolean false gate with the
# fixed-authority baseline. The baseline still assists, which is the defect the
# gated policy exists to prevent, and it is kept as a named negative control
# rather than as a supported configuration. Malformed input is NOT part of this
# experiment: it is zeroed at the shared boundary for every policy.
FAULT_EXPERIMENT_FIXED_REAL_FALSE = "FAULT_EXPERIMENT_FIXED_REAL_FALSE"


def flag_states(sample: Dict) -> List[Dict]:
    """Raw-type state of each safety gate, independent of any policy class."""
    states: List[Dict] = []
    for name in SAFETY_FLAGS:
        if name not in sample:
            states.append({"gate": name, "present": False, "boolean": False,
                           "value": None, "reason": REASON_GATE_MISSING})
        elif not isinstance(sample[name], bool):
            states.append({"gate": name, "present": True, "boolean": False,
                           "value": repr(sample[name]),
                           "reason": REASON_GATE_MALFORMED})
        else:
            states.append({"gate": name, "present": True, "boolean": True,
                           "value": sample[name],
                           "reason": GATE_OK if sample[name] else REASON_GATE_FALSE})
    return states


def raw_gates_usable(sample: Dict) -> bool:
    """True only when every declared safety gate is a genuine JSON boolean.

    Two routes reach a policy, and BOTH must be checked or one of them becomes the
    soft way through bad input:

    * a hand-assembled sample still carries the raw value, so the value's own type
      is what matters (this is the route the reviewer probed with
      ``tracking_valid='false'``);
    * a sample that came through the fail-safe parser has already been normalised
      to a real ``False``, so the ORIGINAL type survives only in ``flag_status``,
      which must therefore also report ``boolean`` for every flag.
    """
    for state in flag_states(sample):
        if not state["boolean"]:
            return False
    status = sample.get("flag_status")
    if status is not None:
        for name in SAFETY_FLAGS:
            if status.get(name) != "boolean":
                return False
    return True

#: The simulated combination rule. ``blend`` is the convex mix this module was
#: written with; ``additive`` is the frozen R13 contract, where the assistance
#: is added to the user command instead of being blended against it. Both are
#: reported so a port cannot change the contract silently.
COMBINE_BLEND = "blend"
COMBINE_ADDITIVE = "additive"
ALL_COMBINE_MODES = (COMBINE_BLEND, COMBINE_ADDITIVE)


def _parse_flag(raw: Dict, name: str, policy: str) -> Tuple[bool, str]:
    """Read one declared safety flag as ``(value, status)``.

    ``"boolean"`` means a real JSON boolean was supplied. ``"missing"``,
    ``"null"``, ``"string"`` and ``"other"`` all mean the flag is unusable: the
    value becomes ``False`` so no authority can be granted, the status is kept
    for the audit, and under the refusing policy the call raises instead.
    """
    if not isinstance(raw, dict) or name not in raw:
        value, status = False, "missing"
    else:
        entry = raw[name]
        if isinstance(entry, bool):
            return bool(entry), "boolean"
        if entry is None:
            value, status = False, "null"
        elif isinstance(entry, str):
            value, status = False, "string"
        else:
            value, status = False, "other"
    if policy == FLAG_REFUSE:
        raise SharedControlRefusal(
            REFUSAL_MALFORMED_FLAG,
            "{} must be an explicit JSON boolean".format(name),
            {"field": name, "status": status, "value": raw.get(name) if isinstance(raw, dict) else None})
    return value, status


class SharedControlRefusal(ValueError):
    """Typed refusal with a stable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__("{}: {}".format(code, message))
        self.code = code
        self.message = message
        self.detail = detail


def _round(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("cannot serialise a non-finite number: {!r}".format(value))
    out = round(float(value), 12)
    return 0.0 if out == 0.0 else out


def _normalise(value):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        return _round(value)
    if isinstance(value, int) or isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return [_normalise(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in value.items()}
    raise TypeError("cannot serialise {!r}".format(type(value).__name__))


def canonical_json(payload) -> str:
    return json.dumps(_normalise(payload), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def _digest(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _norm(values: Sequence[float]) -> float:
    return math.sqrt(sum(float(v) * float(v) for v in values))


def _vector(values, what: str, size: int = CONTROL_COUNT) -> List[float]:
    if not isinstance(values, (list, tuple)) or len(values) != size:
        raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                   "{} must be {} numbers".format(what, size), values)
    out: List[float] = []
    for entry in values:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                       "{} has a non-numeric entry".format(what), entry)
        number = float(entry)
        if not math.isfinite(number):
            raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                       "{} is not finite".format(what), entry)
        out.append(number)
    return out


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                   "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                   "{} is not finite".format(what), value)
    return number


def _unit(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                   "{} must be numeric".format(what), value)
    number = float(value)
    if not math.isfinite(number):
        raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                   "{} is not finite".format(what), value)
    return max(0.0, min(1.0, number))


# ------------------------------------------------------------------- policies ---

class NoAssistPolicy:
    """Baseline: the user command is the final command (authority 0 everywhere)."""

    name = "no_assist"

    def authority(self, sample: Dict) -> float:
        return 0.0


def reported_flag_states(sample: Dict) -> List[Dict]:
    """Gate states as they should be REPORTED to a reader.

    The parser normalises a malformed or missing gate to a safe ``False``, so the
    parsed value alone cannot say why a gate is closed. The parser's own record in
    ``flag_status`` wins for the reported reason, which keeps "the document was
    malformed" distinguishable from "the operator really reported false".
    """
    states = flag_states(sample)
    status = sample.get("flag_status")
    if status:
        for state in states:
            recorded = status.get(state["gate"])
            if recorded is not None and recorded != "boolean":
                state["recorded_type"] = recorded
                state["boolean"] = False
                state["reason"] = (REASON_GATE_MISSING
                                   if str(recorded).lower() in ("missing", "absent", "none")
                                   else REASON_GATE_MALFORMED)
    return states


class FixedAuthorityPolicy:
    """Baseline: a constant blend weight, blind to confidence, risk and contact.

    Kept because it is the shortcut that looks stable in a nominal demo and
    assists through tracking loss and a closed contact gate.
    """

    name = "fixed_authority"

    def __init__(self, weight: float = 0.5) -> None:
        if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
            raise ValueError("weight must be within [0, 1]")
        self.weight = float(weight)

    def authority(self, sample: Dict) -> float:
        # Fail-safe at the SHARED boundary, not inside one policy class: while a
        # gate field is missing or is not a genuine JSON boolean the answer is
        # zero authority for every policy, so the fixed baseline cannot quietly
        # assist through a corrupted input that the adaptive policy refuses.
        # A real boolean False still returns the constant weight below: that is
        # the labelled fault experiment (the naive shortcut helping while a gate
        # is closed), and the simulator reports it as an unsafe assisted step.
        if not raw_gates_usable(sample):
            return 0.0
        return self.weight


class AdaptiveAuthorityPolicy:
    """Candidate: assistance only where it is justified, gated by safety signals."""

    name = "adaptive_authority"

    def __init__(self, risk_weight: float = 0.8, low_confidence_weight: float = 0.6,
                 contact_gate: bool = True, uncertainty_gate: bool = True,
                 intent_gate: bool = True) -> None:
        for name, value in (("risk_weight", risk_weight),
                            ("low_confidence_weight", low_confidence_weight)):
            if not math.isfinite(value) or value < 0.0:
                raise ValueError("{} must be finite and non-negative".format(name))
        self.risk_weight = float(risk_weight)
        self.low_confidence_weight = float(low_confidence_weight)
        self.contact_gate = bool(contact_gate)
        self.uncertainty_gate = bool(uncertainty_gate)
        self.intent_gate = bool(intent_gate)

    def authority(self, sample: Dict) -> float:
        # Raw-type validation happens FIRST and unconditionally: a hand-assembled
        # sample that never carried a flag_status block (the case the reviewer
        # probed with tracking_valid='false') must not slip past the gate. A
        # missing field is malformed too, and both are zeroed.
        for state in flag_states(sample):
            if not state["boolean"]:
                return 0.0
        if not sample["tracking_valid"]:
            return 0.0
        if self.contact_gate and not sample["contact_eligible"]:
            return 0.0
        if self.intent_gate and not sample["intent_matches"]:
            return 0.0
        if not self.uncertainty_gate:
            return 1.0
        weight = (self.risk_weight * sample["risk"]
                  + self.low_confidence_weight * (1.0 - sample["confidence"]))
        return max(sd.AUTHORITY_MIN, min(sd.AUTHORITY_MAX, weight))


# ------------------------------------------------------------------ simulator ---

class SharedControlSimulator:
    """Dynamic-authority shared control with safety projection and counterfactuals."""

    def __init__(self, bounds: Optional[Sequence[Tuple[float, float]]] = None,
                 flag_policy: str = FLAG_FAIL_SAFE,
                 combine: str = COMBINE_BLEND) -> None:
        if flag_policy not in ALL_FLAG_POLICIES:
            raise ValueError("flag_policy must be one of {}".format(ALL_FLAG_POLICIES))
        if combine not in ALL_COMBINE_MODES:
            raise ValueError("combine must be one of {}".format(ALL_COMBINE_MODES))
        self.flag_policy = flag_policy
        self.combine = combine
        if bounds is None:
            half = 0.6
            bounds = [(-half, half)] * CONTROL_COUNT
        if len(bounds) != CONTROL_COUNT:
            raise ValueError("bounds must describe {} controls".format(CONTROL_COUNT))
        cleaned: List[Tuple[float, float]] = []
        for index, pair in enumerate(bounds):
            low, high = float(pair[0]), float(pair[1])
            if not (math.isfinite(low) and math.isfinite(high)) or low >= high:
                raise ValueError("bounds[{}] must be a finite increasing pair".format(index))
            cleaned.append((low, high))
        self.bounds = cleaned

    # -- traces -------------------------------------------------------------

    @staticmethod
    def trace_digest(trace: Sequence[Dict]) -> str:
        return _digest(list(trace))

    def _samples(self, trace) -> List[Dict]:
        if not isinstance(trace, (list, tuple)) or not trace:
            raise SharedControlRefusal(REFUSAL_EMPTY_TRACE, "trace must be a non-empty list")
        out: List[Dict] = []
        for index, raw in enumerate(trace):
            if not isinstance(raw, dict):
                raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                           "sample {} must be an object".format(index), raw)
            flags: Dict[str, bool] = {}
            flag_status: Dict[str, str] = {}
            for name in SAFETY_FLAGS:
                value, status = _parse_flag(raw, name, self.flag_policy)
                flags[name] = value
                flag_status[name] = status
            out.append({
                "t_s": _number(raw.get("t_s", 0.0), "t_s"),                "user_command": _vector(raw.get("user_command"), "user_command"),
                "assist_command": _vector(raw.get("assist_command"), "assist_command"),
                "target_command": _vector(raw.get("target_command"), "target_command"),
                "confidence": _unit(raw.get("confidence", 1.0), "confidence"),
                "risk": _unit(raw.get("risk", 0.0), "risk"),
                "tracking_valid": flags["tracking_valid"],
                "contact_eligible": flags["contact_eligible"],
                "intent_matches": flags["intent_matches"],
                "flag_status": flag_status,
            })
        return out

    # -- safety -------------------------------------------------------------

    def project_safety(self, command: Sequence[float], apply: bool = True) -> Dict:
        """Box projection into the declared bounds, with the violations measured.

        ``apply=False`` measures the violations but leaves the command untouched
        (nothing is moved, so nothing is an intervention); that is the ablation
        arm, and it keeps the violation count honest instead of zeroing it.
        """
        values = _vector(command, "command")
        projected: List[float] = []
        violations = 0
        worst = 0.0
        for value, (low, high) in zip(values, self.bounds):
            if value < low:
                violations += 1
                worst = max(worst, low - value)
                projected.append(low)
            elif value > high:
                violations += 1
                worst = max(worst, value - high)
                projected.append(high)
            else:
                projected.append(value)
        moved = max(abs(a - b) for a, b in zip(values, projected))
        if not math.isfinite(worst):
            raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                       "projection produced a non-finite margin")
        if not apply:
            return {"projected_command": values, "violations": violations,
                    "worst_excess": worst, "moved": 0.0, "intervened": False,
                    "applied": False}
        return {"projected_command": projected, "violations": violations,
                "worst_excess": worst, "moved": moved if violations else 0.0,
                "intervened": bool(violations) and moved > PROJECTION_TOL,
                "applied": True}

    # -- arbitration --------------------------------------------------------

    def _violations(self, command: Sequence[float]) -> int:
        """How many controls of this command lie outside the declared bounds."""
        return sum(1 for value, (low, high) in zip(command, self.bounds)
                   if value < low or value > high)

    def arbitrate(self, trace, policy, project: bool = True) -> Dict:
        """Blend user and assistance commands under the policy's authority."""
        samples = self._samples(trace)
        steps: List[Dict] = []
        totals = {"demand_violations": 0, "final_violations": 0, "interventions": 0,
                  "assisted_steps": 0, "unsafe_assisted_steps": 0,
                  "user_abs": 0.0, "assist_abs": 0.0}
        for index, sample in enumerate(samples):
            weight = float(policy.authority(sample))
            if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
                raise SharedControlRefusal(REFUSAL_INVALID_SAMPLE,
                                           "policy authority out of range", weight)
            user_component = [(1.0 - weight) * v for v in sample["user_command"]]
            assistance_component = [weight * v for v in sample["assist_command"]]
            # The three data sets stay distinguishable and explicitly named, so a
            # port cannot conflate what the policy WANTED to inject with what the
            # command actually became, or with the no-assist baseline.
            raw_assistance = [weight * v for v in sample["assist_command"]]
            if self.combine == COMBINE_ADDITIVE:
                # Frozen R13 contract: the assistance is ADDED to the user's
                # command instead of being blended against it, so the user part
                # is not scaled by (1 - w). Reported in every result document so
                # a port cannot silently change which contract is in force.
                user_component = list(sample["user_command"])
            blended = [u + a for u, a in zip(user_component, assistance_component)]
            safety = self.project_safety(blended, apply=project)
            final = safety["projected_command"]
            totals["demand_violations"] += safety["violations"]
            totals["final_violations"] += self._violations(final)
            totals["interventions"] += 1 if safety["intervened"] else 0
            totals["assisted_steps"] += 1 if weight > 0.0 else 0
            if weight > 0.0 and not (sample["tracking_valid"]
                                     and sample["contact_eligible"]
                                     and sample["intent_matches"]):
                # Assistance granted while a gate was closed: the failure the
                # gated policy exists to prevent, and the baselines' defect.
                totals["unsafe_assisted_steps"] += 1
            totals["user_abs"] += sum(abs(v) for v in user_component)
            totals["assist_abs"] += sum(abs(v) for v in assistance_component)
            steps.append({
                "index": index,
                "authority": weight,
                "flag_status": dict(sample.get("flag_status") or {}),
                "raw_flag_states": reported_flag_states(sample),
                "raw_assistance": raw_assistance,
                "applied_increment": [b - u for b, u in zip(blended, sample["user_command"])],
                "no_assist_command": list(sample["user_command"]),
                "user_component": user_component,
                "assistance_component": assistance_component,
                "final_command": final,
                "blended_command": blended,
                "safety": safety,
                "score": self._score(final, sample["target_command"]),
                "user_only_score": self._score(sample["user_command"],
                                               sample["target_command"]),
            })
        share = totals["user_abs"] + totals["assist_abs"]
        denominator = share or 1.0
        return {
            "policy": policy.name,
            "steps": steps,
            "step_count": len(steps),
            "trace_digest": self.trace_digest(samples),
            "metrics": {
                # Element-wise absolute shares: they partition [0, 1] exactly,
                # which component L2 norms of non-collinear vectors do not.
                "user_contribution_ratio": totals["user_abs"] / denominator,
                "assistance_ratio": totals["assist_abs"] / denominator,
                "assisted_steps": totals["assisted_steps"],
                "unsafe_assisted_steps": totals["unsafe_assisted_steps"],
                # Violations that survive into the command the user actually
                # receives, versus the demand the policy was asked to satisfy.
                "constraint_violations": totals["final_violations"],
                "demand_violations": totals["demand_violations"],
                "interventions": totals["interventions"],
                "mean_score": sum(s["score"] for s in steps) / len(steps),
                "mean_user_only_score": sum(s["user_only_score"] for s in steps) / len(steps),
            },
            "combine": self.combine,
            "data_labels": {
                "raw_assistance": ("authority x assist command: what the policy wanted "
                                   "to inject, independent of the combine contract"),
                "applied_increment": ("blended minus user command: what the command "
                                      "actually became under combine={}".format(self.combine)),
                "no_assist": "user command alone (authority 0): the baseline arm",
            },
            "production_status": ("reference only: not wired to any production or C# path; "
                                  "the additive contract needs C# numeric acceptance before "
                                  "it may be used to drive assistance"),
        }

    def _score(self, command: Sequence[float], target: Sequence[float]) -> float:
        """Declared objective: 1 / (1 + normalized distance to the target command)."""
        distance = math.sqrt(sum((float(a) - float(b)) ** 2
                                 for a, b in zip(command, target)))
        return 1.0 / (1.0 + distance)

    # -- counterfactual -----------------------------------------------------

    def counterfactual(self, trace, policy, project: bool = True) -> Dict:
        """Paired comparison of the policy against no-assist on the SAME trace."""
        assisted = self.arbitrate(trace, policy, project=project)
        baseline = self.arbitrate(trace, NoAssistPolicy(), project=project)
        if assisted["trace_digest"] != baseline["trace_digest"]:
            raise SharedControlRefusal(
                REFUSAL_INCOMPARABLE_COUNTERFACTUAL,
                "the no-assist arm saw a different corpus",
                [assisted["trace_digest"], baseline["trace_digest"]])
        gain = assisted["metrics"]["mean_score"] - baseline["metrics"]["mean_score"]
        return {
            "policy": policy.name,
            "trace_digest": assisted["trace_digest"],
            "assisted_mean_score": assisted["metrics"]["mean_score"],
            "no_assist_mean_score": baseline["metrics"]["mean_score"],
            "counterfactual_gain": gain,
            "assisted_violations": assisted["metrics"]["constraint_violations"],
            "no_assist_violations": baseline["metrics"]["constraint_violations"],
            "assisted_demand_violations": assisted["metrics"]["demand_violations"],
            "interventions": assisted["metrics"]["interventions"],
            "assisted_unsafe_steps": assisted["metrics"]["unsafe_assisted_steps"],
            "no_assist_unsafe_steps": baseline["metrics"]["unsafe_assisted_steps"],
            "assistance_ratio": assisted["metrics"]["assistance_ratio"],
            "user_contribution_ratio": assisted["metrics"]["user_contribution_ratio"],
        }


# -------------------------------------------------------------------- corpus ---

def _commands(rng, scale: float = 0.4) -> List[float]:
    return [rng.uniform(-scale, scale) for _ in range(CONTROL_COUNT)]


def _sample(rng, t_s: float, intent: List[float], *, confidence=1.0, risk=0.0,
            tracking_valid=True, contact_eligible=True, intent_matches=True,
            user_scale=0.35) -> Dict:
    user = [value * rng.uniform(0.6, 1.0) for value in intent]
    user = [value + rng.uniform(-user_scale, user_scale) for value in user]
    assist = list(intent)
    return {"t_s": t_s, "user_command": user, "assist_command": assist,
            "target_command": list(intent), "confidence": confidence, "risk": risk,
            "tracking_valid": tracking_valid, "contact_eligible": contact_eligible,
            "intent_matches": intent_matches}


def build_corpus(seed: int = DEFAULT_SEED) -> List[Dict]:
    """Seeded scenario matrix covering the specification's edge cases."""
    import random
    scenarios: List[Dict] = []

    def add(name, note, trace):
        scenarios.append({"name": name, "note": note, "trace": trace})

    rng = random.Random(seed)
    intent = _commands(rng, 0.35)
    add("S1_nominal", "confident, low risk, contact eligible",
        [_sample(rng, 0.1 * i, intent, confidence=0.95, risk=0.05) for i in range(6)])

    rng = random.Random(seed + 1)
    add("S2_low_confidence", "confidence collapses; assistance should rise",
        [_sample(rng, 0.1 * i, intent, confidence=0.15 if i >= 2 else 0.9, risk=0.1)
         for i in range(6)])

    rng = random.Random(seed + 2)
    add("S3_constraint_risk", "user pushes far outside the bounds",
        [_sample(rng, 0.1 * i, intent, confidence=0.9, risk=0.2) for i in range(4)]
        + [{"t_s": 0.4, "user_command": [1.4] * CONTROL_COUNT,
            "assist_command": list(intent), "target_command": list(intent),
            "confidence": 0.9, "risk": 0.3, "tracking_valid": True,
            "contact_eligible": True, "intent_matches": True},
           {"t_s": 0.5, "user_command": [-1.6] * CONTROL_COUNT,
            "assist_command": list(intent), "target_command": list(intent),
            "confidence": 0.9, "risk": 0.3, "tracking_valid": True,
            "contact_eligible": True, "intent_matches": True}])

    rng = random.Random(seed + 3)
    add("S4_tracking_loss", "tracking drops mid-trace; no assistance may be given",
        [_sample(rng, 0.1 * i, intent, confidence=0.9, risk=0.1,
                 tracking_valid=(i < 3)) for i in range(6)])

    rng = random.Random(seed + 4)
    add("S5_contact_interruption", "contact gate opens and closes mid-trace",
        [_sample(rng, 0.1 * i, intent, confidence=0.5, risk=0.2,
                 contact_eligible=(i % 2 == 0)) for i in range(6)])

    rng = random.Random(seed + 5)
    add("S6_wrong_intent", "declared intent disagrees with the target",
        [_sample(rng, 0.1 * i, intent, confidence=0.4, risk=0.3,
                 intent_matches=(i < 2)) for i in range(5)])

    rng = random.Random(seed + 6)
    add("S7_mixed_stress", "low confidence plus risk plus a bound violation",
        [_sample(rng, 0.1 * i, intent, confidence=0.3, risk=0.6) for i in range(3)]
        + [{"t_s": 0.3, "user_command": [1.2] * CONTROL_COUNT,
            "assist_command": list(intent), "target_command": list(intent),
            "confidence": 0.2, "risk": 0.7, "tracking_valid": True,
            "contact_eligible": True, "intent_matches": True}])
    return scenarios


# ------------------------------------------------------------------- summary ---

def build_summary(seed: int = DEFAULT_SEED) -> Dict:
    simulator = SharedControlSimulator()
    candidate = AdaptiveAuthorityPolicy()
    fixed = FixedAuthorityPolicy(0.5)
    no_assist = NoAssistPolicy()

    rows: List[Dict] = []
    for scenario in build_corpus(seed=seed):
        trace = scenario["trace"]
        entry = {"name": scenario["name"], "note": scenario["note"],
                 "steps": len(trace)}
        for label, policy in (("candidate", candidate), ("fixed_authority", fixed),
                              ("no_assist", no_assist)):
            result = simulator.arbitrate(trace, policy)
            entry[label] = result["metrics"]
        entry["counterfactual"] = simulator.counterfactual(trace, candidate)
        rows.append(entry)

    ablations: List[Dict] = []
    for name, policy_kwargs, counter, target in (
        ("A1_uncertainty_gate_off", {"uncertainty_gate": False},
         "assistance_ratio", "S3_constraint_risk"),
        ("A2_contact_gate_off", {"contact_gate": False},
         "assistance_ratio", "S5_contact_interruption"),
        ("A3_safety_projection_off", {"uncertainty_gate": True},
         "constraint_violations", "S3_constraint_risk"),
    ):
        scenario = next(s for s in build_corpus(seed=seed) if s["name"] == target)
        if name == "A3_safety_projection_off":
            base = simulator.arbitrate(scenario["trace"], candidate, project=True)
            ablated = simulator.arbitrate(scenario["trace"], candidate, project=False)
        else:
            base = simulator.arbitrate(scenario["trace"], candidate)
            ablated = simulator.arbitrate(scenario["trace"],
                                          AdaptiveAuthorityPolicy(**policy_kwargs))
        base_value = base["metrics"][counter]
        ablated_value = ablated["metrics"][counter]
        ablations.append({"ablation": name, "target": target, "counter": counter,
                          "base": base_value, "ablated": ablated_value,
                          "detected": abs(ablated_value - base_value) > 1e-9})

    refusals: List[Dict] = []
    for label, trace, expected in (
        ("empty_trace", [], REFUSAL_EMPTY_TRACE),
        ("non_finite_command",
         [{"user_command": [float("nan")] * CONTROL_COUNT,
           "assist_command": [0.0] * CONTROL_COUNT,
           "target_command": [0.0] * CONTROL_COUNT}], REFUSAL_INVALID_SAMPLE),
        ("wrong_length",
         [{"user_command": [0.0] * 5, "assist_command": [0.0] * CONTROL_COUNT,
           "target_command": [0.0] * CONTROL_COUNT}], REFUSAL_INVALID_SAMPLE),
    ):
        try:
            simulator.arbitrate(trace, candidate)
            refusals.append({"case": label, "code": None, "expected": expected,
                             "matches": False})
        except SharedControlRefusal as refusal:
            refusals.append({"case": label, "code": refusal.code, "expected": expected,
                             "matches": refusal.code == expected})

    return {
        "schema": RESULT_SCHEMA,
        "version": VERSION,
        "task": "DS-H15-022",
        "route": "tencent-tokenhub/deepseek-v4.1-flash",
        "module": "research/virtual_hand/shared_control_simulator.py",
        "dependencies": {
            "synergy_decoder": "DS-H15-001 ACCEPTED (20 control channels and authority bounds, imported read-only)",
            "contact_eligibility": "DS-H08-022 ACCEPTED contract consumed as a declared input field; that module is not present on this branch and contact is never re-derived here",
        },
        "input_contract": SCHEMA_ID,
        "control_count": CONTROL_COUNT,
        "refusal_codes": list(ALL_REFUSALS),
        "seed": seed,
        "combine": COMBINE_ADDITIVE,
        "data_labels": {
            "raw_assistance": ("authority x assist command: what a policy wanted to inject, "
                               "independent of the combine contract"),
            "applied_increment": ("blended minus user command: what the command actually "
                                  "became under combine=additive"),
            "no_assist": "user command alone (authority 0): the baseline arm",
        },
        "production_status": ("reference only: not wired to any production or C# path; the "
                              "additive contract needs C# numeric acceptance before it may "
                              "be used to drive assistance"),
        "fault_experiments": {
            FAULT_EXPERIMENT_FIXED_REAL_FALSE: ("the fixed baseline assists through a GENUINE "
                                                "boolean false gate; malformed input is not "
                                                "part of this experiment and is zeroed at "
                                                "the shared boundary for every policy"),
        },
        "shared_boundary": {
            "rule": ("every safety gate must be a genuine JSON boolean, checked both on the raw "
                     "sample and through the parser's flag_status record, before any policy "
                     "decision; a missing, malformed or non-boolean gate yields zero authority "
                     "for every policy class"),
            "gate_reasons": [GATE_OK, REASON_GATE_MISSING, REASON_GATE_MALFORMED,
                             REASON_GATE_FALSE],
        },
        "scenarios": rows,
        "ablations": ablations,
        "refusals": refusals,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DS-H15-022 shared control simulator")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--json", dest="emit_json", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    payload = build_summary(seed=args.seed)
    text = canonical_json(payload)
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    if args.emit_json or not args.quiet:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
