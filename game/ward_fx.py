"""Grafica dello slot visione (logica in engine/wards.py): Lumi, Lume
Rivelatore, Spettrosonda e icone per HUD e negozio.

Pixel art: gli sprite sono disegnati a mano (luce da in alto a sinistra) e
messi in cache per squadra e stato; l'ombra cade in basso a destra. A ogni
frame solo blit, una scansione ruotata (in cache) e pochi pixel per i colpi.
"""
from __future__ import annotations

import math

import pygame

import config

# o = contorno, K/k/q = legno (luce/medio/ombra), M/m = metallo, T/t = colore di
# squadra, G/g/e = vetro (luce/medio/bordo), p = pupilla, w = riflesso.
_LUME = (
    "....ooo....",
    "..ooGGgoo..",
    ".oGwGGggeo.",
    ".oGGpppgeo.",
    "oGGgpppgeeo",
    "oGGgpwpgeeo",
    ".oGgpppgeo.",
    ".oggggeeeo.",
    "..ooeeeoo..",
    "..oMMmmmo..",
    "...oKkqo...",
    "...oTTto...",
    "...oTtto...",
    "...oKkqo...",
    "...oKkqo...",
    "..oKkkqqo..",
    ".oKkoooqqo.",
    ".ooo...ooo.",
)
# S/s/d = pietra, C/c/x = cristallo (luce/medio/ombra).
_RIVELATORE = (
    "......o......",
    ".....oCo.....",
    "....oCwco....",
    "...oCwccxo...",
    "..oCCwccxxo..",
    ".oCCccpccxxo.",
    ".oCccpppcxxo.",
    "..occcpccxo..",
    "...occccxo...",
    "....ocxxo....",
    "..ooooxoooo..",
    ".oSSSSssddso.",
    "..oTTTTtttto.",
    "...oSSsddo...",
    "...oSssddo...",
    "..oSSssdddo..",
    ".oSSsssddddo.",
    ".oooooooooooo",
)
# Spettrosonda: una lente con manico (solo icona).
_SONDA = (
    "....ooooo....",
    "..ooMMMmmoo..",
    ".oMMrrrrrmmo.",
    ".oMrwwRRrrmo.",
    "oMrwwRRRRrrmo",
    "oMrwRRRRRrrmo",
    "oMrRRRRRrrrmo",
    ".omrRRrrrrmo.",
    ".ommrrrrrmmo.",
    "..oommmmmoo..",
    "....oooooKo..",
    "........oKko.",
    ".........oKko",
    "..........oko",
    "...........o.",
)
_BASE_COLS = {
    "o": (14, 12, 16), "K": (140, 104, 66), "k": (104, 76, 48), "q": (68, 48, 34),
    "M": (196, 190, 160), "m": (122, 116, 94), "S": (150, 150, 158),
    "s": (110, 110, 122), "d": (70, 70, 84), "w": (252, 255, 240),
    "r": (150, 40, 52), "R": (226, 84, 90),
}
_GLASS = {"ward": {"G": (214, 250, 150), "g": (150, 214, 84), "e": (82, 138, 60),
                   "p": (22, 52, 30)},
          "control": {"C": (255, 168, 220), "c": (224, 84, 166), "x": (140, 40, 112),
                      "p": (62, 10, 52)}}
GLOW = {"ward": (170, 245, 90), "control": (240, 100, 190)}
ENEMY = (240, 70, 60)
SWEEP = (240, 86, 80)

_cache: dict = {}


def _shade(col, k: float):
    return tuple(max(0, min(255, int(c * k))) for c in col)


def _paint(rows, cols) -> pygame.Surface:
    s = pygame.Surface((max(len(r) for r in rows), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            c = cols.get(ch)
            if c is not None:
                s.set_at((x, y), c)
    return s


def sprite(kind: str, team: int, off: bool = False) -> pygame.Surface:
    """Sprite a risoluzione nativa; `off` = accecato (spento, in grigio)."""
    key = (kind, team, off)
    s = _cache.get(key)
    if s is None:
        tc = config.TEAM_COLORS.get(team, (200, 200, 200))
        cols = dict(_BASE_COLS)
        cols.update(_GLASS[kind])
        cols["T"], cols["t"] = tc, _shade(tc, 0.6)
        if off:
            for ch in _GLASS[kind]:
                r, g, b = cols[ch]
                v = int((r * 3 + g * 5 + b * 2) / 16)
                v = min(240, v + 28)      # chiaro: si deve leggere sul bosco
                cols[ch] = (v, v, v + 12)
        rows = _RIVELATORE if kind == "control" else _LUME
        s = _cache[key] = _paint(rows, cols)
    return s


def icon(kind: str, side: int) -> pygame.Surface:
    """Icona per HUD e negozio: "ward", "sweeper" o "control", dentro side x side."""
    key = ("icon", kind, side)
    s = _cache.get(key)
    if s is None:
        if kind == "sweeper":
            base = _paint(_SONDA, _BASE_COLS)
        else:      # solo la testa (occhio / cristallo): si legge anche piccola
            rows = _RIVELATORE[:12] if kind == "control" else _LUME[:11]
            cols = dict(_BASE_COLS)
            cols.update(_GLASS[kind])
            base = _paint(rows, cols)
        k = max(1, side // max(base.get_size()))
        big = pygame.transform.scale(base, (base.get_width() * k, base.get_height() * k))
        s = pygame.Surface((side, side), pygame.SRCALPHA)
        s.blit(big, ((side - big.get_width()) // 2, (side - big.get_height()) // 2))
        _cache[key] = s
    return s


def _glow(kind: str) -> pygame.Surface:
    """Alone a gradini (pixel art: tre dischi, niente sfumature continue)."""
    key = ("glow", kind)
    s = _cache.get(key)
    if s is None:
        small = pygame.Surface((14, 14), pygame.SRCALPHA)
        for r, a in ((7, 40), (5, 66), (3, 104)):
            pygame.draw.circle(small, (*GLOW[kind], a), (7, 7), r)
        s = _cache[key] = pygame.transform.scale(small, (28, 28))
    return s


def _shadow() -> pygame.Surface:
    s = _cache.get("shadow")
    if s is None:
        s = pygame.Surface((18, 8), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (0, 0, 0, 120), s.get_rect())
        _cache["shadow"] = s
    return s


def draw_ward(surface, w, gx: int, gy: int, now: float, player_team: int):
    """Un lume coi piedi in (gx, gy). Ritorna (sprite, x, y) per il clic."""
    own = w.team == player_team
    off = bool(w.disabled)
    img = sprite(w.kind, w.team, off)
    x, y = gx - img.get_width() // 2, gy - img.get_height() + 3
    if own and w.expires_until > 0.0:
        # Anello a terra che si svuota col tempo rimasto (solo ai propri).
        left = max(0.0, min(1.0, (w.expires_until - now)
                            / max(0.1, w.expires_until - w.born)))
        box = pygame.Rect(gx - 11, gy - 5, 22, 11)
        pygame.draw.ellipse(surface, (12, 16, 14), box, 1)
        if left > 0.0:
            a0 = math.pi / 2
            pygame.draw.arc(surface, GLOW[w.kind], box, a0, a0 + 2 * math.pi * left, 1)
    elif not own:
        # Lume nemico: cerchio rosso a terra, che pulsa se e' stato scoperto.
        grow = int(2 * (0.5 + 0.5 * math.sin(now * 7.0))) if w.revealed else 0
        pygame.draw.ellipse(surface, ENEMY,
                            pygame.Rect(gx - 11 - grow, gy - 5 - grow // 2,
                                        22 + 2 * grow, 11 + grow), 1)
    surface.blit(_shadow(), (gx - 5, gy - 3))      # luce da in alto a sinistra
    bob = int(round(math.sin(now * 2.6 + w.id)))   # il lume respira di un pixel
    if not off:
        g = _glow(w.kind)
        g.set_alpha(int(170 + 85 * math.sin(now * 3.0 + w.id)))
        surface.blit(g, (gx - 14, y + 5 - 14 + bob))
    # Un proprio Lume gia' invisibile ai nemici e' un po' trasparente.
    img.set_alpha(215 if own and w.hidden else 255)
    surface.blit(img, (x, y))
    # Colpi rimasti: tacche sopra il lume.
    n = max(1, int(w.max_hp))
    bx = gx - (n * 5 - 1) // 2
    full = GLOW[w.kind] if own else ENEMY
    for i in range(n):
        r = pygame.Rect(bx + i * 5, y - 5, 4, 3)
        pygame.draw.rect(surface, (10, 10, 12), r.inflate(2, 2))
        pygame.draw.rect(surface, full if i < w.hp else (58, 58, 66), r)
    if off and not own:    # accecato: due scintille che girano sull'occhio
        for i in range(2):
            a = now * 6.0 + i * math.pi
            surface.fill((255, 220, 200), (gx + int(7 * math.cos(a)),
                                           y + 5 + int(4 * math.sin(a)), 2, 2))
    return img, x, y


_SWEEP_STEPS = 24


def _sweep_surf(radius_px: int, step: int) -> pygame.Surface:
    """Anello tratteggiato + spicchio della scansione nella posizione `step`,
    disegnato a meta' risoluzione e ingrandito (pixel da 2)."""
    key = ("sweep", radius_px, step)
    s = _cache.get(key)
    if s is None:
        r = radius_px // 2
        small = pygame.Surface((2 * r + 2, 2 * r + 2), pygame.SRCALPHA)
        c = (r + 1, r + 1)
        head = 2 * math.pi * step / _SWEEP_STEPS
        for k, a in ((0, 62), (1, 40), (2, 22)):      # scia a gradini
            a1 = head - k * 0.22
            pts = [c] + [(c[0] + r * math.cos(a1 - 0.22 * j / 4),
                          c[1] + r * math.sin(a1 - 0.22 * j / 4)) for j in range(5)]
            pygame.draw.polygon(small, (*SWEEP, a), pts)
        pygame.draw.line(small, (255, 190, 170, 105), c,
                         (c[0] + r * math.cos(head), c[1] + r * math.sin(head)), 1)
        box = pygame.Rect(1, 1, 2 * r, 2 * r)
        for i in range(36):
            a0 = 2 * math.pi * i / 36
            pygame.draw.arc(small, (*SWEEP, 150), box, a0, a0 + 0.11, 1)
        s = _cache[key] = pygame.transform.scale(
            small, (small.get_width() * 2, small.get_height() * 2))
    return s


def draw_sweep(surface, gx: int, gy: int, now: float, radius_tiles: float, ts: int) -> None:
    """Spettrosonda attiva attorno a un Pokemon (a terra, sotto le unita')."""
    s = _sweep_surf(int(radius_tiles * ts), int(now * 20) % _SWEEP_STEPS)
    surface.blit(s, (gx - s.get_width() // 2, gy - s.get_height() // 2))
