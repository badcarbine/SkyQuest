"""Read Overture Maps GeoParquet straight from the public S3 bucket with HTTP range requests,
keeping only row groups whose bbox statistics intersect a lon/lat box."""
import requests, re, io, sys, json, os, concurrent.futures as cf
import pyarrow.parquet as pq
BUCKET = 'https://overturemaps-us-west-2.s3.amazonaws.com'
REL = os.environ.get('OVR', '2026-11-18.0')
S = requests.Session()

def keys(prefix):
    out, tok = [], None
    while True:
        p = {'list-type': '2', 'prefix': prefix}
        if tok: p['continuation-token'] = tok
        t = S.get(BUCKET + '/', params=p, timeout=60).text
        out += [(k, int(s)) for k, s in re.findall(r'<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)</Size>', t)]
        m = re.search(r'<NextContinuationToken>([^<]+)', t)
        if not m: return out
        tok = m.group(1)

class RangeFile(io.RawIOBase):
    def __init__(s, key, size): s.url, s.size, s.pos = BUCKET + '/' + key, size, 0
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, o, w=0):
        s.pos = o if w == 0 else s.pos + o if w == 1 else s.size + o; return s.pos
    def read(s, n=-1):
        if n < 0: n = s.size - s.pos
        if n == 0 or s.pos >= s.size: return b''
        e = min(s.size, s.pos + n) - 1
        for i in range(6):
            try:
                r = S.get(s.url, headers={'Range': f'bytes={s.pos}-{e}'}, timeout=120); r.raise_for_status(); b = r.content; break
            except Exception as ex:
                if i == 5: raise
        s.pos += len(b); return b
    def readinto(s, b):
        d = s.read(len(b)); b[:len(d)] = d; return len(d)

def rg_bbox(md, i):
    rg = md.row_group(i); v = {}
    for c in range(rg.num_columns):
        col = rg.column(c); p = col.path_in_schema
        if p in ('bbox.xmin', 'bbox.xmax', 'bbox.ymin', 'bbox.ymax') and col.statistics is not None:
            v[p[5:]] = (col.statistics.min, col.statistics.max)
    return v

def plan(theme, typ, box):
    x0, y0, x1, y1 = box
    ks = keys(f'release/{REL}/theme={theme}/type={typ}/')
    def one(kv):
        k, sz = kv
        f = pq.ParquetFile(RangeFile(k, sz)); md = f.metadata; sel = []
        for i in range(md.num_row_groups):
            b = rg_bbox(md, i)
            if not b or (b['xmin'][0] <= x1 and b['xmax'][1] >= x0 and b['ymin'][0] <= y1 and b['ymax'][1] >= y0):
                sel.append(i)
        return k, sz, sel, md.num_row_groups, sum(md.row_group(i).total_byte_size for i in sel)
    with cf.ThreadPoolExecutor(32) as ex: res = list(ex.map(one, ks))
    return [r for r in res if r[2]]

def read(theme, typ, box, cols, fn, workers=8):
    """Calls fn(table) for each selected row group (columns `cols`), already filtered to the box."""
    import pyarrow.compute as pc
    x0, y0, x1, y1 = box
    p = plan(theme, typ, box)
    jobs = [(k, sz, i) for k, sz, sel, n, b in p for i in sel]
    print(f'{theme}/{typ}: {len(jobs)} row groups in {len(p)} files', file=sys.stderr)
    def one(j):
        k, sz, i = j
        t = pq.ParquetFile(RangeFile(k, sz), buffer_size=1 << 22).read_row_group(i, columns=cols + ['bbox'])
        bb = t.column('bbox')
        m = pc.and_(pc.and_(pc.less_equal(pc.struct_field(bb, 'xmin'), x1), pc.greater_equal(pc.struct_field(bb, 'xmax'), x0)),
                    pc.and_(pc.less_equal(pc.struct_field(bb, 'ymin'), y1), pc.greater_equal(pc.struct_field(bb, 'ymax'), y0)))
        return t.filter(m)
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, t in enumerate(ex.map(one, jobs)):
            fn(t)
            if n % 20 == 0: print(f'  {n+1}/{len(jobs)}', file=sys.stderr)

if __name__ == '__main__':
    box = tuple(map(float, sys.argv[3].split(',')))
    p = plan(sys.argv[1], sys.argv[2], box)
    print(len(p), 'files', sum(len(r[2]) for r in p), 'rgs', sum(r[4] for r in p) / 1e6, 'MB uncompressed')
