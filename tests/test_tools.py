import asyncio

import pytest

from roamini.db import DB
from roamini.tools_client import ToolError, Tools


@pytest.fixture()
def tools():
    return Tools(DB(":memory:"))


def call(tools, name, **args):
    return asyncio.run(tools.call("test", name, args))


def test_cheap_cafes_in_bandra(tools):
    places = call(tools, "search_places", area_id="bandra-west", types=["cafe", "irani_cafe"], max_cost=300)["places"]
    assert {p["name"] for p in places} == {"Sea Breeze Cafe", "Chapel Lane Chai House", "Station Side Irani Cafe"}


def test_station_means_nearest_station(tools):
    found = call(tools, "resolve_location", text="station", near_area_id="bandra-west")
    assert found["location_id"] == "stn-bandra"


def test_walk_times_use_listed_value_or_estimate(tools):
    out = call(tools, "compute_distances", origin_location_id="stn-bandra", place_ids=[6, 5])["distances"]
    assert out[0] == {"place_id": 6, "walk_min": 2, "from": "Bandra station", "method": "listed"}
    assert out[1]["method"] == "estimate"


def test_unknown_type_is_rejected(tools):
    with pytest.raises(ToolError, match="valid types"):
        call(tools, "search_places", types=["rooftop"])


def test_no_tool_output_has_contacts(tools):
    tools.db.execute("INSERT INTO place_contacts VALUES (1, '9999999999', 'owner@example.com', 'Owner')")
    text = str(call(tools, "get_place_details", place_ids=[1]))
    assert "9999999999" not in text and "owner@" not in text


def test_contacts_are_not_readable_by_any_tool(tools):
    names = {s["function"]["name"] for s in asyncio.run(tools.schemas())}
    assert not any("contact" in n for n in names)


def test_next_stop_can_be_searched_near_a_place(tools):
    out = call(tools, "search_places", area_id="bandra-west", near_place_id=1)["places"]
    assert 1 not in [p["place_id"] for p in out]
    assert all(p["walk_from"] == "Sea Breeze Cafe" and p["distance_method"] == "estimate" for p in out)


def test_unknown_origin_is_rejected(tools):
    with pytest.raises(ToolError, match="near_place_id"):
        call(tools, "search_places", near_location_id="2")
