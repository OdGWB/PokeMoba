"""Sigilli e Archeorisveglio: i premi permanenti dei leggendari meteo.

Chi sconfigge un leggendario meteo (ultimo colpo di un Pokémon) dà alla propria
squadra un SIGILLO, permanente e cumulabile:
  - Groudon ("sun"), Sigillo della Terra: più Attacco e Att. Sp.
  - Kyogre ("rain"), Sigillo del Mare: rigenerazione degli HP mancanti.
  - Rayquaza ("wind"), Sigillo del Cielo: più velocità di movimento.
La PRIMA squadra che arriva a 3 Sigilli ottiene l'ARCHEORISVEGLIO del
leggendario che le ha dato il terzo:
  - ArcheoGroudon: le mosse fanno eruttare il terreno sotto i nemici colpiti.
  - ArcheoKyogre: scendendo sotto metà HP si ottiene un grande scudo.
  - Mega Rayquaza: dopo l'ultimate si è rapidissimi e si attraversano le unità.
Da quel momento i leggendari non danno più Sigilli a nessuno (restano oro,
esperienza e meteo).

I Sigilli della squadra stanno in `self.seals`; su ogni Pokémon se ne tiene una
copia (seal_earth/sea/sky, awakening) che il resto del motore legge.
"""
from __future__ import annotations

import config
from .entities import Minion, Pokemon, Wild
from .vec import Vec2

SEAL_NAMES = {"sun": "Sigillo della Terra", "rain": "Sigillo del Mare",
              "wind": "Sigillo del Cielo"}
AWAKENING_NAMES = {"sun": "ArcheoGroudon", "rain": "ArcheoKyogre", "wind": "Mega Rayquaza"}
TEAM_NAMES = {0: "blu", 1: "rossa"}
# Danni tipati che non sono "una mossa che colpisce": stati a tempo e attacchi
# base con munizioni o artigli di un tipo.
_NOT_MOVES = ("Veleno", "Scottatura", "Attacco base")


class SealsMixin:
    def _init_seals(self) -> None:
        self.seals: dict[int, list[str]] = {0: [], 1: []}  # in ordine di conquista
        self.awakened_team: int | None = None
        self.eruptions: list[dict] = []          # eruzioni in arrivo (ArcheoGroudon)
        self._eruption_cd: dict[int, float] = {}  # id bersaglio -> quando può rieruttare
        self._erupting = False                   # l'eruzione non ne innesca un'altra

    # --- Sigilli -------------------------------------------------------------
    def grant_seal(self, team: int, weather: str) -> None:
        """Dà alla squadra il Sigillo di quel leggendario (niente dopo il primo
        Archeorisveglio della partita)."""
        if self.awakened_team is not None or team not in self.seals:
            return
        got = self.seals[team]
        got.append(weather)
        self.announce(f"{SEAL_NAMES[weather]} alla squadra {TEAM_NAMES[team]} "
                      f"({len(got)}/{config.SEALS_FOR_AWAKENING})", team)
        if len(got) >= config.SEALS_FOR_AWAKENING:
            self.awakened_team = team
            self.announce(f"ARCHEORISVEGLIO: {AWAKENING_NAMES[weather]} per la "
                          f"squadra {TEAM_NAMES[team]}!", team)
        for p in self.world.pokemons():
            if p.team != team:
                continue
            p.seal_earth = got.count("sun")
            p.seal_sea = got.count("rain")
            p.seal_sky = got.count("wind")
            if self.awakened_team == team:
                p.awakening = weather
            self._recompute_stats(p)

    @staticmethod
    def _seal_power(p) -> float:
        """Moltiplicatore del Sigillo della Terra su Attacco e Att. Sp."""
        return 1.0 + config.SEAL_EARTH_POWER * p.seal_earth

    # --- ArcheoGroudon -------------------------------------------------------
    def _earth_on_damage(self, attacker, target, dmg_type) -> None:
        """Una mossa (danno tipato) di chi ha ArcheoGroudon colpisce un nemico:
        sotto di lui il terreno erutta dopo un attimo."""
        if (dmg_type is None or self._erupting or not isinstance(attacker, Pokemon)
                or attacker.awakening != "sun" or self._dmg_label in _NOT_MOVES
                or not isinstance(target, (Pokemon, Minion, Wild))
                or target.team == attacker.team):
            return
        if self._eruption_cd.get(target.id, -1.0) > self.time:
            return
        self._eruption_cd[target.id] = self.time + config.EARTH_ERUPT_COOLDOWN
        pos = Vec2(target.pos.x, target.pos.y)
        self.eruptions.append({"pos": pos, "team": attacker.team, "src": attacker.id,
                               "at": self.time + config.EARTH_ERUPT_DELAY})
        self.fx_events.append({"kind": "buff", "c": (pos.x, pos.y), "mtype": "Ground",
                               "radius": config.EARTH_ERUPT_RADIUS})   # preavviso

    def _update_eruptions(self, dt: float) -> None:
        if not self.eruptions:
            return
        due = [e for e in self.eruptions if e["at"] <= self.time]
        if not due:
            return
        self.eruptions = [e for e in self.eruptions if e["at"] > self.time]
        for e in due:
            src = self.world.get(e["src"])
            if src is None:
                continue
            c = e["pos"]
            self.fx_events.append({"kind": "area", "c": (c.x, c.y), "mtype": "Fire",
                                   "radius": config.EARTH_ERUPT_RADIUS})
            raw = config.EARTH_ERUPT_BASE + config.EARTH_ERUPT_PER_LEVEL * src.level
            hit = [u for u in self.world.combatants()
                   if isinstance(u, (Pokemon, Minion, Wild)) and u.alive
                   and u.team != e["team"]
                   and u.pos.dist(c) <= config.EARTH_ERUPT_RADIUS + u.radius]
            prev, self._dmg_label = self._dmg_label, "Eruzione"
            self._erupting = True
            try:
                for u in hit:
                    if u.alive:
                        self._deal_damage(src, u, self._mitigate_hit(src, u, raw, magic=True),
                                          dmg_type="Ground")
            finally:
                self._erupting = False
                self._dmg_label = prev

    # --- ArcheoKyogre --------------------------------------------------------
    def _sea_on_incoming(self, target, amount: float) -> None:
        """Prima che il danno arrivi: se porterebbe sotto metà HP, scatta il
        grande scudo (che assorbe già questo colpo)."""
        if (not isinstance(target, Pokemon) or target.awakening != "rain" or amount <= 0.0
                or target.sea_shield_ready_at > self.time):
            return
        shield = target.shield if target.shield_until > self.time else 0.0
        if target.hp - max(0.0, amount - shield) >= target.max_hp * config.SEA_SHIELD_THRESHOLD:
            return
        target.sea_shield_ready_at = self.time + config.SEA_SHIELD_COOLDOWN
        self._apply_shield(target, shield + target.max_hp * config.SEA_SHIELD_FRAC,
                           config.SEA_SHIELD_DURATION)
        self.fx_events.append({"kind": "buff", "c": (target.pos.x, target.pos.y),
                               "mtype": "Water", "radius": 1.2})

    # --- Mega Rayquaza -------------------------------------------------------
    def _sky_on_ult(self, p) -> None:
        if p.awakening != "wind":
            return
        p.sky_rush_until = self.time + config.SKY_RUSH_DURATION
        self.fx_events.append({"kind": "buff", "c": (p.pos.x, p.pos.y),
                               "mtype": "Flying", "radius": 1.2})
