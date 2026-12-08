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
3. Upload index.html and the api folder into public_html (hPanel File Manager
   or FTP), keeping the folder layout:
       public_html/index.html
       public_html/api/sync.php
       public_html/api/config.php
4. Open your site. sync.php creates its table (skyquest_players) by itself.
   The HUD shows "ONLINE n" in blue when connected, "SOLO" when it isn't.

If the connection fails: Hostinger sites often need host=localhost instead of
srv654.hstgr.io in config.php when PHP and MySQL are on the same account.

Running index.html from somewhere else (for example straight from your
computer): change SYNC_URL near the bottom of index.html to the full address,
e.g. https://yourdomain.com/api/sync.php . sync.php already allows that.
