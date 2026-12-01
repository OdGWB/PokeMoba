"""Grafica della tana alta che non è un'unità (logica in engine/high_den.py):
la Chiave Regi a terra o in mano a chi la porta, e il piccolo Unown evocato
sulle torri.

Pixel art: la chiave è disegnata a mano (contorno, oro, gemma) e scalata
NEAREST, in cache; gli Unown usano il fotogramma Idle del loro sprite, in cache.
A ogni frame solo blit e pochi cerchi.
"""
from __future__ import annotations

import math

import pygame

import config

from .sprites.spritesheet import load_pokemon_animations, unown_dir

# Chiave Regi (11x18): o = contorno, d = oro scuro, y = oro, w = luce, r = gemma.
_KEY = (
    "...ooooo...",
    "..owwyydo..",
    ".owyooodyo.",
    ".oyorrroyo.",
    ".oyorrroyo.",
    ".oyyooodyo.",
    "..oyyyydo..",
    "...ooyoo...",
    "....oyo....",
    "....oyo....",
    "....oyo....",
    "....oyyoo..",
    "....oydyo..",
    "....oyooo..",
    "....oyyoo..",
    "....oydyo..",
    "....oyooo..",
    "....ooo....",
)
_KEY_COLS = {"o": (44, 30, 10), "d": (190, 128, 30), "y": (246, 200, 70),
             "w": (255, 248, 200), "r": (222, 60, 60)}
GOLD = (255, 214, 90)
_key_cache: dict = {}
_unown_cache: dict = {}


def key_icon(scale: int = 1) -> pygame.Surface:
    s = _key_cache.get(scale)
    if s is None:
        s = pygame.Surface((len(_KEY[0]), len(_KEY)), pygame.SRCALPHA)
        for y, row in enumerate(_KEY):
            for x, ch in enumerate(row):
                if ch in _KEY_COLS:
                    s.set_at((x, y), _KEY_COLS[ch])
        s = pygame.transform.scale(s, (s.get_width() * scale, s.get_height() * scale))
        _key_cache[scale] = s
    return s


def _unown_frame(form: str):
    """Primo fotogramma Idle di quell'Unown ritagliato sul disegno (o None)."""
    if form not in _unown_cache:
        aset = load_pokemon_animations(unown_dir(form))
        anim = aset.get("Idle") if aset is not None else None
        img = anim.frames[0][0] if anim is not None else None
        _unown_cache[form] = img.subsurface(img.get_bounding_rect()).copy() if img else None
    return _unown_cache[form]


def draw_key(surface, camera, k, now) -> None:
    """Chiave a terra: fluttua dentro un anello che si svuota con il tempo rimasto."""
    ts = config.TILE_SIZE
    x, y = camera.world_to_screen(k["pos"].x * ts, k["pos"].y * ts)
    col = config.TEAM_COLORS.get(k["team"], GOLD)
    left = max(0.0, min(1.0, (k["end"] - now) / max(0.1, k["end"] - k["start"])))
    box = pygame.Rect(x - 15, y - 7, 30, 14)
    pygame.draw.ellipse(surface, (20, 22, 26), box.inflate(2, 2), 3)
    if left > 0.0:
        a0 = math.pi / 2
        pygame.draw.arc(surface, col, box, a0, a0 + 2 * math.pi * left, 2)
    img = key_icon()
    bob = int(round(2 * math.sin(now * 3.0)))
    surface.blit(img, (x - img.get_width() // 2, y - img.get_height() - 3 + bob))


def draw_carrier(surface, camera, p) -> None:
    """Piccola chiave accanto alla barra della vita di chi la porta."""
    ts = config.TILE_SIZE
    x, y = camera.world_to_screen(p.pos.x * ts, p.pos.y * ts)
    r = int(p.radius * ts)
    img = key_icon()
    surface.blit(img, (x + max(7, r) + 4, y - 2 * r - 15))


def draw_ally(surface, camera, a, now) -> None:
    """Piccolo Unown evocato: compare, fluttua accanto alla torre e svanisce."""
    img = _unown_frame(a["form"])
    if img is None:
        return
    ts = config.TILE_SIZE
    x, y = camera.world_to_screen(a["pos"].x * ts, a["pos"].y * ts)
    fade = min(1.0, (now - a["start"]) / 0.3, (a["end"] - now) / 0.4)
    if fade <= 0.0:
        return
    col = config.TEAM_COLORS.get(a["team"], GOLD)
    pygame.draw.ellipse(surface, col, pygame.Rect(x - 9, y - 4, 18, 8), 1)
    bob = int(round(2 * math.sin(now * 5.0)))
    img.set_alpha(int(255 * fade))
    surface.blit(img, (x - img.get_width() // 2, y - img.get_height() - 6 + bob))


def draw(surface, camera, world, m, now, seen, unit_seen) -> None:
    """Tutto quanto sopra, dallo stato della partita (offline e online uguale)."""
    for k in getattr(m, "regi_keys", ()):
        if seen(k["pos"], k["team"]):
            draw_key(surface, camera, k, now)
    for a in getattr(m, "unown_allies", ()):
        if seen(a["pos"], a["team"]):
            draw_ally(surface, camera, a, now)
    for p in world.pokemons():
        if p.alive and p.regi_key_until > now and unit_seen(p):
            draw_carrier(surface, camera, p)
