import json
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from hw_scores import parse_steam_requirements

STEAM_DB_PATH = Path("steam_games.db")
CHARTS_URL = "https://api.steampowered.com/ISteamChartsService/GetMostPlayedGames/v1/"
APPDETAILS_URL = "https://store.steampowered.com/api/appdetails?appids={appid}&l=english"
UPDATE_INTERVAL_DAYS = 30
HEADERS = {"User-Agent": "OfflinePCPartPicker/1.0"}


def init_steam_db():
    with sqlite3.connect(STEAM_DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS games (
                appid INTEGER PRIMARY KEY,
                rank INTEGER NOT NULL,
                name TEXT NOT NULL,
                min_req_json TEXT NOT NULL,
                rec_req_json TEXT NOT NULL,
                raw_min TEXT,
                raw_rec TEXT
            )
        """)


def needs_monthly_game_sync() -> bool:
    with sqlite3.connect(STEAM_DB_PATH) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_game_sync'").fetchone()
    if not row:
        return True
    last_sync = datetime.fromisoformat(row[0])
    return datetime.now() - last_sync >= timedelta(days=UPDATE_INTERVAL_DAYS)


def get_last_sync_str() -> str:
    with sqlite3.connect(STEAM_DB_PATH) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_game_sync'").fetchone()
    if not row:
        return "Never synced"
    return f"Last synced: {row[0][:10]}"


def _fetch_json(url: str, timeout: int = 12):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def sync_top_100_steam(status_callback=None) -> tuple[bool, str]:
    """Fetches Top 100 Steam games and their PC requirements into steam_games.db."""
    try:
        if status_callback:
            status_callback("Fetching Steam Top 100 chart...")

        chart_data = _fetch_json(CHARTS_URL)
        ranks = chart_data.get("response", {}).get("ranks", [])[:100]
        if not ranks:
            return False, "No games returned from Steam charts."

        records = []
        total = len(ranks)
        for idx, entry in enumerate(ranks, start=1):
            appid = entry.get("appid")
            rank = entry.get("rank", idx)
            if not appid:
                continue

            if status_callback:
                status_callback(f"Syncing Steam Top 100 ({idx}/{total})...")

            # Fetch app details with basic rate-limit retry
            details = None
            for attempt in range(2):
                try:
                    raw = _fetch_json(APPDETAILS_URL.format(appid=appid))
                    app_block = raw.get(str(appid), {})
                    if app_block.get("success"):
                        details = app_block.get("data", {})
                    break
                except urllib.error.HTTPError as e:
                    if e.code == 429 and attempt == 0:
                        time.sleep(3.0)
                    else:
                        break
                except Exception:
                    break

            if details:
                name = details.get("name") or f"App {appid}"
                pc_req = details.get("pc_requirements")
                if isinstance(pc_req, dict):
                    raw_min = pc_req.get("minimum") or ""
                    raw_rec = pc_req.get("recommended") or ""
                else:
                    raw_min = raw_rec = ""

                min_parsed = parse_steam_requirements(raw_min)
                rec_parsed = parse_steam_requirements(raw_rec)
                records.append((
                    appid, rank, name,
                    json.dumps(min_parsed), json.dumps(rec_parsed),
                    raw_min, raw_rec
                ))

            # Polite delay to avoid Steam storefront rate limits
            time.sleep(0.35)

        if not records:
            return False, "Could not fetch game details from Steam."

        with sqlite3.connect(STEAM_DB_PATH) as conn:
            conn.execute("DELETE FROM games")
            conn.executemany("""
                INSERT OR REPLACE INTO games (appid, rank, name, min_req_json, rec_req_json, raw_min, raw_rec)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, records)
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_game_sync', ?)",
                (datetime.now().isoformat(),),
            )

        msg = f"Synced {len(records)} Steam games ({datetime.now().strftime('%Y-%m-%d')})"
        if status_callback:
            status_callback(msg)
        return True, msg
    except Exception as exc:
        err = f"Steam sync failed: {exc}"
        if status_callback:
            status_callback(err)
        return False, err


def load_cached_games() -> list[dict]:
    with sqlite3.connect(STEAM_DB_PATH) as conn:
        rows = conn.execute(
            "SELECT appid, rank, name, min_req_json, rec_req_json, raw_min, raw_rec FROM games ORDER BY rank ASC"
        ).fetchall()
    return [
        {
            "appid": r[0],
            "rank": r[1],
            "name": r[2],
            "min_req": json.loads(r[3]),
            "rec_req": json.loads(r[4]),
            "raw_min": r[5] or "",
            "raw_rec": r[6] or "",
        }
        for r in rows
    ]
