"""Turn controller: the fixed steps with stop gates between them. Code owns the order."""
import json
import re
import secrets
import time

from . import agent_loop, config, privacy, ranking, responder, understand
from .db import DB, now
from .llm import LlmClient
from .messages import say
from .tools_client import Tools

REQUEST_FIELDS = {"intent": "find_place", "area_id": None, "area_name": None, "near_id": None,
                  "types": [], "budget": None, "max_cost": None, "quality": None, "features": [],
                  "mood": None, "days": None, "closer": False}
NEVER_RELAX = {"veg"}
PER_DAY = 3


def fresh_request() -> dict:
    return {k: list(v) if isinstance(v, list) else v for k, v in REQUEST_FIELDS.items()}


class Pipeline:
    def __init__(self, db: DB | None = None, llm: LlmClient | None = None):
        self.db = db or DB()
        self.llm = llm or LlmClient()
        self.tools = Tools(self.db)

    # ---------- session and logging ----------
    def load(self, session_id: str | None) -> tuple[str, dict, bool]:
        rows = self.db.query("SELECT trip_state FROM sessions WHERE id = ?", (session_id,)) if session_id else []
        if rows:
            return session_id, json.loads(rows[0]["trip_state"]), False
        return secrets.token_urlsafe(16), dict(fresh_request(), language="en", asked=[]), True

    def history(self, session_id: str) -> list[dict]:
        rows = self.db.query("SELECT role, text_masked FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 6",
                             (session_id,))
        return [{"role": r["role"], "text": r["text_masked"]} for r in reversed(rows)]

    def log(self, session_id, role, text, parsed=None, ids=None, outcome=None, ms=0, tokens=0):
        self.db.execute(
            "INSERT INTO messages(session_id, role, text_masked, parsed, result_ids, outcome, latency_ms, tokens, "
            "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (session_id, role, text, json.dumps(parsed, ensure_ascii=False) if parsed else None,
             json.dumps(ids) if ids else None, outcome, ms, tokens, now()))

    # ---------- step 2: trip memory ----------
    async def merge(self, sid: str, state: dict, form: dict) -> str | None:
        """Change only what the traveller changed. Returns a place name we don't know, if any."""
        area = await self.tools.call(sid, "resolve_location", {"text": form["area"]}) if form["area"] else None
        same_area = bool(area and area["found"] and area["area_id"] == state["area_id"])
        new_search = form["change"] == "new" and (
            (form["area"] and not (same_area and form["near"])) or form["intent"] != state["intent"])
        if new_search:
            state.update(fresh_request(), asked=[])
        state["intent"], state["language"] = form["intent"], form["language"]
        unknown = None
        if area and area["found"]:
            if area["area_id"] != state["area_id"]:
                state["near_id"], state["closer"] = None, False
            state["area_id"] = area["area_id"]
            state["area_name"] = self.db.query("SELECT name FROM locations WHERE id = ?", (area["area_id"],))[0]["name"]
        elif form["area"]:
            unknown = form["area"]
            state["area_id"], state["area_name"] = None, None
        if form["types"]:
            kinds = set(form["types"]) | ({"irani_cafe"} if "cafe" in form["types"] else set())
            state["types"] = sorted(kinds)
        if form["budget"]:
            state["budget"] = form["budget"]
            state["max_cost"] = config.BUDGET_MAX_COST[form["budget"]]
        if form["max_cost"]:
            state["max_cost"] = form["max_cost"]
        for key in ("quality", "mood", "days"):
            if form[key]:
                state[key] = form[key]
        if form["features"]:
            state["features"] = sorted(set(state["features"]) | set(form["features"]))
        if form["near"]:
            near = await self.tools.call(sid, "resolve_location",
                                         {"text": form["near"], "near_area_id": state["area_id"]})
            if near["found"]:
                state["near_id"], state["closer"] = near["location_id"], True
                if not state["area_id"]:
                    state["area_id"], state["area_name"] = near["area_id"], near["name"]
            elif form["near"].lower() != "station":
                unknown = form["near"]
        return unknown

    # ---------- step 3: stop checks ----------
    def missing(self, state: dict) -> str | None:
        if state["intent"] == "plan_trip":
            return "days" if not state["days"] else "budget" if not state["budget"] else None
        return None if state["area_id"] else "area"

    def apply_default(self, state: dict, detail: str) -> str:
        if detail == "area":
            state["area_id"], state["area_name"] = "bandra-west", "Bandra West"
            return "Bandra West"
        if detail == "days":
            state["days"] = 1
            return "1 day"
        state["budget"], state["max_cost"] = "mid", config.BUDGET_MAX_COST["mid"]
        return "a mid-range budget"

    # ---------- step 4: find ----------
    async def search(self, sid: str, state: dict, trace: list) -> tuple[list[dict], str | None]:
        args = {"city": "mumbai", "area_id": state["area_id"], "types": state["types"] or None,
                "max_cost": state["max_cost"], "tags_all": state["features"] or None,
                "near_location_id": state["near_id"]}
        args = {k: v for k, v in args.items() if v is not None}
        places = (await self.tools.call(sid, "search_places", args))["places"]
        trace.append({"step": "4 Find places", "detail": f"search_places({json.dumps(args)}) → {len(places)}"})
        if len(places) >= 2:
            return places, None
        # G5: relax exactly one filter, once, and say so
        relaxed, note = dict(args), None
        soft = [f for f in state["features"] if f not in NEVER_RELAX]
        if soft:
            relaxed["tags_all"] = [f for f in state["features"] if f in NEVER_RELAX]
            note = say("relaxed_features", state["language"], what=", ".join(soft))
        elif state["max_cost"]:
            del relaxed["max_cost"]
            note = say("relaxed_budget", state["language"], limit=state["max_cost"])
        elif state["types"]:
            del relaxed["types"]
            note = say("relaxed_types", state["language"])
        if not note:
            return places, None
        wider = (await self.tools.call(sid, "search_places", relaxed))["places"]
        trace.append({"step": "G5 relax once", "detail": f"search_places({json.dumps(relaxed)}) → {len(wider)}"})
        if len(wider) > len(places):
            return wider, note
        return places, None

    def wanted(self, state: dict) -> str:
        kinds = [t.replace("_", " ") for t in state["types"] if t != "irani_cafe"]
        what = " / ".join(kinds) + "s" if kinds else "places"
        features = " ".join(state["features"])
        where = f" in {state['area_name']}" if state["area_name"] else ""
        return f"{features} {what}".strip() + where

    # ---------- the turn ----------
    async def handle(self, message: str, session_id: str | None = None, client_id: str | None = None,
                     remember: bool = False) -> dict:
        start, trace, tokens = time.perf_counter(), [], 0
        sid, state, is_new = self.load(session_id)
        raw = message.strip()[: config.MAX_MESSAGE_CHARS]
        text = privacy.mask(raw)
        trace.append({"step": "G0 input", "detail": "personal details masked" if text != raw else "ok"})

        def done(reply: str, outcome: str, cards: list | None = None, ids: list | None = None, parsed=None):
            ms = int((time.perf_counter() - start) * 1000)
            self.db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?)",
                            (sid, client_id, json.dumps(state, ensure_ascii=False), now()))
            self.log(sid, "traveller", text, parsed=parsed)
            self.log(sid, "roamini", reply, ids=ids, outcome=outcome, ms=ms, tokens=tokens)
            return {"session_id": sid, "reply": reply, "outcome": outcome, "cards": cards or [],
                    "language": state["language"], "trace": trace, "tokens": tokens, "ms": ms}

        if not text or privacy.looks_like_injection(text):
            return done(say("blocked", understand.detect_language(text, "en")), "blocked")

        # Returning traveller: saved preferences are soft defaults
        if client_id and not remember:
            await self.tools.call(sid, "memory_write", {"client_id": client_id, "preferences": {}, "consent": False})
        if is_new and remember and client_id:
            state["saved"] = (await self.tools.call(sid, "memory_read", {"client_id": client_id}))["preferences"]

        form, used, engine = await understand.understand(self.llm, text, state, self.history(sid))
        tokens += used
        shown = {k: v for k, v in form.items() if v not in (None, [], False)}
        trace.append({"step": "1 Understand", "detail": f"{engine}: {json.dumps(shown, ensure_ascii=False)}"})

        pending = state.get("pending_question")
        if pending:
            state["pending_question"] = None
            form["change"] = "answer"
            # A bare answer ("2 days", "Bandra") belongs to the request we asked about
            if not form["types"] and form["intent"] != "contact_request":
                form["intent"] = state["intent"]
            if pending == "days" and not form["days"] and (n := re.search(r"\d{1,2}", text)):
                form["days"] = int(n.group(0))
        language = state["language"] = form["language"]
        if form["intent"] in ("greeting", "other", "contact_request"):
            key = {"contact_request": "contact"}.get(form["intent"], form["intent"])
            return done(say(key, language), key, parsed=shown)

        if form["city"] and form["city"].strip().lower() not in ("mumbai", "bombay", "मुंबई"):
            await self.tools.call(sid, "log_data_gap",
                                  {"city": form["city"], "area": "-", "kind": form["intent"], "query_masked": text})
            trace.append({"step": "G2 coverage", "detail": f"{form['city']} is not covered"})
            return done(say("not_covered", language, what=form["city"]), "not_covered", parsed=shown)

        unknown = await self.merge(sid, state, form)
        notes = []
        saved = state.get("saved") or {}
        used_prefs = []
        if saved.get("budget") and not state["budget"]:
            state["budget"], state["max_cost"] = saved["budget"], config.BUDGET_MAX_COST[saved["budget"]]
            used_prefs.append(f"{saved['budget']} budget")
        if saved.get("veg") and "veg" not in state["features"]:
            state["features"].append("veg")
            used_prefs.append("vegetarian")
        if used_prefs:
            notes.append(say("memory_used", language, what=", ".join(used_prefs)))
        trace.append({"step": "2 Trip memory", "detail": json.dumps(
            {k: state[k] for k in REQUEST_FIELDS if state[k] not in (None, [], False)}, ensure_ascii=False)})

        if unknown:
            await self.tools.call(sid, "log_data_gap",
                                  {"city": "mumbai", "area": unknown, "kind": "location", "query_masked": text})
            trace.append({"step": "G2 coverage", "detail": f"'{unknown}' is not in our locations"})
            return done(say("not_in_data", language, what=unknown), "not_in_data", parsed=shown)

        while detail := self.missing(state):
            if detail not in state["asked"]:
                state["asked"].append(detail)
                state["pending_question"] = detail
                trace.append({"step": "G3 completeness", "detail": f"{detail} missing → ask once"})
                return done(say(f"ask_{detail}", language), "question", parsed=shown)
            notes.append(say("assumed", language, what=self.apply_default(state, detail)))
        trace.append({"step": "3 Stop checks", "detail": "covered, key details present"})

        if remember and client_id and (form["budget"] or "veg" in form["features"]):
            await self.tools.call(sid, "memory_write", {
                "client_id": client_id, "consent": True,
                "preferences": {"budget": state["budget"], "veg": "veg" in state["features"]}})

        if state["intent"] == "plan_trip":
            return await self.plan_trip(sid, state, trace, notes, done, shown)

        places, relaxed_note, planned = [], None, []
        if form["multi_step"] and self.llm.available:
            planned, used = await agent_loop.run(self.llm, self.tools, sid, text, state, trace)
            tokens += used
        if planned:
            places = (await self.tools.call(sid, "get_place_details", {"place_ids": planned}))["places"]
            trace.append({"step": "5 Rank", "detail": "kept the agent's visiting order"})
            if missing := [f for f in state["features"] if not any(f in p["tags"] for p in places)]:
                notes.append(say("none_list", language, what=", ".join(missing)))
        else:
            places, relaxed_note = await self.search(sid, state, trace)
            if not places:
                await self.tools.call(sid, "log_data_gap", {
                    "city": "mumbai", "area": state["area_name"], "query_masked": text,
                    "kind": " ".join(state["features"] + state["types"]) or "places"})
                trace.append({"step": "G5 results", "detail": "nothing found → fixed reply, gap logged"})
                return done(" ".join([say("not_in_data", language, what=self.wanted(state))] + notes), "not_in_data", parsed=shown)
            places = ranking.rank(places, state)
            if state["mood"] and self.llm.available and state["mood"] not in places[0]["tags"]:
                places, used = await ranking.rerank(self.llm, places, state["mood"])
                tokens += used
            places = places[: config.MAX_RESULTS]
            trace.append({"step": "5 Rank", "detail": ", ".join(f"{p['name']} {p['score']}" for p in places)})
        if relaxed_note:
            notes.insert(0, relaxed_note)

        # G6: re-read each place; drop anything that no longer matches the database
        fresh = (await self.tools.call(sid, "get_place_details",
                                       {"place_ids": [p["place_id"] for p in places]}))["places"]
        known = {p["place_id"]: p for p in fresh}
        places = [p for p in places if p["place_id"] in known
                  and p["avg_cost_inr"] == known[p["place_id"]]["avg_cost_inr"]]
        trace.append({"step": "G6 facts", "detail": f"{len(places)} places match the database"})
        if not places:
            return done(" ".join([say("not_in_data", language, what=self.wanted(state))] + notes), "not_in_data", parsed=shown)

        all_names = [r["name"] for r in self.db.query("SELECT name FROM places")]
        allowed = ["Roamitra", "Roamini"] + [r["name"] for r in self.db.query("SELECT name FROM locations")]
        cards = [card(p) for p in places]
        if planned:  # linked stops: walking time between them is calculated, never guessed
            for previous, place, item in zip(places, places[1:], cards[1:]):
                leg = (await self.tools.call(sid, "compute_distances", {
                    "origin_place_id": previous["place_id"], "place_ids": [place["place_id"]]}))["distances"][0]
                item["from_previous"] = f"~{leg['walk_min']} min walk from {leg['from']} (estimate)"
        reply, used, how = await responder.write(self.llm, places, state, text, all_names, allowed, bool(planned))
        tokens += used
        trace.append({"step": "6–7 Reply and final check", "detail": how})
        state["last_ids"] = [p["place_id"] for p in places]
        return done(" ".join([reply] + notes), "answered", cards=cards,
                    ids=state["last_ids"], parsed=shown)

    async def plan_trip(self, sid, state, trace, notes, done, shown):
        args = {"city": "mumbai", "limit": 10}
        if state["area_id"]:
            args["area_id"] = state["area_id"]
        if state["max_cost"]:
            args["max_cost"] = state["max_cost"]
        if state["features"]:
            args["tags_all"] = state["features"]
        places = (await self.tools.call(sid, "search_places", args))["places"]
        trace.append({"step": "4 Find places", "detail": f"search_places({json.dumps(args)}) → {len(places)}"})
        if not places:
            return done(say("not_in_data", state["language"], what=self.wanted(state)), "not_in_data", parsed=shown)
        days = plan_days(places, state["days"])
        chosen = [p for day in days for p in day]
        covered = len(days)
        cards = [dict(card(p), day=n) for n, day in enumerate(days, 1) for p in day]
        trace.append({"step": "5 Plan", "detail": "one area per day, best rated first"})
        reply = say("trip", state["language"], days=covered)
        if covered < state["days"]:
            notes.append(say("trip_short", state["language"], days=covered))
        return done(" ".join([reply] + notes), "answered", cards=cards,
                    ids=[p["place_id"] for p in chosen], parsed=shown)


def plan_days(places: list[dict], days: int) -> list[list[dict]]:
    """Each day stays in one area, up to PER_DAY places. Fullest days come first."""
    by_area: dict[str, list[dict]] = {}
    for place in sorted(places, key=lambda p: -p["rating"]):
        by_area.setdefault(place["area"], []).append(place)
    chunks = [group[i:i + PER_DAY] for group in by_area.values() for i in range(0, len(group), PER_DAY)]
    return sorted(chunks, key=len, reverse=True)[:days]


def card(p: dict) -> dict:
    """Facts shown to the traveller are printed from the database, never written by the model."""
    estimate = " (estimate)" if p["distance_method"] == "estimate" else ""
    return {"place_id": p["place_id"], "name": p["name"], "area": p["area"],
            "type": responder.type_label(p["type"]), "cost": f"about ₹{p['avg_cost_inr']:,} per person",
            "walk": f"~{p['walk_min']} min walk from {p['walk_from']}{estimate}",
            "best_time": p["best_time"] or "not recorded yet", "tip": p["local_tip"],
            "rating": p["rating"], "tags": p["tags"]}
