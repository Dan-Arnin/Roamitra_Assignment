"""Roamini's MCP tool server: the only way the agent reaches data.

Run standalone (stdio):   python -m roamini.mcp_server
The web app connects to the same server in-process through an MCP client.
No tool here can read contact details.
"""
import json
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as McpToolError

from . import config, geo
from .db import DB, now

CITIES = {"mumbai": True}
TYPES = ["cafe", "irani_cafe", "street_food", "restaurant", "south_indian", "bar"]


def public_row(row: dict) -> dict:
    """The only place fields that ever leave the database."""
    return {
        "place_id": row["id"], "name": row["name"], "area_id": row["area_id"],
        "area": row["area_name"], "type": row["type"], "avg_cost_inr": row["avg_cost_inr"],
        "rating": row["rating"], "tags": json.loads(row["tags"]), "local_tip": row["local_tip"],
        "best_time": row["best_time"], "station": row["station_name"], "walk_min": row["walk_min"],
        "walk_from": row["station_name"], "distance_method": "listed",
    }


PLACE_SQL = """SELECT p.*, a.name AS area_name, s.name AS station_name FROM places p
JOIN locations a ON a.id = p.area_id JOIN locations s ON s.id = p.station_id"""


def build_server(db: DB) -> MCPServer:
    server = MCPServer("roamini-tools", log_level="WARNING")

    def location(location_id: str) -> dict | None:
        rows = db.query("SELECT * FROM locations WHERE id = ?", (location_id,))
        return rows[0] if rows else None

    def distance_from(origin: dict, place: dict) -> tuple[int, str]:
        """Listed walk time if the origin is the place's own station, else an estimate."""
        if origin["id"] == place["station_id"]:
            return place["walk_min"], "listed"
        straight = geo.meters(origin["lat"], origin["lng"], place["lat"], place["lng"])
        return geo.walk_minutes(straight), "estimate"

    @server.tool()
    def check_coverage(city: str) -> dict[str, Any]:
        """Is this city covered by Roamitra's data?"""
        key = city.strip().lower()
        count = db.query("SELECT COUNT(*) AS n FROM places WHERE city = ?", (key,))[0]["n"]
        areas = [r["name"] for r in db.query(
            "SELECT DISTINCT a.name FROM places p JOIN locations a ON a.id = p.area_id WHERE p.city = ?", (key,))]
        return {"covered": CITIES.get(key, False) and count > 0, "place_count": count, "areas": areas}

    @server.tool()
    def resolve_location(text: str, near_area_id: str | None = None) -> dict[str, Any]:
        """Turn an area, station or landmark name into an id and coordinates.
        The word 'station' alone means the station nearest to near_area_id."""
        wanted = " ".join(text.lower().split())
        if wanted in {"station", "the station", "railway station", "local station", "स्टेशन"} and near_area_id:
            area = location(near_area_id)
            if area:
                stations = db.query("SELECT * FROM locations WHERE kind = 'station'")
                best = min(stations, key=lambda s: geo.meters(area["lat"], area["lng"], s["lat"], s["lng"]))
                return _found(best)
        matches = []
        for row in db.query("SELECT * FROM locations"):
            names = [row["name"].lower(), row["id"]] + [a.lower() for a in json.loads(row["aliases"])]
            if wanted in names:
                matches.append((0, row))
            elif any(n in wanted for n in names if len(n) > 3):
                matches.append((1, row))
        if not matches:
            return {"found": False}
        matches.sort(key=lambda m: (m[0], -len(m[1]["name"]) if m[0] else 0, m[1]["kind"] != "area"))
        return _found(matches[0][1])

    def _found(row: dict) -> dict:
        return {"found": True, "location_id": row["id"], "name": row["name"], "kind": row["kind"],
                "area_id": row["area_id"], "lat": row["lat"], "lng": row["lng"]}

    @server.tool()
    def nearest_stations(lat: float, lng: float, k: int = 2) -> dict[str, Any]:
        """Stations nearest to a point."""
        stations = db.query("SELECT * FROM locations WHERE kind = 'station'")
        ranked = sorted(stations, key=lambda s: geo.meters(lat, lng, s["lat"], s["lng"]))[: max(1, min(k, 5))]
        return {"stations": [{"location_id": s["id"], "name": s["name"],
                              "meters": round(geo.meters(lat, lng, s["lat"], s["lng"]))} for s in ranked]}

    @server.tool()
    def search_places(city: str = "mumbai", area_id: str | None = None, types: list[str] | None = None,
                      max_cost: int | None = None, tags_all: list[str] | None = None,
                      near_location_id: str | None = None, near_place_id: int | None = None,
                      limit: int = 10) -> dict[str, Any]:
        """Search Roamitra's places with typed filters (no free-form SQL).
        area_id examples: bandra-west, colaba, andheri-west, lower-parel.
        types: cafe, irani_cafe, street_food, restaurant, south_indian, bar.
        tags_all examples: wifi, quiet, veg, sea view, aesthetic, breakfast.
        near_location_id: a station or area id from resolve_location.
        near_place_id: a place_id from an earlier search, to find the next stop close to it."""
        unknown = [t for t in types or [] if t not in TYPES]
        if unknown:
            raise McpToolError(f"unknown type {unknown}; valid types: {TYPES}")
        sql, params = PLACE_SQL + " WHERE p.city = ?", [city.lower()]
        if area_id:
            sql += " AND p.area_id = ?"
            params.append(area_id)
        if types:
            sql += f" AND p.type IN ({','.join('?' * len(types))})"
            params.extend(types)
        if max_cost:
            sql += " AND p.avg_cost_inr <= ?"
            params.append(max_cost)
        rows = db.query(sql, tuple(params))
        wanted = {t.lower() for t in tags_all or []}
        rows = [r for r in rows if wanted <= set(json.loads(r["tags"]))]
        origin = location(near_location_id) if near_location_id else None
        if near_location_id and not origin:
            raise McpToolError("unknown near_location_id; use resolve_location, or near_place_id for a place")
        if near_place_id:
            origin = place_origin(near_place_id)
            if not origin:
                raise McpToolError("unknown near_place_id")
            rows = [r for r in rows if r["id"] != near_place_id]
        results = []
        for row in rows:
            item = public_row(row)
            if origin:
                item["walk_min"], item["distance_method"] = distance_from(origin, row)
                item["walk_from"] = origin["name"]
            results.append(item)
        results.sort(key=lambda i: (-i["rating"], i["walk_min"]))
        return {"places": results[: max(1, min(limit, 10))]}

    def place_origin(place_id: int) -> dict | None:
        found = db.query(PLACE_SQL + " WHERE p.id = ?", (place_id,))
        if not found:
            return None
        return {"id": None, "name": found[0]["name"], "lat": found[0]["lat"], "lng": found[0]["lng"]}

    @server.tool()
    def compute_distances(place_ids: list[int], origin_location_id: str | None = None,
                          origin_place_id: int | None = None) -> dict[str, Any]:
        """Walking minutes to places, from a station or area (origin_location_id) or from another place."""
        origin = place_origin(origin_place_id) if origin_place_id else location(origin_location_id or "")
        if not origin:
            raise McpToolError("give a known origin_location_id or origin_place_id")
        out = []
        for pid in place_ids[:10]:
            for row in db.query(PLACE_SQL + " WHERE p.id = ?", (pid,)):
                minutes, method = distance_from(origin, row)
                out.append({"place_id": pid, "walk_min": minutes, "from": origin["name"], "method": method})
        return {"distances": out}

    @server.tool()
    def get_place_details(place_ids: list[int]) -> dict[str, Any]:
        """Public details of places. Contact details are never available."""
        out = []
        for pid in place_ids[:10]:
            out += [public_row(r) for r in db.query(PLACE_SQL + " WHERE p.id = ?", (pid,))]
        return {"places": out}

    @server.tool()
    def check_open(place_ids: list[int]) -> dict[str, Any]:
        """Opening status. The sample data has no opening hours, so the answer is 'unknown'."""
        return {"status": [{"place_id": pid, "open": None, "note": "opening hours not recorded"}
                           for pid in place_ids[:10]]}

    @server.tool()
    def memory_read(client_id: str) -> dict[str, Any]:
        """Saved preferences of a returning traveller who gave consent."""
        rows = db.query("SELECT content FROM user_memory WHERE client_id = ? AND expires_at > ?",
                        (client_id, now()))
        return {"preferences": json.loads(rows[0]["content"]) if rows else {}}

    @server.tool()
    def memory_write(client_id: str, preferences: dict[str, Any], consent: bool) -> dict[str, Any]:
        """Save preferences (allowed keys only). Without consent, anything stored is deleted."""
        if not consent:
            db.execute("DELETE FROM user_memory WHERE client_id = ?", (client_id,))
            return {"saved": False}
        allowed = {}
        if preferences.get("budget") in config.BUDGET_MAX_COST:
            allowed["budget"] = preferences["budget"]
        if preferences.get("veg") is True:
            allowed["veg"] = True
        db.execute("INSERT OR REPLACE INTO user_memory VALUES (?,?,?,?)",
                   (client_id, json.dumps(allowed), now(), db.expiry()))
        return {"saved": True, "preferences": allowed}

    @server.tool()
    def log_data_gap(city: str, area: str, kind: str, query_masked: str) -> dict[str, Any]:
        """Record a request we could not answer, for the data team."""
        db.execute(
            "INSERT INTO data_gaps(city, area, kind, query_masked) VALUES (?,?,?,?) "
            "ON CONFLICT(city, area, kind) DO UPDATE SET count = count + 1",
            (city.lower(), area.lower(), kind.lower(), query_masked[:300]))
        return {"logged": True}

    return server


if __name__ == "__main__":
    build_server(DB()).run("stdio")
