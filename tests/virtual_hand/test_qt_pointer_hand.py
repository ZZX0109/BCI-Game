"""GLM-H17-103: fingertip pointing/dwell/selection adapter tests.

Real-software A/B over the PySide6 fake host:
  * coordinate mapping recomputable to 1 px across TWO canvas sizes;
  * one confirm per continuous dwell inside a target; sustained dwell,
    exit, segment change and pause produce ZERO extra confirms;
  * pursuit is trajectory-only (no confirm injection);
  * invalid/non-finite/unauthorized/stale input → zero output.

Run from the repo root (spec reproduce command):
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \\
        python -B -m unittest tests.virtual_hand.test_qt_pointer_hand
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.virtual_hand.qt_pointer_hand import (  # noqa: E402
    ACTION_CONFIRM, MODE_PURSUIT, MODE_TARGET, PointerHandAdapter,
)

GAME_TARGET = "target"
GAME_PURSUIT = "pursuit"


def tip(side, x, y, t, seq, epoch=9, *, zone=None, valid=True,
        authorized=True, paused=False):
    return {
        "side": side, "point": [x, y], "target_zone": zone,
        "time": t, "sequence": seq, "source_epoch": epoch,
        "source": "bci-hand", "valid": valid, "authorized": authorized,
        "paused": paused,
    }


def target_adapter():
    a = PointerHandAdapter(dwell_required_samples=3)
    a.bind_mode(MODE_TARGET)
    a.bind_canvas(1000, 700)
    return a


class MappingTests(unittest.TestCase):
    """Normalized → canvas mapping recomputable within 1 px."""

    def test_mapping_within_1px_two_canvas_sizes(self):
        for (w, h) in ((1000, 700), (1280, 720)):
            adapter = PointerHandAdapter()
            adapter.bind_mode(MODE_TARGET)
            adapter.bind_canvas(w, h)
            payload, _ = adapter.consume_fingertip(
                tip("left", 0.25, 0.5, 1.0, 1))
            self.assertIsNotNone(payload)
            self.assertLessEqual(abs(payload["x"] - 0.25 * w), 1.0, "x")
            self.assertLessEqual(abs(payload["y"] - 0.5 * h), 1.0, "y")

    def test_mapping_on_second_size_without_cross_contamination(self):
        adapter = target_adapter()
        p1, _ = adapter.consume_fingertip(tip("left", 0.5, 0.5, 1.0, 1))
        self.assertEqual((500.0, 350.0), (p1["x"], p1["y"]))
        # Re-bind the canvas mid-session (a resize): the next record maps
        # against the NEW size.
        adapter.bind_canvas(1280, 720)
        p2, _ = adapter.consume_fingertip(tip("left", 0.5, 0.5, 1.1, 2))
        self.assertEqual((640.0, 360.0), (p2["x"], p2["y"]))


class DwellTests(unittest.TestCase):
    """Dwell lifecycle: one confirm, cancels, two stays separated."""

    def setUp(self):
        self.adapter = target_adapter()

    def test_one_confirm_per_continuous_dwell(self):
        _, c1 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.0, 1, zone="T1"))
        self.assertIsNone(c1)  # sample 1
        _, c2 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 2, zone="T1"))
        self.assertIsNone(c2)  # sample 2
        _, c3 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 3, zone="T1"))
        self.assertEqual(ACTION_CONFIRM, c3)  # dwell completed
        # Continuing to sit inside: never re-fires.
        _, c4 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.3, 4, zone="T1"))
        self.assertIsNone(c4)
        _, c5 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.4, 5, zone="T1"))
        self.assertIsNone(c5)
        confirms = [a for a in self.adapter.admitted if a["kind"] == "confirm"]
        self.assertEqual(1, len(confirms))

    def test_exit_cancels_then_two_stays_are_separate(self):
        # First dwell COMPLETES: three samples inside T1.
        _, c1 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.0, 1, zone="T1"))
        _, c2 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 2, zone="T1"))
        self.assertIsNone(c1) and self.assertIsNone(c2)
        _, cfire = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 3, zone="T1"))
        self.assertEqual(ACTION_CONFIRM, cfire)

        # Exit the target: the (fired) dwell tears down with a cancel.
        self.adapter.consume_fingertip(tip("left", 0.9, 0.1, 1.3, 4, zone=None))
        cancels = [a for a in self.adapter.admitted
                   if a["kind"] == "dwell_cancel"]
        self.assertEqual(1, len(cancels))

        # Re-enter T1: a full new dwell is required; the two stays are
        # independent confirm stories.
        _, c3 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 2.0, 5, zone="T1"))
        _, c4 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 2.1, 6, zone="T1"))
        self.assertIsNone(c3)
        _, c5 = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 2.2, 7, zone="T1"))
        self.assertEqual(ACTION_CONFIRM, c5)
        confirms = [a for a in self.adapter.admitted if a["kind"] == "confirm"]
        self.assertEqual(2, len(confirms), "two independent dwells, two confirms")

    def test_pause_cancels_dwell(self):
        self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.0, 1, zone="T1"))
        self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 2, zone="T1"))
        # Pause record: the dwell must cancel, not confirm.
        _, c = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 3, zone="T1", paused=True))
        self.assertIsNone(c)
        cancels = [a for a in self.adapter.admitted
                   if a["kind"] == "dwell_cancel"]
        self.assertEqual(1, len(cancels))
        self.assertEqual("pause", cancels[0]["reason"])

    def test_segment_change_restarts_dwell(self):
        self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.0, 1, zone="T1", epoch=9))
        self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 2, zone="T1", epoch=9))
        # A new source epoch mid-dwell: the fresh session re-establishes
        # the dwell (old session's partial stay does not confirm).
        _, c = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 3, zone="T1", epoch=10))
        self.assertIsNone(c)
        cancels = [a for a in self.adapter.admitted
                   if a["kind"] == "dwell_cancel"]
        self.assertEqual(1, len(cancels))


class PursuitTests(unittest.TestCase):
    """pursuit: trajectory-only; confirm records are refused."""

    def setUp(self):
        self.adapter = PointerHandAdapter()
        self.adapter.bind_mode(MODE_PURSUIT)
        self.adapter.bind_canvas(1000, 700)

    def test_pursuit_streams_points_and_never_confirms(self):
        for seq in range(1, 6):
            payload, confirm = self.adapter.consume_fingertip(
                tip("left", 0.1 * seq, 0.5, 1.0 + 0.1 * seq, seq, zone="Z"))
            self.assertIsNotNone(payload)
            self.assertIsNone(confirm, "pursuit must never confirm")
        self.assertEqual(5, self.adapter.counters()["admitted_pointer"])
        self.assertEqual(0, self.adapter.counters()["confirms"])

    def test_pursuit_confirm_record_is_refused(self):
        # Even a well-formed target-style record is refused on pursuit: no
        # dwell machinery exists there.
        self.adapter.consume_fingertip(tip("left", 0.5, 0.5, 1.0, 1, zone="Z"))
        self.adapter.consume_fingertip(tip("left", 0.5, 0.5, 1.1, 2, zone="Z"))
        _, c = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 3, zone="Z"))
        self.assertIsNone(c)
        self.assertEqual(0, self.adapter.counters()["confirms"])


class GateTests(unittest.TestCase):
    """Non-finite, unauthorized, stale and invalid → zero output."""

    def setUp(self):
        self.adapter = target_adapter()

    def test_non_finite_and_out_of_range_refused(self):
        for point in ([float("nan"), 0.5], [0.5, float("inf")],
                      [1.5, 0.5], [-0.1, 0.5]):
            payload, confirm = self.adapter.consume_fingertip(
                tip("left", point[0], point[1], 1.0, 1, zone="T1"))
            self.assertIsNone(payload)
            self.assertIsNone(confirm)
        self.assertEqual(4, self.adapter.counters()["refusals"])
        self.assertEqual(0, self.adapter.counters()["admitted_pointer"])

    def test_unauthorized_and_tracking_lost_refused(self):
        payload, _ = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.0, 1, authorized=False))
        self.assertIsNone(payload)
        payload, _ = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 2, valid=False))
        self.assertIsNone(payload)
        self.assertEqual(2, self.adapter.counters()["refusals"])

    def test_stale_epoch_and_sequence_refused(self):
        self.adapter.consume_fingertip(tip("left", 0.5, 0.5, 1.0, 5, epoch=9))
        payload, _ = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.1, 5, epoch=9))   # duplicate sequence
        self.assertIsNone(payload)
        payload, _ = self.adapter.consume_fingertip(
            tip("left", 0.5, 0.5, 1.2, 9, epoch=3))   # stale epoch
        self.assertIsNone(payload)
        reasons = {r["reason"] for r in self.adapter.refusals}
        self.assertIn("stale-sequence", reasons)
        self.assertIn("stale-epoch", reasons)


try:
    from tools.fake_host import Runner  # real PySide6 + QML stack

    class RealHostReplayTests(unittest.TestCase):
        """Real QML loads: target (dwell→confirm→shot) and pursuit."""

        @classmethod
        def setUpClass(cls):
            # BCI source must be set at CONSTRUCTION (set_input_source
            # emits inputSourceChanged; a post-hoc root property write does
            # not survive the QML's derived inputSource binding).
            cls.runner_target = Runner(GAME_TARGET, REPO_ROOT,
                                       input_source="bci")
            cls.runner_target.boot()
            cls.runner_pursuit = Runner(GAME_PURSUIT, REPO_ROOT,
                                        input_source="bci")
            cls.runner_pursuit.boot()

        @classmethod
        def tearDownClass(cls):
            for r in (cls.runner_target, cls.runner_pursuit):
                r.close()

        def _boot(self, runner):
            runner.start()
            runner.idle(0.05)
            if not runner.get("sessionStarted"):
                runner.call("startSession")
            runner.idle(0.05)

        def test_target_dwell_confirm_hits_shot(self):
            runner = self.runner_target
            self._boot(runner)
            adapter = PointerHandAdapter(dwell_required_samples=2)
            adapter.bind_mode(MODE_TARGET)
            # The host canvas as the QML reads it:
            adapter.bind_canvas(
                runner.game.width or 1000, runner.game.height or 700)

            # Choose a target center from the FIRST visible trial (seed 42,
            # static_accuracy: trial 1 is deterministic). The scene-local
            # target maps to the ROOT canvas as sceneInset + x (the QML's
            # handlePointer then runs sceneRect.mapFromItem(root, ...) on
            # the normalized feed).
            runner.pump_until(lambda: runner.get("phase") == "target_visible",
                              what="first target visible")
            tx = runner.get("targetSceneX")
            ty = runner.get("targetSceneY")
            self.assertIsNotNone(tx)
            w = runner.game.width or 1000
            h = runner.game.height or 700
            # r3 (hb-20261202-2020): EXACT geometry from the QML itself —
            # viewportGeometry() carries pixelsPerLogicalUnit, so the root
            # point of a scene-local target is sceneInset + tx*ppu (the
            # sceneRect is scaled by logicalScale). The r2 hand-added
            # sceneInset+tx skipped that factor and left a 15.6 px residual.
            geo_raw = runner.eval_js("JSON.stringify(viewportGeometry())")
            geo = json.loads(geo_raw) if isinstance(geo_raw, str) else geo_raw
            self.assertTrue(geo, "QML must expose viewportGeometry()")
            ppu = geo["pixelsPerLogicalUnit"]
            cx = geo["x"] + tx * ppu
            cy = geo["y"] + ty * ppu
            nx, ny = cx / w, cy / h

            script = [
                tip("right", nx, ny, 2.0, 1, zone="aim"),
                tip("right", nx, ny, 2.1, 2, zone="aim"),
            ]

            # r3: the readback RESIDUAL is asserted <= 1 px: the aim the QML
            # actually holds (scene-local) vs our target scene point.
            def _residual():
                aim = (runner.jsv("aimX"), runner.jsv("aimY"))
                if aim[0] is None:
                    return float("inf")
                return ((aim[0] - tx) ** 2 + (aim[1] - ty) ** 2) ** 0.5
            transcript_probe = adapter.replay_pointer(runner, script)
            residual_px = _residual()
            self.assertLessEqual(residual_px, 1.0,
                "aim readback residual must be <= 1 px, got %.3f (ppu=%.5f)"
                % (residual_px, ppu))
            before_shots = len(runner.game.events)
            transcript = transcript_probe
            self.assertEqual(2, len([t for t in transcript
                                     if t["kind"] == "pointer"]))
            self.assertEqual(1, len([t for t in transcript
                                     if t["kind"] == "confirm"]),
                             "dwell completes with exactly ONE confirm")
            # The confirm produced a REAL shot at the QML entry.
            names = [n for _, n, _ in runner.game.events]
            self.assertTrue("target.hit" in names,
                            "the dwell confirm must land INSIDE the target")
            self.assertNotIn("target.miss", names)

        def test_pursuit_receives_trajectory_without_confirms(self):
            runner = self.runner_pursuit
            self._boot(runner)
            adapter = PointerHandAdapter()
            adapter.bind_mode(MODE_PURSUIT)
            adapter.bind_canvas(
                runner.game.width or 1000, runner.game.height or 700)
            runner.pump(0.2)

            script = [
                tip("left", 0.2, 0.5, 2.0, 1, zone="Z"),
                tip("left", 0.35, 0.5, 2.1, 2, zone="Z"),
                tip("left", 0.5, 0.5, 2.2, 3, zone="Z"),
                tip("left", 0.65, 0.5, 2.3, 4, zone="Z"),
            ]
            transcript = adapter.replay_pointer(runner, script)
            self.assertEqual(4, len(transcript))
            self.assertEqual(0, len([t for t in transcript
                                     if t["kind"] == "confirm"]),
                             "pursuit never receives confirms")
            names = [n for _, n, _ in runner.game.events]
            self.assertIn("pursuit.input_ready", names,
                          "the trajectory reached the REAL pursuit entry")

except ImportError:  # pragma: no cover
    Runner = None




class TestR2DwellContinuity(unittest.TestCase):
    """r2 (hb-20261202-1914): gap/hand-swap cancel dwell; no cross-loss confirms."""

    def _rec(self, side, seq, t, zone, epoch=7, valid=True):
        return {"side": side, "sequence": seq, "time": t,
                "source_epoch": epoch, "authorized": True, "valid": valid,
                "point": [0.5, 0.5], "target_zone": zone, "mode": "target"}

    def _armed(self, adapter, side, zone, epoch=7):
        for seq in range(1, 99):
            payload, confirm = adapter.consume_fingertip(
                self._rec(side, seq, 1.0 + seq * 0.1, zone, epoch))
            if confirm:
                return seq
        return None

    def test_invalid_sample_bridging_is_cancelled(self):
        a = PointerHandAdapter()
        a.bind_mode("target")
        a.bind_canvas(1000, 700)
        # Build a dwell close to firing on the left hand.
        for seq in range(1, 3):
            a.consume_fingertip(self._rec("left", seq, 1.0 + seq * 0.1, "T1"))
        # An INVALID (tracking-lost) sample arrives: the dwell must be
        # CANCELLED, and the next valid sample must NOT confirm.
        a.consume_fingertip(self._rec("left", 3, 1.3, "T1", valid=False))
        payload, confirm = a.consume_fingertip(self._rec("left", 4, 1.4, "T1"))
        self.assertIsNone(confirm,
            "a dwell bridged across a tracking gap must not confirm")

    def test_hand_swap_inside_target_restarts_dwell(self):
        a = PointerHandAdapter()
        a.bind_mode("target")
        a.bind_canvas(1000, 700)
        # Left hand builds the dwell.
        for seq in range(1, 3):
            a.consume_fingertip(self._rec("left", seq, 1.0 + seq * 0.1, "T1"))
        # Right hand samples the SAME target: a fresh dwell starts (no
        # continuation of the left stay). It must take its own full count
        # before confirming.
        payload, confirm = a.consume_fingertip(self._rec("right", 10, 1.35, "T1"))
        self.assertIsNone(confirm, "a hand swap must not inherit the dwell count")
        kinds = [e.get("kind") for e in a.admitted]
        self.assertIn("dwell_cancel", kinds, "the swap is a typed cancel")

if __name__ == "__main__":
    unittest.main()
