SKY QUEST: CHICAGO
==================

The air-combat game now takes place over Chicago, built from OpenStreetMap data:
- ~1.23 million real buildings (downtown and every large or tall building as its real outline and
  height; everything else as a box of the right size, rotation and height), solid to fly into
- streets, alleys, rail lines, parks, rivers and the Lake Michigan shoreline painted on the ground
- airports at O'Hare (runways 10L/10C) and Midway (4R/4L), plus Milwaukee, Kenosha, Rockford, Madison, Gary,
  South Bend, Indianapolis, Kalamazoo and Grand Rapids; scheduled airline flights between them and to/from
  24 cities beyond the map edge (some only pass through), holding stacks at O'Hare/Midway, 50,000 GA aircraft
  spread over the whole map, and enemy fighters that roam the entire map
- rainbow AA turrets scattered across the city, on streets, in parks and on rooftops (their bolts reach
  you below 5,000 ft but do no damage: only enemy aircraft can hurt you)
- a full day/night cycle: 1 game hour = 1 real minute, so a day lasts 24 minutes; the sun moves across the sky
  with shadows and reflections following it, sunsets turn the sky orange, and at night there is
  moonlight, stars, lit windows and glowing streets (clock top right)
- skyscraper shadows and lake reflections in ray-tracing mode (T)
- beyond the 41 km Chicago core the map keeps going to about 214 miles out (Milwaukee, Madison, Rockford,
  Peoria, South Bend, Kalamazoo, the Wisconsin and Michigan shores and the farmland between): another ~13 million
  buildings (boxes, plus real outlines for big and tall ones), roads, rail, rivers, lakes, parks, forest and
  farm fields, streamed from map/region/ in 10 km tiles as you fly. Draw distances are unchanged; a coarse
  overview image covers everything farther away. AA guns appear on the tiles near you.

Map data (c) OpenStreetMap contributors, ODbL (https://www.openstreetmap.org/copyright).
Region data (c) OpenStreetMap contributors and Overture Maps Foundation (https://overturemaps.org), ODbL / CDLA.

Map files
---------
All map data is loaded from the map/ folder next to index.html; nothing is downloaded from map servers
while playing:
    map/chicago.bin   buildings + land/lake mask (gzip; ~10 MB)
    map/ground.webp   ground image for the whole 41 x 41 km map (4096 px, 10 m per pixel)
    map/detail.webp   sharper ground image for downtown (4096 px, 2.5 m per pixel)
    map/region/region.json, overview.webp, mask.png   index, whole-region overview and land/water mask
    map/region/t_<i>_<j>.bin   3,213 region tiles (ground image + buildings, ~60 KB each, ~185 MB in total)
The whole map folder is about 200 MB, but a player only downloads the tiles near where they fly.
Upload the map folder together with index.html. The game must be served over http(s); opening
index.html straight from disk will not load the map (browsers block that). For a quick local test run
    python3 -m http.server
in this folder and open http://localhost:8000/ .

Rebuilding the map (optional)
-----------------------------
    pip install osmium pillow numpy
    curl -O https://download.bbbike.org/osm/bbbike/Chicago/Chicago.osm.pbf
    python3 tools/extract_osm.py  Chicago.osm.pbf raw.pkl
    python3 tools/extract_lake.py Chicago.osm.pbf lake.pkl
    python3 tools/build_chicago.py raw.pkl map lake.pkl
Region (Overture Maps data, read straight from its public S3 bucket; ~15 GB RAM for the build):
    pip install pyarrow shapely requests pillow numpy
    python3 tools/fetch_buildings.py bld.pkl 358400
    python3 tools/fetch_ground.py ground.pkl 358400
    NR=35 RCUT=353000 PROCS=2 python3 tools/build_region.py bld.pkl ground.pkl map/ground.webp map/region 200 15.06
  (the last two numbers are the budget for the whole map folder in MB and the size of the core files in MB)

SKY QUEST - multiplayer setup on your own web server
====================================================

A browser can't connect to a MySQL server directly, so api/sync.php sits in
between: each open game sends its pilot to sync.php about 7 times a second and
gets every other pilot back. The database password stays in api/config.php on
the server and is never sent to players.

1. In Hostinger (Databases > MySQL), change the database password. The old one
   was posted in a chat, so treat it as exposed.
2. Open api/config.php and replace PUT_YOUR_NEW_PASSWORD_HERE with the new
   password. The host, database and user are already filled in.
3. Upload index.html, the map folder and the api folder into public_html (hPanel File Manager
   or FTP), keeping the folder layout:
       public_html/index.html
       public_html/map/chicago.bin, ground.webp, detail.webp
       public_html/api/sync.php
       public_html/api/config.php
4. Open your site. sync.php creates its table (skyquest_players) by itself.
   The HUD shows "ONLINE n" in blue when connected, "SOLO" when it isn't.

If the connection fails: Hostinger sites often need host=localhost instead of
srv654.hstgr.io in config.php when PHP and MySQL are on the same account.

Running index.html from somewhere else (for example straight from your
computer): change SYNC_URL near the bottom of index.html to the full address,
e.g. https://yourdomain.com/api/sync.php . sync.php already allows that.
