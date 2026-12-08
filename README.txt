SKY QUEST: CHICAGO
==================

The air-combat game now takes place over Chicago, built from OpenStreetMap data:
- ~1.23 million real buildings (downtown and every large or tall building as its real outline and
  height; everything else as a box of the right size, rotation and height), solid to fly into
- streets, alleys, rail lines, parks, rivers and the Lake Michigan shoreline painted on the ground
- airports at O'Hare (runways 10L/10C) and Midway (4R/4L) with the airliner traffic and holding stacks
- rainbow AA turrets scattered across the city, on streets, in parks and on rooftops (their bolts reach
  you below 5,000 ft but do no damage: only enemy aircraft can hurt you)
- a full day/night cycle: 1 game hour = 1 real minute, so a day lasts 24 minutes; the sun moves across the sky
  with shadows and reflections following it, sunsets turn the sky orange, and at night there is
  moonlight, stars, lit windows and glowing streets (clock top right)
- skyscraper shadows and lake reflections in ray-tracing mode (T)

Map data (c) OpenStreetMap contributors, ODbL (https://www.openstreetmap.org/copyright).

Map files
---------
All map data is loaded from the map/ folder next to index.html; nothing is downloaded from map servers
while playing:
    map/chicago.bin   buildings + land/lake mask (gzip; ~10 MB)
    map/ground.webp   ground image for the whole 41 x 41 km map (4096 px, 10 m per pixel)
    map/detail.webp   sharper ground image for downtown (4096 px, 2.5 m per pixel)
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
