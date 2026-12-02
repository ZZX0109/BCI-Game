"""GLM-H17-101: bimanual hand adapter tests for the Qt Hanoi task.

Two frozen 3-disc rounds over the SAME real QML software entry:
  1. direct GamepadLite-style actions (the pre-existing local path),
  2. the SAME logical round through the bimanual HanoiHandAdapter
     (deadzone/hysteresis axis edges + pinch-rise confirm),
compared step by step (peg stacks, held disc, legality, finish).

Edge families from the frozen spec: deadzone/hysteresis, one confirm per
pinch, repeat/duplicate sequences, wrong-hand role theft, tracking loss,
bimanual swap, illegal placements, empty pole, post-finish input,
unauthorized/stale input silence.

Run from the repo root (spec reproduce command):
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \\
        python -B -m unittest tests.virtual_hand.test_qt_hanoi_hand
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.virtual_hand.qt_hanoi_hand import (  # noqa: E402
    ACTION_CONFIRM, AXIS_LEFT, AXIS_RIGHT, HanoiHandAdapter, ROLE_CONFIRMER,
    ROLE_MOVER,
)

GAME_ID = "hanoi"


def mover_record(side, axis_x, t, seq, epoch=7, *, pinch=None, valid=True,
                 authorized=True, source="bci-hand"):
    return {
        "side": side, "axis": [axis_x, 0.0], "pinch": pinch,
        "time": t, "sequence": seq, "source_epoch": epoch,
        "source": source, "valid": valid, "authorized": authorized,
    }


def neutral_record(side, t, seq, epoch=7, *, valid=True, authorized=True):
    """A neutral (re-arming) mover record: axis inside the deadzone."""
    return {
        "side": side, "axis": [0.0, 0.0], "pinch": None,
        "time": t, "sequence": seq, "source_epoch": epoch,
        "source": "bci-hand", "valid": valid, "authorized": authorized,
    }


def confirmer_record(side, pinch, t, seq, epoch=7, *, valid=True,
                     authorized=True, source="bci-hand"):
    return {
        "side": side, "axis": None, "pinch": pinch,
        "time": t, "sequence": seq, "source_epoch": epoch,
        "source": source, "valid": valid, "authorized": authorized,
    }


def setup_adapter():
    adapter = HanoiHandAdapter()
    # Bimanual roles: LEFT hand moves focus, RIGHT hand confirms.
    adapter.assign_role("left", ROLE_MOVER)
    adapter.assign_role("right", ROLE_CONFIRMER)
    return adapter


# The frozen 3-disc 7-move solution (start peg 0, goal peg 2). Focus travel
# between moves is free; pick happens at the SOURCE pole, place at the DEST.
SOLUTION = [(0, 1), (0, 2), (1, 2), (0, 1), (2, 0), (2, 1), (0, 2)]


def direct_actions():
    """Direct action script: free travel + pick at src + place at dest."""
    actions = []

    def walk(focus, dst):
        d = (dst - focus) % 3
        if d == 2:
            d = -1
        for _ in range(abs(d)):
            actions.append(AXIS_RIGHT if d > 0 else AXIS_LEFT)
        return dst

    focus = 0
    for src, dst in SOLUTION:
        focus = walk(focus, src)
        actions.append(ACTION_CONFIRM)   # pick
        focus = walk(focus, dst)
        actions.append(ACTION_CONFIRM)   # place
    return actions


class AdapterUnitTests(unittest.TestCase):
    """Pure unit families: deadzone, hysteresis, pinch, gates."""

    def setUp(self):
        self.adapter = setup_adapter()

    def test_deadzone_and_hysteresis_edges(self):
        # Neutral zone: no edge.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.0, 1.0, 1)))
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.30, 1.1, 2)))  # exactly at deadzone: neutral
        # Past the deadzone: ONE left edge.
        self.assertEqual([AXIS_LEFT], self.adapter.consume_intent(
            mover_record("left", -0.8, 1.2, 3)))
        # Holding deflected: no re-fire.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", -0.9, 1.3, 4)))
        # Hysteresis: small release inside [deadzone-h, deadzone] stays armed.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", -0.20, 1.4, 5)))
        # Back past the hysteresis re-arms; a new deflection fires again.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", -0.10, 1.5, 6)))
        self.assertEqual([AXIS_LEFT], self.adapter.consume_intent(
            mover_record("left", -0.8, 1.6, 7)))

    def test_right_direction_edge(self):
        self.assertEqual([AXIS_RIGHT], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.0, 1)))
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.1, 2)))
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.10, 1.2, 3)))
        self.assertEqual([AXIS_RIGHT], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.3, 4)))

    def test_one_confirm_per_pinch_closure(self):
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("right", 0.2, 1.0, 1)))
        self.assertEqual([ACTION_CONFIRM], self.adapter.consume_intent(
            confirmer_record("right", 0.9, 1.1, 2)))   # rising edge
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("right", 0.95, 1.2, 3)))  # sustained: no re-fire
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("right", 0.3, 1.3, 4)))   # release
        self.assertEqual([ACTION_CONFIRM], self.adapter.consume_intent(
            confirmer_record("right", 0.9, 1.4, 5)))   # next closure confirms

    def test_wrong_hand_role_theft_refused(self):
        # The CONFIRMER's axis must not move focus...
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("right", 0.9, 1.0, 1)))
        # ...and the MOVER's pinch must not confirm.
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("left", 0.9, 1.1, 2)))
        reasons = {r["reason"] for r in self.adapter.refusals}
        self.assertIn("wrong-role-axis", reasons)
        self.assertIn("wrong-role-pinch", reasons)
        self.assertEqual([], [a for a in self.adapter.admitted
                              if a.get("kind") == "action"])

    def test_tracking_loss_and_unauthorized_silence(self):
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.0, 1, valid=False)))
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.1, 2, authorized=False)))
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("right", 0.9, 1.2, 3, authorized=False)))
        self.assertEqual(3, len(self.adapter.refusals))
        self.assertEqual(0, self.adapter.counters()["admitted_actions"])

    def test_stale_epoch_and_duplicate_sequence_refused(self):
        self.assertEqual([AXIS_RIGHT], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.0, 5, epoch=3)))
        # Older epoch than the watermark: stale.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", -0.9, 1.1, 9, epoch=2)))
        # Same epoch, non-increasing sequence: stale.
        self.assertEqual([], self.adapter.consume_intent(
            mover_record("left", 0.9, 1.2, 5, epoch=3)))
        self.assertIn("stale-epoch", {r["reason"] for r in self.adapter.refusals})
        self.assertIn("stale-sequence", {r["reason"] for r in self.adapter.refusals})

    def test_bimanual_swap_never_steals_confirm(self):
        # Re-role the left hand to confirmer: its pinch now confirms, but
        # the right hand's pinch is still the only other confirm channel —
        # a swapped hand cannot drive BOTH channels in one record.
        self.adapter.assign_role("right", None)
        self.adapter.assign_role("left", ROLE_CONFIRMER)
        self.assertEqual([ACTION_CONFIRM], self.adapter.consume_intent(
            confirmer_record("left", 0.9, 1.0, 1)))
        # The right hand keeps NO role: its pinch is refused.
        self.assertEqual([], self.adapter.consume_intent(
            confirmer_record("right", 0.9, 1.1, 2)))
        self.assertIn("wrong-role-pinch", {r["reason"] for r in self.adapter.refusals})


try:
    from tools.fake_host import Runner  # real PySide6 + QML stack

    class HanoiReplayRoundTests(unittest.TestCase):
        """A/B: direct actions vs bimanual adapter on the real QML entry."""

        @classmethod
        def setUpClass(cls):
            cls.runner_a = Runner(GAME_ID, REPO_ROOT)
            cls.runner_a.boot()
            cls.runner_b = Runner(GAME_ID, REPO_ROOT)
            cls.runner_b.boot()

        @classmethod
        def tearDownClass(cls):
            for runner in (cls.runner_a, cls.runner_b):
                runner.close()

        def _boot_round(self, runner):
            runner.boot()
            runner.start()
            # Determinism: the started→startSession signal delivery is not
            # guaranteed to have run by the time we drive actions (observed
            # flaky under unittest's argv). fake_host documents call() as
            # the test-state setup seam; startSession is idempotent.
            if not runner.get("sessionStarted"):
                runner.call("startSession")
            runner.pump_until(
                lambda: runner.get("sessionStarted")
                and runner.get("phase") == "preview",
                what="goal preview")
            runner.set("inputSource", "bci")   # BCI source: up/down bypass off
            runner.idle(0.05)
            # goal preview → round 1 (the confirm action lands on
            # confirmPreview while phase == "preview")
            runner.action("confirm", True)
            runner.action("confirm", False)
            runner.pump_until(
                lambda: runner.get("phase") == "select",
                what="round select phase")
            runner.idle(0.05)

        def _direct_round(self, runner):
            """The pre-existing local path: the 7-move solution."""
            for name in direct_actions():
                runner.action(name, True)
                runner.action(name, False)
            return runner

        def test_direct_vs_bimanual_step_by_step_parity(self):
            a, b = self.runner_a, self.runner_b
            self._boot_round(a)
            self._direct_round(a)
            self.assertEqual(7, a.get("moves"),
                             "direct path must complete the 7-move solution")
            self.assertEqual(0, a.get("illegal"))

            self._boot_round(b)
            adapter = setup_adapter()
            # Bimanual script: the SAME action order as the direct script,
            # generated from SOLUTION; mover edges are interleaved with
            # neutral re-arm records and every confirm is a pinch close +
            # open pair (one confirm per closure — sustained pinch never
            # re-fires).
            script = []
            t = 2.0
            seq = 1

            def walk_record(focus, dst):
                nonlocal t, seq
                d = (dst - focus) % 3
                if d == 2:
                    d = -1
                for _ in range(abs(d)):
                    script.append(mover_record(
                        "left", 0.9 if d > 0 else -0.9, t, seq))
                    seq += 1
                    t += 0.1
                    script.append(neutral_record("left", t, seq))
                    seq += 1
                    t += 0.1
                return dst

            focus = 0
            for src, dst in SOLUTION:
                focus = walk_record(focus, src)
                script.append(confirmer_record("right", 0.9, t, seq))
                seq += 1
                t += 0.1
                script.append(confirmer_record("right", 0.2, t, seq))
                seq += 1
                t += 0.1
                focus = walk_record(focus, dst)
                script.append(confirmer_record("right", 0.9, t, seq))
                seq += 1
                t += 0.1
                script.append(confirmer_record("right", 0.2, t, seq))
                seq += 1
                t += 0.1
            emitted = adapter.replay_round(b, script)

            # The adapter must have produced exactly the direct action list.
            self.assertEqual(direct_actions(), [e["action"] for e in emitted],
                             "bimanual adapter must emit the same action list")

            # Game-truth parity: same counters and event families.
            for prop in ("moves", "illegal", "emptyPicks", "heldDisc"):
                self.assertEqual(a.get(prop), b.get(prop), prop)
            names_a = [n for _, n, _ in a.game.events if n.startswith("hanoi.")]
            names_b = [n for _, n, _ in b.game.events if n.startswith("hanoi.")]
            self.assertEqual(names_a, names_b,
                             "direct and bimanual rounds must record the same "
                             "event families in the same order")
            self.assertEqual(7, b.get("moves"),
                             "bimanual path must complete the same solution")

        def test_unauthorized_and_stale_records_produce_zero_actions(self):
            # A FRESH runner: the class runners carry finished-session state
            # from the parity test (dispatchHostAction ignores input after
            # sessionFinished).
            runner = Runner(GAME_ID, REPO_ROOT)
            runner.boot()
            try:
                self._zero_actions_on(runner)
            finally:
                runner.close()

        def _zero_actions_on(self, runner):
            self._boot_round(runner)
            adapter = setup_adapter()
            before = runner.get("moves")
            focus_before = runner.get("focusPole")

            # First ADMIT one legal edge so the epoch/sequence watermark is
            # live (a refusal does not advance it). An axis edge moves the
            # FOCUS; moves only increment on a place.
            legal = [mover_record("left", 0.9, 2.0, 5, epoch=7)]
            adapter.replay_round(runner, legal)
            self.assertEqual((focus_before + 1) % 3, runner.get("focusPole"),
                             "the legal edge must move the focus")
            stale = [
                # older epoch than the watermark
                mover_record("left", -0.9, 2.1, 9, epoch=3),
                # same epoch, non-increasing sequence
                mover_record("left", -0.9, 2.2, 5, epoch=7),
                # tracking lost
                mover_record("left", -0.9, 2.3, 6, epoch=7, valid=False),
                # unauthorized
                mover_record("left", -0.9, 2.4, 7, epoch=7, authorized=False),
            ]
            emitted = adapter.replay_round(runner, stale)
            self.assertEqual([], emitted)
            self.assertEqual(before, runner.get("moves"),
                             "refused input must produce ZERO moves")
            self.assertEqual(4, adapter.counters()["refusals"])

except ImportError:  # pragma: no cover - environment without PySide6
    Runner = None



class TestR2EpochAndRangeGates(unittest.TestCase):
    """r2 (hb-20261202-1814): range-refusal + per-epoch edge freeze."""

    def _authorized(self, side, epoch, seq, pinch=None, axis=None, time=0.0):
        rec = {"side": side, "source_epoch": epoch, "sequence": seq,
               "authorized": True, "valid": True, "time": time + seq * 0.01}
        if pinch is not None:
            rec["pinch"] = pinch
        if axis is not None:
            rec["axis"] = axis
        return rec

    def test_pinch_out_of_range_is_refused_not_confirmed(self):
        a = HanoiHandAdapter()
        a.assign_role("left", "confirmer")
        acts = a.consume_intent(self._authorized("left", 1, 1, pinch=1.5))
        self.assertEqual(acts, [], "pinch=1.5 must not confirm")
        self.assertEqual(a.refusals[-1]["reason"], "invalid-pinch")
        acts = a.consume_intent(self._authorized("left", 1, 2, pinch=float("nan")))
        self.assertEqual(acts, [], "NaN pinch must not confirm")
        self.assertEqual(a.refusals[-1]["reason"], "invalid-pinch")

    def test_new_epoch_requires_open_then_close_to_confirm(self):
        a = HanoiHandAdapter()
        a.assign_role("left", "confirmer")
        # Epoch 1: close -> confirm.
        acts = a.consume_intent(self._authorized("left", 1, 1, pinch=0.9))
        self.assertEqual(acts, [ACTION_CONFIRM])
        # Epoch 2 begins while the pinch is STILL CLOSED: the closed
        # state must NOT carry over — no confirm on the first sample.
        acts = a.consume_intent(self._authorized("left", 2, 1, pinch=0.9))
        self.assertEqual(acts, [], "a carried-over closed pinch must not arm epoch 2")
        # Open, then re-close: now epoch 2 confirms.
        acts = a.consume_intent(self._authorized("left", 2, 2, pinch=0.1))
        self.assertEqual(acts, [])
        acts = a.consume_intent(self._authorized("left", 2, 3, pinch=0.9))
        self.assertEqual(acts, [ACTION_CONFIRM], "open->close in epoch 2 confirms")

    def test_axis_out_of_range_is_refused(self):
        a = HanoiHandAdapter()
        a.assign_role("left", "mover")
        acts = a.consume_intent(self._authorized("left", 1, 1, axis=(float("nan"), 0.0)))
        self.assertEqual(acts, [], "NaN axis must not move")
        self.assertEqual(a.refusals[-1]["reason"], "invalid-axis")
        acts = a.consume_intent(self._authorized("left", 1, 2, axis=(1.7, 0.0)))
        self.assertEqual(acts, [], "out-of-range axis must not move")
        self.assertEqual(a.refusals[-1]["reason"], "invalid-axis")

if __name__ == "__main__":
    unittest.main()
