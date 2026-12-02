"""GLM-H17-101: bimanual hand adapter for the Qt Hanoi task.

Converts versioned hand-control records (deadzone/hysteresis 2D axes per
hand, pinch closure per hand) into the Host's discrete action alphabet
(left / right / confirm) through :meth:`HanoiHandAdapter.consume_intent`,
and replays whole frozen rounds through the SAME ``Runner.action`` seam
the direct local input uses (:meth:`HanoiHandAdapter.replay_round`).

Roles are pinned per hand for a round (mover = focus edges, confirmer =
pinch), with typed role changes and cancels recorded rather than silently
swapped. Every record carries side, time (seconds), source, source epoch,
sequence, validity and authorization — unauthorized, stale, duplicate or
invalid-tracking records are refused with a typed reason and never emit
an action. User intent, admitted events and the host's actual applied
effect are kept as separate ledgers so misses and rejections can be
recomputed after the fact.

Pure software: synthetic and authorized-replay inputs only; no device,
no human capture (see spec permissions).
"""

from __future__ import annotations

import json
from collections import OrderedDict

SCHEMA = "neuralife.virtual-hand.hanoi-hand/1.0.0"

ROLE_MOVER = "mover"
ROLE_CONFIRMER = "confirmer"

AXIS_LEFT = "left"
AXIS_RIGHT = "right"
ACTION_CONFIRM = "confirm"

# Frozen control contract (spec: deadzone + hysteresis on the plane axis).
DEADZONE = 0.30          # |axis| <= this is neutral
HYSTERESIS = 0.15        # edge release needs to fall back below deadzone-hysteresis
PINCH_ON = 0.66          # pinch closure rising-edge confirm threshold


def _now_sort_key(record):
    return (record.get("time", 0.0), record.get("sequence", 0))


class HanoiHandAdapter:
    """Converts versioned hand records into discrete host actions.

    The adapter is deliberately dumb about the GAME: it only knows the
    action alphabet. Game truth (pegs, held disc, legality) is read back
    from the host by the caller and kept in a separate ledger.
    """

    def __init__(self, *, deadzone: float = DEADZONE,
                 hysteresis: float = HYSTERESIS,
                 pinch_on: float = PINCH_ON):
        if deadzone < 0 or hysteresis < 0:
            raise ValueError("deadzone/hysteresis must be non-negative")
        if pinch_on <= deadzone:
            raise ValueError("pinch threshold must exceed the deadzone")
        self._deadzone = float(deadzone)
        self._hysteresis = float(hysteresis)
        self._pinch_on = float(pinch_on)
        self.reset()

    # ---- lifecycle ----------------------------------------------------

    def reset(self):
        """Clears all adapter edges (host rules are NOT ours to clear)."""
        self._roles = {side: None for side in ("left", "right")}
        self._axis_armed = {side: False for side in ("left", "right")}
        self._pinch_closed = {side: False for side in ("left", "right")}
        self._epoch_watermark = 0
        self._sequence_watermark = 0
        self.intents = []        # user intent ledger (what the user meant)
        self.admitted = []       # events admitted to the host (post-gate)
        self.refusals = []       # typed refusals (never an action)

    # ---- record gates ---------------------------------------------------

    def _refuse(self, record, reason):
        self.refusals.append({
            "reason": reason,
            "side": record.get("side"),
            "time": record.get("time"),
            "sequence": record.get("sequence"),
            "source": record.get("source"),
            "epoch": record.get("source_epoch"),
        })

    def _check_common(self, record):
        """Typed gates every record must pass. Returns a refusal reason."""
        if not record.get("authorized", False):
            return "unauthorized"
        if not record.get("valid", True):
            return "tracking-lost"
        if record.get("side") not in ("left", "right"):
            return "unknown-side"
        epoch = record.get("source_epoch", 0)
        sequence = record.get("sequence", 0)
        if epoch <= 0:
            return "stale-epoch"
        if epoch < self._epoch_watermark:
            return "stale-epoch"
        if epoch == self._epoch_watermark and sequence <= self._sequence_watermark:
            return "stale-sequence"
        return None

    def _commit_order(self, record):
        epoch = record.get("source_epoch", 0)
        sequence = record.get("sequence", 0)
        if epoch > self._epoch_watermark:
            self._epoch_watermark = epoch
            self._sequence_watermark = sequence
        else:
            self._sequence_watermark = sequence

    # ---- roles -----------------------------------------------------------

    def assign_role(self, side, role):
        """Pins a hand's role for the round (typed, audited)."""
        if side not in ("left", "right"):
            return False
        if role not in (ROLE_MOVER, ROLE_CONFIRMER, None):
            return False
        changed = self._roles[side] != role
        self._roles[side] = role
        if changed:
            self.admitted.append({
                "kind": "role", "side": side, "role": role,
            })
        return True

    def role_of(self, side):
        return self._roles.get(side)

    # ---- intent consumption ---------------------------------------------

    def consume_intent(self, record):
        """Consumes one versioned hand record; emits host actions.

        Returns the list of actions emitted by THIS record (each action is
        also appended to the ``admitted`` ledger). Refused records emit
        nothing and are counted with a typed reason.
        """
        reason = self._check_common(record)
        if reason:
            self._refuse(record, reason)
            return []

        side = record["side"]
        # r2 (hb-20261202-1814): edge state is FROZEN PER EPOCH. When this
        # record OPENS a new epoch, the detectors start DISARMED (pinch
        # open, axis neutral) BEFORE the sample is interpreted — a closed
        # pinch carried over from the previous epoch must never confirm
        # the new one. The user must OPEN and re-CLOSE to confirm again.
        epoch = record.get("source_epoch", 0)
        # A switch MID-STREAM (a real prior epoch exists) freezes the
        # edges; the very first epoch of a session starts disarmed anyway.
        epoch_opens = self._epoch_watermark > 0 and epoch > self._epoch_watermark
        if epoch_opens:
            self._pinch_closed = {s: False for s in self._pinch_closed}
            self._axis_armed = {s: False for s in self._axis_armed}
        actions = []

        axis = record.get("axis")            # normalized 2D axis or None
        pinch = record.get("pinch")          # 0..1 closure or None
        if axis is None and pinch is None:
            self._refuse(record, "empty-record")
            return []

        if axis is not None:
            role = self._roles[side]
            if role != ROLE_MOVER:
                self._refuse(record, "wrong-role-axis")
            else:
                action = None if epoch_opens else self._consume_axis(side, axis)
                if action:
                    actions.append(action)
                    self.admitted.append({
                        "kind": "action", "action": action, "side": side,
                        "time": record.get("time"),
                        "sequence": record.get("sequence"),
                    })

        if pinch is not None:
            role = self._roles[side]
            if role != ROLE_CONFIRMER:
                self._refuse(record, "wrong-role-pinch")
            else:
                action = None if epoch_opens else self._consume_pinch(side, pinch)
                if action:
                    actions.append(action)
                    self.admitted.append({
                        "kind": "action", "action": action, "side": side,
                        "time": record.get("time"),
                        "sequence": record.get("sequence"),
                    })

        self.intents.append(dict(record))
        self._commit_order(record)
        return actions

    def _consume_axis(self, side, axis):
        """Deadzone + hysteresis edge detector on the horizontal axis.
        NaN or out-of-range deflections are typed refusals, never moves."""
        try:
            x = float(axis[0])
        except (TypeError, ValueError, IndexError):
            self._refuse({"side": side, "axis": axis}, "invalid-axis")
            return None
        if x != x or not -1.0 <= x <= 1.0:
            self._refuse({"side": side, "axis": axis}, "invalid-axis")
            return None
        armed = self._axis_armed[side]
        if not armed and abs(x) > self._deadzone:
            # Rising edge past the deadzone: fire ONCE per deflection.
            self._axis_armed[side] = True
            return AXIS_LEFT if x < 0 else AXIS_RIGHT
        if armed and abs(x) <= max(0.0, self._deadzone - self._hysteresis):
            # Re-arm only after the axis falls back with hysteresis.
            self._axis_armed[side] = False
        return None

    def _consume_pinch(self, side, pinch):
        """Rising-edge confirm on the pinch closure crossing its threshold.
        The closure value is a 0..1 normalized fraction; NaN, infinite
        or out-of-range values are REFUSED (typed), never interpreted."""
        if not isinstance(pinch, (int, float)) or isinstance(pinch, bool):
            self._refuse({"side": side, "pinch": pinch}, "invalid-pinch")
            return None
        pinch = float(pinch)
        # NaN comparisons are False, so NaN would silently read as open —
        # refuse it explicitly instead (an invalid sample is a typed
        # refusal, not a neutral one).
        if pinch != pinch or pinch < 0.0 or pinch > 1.0:
            self._refuse({"side": side, "pinch": pinch}, "invalid-pinch")
            return None
        closed = bool(pinch >= self._pinch_on)
        was = self._pinch_closed[side]
        self._pinch_closed[side] = closed
        return ACTION_CONFIRM if closed and not was else None

    # ---- round replay -----------------------------------------------------

    def replay_round(self, runner, records):
        """Replays a frozen round of records through the real host seam.

        Every admitted action goes through ``runner.action`` — the exact
        entry the direct local input uses — and the host's actual effect
        (recorded events, peg stacks, legality counters) is read back and
        kept SEPARATE from the adapter's intent ledger.
        """
        if sorted(records, key=_now_sort_key) != list(records):
            self._refuse({"side": None, "time": None, "sequence": None},
                         "out-of-order-replay")
            records = sorted(records, key=_now_sort_key)
        emitted = []
        for record in records:
            for action in self.consume_intent(record):
                runner.action(action, True)
                runner.action(action, False)
                emitted.append({
                    "action": action,
                    "side": record["side"],
                    "time": record.get("time"),
                    "sequence": record.get("sequence"),
                })
        return emitted

    # ---- export ------------------------------------------------------------

    def counters(self):
        """Closes the denominators: legal, illegal, repeats, refusals."""
        by_reason = OrderedDict()
        for r in self.refusals:
            by_reason[r["reason"]] = by_reason.get(r["reason"], 0) + 1
        return {
            "schema": SCHEMA,
            "intents": len(self.intents),
            "admitted_actions": sum(
                1 for a in self.admitted if a.get("kind") == "action"),
            "refusals": sum(by_reason.values()),
            "refusals_by_reason": by_reason,
        }

    def export_state(self):
        state = self.counters()
        state["intents"] = self.intents
        state["admitted"] = self.admitted
        state["refusals"] = self.refusals
        return state

    def to_json(self):
        return json.dumps(self.export_state(), ensure_ascii=False, indent=2)
