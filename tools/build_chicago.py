#!/usr/bin/env python3
"""Bake OpenStreetMap data for Sky Quest: Chicago into local game assets.

Input : raw.pkl made by tools/extract_osm.py from an OSM .pbf extract (e.g. BBBike "Chicago").
Output: map/chicago.bin (gzip: header JSON + land mask + buildings), map/ground.webp, map/detail.webp

World frame (matches the game): x = metres WEST of LON0, z = metres NORTH of LAT0, y = up.
"""
import pickle, math, json, struct, gzip, sys, os, re, zlib
import numpy as np
from PIL import Image, ImageDraw

RAW, OUT = sys.argv[1], sys.argv[2]   # argv[3] = lake.pkl
os.makedirs(OUT, exist_ok=True)
LON0, LAT0 = -87.75, 41.89
MX = 111320.0 * math.cos(math.radians(LAT0)); MZ = 111050.0
N, S = 1025, 40.0; HALF = (N - 1) * S / 2           # 20480 m
def P(lon, lat): return ((LON0 - lon) * MX, (lat - LAT0) * MZ)
def PL(pts): return [P(a, b) for a, b in pts]

print('loading'); areas, lines = pickle.load(open(RAW, 'rb'))
M = 600
def inb(pts): return any(-HALF - M < x < HALF + M and -HALF - M < z < HALF + M for x, z in pts[::max(1, len(pts) // 8)] + [pts[-1]])

def area_c(p):
    a = cx = cz = 0.0; n = len(p)
    for i in range(n):
        x0, z0 = p[i]; x1, z1 = p[(i + 1) % n]; c = x0 * z1 - x1 * z0
        a += c; cx += (x0 + x1) * c; cz += (z0 + z1) * c
    if abs(a) < 1e-9: return 0.0, p[0][0], p[0][1]
    return a / 2, cx / (3 * a), cz / (3 * a)

# ---------------------------------------------------------------- airports (align the game's two-runway layout with real runways)
def rwy(refs, box):
    pts = []
    for _, t, p in lines:
        if t.get('aeroway') == 'runway' and t.get('ref') in refs and all(box[0] < a < box[2] and box[1] < b < box[3] for a, b in p): pts += PL(p)
    a = np.array(pts); m = a.mean(0); u = np.linalg.svd(a - m)[2][0]; s = (a - m) @ u
    return m + u * s.min(), m + u * s.max()
def airport(name, main, second, approach_dir, box):
    A0, A1 = rwy(main, box); B0, B1 = rwy(second, box)
    C = (A0 + A1) / 2; L = float(np.linalg.norm(A1 - A0)); u = (A1 - A0) / L
    ap = np.array(approach_dir, float); d = u if u @ ap > 0 else -u
    perp = np.array([-d[1], d[0]]); sep = float(((B0 + B1) / 2 - C) @ perp)
    p = -perp if sep > 0 else perp                       # second runway sits at local -z
    return dict(name=name, c=[float(C[0]), float(C[1])], d=[float(d[0]), float(d[1])], p=[float(p[0]), float(p[1])],
                sx=L / 3000, sz=abs(sep) / 350, ay=3.0, len=L, sep=abs(sep))
EAST, NE = (-1, 0), (-0.7071, 0.7071)
APTS = [airport("O'HARE", {'10L/28R'}, {'10C/28C'}, EAST, (-87.96, 41.94, -87.86, 42.02)),
        airport('MIDWAY', {'04R/22L', '4R', '22L'}, {'04L/22R', '4L', '22R'}, NE, (-87.78, 41.77, -87.73, 41.80))]
for a in APTS: print(a['name'], 'len %.0f sep %.0f sx %.3f sz %.3f' % (a['len'], a['sep'], a['sx'], a['sz']))
def to_local(A, x, z):
    dx, dz = x - A['c'][0], z - A['c'][1]
    return 2500 + (dx * A['d'][0] + dz * A['d'][1]) / A['sx'], (dx * A['p'][0] + dz * A['p'][1]) / A['sz']
def in_airport_zone(x, z, m=0):
    for A in APTS:
        lx, lz = to_local(A, x, z)
        if 600 - m < lx < 4950 + m and -430 - m < lz < 560 + m: return True
    return False

# ---------------------------------------------------------------- land / lake mask from the coastline (parity ray-cast toward the east = -x)
segs = []
for _, p in pickle.load(open(sys.argv[3], 'rb')):          # Lake Michigan member ways (tools/extract_lake.py)
    q = PL(p); segs += [(q[i], q[i + 1]) for i in range(len(q) - 1)]
seg = np.array(segs)                                     # (k,2,2)
X0, Z0, X1, Z1 = seg[:, 0, 0], seg[:, 0, 1], seg[:, 1, 0], seg[:, 1, 1]
def land_rows(zs, xs):
    out = np.zeros((len(zs), len(xs)), bool)
    for j, z in enumerate(zs):
        m = (Z0 <= z) != (Z1 <= z)
        if not m.any(): continue
        t = (z - Z0[m]) / (Z1[m] - Z0[m]); cx = np.sort(X0[m] + t * (X1[m] - X0[m]))
        out[j] = (np.searchsorted(cx, xs) % 2) == 1
    return out
g = np.arange(N) * S - HALF
LAND = land_rows(g, g)                                   # [j(z), i(x)]
print('land fraction %.2f' % LAND.mean())
def shore_x(row):
    idx = np.nonzero(row)[0]; return float(g[idx[0]]) if len(idx) else HALF
SHORE_N, SHORE_S = shore_x(LAND[-1]), shore_x(LAND[0])

# ---------------------------------------------------------------- classify features
def num(s):
    if s is None: return None
    s = s.replace(',', '.').split(';')[0].strip().lower()
    m = re.match(r'^([0-9.]+)\s*(m|meters?|ft|feet|\'|)?', s)
    if not m: return None
    try: v = float(m.group(1))
    except ValueError: return None
    return v * 0.3048 if m.group(2) in ('ft', 'feet', "'") else v
DEF_H = dict(house=8, detached=8, semidetached_house=8, terrace=10, garage=3.2, garages=3.2, shed=2.6, carport=3, roof=4.5,
             apartments=13, residential=10, retail=6, commercial=10, industrial=9, warehouse=10, church=15, cathedral=25,
             school=11, university=14, office=16, hotel=25, hospital=20, parking=12, train_station=10, service=4, static_caravan=3.5)
def bheight(t, area):
    h = num(t.get('height')); mh = num(t.get('min_height')) or 0.0
    lv = num(t.get('building:levels')); ml = num(t.get('building:min_level'))
    typ = t.get('building') or t.get('building:part') or 'yes'
    if h is None and lv is not None: h = lv * 3.4 + (2.0 if typ in ('house', 'detached', 'semidetached_house') else 1.0) + (num(t.get('roof:levels')) or 0) * 2
    if h is None:
        h = DEF_H.get(typ) or (3.5 if area < 60 else 8 if area < 300 else 9)
    if not mh and ml: mh = ml * 3.4
    h = max(2.0, min(h, 560.0)); mh = max(0.0, min(mh, h - 1))
    return h, mh, typ

def hsh(i): i = (i * 2654435761) & 0xffffffff; i ^= i >> 15; i = (i * 2246822519) & 0xffffffff; i ^= i >> 13; return i
PAL = [  # wall colours (linear-ish 0..1); index groups below
    (.22, .27, .33), (.42, .46, .50), (.24, .21, .18), (.14, .14, .16), (.74, .73, .69), (.30, .36, .42),   # 0-5 towers
    (.70, .66, .58), (.55, .34, .26), (.66, .58, .46), (.60, .60, .59), (.40, .28, .22), (.62, .55, .50),   # 6-11 mid-rise
    (.53, .33, .25), (.60, .46, .34), (.80, .79, .75), (.55, .60, .64), (.72, .64, .47), (.47, .30, .25),   # 12-17 houses
    (.56, .52, .47), (.48, .47, .46), (.66, .66, .63), (.70, .64, .55), (.52, .55, .57), (.60, .40, .30)]   # 18-23 garages / industrial
def color_idx(h, typ, oid):
    r = hsh(oid)
    if h >= 55: return r % 6
    if typ in ('garage', 'garages', 'shed', 'carport', 'roof', 'service'): return 18 + r % 2
    if typ in ('industrial', 'warehouse', 'retail', 'commercial', 'parking'): return 19 + r % 4
    if h >= 14: return 6 + r % 6
    return 12 + r % 6
NAMED = {'white': (.82, .82, .80), 'black': (.12, .12, .13), 'grey': (.5, .5, .5), 'gray': (.5, .5, .5), 'brown': (.42, .30, .22),
         'red': (.55, .25, .2), 'beige': (.75, .7, .6), 'yellow': (.75, .68, .4), 'tan': (.68, .6, .48), 'silver': (.66, .68, .7), 'blue': (.25, .32, .45)}
def parse_col(s):
    if not s: return None
    s = s.strip().lower()
    if re.match(r'^#[0-9a-f]{6}$', s): return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))
    if re.match(r'^#[0-9a-f]{3}$', s): return tuple(int(s[i] * 2, 16) / 255 for i in (1, 2, 3))
    return NAMED.get(s)

LANDCOL = {  # (priority, rgb 0-255)
    'residential': (1, (150, 146, 136)), 'commercial': (1, (148, 145, 142)), 'retail': (1, (150, 146, 142)), 'industrial': (1, (140, 136, 128)),
    'railway': (1, (128, 120, 108)), 'construction': (1, (150, 140, 120)), 'brownfield': (1, (140, 132, 112)), 'military': (1, (140, 140, 128)),
    'education': (1, (150, 144, 132)), 'institutional': (1, (150, 144, 132)), 'religious': (1, (150, 144, 132)),
    'grass': (2, (98, 128, 66)), 'park': (2, (84, 122, 58)), 'recreation_ground': (2, (92, 128, 62)), 'village_green': (2, (92, 128, 62)),
    'meadow': (2, (110, 132, 70)), 'cemetery': (2, (88, 118, 64)), 'golf_course': (2, (96, 136, 64)), 'garden': (2, (90, 124, 60)),
    'nature_reserve': (2, (72, 104, 52)), 'farmland': (2, (128, 132, 84)), 'scrub': (2, (88, 106, 60)), 'heath': (2, (110, 120, 76)),
    'pitch': (3, (86, 132, 66)), 'playground': (3, (150, 128, 100)), 'sports_centre': (3, (120, 132, 100)), 'stadium': (3, (110, 120, 100)),
    'wood': (3, (56, 86, 44)), 'forest': (3, (56, 86, 44)), 'wetland': (3, (84, 104, 74)),
    'beach': (4, (196, 182, 140)), 'sand': (4, (196, 182, 140)), 'bare_rock': (4, (150, 145, 135)),
    'apron': (5, (150, 150, 146)), 'runway': (6, (62, 62, 64)), 'taxiway': (6, (78, 78, 80)), 'helipad': (6, (100, 100, 100)),
    'parking': (5, (112, 112, 112)), 'water': (7, (44, 74, 92)), 'basin': (7, (44, 74, 92)), 'reservoir': (7, (44, 74, 92)), 'riverbank': (7, (44, 74, 92)),
}
def land_class(t):
    for k in ('aeroway', 'natural', 'leisure', 'landuse', 'amenity', 'waterway'):
        v = t.get(k)
        if v is None: continue
        if k == 'amenity' and v != 'parking': continue
        if k == 'natural' and v == 'water': return 'water'
        if v in LANDCOL: return v
    if 'water' in t: return 'water'
    return None

buildings, parts, cover = [], [], []
for oid, fw, t, rings in areas:
    if not rings: continue
    outers = [r for k, r in rings if k == 'o' and len(r) >= 4]
    if not outers: continue
    isb = ('building' in t and t['building'] != 'no') or 'building:part' in t
    if isb:
        o = max(outers, key=len); q = PL(o)
        if not inb(q): continue
        if q[0] == q[-1]: q = q[:-1]
        a, cx, cz = area_c(q)
        if abs(a) < 10: continue
        if a < 0: q = q[::-1]; a = -a
        rec = dict(id=oid, t=t, q=q, a=a, c=(cx, cz))
        (parts if 'building:part' in t and 'building' not in t else buildings).append(rec)
    else:
        lc = land_class(t)
        if lc is None: continue
        for o in outers:
            q = PL(o)
            if not inb(q): continue
            a, _, _ = area_c(q); cover.append((LANDCOL[lc][0], -abs(a), LANDCOL[lc][1], q))
print('buildings', len(buildings), 'parts', len(parts), 'cover', len(cover))

# S3DB: an outline that contains parts is drawn from its parts only
def pip(x, z, q):
    c = False; n = len(q); j = n - 1
    for i in range(n):
        xi, zi = q[i]; xj, zj = q[j]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / (zj - zi) + xi: c = not c
        j = i
    return c
bidx = {}
for k, b in enumerate(buildings):
    bidx.setdefault((int(b['c'][0] // 200), int(b['c'][1] // 200)), []).append(k)
has_parts = set()
for p in parts:
    cx, cz = p['c']
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            for k in bidx.get((int(cx // 200) + dx, int(cz // 200) + dz), []):
                b = buildings[k]
                if b['a'] > p['a'] * .5 and pip(cx, cz, b['q']): has_parts.add(k)
print('outlines replaced by parts', len(has_parts))

# ---------------------------------------------------------------- polygon helpers
def rdp(pts, eps):
    if len(pts) < 3: return pts
    a, b = np.array(pts[0]), np.array(pts[-1]); ab = b - a; L = np.hypot(*ab)
    dmax, k = 0, 0
    for i in range(1, len(pts) - 1):
        pv = np.array(pts[i]) - a
        d = abs(ab[0] * pv[1] - ab[1] * pv[0]) / L if L > 1e-9 else np.hypot(*pv)
        if d > dmax: dmax, k = d, i
    if dmax > eps: return rdp(pts[:k + 1], eps)[:-1] + rdp(pts[k:], eps)
    return [pts[0], pts[-1]]
def simplify_ring(q, eps=.45):
    if len(q) <= 4: return q
    k = max(range(len(q)), key=lambda i: (q[i][0] - q[0][0]) ** 2 + (q[i][1] - q[0][1]) ** 2)
    r = rdp(q[:k + 1], eps)[:-1] + rdp(q[k:] + [q[0]], eps)[:-1]
    return r if len(r) >= 3 else q
def hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3: return pts
    def cr(o, a, b): return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]
def min_rect(q):
    h = np.array(hull(q)); best = None
    for i in range(len(h)):
        e = h[(i + 1) % len(h)] - h[i]; L = np.hypot(*e)
        if L < 1e-6: continue
        u = e / L; v = np.array([-u[1], u[0]]); pu, pv = h @ u, h @ v
        ar = (pu.max() - pu.min()) * (pv.max() - pv.min())
        if best is None or ar < best[0]:
            cu, cv = (pu.max() + pu.min()) / 2, (pv.max() + pv.min()) / 2
            best = (ar, cu * u + cv * v, pu.max() - pu.min(), pv.max() - pv.min(), math.atan2(u[1], u[0]))
    return best

# ---------------------------------------------------------------- choose tiers and encode buildings
def zz(v): return (v << 1) ^ (v >> 63)
def varint(buf, v):
    while v >= 0x80: buf.append((v & 0x7f) | 0x80); v >>= 7
    buf.append(v)
CORE = (P(-87.665, 41.855), P(-87.598, 41.915))          # Loop, River North, Streeterville, South Loop: every building as a real outline
cx0, cx1 = sorted([CORE[0][0], CORE[1][0]]); cz0, cz1 = sorted([CORE[0][1], CORE[1][1]])
poly_buf = bytearray(); npoly = 0; TB = 1024; NT = int(2 * HALF // TB)
box_tiles = [[] for _ in range(NT * NT)]; nbox = 0; skipped_apt = 0
def emit_poly(q, h, mh, col):
    global npoly
    q = simplify_ring(q)
    if len(q) < 3: return
    r, gg, b = (int(max(0, min(255, c * 255))) for c in col)
    poly_buf.extend(bytes((r, gg, b))); poly_buf.extend(struct.pack('<HH', int(h * 10), int(mh * 10)))
    varint(poly_buf, len(q)); px = pz = 0
    for x, z in q:
        ix, iz = int(round(x * 5)), int(round(z * 5)); varint(poly_buf, zz(ix - px)); varint(poly_buf, zz(iz - pz)); px, pz = ix, iz
    npoly += 1
allb = [(b, k in has_parts) for k, b in enumerate(buildings)] + [(p, False) for p in parts]
for b, skip in allb:
    if skip: continue
    cx, cz = b['c']
    if not (-HALF < cx < HALF and -HALF < cz < HALF): continue
    if in_airport_zone(cx, cz): skipped_apt += 1; continue
    h, mh, typ = bheight(b['t'], b['a'])
    col = parse_col(b['t'].get('building:colour'))
    ci = color_idx(h, typ, b['id'])
    core = cx0 < cx < cx1 and cz0 < cz < cz1
    is_part = 'building:part' in b['t'] and 'building' not in b['t']
    if typ in ('shed',) and b['a'] < 25 and not core: continue
    full = is_part or mh > 0 or h >= 20 or b['a'] >= 1500 or (core and b['a'] >= 40) or col is not None
    if not full:
        rr = min_rect(b['q'])
        if rr is None: continue
        _, c, w, l, ang = rr
        if w > 63 or l > 63 or rr[0] > b['a'] * 1.6 and b['a'] > 400: full = True
    if full:
        emit_poly(b['q'], h, mh, col or PAL[ci]); continue
    ang %= math.pi
    tx, tz = int((c[0] + HALF) // TB), int((c[1] + HALF) // TB)
    if not (0 <= tx < NT and 0 <= tz < NT): continue
    ox, oz = tx * TB - HALF, tz * TB - HALF
    box_tiles[tz * NT + tx].append(struct.pack('<HHBBBBB', int((c[0] - ox) * 64), int((c[1] - oz) * 64), int(min(255, w * 4)), int(min(255, l * 4)),
                                               int(ang / math.pi * 256) & 255, int(min(255, h * 2)), ci))
    nbox += 1
box_buf = bytearray()
for tl in box_tiles: box_buf.extend(struct.pack('<I', len(tl)))
for tl in box_tiles:
    for r in tl: box_buf.extend(r)
print('polys', npoly, 'boxes', nbox, 'in airports skipped', skipped_apt, 'poly bytes', len(poly_buf), 'box bytes', len(box_buf))

# ---------------------------------------------------------------- ground textures
ROADW = dict(motorway=26, trunk=22, primary=18, secondary=16, tertiary=14, unclassified=11, residential=11, living_street=8,
             motorway_link=9, trunk_link=9, primary_link=9, secondary_link=8, tertiary_link=8, service=5.5, pedestrian=7, busway=8)
ROADC = dict(motorway=(70, 70, 73), trunk=(72, 72, 75))
road_list, rail_list, rwy_list, stream_list = [], [], [], []
for _, t, p in lines:
    q = None
    hw = t.get('highway')
    if hw in ROADW and t.get('tunnel') not in ('yes', 'building_passage') and t.get('area') != 'yes':
        w = ROADW[hw]
        if hw == 'service': w = 4.5 if t.get('service') == 'alley' else 3.5 if t.get('service') in ('parking_aisle', 'driveway') else w
        q = PL(p)
        if inb(q): road_list.append((w, ROADC.get(hw, (80, 80, 82) if w >= 14 else (88, 88, 90) if w >= 8 else (104, 103, 100)), q, 1 if t.get('bridge') else 0))
    elif t.get('railway') in ('rail', 'subway', 'light_rail', 'narrow_gauge') and t.get('tunnel') != 'yes':
        q = PL(p)
        if inb(q): rail_list.append(q)
    elif t.get('aeroway') in ('runway', 'taxiway'):
        q = PL(p); w = num(t.get('width')) or (45 if t['aeroway'] == 'runway' else 23)
        if inb(q): rwy_list.append((w, t['aeroway'], q))
    elif t.get('waterway') in ('river', 'canal', 'stream', 'drain') :
        q = PL(p)
        if inb(q): stream_list.append((10 if t['waterway'] in ('river', 'canal') else 4, q))
road_list.sort(key=lambda r: (r[3], r[0]))
cover.sort(key=lambda c: (c[0], c[1]))
BASE = (146, 142, 132); WATER = (44, 74, 92)

def render(x0, z0, size, px, ss=2):
    R = px * ss; k = R / size
    def T(q): return [((x0 + size - x) * k, (z0 + size - z) * k) for x, z in q]   # image left = west? no: x is WEST, so image column grows eastward -> u = (x0+size-x)
    img = Image.new('RGB', (R, R), WATER); d = ImageDraw.Draw(img)
    # land from coastline parity at pixel resolution (rows = north at top)
    xs = x0 + size - (np.arange(R) + .5) / k; zs = z0 + size - (np.arange(R) + .5) / k
    land = land_rows(zs, xs)
    base = np.zeros((R, R, 3), np.uint8); base[:] = WATER; base[land] = BASE
    rng = np.random.default_rng(7); noise = (rng.random((R // 8 + 1, R // 8 + 1)) * 14 - 7).astype(np.int16)
    nz = np.kron(noise, np.ones((8, 8), np.int16))[:R, :R]
    base = np.clip(base.astype(np.int16) + (nz[..., None] * land[..., None]), 0, 255).astype(np.uint8)
    img = Image.fromarray(base); d = ImageDraw.Draw(img)
    for pr, na, col, q in cover:
        if len(q) >= 3: d.polygon(T(q), fill=col)
    for w, q in stream_list: d.line(T(q), fill=WATER, width=max(1, int(w * k)), joint='curve')
    for w, col, q, br in road_list: d.line(T(q), fill=col, width=max(1, int(round(w * k))), joint='curve')
    for q in rail_list: d.line(T(q), fill=(112, 98, 86), width=max(1, int(round(5 * k))))
    for w, kind, q in sorted(rwy_list, key=lambda r: r[1] == 'runway'): d.line(T(q), fill=(62, 62, 64) if kind == 'runway' else (82, 82, 84), width=max(1, int(round(w * k))))
    for b, skip in allb:
        rr = hsh(b['id']) % 5; c = [(122, 120, 118), (98, 96, 95), (140, 134, 126), (110, 100, 92), (168, 166, 162)][rr]
        q = b['q']
        if abs(q[0][0] - x0 - size / 2) < size / 2 + 300 and abs(q[0][1] - z0 - size / 2) < size / 2 + 300: d.polygon(T(q), fill=c)
    return img.resize((px, px), Image.LANCZOS)
print('render ground'); render(-HALF, -HALF, 2 * HALF, 4096).save(f'{OUT}/ground.webp', quality=82, method=6)
DET = P(-87.668, 41.886); DSZ = 10240.0; DX0, DZ0 = DET[0] - DSZ / 2, DET[1] - DSZ / 2
print('render detail'); render(DX0, DZ0, DSZ, 4096).save(f'{OUT}/detail.webp', quality=82, method=6)

# ---------------------------------------------------------------- write the binary
ACT = P(-87.6298, 41.8800)
mask = np.packbits(LAND.reshape(-1), bitorder='little').tobytes()
meta = dict(v=1, lon0=LON0, lat0=LAT0, mx=MX, mz=MZ, N=N, S=S, half=HALF, act=[ACT[0], ACT[1]], shoreN=SHORE_N, shoreS=SHORE_S,
            ground=[-HALF, -HALF, 2 * HALF], detail=[DX0, DZ0, DSZ], airports=APTS, pal=PAL, tile=TB, nt=NT, npoly=npoly, nbox=nbox,
            mask=len(mask), polys=len(poly_buf), boxes=len(box_buf), attribution='Map data (c) OpenStreetMap contributors, ODbL')
js = json.dumps(meta).encode()
blob = b'SQC1' + struct.pack('<I', len(js)) + js
blob += b'\0' * ((-len(blob)) % 4) + mask
blob += b'\0' * ((-len(blob)) % 4) + bytes(poly_buf)
blob += b'\0' * ((-len(blob)) % 4) + bytes(box_buf)
open(f'{OUT}/chicago.bin', 'wb').write(gzip.compress(blob, 9))
print('done', len(blob), os.path.getsize(f'{OUT}/chicago.bin'))
