"""Download Overture roads, rail, water, land use and land cover around Chicago, projected to game metres
(x west, z north) and simplified for 20 m/px ground images. Output: pickle of layers {name: [(class, geometry)]}."""
import sys, math, pickle, threading, numpy as np, shapely
sys.path.insert(0, __file__.rsplit('/', 1)[0]); import ovread
LON0, LAT0 = -87.75, 41.89
MX = 111320.0 * math.cos(math.radians(LAT0)); MZ = 111050.0
RMAX = float(sys.argv[2]) if len(sys.argv) > 2 else 265000.0
BOX = (LON0 - RMAX / MX - .1, LAT0 - RMAX / MZ - .1, LON0 + RMAX / MX + .1, LAT0 + RMAX / MZ + .1)
def proj(c): return np.c_[(LON0 - c[:, 0]) * MX, (c[:, 1] - LAT0) * MZ]
L = {k: [] for k in ('road', 'rail', 'water', 'waterline', 'landuse', 'cover')}; lock = threading.Lock()
ROADS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'residential', 'living_street', 'unclassified', 'service', 'pedestrian'}
def geo(t, eps):
    g = shapely.from_wkb(t.column('geometry').to_numpy(zero_copy_only=False))
    return shapely.simplify(shapely.transform(g, proj), eps)
def seg(t):
    sub = t.column('subtype').to_pylist(); cl = t.column('class').to_pylist(); fl = t.column('road_flags').to_pylist()
    keep = [k for k in range(t.num_rows) if (sub[k] == 'road' and cl[k] in ROADS or sub[k] == 'rail' and cl[k] in ('standard_gauge', 'light_rail', 'narrow_gauge', 'subway'))
            and not any('is_tunnel' in (f.get('values') or []) for f in (fl[k] or []))]
    if not keep: return
    t = t.take(keep); g = geo(t, 3.0); sub = t.column('subtype').to_pylist(); cl = t.column('class').to_pylist()
    with lock:
        for k in range(len(g)): L['road' if sub[k] == 'road' else 'rail'].append((cl[k], g[k]))
def poly_layer(name, eps, lines=None):
    def f(t):
        g = geo(t, eps); cl = t.column('class').to_pylist() if 'class' in t.column_names else t.column('subtype').to_pylist()
        sub = t.column('subtype').to_pylist()
        with lock:
            for k in range(len(g)):
                if g[k] is None or g[k].is_empty: continue
                tid = shapely.get_type_id(g[k])
                if tid in (3, 6): L[name].append((cl[k] or sub[k], g[k]))
                elif lines and tid in (1, 5): L[lines].append((cl[k] or sub[k], g[k]))
    return f
ovread.read('base', 'water', BOX, ['geometry', 'subtype', 'class'], poly_layer('water', 4.0, 'waterline'))
ovread.read('base', 'land_use', BOX, ['geometry', 'subtype', 'class'], poly_layer('landuse', 4.0))
ovread.read('base', 'land_cover', BOX, ['geometry', 'subtype'], poly_layer('cover', 8.0))
ovread.read('transportation', 'segment', BOX, ['geometry', 'subtype', 'class', 'road_flags'], seg)
print({k: len(v) for k, v in L.items()}, file=sys.stderr)
pickle.dump(L, open(sys.argv[1], 'wb'), protocol=5)
