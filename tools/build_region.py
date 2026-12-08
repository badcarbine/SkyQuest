"""Bake the streamed region around the Chicago core from Overture data (tools/fetch_buildings.py, tools/fetch_ground.py).

usage: build_region.py bld.pkl ground.pkl core_ground.webp out_dir budget_MB [core_MB]

Writes out_dir/region.json, overview.webp (whole region, 160 m/px), mask.png (land/water, 160 m/px) and one
t_<i>_<j>.bin per 10.24 km tile: header + ground image (webp, 20 m/px) + gzip(building records, same formats as chicago.bin).
Tiles are kept nearest-first until the whole map/ folder reaches the budget."""
import sys, os, math, json, gzip, io, pickle, struct, zlib, numpy as np, shapely
from shapely import STRtree, box as sbox
from PIL import Image, ImageDraw
from multiprocessing import Pool
Image.MAX_IMAGE_PIXELS = None
BLD, GRD, CORE_IMG, OUT = sys.argv[1:5]; BUDGET = float(sys.argv[5]) * 1e6; CORE_MB = float(sys.argv[6]) * 1e6 if len(sys.argv) > 6 else 15.1e6
T = 10240.0; NR = int(os.environ.get('NR', 30)); RCUT = float(os.environ.get('RCUT', 1e9)); IMG = 512; SS = 2; THUMB = 64; HALF = 20480.0
os.makedirs(OUT, exist_ok=True)
BASE = (146, 142, 132); WATER = (44, 74, 92)
FIELDS = np.array([(130, 134, 86), (146, 140, 98), (114, 130, 74), (140, 130, 94), (124, 126, 84), (150, 144, 106), (108, 124, 70), (136, 138, 94), (120, 132, 80), (144, 136, 102)], np.int16)
COVER = {'forest': (58, 88, 46), 'grass': (100, 128, 68), 'shrub': (90, 106, 62), 'wetland': (84, 104, 76), 'mangrove': (60, 90, 60),
         'barren': (150, 145, 135), 'urban': (146, 142, 132), 'snow': (220, 220, 220), 'moss': (100, 120, 80)}
LANDCOL = {'residential': (1, (150, 146, 136)), 'commercial': (1, (148, 145, 142)), 'retail': (1, (150, 146, 142)), 'industrial': (1, (140, 136, 128)),
           'railway': (1, (128, 120, 108)), 'construction': (1, (150, 140, 120)), 'brownfield': (1, (140, 132, 112)), 'military': (1, (140, 140, 128)),
           'education': (1, (150, 144, 132)), 'institutional': (1, (150, 144, 132)), 'religious': (1, (150, 144, 132)), 'school': (1, (150, 144, 132)),
           'university': (1, (150, 144, 132)), 'college': (1, (150, 144, 132)), 'hospital': (1, (150, 144, 132)),
           'grass': (2, (98, 128, 66)), 'park': (2, (84, 122, 58)), 'recreation_ground': (2, (92, 128, 62)), 'village_green': (2, (92, 128, 62)),
           'cemetery': (2, (88, 118, 64)), 'grave_yard': (2, (88, 118, 64)), 'golf_course': (2, (96, 136, 64)), 'garden': (2, (90, 124, 60)),
           'pitch': (3, (86, 132, 66)), 'playground': (3, (150, 128, 100)), 'sports_centre': (3, (120, 132, 100)), 'stadium': (3, (110, 120, 100)),
           'wood': (3, (56, 86, 44)), 'forest': (3, (56, 86, 44)), 'beach': (4, (196, 182, 140)), 'sand': (4, (196, 182, 140)),
           'quarry': (4, (160, 152, 140)), 'landfill': (4, (140, 132, 112)), 'apron': (5, (150, 150, 146)), 'aerodrome': (1, (132, 140, 104)),
           'runway': (6, (62, 62, 64)), 'taxiway': (6, (78, 78, 80)), 'parking': (5, (112, 112, 112))}
ROADW = dict(motorway=26, trunk=22, primary=18, secondary=16, tertiary=14, unclassified=11, residential=11, living_street=8, service=4.5, pedestrian=7)
ROADC = dict(motorway=(70, 70, 73), trunk=(72, 72, 75))

print('load buildings', flush=True)
d = pickle.load(open(BLD, 'rb'))
keys = np.concatenate([k for k, _ in d['boxes']]); recs = np.concatenate([r for _, r in d['boxes']])
o = np.argsort(keys, kind='stable'); keys = keys[o]; recs = recs[o]; del o
tk = keys // 100; ut, st = np.unique(tk, return_index=True); st = list(st) + [len(tk)]
BOXES = {}
for n, t in enumerate(ut): BOXES[(int(t // 128 - 64), int(t % 128 - 64))] = (st[n], st[n + 1])
POLYS = {k: (bytes(v[0]), v[1]) for k, v in d['tiles'].items()}; del d
print('load ground layers', flush=True)
L = pickle.load(open(GRD, 'rb'))
TREES = {}
for name, items in L.items():
    g = np.array([x[1] for x in items], dtype=object); TREES[name] = (STRtree(g), g, [x[0] for x in items])
    print(' ', name, len(items), flush=True)

def tile_boxes(i, j):
    """Box records of tile (i,j) -> (subtile counts[100], records)."""
    if (i, j) not in BOXES: return np.zeros(100, np.uint32), recs[:0]
    a, b = BOXES[(i, j)]; sub = (keys[a:b] % 100).astype(np.int64)
    return np.bincount(sub, minlength=100).astype(np.uint32), recs[a:b]

def render(i, j):
    X0, Z0 = i * T, j * T; R = IMG * SS; k = R / T
    q = sbox(X0 - 60, Z0 - 60, X0 + T + 60, Z0 + T + 60); clipbox = sbox(X0 - 200, Z0 - 200, X0 + T + 200, Z0 + T + 200)
    def P(c): return [((X0 + T - x) * k, (Z0 + T - z) * k) for x, z in c]
    def polys(geom):
        if geom.geom_type == 'MultiPolygon':
            for p in geom.geoms: yield p
        elif geom.geom_type == 'Polygon': yield geom
    def get(name):
        tr, g, cl = TREES[name]; ix = tr.query(q)
        for n in ix:
            gg = g[n]
            if shapely.get_num_coordinates(gg) > 400: gg = shapely.intersection(gg, clipbox)
            if gg is None or gg.is_empty: continue
            yield cl[n], gg
    # land cover classes -> index image; crops become a patchwork of fields on the survey grid
    cls = Image.new('L', (R, R), 0); dc = ImageDraw.Draw(cls); CI = {n: m + 2 for m, n in enumerate(COVER)}
    for c, g in get('cover'):
        v = 1 if c == 'crop' else CI.get(c)
        if v is None: continue
        for p in polys(g):
            dc.polygon(P(p.exterior.coords), fill=v)
    ci = np.asarray(cls)
    xs = X0 + T - (np.arange(R) + .5) / k; zs = Z0 + T - (np.arange(R) + .5) / k
    def mix(a, b):
        v = (a * 374761393 + b * 668265263) & 0xffffffff; v = ((v ^ (v >> 13)) * 1274126177) & 0xffffffff; return v ^ (v >> 16)
    SX, SZ = np.floor(xs / 804.6).astype(np.int64)[None, :], np.floor(zs / 804.6).astype(np.int64)[:, None]   # survey sections
    qx, qz = (np.floor(xs / 402.3).astype(np.int64) & 1)[None, :], (np.floor(zs / 402.3).astype(np.int64) & 1)[:, None]
    sh = mix(SX, SZ); split = sh % 4                      # 0: whole section, 1: halves E/W, 2: halves N/S, 3: quarters
    fx = SX * 2 + np.where((split == 1) | (split == 3), qx, 0); fz = SZ * 2 + np.where((split == 2) | (split == 3), qz, 0)
    fh = mix(fx + 7, fz * 3 + 11) % len(FIELDS)
    img = FIELDS[fh].copy()
    lut = np.zeros((256, 3), np.int16); lut[0] = BASE
    for n, c in COVER.items(): lut[CI[n]] = c
    m = ci != 1; img[m] = lut[ci[m]]
    rng = np.random.default_rng((i + 100) * 1000 + j + 100); nz = np.kron((rng.random((R // 8, R // 8)) * 12 - 6).astype(np.int16), np.ones((8, 8), np.int16))
    img = np.clip(img + nz[..., None], 0, 255).astype(np.uint8)
    im = Image.fromarray(img); dr = ImageDraw.Draw(im)
    lu = sorted(((LANDCOL[c][0], LANDCOL[c][1], g) for c, g in get('landuse') if c in LANDCOL), key=lambda t: t[0])
    for _, col, g in lu:
        for p in polys(g): dr.polygon(P(p.exterior.coords), fill=col)
    for c, g in get('water'):
        for p in polys(g):
            dr.polygon(P(p.exterior.coords), fill=WATER)
            for h in p.interiors: dr.polygon(P(h.coords), fill=BASE)
    for c, g in get('waterline'):
        w = 10 if c in ('river', 'canal') else 4
        for ln in (g.geoms if g.geom_type == 'MultiLineString' else [g]): dr.line(P(ln.coords), fill=WATER, width=max(1, int(w * k)))
    rl = sorted(((ROADW.get(c, 8), c, g) for c, g in get('road')), key=lambda t: t[0])
    for w, c, g in rl:
        col = ROADC.get(c, (80, 80, 82) if w >= 14 else (88, 88, 90) if w >= 8 else (104, 103, 100))
        for ln in (g.geoms if g.geom_type == 'MultiLineString' else [g]): dr.line(P(ln.coords), fill=col, width=max(1, int(round(w * k))), joint='curve')
    for c, g in get('rail'):
        for ln in (g.geoms if g.geom_type == 'MultiLineString' else [g]): dr.line(P(ln.coords), fill=(112, 98, 86), width=max(1, int(round(5 * k))))
    cnt, rr = tile_boxes(i, j)
    if len(rr):
        sub = np.repeat(np.arange(100), cnt.astype(np.int64))
        cx = X0 + (sub % 10) * 1024 + rr['x'] / 64; cz = Z0 + (sub // 10) * 1024 + rr['z'] / 64
        hw, hl, a = rr['w'] / 8, rr['l'] / 8, rr['a'] / 256 * math.pi; cs, sn = np.cos(a), np.sin(a)
        shade = [(122, 120, 118), (98, 96, 95), (140, 134, 126), (110, 100, 92), (168, 166, 162)]
        for n in range(len(rr)):
            pts = [(cx[n] + cs[n] * su * hw[n] - sn[n] * sv * hl[n], cz[n] + sn[n] * su * hw[n] + cs[n] * sv * hl[n]) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            dr.polygon(P(pts), fill=shade[(n * 7 + int(rr['c'][n])) % 5])
    im = im.resize((IMG, IMG), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, 'WEBP', quality=80, method=6)
    land = 1.0 - float((np.asarray(im).astype(int) - WATER).__abs__().sum(2).__lt__(6).mean())
    return (i, j), b.getvalue(), np.asarray(im.resize((THUMB, THUMB), Image.BOX)), land

TMP = os.path.join(OUT, '_tmp')
def render_t(t):
    f = f'{TMP}/{t[0]}_{t[1]}.pkl'
    if not os.path.exists(f):
        r = render(*t); pickle.dump(r, open(f + '.part', 'wb')); os.replace(f + '.part', f)
    return t

def pack(i, j, webp):
    cnt, rr = tile_boxes(i, j); pb, npoly = POLYS.get((i, j), (b'', 0))
    boxes = cnt.tobytes() + rr.tobytes(); bld = pb + b'\0' * ((-len(pb)) % 4) + boxes
    meta = dict(i=i, j=j, npoly=npoly, nbox=int(cnt.sum()), polys=len(pb), boxes=len(boxes))
    bz = gzip.compress(bld, 9); meta['img'] = len(webp); meta['bld'] = len(bz)
    js = json.dumps(meta).encode(); blob = b'SQT1' + struct.pack('<I', len(js)) + js
    blob += b'\0' * ((-len(blob)) % 4) + webp
    blob += b'\0' * ((-len(blob)) % 4) + bz
    return blob

if __name__ == '__main__':
    todo = [(i, j) for j in range(-NR, NR) for i in range(-NR, NR) if not (-2 <= i < 2 and -2 <= j < 2)]
    todo.sort(key=lambda t: math.hypot(t[0] + .5, t[1] + .5))
    if os.environ.get('LIMIT'): todo = todo[:int(os.environ['LIMIT'])]
    os.makedirs(TMP, exist_ok=True)
    with Pool(int(os.environ.get('PROCS', 3)), maxtasksperchild=40) as pool:
        for n, key in enumerate(pool.imap_unordered(render_t, todo, chunksize=2)):
            if n % 100 == 0: print(f'render {n}/{len(todo)}', flush=True)
    res = {}
    for t in todo:
        key, webp, th, land = pickle.load(open(f'{TMP}/{t[0]}_{t[1]}.pkl', 'rb')); res[key] = (webp, th, land)
    # overview: tile thumbnails + the core ground image
    OV = 2 * NR * THUMB; ov = Image.new('RGB', (OV, OV), BASE)
    for (i, j), (webp, th, land) in res.items():
        ov.paste(Image.fromarray(th), ((NR - 1 - i) * THUMB, (NR - 1 - j) * THUMB))
    core = Image.open(CORE_IMG).convert('RGB').resize((4 * THUMB, 4 * THUMB), Image.BOX)
    ov.paste(core, ((NR - 2) * THUMB, (NR - 2) * THUMB))
    ov.save(f'{OUT}/overview.webp', quality=78, method=6)
    # land/water mask at 160 m (water polygons drawn at 40 m, then averaged: smooth shorelines)
    MS = 4; MR = OV * MS; km = MR / (2 * NR * T); X1 = NR * T; Z1 = NR * T
    mk = Image.new('L', (MR, MR), 255); dm = ImageDraw.Draw(mk)
    tr, g, cl = TREES['water']
    for n in range(len(g)):
        gg = g[n]
        if shapely.area(gg) < 3e5: continue
        for p in (gg.geoms if gg.geom_type == 'MultiPolygon' else [gg]):
            dm.polygon([((X1 - x) * km, (Z1 - z) * km) for x, z in p.exterior.coords], fill=0)
            for h in p.interiors: dm.polygon([((X1 - x) * km, (Z1 - z) * km) for x, z in h.coords], fill=255)
    mk = mk.resize((OV, OV), Image.BOX); mk.save(f'{OUT}/mask.png', optimize=True)
    fixed = CORE_MB + os.path.getsize(f'{OUT}/overview.webp') + os.path.getsize(f'{OUT}/mask.png')
    # keep tiles nearest-first within the budget (all-water tiles need no file)
    keep, total, radius = [], fixed, 0
    for (i, j) in sorted(res, key=lambda t: math.hypot(t[0] + .5, t[1] + .5)):
        webp, th, land = res[(i, j)]
        if land < .01 and (i, j) not in POLYS and (i, j) not in BOXES: continue
        if math.hypot(i + .5, j + .5) * T > RCUT: continue
        blob = pack(i, j, webp)
        if total + len(blob) > BUDGET: break
        open(f'{OUT}/t_{i}_{j}.bin', 'wb').write(blob); keep.append([i, j]); total += len(blob)
        radius = max(radius, math.hypot(i + .5, j + .5) * T)
    meta = dict(v=1, tile=T, n=NR, img=IMG, sub=1024, tiles=keep, radius=radius, overview=[-NR * T, -NR * T, 2 * NR * T], mask=[-NR * T, -NR * T, 2 * NR * T],
                attribution='Region data (c) OpenStreetMap contributors (ODbL) and Overture Maps Foundation contributors (CDLA/ODbL)')
    json.dump(meta, open(f'{OUT}/region.json', 'w'))
    print(f'tiles {len(keep)} radius {radius/1609.34:.0f} mi total {total/1e6:.1f} MB', flush=True)
