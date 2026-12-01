"""Controllo diretto dei bot: una politica esterna (es. una rete addestrata) guida i bot con gli
stessi comandi di un giocatore umano. Spento di default: si accende solo se qualcuno mette
`match.rl_hands = Hands(match, cervelli)` (vedi tests/test_bot_direct.py).
Per ogni bot controllato, a ogni tick:
  1. chiede un'azione al suo cervello (`brain.act(match, p, mani)`; None = continua con l'ultima);
  2. traduce l'azione in comandi veri (sim/commands.py) applicati da sim.Simulation._apply,
     cioe' esattamente come i clic e i tasti di un giocatore (A*, aggancio, richiamo, smite...);
  3. esegue il Pokemon con Match._ai_player, come quello del giocatore.
Negozio, punti mossa, scelte d'evoluzione e lumi restano automatici (come per gli altri bot);
un lume nemico si rompe solo con l'ordine ("attack", id).

Azione (dict, chiavi facoltative):
  "move": None | "stop" | ("dir", dx, dy) | ("click", x, y) | ("attack", id) | ("amove", x, y)
  "cast": None | (slot, x, y)      slot in Q/W/E/R
  "smite": bool, "recall": bool, "key": bool (Chiave Regi)
Antitremolio:
  - direzione WASD: media esponenziale nel tempo (costante TAU_DIR s), il punto mirato si rinnova
    a ogni tick a DIR_REACH tile nella direzione media;
  - clic: un nuovo ordine solo se il punto si sposta di oltre CLICK_EPS tile (o cambia tipo d'ordine);
  - attacco: un nuovo ordine solo se cambia il bersaglio.
"""
from __future__ import annotations

import math

TAU_DIR = 0.2        # s: costante di tempo della media della direzione (0.95 a tick a 30 Hz = 0.65 s)
DIR_REACH = 1.5      # tile: quanto avanti si "tiene premuto" nella direzione
CLICK_EPS = 1.0      # tile: clic piu' vicini di cosi' al precedente non rinnovano l'ordine
DIR_EPS = 0.15       # sotto questa norma la direzione media vale "fermo"


class Hands:
    """Mani dei bot controllati da una o piu' politiche ("cervelli", ognuno con i suoi `ids`).
    A ogni tick: `brain.act(match, p, hand)` -> azione (dict) se e' il momento di decidere,
    altrimenti None (= continua con l'ultima). Il ritmo (10 Hz) e il raggruppamento dei bot in
    un'unica chiamata alla rete li decide il cervello."""

    def __init__(self, match, brains):
        from sim.simulation import Simulation
        self.match = match
        self.by_id = {i: b for b in brains for i in b.ids}
        self.ids = set(self.by_id)
        self.sim = Simulation(match.world, 0.0, match)    # solo per _apply: niente step
        self.st = {}                                       # id -> stato delle mani
        self.seq = 0

    # --- comandi ------------------------------------------------------------------------
    def _cmd(self, cls, p, **kw):
        self.seq += 1
        self.sim._apply(cls(seq=self.seq, entity_id=p.id, **kw))

    def _state(self, p):
        s = self.st.get(p.id)
        if s is None:
            s = self.st[p.id] = {"act": {}, "dir": [0.0, 0.0], "mode": None, "click": None, "tgt": None}
        return s

    def step(self, p, dt: float) -> None:
        """Un tick del bot `p` (chiamato da Match.update al posto della sua IA)."""
        m = self.match
        s = self._state(p)
        a = self.by_id[p.id].act(m, p, s)
        if a is not None:
            s["act"] = a
            self._apply_discrete(p, s, a)
        self._apply_dir(p, s, dt)
        m._ai_player(p, dt)

    def _apply_discrete(self, p, s, a) -> None:
        from sim.commands import (AttackCommand, AttackMoveCommand, CastMoveCommand, MoveCommand,
                                  RecallCommand, SmiteCommand, StopCommand)
        mv = a.get("move")
        if mv is not None:
            kind = mv if isinstance(mv, str) else mv[0]
            if kind == "stop":
                if s["mode"] != "stop":
                    self._cmd(StopCommand, p)
                s["mode"], s["click"], s["tgt"] = "stop", None, None
            elif kind == "dir":
                if s["mode"] != "dir":
                    s["dir"] = [0.0, 0.0]        # nuova pressione: la media riparte da ferma
                s["mode"], s["click"], s["tgt"] = "dir", None, None
                s["want"] = (float(mv[1]), float(mv[2]))
            elif kind in ("click", "amove"):
                x, y = float(mv[1]), float(mv[2])
                c = s["click"]
                if s["mode"] != kind or c is None or math.hypot(x - c[0], y - c[1]) > CLICK_EPS:
                    self._cmd(MoveCommand if kind == "click" else AttackMoveCommand, p, x=x, y=y)
                    s["click"] = (x, y)
                s["mode"], s["tgt"] = kind, None
            elif kind == "attack":
                tid = int(mv[1])
                if s["mode"] != "attack" or s["tgt"] != tid:
                    self._cmd(AttackCommand, p, target_id=tid)
                s["mode"], s["tgt"], s["click"] = "attack", tid, None
        if a.get("recall") and not p.recalling:
            self._cmd(RecallCommand, p)
            s["mode"], s["click"], s["tgt"] = "stop", None, None     # il richiamo ferma il Pokemon
        if a.get("smite"):
            self._cmd(SmiteCommand, p)
        if a.get("key") and p.regi_key_until > self.match.time:
            from sim.commands import VisionCommand   # Chiave Regi (tasto V)
            self._cmd(VisionCommand, p)
        c = a.get("cast")
        if c is not None:
            self._cmd(CastMoveCommand, p, slot=c[0], x=float(c[1]), y=float(c[2]))

    def _apply_dir(self, p, s, dt: float) -> None:
        """WASD: media esponenziale della direzione voluta, ordine di movimento a ogni tick."""
        if s["mode"] != "dir":
            return
        from sim.commands import MoveCommand, StopCommand
        wx, wy = s.get("want", (0.0, 0.0))
        k = 1.0 - math.exp(-dt / TAU_DIR)
        d = s["dir"]
        d[0] += k * (wx - d[0])
        d[1] += k * (wy - d[1])
        n = math.hypot(d[0], d[1])
        if n < DIR_EPS:
            if p.path:
                self._cmd(StopCommand, p)
            return
        tx, ty = p.pos.x + DIR_REACH * d[0] / n, p.pos.y + DIR_REACH * d[1] / n
        if p.recalling:
            return                     # tenere premuto non interrompe un richiamo appena chiesto
        self._cmd(MoveCommand, p, x=tx, y=ty)


def direct_step(match, p, dt: float) -> bool:
    """Gancio per Match.update: True se il bot `p` e' guidato dalle mani di una politica."""
    h = match.__dict__.get("rl_hands")
    if h is None or p.id not in h.ids:
        return False
    h.step(p, dt)
    return True
