"""Ranking in code (design note, section 5). A small model only judges "vibe" words."""
import json

from . import config
from .llm import LlmClient, LlmError


def score(place: dict, state: dict) -> float:
    w = dict(config.WEIGHTS)
    if state.get("quality") == "good":
        w["rating"] = config.WEIGHT_RATING_WHEN_QUALITY
    if state.get("closer"):
        w["nearness"] = config.WEIGHT_NEARNESS_WHEN_CLOSER
    rating = max(0.0, min(1.0, (place["rating"] - 3.5) / 1.5))
    limit = state.get("max_cost")
    budget = 1.0 if not limit or place["avg_cost_inr"] <= limit else max(0.0, 2 - place["avg_cost_inr"] / limit)
    wanted = set(state.get("features") or [])
    if state.get("budget") == "low":
        wanted.add("budget")
    tags = len(wanted & set(place["tags"])) / len(wanted) if wanted else 1.0
    nearness = 1 - min(place["walk_min"], 25) / 25
    return (w["rating"] * rating + w["budget"] * budget + w["tags"] * tags
            + w["nearness"] * nearness + w["fresh"] * 1.0)


def rank(places: list[dict], state: dict) -> list[dict]:
    for place in places:
        place["score"] = round(score(place, state), 3)
    return sorted(places, key=lambda p: (-p["score"], p["walk_min"]))


RERANK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["fits"],
    "properties": {"fits": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["place_id", "fit"],
        "properties": {"place_id": {"type": "integer"}, "fit": {"type": "number"}}}}},
}


async def rerank(llm: LlmClient, places: list[dict], mood: str) -> tuple[list[dict], int]:
    """Re-order the top 5 on a soft request. It can only score what it is given."""
    top = places[:5]
    rows = [{k: p[k] for k in ("place_id", "type", "tags", "local_tip")} for p in top]
    try:
        out, tokens = await llm.chat_json([
            {"role": "system", "content": "Score 0 to 1 how well each place fits the wish. Use only the data given."},
            {"role": "user", "content": json.dumps({"wish": mood, "places": rows})}], RERANK_SCHEMA)
    except LlmError:
        return places, 0
    fits = {f["place_id"]: max(0.0, min(1.0, f["fit"])) for f in out.get("fits", [])}
    top.sort(key=lambda p: -(0.7 * p["score"] + 0.3 * fits.get(p["place_id"], 0)))
    return top + places[5:], tokens
