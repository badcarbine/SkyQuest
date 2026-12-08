import osmium, pickle, sys
src, out = sys.argv[1], sys.argv[2]
AREA_KEYS = ('building','building:part','landuse','leisure','natural','aeroway','amenity','water','waterway','place','man_made')
KEEP = {'building','building:part','height','min_height','building:levels','building:min_level','roof:levels','building:colour','roof:colour','building:material','landuse','leisure','natural','aeroway','amenity','water','waterway','name','place','man_made','layer','location','surface','parking','highway','railway','service','tunnel','bridge','width','ref','area','golf','sport','wetland'}
class H(osmium.SimpleHandler):
    def __init__(s):
        super().__init__(); s.areas=[]; s.lines=[]
    def area(s,a):
        t=a.tags
        if not any(k in t for k in AREA_KEYS): return
        tags={k:v for k,v in t if k in KEEP}
        try:
            rings=[]
            for o in a.outer_rings():
                rings.append(('o',[(n.lon,n.lat) for n in o]))
                for i in a.inner_rings(o): rings.append(('i',[(n.lon,n.lat) for n in i]))
        except Exception: return
        s.areas.append((a.orig_id(), a.from_way(), tags, rings))
    def way(s,w):
        t=w.tags
        if not ('highway' in t or 'railway' in t or t.get('natural')=='coastline' or 'waterway' in t or t.get('aeroway') in ('runway','taxiway')): return
        tags={k:v for k,v in t if k in KEEP}
        try: pts=[(n.lon,n.lat) for n in w.nodes]
        except Exception: return
        s.lines.append((w.id,tags,pts))
h=H(); h.apply_file(src, locations=True, idx='flex_mem')
print(len(h.areas), len(h.lines))
pickle.dump((h.areas,h.lines), open(out,'wb'), protocol=5)
