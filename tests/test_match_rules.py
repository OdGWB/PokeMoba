"""Regole GENERALI della partita (engine/match.py), indipendenti dai Pokémon:
ondate, crescita dei minion, torri, nucleo, oro, esperienza, respawn, vittoria."""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config
from engine.content import load_map, load_pokemon_def
from engine.match import XP_RADIUS, Match
from engine.pathfinding import find_path
from engine.stats import respawn_time
from engine.vec import Vec2
from engine.world import World

DT = 1 / 30
FOE = load_pokemon_def(os.path.join(ROOT, "tests", "fixtures", "dummy_foe.json"))


def spawn(world, pos, team):
    d = FOE
    p = world.spawn_pokemon(pos=pos, team=team, dex=d.dex, name=d.name, color=d.color,
                            speed=d.base_speed, is_bot=False, types=d.types,
                            base_stats=d.base_stats, moves=d.moves, evolutions=d.evolutions,
                            role=d.role, passive=d.passive, attack_range=d.attack_range,
                            attack_cooldown=d.attack_cooldown, attack_fx=d.attack_fx)
    p.radius = d.radius
    p.spawn_pos = Vec2(pos.x, pos.y)
    p.order = "idle"
    return p


class Base(unittest.TestCase):
    def setUp(self):
        random.seed(1)
        self.map = load_map(os.path.join(ROOT, "data", "maps", "map_3v3.json"))
        self.world = World(self.map.grid)
        self.match = Match(self.world, self.map)

    def run_for(self, sec):
        for i in range(int(round(sec / DT))):
            self.match.update(DT, i)

    def towers(self, team, lane=None):
        return [s for s in self.world.structures() if s.kind == "tower" and s.team == team
                and (lane is None or s.lane == lane)]

    def core(self, team):
        return next(c for c in self.world.cores() if c.team == team)

    def minion(self, team, mtype="melee"):
        self.match._spawn_minion(team, "mid", mtype)
        return max(self.world.minions(), key=lambda m: m.id)


class TestWaves(Base):
    def test_first_wave_composition(self):
        self.run_for(config.FIRST_WAVE_TIME + 6 * config.MINION_SPAWN_GAP + 0.2)
        n_lanes = len(self.map.lanes)
        for team in (0, 1):
            ms = [m for m in self.world.minions() if m.team == team]
            self.assertEqual(len(ms), n_lanes * (config.MELEE_PER_WAVE + config.CASTER_PER_WAVE))
            kinds = sorted(m.minion_type for m in ms if m.lane == "mid")
            self.assertEqual(kinds, ["caster"] * config.CASTER_PER_WAVE
                             + ["melee"] * config.MELEE_PER_WAVE)

    def test_cannon_every_n_waves(self):
        self.match._wave_number = config.CANNON_EVERY - 1
        self.match._wave_timer = 0.0
        self.match._update_waves(0.0)
        queued = [q[3] for q in self.match._spawn_queue if q[1] == 0 and q[2] == "mid"]
        self.assertIn("cannon", queued)
        self.match._spawn_queue.clear()
        self.match._wave_timer = 0.0
        self.match._update_waves(0.0)   # ondata successiva: niente cannone
        queued = [q[3] for q in self.match._spawn_queue if q[1] == 0 and q[2] == "mid"]
        self.assertNotIn("cannon", queued)

    def test_minions_grow_with_time(self):
        early = self.minion(0)
        self.match.time = 600.0
        late = self.minion(0)
        k = 1.0 + config.MINION_SCALE_PER_MIN * 10.0
        self.assertAlmostEqual(late.max_hp, early.max_hp * k, places=3)


class TestTowersAndCore(Base):
    def test_core_invulnerable_while_towers_stand(self):
        core = self.core(1)
        hp = core.hp
        hero = spawn(self.world, Vec2(core.pos.x + 2, core.pos.y), 0)
        self.match._deal_damage(hero, core, 500.0)
        self.assertEqual(core.hp, hp)

    def test_core_exposed_when_a_lane_is_empty(self):
        core = self.core(1)
        hero = spawn(self.world, Vec2(core.pos.x + 2, core.pos.y), 0)
        for t in self.towers(1, "top"):
            self.match._deal_damage(hero, t, 1e9)
        self.assertTrue(all(not t.alive for t in self.towers(1, "top")))
        self.assertTrue(any(t.alive for t in self.towers(1, "mid")))
        self.assertEqual(self.match._alive_towers(1), 0)
        hp = core.hp
        self.match._deal_damage(hero, core, 500.0)
        self.assertLess(core.hp, hp)

    def test_core_destroyed_ends_match(self):
        core = self.core(1)
        hero = spawn(self.world, Vec2(core.pos.x + 2, core.pos.y), 0)
        for t in self.towers(1, "mid"):
            self.match._deal_damage(hero, t, 1e9)
        self.match._deal_damage(hero, core, 1e9)
        self.assertFalse(core.alive)
        self.assertEqual(self.match.winner, 0)
        t = self.match.time
        self.match.update(DT, 0)
        self.assertEqual(self.match.time, t)   # partita finita: il tempo si ferma

    def test_tower_prefers_minions_and_ignores_passive_heroes(self):
        tower = self.towers(1, "mid")[0]
        d = (tower.pos - Vec2(self.map.grid.width / 2, self.map.grid.height / 2)).normalized()
        spot = tower.pos - d * 3.0
        hero = spawn(self.world, spot, 0)
        self.match._combat_hash.rebuild(self.world.combatants())
        self.match._tower_fire(tower)
        self.assertIsNone(tower.target_id)   # un Pokémon che non ha fatto nulla: ignorato
        m = self.minion(0)
        m.pos = Vec2(spot.x + 0.5, spot.y)
        self.match._combat_hash.rebuild(self.world.combatants())
        tower.attack_timer = 0.0
        self.match._tower_fire(tower)
        self.assertEqual(tower.target_id, m.id)
        # Il Pokémon colpisce un nemico: la torre passa a lui finché il minion muore.
        hero._tower_aggro_at = self.match.time
        m.alive = False
        self.match._combat_hash.rebuild(self.world.combatants())
        tower.attack_timer = 0.0
        self.match._tower_fire(tower)
        self.assertEqual(tower.target_id, hero.id)


class TestRewards(Base):
    def test_last_hit_gold_only_to_pokemon(self):
        hero = spawn(self.world, Vec2(50, 50), 0)
        m = self.minion(1)
        m.pos = Vec2(51, 50)
        g0 = hero.gold
        self.match._deal_damage(hero, m, 1e9)
        self.assertEqual(hero.gold - g0, self.match._minion_gold(m))
        m2 = self.minion(1)
        m2.pos = Vec2(51, 50)
        tower = self.towers(0)[0]
        g1 = hero.gold
        self.match._deal_damage(tower, m2, 1e9)   # ucciso dalla torre: niente oro
        self.assertEqual(hero.gold, g1)

    def test_comeback_counts_spent_gold(self):
        a = spawn(self.world, Vec2(50, 50), 0)
        b = spawn(self.world, Vec2(52, 50), 1)
        a.spawn_pos = Vec2(a.pos.x, a.pos.y)
        a.gold = b.gold = 5000.0
        item = max(self.match.item_catalog.items,
                   key=lambda i: self.match.item_catalog.effective_price(i, [])
                   if self.match.item_catalog.effective_price(i, []) <= 5000 else 0)
        self.assertTrue(self.match.shop_buy(a, item))
        self.assertLess(a.gold, 5000.0)
        self.assertAlmostEqual(self.match._team_total_gold(0), 5000.0)
        self.assertTrue(self.match.shop_sell(a, 0))   # la perdita di rivendita non conta
        self.assertAlmostEqual(self.match._team_total_gold(0), 5000.0)
        b.gold += config.COMEBACK_THRESHOLD
        self.assertEqual(self.match._comeback_mult(0), 1.0)   # serve piu' della soglia
        b.gold += 1.0
        self.assertEqual(self.match._comeback_mult(0), 2.0)
        self.assertEqual(self.match._comeback_mult(1), 1.0)

    def test_shopping_does_not_trigger_comeback(self):
        a = spawn(self.world, Vec2(50, 50), 0)
        b = spawn(self.world, Vec2(52, 50), 1)
        a.gold, a.gold_spent = 0.0, 9000.0   # in vantaggio, ha speso tutto
        b.gold = 4000.0
        self.assertEqual(self.match._comeback_mult(0), 1.0)
        self.assertEqual(self.match._comeback_mult(1), 2.0)

    def test_minion_xp_shared_in_radius(self):
        a = spawn(self.world, Vec2(50, 50), 0)
        b = spawn(self.world, Vec2(52, 50), 0)
        far = spawn(self.world, Vec2(50 + XP_RADIUS + 3, 50), 0)
        m = self.minion(1)
        m.pos = Vec2(51, 50)
        xa, xb, xf = a.xp, b.xp, far.xp
        self.match._award_xp(m, a)
        share = Match._XP_SHARE[2]
        self.assertAlmostEqual(a.xp - xa, m.xp * share, places=4)
        self.assertAlmostEqual(b.xp - xb, m.xp * share, places=4)
        self.assertEqual(far.xp, xf)

    def test_kill_xp_and_respawn(self):
        killer = spawn(self.world, Vec2(50, 50), 0)
        victim = spawn(self.world, Vec2(51, 50), 1)
        victim.level = 5
        x0 = killer.xp
        self.match._award_xp(victim, killer)
        self.assertAlmostEqual(killer.xp - x0, (140 + 40 * 5) * 1.2, places=4)  # vittima più alta
        victim.pos = Vec2(60, 60)
        self.match._deal_damage(killer, victim, 1e9)
        self.assertFalse(victim.alive)
        self.assertAlmostEqual(victim.respawn_timer, respawn_time(victim.level))
        self.match._update_respawns(victim.respawn_timer + 0.01)
        self.assertTrue(victim.alive)
        self.assertEqual(victim.hp, victim.max_hp)
        self.assertEqual((victim.pos.x, victim.pos.y), (victim.spawn_pos.x, victim.spawn_pos.y))


class TestWeatherLegendary(Base):
    def legendary(self):
        return [w for w in self.world.wilds() if w.kind == "meteo" and w.alive]

    def at(self, t):
        self.match.time = t
        self.match.jungle.update(DT)

    def test_weather_starts_when_legendary_appears(self):
        jg = self.match.jungle
        self.at(config.WEATHER_FIRST_SPAWN - 1.0)
        self.assertEqual(jg.weather, "clear")
        self.assertEqual(self.legendary(), [])
        self.at(config.WEATHER_FIRST_SPAWN)
        first, = self.legendary()
        self.assertEqual(jg.weather, first.weather)

        hero = spawn(self.world, Vec2(first.pos.x + 2, first.pos.y), 0)
        self.at(config.WEATHER_FIRST_SPAWN + 40.0)
        self.match._deal_damage(hero, first, 1e9)
        self.assertEqual(jg.weather, first.weather)   # la morte non cambia il meteo

        again = self.match.time + config.WEATHER_RESPAWN
        self.at(again - 1.0)
        self.assertEqual(jg.weather, first.weather)
        self.assertEqual(self.legendary(), [])
        self.at(again)
        second, = self.legendary()
        self.assertNotEqual(second.weather, first.weather)
        self.assertEqual(jg.weather, second.weather)


class TestSeals(Base):
    def setUp(self):
        super().setUp()
        self.a = spawn(self.world, Vec2(50, 50), 0)
        self.b = spawn(self.world, Vec2(51, 50), 1)

    def grant(self, team, *weathers):
        for w in weathers:
            self.match.grant_seal(team, w)

    def test_legendary_kill_gives_seal_to_whole_team(self):
        jg = self.match.jungle
        mate = spawn(self.world, Vec2(10, 10), 0)
        mate.alive = False
        self.match.time = config.WEATHER_FIRST_SPAWN
        jg.update(DT)
        leg, = [w for w in self.world.wilds() if w.kind == "meteo"]
        self.match._deal_damage(self.a, leg, 1e9)
        self.assertEqual(self.match.seals, {0: [leg.weather], 1: []})
        field = {"sun": "seal_earth", "rain": "seal_sea", "wind": "seal_sky"}[leg.weather]
        self.assertEqual(getattr(self.a, field), 1)
        self.assertEqual(getattr(mate, field), 1)   # permanente: anche a chi e' morto
        self.assertEqual(getattr(self.b, field), 0)

    def test_non_pokemon_killer_gives_no_seal(self):
        self.match.time = config.WEATHER_FIRST_SPAWN
        self.match.jungle.update(DT)
        leg, = [w for w in self.world.wilds() if w.kind == "meteo"]
        self.match._deal_damage(self.minion(0), leg, 1e9)
        self.assertEqual(self.match.seals, {0: [], 1: []})

    def test_seal_bonuses_stack(self):
        self.match._recompute_stats(self.a)
        atk, spa, spd = self.a.eff_attack(), self.a.ability_mult, self.a.move_speed_base
        self.grant(0, "sun", "sun")
        k = 1.0 + 2 * config.SEAL_EARTH_POWER
        self.assertAlmostEqual(self.a.eff_attack(), atk * k)
        self.assertAlmostEqual(self.a.ability_mult, spa * k)
        self.grant(0, "wind")
        self.assertGreater(self.a.move_speed_base, spd)

    def test_sea_seal_heals_missing_hp(self):
        for p in (self.a, self.b):
            p.spawn_pos = Vec2(5, 5)   # lontani dalla fontana
        self.grant(0, "rain")
        self.a.hp, self.b.hp = self.a.max_hp * 0.5, self.b.max_hp * 0.5
        self.match._update_regen(1.0)
        extra = self.a.max_hp * 0.5 * config.SEAL_SEA_REGEN
        base = self.a.max_hp * 0.015 + 2.0
        self.assertAlmostEqual(self.a.hp - self.a.max_hp * 0.5,
                               base + (self.a.max_hp * 0.5 - base) * config.SEAL_SEA_REGEN,
                               delta=extra * 0.05)
        self.assertAlmostEqual(self.b.hp - self.b.max_hp * 0.5, self.b.max_hp * 0.015 + 2.0)

    def test_third_seal_awakens_and_stops_seals(self):
        self.grant(1, "sun", "rain")
        self.grant(0, "rain", "sun")
        self.assertIsNone(self.match.awakened_team)
        self.grant(0, "wind")
        self.assertEqual(self.match.awakened_team, 0)
        self.assertEqual(self.a.awakening, "wind")   # quello del terzo
        self.assertEqual(self.b.awakening, "")
        self.grant(1, "wind")
        self.grant(0, "sun")
        self.assertEqual(self.match.seals, {0: ["rain", "sun", "wind"], 1: ["sun", "rain"]})

    def test_earth_awakening_erupts_under_hit_enemies(self):
        self.grant(0, "rain", "wind", "sun")
        self.a.pos = Vec2(40, 50)
        near = spawn(self.world, Vec2(51.5, 50), 1)
        self.match._dmg_label = "Attacco base"
        self.match._deal_damage(self.a, self.b, 1.0, dmg_type="Ghost")
        self.match._dmg_label = None
        self.match._deal_damage(self.a, self.b, 1.0)             # senza tipo
        self.assertEqual(self.match.eruptions, [])
        self.match._deal_damage(self.a, self.b, 1.0, dmg_type="Fire")
        self.match._deal_damage(self.a, self.b, 1.0, dmg_type="Fire")   # in ricarica
        self.assertEqual(len(self.match.eruptions), 1)
        hp_b, hp_n = self.b.hp, near.hp
        self.match._update_eruptions(DT)
        self.assertEqual(self.b.hp, hp_b)                        # c'e' il preavviso
        self.match.time += config.EARTH_ERUPT_DELAY + DT
        self.match._update_eruptions(DT)
        self.assertLess(self.b.hp, hp_b)
        self.assertLess(near.hp, hp_n)
        self.assertEqual(self.match.eruptions, [])               # non si innesca da sola

    def test_sea_awakening_shields_below_half(self):
        self.grant(1, "sun", "wind", "rain")
        b = self.b
        b.hp = b.max_hp
        self.match._deal_damage(self.a, b, b.max_hp * 0.3)
        self.assertEqual(b.shield, 0.0)
        self.match._deal_damage(self.a, b, b.max_hp * 0.3)
        self.assertAlmostEqual(b.hp, b.max_hp * 0.7)             # il colpo lo prende lo scudo
        self.assertAlmostEqual(b.shield, b.max_hp * (config.SEA_SHIELD_FRAC - 0.3))
        b.shield = 0.0
        self.match._deal_damage(self.a, b, b.max_hp * 0.3)
        self.assertEqual(b.shield, 0.0)                          # in ricarica

    def test_sky_awakening_rushes_through_units(self):
        self.grant(0, "sun", "rain", "wind")
        a, b = self.a, self.b
        a.pos, b.pos = Vec2(50, 50), Vec2(50.2, 50)
        self.match._update_status(DT)
        slow = a.speed
        self.match._sky_on_ult(a)
        self.match._update_status(DT)
        self.assertTrue(a.ghost)
        self.assertAlmostEqual(a.speed, slow * config.SKY_RUSH_SPEED)
        self.world.tick(DT)
        self.assertEqual((a.pos.x, b.pos.x), (50, 50.2))         # nessuna spinta
        self.match.time += config.SKY_RUSH_DURATION + DT
        self.match._update_status(DT)
        self.assertFalse(a.ghost)
        self.world.tick(DT)
        self.assertGreater(b.pos.x - a.pos.x, 0.2)


class TestDens(unittest.TestCase):
    def test_dens_are_mirrored_open_and_reachable(self):
        for name in ("map_3v3", "map_5v5"):
            m = load_map(os.path.join(ROOT, "data", "maps", name + ".json"))
            x, y = m.dens["low"]
            self.assertEqual(x, y)                               # equidistante dalle basi
            self.assertGreater(x, m.grid.width * 0.68)           # verso la bot
            size = m.grid.width
            self.assertEqual(tuple(m.dens["high"]), (size - x, size - y))   # verso la top
            Match(World(m.grid), m)                              # niente mura aggiunte
            for base in m.spawns.values():
                for den in m.dens.values():
                    self.assertTrue(find_path(m.grid, (int(base[0]), int(base[1])),
                                              (int(den[0]), int(den[1]))), name)


class TestHighDen(Base):
    def at(self, t):
        self.match.time = t
        self.match.jungle.update(DT)

    def kinds(self):
        return [w.kind for w in self.world.wilds()
                if w.alive and w.kind in ("unown", "regigigas", "arceus")]

    def kill_all(self, kind, killer):
        for w in self.world.wilds():
            if w.kind == kind and w.alive:
                self.match._deal_damage(killer, w, 1e9)
        self.match._cleanup_dead()

    def tower(self, team=1):
        return next(s for s in self.world.structures() if s.kind == "tower" and s.team == team)

    def step(self):
        """Un tick di ciò che riguarda il Regigigas evocato."""
        m = self.match
        m.time += DT
        m._combat_hash.rebuild(self.world.combatants())
        m._update_regis(DT)
        m._update_combat(DT)
        self.world.tick(DT)
        m._move_regi_charges(DT)

    def test_timeline(self):
        hero = spawn(self.world, Vec2(5, 5), 0)
        first, second = config.UNOWN_WAVES_3V3
        self.at(first - 1)
        self.assertEqual(self.kinds(), [])
        self.at(first)
        self.assertEqual(self.kinds(), ["unown"] * 4)
        self.assertEqual(len({w.form for w in self.world.wilds() if w.kind == "unown"}), 4)
        self.at(second)                                          # la 1ª è ancora lì
        self.assertEqual(self.kinds(), ["unown"] * 4)
        self.kill_all("unown", hero)
        self.at(second + 1)
        self.assertEqual(self.kinds(), ["unown"] * 4)
        self.at(config.REGI_SPAWN_3V3)                           # prende il loro posto
        self.assertEqual(self.kinds(), ["regigigas"])
        self.assertEqual(len(self.match.letters[0]), 4)
        self.at(config.REGI_LEAVE_3V3)
        self.assertEqual(self.kinds(), [])
        self.assertEqual(self.match.regi_keys, [])
        self.at(config.ARCEUS_OPEN_3V3)
        self.assertEqual(self.kinds(), ["arceus"])

    def test_second_wave_skipped_after_regigigas(self):
        hero = spawn(self.world, Vec2(5, 5), 0)
        self.at(config.UNOWN_WAVES_3V3[0])
        self.at(config.REGI_SPAWN_3V3)
        self.kill_all("regigigas", hero)
        self.at(config.REGI_SPAWN_3V3 + 60)
        self.assertEqual(self.kinds(), [])

    def test_arceus_waits_for_a_free_den(self):
        self.match.regi_leave_at = config.ARCEUS_OPEN_3V3 + 60
        hero = spawn(self.world, Vec2(5, 5), 0)
        self.at(config.REGI_SPAWN_3V3)
        self.at(config.ARCEUS_OPEN_3V3 + 10)
        self.assertEqual(self.kinds(), ["regigigas"])
        self.kill_all("regigigas", hero)
        self.at(config.ARCEUS_OPEN_3V3 + 11)
        self.assertEqual(self.kinds(), ["arceus"])

    def test_5v5_times(self):
        big = load_map(os.path.join(ROOT, "data", "maps", "map_5v5.json"))
        m = Match(World(big.grid), big)
        self.assertEqual((*m.unown_times, m.regi_spawn_at, m.regi_leave_at,
                          m.jungle._next_arceus), (180, 420, 720, 1140, 1200))

    def test_unown_attack_together(self):
        self.at(config.UNOWN_WAVES_3V3[0])
        den = self.match.jungle.high
        hero = spawn(self.world, den + Vec2(config.UNOWN_RANGE - 1.2, 0), 0)
        pack = [w for w in self.world.wilds() if w.kind == "unown"]
        self.match._unown_ai(pack)
        self.assertEqual({w.target_id for w in pack}, {None})    # lontano: tranquilli
        self.match._deal_damage(hero, pack[0], 1.0)
        self.match._unown_ai(pack)
        self.assertEqual({w.target_id for w in pack}, {hero.id})
        self.assertTrue(all(self.match._within_attack(w, hero) for w in pack))

    def test_letters_boost_tower_damage_up_to_8(self):
        hero, tower = spawn(self.world, Vec2(5, 5), 0), self.tower()
        for i in range(3):
            self.match.unown_wave = 0
            self.at(config.UNOWN_WAVES_3V3[0] + i)
            self.kill_all("unown", hero)
        self.assertEqual(len(self.match.letters[0]), 8)
        self.assertEqual(self.match.letters[1], [])
        hero.unown_ready_at = 1e9
        hp = tower.hp
        self.match._deal_damage(hero, tower, 100.0)
        self.assertAlmostEqual(hp - tower.hp, 124.0)
        foe = spawn(self.world, Vec2(6, 5), 1)
        self.assertEqual(self.match._letters_mult(foe, self.tower(0)), 1.0)
        self.assertEqual(self.match._letters_mult(hero, foe), 1.0)

    def test_four_letters_summon_an_unown_on_the_tower(self):
        m, tower = self.match, self.tower()
        hero = spawn(self.world, tower.pos + Vec2(2, 0), 0)
        m.letters[0] = ["a", "b", "c"]
        m._deal_damage(hero, tower, 1.0)
        self.assertEqual(m.unown_allies, [])
        m.letters[0].append("d")
        m._deal_damage(hero, tower, 1.0)
        m._deal_damage(hero, tower, 1.0)
        self.assertEqual(len(m.unown_allies), 1)                 # in ricarica: uno solo
        hp, aggro, start = tower.hp, hero._tower_aggro_at, m.time
        while m.time < start + config.UNOWN_ALLY_TIME + 0.1:
            m.time += DT
            m._update_unown_allies()
        one = config.UNOWN_ALLY_DMG + config.UNOWN_ALLY_DMG_LVL * hero.level
        self.assertAlmostEqual(hp - tower.hp, 4 * one * 1.12)
        self.assertEqual(hero._tower_aggro_at, aggro)            # la torre non lo punta
        self.assertEqual(m.unown_allies, [])
        m._deal_damage(hero, tower, 1.0)
        self.assertEqual(m.unown_allies, [])
        m.time = start + config.UNOWN_ALLY_COOLDOWN + 0.1
        m._deal_damage(hero, tower, 1.0)
        self.assertEqual(len(m.unown_allies), 1)

    def test_key_only_for_the_winning_team_and_expires(self):
        m = self.match
        hero, foe = spawn(self.world, Vec2(5, 5), 0), spawn(self.world, Vec2(6, 5), 1)
        self.at(config.REGI_SPAWN_3V3)
        self.kill_all("regigigas", hero)
        key, = m.regi_keys
        foe.pos = key["pos"]
        self.at(m.time + 1)
        self.assertEqual((len(m.regi_keys), foe.regi_key_until), (1, -1.0))
        hero.pos = key["pos"]
        self.at(m.time + 1)
        self.assertEqual((m.regi_keys, hero.regi_key_until), ([], m.time + 240.0))
        m.time = hero.regi_key_until
        self.assertFalse(m.use_regi_key(hero))                   # scaduta
        m.regi_keys.append({**key, "end": m.time + 5})
        hero.pos = Vec2(5, 5)
        self.at(m.time + 5)
        self.assertEqual(m.regi_keys, [])

    def test_notices(self):
        from net import protocol as P
        from net.visual import capture_visual
        m = self.match
        hero = spawn(self.world, Vec2(5, 5), 0)
        m.vision.update(self.world, 0)
        m.vision.update(self.world, 1)
        self.at(config.REGI_SPAWN_3V3)
        self.kill_all("regigigas", hero)
        hero.pos = m.regi_keys[0]["pos"]
        self.at(m.time + 1)
        # le voci generiche (evoluzioni, risvegli) non diventano avvisi
        m.announcements.append((m.time, "segreto"))

        def seen(team):
            vis = P.dec_vis(P.enc_vis(capture_visual(m, team)))
            self.assertEqual([tuple(n) for n in vis["notices"]], m.visible_notices(team))
            return " | ".join(n[1] for n in vis["notices"])
        for team in (0, 1):
            self.assertIn("Regigigas è comparso nella tana alta!", seen(team))
            self.assertIn("Regigigas sconfitto: Chiave Regi per la squadra blu", seen(team))
            self.assertNotIn("segreto", seen(team))
        self.assertIn("ha raccolto la Chiave Regi", seen(0))
        self.assertNotIn("ha raccolto", seen(1))         # chi la porta lo sa solo la squadra
        # i testi più lunghi arrivano interi anche online (seen li confronta)
        for w in ("wind",) * config.SEALS_FOR_AWAKENING:
            m.grant_seal(1, w)
        m.letters[1] = ["a"] * (config.LETTERS_FOR_ALLY - 1)
        self.world.spawn_wild(Vec2(5, 5), "unown", 1, 1, 1, 1, 1, 1, form="b")
        self.kill_all("unown", spawn(self.world, Vec2(6, 6), 1))
        m.jungle._pending_weather = "wind"
        m.jungle._spawn_meteo()
        m.jungle._spawn_arceus()
        self.assertIn("4 Lettere alla squadra rossa", seen(1))
        self.assertIn("Meteo: Vento forte", seen(1))
        m.time += config.NOTICE_TIME
        self.assertEqual(m.visible_notices(0), [])
        self.assertNotIn("notices", capture_visual(m, 0))

    def test_summoned_regigigas(self):
        m = self.match
        for s in self.world.structures():
            s.attack_damage = 0.0
        hero = spawn(self.world, Vec2(50.5, 50.5), 0)
        tower = m._nearest_enemy_tower(0, hero.pos)
        hero.regi_key_until = m.time + 10
        start = m.time
        self.assertTrue(m.use_regi_key(hero))
        self.assertFalse(m.use_regi_key(hero))                   # una volta sola
        r, = m.regis
        regi = self.world.get(r["id"])
        hero.pos = Vec2(5, 5)
        while r["phase"] == "slow":
            x0 = regi.pos
            self.step()
            if r["phase"] == "slow":
                self.assertLessEqual(regi.pos.dist(x0), config.REGI_ALLY_SPEED * 0.3 * DT + 0.05)
        self.assertAlmostEqual(m.time - start, config.REGI_SLOW_TIME, delta=0.1)
        self.assertEqual(tower.hp, tower.max_hp)
        line0, goal = regi.pos, tower.pos
        foe = spawn(self.world, Vec2(6, 5), 1)
        gold = foe.gold
        while m.regis:
            self.assertEqual(tower.hp, tower.max_hp)
            hp = regi.hp                                         # si può colpire fino all'ultimo
            m._deal_damage(foe, regi, 10.0)
            self.assertAlmostEqual(regi.hp, hp - 10.0)
            self.step()
            # in linea retta: il punto resta sul segmento partenza-torre
            self.assertAlmostEqual(line0.dist(regi.pos) + regi.pos.dist(goal),
                                   line0.dist(goal), places=3)
        # una testata e se ne va subito, senza ricompense per i nemici
        self.assertAlmostEqual(tower.hp, tower.max_hp * 0.6, places=3)
        self.assertIsNone(self.world.get(regi.id))
        self.step()
        self.assertAlmostEqual(tower.hp, tower.max_hp * 0.6, places=3)
        self.assertEqual(foe.gold, gold)

    def test_summoned_regigigas_defeated_before_the_headbutt(self):
        m = self.match
        hero, foe = spawn(self.world, Vec2(50.5, 50.5), 0), spawn(self.world, Vec2(5, 5), 1)
        for phase in ("slow", "charge"):
            hero.regi_key_until = m.time + 10
            self.assertTrue(m.use_regi_key(hero))
            r, = m.regis
            while r["phase"] != phase:
                self.step()
            gold = foe.gold
            m._deal_damage(foe, self.world.get(r["id"]), 1e9)
            for _ in range(int(8 / DT)):
                self.step()
            self.assertEqual(m.regis, [])
            self.assertEqual(foe.gold - gold, config.REGI_ALLY_GOLD)
            self.assertTrue(all(s.hp == s.max_hp for s in self.world.structures()
                                if s.team == 1))

    def test_summoned_regigigas_needs_a_tower(self):
        m = self.match
        hero = spawn(self.world, Vec2(50.5, 50.5), 0)
        towers = [s for s in self.world.structures() if s.kind == "tower" and s.team == 1]
        hero.regi_key_until = m.time + 60
        self.assertTrue(m.use_regi_key(hero))
        r, = m.regis
        while r["phase"] == "slow":
            self.step()
        for s in towers:
            s.alive = False
        self.step()                                              # cadute durante la carica
        self.assertEqual(m.regis, [])
        self.assertIsNone(self.world.get(r["id"]))
        hero.regi_key_until = m.time + 60
        self.assertFalse(m.use_regi_key(hero))
        self.assertGreater(hero.regi_key_until, m.time)          # la Chiave resta

    def test_online_round_trip(self):
        from engine.high_den import REGI_TYPE, UNOWN_FORMS
        from game.online_world import OnlineWorld
        from net import protocol as P
        from net.snapshot import _entity
        client = OnlineWorld.__new__(OnlineWorld)
        client.entities = {}
        for i, form in enumerate(UNOWN_FORMS):
            w = self.world.spawn_wild(Vec2(5, 5), "unown", 10, 1, 1, 1, 1, 1, form=form)
            got = client._ensure_t(1000 + i, _entity(w))
            self.assertEqual((got.kind, got.form), ("unown", form))
        for kind, weather in (("meteo", "wind"), ("arceus", ""), ("regigigas", "")):
            w = self.world.spawn_wild(Vec2(5, 5), kind, 10, 1, 1, 1, 1, 1, weather=weather)
            got = client._ensure_t(2000 + w.id, _entity(w))
            self.assertEqual((got.kind, got.weather), (kind, weather))
        u = self.world.spawn_minion(Vec2(5, 5), 0, "mid", [], (0, 0, 0), minion_type=REGI_TYPE)
        self.assertEqual(client._ensure_t(3000, _entity(u)).minion_type, REGI_TYPE)
        act = P.dec_action(P.enc_action(7, P.ACT_VISION, x=3.5, y=4.0))
        self.assertEqual((act["seq"], act["kind"], act["x"], act["y"]),
                         (7, P.ACT_VISION, 3.5, 4.0))

    def test_every_unown_has_its_sprite(self):
        from engine.high_den import UNOWN_FORMS
        self.assertEqual(len(UNOWN_FORMS), 28)
        for form in UNOWN_FORMS:
            d = os.path.join(ROOT, "assets", "pokemon", "0201", "unown_" + form)
            for f in ("AnimData.xml", "Idle-Anim.png"):
                self.assertTrue(os.path.isfile(os.path.join(d, f)), (form, f))


if __name__ == "__main__":
    unittest.main()
