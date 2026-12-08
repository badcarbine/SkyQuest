"""Download Overture buildings around Chicago and encode them into region tiles (10.24 km, outside the
41 km OSM core). Output: pickle {(i,j): {'box': structured array sorted by subtile, 'cnt': [100], 'poly': bytes, 'np': n}}."""
import sys, math, pickle, zlib, numpy as np, shapely, threading
sys.path.insert(0, __file__.rsplit('/', 1)[0]); import ovread
LON0, LAT0 = -87.75, 41.89
MX = 111320.0 * math.cos(math.radians(LAT0)); MZ = 111050.0
HALF, RT, ST = 20480.0, 10240.0, 1024.0
RMAX = float(sys.argv[2]) if len(sys.argv) > 2 else 265000.0
BOX = (LON0 - RMAX / MX - .05, LAT0 - RMAX / MZ - .05, LON0 + RMAX / MX + .05, LAT0 + RMAX / MZ + .05)
DEF_H = dict(house=8, detached=8, semidetached_house=8, terrace=10, garage=3.2, garages=3.2, shed=2.6, carport=3, roof=4.5,
             apartments=13, residential=9, retail=6, commercial=10, industrial=9, warehouse=10, church=15, cathedral=25,
             school=11, university=14, office=16, hotel=25, hospital=20, parking=12, train_station=10, service=4, static_caravan=3.5,
             farm=7, barn=8, farm_auxiliary=6, silo=18, greenhouse=4, hangar=10, stable=6, cowshed=6, storage_tank=10)
SMALL = {'garage', 'garages', 'shed', 'carport', 'roof', 'service'}; IND = {'industrial', 'warehouse', 'retail', 'commercial', 'parking', 'barn', 'farm_auxiliary', 'hangar'}
BOXDT = np.dtype([('x', '<u2'), ('z', '<u2'), ('w', 'u1'), ('l', 'u1'), ('a', 'u1'), ('h', 'u1'), ('c', 'u1')])
def zz(v): return (v << 1) ^ (v >> 63)
def varint(buf, v):
    while v >= 0x80: buf.append((v & 0x7f) | 0x80); v >>= 7
    buf.append(v)
PAL = [(.22, .27, .33), (.42, .46, .50), (.24, .21, .18), (.14, .14, .16), (.74, .73, .69), (.30, .36, .42),
       (.70, .66, .58), (.55, .34, .26), (.66, .58, .46), (.60, .60, .59), (.40, .28, .22), (.62, .55, .50),
       (.53, .33, .25), (.60, .46, .34), (.80, .79, .75), (.55, .60, .64), (.72, .64, .47), (.47, .30, .25),
       (.56, .52, .47), (.48, .47, .46), (.66, .66, .63), (.70, .64, .55), (.52, .55, .57), (.60, .40, .30)]
tiles = {}; boxes = []; lock = threading.Lock(); stat = dict(n=0, box=0, poly=0, skip=0)
def proj(c): return np.c_[(LON0 - c[:, 0]) * MX, (c[:, 1] - LAT0) * MZ]
def handle(t):
    if t.num_rows == 0: return
    und = t.column('is_underground').to_numpy(zero_copy_only=False)
    g = shapely.from_wkb(t.column('geometry').to_numpy(zero_copy_only=False))
    multi = shapely.get_type_id(g) == 6
    if multi.any():
        for k in np.nonzero(multi)[0]:
            parts = shapely.get_parts(g[k]); g[k] = parts[np.argmax(shapely.area(parts))]
    ok = (shapely.get_type_id(g) == 3) & ~(und == True)
    g = shapely.transform(g, proj)
    area = shapely.area(g); c = shapely.get_coordinates(shapely.centroid(g))
    cx, cz = c[:, 0], c[:, 1]
    ok &= (area >= 20) & ~((np.abs(cx) < HALF) & (np.abs(cz) < HALF)) & (np.hypot(cx, cz) < RMAX)
    if not ok.any(): return
    idx = np.nonzero(ok)[0]; g, area, cx, cz = g[idx], area[idx], cx[idx], cz[idx]
    hgt = t.column('height').to_numpy(zero_copy_only=False)[idx].astype(float)
    mh = t.column('min_height').to_numpy(zero_copy_only=False)[idx].astype(float)
    nf = t.column('num_floors').to_numpy(zero_copy_only=False)[idx].astype(float)
    cls = t.column('class').to_pylist(); cls = [cls[k] or '' for k in idx]
    ids = t.column('id').to_pylist(); r = np.array([zlib.crc32(ids[k].encode()) for k in idx], np.uint64)
    dh = np.array([DEF_H.get(k, 0) for k in cls], float)
    dh = np.where(dh > 0, dh, np.where(area < 60, 3.5, np.where(area < 300, 7.5, 9.0)))
    h = np.where(np.isfinite(hgt), hgt, np.where(np.isfinite(nf), nf * 3.4 + 1.5, dh))
    h = np.clip(h, 2.0, 560.0); mh = np.where(np.isfinite(mh), np.clip(mh, 0, h - 1), 0.0)
    small = np.array([k in SMALL for k in cls]); ind = np.array([k in IND for k in cls])
    ci = np.where(h >= 55, r % 6, np.where(small, 18 + r % 2, np.where(ind, 19 + r % 4, np.where(h >= 14, 6 + r % 6, 12 + r % 6)))).astype(np.uint8)
    rect = shapely.oriented_envelope(g); rc = shapely.get_coordinates(rect)
    ri = shapely.get_num_coordinates(rect); st = np.concatenate([[0], np.cumsum(ri)[:-1]])
    good = ri == 5
    p0 = rc[np.where(good, st, 0)]; p1 = rc[np.where(good, st + 1, 0)]; p2 = rc[np.where(good, st + 2, 0)]
    e = p1 - p0; w = np.hypot(e[:, 0], e[:, 1]); l = np.hypot(*(p2 - p1).T); ang = np.arctan2(e[:, 1], e[:, 0]) % math.pi
    ctr = (p0 + p2) / 2
    full = (h >= 20) | (area >= 1500) | (mh > 0) | (w > 63) | (l > 63) | ((w * l > area * 1.6) & (area > 400)) | ~good
    ti = np.floor(cx / RT).astype(int); tj = np.floor(cz / RT).astype(int)
    # boxes
    b = ~full
    if b.any():
        bi, bj = ti[b], tj[b]; ox = bi * RT; oz = bj * RT
        sx = np.clip(((ctr[b, 0] - ox) // ST).astype(int), 0, 9); sz = np.clip(((ctr[b, 1] - oz) // ST).astype(int), 0, 9)
        rec = np.zeros(b.sum(), BOXDT)
        rec['x'] = np.clip((ctr[b, 0] - ox - sx * ST) * 64, 0, 65535); rec['z'] = np.clip((ctr[b, 1] - oz - sz * ST) * 64, 0, 65535)
        rec['w'] = np.clip(w[b] * 4, 1, 255); rec['l'] = np.clip(l[b] * 4, 1, 255); rec['a'] = (ang[b] / math.pi * 256).astype(int) & 255
        rec['h'] = np.clip(h[b] * 2, 1, 255); rec['c'] = ci[b]
        key = ((bi + 64) * 128 + (bj + 64)) * 100 + sz * 10 + sx
        with lock: boxes.append((key.astype(np.int64), rec)); stat['box'] += int(b.sum())
    # outlines
    fi = np.nonzero(full)[0]
    if len(fi):
        sg = shapely.simplify(shapely.get_exterior_ring(g[fi]), .45)
        co, cidx = shapely.get_coordinates(sg, return_index=True)
        cuts = np.searchsorted(cidx, np.arange(len(fi) + 1))
        out = {}
        for n, k in enumerate(fi):
            q = co[cuts[n]:cuts[n + 1]]
            if len(q) > 1 and np.allclose(q[0], q[-1]): q = q[:-1]
            if len(q) < 3: continue
            key = (int(ti[k]), int(tj[k])); buf = out.setdefault(key, [bytearray(), 0])
            col = PAL[ci[k]]
            buf[0].extend(bytes(int(v * 255) for v in col)); buf[0].extend(int(h[k] * 10).to_bytes(2, 'little')); buf[0].extend(int(mh[k] * 10).to_bytes(2, 'little'))
            varint(buf[0], len(q)); px = pz = 0
            for x, z in q:
                ix, iz = int(round(x * 5)), int(round(z * 5)); varint(buf[0], zz(ix - px)); varint(buf[0], zz(iz - pz)); px, pz = ix, iz
            buf[1] += 1
        with lock:
            for key, (bb, n) in out.items():
                tt = tiles.setdefault(key, [bytearray(), 0]); tt[0].extend(bb); tt[1] += n; stat['poly'] += n
    with lock: stat['n'] += len(idx)
ovread.read('buildings', 'building', BOX, ['id', 'geometry', 'height', 'min_height', 'num_floors', 'class', 'is_underground'], handle, workers=6)
print(stat, file=sys.stderr)
pickle.dump(dict(tiles=tiles, boxes=boxes), open(sys.argv[1], 'wb'), protocol=5)
