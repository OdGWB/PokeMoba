"""Slot visione: Lumi, Spettrosonda, Lume Rivelatore (engine/wards.py) e muri
che coprono la vista (engine/vision.py)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_basic_attack import DT, TED, TestBasicAttack, spawn   # noqa: E402
from engine import wards   # noqa: E402
from engine.entities import Ward   # noqa: E402
from engine.grid import Grid, TILE_BUSH, TILE_JUNGLE_WALL, TILE_PILLAR   # noqa: E402
from engine.vec import Vec2   # noqa: E402
from engine.vision import VisionSystem   # noqa: E402
from engine.world import World   # noqa: E402
from game.online_world import OnlineWorld   # noqa: E402
from net import protocol as P, snapshot, visual   # noqa: E402
from sim.commands import (AttackCommand, StopCommand, UseItemCommand,   # noqa: E402
                          VisionCommand)
from sim.simulation import Simulation   # noqa: E402
from test_vision import make_poke   # noqa: E402


class TestLineOfSight(unittest.TestCase):
    def setUp(self):
        self.grid = Grid.empty(30, 20)
        self.world = World(self.grid)
        self.vis = VisionSystem(self.grid)

    def wall(self, x, tile=TILE_JUNGLE_WALL):
        for y in range(20):
            self.grid.tiles[y][x] = tile

    def test_walls_block_sight_and_wall_face_is_lit(self):
        self.wall(8)
        make_poke(self.world, Vec2(5.5, 10.5), 0)
        enemy = make_poke(self.world, Vec2(11.5, 10.5), 1)
        self.vis.update(self.world, 0)
        self.assertFalse(self.vis.is_enemy_visible(0, enemy.id))
        self.assertFalse(self.vis.is_tile_visible(0, 11, 10))
        self.assertTrue(self.vis.is_tile_visible(0, 8, 10))

    def test_pillars_do_not_block_sight(self):
        self.wall(8, TILE_PILLAR)
        make_poke(self.world, Vec2(5.5, 10.5), 0)
        enemy = make_poke(self.world, Vec2(11.5, 10.5), 1)
        self.vis.update(self.world, 0)
        self.assertTrue(self.vis.is_enemy_visible(0, enemy.id))

    def test_opened_wall_restores_sight(self):
        self.wall(8)
        make_poke(self.world, Vec2(5.5, 10.5), 0)
        enemy = make_poke(self.world, Vec2(11.5, 10.5), 1)
        self.vis.update(self.world, 0)
        self.grid.tiles[10][8] = 0      # Vento forte: il muro si apre
        self.assertTrue(self.vis.update(self.world, 0))
        self.assertTrue(self.vis.is_enemy_visible(0, enemy.id))

    def test_sight_is_symmetric(self):
        for x, y in ((9, 6), (10, 6), (10, 7), (13, 11), (7, 12), (14, 9), (15, 9)):
            self.grid.tiles[y][x] = TILE_JUNGLE_WALL
        a, r = (11, 9), 9
        seen_by_a = self.vis.fov(a[0], a[1], r)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                bx, by = a[0] + dx, a[1] + dy
                if dx * dx + dy * dy > r * r or not (0 <= bx < 30 and 0 <= by < 20):
                    continue
                back = self.vis.fov(bx, by, r)
                self.assertEqual(bool(seen_by_a[r + dy, r + dx]),
                                 bool(back[r - dy, r - dx]), (bx, by))

    def test_same_bush_reveals(self):
        for x in range(5, 12):
            self.grid.tiles[10][x] = TILE_BUSH
        make_poke(self.world, Vec2(5.5, 10.5), 0)
        enemy = make_poke(self.world, Vec2(11.5, 10.5), 1)   # 6 tile: oltre lo sbircio
        self.vis.update(self.world, 0)
        self.assertTrue(self.vis.is_enemy_visible(0, enemy.id))

    def test_enemy_walking_in_front_of_a_still_ally_is_spotted(self):
        make_poke(self.world, Vec2(5.5, 10.5), 0)
        enemy = make_poke(self.world, Vec2(25.5, 10.5), 1)
        self.vis.update(self.world, 0)
        enemy.pos = Vec2(10.5, 10.5)
        self.assertTrue(self.vis.update(self.world, 0))
        self.assertTrue(self.vis.is_enemy_visible(0, enemy.id))


class WardBase(unittest.TestCase):
    foe = TestBasicAttack.foe
    vis = TestBasicAttack.vis

    def setUp(self):
        TestBasicAttack.setUp(self)
        self.sim = Simulation(self.world, DT, self.match)
        self.p = spawn(self.world, self.match, TED, Vec2(27.5, 47.5), 0)
        self.far = Vec2(100.5, 47.5)

    def run_for(self, sec):
        for _ in range(int(round(sec / DT))):
            self.sim.step()

    def place(self, x=30.5, y=47.5, who=None):
        who = who or self.p
        self.assertTrue(self.match.use_vision(who, x, y))
        return max(self.world.wards(), key=lambda w: w.id)


class TestWards(WardBase):
    def test_ward_gives_vision_and_turns_invisible(self):
        e = self.foe(Vec2(36.5, 47.5))
        w = self.place(31.5, 47.5)
        self.p.pos = Vec2(self.far.x, self.far.y)
        self.run_for(0.2)
        self.assertTrue(self.match.vision.is_enemy_visible(0, e.id))
        self.assertTrue(self.match.vision.is_enemy_visible(1, w.id))   # si sta armando
        self.run_for(wards.ARM_TIME)
        self.assertTrue(w.hidden)
        self.assertFalse(self.match.vision.is_enemy_visible(1, w.id))

    def test_range_is_clamped(self):
        w = self.place(80.5, 47.5)
        self.assertAlmostEqual(w.pos.dist(self.p.pos), wards.PLACE_RANGE, places=5)

    def test_charges_lock_and_recharge(self):
        self.assertEqual(self.p.ward_charges, 1)
        self.place()
        self.assertFalse(self.match.use_vision(self.p, 29.5, 47.5))   # senza cariche
        self.run_for(0.1)
        self.assertAlmostEqual(self.p.ward_regen_at - self.match.time,
                               wards.ward_recharge(1), delta=0.2)
        self.match.time = self.p.ward_regen_at
        self.run_for(0.1)
        self.assertEqual(self.p.ward_charges, 1)
        self.assertEqual(wards.ward_recharge(15), wards.WARD_RECHARGE[1])

    def test_expiry_and_limit(self):
        first = self.place()
        for i in range(wards.WARD_LIMIT):
            self.p.ward_charges, self.p.ward_ready_at = 1, 0.0
            self.place(28.5 + i, 46.5)
        mine = self.world.wards()
        self.assertEqual(len(mine), wards.WARD_LIMIT)
        self.assertNotIn(first, mine)
        self.match.time += wards.WARD_DURATION + 1
        self.run_for(0.1)
        self.assertEqual(self.world.wards(), [])

    def test_sweeper_reveals_and_blinds(self):
        foe = self.foe(Vec2(33.5, 47.5))
        w = self.place(32.5, 47.5, who=foe)
        self.run_for(wards.ARM_TIME + 0.1)
        self.p.trinket = wards.SPETTROSONDA
        self.assertTrue(self.match.use_vision(self.p, 0.0, 0.0))
        self.run_for(0.1)
        self.assertTrue(w.revealed and w.disabled)
        self.assertEqual(w.vision, 0.0)
        self.assertTrue(self.match.vision.is_enemy_visible(0, w.id))
        self.assertFalse(self.match.use_vision(self.p, 0.0, 0.0))     # in ricarica
        self.run_for(wards.SWEEP_TIME)
        self.assertFalse(w.revealed)
        self.assertEqual(w.vision, wards.WARD_VISION)

    def test_control_ward_item_jams_enemy_wards(self):
        foe = self.foe(Vec2(34.5, 47.5))
        w = self.place(33.5, 47.5, who=foe)
        self.p.gold = 100
        self.p.pos = Vec2(self.p.spawn_pos.x, self.p.spawn_pos.y)
        self.assertTrue(self.match.shop_buy(self.p, wards.CONTROL_ITEM))
        self.p.pos = Vec2(29.5, 47.5)
        self.sim.queue_command(UseItemCommand(seq=1, entity_id=self.p.id, slot=0,
                                              x=30.5, y=47.5))
        self.run_for(wards.ARM_TIME + 0.2)
        self.assertNotIn(wards.CONTROL_ITEM, self.p.items)
        control = [c for c in self.world.wards() if c.kind == "control"]
        self.assertEqual(len(control), 1)
        self.assertTrue(w.disabled)
        self.assertTrue(self.match.vision.is_enemy_visible(1, control[0].id))   # visibile

    def test_attack_order_breaks_ward_and_pays(self):
        foe = self.foe(Vec2(33.5, 47.5))
        w = self.place(30.5, 47.5, who=foe)
        foe.pos = Vec2(self.far.x, self.far.y)
        self.run_for(0.2)      # ancora in armamento: si vede
        gold = self.p.gold
        self.sim.queue_command(AttackCommand(seq=1, entity_id=self.p.id, target_id=w.id))
        self.p.trinket = wards.SPETTROSONDA
        self.sim.queue_command(VisionCommand(seq=2, entity_id=self.p.id))
        self.run_for(6.0)
        self.assertNotIn(w.id, self.world.entities)
        self.assertGreaterEqual(self.p.gold - gold, wards.WARD_GOLD)
        self.assertEqual(self.p.order, "idle")

    def test_hidden_ward_cannot_be_attacked(self):
        foe = self.foe(Vec2(33.5, 47.5))
        w = self.place(30.5, 47.5, who=foe)
        foe.pos = Vec2(self.far.x, self.far.y)
        self.run_for(wards.ARM_TIME + 0.2)
        self.sim.queue_command(AttackCommand(seq=1, entity_id=self.p.id, target_id=w.id))
        self.run_for(3.0)
        self.assertEqual(w.hp, wards.WARD_HITS)
        self.assertEqual(self.p.order, "idle")

    def test_stop_order_cancels_the_swing(self):
        foe = self.foe(Vec2(33.5, 47.5))
        w = self.place(28.5, 47.5, who=self.p)
        w.team, foe.pos = 1, Vec2(self.far.x, self.far.y)   # un lume nemico ancora visibile
        self.run_for(0.1)
        self.sim.queue_command(AttackCommand(seq=1, entity_id=self.p.id, target_id=w.id))
        self.run_for(DT * 2)
        self.assertEqual(self.p.ward_swing_id, w.id)
        self.sim.queue_command(StopCommand(seq=2, entity_id=self.p.id))
        self.run_for(1.5)
        self.assertEqual((self.p.ward_swing_id, w.hp), (0, wards.WARD_HITS))

    def test_wards_stay_out_of_combat(self):
        w = self.place()
        self.assertNotIn(w, self.world.combatants())
        self.assertNotIn(w, self.world.alive_units())
        self.assertIsInstance(w, Ward)

    def test_trinket_swap_only_in_base(self):
        self.p.pos = Vec2(self.far.x, self.far.y)
        self.assertFalse(self.match.set_trinket(self.p, wards.SPETTROSONDA))
        self.p.pos = Vec2(self.p.spawn_pos.x, self.p.spawn_pos.y)
        self.assertTrue(self.match.set_trinket(self.p, wards.SPETTROSONDA))
        self.assertFalse(self.match.set_trinket(self.p, "boh"))

    def test_bot_places_wards_near_bushes(self):
        spots = self.match.ward_spots()
        self.assertTrue(spots)
        self.p.is_bot = True
        self.p.pos = self.world.grid and Vec2(spots[0].x, spots[0].y)
        self.match._tick = -self.p.id      # il suo turno di pensare
        self.match._bot_vision()
        self.assertEqual(len(self.world.wards()), 1)


class TestWardsOnline(WardBase):
    def test_actions_roundtrip(self):
        for kind, f in ((P.ACT_VISION, {"x": 10.5, "y": 3.0}), (P.ACT_TRINKET, {"index": 1}),
                        (P.ACT_USE, {"slot": 2, "x": 7.0, "y": 8.5}), (P.ACT_USE, {"slot": 2})):
            a = P.dec_action(P.enc_action(5, kind, **f))
            self.assertEqual(a, {"seq": 5, "kind": kind, **f})
        self.assertEqual(P.TRINKET_KINDS, wards.TRINKETS)

    def test_snapshot_hides_stealth_ward_and_client_rebuilds_it(self):
        foe = self.foe(Vec2(34.5, 47.5))
        w = self.place(32.5, 47.5, who=foe)
        self.run_for(0.1)
        self.assertIn(w.id, snapshot.capture_team(self.match, 0))     # in armamento
        self.run_for(wards.ARM_TIME + 0.2)
        self.assertNotIn(w.id, snapshot.capture_team(self.match, 0))
        mine = snapshot.capture_team(self.match, 1)[w.id]
        self.assertEqual(mine[P.E_KIND], P.K_WARD)
        self.assertTrue(mine[P.E_EXTRA] & P.WARD_HIDDEN)
        state = visual.capture_visual(self.match, 1, foe)
        self.assertAlmostEqual(state["u"][w.id]["expires_until"], w.expires_until)
        self.assertEqual(state["me"]["trinket"], "ward")

        client = OnlineWorld(self.world.grid, foe.id, None, None)
        obj = client._ensure_t(w.id, mine)
        self.assertIsInstance(obj, Ward)
        self.assertEqual(client.wards(), [obj])


if __name__ == "__main__":
    unittest.main()
