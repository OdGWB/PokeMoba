"""Controllo diretto dei bot (engine/bot_direct.py): un "cervello" guida il bot con gli stessi
comandi del giocatore (WASD, clic, attacco); spento finche' nessuno mette match.rl_hands."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_basic_attack as tba   # noqa: E402  (modulo: pytest non ne raccoglie i test qui)
from engine.bot_direct import Hands, direct_step   # noqa: E402
from engine.vec import Vec2   # noqa: E402


class Script:
    """Cervello di prova: rida' l'azione impostata una volta, poi None (= continua)."""

    def __init__(self, ids):
        self.ids = ids
        self.next = None

    def act(self, match, p, hand):
        a, self.next = self.next, None
        return a


class TestBotDirect(unittest.TestCase):
    foe = tba.TestBasicAttack.foe
    vis = tba.TestBasicAttack.vis

    def setUp(self):
        tba.TestBasicAttack.setUp(self)
        self.p = tba.spawn(self.world, self.match, tba.TED, Vec2(20.5, 47.5), 0)
        self.p.is_bot = True
        self.brain = Script([self.p.id])
        self.match.rl_hands = Hands(self.match, [self.brain])

    def run_for(self, sec, action=None):
        self.brain.next = action
        for i in range(int(round(sec / tba.DT))):
            self.vis()
            self.match.update(tba.DT, i)

    def test_off_by_default(self):
        del self.match.rl_hands
        self.assertFalse(direct_step(self.match, self.p, tba.DT))

    def test_wasd_moves_then_stop_holds(self):
        x0 = self.p.pos.x
        self.run_for(1.0, {"move": ("dir", 1.0, 0.0)})
        self.assertGreater(self.p.pos.x, x0 + 1.0)
        self.assertAlmostEqual(self.p.pos.y, 47.5, delta=0.3)
        self.run_for(0.2, {"move": "stop"})
        x1 = self.p.pos.x
        self.run_for(1.0)
        self.assertAlmostEqual(self.p.pos.x, x1, delta=0.05)

    def test_click_walks_to_point(self):
        self.run_for(6.0, {"move": ("click", 30.5, 40.5)})
        self.assertLess(self.p.pos.dist(Vec2(30.5, 40.5)), 0.8)

    def test_attack_order_hits_target(self):
        e = self.foe(Vec2(24.5, 47.5))
        hp = e.hp
        self.run_for(3.0, {"move": ("attack", e.id)})
        self.assertEqual(self.p.order, "attack")
        self.assertLess(e.hp, hp)


if __name__ == "__main__":
    unittest.main()
