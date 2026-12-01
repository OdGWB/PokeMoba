"""I bot riprendono la PROPRIA lane dopo una morte, un ritorno in base o un roam:
non tagliano per la mid puntando dritto al waypoint gia' raggiunto prima."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_basic_attack as tba   # noqa: E402  (modulo: pytest non ne raccoglie i test qui)
from engine.content import load_map   # noqa: E402
from engine.match import LANE_REJOIN_DIST, Match   # noqa: E402
from engine.vec import Vec2   # noqa: E402
from engine.world import World   # noqa: E402


class TestBotLane(unittest.TestCase):
    def make(self, name="map_5v5", lane="top", team=0):
        m = load_map(os.path.join(ROOT, "data", "maps", name + ".json"))
        self.world = World(m.grid)
        self.match = Match(self.world, m)
        self.match._wave_timer = 1e9        # niente minion
        self.pts = self.match.oriented_lane(lane, team)
        p = tba.spawn(self.world, self.match, tba.TED, self.pts[0], team)
        p.spawn_pos = self.pts[0]
        p.is_bot, p.assigned_lane = True, lane
        return p

    def test_respawned_bot_walks_its_own_lane(self):
        for name in ("map_3v3", "map_5v5"):
            for lane in ("top", "bot"):
                for team in (0, 1):
                    for native in (True, False):
                        with self.subTest(map=name, lane=lane, team=team, native=native):
                            p = self.make(name, lane, team)
                            if not native:
                                self.match._bot_nat = None
                            base, corner = self.pts[0], self.pts[1]
                            self.match._ai[p.id] = {"lane_idx": 2}   # angolo gia' toccato
                            p.alive, p.hp, p.respawn_timer = False, 0.0, 0.1
                            for i in range(30 * 8):
                                self.match.update(tba.DT, i)
                            self.assertTrue(p.alive)
                            self.assertEqual(self.match._ai[p.id]["lane_idx"], 1)
                            self.assertGreater(base.dist(p.pos), 10.0)   # e' partito
                            # Sulla retta base -> angolo, non sulla diagonale.
                            off = min(abs(p.pos.x - corner.x), abs(p.pos.y - corner.y))
                            self.assertLess(off, 6.0)

    def test_progress_is_kept_while_in_lane(self):
        p = self.make()
        a, b = self.pts[1], self.pts[2]
        mid = Vec2((a.x + b.x) / 2, (a.y + b.y) / 2)
        p.pos = mid
        self.assertEqual(self.match._lane_rejoin_idx(p, 2), 2)
        # Uno scontro fuori dalla lane (entro il guinzaglio) non fa tornare indietro.
        p.pos = Vec2(mid.x, mid.y + self.match._bp(p).lane_leash)
        self.assertEqual(self.match._lane_rejoin_idx(p, 2), 2)
        p.pos = Vec2(mid.x, mid.y + LANE_REJOIN_DIST + 1.0)
        self.assertEqual(self.match._lane_rejoin_idx(p, 2), 1)

    def test_bot_coming_from_mid_returns_to_its_lane(self):
        p = self.make()
        p.pos = Vec2(75.0, 75.0)
        self.assertEqual(self.match._lane_rejoin_idx(p, 2), 1)


if __name__ == "__main__":
    unittest.main()
