<?php
// Sky Quest multiplayer relay.
// Every open game POSTs its own pilot state about 7 times a second and gets back everyone else's.
// The database password lives only in config.php on the server; the browser never sees it.
declare(strict_types=1);

header('Content-Type: application/json');
header('Cache-Control: no-store');
header('Access-Control-Allow-Origin: *');            // lets the game run from another address or a local file
header('Access-Control-Allow-Methods: POST, OPTIONS');
header('Access-Control-Allow-Headers: Content-Type');

if ($_SERVER['REQUEST_METHOD'] === 'OPTIONS') { http_response_code(204); exit; }
if ($_SERVER['REQUEST_METHOD'] !== 'POST') { http_response_code(405); echo '{"error":"POST only"}'; exit; }

$cfg = require __DIR__ . '/config.php';

$raw = file_get_contents('php://input', false, null, 0, 8192);
$in  = json_decode($raw ?: '', true);
if (!is_array($in) || !isset($in['id'], $in['s']) || !is_string($in['id'])
    || !preg_match('/^[a-z0-9]{8,32}$/', $in['id']) || !is_array($in['s'])) {
    http_response_code(400); echo '{"error":"bad request"}'; exit;
}
$state = json_encode($in['s'], JSON_UNESCAPED_SLASHES | JSON_PRESERVE_ZERO_FRACTION);
if ($state === false || strlen($state) > 4096) { http_response_code(413); echo '{"error":"state too large"}'; exit; }

try {
    $db = new PDO($cfg['dsn'], $cfg['user'] ?? null, $cfg['pass'] ?? null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
    $db->exec('CREATE TABLE IF NOT EXISTS skyquest_players (id VARCHAR(32) PRIMARY KEY, state TEXT NOT NULL, updated BIGINT NOT NULL)');

    $now = (int) round(microtime(true) * 1000);
    $db->prepare('REPLACE INTO skyquest_players (id, state, updated) VALUES (?, ?, ?)')->execute([$in['id'], $state, $now]);
    if (random_int(1, 25) === 1) {                     // tidy up pilots who closed the game
        $db->prepare('DELETE FROM skyquest_players WHERE updated < ?')->execute([$now - 30000]);
    }

    $q = $db->prepare('SELECT id, state FROM skyquest_players WHERE updated > ? AND id <> ? ORDER BY updated DESC LIMIT 64');
    $q->execute([$now - 5000, $in['id']]);
    $players = [];
    foreach ($q as $row) {
        $s = json_decode($row['state'], true);
        if (is_array($s)) $players[] = ['id' => $row['id'], 's' => $s];
    }
    echo json_encode(['now' => $now, 'players' => $players], JSON_UNESCAPED_SLASHES | JSON_PRESERVE_ZERO_FRACTION);
} catch (Throwable $e) {
    http_response_code(500);
    echo '{"error":"database unavailable"}';
}
