# Lake Michigan is a giant multipolygon that a city extract cuts open, so collect its member ways as shoreline polylines.
import osmium, pickle, sys
src, out = sys.argv[1], sys.argv[2]
class R(osmium.SimpleHandler):
    def __init__(s): super().__init__(); s.ids=set()
    def relation(s, r):
        if r.tags.get('name') == 'Lake Michigan' or r.tags.get('name:en') == 'Lake Michigan':
            print('relation', r.id, dict(r.tags))
            for m in r.members:
                if m.type == 'w': s.ids.add(m.ref)
r = R(); r.apply_file(src); print('member ways', len(r.ids))
class W(osmium.SimpleHandler):
    def __init__(s): super().__init__(); s.ways=[]
    def way(s, w):
        if w.id in r.ids:
            try: s.ways.append((w.id, [(n.lon, n.lat) for n in w.nodes if n.location.valid()]))
            except Exception: pass
w = W(); w.apply_file(src, locations=True, idx='flex_mem'); print('found', len(w.ways))
pickle.dump(w.ways, open(out, 'wb'))
