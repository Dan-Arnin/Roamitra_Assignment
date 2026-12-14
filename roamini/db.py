"""SQLite stands in for MySQL 8 in this prototype. Same tables, same queries in spirit."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import config, geo

SCHEMA = """
CREATE TABLE IF NOT EXISTS locations(
  id TEXT PRIMARY KEY, city TEXT, kind TEXT, name TEXT, area_id TEXT, aliases TEXT, lat REAL, lng REAL);
CREATE TABLE IF NOT EXISTS places(
  id INTEGER PRIMARY KEY, city TEXT, area_id TEXT, name TEXT, type TEXT, avg_cost_inr INTEGER, rating REAL,
  station_id TEXT, walk_min INTEGER, tags TEXT, best_time TEXT, open_hours TEXT, local_tip TEXT,
  lat REAL, lng REAL, source TEXT, verified_at TEXT);
-- Contacts live apart. No tool or query in the chat path reads this table.
CREATE TABLE IF NOT EXISTS place_contacts(place_id INTEGER, phone TEXT, email TEXT, owner TEXT);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, client_id TEXT, trip_state TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, text_masked TEXT, parsed TEXT,
  result_ids TEXT, outcome TEXT, latency_ms INTEGER, tokens INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS tool_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, tool TEXT, args TEXT, row_count INTEGER,
  error TEXT, latency_ms INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS data_gaps(
  city TEXT, area TEXT, kind TEXT, query_masked TEXT, count INTEGER DEFAULT 1,
  PRIMARY KEY(city, area, kind));
CREATE TABLE IF NOT EXISTS user_memory(client_id TEXT PRIMARY KEY, content TEXT, consent_at TEXT, expires_at TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str = config.DB_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)
        self.seed()

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur.lastrowid or 0

    def seed(self) -> None:
        """(Re)load the sample data. Coordinates are made up to match the listed walk times."""
        locations = json.loads((config.DATA_DIR / "locations.json").read_text(encoding="utf-8"))
        places = json.loads((config.DATA_DIR / "places.json").read_text(encoding="utf-8"))
        by_id = {loc["id"]: loc for loc in locations}
        for loc in locations:
            self.execute(
                "INSERT OR REPLACE INTO locations VALUES (?,?,?,?,?,?,?,?)",
                (loc["id"], "mumbai", loc["kind"], loc["name"], loc.get("area", loc["id"]),
                 json.dumps(loc["aliases"], ensure_ascii=False), loc["lat"], loc["lng"]))
        for p in places:
            station = by_id[p["station"]]
            straight = p["walk_min"] * geo.METERS_PER_MIN / geo.STREET_FACTOR
            lat, lng = geo.offset(station["lat"], station["lng"], straight, p["bearing"])
            self.execute(
                "INSERT OR REPLACE INTO places VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (p["id"], "mumbai", p["area"], p["name"], p["type"], p["avg_cost_inr"], p["rating"],
                 p["station"], p["walk_min"], json.dumps(p["tags"]), p["best_time"], None, p["local_tip"],
                 lat, lng, "sample data", now()))

    def expiry(self, days: int = 365) -> str:
        return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds")
