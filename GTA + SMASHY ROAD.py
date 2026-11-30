#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NEON COAST: WANTED
An open-world driving / police-chase game in Python + Pygame.

Run:      python neon_coast.py
Requires: pip install pygame

CONTROLS
  Drive:   W/Up accelerate | S/Down brake+reverse | A/D or Left/Right steer
           SPACE handbrake (drift) | E enter / exit vehicle | P or ESC pause
  On foot: WASD / arrows move | SHIFT sprint | swim by walking into water
  Garage:  Arrows / mouse to choose, TAB changes tab, ENTER starts the game

Run `python neon_coast.py --selftest` to run the built-in automated tests.
"""
import math
import random
import json
import os
import sys
import time
from collections import deque, OrderedDict

import pygame

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
TILE = 40
SCREEN_W, SCREEN_H = 1280, 720
FPS = 60
SAVE_NAME = "neon_coast_save.json"

GRASS, ROAD, SIDEWALK, BUILDING, WATER, SAND, WALL, PARK, LOT, CONCRETE = range(10)
TILE_COL = {GRASS: (70, 128, 64), ROAD: (52, 54, 60), SIDEWALK: (150, 150, 152),
            BUILDING: (86, 86, 96), WATER: (28, 96, 160), SAND: (226, 208, 150),
            WALL: (44, 44, 52), PARK: (82, 150, 72), LOT: (68, 70, 76),
            CONCRETE: (118, 118, 120)}
SOLID_CAR = (BUILDING, WATER, WALL)
SOLID_FOOT = (BUILDING, WALL)

BORDER, CELLS, BLOCK, HWY = 2, 8, 9, 3

# Wanted tiers: score thresholds that raise the danger level
TIER_SCORE = (0, 2500, 6000, 11000)
TIER_NAMES = ("REGULAR POLICE", "TACTICAL RESPONSE", "MILITARY RESPONSE", "ALIEN INVASION")
TIER_COLORS = ((80, 140, 255), (255, 190, 40), (255, 90, 50), (190, 80, 255))
ALIEN_SURVIVE_TIME = 180.0   # survive this long in the final level to win


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def wrap_angle(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


def mix(c1, c2, t):
    return (int(c1[0] + (c2[0] - c1[0]) * t), int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t))


def shade(c, f):
    return (clamp(int(c[0] * f), 0, 255), clamp(int(c[1] * f), 0, 255), clamp(int(c[2] * f), 0, 255))


# ----------------------------------------------------------------------------
# Vehicle and character data
# ----------------------------------------------------------------------------
class Spec:
    """Vehicle specification. Stats are 1-10 and are converted to physics values."""

    def __init__(self, vid, name, style, speed, acc, dur, hand, brk, mass, L, W, color,
                 desc="", rarity="starter", offroad=False):
        self.id, self.name, self.style = vid, name, style
        self.speed, self.acc, self.dur, self.hand, self.brk = speed, acc, dur, hand, brk
        self.mass, self.L, self.W, self.color = mass, L, W, color
        self.desc, self.rarity, self.offroad = desc, rarity, offroad
        self.maxspeed = 230 + speed * 32
        self.accel = 150 + acc * 38
        self.maxhp = 40 + dur * 22
        self.brake = 300 + brk * 60
        self.turn = 1.5 + hand * 0.18
        self.grip = 4.0 + hand * 0.7


VEHICLES = [
    Spec("hatch", "Rookie Hatch", "hatch", 6, 6, 4, 7, 6, 1.0, 54, 28, (240, 190, 50),
         "Nimble starter. Light and forgiving."),
    Spec("muscle", "Muscle Bull", "muscle", 8, 9, 6, 5, 5, 1.4, 62, 30, (200, 40, 45),
         "Huge acceleration, loose rear end."),
    Spec("suv", "Trail SUV", "suv", 6, 6, 7, 5, 6, 1.6, 62, 32, (70, 90, 120),
         "Sturdy family tank. Good durability."),
    Spec("van", "Cargo Van", "van", 4, 4, 7, 3, 4, 1.9, 72, 32, (225, 225, 230),
         "Slow, heavy and tough. Great for shoving.", "common"),
    Spec("sport", "Apex GT", "sport", 8, 8, 4, 8, 7, 1.0, 56, 28, (40, 120, 235),
         "Precision sports car with sharp turning.", "uncommon"),
    Spec("offroad", "Dune Raider", "offroad", 6, 7, 6, 6, 5, 1.5, 60, 32, (60, 150, 70),
         "Barely slows down on grass and sand.", "uncommon", True),
    Spec("super", "Velocity X", "super", 10, 10, 3, 8, 8, 1.0, 60, 28, (255, 60, 200),
         "Supercar. Insanely fast, very fragile.", "rare"),
    Spec("heavy", "Road Titan", "heavy", 5, 5, 10, 3, 3, 3.2, 86, 38, (235, 140, 30),
         "Heavy-duty truck. Crushes everything.", "rare"),
    Spec("armored", "Bank Buster", "armored", 6, 5, 9, 4, 5, 3.6, 76, 36, (110, 116, 126),
         "Armored cash truck. Nearly unstoppable.", "rare"),
    Spec("phantom", "Neon Phantom", "phantom", 10, 9, 7, 9, 9, 1.7, 62, 30, (20, 20, 30),
         "Legendary prototype. Best at everything.", "legendary"),
]
VEH_BY_ID = {v.id: v for v in VEHICLES}
STARTERS = ("hatch", "muscle", "suv")

POLICE_SPECS = {
    "cruiser": Spec("cruiser", "Patrol Cruiser", "police", 6.2, 6.5, 4, 7, 7, 1.3, 58, 29, (20, 20, 28)),
    "interceptor": Spec("interceptor", "Interceptor", "police", 8.2, 9, 4, 8, 8, 1.2, 60, 28, (30, 30, 40)),
    "swat": Spec("swat", "SWAT Van", "swat", 6.5, 6.5, 8, 4, 5, 2.4, 72, 34, (45, 50, 62)),
    "jeep": Spec("jeep", "Military Jeep", "military", 7.5, 8, 5, 7, 6, 1.6, 60, 32, (80, 98, 60)),
    "apc": Spec("apc", "Armored APC", "apc", 6.4, 5.5, 10, 3, 4, 4.0, 84, 40, (72, 88, 56)),
    "pod": Spec("pod", "Alien Pod", "pod", 9.2, 10, 5, 9, 6, 1.4, 58, 34, (140, 60, 220)),
}
TRAFFIC_SPECS = [
    Spec("sedan", "Sedan", "sedan", 4.2, 4.5, 3, 6, 5, 1.0, 56, 28, (150, 150, 150)),
    Spec("compact", "Compact", "hatch", 4.0, 4.5, 3, 7, 5, 0.9, 50, 27, (150, 150, 150)),
    Spec("pickup", "Pickup", "pickup", 4.0, 4, 5, 4, 4, 1.7, 68, 32, (150, 150, 150)),
    Spec("bus", "City Bus", "bus", 3.0, 2.5, 8, 2, 3, 3.4, 100, 38, (230, 170, 40)),
]
TRAFFIC_COLORS = [(190, 190, 195), (30, 30, 38), (170, 40, 40), (50, 90, 170), (230, 220, 200),
                  (60, 130, 90), (210, 120, 40), (120, 70, 150), (200, 200, 60)]

CHARACTERS = {
    "rookie": dict(name="Rookie", health=100, run=150, swim=80, drive=1.00,
                   special="No special advantage - a reliable all-rounder.", skin=(235, 190, 150),
                   shirt=(220, 60, 60), rarity="starter"),
    "racer": dict(name="Dash", health=90, run=165, swim=85, drive=1.12,
                  special="Drift Master: drift points are doubled.", skin=(200, 150, 110),
                  shirt=(240, 200, 40), rarity="uncommon"),
    "swimmer": dict(name="Marina", health=95, run=150, swim=135, drive=1.00,
                    special="Aquatic: swims like a dolphin.", skin=(240, 205, 175),
                    shirt=(40, 190, 200), rarity="uncommon"),
    "tank": dict(name="Brick", health=160, run=135, swim=70, drive=0.95,
                 special="Heavy Hitter: takes 25% less crash damage.", skin=(150, 105, 75),
                 shirt=(90, 90, 100), rarity="rare"),
    "ghost": dict(name="Shade", health=100, run=170, swim=100, drive=1.05,
                  special="Low Profile: wanted heat builds 40% slower.", skin=(225, 190, 160),
                  shirt=(40, 40, 55), rarity="rare"),
    "lucky": dict(name="Lucky Lou", health=100, run=155, swim=90, drive=1.00,
                  special="Lucky: far better odds on mystery gifts.", skin=(235, 195, 160),
                  shirt=(70, 200, 90), rarity="rare"),
}
CHAR_ORDER = ["rookie", "racer", "swimmer", "tank", "ghost", "lucky"]

UPGRADE_INFO = {
    "health": ("Health", 10, "+10 max health per level"),
    "run": ("Run Speed", 10, "+4% running speed per level"),
    "swim": ("Swim Speed", 10, "+6% swimming speed per level"),
    "drive": ("Driving Skill", 10, "+2.5% handling & acceleration per level"),
}

# Mystery gift table: (weight, kind, id, rarity)
GIFT_TABLE = [
    (14, "upgrade", "health", "common"), (14, "upgrade", "run", "common"),
    (14, "upgrade", "swim", "common"), (14, "upgrade", "drive", "common"),
    (9, "vehicle", "van", "common"),
    (8, "vehicle", "sport", "uncommon"), (8, "vehicle", "offroad", "uncommon"),
    (7, "char", "racer", "uncommon"), (7, "char", "swimmer", "uncommon"),
    (3, "vehicle", "super", "rare"), (3, "vehicle", "heavy", "rare"),
    (3, "vehicle", "armored", "rare"), (2, "char", "tank", "rare"),
    (2, "char", "ghost", "rare"), (2, "char", "lucky", "rare"),
    (1.2, "vehicle", "phantom", "legendary"),
]
RARITY_COL = {"common": (170, 190, 210), "uncommon": (90, 220, 120), "rare": (90, 150, 255),
              "legendary": (255, 190, 40), "starter": (200, 200, 200)}


# ----------------------------------------------------------------------------
# Save system
# ----------------------------------------------------------------------------
def default_save():
    return {"version": 1, "best_score": 0, "total_score": 0, "games": 0, "victories": 0,
            "vehicles": list(STARTERS), "characters": ["rookie"], "sel_vehicle": "hatch",
            "sel_char": "rookie", "upgrades": {"health": 0, "run": 0, "swim": 0, "drive": 0},
            "log": []}


def save_path():
    here = os.path.dirname(os.path.abspath(__file__))
    if os.access(here, os.W_OK):
        return os.path.join(here, SAVE_NAME)
    return os.path.join(os.path.expanduser("~"), SAVE_NAME)


def load_save(path=None):
    path = path or save_path()
    data = default_save()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k, v in data.items():
                if k in raw and type(raw[k]) == type(v):
                    data[k] = raw[k]
            for k in list(data["upgrades"]):
                try:
                    data["upgrades"][k] = clamp(int(raw.get("upgrades", {}).get(k, 0)), 0, 10)
                except (TypeError, ValueError, AttributeError):
                    data["upgrades"][k] = 0
    except (OSError, ValueError):
        pass
    data["vehicles"] = [v for v in data["vehicles"] if v in VEH_BY_ID]
    for s in STARTERS:
        if s not in data["vehicles"]:
            data["vehicles"].append(s)
    data["characters"] = [c for c in data["characters"] if c in CHARACTERS]
    if "rookie" not in data["characters"]:
        data["characters"].insert(0, "rookie")
    if data["sel_vehicle"] not in data["vehicles"]:
        data["sel_vehicle"] = "hatch"
    if data["sel_char"] not in data["characters"]:
        data["sel_char"] = "rookie"
    data["log"] = [str(x) for x in data["log"]][-40:]
    return data


def write_save(data, path=None):
    path = path or save_path()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------
# World
# ----------------------------------------------------------------------------
class Building:
    __slots__ = ("x", "y", "w", "h", "ht", "wall", "roof", "kind", "door", "units", "floors",
                 "helipad", "cx", "cy")

    def __init__(self, x, y, w, h, ht, wall, roof, kind, door, rng):
        self.x, self.y, self.w, self.h, self.ht = x, y, w, h, ht
        self.wall, self.roof, self.kind, self.door = wall, roof, kind, door
        self.cx, self.cy = x + w / 2, y + h / 2
        self.floors = max(1, int(ht // 30))
        self.helipad = False
        self.units = []
        for _ in range(rng.randint(1, 4) if ht > 60 else 0):
            self.units.append((rng.uniform(0.15, 0.7), rng.uniform(0.15, 0.7),
                               rng.uniform(0.1, 0.2), rng.uniform(0.1, 0.2)))


class Prop:
    __slots__ = ("x", "y", "kind", "r", "alive", "tilt")

    def __init__(self, x, y, kind):
        self.x, self.y, self.kind = x, y, kind
        self.r = PROP_SPEC[kind][0]
        self.alive = True
        self.tilt = 0.0


# kind: (radius, break speed, points)
PROP_SPEC = {"lamp": (5, 110, 30), "hydrant": (5, 90, 20), "trash": (6, 60, 10),
             "bench": (9, 100, 25), "tree": (10, 270, 40), "crate": (11, 110, 25),
             "cone": (4, 30, 5), "bush": (8, 70, 12)}

GLASS = [((70, 110, 150), (150, 190, 220)), ((60, 90, 130), (120, 160, 200)),
         ((90, 100, 120), (170, 180, 200)), ((50, 70, 100), (100, 130, 170)),
         ((100, 120, 110), (170, 200, 190))]
HOUSE_WALLS = [(230, 210, 170), (210, 150, 130), (170, 200, 220), (220, 220, 200), (200, 180, 210),
               (240, 190, 120)]
HOUSE_ROOFS = [(150, 70, 60), (90, 90, 110), (120, 80, 50), (70, 110, 90)]
IND_COLS = [((130, 130, 140), (170, 172, 180)), ((150, 120, 100), (190, 160, 130)),
            ((100, 120, 130), (150, 170, 180))]


def district(i, j):
    if 2 <= i <= 4 and 2 <= j <= 4:
        return "downtown"
    if (i, j) in ((1, 1), (5, 6), (6, 1)):
        return "park"
    if j >= 6 and i <= 3:
        return "industrial"
    if (i, j) in ((1, 3), (5, 2), (6, 5)):
        return "lots"
    return "houses"


class World:
    def __init__(self, seed=7):
        self.rng = rng = random.Random(seed)

        def axis():
            roads, blocks, pos = [], [], BORDER
            for k in range(CELLS):
                rw = 5 if k == HWY else 3
                roads.append((pos, rw))
                pos += rw + 1
                blocks.append(pos)
                pos += BLOCK + 1
            roads.append((pos, 3))
            pos += 3
            return roads, blocks, pos + BORDER

        self.roads_x, self.blocks_x, self.W = axis()
        self.roads_y, self.blocks_y, self.H = axis()
        W, H = self.W, self.H
        self.beach_x = self.roads_x[7][0]
        self.vroads = self.roads_x[:7]
        self.hroads = self.roads_y
        self.px_w, self.px_h = W * TILE, H * TILE
        self.tiles = bytearray(W * H)
        self.marks = bytearray(W * H)
        self.buildings = []
        self.props = {}
        self.parking = []
        self.helipads = []
        T = self.tiles

        def setrect(x, y, w, h, v):
            for yy in range(max(0, y), min(H, y + h)):
                row = yy * W
                for xx in range(max(0, x), min(W, x + w)):
                    T[row + xx] = v

        self.setrect = setrect
        for (y0, rw) in self.hroads:
            setrect(BORDER, y0, self.beach_x - BORDER, rw, ROAD)
        for (x0, rw) in self.vroads:
            setrect(x0, BORDER, rw, H - 2 * BORDER, ROAD)
        for j in range(CELLS):
            for i in range(7):
                bx, by = self.blocks_x[i], self.blocks_y[j]
                setrect(bx - 1, by - 1, BLOCK + 2, BLOCK + 2, SIDEWALK)
                self.fill_block(i, j, bx, by)
        for y in range(BORDER, H - BORDER):
            sand_end = self.beach_x + 5 + int(2 * math.sin(y * 0.21) + 1.5 * math.sin(y * 0.07 + 1))
            for x in range(self.beach_x, W - BORDER):
                T[y * W + x] = SAND if x < sand_end else WATER
        for y in range(H):
            for x in range(W):
                if x < BORDER or y < BORDER or x >= W - BORDER or y >= H - BORDER:
                    T[y * W + x] = WALL
        self.make_markings()
        self.scatter_props()
        # collision / nav tables
        self.solid = bytearray(1 if t in SOLID_CAR else 0 for t in T)
        self.fsolid = bytearray(1 if t in SOLID_FOOT else 0 for t in T)
        self.nav = bytearray(W * H)
        for y in range(1, H - 1):
            for x in range(1, W - 1):
                i = y * W + x
                if self.solid[i]:
                    continue
                ok = 1
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if self.solid[i + dy * W + dx]:
                            ok = 0
                self.nav[i] = ok
        self.fdist = [0] * (W * H)
        self.fstamp = [0] * (W * H)
        self.fcur = 0
        self.minimap = None
        self.chunks = OrderedDict()

    # ------------------------------------------------------------------ layout
    def add_building(self, x, y, w, h, ht, wall, roof, kind, door="S"):
        self.setrect(x, y, w, h, BUILDING)
        b = Building(x * TILE, y * TILE, w * TILE, h * TILE, ht, wall, roof, kind, door, self.rng)
        self.buildings.append(b)
        return b

    def add_prop(self, px, py, kind):
        key = (int(px // TILE), int(py // TILE))
        self.props.setdefault(key, []).append(Prop(px, py, kind))

    def fill_block(self, i, j, bx, by):
        rng = self.rng
        d = district(i, j)
        base = {"downtown": CONCRETE, "houses": GRASS, "industrial": CONCRETE,
                "park": PARK, "lots": LOT}[d]
        self.setrect(bx, by, BLOCK, BLOCK, base)
        if d == "downtown":
            tall = (i, j) == (3, 3)
            layout = "tower" if tall else rng.choice(("tower", "twin", "quad", "twin", "quad"))
            wall, roof = rng.choice(GLASS)
            if layout == "tower":
                b = self.add_building(bx, by, 9, 9, 330 if tall else rng.randint(210, 290),
                                      wall, roof, "tower", "S")
                if tall:
                    b.helipad = True
                    self.helipads.append(b)
            elif layout == "twin":
                for k in range(2):
                    w2, r2 = rng.choice(GLASS)
                    self.add_building(bx + k * 5, by, 4, 9, rng.randint(140, 240), w2, r2, "tower",
                                      "S")
            else:
                for (ox, oy) in ((0, 0), (5, 0), (0, 5), (5, 5)):
                    w2, r2 = rng.choice(GLASS)
                    self.add_building(bx + ox, by + oy, 4, 4, rng.randint(80, 190), w2, r2, "tower",
                                      "N" if oy == 0 else "S")
        elif d == "houses":
            for (ox, oy) in ((1, 1), (5, 1), (1, 5), (5, 5)):
                if rng.random() < 0.12:
                    continue
                door = "N" if oy == 1 else "S"
                self.add_building(bx + ox, by + oy, 3, 3, rng.randint(26, 44),
                                  rng.choice(HOUSE_WALLS), rng.choice(HOUSE_ROOFS), "house", door)
                self.setrect(bx + ox + 1, by + (0 if door == "N" else 8), 1, 1, CONCRETE)
                for _ in range(rng.randint(0, 2)):
                    self.add_prop((bx + ox + rng.choice((-0.2, 3.2))) * TILE,
                                  (by + oy + rng.uniform(0, 3)) * TILE, "tree" if rng.random() < .6 else "bush")
        elif d == "industrial":
            wall, roof = rng.choice(IND_COLS)
            if rng.random() < 0.5:
                self.add_building(bx, by, 9, 4, 64, wall, roof, "warehouse", "S")
                self.add_building(bx, by + 5, 6, 4, 56, *rng.choice(IND_COLS), "warehouse", "N")
                self.add_building(bx + 7, by + 6, 2, 1, 26, (200, 90, 40), (230, 120, 60), "container", "S")
                self.add_building(bx + 7, by + 8, 2, 1, 26, (50, 110, 160), (80, 140, 190), "container", "N")
            else:
                self.add_building(bx, by, 5, 9, 72, wall, roof, "warehouse", "E")
                self.add_building(bx + 6, by + 1, 2, 1, 26, (200, 90, 40), (230, 120, 60), "container", "W")
                self.add_building(bx + 6, by + 3, 2, 1, 26, (60, 120, 70), (90, 160, 100), "container", "W")
            for _ in range(5):
                self.add_prop((bx + rng.uniform(5.2, 8.8)) * TILE, (by + rng.uniform(0.3, 8.7)) * TILE, "crate")
        elif d == "park":
            if rng.random() < 0.8:
                px, py = bx + rng.randint(1, 5), by + rng.randint(1, 5)
                self.setrect(px, py, 3, 3, WATER)
            for k in range(9):
                self.setrect(bx + 4, by + k, 1, 1, SIDEWALK)
                self.setrect(bx + k, by + 4, 1, 1, SIDEWALK)
            for _ in range(16):
                tx, ty = bx + rng.randint(0, 8), by + rng.randint(0, 8)
                if self.tiles[ty * self.W + tx] == PARK:
                    self.add_prop((tx + rng.random()) * TILE, (ty + rng.random()) * TILE, "tree")
            for (tx, ty) in ((3, 4), (5, 4), (4, 3), (4, 5)):
                self.add_prop((bx + tx + .5) * TILE, (by + ty + .5) * TILE, "bench")
        elif d == "lots":
            self.add_building(bx, by, 2, 2, 28, (200, 200, 210), (120, 130, 150), "booth", "S")
            for k in range(8):
                for row in (3, 7):
                    self.parking.append(((bx + k + .5) * TILE, (by + row + .5) * TILE, math.pi / 2))

    def make_markings(self):
        W, M = self.W, self.marks
        inv = lambda x: any(x0 <= x < x0 + rw for x0, rw in self.vroads)
        inh = lambda y: any(y0 <= y < y0 + rw for y0, rw in self.hroads)
        for (y0, rw) in self.hroads:
            cy = y0 + rw // 2
            for x in range(BORDER, self.beach_x):
                if not inv(x):
                    M[cy * W + x] = 5 if rw == 5 else 1
            for (x0, vw) in self.vroads:
                for y in range(y0, y0 + rw):
                    for x in (x0 - 1, x0 + vw):
                        if 0 <= x < self.beach_x:
                            M[y * W + x] = 3
        for (x0, rw) in self.vroads:
            cx = x0 + rw // 2
            for y in range(BORDER, self.H - BORDER):
                if not inh(y):
                    M[y * W + cx] = 6 if rw == 5 else 2
            for (y0, hw) in self.hroads:
                for x in range(x0, x0 + rw):
                    for y in (y0 - 1, y0 + hw):
                        if 0 <= y < self.H:
                            M[y * W + x] = 4

    def scatter_props(self):
        W, T = self.W, self.tiles
        for y in range(BORDER, self.H - BORDER):
            for x in range(BORDER, self.beach_x):
                if T[y * W + x] != SIDEWALK:
                    continue
                n_road = [T[(y + dy) * W + x + dx] == ROAD for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                if sum(n_road) != 1:
                    continue
                cx, cy = (x + .5) * TILE, (y + .5) * TILE
                ox = 12 * (n_road[0] - n_road[1])
                oy = 12 * (n_road[2] - n_road[3])
                h = (x * 7 + y * 13) % 23
                if (x + y) % 5 == 0:
                    self.add_prop(cx + ox, cy + oy, "lamp")
                elif h == 0:
                    self.add_prop(cx - ox * .3, cy - oy * .3, "hydrant")
                elif h == 5:
                    self.add_prop(cx - ox * .3, cy - oy * .3, "trash")
                elif h == 11:
                    self.add_prop(cx - ox * .3, cy - oy * .3, "bench")

    # ------------------------------------------------------------------ queries
    def tile_at(self, px, py):
        tx, ty = int(px // TILE), int(py // TILE)
        if tx < 0 or ty < 0 or tx >= self.W or ty >= self.H:
            return WALL
        return self.tiles[ty * self.W + tx]

    def solid_at(self, px, py):
        tx, ty = int(px // TILE), int(py // TILE)
        if tx < 0 or ty < 0 or tx >= self.W or ty >= self.H:
            return True
        return self.solid[ty * self.W + tx] == 1

    def surface(self, px, py):
        t = self.tile_at(px, py)
        if t in (GRASS, PARK):
            return 0.80, 0.78
        if t == SAND:
            return 0.62, 0.60
        if t == SIDEWALK:
            return 1.0, 0.95
        return 1.0, 1.0

    def los(self, x0, y0, x1, y1, r=16.0):
        dx, dy = x1 - x0, y1 - y0
        d = math.hypot(dx, dy)
        if d < 1:
            return True
        n = int(d // 22) + 1
        nx, ny = -dy / d * r, dx / d * r
        for k in range(1, n + 1):
            t = k / n
            x, y = x0 + dx * t, y0 + dy * t
            if self.solid_at(x, y) or self.solid_at(x + nx, y + ny) or self.solid_at(x - nx, y - ny):
                return False
        return True

    def free_circle(self, x, y, r):
        for ox, oy in ((r, 0), (-r, 0), (0, r), (0, -r), (0, 0)):
            if self.solid_at(x + ox, y + oy):
                return False
        return True

    def lane_pos(self, axis, idx, d):
        """Lane centre (pixels) for a road. axis 'h': idx in hroads, d=+1 east / -1 west.
        axis 'v': idx in vroads, d=+1 south / -1 north."""
        if axis == "h":
            y0, rw = self.hroads[idx]
            row = y0 + rw - 1 - (rw - 3) // 2 if d > 0 else y0 + (rw - 3) // 2
        else:
            x0, rw = self.vroads[idx]
            row = x0 + (rw - 3) // 2 if d > 0 else x0 + rw - 1 - (rw - 3) // 2
        return (row + 0.5) * TILE

    def light_state(self, t):
        """Returns 'H' or 'V' (which axis has green) or None (all red)."""
        p = t % 16.0
        if p < 7:
            return "H"
        if p < 8:
            return None
        if p < 15:
            return "V"
        return None

    # ------------------------------------------------------------------ pathfinding
    def build_flow(self, gx, gy, limit=64):
        """BFS distance field from a goal tile (inflated nav grid, so cars can fit)."""
        W, H = self.W, self.H
        gx, gy = int(gx // TILE), int(gy // TILE)
        gx, gy = clamp(gx, 1, W - 2), clamp(gy, 1, H - 2)
        nav = self.nav
        start = None
        for rad in range(0, 5):
            best = None
            for dy in range(-rad, rad + 1):
                for dx in range(-rad, rad + 1):
                    x, y = gx + dx, gy + dy
                    if 0 < x < W - 1 and 0 < y < H - 1 and nav[y * W + x]:
                        best = (x, y)
                        break
                if best:
                    break
            if best:
                start = best
                break
        self.fcur += 1
        cur = self.fcur
        if start is None:
            return
        fd, fs = self.fdist, self.fstamp
        s = start[1] * W + start[0]
        fd[s] = 0
        fs[s] = cur
        q = deque([s])
        while q:
            i = q.popleft()
            d = fd[i] + 1
            if d > limit:
                break
            for j in (i + 1, i - 1, i + W, i - W):
                if fs[j] != cur and nav[j]:
                    fs[j] = cur
                    fd[j] = d
                    q.append(j)

    def flow_next(self, px, py, steps=3):
        """Next waypoint (pixels) along the descending BFS field, or None."""
        W = self.W
        tx, ty = int(px // TILE), int(py // TILE)
        if tx < 1 or ty < 1 or tx >= W - 1 or ty >= self.H - 1:
            return None
        fd, fs, cur, nav = self.fdist, self.fstamp, self.fcur, self.nav
        i = ty * W + tx
        if fs[i] != cur:
            # try neighbours (car may be sitting on a non-nav tile)
            found = False
            for j in (i + 1, i - 1, i + W, i - W, i + W + 1, i - W - 1, i + W - 1, i - W + 1):
                if fs[j] == cur:
                    i = j
                    found = True
                    break
            if not found:
                return None
        for _ in range(steps):
            best, bd = None, fd[i]
            for k in (-1, 1, -W, W):
                j = i + k
                if fs[j] == cur and fd[j] < bd:
                    best, bd = j, fd[j]
            for kx, ky in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                j = i + kx + ky * W
                if fs[j] == cur and fd[j] < bd and fs[i + kx] == cur and fs[i + ky * W] == cur:
                    best, bd = j, fd[j]
            if best is None:
                break
            i = best
        return ((i % W) + 0.5) * TILE, ((i // W) + 0.5) * TILE

    # ------------------------------------------------------------------ rendering helpers
    def get_chunk(self, cx, cy):
        key = (cx, cy)
        s = self.chunks.get(key)
        if s is not None:
            self.chunks.move_to_end(key)
            return s
        s = self.render_chunk(cx, cy)
        self.chunks[key] = s
        if len(self.chunks) > 24:
            self.chunks.popitem(last=False)
        return s

    def render_chunk(self, cx, cy):
        CH = 16
        surf = pygame.Surface((CH * TILE, CH * TILE))
        W, H, T = self.W, self.H, self.tiles
        for ly in range(CH):
            for lx in range(CH):
                x, y = cx * CH + lx, cy * CH + ly
                px, py = lx * TILE, ly * TILE
                if x >= W or y >= H:
                    surf.fill((0, 0, 0), (px, py, TILE, TILE))
                    continue
                t = T[y * W + x]
                n = (((x * 73856093) ^ (y * 19349663)) & 7) - 3
                base = TILE_COL[t]
                col = (clamp(base[0] + n, 0, 255), clamp(base[1] + n, 0, 255), clamp(base[2] + n, 0, 255))
                surf.fill(col, (px, py, TILE, TILE))
                r = pygame.Rect(px, py, TILE, TILE)
                if t == SIDEWALK or t == CONCRETE:
                    pygame.draw.rect(surf, shade(col, 0.88), r, 1)
                    if t == SIDEWALK:
                        for dx, dy, ex, ey, rect in ((1, 0, TILE - 3, 0, (px + TILE - 3, py, 3, TILE)),
                                                     (-1, 0, 0, 0, (px, py, 3, TILE)),
                                                     (0, 1, 0, TILE - 3, (px, py + TILE - 3, TILE, 3)),
                                                     (0, -1, 0, 0, (px, py, TILE, 3))):
                            xx, yy = x + dx, y + dy
                            if 0 <= xx < W and 0 <= yy < H and T[yy * W + xx] == ROAD:
                                surf.fill((205, 205, 198), rect)
                elif t in (GRASS, PARK):
                    rr = random.Random(x * 7919 + y)
                    for _ in range(7):
                        gx, gy = px + rr.randint(1, TILE - 2), py + rr.randint(1, TILE - 2)
                        surf.fill(shade(col, rr.choice((0.85, 1.12))), (gx, gy, 2, 3))
                elif t == SAND:
                    rr = random.Random(x * 31 + y * 17)
                    for _ in range(6):
                        surf.fill(shade(col, rr.choice((0.92, 1.05))),
                                  (px + rr.randint(0, TILE - 2), py + rr.randint(0, TILE - 2), 2, 2))
                elif t == WATER:
                    rr = random.Random(x * 13 + y * 5)
                    for _ in range(3):
                        wx, wy = px + rr.randint(0, TILE - 14), py + rr.randint(0, TILE - 2)
                        pygame.draw.line(surf, (60, 130, 190), (wx, wy), (wx + 10, wy), 1)
                elif t == WALL:
                    pygame.draw.rect(surf, (70, 70, 82), r, 1)
                    pygame.draw.line(surf, (70, 70, 82), (px, py + TILE // 2), (px + TILE, py + TILE // 2), 1)
                    surf.fill((200, 170, 40), (px, py, TILE, 3)) if (x + y) % 2 == 0 else None
                elif t == LOT:
                    if x % 2 == 0:
                        surf.fill((215, 215, 215), (px, py + 4, 2, TILE - 8))
                elif t == ROAD:
                    m = self.marks[y * W + x]
                    if m == 1 and x % 2 == 0:
                        surf.fill((220, 220, 200), (px + 6, py + TILE // 2 - 1, TILE - 12, 3))
                    elif m == 2 and y % 2 == 0:
                        surf.fill((220, 220, 200), (px + TILE // 2 - 1, py + 6, 3, TILE - 12))
                    elif m == 5:
                        surf.fill((230, 190, 40), (px, py + TILE // 2 - 3, TILE, 2))
                        surf.fill((230, 190, 40), (px, py + TILE // 2 + 2, TILE, 2))
                    elif m == 6:
                        surf.fill((230, 190, 40), (px + TILE // 2 - 3, py, 2, TILE))
                        surf.fill((230, 190, 40), (px + TILE // 2 + 2, py, 2, TILE))
                    elif m == 3:
                        for k in range(4, TILE, 8):
                            surf.fill((205, 205, 205), (px + 12, py + k, 16, 4))
                    elif m == 4:
                        for k in range(4, TILE, 8):
                            surf.fill((205, 205, 205), (px + k, py + 12, 4, 16))
        return surf

    def build_minimap(self, size=220):
        W, H = self.W, self.H
        small = pygame.Surface((W, H))
        for y in range(H):
            for x in range(W):
                t = self.tiles[y * W + x]
                col = {BUILDING: (120, 120, 140), WALL: (20, 20, 26), ROAD: (70, 72, 80),
                       WATER: (30, 80, 150), SAND: (200, 185, 130), SIDEWALK: (110, 110, 112),
                       PARK: (60, 120, 60), GRASS: (55, 100, 50)}.get(t, (90, 90, 92))
                small.set_at((x, y), col)
        self.minimap = pygame.transform.smoothscale(small, (size, size))
        return self.minimap


# ----------------------------------------------------------------------------
# Vehicles: physics and collisions
# ----------------------------------------------------------------------------
class Car:
    def __init__(self, spec, x, y, ang, kind="traffic", color=None):
        self.spec = spec
        self.x, self.y, self.ang = x, y, ang
        self.vx = self.vy = 0.0
        self.yaw = 0.0        # steering-driven rotation rate
        self.spin = 0.0       # impact-driven rotation rate
        self.thr = self.steer = self.hand = 0.0
        self.kind = kind
        self.color = color or spec.color
        self.hp = self.maxhp = float(spec.maxhp)
        self.dead = False
        self.dead_t = 0.0
        self.ai = None
        self.drifting = False
        self.boost = 1.0
        self.drive_mul = 1.0
        self.flash = 0.0
        self.occupied = False
        self.age = 0.0
        self.R = spec.L * 0.5 + 6
        self.I = spec.mass * (spec.L ** 2 + spec.W ** 2) / 12.0
        self.crash_cd = {}
        self.impact = 0.0      # strongest impact this frame (for effects)
        self.dmg_mul = 1.0
        self.sparks = 0.0
        self.stuck_t = 0.0

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)

    def hull(self):
        s = self.spec
        c, sn = math.cos(self.ang), math.sin(self.ang)
        r = s.W * 0.5
        off = s.L * 0.5 - r
        return ((self.x - c * off, self.y - sn * off, r), (self.x, self.y, r),
                (self.x + c * off, self.y + sn * off, r))

    def forward_speed(self):
        return self.vx * math.cos(self.ang) + self.vy * math.sin(self.ang)

    def step(self, dt, world):
        s = self.spec
        c, sn = math.cos(self.ang), math.sin(self.ang)
        vf = self.vx * c + self.vy * sn
        vl = -self.vx * sn + self.vy * c
        sm, gm = world.surface(self.x, self.y)
        if s.offroad:
            sm = 1 - (1 - sm) * 0.35
            gm = 1 - (1 - gm) * 0.35
        maxv = s.maxspeed * sm * self.boost
        accel = s.accel * self.drive_mul
        thr = 0.0 if self.dead else self.thr
        hand = 1.0 if (self.hand > 0.5 and not self.dead) else 0.0
        if thr > 0.01:
            if vf < -5:
                vf += s.brake * thr * dt
            else:
                vf += accel * thr * dt * max(0.0, 1 - max(0.0, vf) / (maxv * 1.08))
        elif thr < -0.01:
            if vf > 15:
                vf -= s.brake * (-thr) * dt
            else:
                vf -= accel * 0.5 * (-thr) * dt
                vf = max(vf, -maxv * 0.4)
        else:
            vf -= math.copysign(min(abs(vf), 45 * dt), vf)
        if vf > maxv:
            vf -= (vf - maxv) * 2.0 * dt
        vf -= vf * 0.12 * dt
        if hand:
            vf -= math.copysign(min(abs(vf), s.brake * 0.35 * dt), vf)
        speed = math.hypot(vf, vl)
        sf = min(1.0, speed / 140.0)
        dirsign = 1.0 if vf >= -10 else -1.0
        hi = 1.0 / (1.0 + (abs(vf) / max(maxv, 1)) ** 2 * 0.9)
        steer = 0.0 if self.dead else self.steer
        target = steer * s.turn * self.drive_mul * sf * dirsign * hi
        if hand:
            target *= 1.35
        self.yaw += (target - self.yaw) * min(1.0, dt * 10.0)
        grip = s.grip * gm * self.drive_mul
        if hand:
            grip *= 0.12
        else:
            slip = min(1.0, abs(vf) / max(maxv, 1)) * abs(steer)
            grip *= (1.0 - 0.45 * slip * slip)
        vl *= math.exp(-grip * dt)
        if abs(vf) < 6 and abs(thr) < 0.01:
            vf = 0.0
        if abs(vl) < 2:
            vl = 0.0
        self.drifting = abs(vl) > 90 and speed > 160
        self.vx = vf * c - vl * sn
        self.vy = vf * sn + vl * c
        self.ang = wrap_angle(self.ang + (self.yaw + self.spin) * dt)
        self.spin = clamp(self.spin * math.exp(-2.0 * dt), -5.0, 5.0)
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.age += dt
        if self.flash > 0:
            self.flash -= dt

    def damage(self, amount, game=None):
        if self.dead or amount <= 0:
            return
        self.hp -= amount * self.dmg_mul
        self.flash = 0.15
        if self.hp <= 0:
            self.hp = 0
            self.dead = True
            self.thr = self.steer = 0.0
            if game is not None:
                game.on_car_destroyed(self)


def bounce(car, cx, cy, nx, ny, e=0.35, mu=0.35):
    """Collision impulse of a car (contact circle centre cx,cy) against an immovable
    surface with outward normal (nx,ny). Returns the impact speed along the normal."""
    ax, ay = cx - car.x, cy - car.y
    w = car.yaw + car.spin
    vcx, vcy = car.vx - w * ay, car.vy + w * ax
    vn = vcx * nx + vcy * ny
    if vn >= 0:
        return 0.0
    m, I = car.spec.mass, car.I
    rn = ax * ny - ay * nx
    j = -(1 + e) * vn / (1.0 / m + rn * rn / I)
    car.vx += j * nx / m
    car.vy += j * ny / m
    car.spin += (ax * j * ny - ay * j * nx) / I
    # tangential friction
    tx, ty = -ny, nx
    vt = vcx * tx + vcy * ty
    rt = ax * ty - ay * tx
    jt = -vt / (1.0 / m + rt * rt / I)
    jt = clamp(jt, -mu * j, mu * j)
    car.vx += jt * tx / m
    car.vy += jt * ty / m
    car.spin += (ax * jt * ty - ay * jt * tx) / I
    return -vn


def collide_world(car, world):
    """Resolve car hull circles against solid tiles. Returns strongest impact speed."""
    worst = 0.0
    W, solid = world.W, world.solid
    for _ in range(2):
        hit = False
        for (cx, cy, r) in car.hull():
            tx0, tx1 = int((cx - r) // TILE), int((cx + r) // TILE)
            ty0, ty1 = int((cy - r) // TILE), int((cy + r) // TILE)
            for ty in range(ty0, ty1 + 1):
                for tx in range(tx0, tx1 + 1):
                    if 0 <= tx < W and 0 <= ty < world.H:
                        if not solid[ty * W + tx]:
                            continue
                    rx0, ry0 = tx * TILE, ty * TILE
                    px = clamp(cx, rx0, rx0 + TILE)
                    py = clamp(cy, ry0, ry0 + TILE)
                    dx, dy = cx - px, cy - py
                    d2 = dx * dx + dy * dy
                    if d2 >= r * r:
                        continue
                    if d2 > 1e-6:
                        d = math.sqrt(d2)
                        nx, ny, pen = dx / d, dy / d, r - d
                    else:
                        dl, dr = cx - rx0, rx0 + TILE - cx
                        du, dd = cy - ry0, ry0 + TILE - cy
                        m = min(dl, dr, du, dd)
                        if m == dl:
                            nx, ny, pen = -1.0, 0.0, dl + r
                        elif m == dr:
                            nx, ny, pen = 1.0, 0.0, dr + r
                        elif m == du:
                            nx, ny, pen = 0.0, -1.0, du + r
                        else:
                            nx, ny, pen = 0.0, 1.0, dd + r
                    # ignore internal edges between neighbouring solid tiles
                    if abs(nx) > abs(ny):
                        ntx, nty = tx + (1 if nx > 0 else -1), ty
                    else:
                        ntx, nty = tx, ty + (1 if ny > 0 else -1)
                    if 0 <= ntx < W and 0 <= nty < world.H and solid[nty * W + ntx] and d2 > 1e-6:
                        continue
                    car.x += nx * pen
                    car.y += ny * pen
                    vn = bounce(car, cx, cy, nx, ny)
                    worst = max(worst, vn)
                    hit = True
        if not hit:
            break
    # absolute safety: never leave the map or end up inside a solid tile
    lo, hi_x, hi_y = BORDER * TILE + 8, (world.W - BORDER) * TILE - 8, (world.H - BORDER) * TILE - 8
    car.x, car.y = clamp(car.x, lo, hi_x), clamp(car.y, lo, hi_y)
    if world.solid_at(car.x, car.y):
        unstick(car, world)
    return worst


def unstick(car, world):
    """Teleport a car that is somehow centred in a solid tile to the nearest free tile."""
    tx, ty = int(car.x // TILE), int(car.y // TILE)
    for rad in range(1, 8):
        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                if max(abs(dx), abs(dy)) != rad:
                    continue
                x, y = tx + dx, ty + dy
                if 0 <= x < world.W and 0 <= y < world.H and not world.solid[y * world.W + x]:
                    car.x, car.y = (x + .5) * TILE, (y + .5) * TILE
                    car.vx = car.vy = 0.0
                    return True
    return False


def collide_cars(a, b):
    """Circle-hull collision with linear + angular impulses between two cars.
    Returns the strongest impact speed (0 if no contact)."""
    dx, dy = b.x - a.x, b.y - a.y
    rr = a.R + b.R
    if dx * dx + dy * dy > rr * rr:
        return 0.0
    ma, mb = a.spec.mass, b.spec.mass
    if a.dead:
        ma *= 2.0
    if b.dead:
        mb *= 2.0
    worst = 0.0
    for (ax_, ay_, ra) in a.hull():
        for (bx_, by_, rb) in b.hull():
            ddx, ddy = bx_ - ax_, by_ - ay_
            d2 = ddx * ddx + ddy * ddy
            rs = ra + rb
            if d2 >= rs * rs:
                continue
            d = math.sqrt(d2)
            if d < 1e-4:
                nx, ny, d = 1.0, 0.0, 0.0
            else:
                nx, ny = ddx / d, ddy / d
            pen = rs - d
            tot = 1.0 / ma + 1.0 / mb
            ka, kb = (1.0 / ma) / tot, (1.0 / mb) / tot
            a.x -= nx * pen * ka * 0.8
            a.y -= ny * pen * ka * 0.8
            b.x += nx * pen * kb * 0.8
            b.y += ny * pen * kb * 0.8
            px, py = (ax_ + bx_) / 2, (ay_ + by_) / 2
            rax, ray = px - a.x, py - a.y
            rbx, rby = px - b.x, py - b.y
            wa, wb = a.yaw + a.spin, b.yaw + b.spin
            vax, vay = a.vx - wa * ray, a.vy + wa * rax
            vbx, vby = b.vx - wb * rby, b.vy + wb * rbx
            rvx, rvy = vbx - vax, vby - vay
            vn = rvx * nx + rvy * ny
            if vn >= 0:
                continue
            ran = rax * ny - ray * nx
            rbn = rbx * ny - rby * nx
            j = -(1 + 0.4) * vn / (1.0 / ma + 1.0 / mb + ran * ran / a.I + rbn * rbn / b.I)
            a.vx -= j * nx / ma
            a.vy -= j * ny / ma
            b.vx += j * nx / mb
            b.vy += j * ny / mb
            a.spin -= (rax * j * ny - ray * j * nx) / a.I
            b.spin += (rbx * j * ny - rby * j * nx) / b.I
            tx, ty = -ny, nx
            vt = rvx * tx + rvy * ty
            rat, rbt = rax * ty - ray * tx, rbx * ty - rby * tx
            jt = -vt / (1.0 / ma + 1.0 / mb + rat * rat / a.I + rbt * rbt / b.I)
            jt = clamp(jt, -0.3 * j, 0.3 * j)
            a.vx -= jt * tx / ma
            a.vy -= jt * ty / ma
            b.vx += jt * tx / mb
            b.vy += jt * ty / mb
            a.spin -= (rax * jt * ty - ray * jt * tx) / a.I
            b.spin += (rbx * jt * ty - rby * jt * tx) / b.I
            worst = max(worst, -vn)
    return worst


def collide_props(car, world):
    """Cars vs breakable props. Returns list of (prop, impact_speed) that broke."""
    broken = []
    speed = car.speed
    for (cx, cy, r) in car.hull():
        tx0, tx1 = int((cx - r - 12) // TILE), int((cx + r + 12) // TILE)
        ty0, ty1 = int((cy - r - 12) // TILE), int((cy + r + 12) // TILE)
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                lst = world.props.get((tx, ty))
                if not lst:
                    continue
                for p in lst:
                    if not p.alive:
                        continue
                    dx, dy = p.x - cx, p.y - cy
                    d2 = dx * dx + dy * dy
                    rs = r + p.r
                    if d2 >= rs * rs:
                        continue
                    brk = PROP_SPEC[p.kind][1] / (0.7 + 0.3 * car.spec.mass)
                    if speed >= brk:
                        p.alive = False
                        broken.append((p, speed))
                        car.vx *= 0.96
                        car.vy *= 0.96
                    else:
                        d = math.sqrt(d2) or 1.0
                        nx, ny = -dx / d, -dy / d
                        car.x += nx * (rs - d)
                        car.y += ny * (rs - d)
                        bounce(car, cx, cy, nx, ny, 0.2, 0.3)
    return broken


# ----------------------------------------------------------------------------
# Pedestrians, particles, AI
# ----------------------------------------------------------------------------
SHIRTS = [(220, 60, 60), (60, 120, 220), (240, 200, 50), (80, 190, 110), (230, 120, 190),
          (240, 140, 50), (150, 90, 210), (240, 240, 240), (40, 40, 50), (60, 190, 200)]
PANTS = [(40, 50, 90), (60, 60, 65), (110, 90, 60), (30, 30, 30), (90, 110, 140)]
SKINS = [(240, 200, 165), (225, 175, 130), (170, 120, 85), (120, 80, 55), (250, 215, 190)]
HAIRS = [(30, 25, 20), (90, 55, 30), (200, 160, 70), (160, 50, 30), (210, 210, 210)]


def ped_walkable(world, x, y):
    t = world.tile_at(x, y)
    if t in (BUILDING, WALL, WATER):
        return False
    if t == ROAD:
        m = world.marks[int(y // TILE) * world.W + int(x // TILE)]
        return m in (3, 4)
    return True


def move_foot(world, x, y, dx, dy, r=6.0):
    """Move a point-like walker with wall sliding. Water is walkable (swimming)."""
    fs, W = world.fsolid, world.W

    def blocked(px, py):
        for ox, oy in ((r, 0), (-r, 0), (0, r), (0, -r)):
            tx, ty = int((px + ox) // TILE), int((py + oy) // TILE)
            if tx < 0 or ty < 0 or tx >= W or ty >= world.H or fs[ty * W + tx]:
                return True
        return False
    if not blocked(x + dx, y):
        x += dx
    if not blocked(x, y + dy):
        y += dy
    return x, y


class Ped:
    def __init__(self, x, y, rng):
        self.x, self.y = x, y
        self.face = rng.uniform(-math.pi, math.pi)
        self.speed = rng.uniform(34, 62)
        self.shirt, self.pants = rng.choice(SHIRTS), rng.choice(PANTS)
        self.skin, self.hair = rng.choice(SKINS), rng.choice(HAIRS)
        self.state = "walk"
        self.timer = rng.uniform(1, 5)
        self.phase = rng.uniform(0, 6)
        self.down = 0.0
        self.kx = self.ky = 0.0
        self.panic = 0.0
        self.pdx = self.pdy = 0.0
        self.hit_cd = 0.0
        self.swim = False

    def update(self, dt, world, cars, rng):
        self.hit_cd = max(0.0, self.hit_cd - dt)
        if self.down > 0:
            self.down -= dt
            self.x, self.y = move_foot(world, self.x, self.y, self.kx * dt, self.ky * dt, 5)
            k = math.exp(-4 * dt)
            self.kx *= k
            self.ky *= k
            return
        # look for approaching cars
        fx = fy = 0.0
        for c in cars:
            dx, dy = self.x - c.x, self.y - c.y
            d2 = dx * dx + dy * dy
            if d2 < 190 * 190 and c.speed > 70:
                d = math.sqrt(d2) + 1e-6
                if (c.vx * dx + c.vy * dy) / (c.speed * d) > 0.35:
                    # step sideways, perpendicular to the car's path
                    px, py = -c.vy / c.speed, c.vx / c.speed
                    side = 1 if (dx * px + dy * py) >= 0 else -1
                    fx += px * side
                    fy += py * side
                    self.panic = max(self.panic, 0.6)
        if fx or fy:
            self.pdx, self.pdy = fx, fy
        n = math.hypot(self.pdx, self.pdy)
        if self.panic > 0:
            self.panic -= dt
            if n > 0:
                self.face = math.atan2(self.pdy, self.pdx)
            sp = self.speed * 2.3
            vx, vy = math.cos(self.face) * sp, math.sin(self.face) * sp
            nx, ny = move_foot(world, self.x, self.y, vx * dt, vy * dt, 5)
            if abs(nx - self.x - vx * dt) > 0.01 or abs(ny - self.y - vy * dt) > 0.01:
                self.face += rng.uniform(-1.5, 1.5)
            self.x, self.y = nx, ny
            self.phase += dt * 16
            self.state = "flee"
            return
        self.state = "walk" if self.state == "flee" else self.state
        self.timer -= dt
        if self.timer <= 0:
            if self.state == "idle":
                self.state = "walk"
                self.face = rng.uniform(-math.pi, math.pi)
                self.timer = rng.uniform(2, 7)
            else:
                if rng.random() < 0.25:
                    self.state = "idle"
                    self.timer = rng.uniform(1, 4)
                else:
                    self.face += rng.uniform(-1.2, 1.2)
                    self.timer = rng.uniform(2, 6)
        if self.state == "walk":
            vx, vy = math.cos(self.face) * self.speed, math.sin(self.face) * self.speed
            ax, ay = self.x + math.cos(self.face) * 9, self.y + math.sin(self.face) * 9
            if ped_walkable(world, ax, ay):
                self.x, self.y = move_foot(world, self.x, self.y, vx * dt, vy * dt, 4)
                self.phase += dt * self.speed * 0.2
            else:
                self.face += math.pi + rng.uniform(-0.8, 0.8)
                self.timer = rng.uniform(1, 3)
        if not ped_walkable(world, self.x, self.y) and world.tile_at(self.x, self.y) not in (ROAD,):
            self.state = "idle"


class Particles:
    def __init__(self, cap=500):
        self.p = []
        self.cap = cap
        self.rng = random.Random(3)

    def emit(self, x, y, n, speed, color, life=0.6, size=3.0, grow=0.0, vx=0.0, vy=0.0, drag=2.0):
        r = self.rng
        for _ in range(n):
            if len(self.p) >= self.cap:
                self.p.pop(0)
            a = r.uniform(0, 6.2832)
            s = r.uniform(0.2, 1.0) * speed
            self.p.append([x, y, vx + math.cos(a) * s, vy + math.sin(a) * s, life * r.uniform(0.6, 1.0),
                           life, size * r.uniform(0.7, 1.2), color, grow, drag])

    def update(self, dt):
        out = []
        for q in self.p:
            q[4] -= dt
            if q[4] <= 0:
                continue
            k = max(0.0, 1 - q[9] * dt)
            q[2] *= k
            q[3] *= k
            q[0] += q[2] * dt
            q[1] += q[3] * dt
            q[6] += q[8] * dt
            out.append(q)
        self.p = out

    def draw(self, surf, ox, oy):
        for x, y, vx, vy, life, ml, size, col, grow, drag in self.p:
            sx, sy = int(x - ox), int(y - oy)
            if -20 < sx < SCREEN_W + 20 and -20 < sy < SCREEN_H + 20:
                f = life / ml
                c = (int(col[0] * (0.4 + 0.6 * f)), int(col[1] * (0.4 + 0.6 * f)), int(col[2] * (0.4 + 0.6 * f)))
                pygame.draw.circle(surf, c, (sx, sy), max(1, int(size * (0.5 + 0.5 * f))))


# ----------------------------------------------------------------------------
# AI controllers
# ----------------------------------------------------------------------------
def steer_to(car, tx, ty, tspeed, world, sharp_hand=False):
    """Shared steering / throttle controller with look-ahead wall feelers."""
    dx, dy = tx - car.x, ty - car.y
    err = wrap_angle(math.atan2(dy, dx) - car.ang)
    spd = car.speed
    L = 52 + spd * 0.22
    adj = 0.0
    for side, a in ((1, 0.55), (-1, -0.55)):
        if world.solid_at(car.x + math.cos(car.ang + a) * L, car.y + math.sin(car.ang + a) * L):
            adj -= side * 0.9
    if world.solid_at(car.x + math.cos(car.ang) * (L + 12), car.y + math.sin(car.ang) * (L + 12)):
        tspeed *= 0.45
        if adj == 0:
            adj = 0.7 if err >= 0 else -0.7
    steer = clamp(err * 2.3 + adj, -1, 1)
    align = max(0.28, math.cos(min(abs(err), 1.45)))
    ts = tspeed * align
    fs = car.forward_speed()
    if fs < ts - 12:
        thr = 1.0
    elif fs > ts + 30:
        thr = -0.7 if fs > 20 else 0.0
    else:
        thr = 0.35
    car.thr, car.steer = thr, steer
    car.hand = 1.0 if (sharp_hand and abs(err) > 1.0 and spd > 250) else 0.0


def init_traffic(world, car, axis, idx, d, rng):
    car.ai = {"t": "traffic", "axis": axis, "idx": idx, "d": d,
              "lane": world.lane_pos(axis, idx, d), "pend": None, "cross": -1,
              "cruise": rng.uniform(150, 235), "rev": 0.0, "rev_dir": 1, "stuck": 0.0, "panic": 0.0}


def traffic_ai(game, car, dt):
    w, ai = game.world, car.ai
    axis, d = ai["axis"], ai["d"]
    if ai["rev"] > 0:
        ai["rev"] -= dt
        car.thr, car.steer, car.hand = -0.8, ai["rev_dir"], 0.0
        return
    ai["panic"] = max(0.0, ai["panic"] - dt)
    along = car.x if axis == "h" else car.y
    if ai["pend"]:
        nax, nidx, nd, trig = ai["pend"]
        if (along - trig) * d >= 0:
            ai.update(axis=nax, idx=nidx, d=nd, lane=w.lane_pos(nax, nidx, nd), pend=None, cross=-1)
            axis, d = nax, nd
            along = car.x if axis == "h" else car.y
    crosses = w.vroads if axis == "h" else w.hroads
    nxt, best = None, 1e9
    for k, (c0, rw) in enumerate(crosses):
        entry = c0 * TILE if d > 0 else (c0 + rw) * TILE
        dist = (entry - along) * d
        if -8 < dist < best:
            best, nxt = dist, k
    if nxt is not None and ai["cross"] != nxt and best < 75 and ai["pend"] is None:
        ai["cross"] = nxt
        game.traffic_decide(car, nxt, best)
    # dead end -> turn around
    if ai["pend"] is None:
        ahead = along + d * 110
        px, py = (ahead, ai["lane"]) if axis == "h" else (ai["lane"], ahead)
        if w.tile_at(px, py) != ROAD and (nxt is None or best > 90):
            ai.update(d=-d, lane=w.lane_pos(axis, ai["idx"], -d), cross=-1)
            d = -d
    la = 95
    if axis == "h":
        tx, ty = car.x + d * la, ai["lane"]
    else:
        tx, ty = ai["lane"], car.y + d * la
    tspeed = ai["cruise"] * (1.7 if ai["panic"] > 0 else 1.0)
    if ai["pend"] is not None:
        tspeed = min(tspeed, 135)
    # traffic lights
    if nxt is not None and 4 < best < 135 and ai["panic"] <= 0:
        st = w.light_state(game.time)
        if st != ("H" if axis == "h" else "V"):
            tspeed = min(tspeed, max(0.0, (best - 26) * 1.6))
    # things in front of us
    c, s = math.cos(car.ang), math.sin(car.ang)
    reach = 70 + car.speed * 0.45
    for ox, oy, rad, vel in game.obstacles_near(car, 200):
        dx, dy = ox - car.x, oy - car.y
        fwd = dx * c + dy * s
        lat = -dx * s + dy * c
        if 0 < fwd < reach + rad and abs(lat) < car.spec.W * 0.5 + rad + 8:
            tspeed = min(tspeed, max(0.0, (fwd - rad - car.spec.L * 0.5 - 10) * 2.2))
    steer_to(car, tx, ty, tspeed, w)
    # crash recovery
    if car.speed < 14 and tspeed > 40:
        ai["stuck"] += dt
        if ai["stuck"] > 2.2:
            ai["stuck"] = 0
            ai["rev"] = 0.9
            ai["rev_dir"] = random.choice((-1, 1))
    else:
        ai["stuck"] = max(0.0, ai["stuck"] - dt)


def init_police(car, kind="chase", block_t=0.0):
    car.ai = {"t": "police", "mode": kind, "rev": 0.0, "rev_dir": 1, "stuck": 0.0, "rank": 9, "n": 1,
              "los": True, "los_t": 0.0, "block_t": block_t, "wp": None, "wp_t": 0.0}


def police_ai(game, car, dt):
    ai, w = car.ai, game.world
    px, py, pvx, pvy, pface = game.target_state()
    dx, dy = px - car.x, py - car.y
    dist = math.hypot(dx, dy)
    if ai["mode"] == "block":
        car.thr, car.steer, car.hand = 0.0, 0.0, 1.0
        ai["block_t"] -= dt
        if dist < 170 or ai["block_t"] <= 0 or car.hp < car.maxhp * 0.85:
            ai["mode"] = "chase"
        return
    if ai["rev"] > 0:
        ai["rev"] -= dt
        car.thr, car.steer, car.hand = -1.0, ai["rev_dir"], 0.0
        return
    pspd = math.hypot(pvx, pvy)
    lead = clamp(dist / max(car.speed, 220.0), 0.0, 1.3)
    ppx, ppy = px + pvx * lead, py + pvy * lead
    rank, n = ai["rank"], ai["n"]
    ram_ranks = 1 if game.tier == 0 else 2
    ramming = rank <= ram_ranks or dist < 150 or car.spec.style in ("pod", "apc") and dist < 420
    tx, ty = ppx, ppy
    if not ramming or (rank == 1 and pspd > 150 and dist > 320):
        if rank == 1 and pspd > 150:
            # interceptor: cut the player off ahead
            ah = math.atan2(pvy, pvx)
            tx, ty = px + math.cos(ah) * 330, py + math.sin(ah) * 330
        else:
            slots = max(1, n - 2)
            a = pface + (rank - 1) * 6.2832 / slots
            R = 150 if pspd > 120 else 85
            tx, ty = ppx + math.cos(a) * R, ppy + math.sin(a) * R
            if math.hypot(tx - car.x, ty - car.y) < 55 and pspd < 140:
                tx, ty = px, py       # ring is closed: squeeze in
    ai["los_t"] -= dt
    if ai["los_t"] <= 0:
        ai["los_t"] = 0.18 + random.random() * 0.1
        ai["los"] = w.los(car.x, car.y, tx, ty, car.spec.W * 0.6)
    if not ai["los"]:
        wp = w.flow_next(car.x, car.y, 3)
        if wp is not None:
            tx, ty = wp
    tspeed = car.spec.maxspeed * 0.98
    if not ramming and ai["los"]:
        tspeed *= clamp(math.hypot(tx - car.x, ty - car.y) / 160.0, 0.3, 1.0)
    steer_to(car, tx, ty, tspeed, w, sharp_hand=True)
    if car.speed < 22 and dist > 90:
        ai["stuck"] += dt
        if ai["stuck"] > 1.1:
            ai["stuck"] = 0.0
            ai["rev"] = 0.85
            ai["rev_dir"] = random.choice((-1, 1))
    else:
        ai["stuck"] = max(0.0, ai["stuck"] - dt * 2)


class Ufo:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.orbit = random.uniform(0, 6.28)
        self.rad = random.uniform(200, 340)
        self.timer = random.uniform(2.0, 4.0)
        self.charge = 0.0
        self.tx = self.ty = 0.0
        self.life = random.uniform(40, 70)
        self.phase = random.uniform(0, 6)
        self.alive = True

    def update(self, dt, game):
        self.life -= dt
        self.phase += dt
        px, py = game.target_state()[:2]
        self.orbit += dt * 0.5
        gx, gy = px + math.cos(self.orbit) * self.rad, py + math.sin(self.orbit) * self.rad
        dx, dy = gx - self.x, gy - self.y
        d = math.hypot(dx, dy) + 1e-6
        sp = min(260.0, d * 2.0)
        self.vx += (dx / d * sp - self.vx) * min(1.0, dt * 2.5)
        self.vy += (dy / d * sp - self.vy) * min(1.0, dt * 2.5)
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.charge > 0:
            self.charge -= dt
            if self.charge <= 0:
                game.explosion(self.tx, self.ty, 72, 28, 26, "alien")
        else:
            self.timer -= dt
            if self.timer <= 0:
                tgt = game.target_state()
                lead = 0.9
                self.tx, self.ty = tgt[0] + tgt[2] * lead, tgt[1] + tgt[3] * lead
                self.charge = 1.3
                self.timer = max(1.8, 4.0 - game.alien_time / 60.0) + random.uniform(0, 1.5)
        if self.life <= 0:
            self.alive = False


# ----------------------------------------------------------------------------
# Game logic (no drawing in here)
# ----------------------------------------------------------------------------
class Player:
    def __init__(self, cid, ups):
        self.cid = cid
        self.char = CHARACTERS[cid]
        self.recompute(ups)
        self.health = float(self.maxhealth)
        self.x = self.y = 0.0
        self.face = 0.0
        self.vx = self.vy = 0.0
        self.car = None
        self.phase = 0.0
        self.swimming = False
        self.moving = False
        self.since_hurt = 99.0
        self.down = 0.0
        self.kx = self.ky = 0.0

    def recompute(self, ups):
        c = self.char
        self.maxhealth = c["health"] + 10 * ups["health"]
        self.run = c["run"] * (1 + 0.04 * ups["run"])
        self.swim = c["swim"] * (1 + 0.06 * ups["swim"])
        self.drive = c["drive"] * (1 + 0.025 * ups["drive"])


class GameLogic:
    def __init__(self):
        self.save = load_save()
        self.rng = random.Random()
        self.world = None
        self.over = False
        self.over_reason = ""
        self.new_run()

    # ------------------------------------------------------------------ lifecycle
    def new_run(self, vid=None, cid=None):
        self.world = w = World(7)
        vid = vid or self.save["sel_vehicle"]
        cid = cid or self.save["sel_char"]
        self.pl = Player(cid, self.save["upgrades"])
        self.cars, self.peds, self.ufos = [], [], []
        self.particles = Particles()
        self.floaters, self.toasts = [], []
        self.decals = deque(maxlen=400)
        self.time = 0.0
        self.score = 0.0
        self.next_gift = 1000
        self.heat = 0.0
        self.wanted = False
        self.tier = 0
        self.max_tier = 0
        self.escape_t = 0.0
        self.survive_acc = 0.0
        self.alien_time = 0.0
        self.won = False
        self.victory = False
        self.over = False
        self.over_reason = ""
        self.cops_wrecked = 0
        self.escapes = 0
        self.dist_acc = 0.0
        self.dist_total = 0.0
        self.walk_acc = 0.0
        self.drift_acc = 0.0
        self.shake = 0.0
        self.banner = None
        self.gift_anim = None
        self.gift_queue = []
        self.gifts_opened = 0
        self.rb_timer = 14.0
        self.spawn_cd = 0.0
        self.role_t = 0.0
        self.flow_t = 0.0
        self.parked_done = set()
        self.pending_destroyed = []
        self.cam_x = self.cam_y = 0.0
        # player vehicle
        x = (w.vroads[1][0] + 7.5) * TILE
        y = w.lane_pos("h", 1, 1)
        car = Car(VEH_BY_ID[vid], x, y, 0.0, "player")
        car.occupied = True
        car.drive_mul = self.pl.drive
        car.dmg_mul = 0.75 if cid == "tank" else 1.0
        self.cars.append(car)
        self.pl.car = car
        self.pl.x, self.pl.y = x, y
        self.cam_x, self.cam_y = x, y
        for _ in range(26):
            self.spawn_traffic(260, 1300)
        for _ in range(44):
            self.spawn_ped(150, 1000, False)
        self.spawn_parked(True)

    def finish_run(self):
        s = self.save
        s["games"] += 1
        s["total_score"] += int(self.score)
        s["best_score"] = max(s["best_score"], int(self.score))
        if self.won:
            s["victories"] += 1
        write_save(s)

    # ------------------------------------------------------------------ helpers
    def target_state(self):
        pl = self.pl
        if pl.car is not None:
            c = pl.car
            return c.x, c.y, c.vx, c.vy, c.ang
        return pl.x, pl.y, pl.vx, pl.vy, pl.face

    def toast(self, text, color=(255, 255, 255), t=3.0):
        self.toasts.append([text, color, t])
        self.toasts = self.toasts[-5:]

    def float_text(self, x, y, text, color=(255, 255, 255)):
        self.floaters.append([x, y, text, 1.1, color])
        self.floaters = self.floaters[-30:]

    def add_score(self, n, label=None, x=None, y=None, color=(255, 230, 120)):
        if n <= 0:
            return
        self.score += n
        if label:
            tx, ty, *_ = self.target_state()
            self.float_text(x if x is not None else tx, (y if y is not None else ty) - 30,
                            "+%d %s" % (n, label), color)
        self.check_gifts()

    def add_heat(self, h):
        if self.pl.cid == "ghost":
            h *= 0.6
        self.heat = min(100.0, self.heat + h)
        if not self.wanted and self.heat >= 12:
            self.wanted = True
            self.escape_t = 0.0
            self.survive_acc = 0.0
            self.toast("WANTED! Police are on the way", TIER_COLORS[self.tier])

    def obstacles_near(self, car, r):
        out, r2 = [], r * r
        for o in self.cars:
            if o is car:
                continue
            dx, dy = o.x - car.x, o.y - car.y
            if dx * dx + dy * dy < r2:
                out.append((o.x, o.y, o.spec.L * 0.45, 0))
        for p in self.peds:
            dx, dy = p.x - car.x, p.y - car.y
            if dx * dx + dy * dy < r2:
                out.append((p.x, p.y, 7, 0))
        if self.pl.car is None:
            out.append((self.pl.x, self.pl.y, 7, 0))
        return out

    def random_road_point(self, rmin, rmax, tries=14):
        w = self.world
        tx, ty = self.target_state()[:2]
        for _ in range(tries):
            if self.rng.random() < 0.5:
                axis, idx = "h", self.rng.randrange(len(w.hroads))
                d = self.rng.choice((1, -1))
                lane = w.lane_pos("h", idx, d)
                x, y = self.rng.uniform((BORDER + 2) * TILE, (w.beach_x - 2) * TILE), lane
                ang = 0.0 if d > 0 else math.pi
            else:
                axis, idx = "v", self.rng.randrange(len(w.vroads))
                d = self.rng.choice((1, -1))
                lane = w.lane_pos("v", idx, d)
                x, y = lane, self.rng.uniform((BORDER + 2) * TILE, (w.H - BORDER - 2) * TILE)
                ang = math.pi / 2 if d > 0 else -math.pi / 2
            dist = math.hypot(x - tx, y - ty)
            if not (rmin <= dist <= rmax) or w.tile_at(x, y) != ROAD:
                continue
            if any(abs(c.x - x) < 90 and abs(c.y - y) < 90 for c in self.cars):
                continue
            return x, y, ang, axis, idx, d
        return None

    # ------------------------------------------------------------------ spawning
    def spawn_traffic(self, rmin, rmax):
        pt = self.random_road_point(rmin, rmax)
        if not pt:
            return None
        x, y, ang, axis, idx, d = pt
        r = self.rng.random()
        spec = TRAFFIC_SPECS[0] if r < 0.5 else TRAFFIC_SPECS[1] if r < 0.75 else \
            TRAFFIC_SPECS[2] if r < 0.92 else TRAFFIC_SPECS[3]
        car = Car(spec, x, y, ang, "traffic", self.rng.choice(TRAFFIC_COLORS) if spec.id != "bus" else spec.color)
        init_traffic(self.world, car, axis, idx, d, self.rng)
        sp = car.ai["cruise"] * 0.8
        car.vx, car.vy = math.cos(ang) * sp, math.sin(ang) * sp
        self.cars.append(car)
        return car

    def spawn_ped(self, rmin, rmax, offscreen=True):
        w = self.world
        tx, ty = self.target_state()[:2]
        for _ in range(12):
            a = self.rng.uniform(0, 6.2832)
            d = self.rng.uniform(rmin, rmax)
            x, y = tx + math.cos(a) * d, ty + math.sin(a) * d
            if offscreen and abs(x - tx) < 680 and abs(y - ty) < 400:
                continue
            if w.tile_at(x, y) in (SIDEWALK, PARK, SAND, GRASS, CONCRETE):
                self.peds.append(Ped(x, y, self.rng))
                return True
        return False

    def spawn_parked(self, initial=False):
        w = self.world
        tx, ty = self.target_state()[:2]
        for k, (x, y, ang) in enumerate(w.parking):
            if k in self.parked_done:
                continue
            d = math.hypot(x - tx, y - ty)
            if (initial and d < 1500) or (not initial and 800 < d < 1400):
                self.parked_done.add(k)
                if self.rng.random() < 0.5:
                    spec = self.rng.choice(TRAFFIC_SPECS[:3])
                    car = Car(spec, x, y, ang + self.rng.choice((0, math.pi)), "parked",
                              self.rng.choice(TRAFFIC_COLORS))
                    car.ai = {"t": "parked"}
                    self.cars.append(car)

    def pick_cop_spec(self):
        r = self.rng.random()
        t = self.tier
        if t == 0:
            return POLICE_SPECS["interceptor" if (r < 0.2 and self.heat > 45) else "cruiser"]
        if t == 1:
            return POLICE_SPECS["interceptor" if r < 0.5 else "swat" if r < 0.8 else "cruiser"]
        if t == 2:
            return POLICE_SPECS["jeep" if r < 0.45 else "apc" if r < 0.7 else
                                "interceptor" if r < 0.85 else "swat"]
        return POLICE_SPECS["pod" if r < 0.65 else "jeep" if r < 0.85 else "apc"]

    def spawn_cop(self):
        pt = self.random_road_point(780, 1150)
        if not pt:
            return
        x, y, ang, *_ = pt
        spec = self.pick_cop_spec()
        car = Car(spec, x, y, ang, "police")
        init_police(car)
        tx, ty = self.target_state()[:2]
        a = math.atan2(ty - y, tx - x)
        car.ang = a
        car.vx, car.vy = math.cos(a) * 160, math.sin(a) * 160
        self.cars.append(car)

    def spawn_roadblock(self):
        w = self.world
        tx, ty, vx, vy, face = self.target_state()
        sp = math.hypot(vx, vy)
        ang = math.atan2(vy, vx) if sp > 80 else face
        for dist in (780, 640, 900, 520):
            px, py = tx + math.cos(ang) * dist, ty + math.sin(ang) * dist
            ptx, pty = int(px // TILE), int(py // TILE)
            best = None
            for r in range(0, 6):
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        x, y = ptx + dx, pty + dy
                        if 0 < x < w.W - 1 and 0 < y < w.H - 1 and w.tiles[y * w.W + x] == ROAD and w.nav[y * w.W + x]:
                            best = (x, y)
                            break
                    if best:
                        break
                if best:
                    break
            if not best:
                continue
            bx, by = (best[0] + .5) * TILE, (best[1] + .5) * TILE
            horiz = any(y0 <= best[1] < y0 + rw for y0, rw in w.hroads) and not \
                any(x0 <= best[0] < x0 + rw for x0, rw in w.vroads)
            vert = any(x0 <= best[0] < x0 + rw for x0, rw in w.vroads) and not \
                any(y0 <= best[1] < y0 + rw for y0, rw in w.hroads)
            if not (horiz or vert):
                continue
            if math.hypot(bx - tx, by - ty) < 450:
                continue
            for k in (-1, 0, 1):
                if horiz:
                    cx, cy, a = bx, by + k * 54, math.pi / 2
                else:
                    cx, cy, a = bx + k * 54, by, 0.0
                if w.solid_at(cx, cy):
                    continue
                spec = POLICE_SPECS["cruiser" if self.tier == 0 else "swat" if self.tier == 1 else "jeep"]
                if k == 0 and self.tier == 2:
                    spec = POLICE_SPECS["apc"]
                car = Car(spec, cx, cy, a + (math.pi if k == 1 else 0), "police")
                init_police(car, "block", 28.0)
                self.cars.append(car)
            self.toast("ROADBLOCK AHEAD!", (255, 200, 60), 2.5)
            return

    # ------------------------------------------------------------------ gifts
    def check_gifts(self):
        while self.score >= self.next_gift:
            self.next_gift += 1000
            self.open_gift()

    def roll_gift(self):
        lucky = self.pl.cid == "lucky"
        wts = [g[0] * (2.6 if lucky and g[3] in ("rare", "legendary") else 1.0) for g in GIFT_TABLE]
        return self.rng.choices(GIFT_TABLE, weights=wts)[0]

    def open_gift(self):
        _, kind, gid, rar = self.roll_gift()
        s = self.save
        ups = s["upgrades"]
        note = ""
        if kind == "vehicle" and gid in s["vehicles"] or kind == "char" and gid in s["characters"]:
            note = "Duplicate! Converted into an upgrade."
            kind, gid = "upgrade", self.rng.choice(list(UPGRADE_INFO))
        if kind == "upgrade" and ups[gid] >= UPGRADE_INFO[gid][1]:
            avail = [k for k in UPGRADE_INFO if ups[k] < UPGRADE_INFO[k][1]]
            if avail:
                gid = self.rng.choice(avail)
            else:
                self.score += 250
                kind, gid, note = "bonus", "bonus", "All upgrades maxed: +250 points"
        if kind == "vehicle":
            s["vehicles"].append(gid)
            name, desc = VEH_BY_ID[gid].name, "NEW VEHICLE UNLOCKED - it was dropped beside you!"
            self.drop_vehicle(VEH_BY_ID[gid])
        elif kind == "char":
            s["characters"].append(gid)
            name, desc = CHARACTERS[gid]["name"], "NEW CHARACTER UNLOCKED - pick them in the garage"
        elif kind == "upgrade":
            ups[gid] += 1
            name = UPGRADE_INFO[gid][0] + " Lv." + str(ups[gid])
            desc = UPGRADE_INFO[gid][2]
            old = self.pl.maxhealth
            self.pl.recompute(ups)
            self.pl.health += self.pl.maxhealth - old
            if self.pl.car is not None:
                self.pl.car.drive_mul = self.pl.drive
        else:
            name, desc = "Bonus Cash", note
        s["log"].append("%s: %s" % (rar.upper(), name))
        s["log"] = s["log"][-40:]
        write_save(s)
        self.gifts_opened += 1
        self.gift_queue.append({"name": name, "rarity": rar, "desc": note or desc, "t": 0.0})

    def drop_vehicle(self, spec):
        tx, ty, *_ = self.target_state()
        w = self.world
        for k in range(16):
            a = k * 0.7854 + self.rng.uniform(-0.2, 0.2)
            dist = 110 + (k // 8) * 40
            x, y = tx + math.cos(a) * dist, ty + math.sin(a) * dist
            if not w.free_circle(x, y, 34):
                continue
            if any(math.hypot(c.x - x, c.y - y) < 70 for c in self.cars):
                continue
            car = Car(spec, x, y, a, "parked")
            car.ai = {"t": "parked"}
            car.sparkle = 12.0
            car.drive_mul = self.pl.drive
            self.cars.append(car)
            self.particles.emit(x, y, 30, 160, (255, 220, 90), 0.8, 3)
            return car
        return None

    # ------------------------------------------------------------------ enter / exit
    def try_enter(self):
        pl = self.pl
        if pl.car is not None:
            return False
        best, bd = None, 70.0
        for c in self.cars:
            if c.dead:
                continue
            d = math.hypot(c.x - pl.x, c.y - pl.y)
            if d < bd + c.spec.L * 0.2:
                best, bd = c, d
        if not best:
            return False
        best.kind, best.ai, best.occupied = "player", None, True
        best.drive_mul = pl.drive
        best.dmg_mul = 0.75 if pl.cid == "tank" else 1.0
        best.sparkle = 0.0
        pl.car = best
        pl.swimming = False
        return True

    def try_exit(self):
        pl = self.pl
        c = pl.car
        if c is None or c.speed > 260:
            return False
        s, co = math.sin(c.ang), math.cos(c.ang)
        for side in (-1, 1, 2):
            if side == 2:
                ox, oy = -co * (c.spec.L * .5 + 14), -s * (c.spec.L * .5 + 14)
            else:
                ox, oy = s * side * (c.spec.W * .5 + 16), -co * side * (c.spec.W * .5 + 16)
            x, y = c.x + ox, c.y + oy
            if ped_walkable(self.world, x, y) or self.world.tile_at(x, y) == ROAD:
                if not self.world.fsolid[int(y // TILE) * self.world.W + int(x // TILE)]:
                    pl.x, pl.y = x, y
                    c.occupied = False
                    c.kind = "parked"
                    c.ai = {"t": "parked"}
                    pl.car = None
                    pl.vx = pl.vy = 0.0
                    return True
        return False

    # ------------------------------------------------------------------ effects / events
    def panic_near(self, x, y, r):
        for p in self.peds:
            dx, dy = p.x - x, p.y - y
            d = math.hypot(dx, dy)
            if d < r:
                p.panic = max(p.panic, 3.0)
                p.pdx, p.pdy = dx / (d + 1e-6), dy / (d + 1e-6)

    def explosion(self, x, y, r, dmg_car, dmg_foot, src="wreck"):
        col = (190, 90, 255) if src == "alien" else (255, 150, 40)
        self.particles.emit(x, y, 26, 230, col, 0.7, 5, -3)
        self.particles.emit(x, y, 14, 90, (60, 60, 60), 1.2, 7, 3)
        self.particles.emit(x, y, 18, 260, (255, 240, 160), 0.35, 3)
        tx, ty, *_ = self.target_state()
        if math.hypot(tx - x, ty - y) < 600:
            self.shake = max(self.shake, 12 if src != "wreck" else 8)
        for c in self.cars:
            d = math.hypot(c.x - x, c.y - y)
            if d < r + c.R:
                f = 1 - clamp(d / (r + c.R), 0, 1) * 0.6
                c.damage(dmg_car * f, self)
                if d > 1:
                    c.vx += (c.x - x) / d * 260 * f / c.spec.mass
                    c.vy += (c.y - y) / d * 260 * f / c.spec.mass
                    c.spin += self.rng.uniform(-3, 3) * f
        for p in self.peds:
            d = math.hypot(p.x - x, p.y - y)
            if d < r * 1.3:
                p.down = 2.0
                p.kx, p.ky = (p.x - x) / (d + 1) * 220, (p.y - y) / (d + 1) * 220
        self.panic_near(x, y, 350)
        pl = self.pl
        if pl.car is None and math.hypot(pl.x - x, pl.y - y) < r:
            self.hurt_player(dmg_foot)
            pl.down = 0.5
            pl.kx, pl.ky = (pl.x - x) * 3, (pl.y - y) * 3

    def hurt_player(self, amount):
        pl = self.pl
        if pl.cid == "tank":
            amount *= 0.75
        pl.health -= amount
        pl.since_hurt = 0.0
        self.shake = max(self.shake, 6)
        self.particles.emit(pl.x, pl.y, 6, 80, (220, 40, 40), 0.4, 3)
        if pl.health <= 0 and not self.over:
            self.over = True
            self.over_reason = "WASTED"

    def on_car_destroyed(self, car):
        self.pending_destroyed.append(car)

    def process_destroyed(self):
        for car in self.pending_destroyed:
            self.explosion(car.x, car.y, 85, 22, 20, "wreck")
            car.dead_t = 0.0
            if car.kind == "police":
                self.cops_wrecked += 1
                self.add_score(300, "UNIT DOWN", car.x, car.y, (255, 120, 120))
            elif car.kind == "traffic":
                self.add_score(120, "WRECKED", car.x, car.y)
                self.add_heat(8)
            if car.occupied:
                pl = self.pl
                car.occupied = False
                pl.car = None
                pl.x, pl.y = car.x + math.sin(car.ang) * 40, car.y - math.cos(car.ang) * 40
                if self.world.fsolid[int(pl.y // TILE) * self.world.W + int(pl.x // TILE)]:
                    pl.x, pl.y = car.x, car.y
                self.hurt_player(35)
                self.toast("VEHICLE DESTROYED! Find another ride (E)", (255, 120, 80), 4)
            car.kind = "wreck"
            car.ai = None
        self.pending_destroyed = []

    def on_wall_hit(self, car, imp):
        if imp < 55:
            return
        dmg = max(0.0, imp - 85) * 0.12 / (1 + (car.spec.mass - 1) * 0.2)
        car.damage(dmg, self)
        self.particles.emit(car.x, car.y, int(imp / 45) + 1, 140, (255, 220, 120), 0.3, 2)
        if car.occupied:
            self.shake = max(self.shake, min(12, imp * 0.03))
            if self.time > car.crash_cd.get("wall", 0):
                car.crash_cd["wall"] = self.time + 0.3
                pts = int((imp - 55) * 0.12)
                if pts > 0:
                    self.add_score(pts, "DAMAGE", car.x, car.y, (255, 170, 90))
                self.add_heat(imp * 0.012)

    def on_prop_broken(self, car, prop, speed):
        pts = PROP_SPEC[prop.kind][2]
        self.particles.emit(prop.x, prop.y, 8, 120, {"tree": (60, 130, 50), "hydrant": (120, 180, 255),
                                                      "lamp": (255, 240, 160)}.get(prop.kind, (170, 150, 120)), 0.5, 3)
        if car.occupied:
            self.add_score(pts, prop.kind.upper(), prop.x, prop.y, (255, 190, 100))
            self.add_heat(1.2)
            self.shake = max(self.shake, 3)

    def on_car_crash(self, a, b, imp):
        if imp < 35:
            return
        ma, mb = a.spec.mass, b.spec.mass
        fa, fb = 2 * mb / (ma + mb), 2 * ma / (ma + mb)
        a.damage(max(0.0, imp - 70) * 0.12 * fa, self)
        b.damage(max(0.0, imp - 70) * 0.12 * fb, self)
        mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
        self.particles.emit(mx, my, int(imp / 40) + 2, 150, (255, 225, 130), 0.3, 2)
        if imp > 120:
            self.panic_near(mx, my, 260)
        if a.occupied or b.occupied:
            me, other = (a, b) if a.occupied else (b, a)
            self.shake = max(self.shake, min(13, imp * 0.035))
            if self.time > other.crash_cd.get("p", 0):
                other.crash_cd["p"] = self.time + 0.35
                self.add_score(int(imp * 0.1) + 3, "CRASH", mx, my, (255, 200, 90))
                if other.kind in ("traffic", "parked"):
                    self.add_heat(imp * 0.03)
                    if other.ai and other.ai.get("t") == "traffic":
                        other.ai["panic"] = 3.0

    def traffic_decide(self, car, k, dist_entry):
        """Pick straight / left / right at the next intersection (k = crossing index)."""
        w, ai = self.world, car.ai
        axis, d, lane = ai["axis"], ai["d"], ai["lane"]
        crosses = w.vroads if axis == "h" else w.hroads
        c0, rw = crosses[k]
        far = (c0 + rw) * TILE if d > 0 else c0 * TILE
        opts = []
        ahead = far + d * 70
        px, py = (ahead, lane) if axis == "h" else (lane, ahead)
        if w.tile_at(px, py) == ROAD:
            opts.append((0.6, None))
        nax = "v" if axis == "h" else "h"
        for turn in ("r", "l"):
            if axis == "h":
                nd = d if turn == "r" else -d
            else:
                nd = -d if turn == "r" else d
            trig = w.lane_pos(nax, k, nd)
            px, py = (trig, lane + nd * 150) if axis == "h" else (lane + nd * 150, trig)
            if w.tile_at(px, py) == ROAD:
                opts.append((0.2, (nax, k, nd, trig)))
        if not opts:
            return
        pick = self.rng.choices(opts, weights=[o[0] for o in opts])[0]
        ai["pend"] = pick[1]

    # ------------------------------------------------------------------ wanted system
    def update_wanted(self, dt):
        threat = self.score + self.time * 3
        tier = 0
        for i, t in enumerate(TIER_SCORE):
            if threat >= t:
                tier = i
        if tier > self.tier:
            self.tier = tier
            self.max_tier = max(self.max_tier, tier)
            self.banner = [TIER_NAMES[tier], TIER_COLORS[tier], 4.0]
            self.add_heat(35)
            self.wanted = True
            self.escape_t = 0.0
            if tier == 3:
                self.alien_time = 0.0
        if self.tier == 3:
            self.wanted = True
            self.alien_time += dt
            if self.alien_time >= ALIEN_SURVIVE_TIME and not self.won:
                self.won = True
                self.victory = True
                self.score += 10000
                self.toast("INVASION REPELLED! +10000", (255, 220, 90), 6)
        cops = [c for c in self.cars if c.kind == "police" and not c.dead]
        if not self.wanted:
            self.heat = max(0.0, self.heat - 3 * dt)
            return
        self.heat = max(0.0, self.heat - (0.5 if self.tier < 3 else 0.0) * dt)
        tx, ty = self.target_state()[:2]
        self.survive_acc += dt
        if self.survive_acc >= 15:
            self.survive_acc = 0
            self.add_score(100 * (self.tier + 1), "SURVIVED PURSUIT", tx, ty, (120, 220, 255))
        # unit count
        want = clamp(2 + int(self.heat / 25) + self.tier, 2, 10)
        if self.tier == 3:
            want = clamp(3 + int(self.alien_time / 30), 3, 9)
        self.spawn_cd -= dt
        chasing = [c for c in cops if c.ai and c.ai["mode"] == "chase"]
        if len(cops) < want and self.spawn_cd <= 0:
            self.spawn_cop()
            self.spawn_cd = 1.6
        if self.tier == 3:
            wu = clamp(2 + int(self.alien_time / 40), 2, 6)
            while len(self.ufos) < wu:
                a = self.rng.uniform(0, 6.28)
                self.ufos.append(Ufo(tx + math.cos(a) * 900, ty + math.sin(a) * 900))
        if self.tier >= 1:
            self.rb_timer -= dt
            if self.rb_timer <= 0:
                self.rb_timer = 24.0
                self.spawn_roadblock()
        # escape detection (not in the final level)
        if self.tier < 3:
            seen = any(math.hypot(c.x - tx, c.y - ty) < 620 for c in cops if c.ai and c.ai["mode"] == "chase")
            self.escape_t = 0.0 if seen else self.escape_t + dt
            if self.escape_t >= 7.0:
                self.wanted = False
                self.heat = 0.0
                self.escapes += 1
                self.add_score(500 * (self.tier + 1), "ESCAPED POLICE!", tx, ty, (120, 255, 140))
                self.toast("You lost them!", (120, 255, 140))
                for c in cops:
                    if c.ai and c.ai["mode"] == "chase":
                        c.kind, c.ai = "parked", {"t": "parked"}
        # tactics
        self.role_t -= dt
        if self.role_t <= 0:
            self.role_t = 0.4
            chasing.sort(key=lambda c: math.hypot(c.x - tx, c.y - ty))
            for i, c in enumerate(chasing):
                c.ai["rank"], c.ai["n"] = i, len(chasing)
        self.flow_t -= dt
        if self.flow_t <= 0 and chasing:
            self.flow_t = 0.45
            self.world.build_flow(tx, ty)

    # ------------------------------------------------------------------ main update
    def update(self, dt, inp):
        dt = min(dt, 1 / 30)
        self.time += dt
        pl, w = self.pl, self.world
        pl.since_hurt += dt
        # --- player controls
        pl.moving = False
        if pl.car is not None:
            c = pl.car
            c.thr = (1.0 if inp["up"] else 0.0) - (1.0 if inp["down"] else 0.0)
            c.steer = (1.0 if inp["right"] else 0.0) - (1.0 if inp["left"] else 0.0)
            c.hand = 1.0 if inp["hand"] else 0.0
            pl.x, pl.y, pl.vx, pl.vy = c.x, c.y, c.vx, c.vy
            pl.face = c.ang
        else:
            mx = (1 if inp["right"] else 0) - (1 if inp["left"] else 0)
            my = (1 if inp["down"] else 0) - (1 if inp["up"] else 0)
            pl.swimming = w.tile_at(pl.x, pl.y) == WATER
            if pl.down > 0:
                pl.down -= dt
                pl.x, pl.y = move_foot(w, pl.x, pl.y, pl.kx * dt, pl.ky * dt, 6)
                pl.kx *= math.exp(-4 * dt)
                pl.ky *= math.exp(-4 * dt)
                pl.vx = pl.vy = 0
            elif mx or my:
                n = math.hypot(mx, my)
                sp = pl.swim if pl.swimming else pl.run * (1.55 if inp["sprint"] else 1.0)
                pl.vx, pl.vy = mx / n * sp, my / n * sp
                pl.face = math.atan2(my, mx)
                pl.x, pl.y = move_foot(w, pl.x, pl.y, pl.vx * dt, pl.vy * dt, 6)
                pl.moving = True
                pl.phase += dt * sp * 0.09
                self.walk_acc += dt
                while self.walk_acc >= 0.5:
                    self.walk_acc -= 0.5
                    self.add_score(1)
            else:
                pl.vx = pl.vy = 0.0
            if pl.since_hurt > 5 and pl.health < pl.maxhealth and not self.wanted:
                pl.health = min(pl.maxhealth, pl.health + 2 * dt)
        # --- AI controls
        for car in self.cars:
            if car.dead or car.occupied or not car.ai:
                continue
            t = car.ai["t"]
            if t == "traffic":
                traffic_ai(self, car, dt)
            elif t == "police":
                police_ai(self, car, dt)
            else:
                car.thr, car.steer, car.hand = 0.0, 0.0, 1.0
        # --- physics (2 substeps)
        h = dt / 2
        cars = self.cars
        for _ in range(2):
            for car in cars:
                car.step(h, w)
                imp = collide_world(car, w)
                if imp > car.impact:
                    car.impact = imp
                for prop, sp in collide_props(car, w):
                    self.on_prop_broken(car, prop, sp)
            n = len(cars)
            for i in range(n):
                a = cars[i]
                for j in range(i + 1, n):
                    b = cars[j]
                    imp = collide_cars(a, b)
                    if imp > 0:
                        self.on_car_crash(a, b, imp)
                        collide_world(a, w)
                        collide_world(b, w)
            for car in cars:
                if car.impact > 0:
                    self.on_wall_hit(car, car.impact)
                    car.impact = 0.0
        if pl.car is not None:
            c = pl.car
            pl.x, pl.y = c.x, c.y
            self.dist_acc += c.speed * dt
            self.dist_total += c.speed * dt
            while self.dist_acc >= 25:
                self.dist_acc -= 25
                self.add_score(1)
            if c.drifting:
                self.drift_acc += dt
                if self.drift_acc >= 0.25:
                    self.drift_acc -= 0.25
                    self.add_score(2 if pl.cid == "racer" else 1, "DRIFT" if self.rng.random() < .25 else None,
                                   c.x, c.y, (140, 220, 255))
        self.process_destroyed()
        self.update_peds(dt)
        # --- ufos, wanted, spawning
        for u in self.ufos:
            u.update(dt, self)
        self.ufos = [u for u in self.ufos if u.alive]
        self.update_wanted(dt)
        self.update_population(dt)
        self.update_effects(dt)
        # --- gifts
        if self.gift_queue and self.gift_anim is None:
            self.gift_anim = self.gift_queue.pop(0)
        if self.gift_anim:
            self.gift_anim["t"] += dt
            if self.gift_anim["t"] > 4.2:
                self.gift_anim = None
        if self.victory and self.over is False:
            pass
        if self.banner:
            self.banner[2] -= dt
            if self.banner[2] <= 0:
                self.banner = None
        for t in self.toasts:
            t[2] -= dt
        self.toasts = [t for t in self.toasts if t[2] > 0]
        for f in self.floaters:
            f[1] -= 28 * dt
            f[3] -= dt
        self.floaters = [f for f in self.floaters if f[3] > 0]
        self.shake = max(0.0, self.shake - 30 * dt)
        # camera
        tx, ty, vx, vy, _ = self.target_state()
        gx, gy = tx + clamp(vx * 0.3, -140, 140), ty + clamp(vy * 0.3, -90, 90)
        k = min(1.0, dt * 4.5)
        self.cam_x += (gx - self.cam_x) * k
        self.cam_y += (gy - self.cam_y) * k
        self.cam_x = clamp(self.cam_x, SCREEN_W / 2, w.px_w - SCREEN_W / 2)
        self.cam_y = clamp(self.cam_y, SCREEN_H / 2, w.px_h - SCREEN_H / 2)

    def update_peds(self, dt):
        w, pl = self.world, self.pl
        tx, ty = pl.x, pl.y
        moving = [c for c in self.cars if c.speed > 70 and abs(c.x - tx) < 900 and abs(c.y - ty) < 700]
        for p in self.peds:
            p.update(dt, w, moving, self.rng)
        for c in self.cars:
            if c.dead or c.speed < 45:
                continue
            hull = c.hull()
            for p in self.peds:
                if p.down > 0 or p.hit_cd > 0 or abs(p.x - c.x) > c.R + 8 or abs(p.y - c.y) > c.R + 8:
                    continue
                for (cx, cy, r) in hull:
                    if (p.x - cx) ** 2 + (p.y - cy) ** 2 < (r + 5) ** 2:
                        sp = c.speed
                        nx, ny = p.x - cx, p.y - cy
                        nd = math.hypot(nx, ny) + 1e-6
                        p.kx, p.ky = c.vx * 0.8 + nx / nd * 90, c.vy * 0.8 + ny / nd * 90
                        p.down, p.hit_cd = 1.5 + sp / 400, 3.0
                        c.vx *= 0.985
                        c.vy *= 0.985
                        self.particles.emit(p.x, p.y, 5, 90, (230, 230, 230), 0.3, 2)
                        self.panic_near(p.x, p.y, 240)
                        if c.occupied:
                            self.add_score(25, "BYSTANDER", p.x, p.y, (255, 200, 140))
                            self.add_heat(5)
                        break
            if pl.car is None and not pl.swimming and pl.down <= 0 and c.speed > 55:
                for (cx, cy, r) in hull:
                    if (pl.x - cx) ** 2 + (pl.y - cy) ** 2 < (r + 6) ** 2 and pl.since_hurt > 0.7:
                        nx, ny = pl.x - cx, pl.y - cy
                        nd = math.hypot(nx, ny) + 1e-6
                        pl.kx, pl.ky = c.vx * 0.7 + nx / nd * 80, c.vy * 0.7 + ny / nd * 80
                        pl.down = 0.6
                        self.hurt_player(min(40, 6 + c.speed * 0.1))
                        break

    def update_population(self, dt):
        w = self.world
        tx, ty = self.target_state()[:2]
        keep = []
        for c in self.cars:
            d = math.hypot(c.x - tx, c.y - ty)
            if c.dead:
                c.dead_t += dt
                if c.dead_t > 14 or d > 1900:
                    continue
            elif not c.occupied:
                far = 1900 if c.kind != "parked" else 2400
                if d > far and not getattr(c, "sparkle", 0):
                    continue
                if c.kind == "police" and not self.wanted:
                    c.kind, c.ai = "parked", {"t": "parked"}
                if c.kind in ("traffic",) and c.age > 6 and d > 800 and not w.nav[int(c.y // TILE) * w.W + int(c.x // TILE)] \
                        and c.stuck_t > 8:
                    continue
            if hasattr(c, "sparkle") and c.sparkle > 0:
                c.sparkle -= dt
            keep.append(c)
        self.cars = keep
        self.peds = [p for p in self.peds if math.hypot(p.x - tx, p.y - ty) < 1300]
        ntraffic = sum(1 for c in self.cars if c.kind == "traffic")
        if ntraffic < 26 and self.rng.random() < 0.15:
            self.spawn_traffic(760, 1300)
        if len(self.peds) < 44 and self.rng.random() < 0.3:
            self.spawn_ped(720, 1100)
        if self.rng.random() < 0.02:
            self.spawn_parked(False)

    def update_effects(self, dt):
        self.particles.update(dt)
        tx, ty = self.target_state()[:2]
        for c in self.cars:
            if abs(c.x - tx) > 700 or abs(c.y - ty) > 450:
                continue
            frac = c.hp / c.maxhp
            if c.dead:
                if self.rng.random() < 0.5:
                    self.particles.emit(c.x, c.y, 1, 30, (255, 140, 30), 0.5, 4, -4, 0, -40)
                if self.rng.random() < 0.4:
                    self.particles.emit(c.x, c.y, 1, 25, (50, 50, 50), 1.2, 5, 4, 0, -30)
            elif frac < 0.35 and self.rng.random() < (0.35 if frac > 0.18 else 0.7):
                col = (70, 70, 70) if frac > 0.18 else (255, 130, 40)
                self.particles.emit(c.x, c.y, 1, 25, col, 0.8, 4, 3, 0, -30)
            if c.drifting:
                co, si = math.cos(c.ang), math.sin(c.ang)
                for sgn in (-1, 1):
                    rx = c.x - co * c.spec.L * 0.35 - si * sgn * c.spec.W * 0.4
                    ry = c.y - si * c.spec.L * 0.35 + co * sgn * c.spec.W * 0.4
                    self.decals.append((rx, ry, self.time))
                    if self.rng.random() < 0.4:
                        self.particles.emit(rx, ry, 1, 20, (200, 200, 200), 0.6, 4, 4)


# ----------------------------------------------------------------------------
# Rendering helpers: sprites, people, text
# ----------------------------------------------------------------------------
_sprites, _rot_cache, _glow_cache, _font_cache = {}, {}, {}, {}


def font(size):
    f = _font_cache.get(size)
    if f is None:
        f = _font_cache[size] = pygame.font.Font(None, size)
    return f


def text(surf, s, pos, size=24, color=(255, 255, 255), center=False, shadow=True, right=False):
    f = font(size)
    img = f.render(str(s), True, color)
    r = img.get_rect()
    if center:
        r.center = pos
    elif right:
        r.topright = pos
    else:
        r.topleft = pos
    if shadow:
        sh = f.render(str(s), True, (0, 0, 0))
        surf.blit(sh, (r.x + 2, r.y + 2))
    surf.blit(img, r)
    return r


def glow(color, r):
    key = (color, r)
    g = _glow_cache.get(key)
    if g is None:
        g = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        for i in range(r, 0, -2):
            a = int(120 * (1 - i / r) ** 1.5) + 8
            pygame.draw.circle(g, (*color, min(255, a)), (r, r), i)
        _glow_cache[key] = g
    return g


def build_sprite(spec, color):
    L, W, pad = spec.L, spec.W, 6
    s = pygame.Surface((L + pad * 2, W + pad * 2), pygame.SRCALPHA)
    x0, y0 = pad, pad
    st = spec.style
    dark = shade(color, 0.6)
    glass = (38, 56, 78)
    if st == "pod":
        pygame.draw.ellipse(s, (60, 20, 100), (x0 - 2, y0 - 2, L + 4, W + 4))
        pygame.draw.ellipse(s, color, (x0 + 2, y0 + 1, L - 4, W - 2))
        pygame.draw.ellipse(s, (90, 255, 230), (x0 + 2, y0 + 1, L - 4, W - 2), 2)
        pygame.draw.ellipse(s, (160, 255, 250), (x0 + L * 0.35, y0 + W * 0.25, L * 0.35, W * 0.5))
        pygame.draw.circle(s, (255, 255, 255), (x0 + L - 8, y0 + W // 2), 3)
        return s
    wl = 14 if st in ("heavy", "apc", "armored", "offroad", "bus") else 12
    ww = 7 if wl == 14 else 6
    for fx in ((0.2, 0.8) if st not in ("heavy", "bus", "apc") else (0.18, 0.5, 0.84)):
        for top in (True, False):
            pygame.draw.rect(s, (18, 18, 20), (x0 + L * fx - wl / 2, y0 - 3 if top else y0 + W - ww + 3, wl, ww),
                             border_radius=2)
    pygame.draw.rect(s, color, (x0, y0, L, W), border_radius=8)
    pygame.draw.rect(s, dark, (x0, y0, L, W), 2, border_radius=8)
    cab = pygame.Rect(x0 + L * 0.32, y0 + 3, L * 0.42, W - 6)
    if st in ("sport", "super", "phantom"):
        cab = pygame.Rect(x0 + L * 0.38, y0 + 4, L * 0.34, W - 8)
    if st in ("van", "bus"):
        cab = pygame.Rect(x0 + L * 0.08, y0 + 3, L * 0.84, W - 6)
    if st in ("heavy", "pickup"):
        cab = pygame.Rect(x0 + L * 0.58, y0 + 3, L * 0.32, W - 6)
    if st in ("armored", "apc"):
        cab = pygame.Rect(x0 + L * 0.62, y0 + 5, L * 0.22, W - 10)
    pygame.draw.rect(s, glass, cab, border_radius=4)
    roof_col = shade(color, 1.18) if st not in ("police", "phantom", "military", "apc") else shade(color, 1.1)
    roof = cab.inflate(-cab.w * 0.32, -6)
    if st in ("van", "bus"):
        roof = cab.inflate(-cab.w * 0.15, -8)
    pygame.draw.rect(s, roof_col, roof, border_radius=3)
    if st in ("sport", "super"):
        for dy in (-2, 2):
            pygame.draw.line(s, (240, 240, 245), (x0 + 3, y0 + W // 2 + dy), (x0 + L - 3, y0 + W // 2 + dy), 1)
    elif st == "muscle":
        for dy in (-3, 3):
            pygame.draw.line(s, (20, 20, 20), (x0 + L * 0.74, y0 + W // 2 + dy), (x0 + L - 4, y0 + W // 2 + dy), 3)
        pygame.draw.rect(s, (20, 20, 20), (x0 + L * 0.82, y0 + W // 2 - 4, 8, 8), border_radius=2)
    elif st in ("suv", "offroad"):
        for k in (0.4, 0.5, 0.6):
            pygame.draw.line(s, (30, 30, 30), (x0 + L * k, y0 + 5), (x0 + L * k, y0 + W - 5), 1)
        if st == "offroad":
            pygame.draw.circle(s, (25, 25, 25), (x0 + 3, y0 + W // 2), 6)
            pygame.draw.circle(s, (90, 90, 90), (x0 + 3, y0 + W // 2), 3)
    elif st == "bus":
        for k in range(1, 8):
            pygame.draw.line(s, (200, 200, 205), (x0 + L * k / 8, y0 + 4), (x0 + L * k / 8, y0 + W - 4), 1)
    elif st == "pickup":
        pygame.draw.rect(s, shade(color, 0.5), (x0 + 3, y0 + 3, L * 0.5, W - 6), border_radius=3)
    elif st == "heavy":
        pygame.draw.rect(s, (70, 72, 80), (x0 + 3, y0 + 3, L * 0.52, W - 6), border_radius=3)
        pygame.draw.rect(s, (40, 40, 44), (x0 + 3, y0 + 3, L * 0.52, W - 6), 2, border_radius=3)
        pygame.draw.circle(s, (170, 170, 175), (x0 + L * 0.56, y0 + 5), 2)
        pygame.draw.circle(s, (170, 170, 175), (x0 + L * 0.56, y0 + W - 5), 2)
    elif st == "armored":
        for k in range(1, 5):
            pygame.draw.line(s, shade(color, 0.7), (x0 + L * k * 0.15, y0 + 3), (x0 + L * k * 0.15, y0 + W - 3), 2)
        for k in range(8):
            pygame.draw.circle(s, (170, 175, 185), (x0 + 6 + k * (L - 12) // 7, y0 + 4), 1)
            pygame.draw.circle(s, (170, 175, 185), (x0 + 6 + k * (L - 12) // 7, y0 + W - 4), 1)
    elif st == "police":
        pygame.draw.rect(s, (235, 235, 240), (x0 + L * 0.2, y0 + 1, L * 0.52, W - 2), border_radius=4)
        pygame.draw.rect(s, glass, cab, border_radius=4)
        pygame.draw.rect(s, (230, 230, 235), roof, border_radius=3)
    elif st == "swat":
        pygame.draw.rect(s, (230, 230, 235), (x0 + L * 0.1, y0 + W // 2 - 2, L * 0.8, 4))
    elif st == "military":
        pygame.draw.circle(s, shade(color, 0.7), (x0 + L * 0.45, y0 + W // 2), W * 0.3)
        pygame.draw.line(s, (40, 45, 35), (x0 + L * 0.45, y0 + W // 2), (x0 + L * 0.95, y0 + W // 2), 3)
    elif st == "apc":
        pygame.draw.circle(s, shade(color, 0.75), (x0 + L * 0.4, y0 + W // 2), W * 0.3)
        pygame.draw.line(s, (35, 40, 30), (x0 + L * 0.4, y0 + W // 2), (x0 + L * 0.85, y0 + W // 2), 4)
    elif st == "phantom":
        for dy in (-W // 2 + 2, W // 2 - 2):
            pygame.draw.line(s, (0, 255, 220), (x0 + 4, y0 + W // 2 + dy), (x0 + L - 4, y0 + W // 2 + dy), 2)
        pygame.draw.rect(s, (0, 255, 220), (x0, y0, L, W), 1, border_radius=8)
    for dy in (3, W - 8):
        pygame.draw.rect(s, (255, 250, 200), (x0 + L - 4, y0 + dy, 4, 5), border_radius=1)
        pygame.draw.rect(s, (200, 30, 30), (x0, y0 + dy, 3, 5), border_radius=1)
    return s


def car_surface(spec, color, ang, dead=False):
    q = int(round(math.degrees(ang) / 6.0)) % 60
    key = (spec.id, color, q, dead)
    r = _rot_cache.get(key)
    if r is None:
        sk = (spec.id, color)
        base = _sprites.get(sk)
        if base is None:
            base = _sprites[sk] = build_sprite(spec, color)
        spr = base
        if dead:
            spr = base.copy()
            spr.fill((70, 62, 60, 255), special_flags=pygame.BLEND_RGBA_MULT)
        rot = pygame.transform.rotate(spr, -q * 6.0)
        sh = pygame.mask.from_surface(rot).to_surface(setcolor=(0, 0, 0, 80), unsetcolor=(0, 0, 0, 0))
        r = _rot_cache[key] = (rot, sh)
    return r


def draw_person(surf, x, y, face, phase, shirt, pants, skin, hair, scale=1.0, swim=False, down=False):
    c, s = math.cos(face), math.sin(face)
    px, py = -s, c
    k = scale
    if down:
        pygame.draw.line(surf, shirt, (x - c * 5 * k, y - s * 5 * k), (x + c * 4 * k, y + s * 4 * k), int(5 * k))
        pygame.draw.circle(surf, skin, (int(x + c * 7 * k), int(y + s * 7 * k)), int(3.5 * k))
        return
    pygame.draw.ellipse(surf, (0, 0, 0, 60) if False else (25, 40, 25), (x - 6 * k + 2, y - 4 * k + 3, 12 * k, 9 * k))
    sw = math.sin(phase)
    if swim:
        pygame.draw.circle(surf, (190, 225, 255), (int(x), int(y)), int(9 * k), 1)
    else:
        for side in (-1, 1):
            lx = x + px * side * 2.5 * k + c * sw * side * 4 * k
            ly = y + py * side * 2.5 * k + s * sw * side * 4 * k
            pygame.draw.circle(surf, pants, (int(lx), int(ly)), max(1, int(2.4 * k)))
    for side in (-1, 1):
        ax = x + px * side * 5 * k
        ay = y + py * side * 5 * k
        hx = ax + c * (-sw * side) * 4.5 * k
        hy = ay + s * (-sw * side) * 4.5 * k
        pygame.draw.line(surf, shirt, (ax, ay), (hx, hy), max(2, int(2.5 * k)))
        pygame.draw.circle(surf, skin, (int(hx), int(hy)), max(1, int(1.6 * k)))
    pygame.draw.line(surf, shirt, (x + px * 5 * k, y + py * 5 * k), (x - px * 5 * k, y - py * 5 * k), int(5 * k))
    pygame.draw.circle(surf, skin, (int(x + c * .5 * k), int(y + s * .5 * k)), int(3.6 * k))
    pygame.draw.circle(surf, hair, (int(x - c * 1.4 * k), int(y - s * 1.4 * k)), int(2.8 * k))


# ----------------------------------------------------------------------------
# The playable game: rendering, menus, main loop
# ----------------------------------------------------------------------------
class Game(GameLogic):
    def __init__(self, headless=False):
        pygame.init()
        pygame.display.set_caption("Neon Coast: Wanted")
        try:
            self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), pygame.SCALED | pygame.RESIZABLE)
        except pygame.error:
            self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        self.clock = pygame.time.Clock()
        self.shadow = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        self.tint = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        super().__init__()
        self.state = "garage"
        self.tab = 0
        self.sel = 0
        self.running = True
        self.t_anim = 0.0
        self.mm = self.world.build_minimap()
        self.fps = 60.0
        self.show_fps = False
        self.rects = {}
        self.pause_msg = ""

    # ------------------------------------------------------------------ run control
    def start_game(self):
        self.new_run()
        self.mm = self.world.build_minimap()
        self.state = "play"
        self.toast("Drive!  WASD move | SPACE drift | E enter/exit car | P pause", (200, 230, 255), 6)

    def go_garage(self):
        self.state = "garage"
        self.sel = 0
        self.tab = 0

    def get_input(self):
        k = pygame.key.get_pressed()
        return dict(up=k[pygame.K_w] or k[pygame.K_UP], down=k[pygame.K_s] or k[pygame.K_DOWN],
                    left=k[pygame.K_a] or k[pygame.K_LEFT], right=k[pygame.K_d] or k[pygame.K_RIGHT],
                    hand=k[pygame.K_SPACE], sprint=k[pygame.K_LSHIFT] or k[pygame.K_RSHIFT])

    # ------------------------------------------------------------------ main loop
    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            self.fps = self.fps * 0.95 + (1.0 / max(dt, 1e-4)) * 0.05
            self.t_anim += dt
            for e in pygame.event.get():
                self.handle_event(e)
            if self.state == "play":
                self.update(dt, self.get_input())
                if self.over:
                    self.finish_run()
                    self.state = "over"
                elif self.victory:
                    self.victory = False
                    self.finish_run()
                    self.state = "victory"
            self.draw()
            pygame.display.flip()
        pygame.quit()

    def handle_event(self, e):
        if e.type == pygame.QUIT:
            if self.state in ("play", "paused"):
                self.finish_run()
            self.running = False
        elif e.type == pygame.KEYDOWN:
            self.on_key(e.key)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.state == "garage":
            self.on_click(e.pos)

    def on_key(self, key):
        st = self.state
        if key == pygame.K_F3:
            self.show_fps = not self.show_fps
        if st == "play":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.state = "paused"
            elif key == pygame.K_e:
                if self.pl.car is None:
                    self.try_enter()
                else:
                    self.try_exit()
            elif key == pygame.K_F9:          # debug / fun: +1000 points
                self.add_score(1000)
        elif st == "paused":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.state = "play"
            elif key == pygame.K_q:
                self.finish_run()
                self.go_garage()
        elif st == "garage":
            self.garage_key(key)
        elif st == "over":
            if key in (pygame.K_RETURN, pygame.K_SPACE):
                self.go_garage()
        elif st == "victory":
            if key == pygame.K_c:
                self.state = "play"
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.go_garage()

    # ------------------------------------------------------------------ garage logic
    def garage_items(self):
        if self.tab == 0:
            return VEHICLES
        if self.tab == 1:
            return [dict(id=c, **CHARACTERS[c]) for c in CHAR_ORDER]
        if self.tab == 2:
            return list(UPGRADE_INFO.items())
        return list(reversed(self.save["log"])) or ["No gifts yet - earn 1,000 points in a run!"]

    def garage_key(self, key):
        items = self.garage_items()
        if key == pygame.K_ESCAPE:
            self.running = False
        elif key in (pygame.K_TAB, pygame.K_RIGHT, pygame.K_d):
            self.tab, self.sel = (self.tab + 1) % 4, 0
        elif key in (pygame.K_LEFT, pygame.K_a):
            self.tab, self.sel = (self.tab - 1) % 4, 0
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.sel = (self.sel + 1) % len(items)
        elif key in (pygame.K_UP, pygame.K_w):
            self.sel = (self.sel - 1) % len(items)
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            self.garage_choose(start=(key == pygame.K_SPACE or self.tab != 1))

    def garage_choose(self, start=True):
        s = self.save
        if self.tab == 0:
            v = VEHICLES[self.sel]
            if v.id not in s["vehicles"]:
                return
            s["sel_vehicle"] = v.id
        elif self.tab == 1:
            cid = CHAR_ORDER[self.sel]
            if cid not in s["characters"]:
                return
            s["sel_char"] = cid
            if not start:
                self.tab, self.sel = 0, max(0, [v.id for v in VEHICLES].index(s["sel_vehicle"]))
                write_save(s)
                return
        write_save(s)
        if start:
            self.start_game()

    def on_click(self, pos):
        for name, r in self.rects.items():
            if r.collidepoint(pos):
                if name.startswith("tab"):
                    self.tab, self.sel = int(name[3:]), 0
                elif name.startswith("item"):
                    self.sel = int(name[4:])
                    if self.tab < 2:
                        self.garage_choose(start=False if self.tab == 1 else False)
                        if self.tab == 0 and VEHICLES[self.sel].id in self.save["vehicles"]:
                            self.save["sel_vehicle"] = VEHICLES[self.sel].id
                elif name == "start":
                    write_save(self.save)
                    self.start_game()
                return

    # ------------------------------------------------------------------ drawing: world
    def draw(self):
        scr = self.screen
        if self.state == "garage":
            self.draw_garage(scr)
        else:
            self.draw_world(scr)
            self.draw_hud(scr)
            if self.state == "paused":
                self.draw_overlay(scr, "PAUSED", "P / ESC resume   |   Q quit to garage",
                                  ["W/Up gas   S/Down brake/reverse   A/D steer   SPACE handbrake drift",
                                   "E enter / exit vehicle   SHIFT sprint on foot   F3 fps"])
            elif self.state == "over":
                self.draw_gameover(scr)
            elif self.state == "victory":
                self.draw_overlay(scr, "INVASION REPELLED!", "ENTER garage   |   C keep playing",
                                  ["You survived the alien onslaught!  +10,000 bonus",
                                   "Final score: {:,}".format(int(self.score))])
        if self.show_fps:
            text(scr, "%d fps" % self.fps, (SCREEN_W - 90, 8), 22)

    def draw_world(self, scr):
        w = self.world
        scr.fill((10, 10, 16))
        sx = sy = 0
        if self.shake > 0:
            sx, sy = self.rng.uniform(-1, 1) * self.shake, self.rng.uniform(-1, 1) * self.shake
        ox = int(self.cam_x - SCREEN_W / 2 + sx)
        oy = int(self.cam_y - SCREEN_H / 2 + sy)
        CH = 16 * TILE
        for cy in range(max(0, oy // CH), min(w.H // 16 + 1, (oy + SCREEN_H) // CH + 1)):
            for cx in range(max(0, ox // CH), min(w.W // 16 + 1, (ox + SCREEN_W) // CH + 1)):
                scr.blit(w.get_chunk(cx, cy), (cx * CH - ox, cy * CH - oy))
        t = self.time if self.state != "garage" else self.t_anim
        # animated water
        if ox + SCREEN_W > w.beach_x * TILE:
            for ty in range(max(0, oy // TILE), min(w.H, (oy + SCREEN_H) // TILE + 1)):
                for tx in range(max(w.beach_x, ox // TILE), min(w.W, (ox + SCREEN_W) // TILE + 1)):
                    if w.tiles[ty * w.W + tx] == WATER:
                        ph = t * 1.5 + tx * 0.9 + ty * 0.5
                        px, py = tx * TILE - ox, ty * TILE - oy + 20 + math.sin(ph) * 8
                        pygame.draw.line(scr, (150, 205, 240), (px + 6, py), (px + 22, py), 1)
        # skid marks
        for (x, y, tb) in self.decals:
            age = t - tb
            if age < 10:
                sx_, sy_ = int(x - ox), int(y - oy)
                if 0 <= sx_ < SCREEN_W and 0 <= sy_ < SCREEN_H:
                    pygame.draw.circle(scr, (32, 32, 36) if age < 6 else (42, 42, 46), (sx_, sy_), 2)
        vis = [b for b in w.buildings if b.x - ox < SCREEN_W + 400 and b.x + b.w - ox > -400 and
               b.y - oy < SCREEN_H + 400 and b.y + b.h - oy > -400]
        # shadows + entrance mats
        sh = self.shadow
        sh.fill((0, 0, 0, 0))
        for b in vis:
            bx, by = b.x - ox, b.y - oy
            ds = min(110, b.ht * 0.3)
            dx, dy = ds * 0.7, ds
            A, B, C, D = (bx, by), (bx + b.w, by), (bx + b.w, by + b.h), (bx, by + b.h)
            pts = [A, B, C, D]
            sh_col = (0, 0, 0, 70)
            pygame.draw.polygon(sh, sh_col, [(p[0] + dx, p[1] + dy) for p in pts])
            for i in range(4):
                p1, p2 = pts[i], pts[(i + 1) % 4]
                pygame.draw.polygon(sh, sh_col, [p1, p2, (p2[0] + dx, p2[1] + dy), (p1[0] + dx, p1[1] + dy)])
            mat = {"S": (b.cx - ox - 14, by + b.h + 1, 28, 7), "N": (b.cx - ox - 14, by - 8, 28, 7),
                   "E": (bx + b.w + 1, b.cy - oy - 14, 7, 28), "W": (bx - 8, b.cy - oy - 14, 7, 28)}[b.door]
            pygame.draw.rect(scr, (120, 60, 50) if b.kind == "house" else (60, 70, 90), mat)
        for car in self.cars:
            if abs(car.x - self.cam_x) < 700 and abs(car.y - self.cam_y) < 450 and getattr(car, "sparkle", 0) > 0:
                scr.blit(glow((255, 220, 90), 60), (car.x - ox - 60, car.y - oy - 60))
        scr.blit(sh, (0, 0))
        # props (ground level)
        canopies = []
        for ty in range(max(0, oy // TILE - 1), min(w.H, (oy + SCREEN_H) // TILE + 2)):
            for tx in range(max(0, ox // TILE - 1), min(w.W, (ox + SCREEN_W) // TILE + 2)):
                lst = w.props.get((tx, ty))
                if lst:
                    for p in lst:
                        self.draw_prop(scr, p, ox, oy, canopies)
        self.draw_signals(scr, ox, oy, t)
        # entities
        for car in self.cars:
            if car.dead or car.kind == "wreck":
                self.draw_car(scr, car, ox, oy)
        for car in self.cars:
            if not car.dead and car.kind != "wreck" and not car.occupied:
                self.draw_car(scr, car, ox, oy)
        for p in self.peds:
            x, y = p.x - ox, p.y - oy
            if -20 < x < SCREEN_W + 20 and -20 < y < SCREEN_H + 20:
                draw_person(scr, x, y, p.face, p.phase, p.shirt, p.pants, p.skin, p.hair,
                            down=p.down > 0, swim=w.tile_at(p.x, p.y) == WATER)
        pl = self.pl
        if pl.car is None:
            ch = pl.char
            draw_person(scr, pl.x - ox, pl.y - oy, pl.face, pl.phase, ch["shirt"], (50, 50, 70), ch["skin"],
                        (40, 30, 25), 1.3, pl.swimming, pl.down > 0)
            pygame.draw.polygon(scr, (255, 230, 60), [(pl.x - ox, pl.y - oy - 24), (pl.x - ox - 6, pl.y - oy - 33),
                                                      (pl.x - ox + 6, pl.y - oy - 33)])
        else:
            self.draw_car(scr, pl.car, ox, oy)
        for (x, y, r) in canopies:
            pygame.draw.circle(scr, (24, 70, 30), (int(x - ox + 4), int(y - oy + 5)), r)
            pygame.draw.circle(scr, (44, 112, 48), (int(x - ox), int(y - oy)), r)
            pygame.draw.circle(scr, (66, 150, 66), (int(x - ox - 3), int(y - oy - 3)), r * 2 // 3)
        # buildings
        vis.sort(key=lambda b: (int(b.ht // 40), -((b.cx - self.cam_x) ** 2 + (b.cy - self.cam_y) ** 2)))
        for b in vis:
            self.draw_building(scr, b, ox, oy)
        self.particles.draw(scr, ox, oy)
        # aliens
        for u in self.ufos:
            self.draw_ufo(scr, u, ox, oy)
        for f in self.floaters:
            text(scr, f[2], (f[0] - ox, f[1] - oy), 22, f[4], center=True)
        if self.tier == 3 and self.state != "garage":
            self.tint.fill((60, 0, 90, 70))
            scr.blit(self.tint, (0, 0))

    def draw_car(self, scr, car, ox, oy):
        x, y = car.x - ox, car.y - oy
        if not (-120 < x < SCREEN_W + 120 and -120 < y < SCREEN_H + 120):
            return
        rot, sh = car_surface(car.spec, car.color, car.ang, car.dead or car.kind == "wreck")
        scr.blit(sh, (x - sh.get_width() / 2 + 3, y - sh.get_height() / 2 + 4))
        scr.blit(rot, (x - rot.get_width() / 2, y - rot.get_height() / 2))
        if car.flash > 0:
            scr.blit(glow((255, 255, 255), 28), (x - 28, y - 28))
        if car.kind == "police" and not car.dead:
            c, s = math.cos(car.ang), math.sin(car.ang)
            ph = int(self.time * 9) % 2
            tcol = (255, 40, 40) if car.spec.style in ("police", "swat") else (255, 160, 40) \
                if car.spec.style in ("military", "apc") else (120, 255, 230)
            for k, lat in enumerate((-5, 5)):
                col = tcol if (k + ph) % 2 == 0 else (60, 100, 255) if tcol == (255, 40, 40) else (255, 255, 255)
                lx, ly = x - s * lat, y + c * lat
                pygame.draw.circle(scr, col, (int(lx), int(ly)), 3)
                scr.blit(glow(col, 20), (lx - 20, ly - 20))
        if car.dead:
            return
        # overhead health bar for enemies near the player's attention
        if car.kind == "police" and car.hp < car.maxhp:
            pygame.draw.rect(scr, (0, 0, 0), (x - 15, y - car.spec.L * 0.5 - 9, 30, 4))
            pygame.draw.rect(scr, (255, 80, 80), (x - 14, y - car.spec.L * 0.5 - 8, 28 * car.hp / car.maxhp, 2))

    def draw_prop(self, scr, p, ox, oy, canopies):
        x, y = p.x - ox, p.y - oy
        if not p.alive:
            if p.kind in ("tree",):
                pygame.draw.circle(scr, (60, 45, 30), (int(x), int(y)), 4)
            elif p.kind != "lamp":
                pygame.draw.circle(scr, (80, 70, 60), (int(x), int(y)), 3)
            else:
                pygame.draw.line(scr, (60, 60, 65), (x, y), (x + 9, y + 6), 3)
            return
        k = p.kind
        if k == "lamp":
            pygame.draw.circle(scr, (50, 50, 56), (int(x), int(y)), 5)
            pygame.draw.circle(scr, (255, 245, 190), (int(x), int(y)), 3)
            scr.blit(glow((255, 235, 160), 16), (x - 16, y - 16))
        elif k == "hydrant":
            pygame.draw.circle(scr, (200, 40, 40), (int(x), int(y)), 5)
            pygame.draw.circle(scr, (240, 220, 80), (int(x), int(y)), 2)
        elif k == "trash":
            pygame.draw.circle(scr, (90, 100, 105), (int(x), int(y)), 6)
            pygame.draw.circle(scr, (50, 56, 60), (int(x), int(y)), 4)
        elif k == "bench":
            pygame.draw.rect(scr, (120, 80, 45), (x - 9, y - 4, 18, 8), border_radius=2)
            pygame.draw.rect(scr, (80, 50, 30), (x - 9, y - 4, 18, 8), 1, border_radius=2)
        elif k == "crate":
            pygame.draw.rect(scr, (170, 125, 70), (x - 11, y - 11, 22, 22))
            pygame.draw.rect(scr, (110, 80, 40), (x - 11, y - 11, 22, 22), 2)
            pygame.draw.line(scr, (110, 80, 40), (x - 11, y - 11), (x + 11, y + 11), 2)
        elif k == "cone":
            pygame.draw.circle(scr, (255, 120, 30), (int(x), int(y)), 4)
        elif k == "bush":
            pygame.draw.circle(scr, (40, 100, 50), (int(x), int(y)), 8)
            pygame.draw.circle(scr, (60, 135, 66), (int(x - 2), int(y - 2)), 5)
        elif k == "tree":
            canopies.append((p.x, p.y, 15))

    def draw_signals(self, scr, ox, oy, t):
        w = self.world
        st = w.light_state(t)
        for (x0, vw) in w.vroads:
            if not (-200 < x0 * TILE - ox < SCREEN_W + 200):
                continue
            for (y0, hw) in w.hroads:
                if not (-200 < y0 * TILE - oy < SCREEN_H + 200):
                    continue
                hc = (60, 230, 90) if st == "H" else (240, 50, 50)
                vc = (60, 230, 90) if st == "V" else (240, 50, 50)
                for cx, cy in ((x0 * TILE - 7, y0 * TILE - 7), ((x0 + vw) * TILE + 7, y0 * TILE - 7),
                               (x0 * TILE - 7, (y0 + hw) * TILE + 7), ((x0 + vw) * TILE + 7, (y0 + hw) * TILE + 7)):
                    px, py = cx - ox, cy - oy
                    pygame.draw.rect(scr, (25, 25, 28), (px - 6, py - 4, 12, 8), border_radius=2)
                    pygame.draw.circle(scr, hc, (int(px - 3), int(py)), 2)
                    pygame.draw.circle(scr, vc, (int(px + 3), int(py)), 2)

    def draw_building(self, scr, b, ox, oy):
        bx, by = b.x - ox, b.y - oy
        cx, cy = SCREEN_W / 2, SCREEN_H / 2
        k = b.ht * 0.0005

        def rp(px, py):
            return (px + (px - cx) * k, py + (py - cy) * k)
        A, B, C, D = (bx, by), (bx + b.w, by), (bx + b.w, by + b.h), (bx, by + b.h)
        rA, rB, rC, rD = rp(*A), rp(*B), rp(*C), rp(*D)
        walls = []
        if cy < by:
            walls.append((A, B, rB, rA, 0.78, "N"))
        if cy > by + b.h:
            walls.append((D, C, rC, rD, 1.0, "S"))
        if cx < bx:
            walls.append((A, D, rD, rA, 0.66, "W"))
        if cx > bx + b.w:
            walls.append((B, C, rC, rB, 0.88, "E"))
        tower = b.kind == "tower"
        for (p1, p2, q2, q1, f, side) in walls:
            pygame.draw.polygon(scr, shade(b.wall, f), [p1, p2, q2, q1])
            nrows = b.floors if tower else (1 if b.kind == "house" else 0)
            for r in range(nrows):
                t = (r + 0.55) / (nrows + 0.2)
                a1 = (p1[0] + (q1[0] - p1[0]) * t, p1[1] + (q1[1] - p1[1]) * t)
                a2 = (p2[0] + (q2[0] - p2[0]) * t, p2[1] + (q2[1] - p2[1]) * t)
                if tower:
                    lit = ((int(b.x // TILE) * 7 + int(b.y // TILE) * 3 + r * 5 + ord(side)) % 5) < 2
                    col = shade((255, 232, 150), f) if lit else shade((120, 160, 200), f * 0.8)
                    pygame.draw.line(scr, col, a1, a2, 3)
                else:
                    for (u0, u1) in ((0.18, 0.4), (0.6, 0.82)):
                        pygame.draw.line(scr, shade((170, 215, 240), f),
                                         (a1[0] + (a2[0] - a1[0]) * u0, a1[1] + (a2[1] - a1[1]) * u0),
                                         (a1[0] + (a2[0] - a1[0]) * u1, a1[1] + (a2[1] - a1[1]) * u1), 3)
            if side == b.door:   # entrance
                u0, u1, t0 = (0.42, 0.58, 0.32) if b.kind != "warehouse" else (0.3, 0.7, 0.5)
                if tower:
                    t0 = 0.12
                d0 = (p1[0] + (p2[0] - p1[0]) * u0, p1[1] + (p2[1] - p1[1]) * u0)
                d1 = (p1[0] + (p2[0] - p1[0]) * u1, p1[1] + (p2[1] - p1[1]) * u1)
                e0 = (d0[0] + (q1[0] - p1[0]) * t0, d0[1] + (q1[1] - p1[1]) * t0)
                e1 = (d1[0] + (q2[0] - p2[0]) * t0, d1[1] + (q2[1] - p2[1]) * t0)
                pygame.draw.polygon(scr, (45, 32, 28) if b.kind != "tower" else (150, 220, 240), [d0, d1, e1, e0])
        rr = pygame.Rect(int(rA[0]), int(rA[1]), int(rC[0] - rA[0]), int(rC[1] - rA[1]))
        pygame.draw.rect(scr, b.roof, rr)
        edge = shade(b.roof, 0.7)
        if b.kind == "house":
            if rr.w >= rr.h:
                pygame.draw.rect(scr, shade(b.roof, 0.82), (rr.x, rr.centery, rr.w, rr.h - rr.h // 2))
                pygame.draw.line(scr, shade(b.roof, 1.2), (rr.x, rr.centery), (rr.right, rr.centery), 2)
            else:
                pygame.draw.rect(scr, shade(b.roof, 0.82), (rr.centerx, rr.y, rr.w - rr.w // 2, rr.h))
                pygame.draw.line(scr, shade(b.roof, 1.2), (rr.centerx, rr.y), (rr.centerx, rr.bottom), 2)
        elif b.kind == "warehouse":
            step = 14
            if rr.w >= rr.h:
                for x in range(rr.x + step, rr.right, step):
                    pygame.draw.line(scr, shade(b.roof, 0.88), (x, rr.y), (x, rr.bottom), 1)
            else:
                for y in range(rr.y + step, rr.bottom, step):
                    pygame.draw.line(scr, shade(b.roof, 0.88), (rr.x, y), (rr.right, y), 1)
        elif b.kind == "container":
            for x in range(rr.x + 6, rr.right, 6):
                pygame.draw.line(scr, shade(b.roof, 0.85), (x, rr.y), (x, rr.bottom), 1)
        elif tower:
            pygame.draw.rect(scr, shade(b.roof, 1.1), rr.inflate(-rr.w * 0.2, -rr.h * 0.2))
            for (fx, fy, fw, fh) in b.units:
                pygame.draw.rect(scr, shade(b.roof, 0.72), (rr.x + fx * rr.w, rr.y + fy * rr.h, fw * rr.w, fh * rr.h))
            if b.helipad:
                c = rr.center
                pygame.draw.circle(scr, (60, 70, 80), c, int(min(rr.w, rr.h) * 0.36))
                pygame.draw.circle(scr, (250, 220, 60), c, int(min(rr.w, rr.h) * 0.36), 3)
                text(scr, "H", c, int(min(rr.w, rr.h) * 0.45), (250, 220, 60), center=True, shadow=False)
        pygame.draw.rect(scr, edge, rr, 2)

    def draw_ufo(self, scr, u, ox, oy):
        x, y = u.x - ox, u.y - oy
        gy = y + 60
        if not (-300 < x < SCREEN_W + 300 and -300 < y < SCREEN_H + 300):
            return
        sh = pygame.Surface((90, 40), pygame.SRCALPHA)
        pygame.draw.ellipse(sh, (0, 0, 0, 70), (0, 0, 90, 40))
        scr.blit(sh, (x - 45, gy - 20))
        if u.charge > 0:
            tx, ty = u.tx - ox, u.ty - oy
            f = u.charge / 1.3
            pygame.draw.circle(scr, (200, 90, 255), (int(tx), int(ty)), int(72 * (0.4 + 0.6 * f)), 3)
            pygame.draw.circle(scr, (255, 255, 255), (int(tx), int(ty)), 72, 1)
            pygame.draw.line(scr, (210, 120, 255), (x, y), (tx, ty), 1)
        pygame.draw.ellipse(scr, (90, 95, 120), (x - 40, y - 10, 80, 26))
        pygame.draw.ellipse(scr, (150, 160, 190), (x - 40, y - 10, 80, 26), 2)
        pygame.draw.ellipse(scr, (120, 255, 230), (x - 18, y - 24, 36, 26))
        for k in range(6):
            a = u.phase * 3 + k * 1.047
            col = (255, 90, 200) if k % 2 else (90, 255, 220)
            pygame.draw.circle(scr, col, (int(x + math.cos(a) * 32), int(y + 3 + math.sin(a) * 7)), 3)
        scr.blit(glow((170, 90, 255), 50), (x - 50, y - 50))

    # ------------------------------------------------------------------ HUD
    def bar(self, scr, x, y, w, h, frac, col, label=None):
        pygame.draw.rect(scr, (0, 0, 0), (x - 2, y - 2, w + 4, h + 4), border_radius=4)
        pygame.draw.rect(scr, (45, 45, 55), (x, y, w, h), border_radius=3)
        if frac > 0:
            pygame.draw.rect(scr, col, (x, y, max(2, int(w * clamp(frac, 0, 1))), h), border_radius=3)
        if label:
            text(scr, label, (x + 6, y + 1), h + 2, (255, 255, 255))

    def draw_hud(self, scr):
        pl = self.pl
        text(scr, "{:,}".format(int(self.score)), (SCREEN_W // 2, 34), 64, (255, 240, 150), center=True)
        text(scr, "BEST {:,}".format(max(self.save["best_score"], int(self.score))), (SCREEN_W // 2, 70), 22,
             (190, 200, 220), center=True)
        hp = pl.health / pl.maxhealth
        self.bar(scr, 18, 18, 250, 18, hp, (80, 220, 110) if hp > .35 else (240, 70, 60),
                 "%s  %d/%d" % (pl.char["name"].upper(), max(0, pl.health), pl.maxhealth))
        if pl.car is not None:
            c = pl.car
            fr = c.hp / c.maxhp
            self.bar(scr, 18, 46, 250, 18, fr, (90, 170, 255) if fr > .35 else (240, 120, 50), "DURABILITY %d%%" % (fr * 100))
            text(scr, c.spec.name, (18, 74), 28, (235, 235, 245))
            text(scr, "%d KM/H" % (c.speed * 0.25), (18, 98), 34, (130, 230, 255))
            if c.drifting:
                text(scr, "DRIFT!", (18, 128), 30, (255, 200, 80))
        else:
            text(scr, "ON FOOT" + ("  (swimming)" if pl.swimming else ""), (18, 46), 26, (235, 235, 245))
        # wanted
        x = SCREEN_W - 18
        tc = TIER_COLORS[self.tier]
        for i in range(4):
            on = self.wanted and i <= self.tier
            col = TIER_COLORS[i] if on else (70, 72, 85)
            cx = x - 22 - (3 - i) * 34
            pts = []
            for k in range(10):
                a = -math.pi / 2 + k * math.pi / 5
                r = 14 if k % 2 == 0 else 6
                pts.append((cx + math.cos(a) * r, 36 + math.sin(a) * r))
            pygame.draw.polygon(scr, col, pts)
            pygame.draw.polygon(scr, (0, 0, 0), pts, 1)
        if self.wanted:
            if int(self.time * 3) % 2 == 0 or self.tier == 3:
                text(scr, TIER_NAMES[self.tier], (x, 62), 26, tc, right=True)
            self.bar(scr, x - 200, 90, 200, 10, self.heat / 100.0, tc)
            if self.tier < 3 and self.escape_t > 0.5:
                text(scr, "ESCAPING... %.0f" % (7 - self.escape_t), (x, 108), 24, (120, 255, 150), right=True)
            if self.tier == 3:
                left = max(0, ALIEN_SURVIVE_TIME - self.alien_time)
                text(scr, "SURVIVE %d:%02d" % (left // 60, left % 60), (x, 108), 30, (230, 170, 255), right=True)
        else:
            text(scr, "NO WANTED LEVEL", (x, 62), 22, (150, 160, 175), right=True)
        # gift progress
        prog = (self.score % 1000) / 1000.0
        self.bar(scr, 18, SCREEN_H - 30, 220, 12, prog, (255, 200, 60))
        text(scr, "MYSTERY GIFT  %d/1000" % (self.score % 1000), (18, SCREEN_H - 52), 20, (255, 220, 120))
        # minimap
        mx, my, ms = SCREEN_W - 238, SCREEN_H - 238, 220
        pygame.draw.rect(scr, (0, 0, 0), (mx - 4, my - 4, ms + 8, ms + 8), border_radius=6)
        scr.blit(self.mm, (mx, my))
        w = self.world
        for c in self.cars:
            if c.kind == "police" and not c.dead:
                col = (255, 60, 60) if int(self.time * 6) % 2 else (70, 120, 255)
                pygame.draw.circle(scr, col, (int(mx + c.x / w.px_w * ms), int(my + c.y / w.px_h * ms)), 3)
        for u in self.ufos:
            pygame.draw.circle(scr, (210, 110, 255), (int(mx + u.x / w.px_w * ms), int(my + u.y / w.px_h * ms)), 4)
        px, py, _, _, face = self.target_state()
        pygame.draw.circle(scr, (255, 255, 255), (int(mx + px / w.px_w * ms), int(my + py / w.px_h * ms)), 5)
        pygame.draw.circle(scr, (40, 220, 90), (int(mx + px / w.px_w * ms), int(my + py / w.px_h * ms)), 3)
        vw, vh = SCREEN_W / w.px_w * ms, SCREEN_H / w.px_h * ms
        pygame.draw.rect(scr, (255, 255, 255), (mx + self.cam_x / w.px_w * ms - vw / 2,
                                                my + self.cam_y / w.px_h * ms - vh / 2, vw, vh), 1)
        # contextual prompt
        if pl.car is None:
            near = min((math.hypot(c.x - pl.x, c.y - pl.y) for c in self.cars if not c.dead), default=999)
            if near < 90:
                text(scr, "[E] Enter vehicle", (SCREEN_W // 2, SCREEN_H - 110), 30, (255, 255, 255), center=True)
        elif pl.car.speed < 120 and self.time < 20:
            text(scr, "[E] Exit vehicle", (SCREEN_W // 2, SCREEN_H - 110), 24, (200, 210, 225), center=True)
        # toasts
        y = 170
        for t in self.toasts:
            text(scr, t[0], (18, y), 28, t[1])
            y += 30
        if self.banner:
            a = self.banner
            text(scr, "WANTED LEVEL " + str(self.tier + 1) if self.tier < 3 else "FINAL LEVEL",
                 (SCREEN_W // 2, 130), 34, (255, 255, 255), center=True)
            text(scr, a[0], (SCREEN_W // 2, 175), 64, a[1], center=True)
        if self.gift_anim:
            self.draw_gift(scr, self.gift_anim)

    def draw_gift(self, scr, g):
        t = g["t"]
        col = RARITY_COL[g["rarity"]]
        cx, cy = SCREEN_W // 2, SCREEN_H // 2 - 40
        a = clamp(t / 0.4, 0, 1) * clamp((4.2 - t) / 0.5, 0, 1)
        panel = pygame.Surface((520, 250), pygame.SRCALPHA)
        pygame.draw.rect(panel, (10, 12, 24, int(215 * a)), (0, 0, 520, 250), border_radius=18)
        pygame.draw.rect(panel, (*col, int(255 * a)), (0, 0, 520, 250), 3, border_radius=18)
        scr.blit(panel, (cx - 260, cy - 125))
        if t < 1.2:
            s = 30 + 12 * math.sin(t * 30)
            pygame.draw.rect(scr, (255, 200, 60), (cx - s, cy - s - 10, s * 2, s * 2), border_radius=6)
            pygame.draw.line(scr, (200, 40, 40), (cx, cy - s - 10), (cx, cy + s - 10), 6)
            text(scr, "MYSTERY GIFT!", (cx, cy - 100), 42, (255, 230, 120), center=True)
        else:
            scr.blit(glow(col, 90), (cx - 90, cy - 150))
            text(scr, g["rarity"].upper(), (cx, cy - 98), 30, col, center=True)
            text(scr, g["name"], (cx, cy - 30), 56, (255, 255, 255), center=True)
            text(scr, g["desc"], (cx, cy + 40), 26, (210, 220, 235), center=True)

    # ------------------------------------------------------------------ screens
    def draw_overlay(self, scr, title, sub, lines=()):
        ov = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        ov.fill((5, 8, 20, 170))
        scr.blit(ov, (0, 0))
        text(scr, title, (SCREEN_W // 2, 230), 90, (130, 230, 255), center=True)
        for i, l in enumerate(lines):
            text(scr, l, (SCREEN_W // 2, 320 + i * 36), 30, (220, 230, 245), center=True)
        text(scr, sub, (SCREEN_W // 2, 320 + len(lines) * 36 + 50), 34, (255, 220, 120), center=True)

    def draw_gameover(self, scr):
        s = self.save
        new_best = int(self.score) >= s["best_score"] and int(self.score) > 0
        lines = ["Score: {:,}{}".format(int(self.score), "   NEW BEST!" if new_best else ""),
                 "Time survived: %d:%02d     Highest wanted level: %d" % (self.time // 60, self.time % 60, self.max_tier + 1),
                 "Units wrecked: %d     Escapes: %d     Gifts opened: %d" % (self.cops_wrecked, self.escapes, self.gifts_opened),
                 "Distance driven: %.1f km" % (self.dist_total / 4000.0)]
        self.draw_overlay(scr, self.over_reason or "WASTED", "ENTER - back to garage", lines)

    def draw_garage(self, scr):
        t = self.t_anim
        for y in range(0, SCREEN_H, 4):
            f = y / SCREEN_H
            pygame.draw.rect(scr, mix((14, 10, 40), (40, 10, 70), f), (0, y, SCREEN_W, 4))
        for i in range(-10, 30):
            x = (i * 80 + (t * 20) % 80)
            pygame.draw.line(scr, (60, 30, 110), (x, 460), (SCREEN_W // 2 + (x - SCREEN_W // 2) * 4, SCREEN_H), 1)
        for j in range(8):
            y = 460 + (j ** 2) * 5 + (t * 12) % 6
            pygame.draw.line(scr, (60, 30, 110), (0, y), (SCREEN_W, y), 1)
        text(scr, "NEON COAST", (40, 22), 80, (255, 90, 200))
        text(scr, "WANTED", (46, 86), 52, (90, 230, 255))
        s = self.save
        text(scr, "BEST {:,}   TOTAL {:,}   RUNS {}   WINS {}".format(s["best_score"], s["total_score"], s["games"],
                                                                    s["victories"]), (SCREEN_W - 30, 30), 26,
             (200, 210, 230), right=True)
        self.rects = {}
        tabs = ["VEHICLES", "CHARACTERS", "UPGRADES", "REWARDS"]
        for i, name in enumerate(tabs):
            r = pygame.Rect(40 + i * 190, 150, 180, 40)
            self.rects["tab%d" % i] = r
            pygame.draw.rect(scr, (255, 90, 200) if i == self.tab else (40, 36, 80), r, border_radius=8)
            text(scr, name, r.center, 28, (255, 255, 255), center=True)
        items = self.garage_items()
        self.sel = clamp(self.sel, 0, len(items) - 1)
        lx, ly = 40, 205
        for i, it in enumerate(items[:11]):
            r = pygame.Rect(lx, ly + i * 42, 340, 38)
            self.rects["item%d" % i] = r
            hot = i == self.sel
            pygame.draw.rect(scr, (60, 50, 120) if hot else (28, 26, 60), r, border_radius=6)
            if hot:
                pygame.draw.rect(scr, (90, 230, 255), r, 2, border_radius=6)
            if self.tab == 0:
                own = it.id in s["vehicles"]
                chosen = s["sel_vehicle"] == it.id
                text(scr, it.name if own else "??? " + it.rarity.upper(), (r.x + 12, r.y + 8), 26,
                     RARITY_COL[it.rarity] if own else (110, 110, 130))
                if chosen:
                    text(scr, "SELECTED", (r.right - 10, r.y + 10), 20, (120, 255, 150), right=True)
            elif self.tab == 1:
                own = it["id"] in s["characters"]
                text(scr, it["name"] if own else "??? " + it["rarity"].upper(), (r.x + 12, r.y + 8), 26,
                     RARITY_COL[it["rarity"]] if own else (110, 110, 130))
                if s["sel_char"] == it["id"]:
                    text(scr, "SELECTED", (r.right - 10, r.y + 10), 20, (120, 255, 150), right=True)
            elif self.tab == 2:
                key, (nm, mx_, d) = it
                text(scr, "%s   Lv %d/%d" % (nm, s["upgrades"][key], mx_), (r.x + 12, r.y + 8), 26)
            else:
                text(scr, str(it)[:34], (r.x + 12, r.y + 9), 22, (220, 220, 240))
        pr = pygame.Rect(410, 205, SCREEN_W - 450, 400)
        pygame.draw.rect(scr, (22, 20, 52), pr, border_radius=14)
        pygame.draw.rect(scr, (90, 230, 255), pr, 2, border_radius=14)
        it = items[self.sel]
        if self.tab == 0:
            own = it.id in s["vehicles"]
            spr = car_surface(it, it.color, 0)[0]
            ang = t * 0.6
            base = _sprites.get((it.id, it.color)) or build_sprite(it, it.color)
            _sprites[(it.id, it.color)] = base
            big = pygame.transform.rotozoom(base, -math.degrees(ang), 3.0)
            if not own:
                big.fill((20, 20, 30, 255), special_flags=pygame.BLEND_RGBA_MULT)
            scr.blit(big, big.get_rect(center=(pr.x + 560, pr.y + 120)))
            text(scr, it.name if own else "LOCKED", (pr.x + 30, pr.y + 20), 46, RARITY_COL[it.rarity])
            text(scr, it.rarity.upper() + (" - find it in a Mystery Gift" if not own and it.rarity != "starter" else ""),
                 (pr.x + 30, pr.y + 62), 22, (170, 180, 200))
            stats = [("SPEED", it.speed), ("ACCELERATION", it.acc), ("DURABILITY", it.dur),
                     ("HANDLING", it.hand), ("BRAKING", it.brk)]
            for i, (nm, v) in enumerate(stats):
                y = pr.y + 255 + i * 28
                text(scr, nm, (pr.x + 30, y), 22, (200, 210, 230))
                self.bar(scr, pr.x + 220, y + 2, 260, 16, v / 10.0, (255, 90, 200) if i % 2 else (90, 230, 255))
            if own:
                text(scr, it.desc, (pr.x + 30, pr.y + 215), 24, (230, 230, 245))
        elif self.tab == 1:
            own = it["id"] in s["characters"]
            ups = s["upgrades"]
            text(scr, it["name"] if own else "LOCKED", (pr.x + 30, pr.y + 20), 52, RARITY_COL[it["rarity"]])
            draw_person(scr, pr.x + 560, pr.y + 140, t * 0.8, t * 6, it["shirt"], (50, 50, 70), it["skin"],
                        (40, 30, 25), 7.0)
            if own:
                rows = [("HEALTH", it["health"] + 10 * ups["health"], it["health"] + 100),
                        ("RUN SPEED", it["run"] * (1 + .04 * ups["run"]), 260),
                        ("SWIM SPEED", it["swim"] * (1 + .06 * ups["swim"]), 220),
                        ("DRIVING", it["drive"] * (1 + .025 * ups["drive"]) * 100, 160)]
                for i, (nm, v, mxv) in enumerate(rows):
                    y = pr.y + 110 + i * 34
                    text(scr, nm, (pr.x + 30, y), 24, (200, 210, 230))
                    self.bar(scr, pr.x + 220, y + 2, 240, 16, v / mxv, (90, 230, 255))
                    text(scr, "%d" % v, (pr.x + 470, y), 22)
                text(scr, it["special"], (pr.x + 30, pr.y + 270), 26, (255, 220, 120))
            else:
                text(scr, "Unlock this character from a Mystery Gift", (pr.x + 30, pr.y + 110), 28, (170, 180, 200))
        elif self.tab == 2:
            key, (nm, mx_, d) = it
            text(scr, nm, (pr.x + 30, pr.y + 20), 52, (255, 220, 120))
            text(scr, d, (pr.x + 30, pr.y + 90), 28, (220, 230, 245))
            self.bar(scr, pr.x + 30, pr.y + 140, 400, 24, s["upgrades"][key] / mx_, (255, 200, 60))
            text(scr, "Level %d / %d" % (s["upgrades"][key], mx_), (pr.x + 30, pr.y + 175), 28)
            text(scr, "Upgrades come from Mystery Gifts (every 1,000 points).", (pr.x + 30, pr.y + 250), 24, (170, 180, 200))
            text(scr, "They apply to every character you play.", (pr.x + 30, pr.y + 282), 24, (170, 180, 200))
        else:
            text(scr, "REWARD LOG", (pr.x + 30, pr.y + 20), 46, (255, 220, 120))
            for i, line in enumerate(self.garage_items()[:9]):
                text(scr, str(line), (pr.x + 30, pr.y + 85 + i * 32), 26, (225, 230, 245))
        # start button
        sb = pygame.Rect(SCREEN_W - 380, SCREEN_H - 90, 340, 60)
        self.rects["start"] = sb
        pygame.draw.rect(scr, (255, 90, 200) if int(t * 2) % 2 else (230, 70, 180), sb, border_radius=12)
        text(scr, "START  (SPACE)", sb.center, 40, (255, 255, 255), center=True)
        text(scr, "ARROWS/TAB browse   ENTER select   SPACE start   ESC quit", (40, SCREEN_H - 40), 22, (170, 180, 205))
        text(scr, "Vehicle: %s   Character: %s" % (VEH_BY_ID[s["sel_vehicle"]].name, CHARACTERS[s["sel_char"]]["name"]),
             (40, SCREEN_H - 68), 24, (130, 230, 255))



# ----------------------------------------------------------------------------
# Built-in automated self test:  python neon_coast.py --selftest
# ----------------------------------------------------------------------------
def selftest():
    import tempfile
    global write_save
    ok = True
    results = []

    def check(name, cond, info=""):
        nonlocal ok
        ok = ok and bool(cond)
        results.append("[%s] %s %s" % ("PASS" if cond else "FAIL", name, info))

    # 1. save system round trip + corruption handling
    tmp = os.path.join(tempfile.mkdtemp(), "s.json")
    d = default_save()
    d["best_score"] = 1234
    d["vehicles"].append("super")
    write_save(d, tmp)
    l = load_save(tmp)
    check("save round trip", l["best_score"] == 1234 and "super" in l["vehicles"])
    with open(tmp, "w") as f:
        f.write("{not json")
    check("corrupt save falls back to defaults", load_save(tmp)["vehicles"] == list(STARTERS))

    # 2. boundaries: random driving never leaves the map or enters a solid tile
    world = World(7)
    rng = random.Random(11)
    bad, worst = 0, 0.0
    for trial in range(30):
        spec = rng.choice(VEHICLES)
        while True:
            x, y = rng.randint(3, world.W - 3), rng.randint(3, world.H - 3)
            if world.tiles[y * world.W + x] == ROAD:
                break
        car = Car(spec, (x + .5) * TILE, (y + .5) * TILE, rng.uniform(-3, 3), "player")
        for k in range(60 * 30):
            if k % 30 == 0:
                st, hb, th = rng.choice((-1, 0, 0, 1)), rng.random() < .15, rng.choice((1, 1, 1, -1))
            car.thr, car.steer, car.hand = th, st, 1.0 if hb else 0.0
            for _ in range(2):
                car.step(1 / 120, world)
                worst = max(worst, collide_world(car, world))
            for (cx, cy, r) in car.hull():
                if world.solid_at(cx, cy):
                    bad += 1
            if not (BORDER * TILE <= car.x <= (world.W - BORDER) * TILE and BORDER * TILE <= car.y <= (world.H - BORDER) * TILE):
                bad += 1
    check("no driving through buildings / water / map edge", bad == 0, "(violations=%d, hardest hit %.0f px/s)" % (bad, worst))

    # 3. full-speed straight into the border wall and into a building
    for spec in (VEHICLES[6], VEHICLES[7]):
        car = Car(spec, 60 * TILE, 30 * TILE, math.pi, "player")
        car.vx = -spec.maxspeed
        for _ in range(60 * 6):
            car.thr = 1
            car.step(1 / 60, world)
            collide_world(car, world)
        check("%s stopped by west wall" % spec.name, car.x >= BORDER * TILE)

    # 4. car-vs-car: momentum conserved, spin from off-centre hit
    a, b = Car(VEHICLES[1], 1000, 1000, 0), Car(VEHICLES[2], 1200, 1000, math.pi)
    a.vx, b.vx = 300, -300
    p0 = a.vx * a.spec.mass + b.vx * b.spec.mass
    for _ in range(60):
        collide_cars(a, b)
        a.x += a.vx / 60
        b.x += b.vx / 60
    p1 = a.vx * a.spec.mass + b.vx * b.spec.mass
    check("head-on crash conserves momentum", abs(p0 - p1) < 1.0, "(%.1f -> %.1f)" % (p0, p1))
    a, b = Car(VEHICLES[0], 1000, 1000, 0), Car(VEHICLES[0], 1100, 1018, math.pi / 2)
    a.vx = 300
    for _ in range(30):
        collide_cars(a, b)
        a.x += a.vx / 60
        b.x += b.vx / 60
        b.y += b.vy / 60
    check("off-centre hit makes the car spin and slide", abs(b.spin) > 0.5 and abs(b.vx) > 20)

    # 5. full game simulation incl. every wanted tier, with a bot driver
    pygame.init()
    Game_ = Game(headless=True)
    write_save = lambda *a, **k: True           # don't touch the real save during tests
    Game_.new_run()
    g = Game_
    rng = random.Random(5)
    inp = dict(up=1, down=0, left=0, right=0, hand=0, sprint=0)
    seen_tiers, kinds, viol, errors = set(), set(), 0, 0
    t0 = time.time()
    frames = 0
    for step in range(60 * 240):
        if step % 45 == 0:
            inp.update(left=rng.random() < .25, right=rng.random() < .25, hand=rng.random() < .1,
                       up=1, down=rng.random() < .08, sprint=1)
        if step == 60 * 20:
            g.score += 3000
        if step == 60 * 60:
            g.score += 4000
        if step == 60 * 100:
            g.score += 6000
        if g.over:
            g.new_run()               # keep stress-testing after the bot dies
            g.score = 12000 if step > 60 * 100 else g.score
        if step % 120 == 60 and g.pl.car is None:
            g.try_enter()
        g.update(1 / 60, inp)
        frames += 1
        seen_tiers.add(g.tier)
        kinds.update(c.kind for c in g.cars)
        for c in g.cars:
            if g.world.solid_at(c.x, c.y):
                viol += 1
        if step % 6 == 0:
            g.state = "play"
            g.draw()
    dt = time.time() - t0
    check("simulation incl. rendering ran 4 minutes without errors", True, "(%.1f fps incl. drawing)" % (frames / dt))
    check("all four wanted tiers reached", seen_tiers == {0, 1, 2, 3}, str(sorted(seen_tiers)))
    check("police spawned", "police" in kinds and "traffic" in kinds and "wreck" in kinds, str(sorted(kinds)))
    check("no AI vehicle ever inside a solid tile", viol == 0, "(%d)" % viol)

    # 6. mystery gifts at every 1000 points
    g.new_run()
    before = g.gifts_opened
    g.add_score(3050)
    check("mystery gift per 1,000 points", g.gifts_opened - before == 3, "(opened %d)" % (g.gifts_opened - before))

    # 7. on foot: walk score, swimming, exit/enter
    g.new_run()
    g.pl.car.vx = g.pl.car.vy = 0
    check("exit vehicle", g.try_exit() and g.pl.car is None)
    s0 = g.score
    for _ in range(60 * 3):
        g.update(1 / 60, dict(up=0, down=1, left=0, right=0, hand=0, sprint=0))
    check("walking earns +1 per 0.5 s", g.score - s0 >= 4, "(+%d in 3 s)" % (g.score - s0))
    g.pl.x, g.pl.y = (g.world.W - 6) * TILE, 30 * TILE
    g.pl.car = None
    for _ in range(30):
        g.update(1 / 60, dict(up=0, down=0, left=0, right=1, hand=0, sprint=0))
    check("player can swim but not leave the map", BORDER * TILE < g.pl.x < (g.world.W - BORDER) * TILE)

    print("\n".join(results))
    print("\nALL TESTS PASSED" if ok else "\nSOME TESTS FAILED")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        sys.exit(selftest())
    Game().run()


if __name__ == "__main__":
    main()
