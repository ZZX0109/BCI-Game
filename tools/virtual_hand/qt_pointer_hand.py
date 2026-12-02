"""GLM-H17-103: fingertip pointing, dwell and target selection adapter.

Converts versioned normalized fingertip records into the host's REAL
software entries:

- ``Runner.pointer(x, y)`` — the canvas-coordinate pointer stream the
  QML tasks already consume (pointer/Main.qml forwardPointer, target/
  pursuit handlePointer);
- ``Runner.action("confirm")`` — the existing discrete confirm edge
  (target/Main.qml Connections.onAction → requestShot("host_action")).

The adapter owns ONLY the input contract:
  * normalized (0..1, 0..1) fingertip points are scaled by the live host
    canvas size (game.width/height) — recomputable to within 1 px across
    canvas sizes;
  * a confirm fires ONCE per continuous valid dwell inside a target:
    entering the target arms it, leaving it, a segment change (new epoch)
    or a pause cancels the dwell; continuing to sit inside the target
    never re-fires;
  * pursuit is trajectory-only: no confirm is ever injected there by the
    adapter (the caller just does not feed confirm records, and the
    adapter marks the mode so a stray confirm record is refused).
  * invalid, non-finite, unauthorized, tracking-lost and stale-epoch
    records produce ZERO output.

Pure software: synthetic + authorized replay only (spec permissions).
"""

from __future__ import annotations

import json
import math

SCHEMA = "neuralife.virtual-hand.pointer-hand/1.0.0"

MODE_TARGET = "target"      # dwell confirms allowed
ACTION_CONFIRM = "confirm"  # the confirm name in the host action alphabet
MODE_PURSUIT = "pursuit"    # trajectory only — confirm records refused


class PointerHandAdapter:
    def __init__(self, *, dwell_required_samples: int = 3,
                 confirm_cooldown_s: float = 0.15):
        if dwell_required_samples < 1:
            raise ValueError("dwell_required_samples must be >= 1")
        if confirm_cooldown_s < 0:
            raise ValueError("confirm cooldown must be non-negative")
        self._dwell_needed = int(dwell_required_samples)
        self._cooldown = float(confirm_cooldown_s)
        self.reset()

    def reset(self):
        """Clears adapter dwell edges (host rules are not ours to clear)."""
        self._mode = None
        self._canvas = None            # (w, h) of the live host feed
        self._epoch_watermark = 0
        self._sequence_watermark = 0
        self._dwell_side = None        # side currently dwelling
        self._dwell_zone = None        # zone id of the current dwell
        self._dwell_epoch = None       # source epoch the dwell started in
        self._dwell_samples = 0
        self._dwell_fired = False      # one confirm per continuous dwell
        self._last_confirm_time = None
        self.intents = []
        self.admitted = []             # pointer feed + confirm edges
        self.refusals = []

    # ---- gates ----------------------------------------------------------

    def _refuse(self, record, reason):
        self.refusals.append({
            "reason": reason,
            "side": record.get("side"),
            "time": record.get("time"),
            "sequence": record.get("sequence"),
            "epoch": record.get("source_epoch"),
        })

    @staticmethod
    def _finite(v):
        return isinstance(v, (int, float)) and math.isfinite(v)

    def _check_common(self, record):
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

    # ---- mode / canvas binding -------------------------------------------

    def bind_mode(self, mode):
        """Opts the adapter into a sub-entry ('target' or 'pursuit')."""
        if mode not in (MODE_TARGET, MODE_PURSUIT):
            raise ValueError("mode must be 'target' or 'pursuit'")
        self._mode = mode

    def bind_canvas(self, width, height):
        """Binds the LIVE host canvas size used for the 1 px mapping."""
        if not (isinstance(width, (int, float)) and width > 0
                and isinstance(height, (int, float)) and height > 0):
            raise ValueError("canvas size must be positive")
        self._canvas = (float(width), float(height))

    # ---- core consumption ---------------------------------------------------

    def consume_fingertip(self, record):
        """Consumes one versioned fingertip record.

        Returns (pointer_payload_or_None, confirm_or_None). The pointer
        payload is the canvas-coordinate dict the caller feeds to
        ``Runner.pointer``; confirm is the string "confirm" when a dwell
        completes on this record.
        """
        reason = self._check_common(record)
        if reason:
            self._refuse(record, reason)
            # r2 (hb-20261202-1914): a refused record (invalid, tracking
            # lost, stale) is a GAP in the pointer stream — an armed dwell
            # must NOT be bridged across it. Cancel; the target must be
            # re-entered and the dwell re-established after the gap.
            self._cancel_dwell("stream-gap:" + reason)
            return None, None

        if self._mode is None:
            self._refuse(record, "mode-not-bound")
            return None, None
        if self._canvas is None:
            self._refuse(record, "canvas-not-bound")
            return None, None

        point = record.get("point")
        if (not isinstance(point, (list, tuple)) or len(point) != 2
                or not all(self._finite(v) for v in point)):
            self._refuse(record, "non-finite-point")
            return None, None
        nx, ny = float(point[0]), float(point[1])
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            self._refuse(record, "out-of-range-point")
            return None, None

        w, h = self._canvas
        payload = {
            "x": round(nx * w, 6),
            "y": round(ny * h, 6),
            "side": record["side"],
            "time": record.get("time"),
            "sequence": record.get("sequence"),
            "epoch": record.get("source_epoch"),
        }
        self.admitted.append({"kind": "pointer", **payload})

        confirm = self._dwell_check(record, payload)
        self.intents.append(dict(record))
        self._commit_order(record)
        return payload, confirm

    def _dwell_check(self, record, payload):
        """One confirm per continuous dwell inside the SAME target zone."""
        if self._mode != MODE_TARGET:
            return None  # pursuit: trajectory only, no confirm injection

        zone = record.get("target_zone")
        inside = bool(zone)
        time_s = record.get("time", 0.0)
        epoch = record.get("source_epoch", 0)

        # A pause cancels any armed dwell (the host refuses shots there).
        if record.get("paused"):
            self._cancel_dwell("pause")
            return None

        if not inside:
            if self._dwell_side is not None:
                self._cancel_dwell("left-target")
            return None

        # Inside a target: same-zone AND same-session continuity required.
        # A segment change (new source epoch) cancels the old session's
        # partial stay — a fresh session must re-establish the dwell.
        if (self._dwell_side is not None and self._dwell_epoch is not None
                and epoch > self._dwell_epoch):
            self._cancel_dwell('segment-change')
        # r2: continuation requires the SAME HAND as the enter — a
        # hand swap inside one target starts a fresh dwell, never a
        # continuation of the other hand's stay.
        if (self._dwell_side is not None and self._dwell_side != record["side"]):
            self._cancel_dwell("hand-swap")
        if self._dwell_side is None or self._dwell_zone != zone:
            # Entering (or re-entering after a cancel) — restart dwell.
            self._dwell_side = record["side"]
            self._dwell_zone = zone
            self._dwell_epoch = epoch
            self._dwell_samples = 1
            self._dwell_fired = False
            self.admitted.append({"kind": "dwell_start", "zone": zone,
                                  "side": record["side"]})
            return None

        # Continuation: a segment change (epoch bump) cancels rather than
        # confirms — a fresh source session must re-establish the dwell.
        if self._dwell_fired:
            self.admitted.append({"kind": "dwell_continue", "zone": zone})
            return None  # still inside after firing: never re-fire

        self._dwell_samples += 1
        self.admitted.append({"kind": "dwell_sample", "zone": zone,
                              "samples": self._dwell_samples})
        if self._dwell_samples >= self._dwell_needed:
            if (self._last_confirm_time is not None
                    and time_s - self._last_confirm_time < self._cooldown):
                self.admitted.append({"kind": "dwell_cooldown", "zone": zone})
                return None
            self._dwell_fired = True
            self._last_confirm_time = time_s
            self.admitted.append({"kind": "confirm", "zone": zone,
                                  "time": time_s})
            return ACTION_CONFIRM
        return None

    def _cancel_dwell(self, reason):
        if self._dwell_side is not None:
            self.admitted.append({"kind": "dwell_cancel", "reason": reason,
                                  "side": self._dwell_side})
        self._dwell_side = None
        self._dwell_zone = None
        self._dwell_epoch = None
        self._dwell_samples = 0
        self._dwell_fired = False

    # ---- round replay ----------------------------------------------------------

    def replay_pointer(self, runner, records):
        """Replays records through the real Runner.pointer/action seams.

        Returns the emitted transcript: every pointer payload (fed via
        ``runner.pointer``) and every confirm (via ``runner.action``),
        paired with the record ids so QML results can be correlated.
        """
        transcript = []
        for record in sorted(
                records,
                key=lambda r: (r.get("source_epoch", 0), r.get("sequence", 0))):
            payload, confirm = self.consume_fingertip(record)
            if payload is not None:
                runner.pointer(payload["x"], payload["y"])
                transcript.append({"kind": "pointer", **payload})
            if confirm is not None:
                runner.action(confirm, True)
                runner.action(confirm, False)
                transcript.append({
                    "kind": "confirm", "zone": record.get("target_zone"),
                    "time": record.get("time"),
                    "sequence": record.get("sequence"),
                })
        return transcript

    # ---- export --------------------------------------------------------------

    def counters(self):
        by_reason = {}
        for r in self.refusals:
            by_reason[r["reason"]] = by_reason.get(r["reason"], 0) + 1
        kinds = {}
        for a in self.admitted:
            kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
        return {
            "schema": SCHEMA,
            "admitted_pointer": kinds.get("pointer", 0),
            "confirms": kinds.get("confirm", 0),
            "dwell_cancels": kinds.get("dwell_cancel", 0),
            "refusals": sum(by_reason.values()),
            "refusals_by_reason": by_reason,
        }

    def to_json(self):
        return json.dumps({
            "schema": SCHEMA,
            "counters": self.counters(),
            "refusals": self.refusals,
        }, ensure_ascii=False, indent=2)
