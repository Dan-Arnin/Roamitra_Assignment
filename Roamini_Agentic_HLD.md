# Roamini — Agentic chat system, high-level design (v2)

*As of 2026-12-14 · Supersedes [Roamini_Chat_HLD.md](Roamini_Chat_HLD.md)*

## 1. Summary

Roamini runs as a **semi-deterministic agent**. Code drives a fixed sequence of stages with a **stop gate** between each. Inside one stage, an **orchestrator agent** works in a bounded **tool loop**. Every fact comes from tools on Roamitra's **MCP server**; the model never supplies one from memory.

- **Deterministic where facts matter.** Distances, prices, opening hours, coverage and validation are computed in code, from Roamitra's data and coordinates.
- **Agentic where language matters.** Understanding the traveller, choosing which tools to call for an unusual request, judging "vibe" relevance, and writing the reply.
- **MCP for tools, A2A for outside agents.** Tools sit behind one MCP server, so they don't depend on the model provider. A2A is reserved for agents run by partners, not for Roamini's own internal parts.
- **Works for a new city on day one.** All distances come from latitude/longitude and a geocoder, never from what the model knows about a city. A city we don't cover is caught by a gate before any search runs.

### Design principles

1. The model may *choose and phrase*; only code and data may *assert facts*.
2. Every loop has a step limit, a cost cap and a timeout. Every stage has a gate that can stop the turn with an honest reply.
3. Deterministic checks first; a model is used only as a judge for the parts code cannot judge (taste, mood).
4. Simple requests take a deterministic fast path; the agent loop is for requests that need it.
5. One concern per component, all behind interfaces (`LlmClient`, MCP tools), so any part can be swapped.

## 2. Roles: your proposal mapped to this design

| Proposed role | Implemented as | Model calls | Why this form |
|---|---|---|---|
| Orchestrator agent | **Turn Controller** (code state machine) + **Orchestrator** (model, bounded tool loop) | 0–2 per turn | Code owns order and gates; the model plans tool calls only when the fast path can't handle the request. |
| Customer request processor + filtering helper | **Understander** (model → JSON) + **Normalizer** (code) | 1 | Model reads intent and Hinglish; code maps "sasta" → `budget: low`, area aliases → canonical IDs. |
| Research agent + helper | **Curation agent** (offline, human-reviewed) | Offline only | Live web research would bring unverified places into answers. Offline, it turns data gaps into reviewed rows. |
| Relevance agent | **Relevance stage**: deterministic constraint check + score, then a small-model reranker | 0–1 | Hard constraints are checked exactly; the model judges only "good café", "aesthetic", "quiet". |
| Validator model | **Grounding validator** (code) + LLM judge in offline evaluation | 0 online | One model checking another tends to repeat the same mistake. Code checks every ID, number and time against the database. |
| Tools: text2sql, location/distance | **MCP tools**: `search_places` (typed), `resolve_location`, `compute_distances`, … | — | A typed search tool is as flexible for this data and cannot invent columns or run unsafe SQL. |
| Episodic memory + sessions in DB | **Memory service**: working, episodic and session tables in MySQL | 0–1 (summary at session end) | Working memory is structured trip details; episodic memory is consented, PII-free preferences. |

## 3. Architecture

```mermaid
flowchart TB
    subgraph Client["Website (Bootstrap + vanilla JS)"]
        UI["Chat widget"]
    end

    subgraph PHP["PHP backend (existing)"]
        API["Chat API<br/>POST /api/chat<br/>auth, rate limit, session"]
    end

    subgraph AgentSvc["Agent service"]
        PG["Privacy guard<br/>(code)"]
        TC["Turn Controller<br/>state machine + gates (code)"]
        U["Understander<br/>(model)"]
        N["Normalizer<br/>(code)"]
        O["Orchestrator<br/>bounded tool loop (model)"]
        R["Relevance<br/>constraints + score (code)<br/>rerank (small model)"]
        V["Grounding validator<br/>(code)"]
        W["Responder<br/>(model)"]
        GW["LlmClient gateway<br/>provider adapters"]
        MC["MCP client"]
    end

    subgraph MCP["Roamini MCP server"]
        T1["resolve_location"]
        T2["check_coverage"]
        T3["search_places"]
        T4["compute_distances"]
        T5["nearest_stations"]
        T6["get_place_details"]
        T7["check_open"]
        T8["memory_read / memory_write"]
        T9["log_data_gap"]
    end

    subgraph Data["MySQL 8"]
        D1[("places + locations<br/>(lat/lng, POINT index)")]
        D2[("sessions + messages<br/>tool_calls")]
        D3[("user_memory<br/>(episodic)")]
        D4[("data_gaps<br/>place_candidates")]
    end

    GEO["Geocoder<br/>(OpenStreetMap Nominatim, cached)"]
    LLM["Hosted model API<br/>(any provider)"]

    subgraph Offline["Offline jobs"]
        CUR["Curation agent<br/>+ human review"]
        EVAL["Eval harness<br/>LLM-as-judge"]
    end

    UI <--> API
    API <--> PG
    PG --> TC
    TC --> U --> N --> TC
    TC --> O
    O <--> MC
    TC --> R --> V --> W --> TC
    U & O & R & W <--> GW <--> LLM
    MC <--> MCP
    T1 --> GEO
    T1 & T2 & T3 & T4 & T5 & T6 & T7 --> D1
    T8 --> D3
    T9 --> D4
    TC --> D2
    D4 --> CUR --> D1
    D2 --> EVAL
```

**How to read it.** The PHP backend stays the front door (auth, sessions, rate limits). The agent service runs each turn. It reaches data only through MCP tools and reaches the model only through the `LlmClient` gateway. Offline jobs turn logged gaps into reviewed data and logged turns into evaluation scores.

### Deployment choice

| Option | Agent service | MCP server | Trade-off |
|---|---|---|---|
| **A (recommended)** | Small Python service (FastAPI) next to PHP | Python, official MCP SDK, Streamable HTTP on the private network | Most mature MCP and LLM SDKs; one extra process on the same box. |
| B | Inside PHP | PHP MCP SDK | One language, but thinner tooling for agent loops and MCP clients. |

Either way, the MCP server listens only on the private network and requires a service token.

## 4. MCP server: tool catalogue

Every tool is read-only for the chat path except `memory_write` and `log_data_gap`. **No tool returns host, rental or place contact details.** Every result carries IDs, so the validator can trace each fact back to a row.

| Tool | Called by | Input | Output | Deterministic logic |
|---|---|---|---|---|
| `check_coverage` | Code (gate G2) | `city` | `{covered, place_count, areas[]}` | Lookup in `cities`. |
| `resolve_location` | Model or code | `text`, `city_hint?` | `{location_id?, name, kind: station\|area\|landmark, lat, lng, city, confidence, source: db\|geocoder}` | 1) Our `locations` table with aliases (English, Hindi, Hinglish spellings). 2) Fallback: geocoder, cached, bounded to the city. 3) Below 0.6 confidence → returns `ambiguous` with candidates. |
| `nearest_stations` | Model or code | `lat`, `lng`, `k=2` | `[{station_id, name, line, meters}]` | Distance on the sphere against the `locations` rows where `kind = station`. |
| `search_places` | Model or code | `city`, `area_ids?`, `near?{lat,lng,radius_m}`, `types[]`, `max_cost?`, `min_rating?`, `tags_any[]`, `tags_all[]`, `open_at?`, `sort`, `limit≤10` | `[{place_id, name, area, type, avg_cost_inr, rating, tags, lat, lng}]` | Code builds parameterised SQL. Radius filter uses `ST_Distance_Sphere` on a spatial index. Unknown enum values are rejected, not guessed. |
| `compute_distances` | Code (after search) | `origin{lat,lng}`, `place_ids[]`, `mode=walk` | `[{place_id, meters, walk_min, method, approx}]` | Haversine × 1.3 street-detour factor ÷ 80 m/min. `method = haversine`, `approx = true`. Later: self-hosted OSRM foot routing (`method = route`, `approx = false`). |
| `get_place_details` | Code (before reply) | `place_ids[]` | Full public fields: `best_time`, `open_hours`, `local_tip`, `cost_min/max`, `verified_at` | Rows older than the freshness limit are flagged `stale`. |
| `check_open` | Code or model | `place_ids[]`, `at` (ISO time) | `[{place_id, open, closes_at}]` | Evaluates `open_hours` JSON in the city's time zone. |
| `memory_read` | Code (session start) | `user_id` | `{preferences{}, recent_trips[]}` | Only consented, non-expired rows. |
| `memory_write` | Code (session end) | `user_id`, `items[]` | `{saved}` | Runs the PII scrubber again; rejects free-text contact patterns. |
| `log_data_gap` | Code (gate G5) | `city`, `area`, `type`, `query_masked` | `{gap_id}` | Feeds the curation queue. |

### Distance and location: how a new city works

1. Each city row in `cities` has a bounding box, a time zone and a `covered` flag.
2. Each place has `lat` and `lng`. Stations, areas and landmarks are rows in `locations` with coordinates and aliases.
3. "Closer to the station" → `resolve_location("station", city_hint)` picks the station nearest the current area (`nearest_stations`) → `search_places(near=…)` → `compute_distances`.
4. A landmark we don't hold ("near Phoenix mall") → geocoder fallback, limited to the city's bounding box, cached in `geocode_cache`. The public Nominatim service allows at most 1 request per second and requires caching ([usage policy](https://operations.osmfoundation.org/policies/nominatim/)).
5. Walk times are shown as "about N min walk". The model never writes a distance; the reply card prints `walk_min` from the tool.

Adding a city therefore needs only data: one `cities` row, its stations in `locations`, and its places with coordinates. No code changes, and the model needs no knowledge of the city.

## 5. Turn flow and stop gates

```mermaid
stateDiagram-v2
    [*] --> Received
    Received --> Understood: G0 input ok (PII masked, size ok)
    Received --> SafeReply: G0 fails (abuse, injection)
    Understood --> Merged: G1 JSON valid
    Understood --> AskRephrase: G1 fails after 1 retry
    Merged --> AskQuestion: G3 key detail missing
    Merged --> HonestMiss: G2 city not covered
    Merged --> Retrieving: G2 + G3 pass
    Retrieving --> HonestMiss: G5 zero rows after 1 relaxation
    Retrieving --> Ranking: G4 loop within budget and rows found
    Retrieving --> HonestMiss: G4 budget exhausted
    Ranking --> Validating: G7 at least 1 row above threshold
    Ranking --> HonestMiss: G7 nothing relevant
    Validating --> Composing: G6 all facts trace to rows
    Composing --> AnswerSent: G8 grounding + G9 privacy pass
    Composing --> TemplateReply: G8 fails after 1 retry
    AskQuestion --> Received: traveller answers
    AskRephrase --> Received: traveller rephrases
    HonestMiss --> Received: next message
    TemplateReply --> Received: next message
    AnswerSent --> Received: follow-up, trip state kept
    SafeReply --> Received: next message
```

### Gate table

| Gate | Where | Check (deterministic unless noted) | On fail |
|---|---|---|---|
| **G0 Input** | Before any model call | Mask names, phones, emails; length ≤ 1,000 chars; rate limit; known injection patterns | Safe reply; nothing sent to the model |
| **G1 Understanding** | After Understander | Output matches the JSON schema; enums valid; language detected | Retry once with the schema error; then ask the traveller to rephrase |
| **G2 Coverage** | After merge | `check_coverage(city).covered` | Honest "we don't cover X yet"; log gap |
| **G3 Completeness** | After merge | Required details for the intent present (`find_place`: city + area or location; `plan_trip`: days + budget) | One short question in the traveller's language; saved as `pending_question`; asked at most once per detail, then a stated default |
| **G4 Loop budget** | During the tool loop | ≤ 4 model steps, ≤ 6 tool calls, ≤ 6k tokens, ≤ 8 s | Stop; answer with what is verified, or an honest miss |
| **G5 Results** | After retrieval | ≥ 1 row; if < 2, relax one filter once (radius ×2, or the nearby area) and say so | Honest miss; `log_data_gap` |
| **G6 Facts** | Before composing | Every `place_id` exists; cost ≤ budget; distance ≤ limit; open at the requested time; not `stale` | Drop the failing row; if none left → honest miss |
| **G7 Relevance** | After ranking | Combined score ≥ threshold (small model judges taste only) | Drop below-threshold rows; none left → honest miss |
| **G8 Grounding** | After Responder | Every place name in the text ∈ given rows; text has no ₹ figures, times or distances (cards carry them) | Retry once with the violation; then template reply from rows |
| **G9 Output privacy** | Before sending | No phone, email or URL patterns; no contact fields | Strip and log |

## 6. The bounded agent loop (loop engineering)

### Fast path and agent path

The Turn Controller picks the route after G3:

- **Fast path (no planning call).** Intent is `find_place`, the area or location resolves cleanly, and the filters map directly. Code calls `resolve_location → search_places → compute_distances → get_place_details`. Expected for most turns.
- **Agent path (Orchestrator loop).** Used for ambiguous locations, compound requests ("a café, then dinner near the sea"), or when the fast path returns fewer than 2 rows. The model sees the trip state and the tool schemas and picks the calls.

### Loop rules

1. **Plan → act → observe**, at most 4 model steps and 6 tool calls.
2. Each tool result is returned with IDs; the model may reference only those IDs.
3. A tool error is fed back to the model once, in plain words ("unknown type 'rooftop'; valid types: …"). A second error ends the loop.
4. Termination: the model returns `{done: true, candidate_ids: […]}`, or a budget limit hits (G4).
5. Every step is written to `tool_calls` (tool, arguments, latency, row count, error) for debugging and evaluation.
6. The model has no tool that writes places or reads contacts, so even a confused loop cannot cause harm.

## 7. Relevance and validation

**Score (code).** After the hard filters:

```
score = 0.30·rating_norm + 0.25·budget_fit + 0.20·tag_match + 0.20·proximity + 0.05·freshness
```

Weights live in config. A refinement shifts weights: "closer to the station" raises `proximity` to 0.45.

**Rerank (small model, optional).** Only the top 5 rows, with only the soft request ("good café", "quiet", "aesthetic"). It returns `{place_id, fit: 0–1, reason}`. Final order = 0.7 × code score + 0.3 × fit. The reranker cannot add rows, only score the ones it is given.

**Grounding validator (code).** Compares the reply against the rows:
- Place names: fuzzy match each capitalised phrase against the given names, plus a denylist of known place names not in the result set.
- Numbers, times and distances: none may appear in the model's text. They are printed on the cards from the database.
- Language: the reply matches the detected language (English, Hindi or Hinglish).

**Offline judge.** An LLM judge scores a sample of logged turns for helpfulness and relevance in the eval harness (section 11). It never blocks a live reply.

## 8. Memory

| Layer | What it holds | Stored in | Lifetime | Used for |
|---|---|---|---|---|
| **Working memory** | Trip details (city, area, location, types, budget, quality, mood, days, language, `pending_question`), `last_results` | `sessions.trip_state` (JSON) | Session | Follow-ups: a refinement changes only the named details |
| **Session history** | Masked messages, parsed intent, result IDs | `messages`, `tool_calls` | 90 days | Context window (last 6 turns), debugging, evaluation, fine-tuning data |
| **Episodic memory** | Consented preferences and short trip summaries ("vegetarian", "prefers budget cafés", "visited Bandra in Dec 2026") | `user_memory` | Until the user deletes it, or 12 months | Soft defaults at session start; never overrides what the traveller says now |
| **Facts** | Places, locations, tips | `places`, `locations` | Permanent, versioned | The only source of facts in replies |

**Episodic write.** At session end, a small model summarises preferences into a fixed schema. The PII scrubber runs again, and `memory_write` stores only the allowed keys.

**Episodic read.** At session start, `memory_read` loads preferences into the trip state marked `source: memory`. A detail the traveller states in the current session replaces it.

## 9. Data model (MySQL 8)

| Table | Key fields | Notes |
|---|---|---|
| `cities` | `id`, `name`, `covered`, `bbox`, `timezone` | Coverage gate and geocoder bounds |
| `locations` | `id`, `city_id`, `kind` (station / area / landmark), `name`, `aliases` (JSON), `lat`, `lng`, `geo POINT SRID 4326` | Stations, areas and landmarks with Hindi and Hinglish aliases |
| `places` | `id`, `city_id`, `area_id`, `name`, `type`, `cost_min`, `cost_max`, `avg_cost_inr`, `rating`, `tags` (JSON), `best_time`, `open_hours` (JSON), `local_tip`, `lat`, `lng`, `geo POINT`, `verified_at`, `source`, `version` | Spatial index on `geo`; `walk_min` is computed, not stored |
| `place_contacts` | `place_id`, `phone`, `email`, `owner` | No MCP tool reads this table |
| `geocode_cache` | `query_norm`, `city_id`, `lat`, `lng`, `confidence`, `fetched_at` | Respects geocoder rate limits |
| `sessions` | `id`, `user_id?`, `language`, `trip_state` (JSON), `last_results` (JSON), `updated_at` | Working memory |
| `messages` | `id`, `session_id`, `role`, `text_masked`, `parsed_intent` (JSON), `result_ids`, `gate_outcome`, `feedback`, `latency_ms`, `tokens`, `cost` | History and evaluation dataset |
| `tool_calls` | `id`, `message_id`, `step`, `tool`, `args` (JSON), `row_count`, `error`, `latency_ms` | Loop tracing |
| `user_memory` | `id`, `user_id`, `kind` (preference / trip_summary), `content` (JSON), `consent_at`, `expires_at` | Episodic memory |
| `data_gaps` | `id`, `city_id`, `area`, `type`, `query_masked`, `count`, `status` | What travellers asked for that we lack |
| `place_candidates` | `id`, `gap_id`, `draft` (JSON), `evidence_urls`, `review_status`, `reviewer` | Curation agent output; becomes a `places` row only after human approval |

**Trip state example (after turn 2 of the Bandra conversation)**

```json
{
  "intent": "find_place",
  "city": "mumbai",
  "area_id": "bandra-west",
  "near": {"location_id": "stn-bandra", "lat": 19.0544, "lng": 72.8402, "source": "db"},
  "types": ["cafe", "irani_cafe"],
  "budget": "low", "max_cost": 300,
  "quality": "good", "mood": null, "days": null,
  "language": "en",
  "pending_question": null,
  "weights_override": {"proximity": 0.45}
}
```

*(The station coordinates above are illustrative.)*

## 10. Worked examples

### Turn 1 — "Cheap food in Bandra but a good café." (fast path)

```mermaid
sequenceDiagram
    participant T as Traveller
    participant API as Chat API (PHP)
    participant TC as Turn Controller
    participant U as Understander (model)
    participant M as MCP tools
    participant R as Relevance + Validator
    participant W as Responder (model)

    T->>API: "Cheap food in Bandra but a good café."
    API->>TC: masked text, session s_42
    TC->>U: text + empty trip state
    U-->>TC: {intent: find_place, area: Bandra West, types: [cafe], budget: low, quality: good, lang: en}
    Note over TC: G1 ok → merge → G2 Mumbai covered → G3 complete → fast path
    TC->>M: resolve_location("Bandra", mumbai)
    M-->>TC: area bandra-west (lat, lng)
    TC->>M: search_places(area=bandra-west, types=[cafe, irani_cafe], max_cost=300)
    M-->>TC: ids 1, 3, 6
    TC->>M: compute_distances(station, [1,3,6]) + get_place_details([1,3,6])
    M-->>TC: walk_min, best_time, local_tip
    TC->>R: score + rerank("good café")
    R-->>TC: order 1, 6, 3 (G6, G7 pass)
    TC->>W: rows 1, 6, 3 + language en
    W-->>TC: reply text referencing ids
    Note over TC: G8 grounding ok → G9 privacy ok → save state
    TC-->>API: reply + 3 cards (cost, walk, best time, tip from DB)
    API-->>T: Sea Breeze Cafe, Station Side Irani Cafe, Chapel Lane Chai House
```

Model calls: Understander, reranker (small), Responder = 3.

### Turn 2 — "Something closer to the station."

1. Understander returns `{op: refine, near: "station"}`. G1 passes.
2. Merge: only `near` and `weights_override.proximity` change; `types`, `budget` and `quality` are kept.
3. Fast path: `nearest_stations(bandra-west)` → Bandra station → `search_places(near={lat,lng}, radius_m=800, types, max_cost)` → `compute_distances`.
4. Ranking: Station Side Irani Cafe (2 min) first, then Sea Breeze Cafe (6 min). Hill Road Momos (4 min) is street food, so it is excluded by `types`.
5. Validation, reply, save, as in turn 1.

### Hinglish — "Bandra mein sasta aur accha khana kahan milega?"

Understander returns `language: hinglish`. The Normalizer maps "sasta" → `budget: low` and "accha" → `quality: good` using its alias table. The Responder is told to reply in Hinglish; the cards stay the same.

### Not in our data — "Best rooftop bar in Lower Parel?"

G2 passes (Mumbai is covered). `search_places(area=lower-parel, types=[bar], tags_any=[rooftop])` → 0 rows. One relaxation (drop the `rooftop` tag) → still 0. G5 fails → template: "I don't have rooftop bars in Lower Parel in Roamitra's list yet." `log_data_gap` records it. No model is asked to fill the gap.

### New city — "Cafés near Koramangala, Bengaluru"

`check_coverage(bengaluru)` → `covered: false` → G2 stops the turn with an honest reply, and the gap is logged. Once Bengaluru is added as data, the same flow works with no code change: `resolve_location("Koramangala")` comes from `locations`, or from the geocoder if missing, and distances come from coordinates.

### Ambiguous request — agent path

"Somewhere quiet to work near the sea, then cheap dinner nearby." The fast path can't map two linked stops, so the Orchestrator loop runs:
1. `resolve_location("sea", city=mumbai)` → `ambiguous` with candidates (Carter Road, Bandstand) → the model picks the one in the current area.
2. `search_places(near=…, types=[cafe], tags_any=[quiet, wifi])`.
3. `search_places(near=<first result>, types=[restaurant, street_food], max_cost=300)`.
4. Returns `done` with candidate IDs; Relevance, Validation and Responder run as usual.

## 11. Offline jobs

**Curation agent (research).** Reads `data_gaps` ordered by `count`. Drafts candidate places from web sources, with evidence URLs, into `place_candidates`. A person reviews each one: approve, edit or reject. Only approved rows reach `places`, so no web content reaches travellers unchecked.

**Eval harness.** A fixed set of about 50 conversations, including the five from the brief. It runs on every prompt, model or weight change. Metrics:

| Metric | Target |
|---|---|
| Grounding failures (live G8 fails) | < 1% of turns |
| Constraint violations reaching the traveller | 0 |
| Correct "not in data" on gap cases | 100% |
| Follow-up keeps prior details | ≥ 95% |
| Median latency, fast path | < 3 s |
| Median latency, agent path | < 8 s |

An LLM judge scores helpfulness and tone on a sample; a person reviews disagreements.

## 12. Privacy and security

- **To the model:** masked text only; no names, phones or emails (G0). Place data is passed inside clearly delimited data blocks. Text in `local_tip` and other free-text fields is treated as data, never instructions, which guards against prompt injection through host-written content.
- **From the model:** G9 strips contact patterns. No MCP tool can read `place_contacts`.
- **MCP server:** private network only; service token; tools are read-only for chat, except memory and gap logging. Every call is logged.
- **Memory:** episodic memory needs explicit consent, has an expiry, and can be deleted by the user.

## 13. Where A2A fits

A2A is not used between Roamini's own components. All of them run in one service and share one state machine, so a cross-agent protocol would add hops without benefit. It becomes useful at the edges:

- **Inbound:** publish an A2A *Agent Card* so partner apps (airlines, hotel apps) can ask Roamini for local recommendations.
- **Outbound:** delegate to partner agents for things Roamitra doesn't own, such as live booking or availability.
- **Internal, later:** if itinerary planning grows into its own team and service, it can become a separate A2A agent the orchestrator delegates to.

## 14. Model choice, swapping and cost drivers

- `LlmClient` has adapters per provider; prompts and JSON schemas are versioned files.
- Per-role model tiers: a small, fast model for Understander, reranker and memory summary; a mid-tier model for Orchestrator and Responder.
- Per turn: 3 model calls on the fast path, up to 6 on the agent path. Main levers: fast-path share, prompt caching of the static system prompt and tool schemas, and the 24-hour Understander cache for repeated queries.
- Geocoder: free with caching at this volume. MySQL spatial queries need no extra service.

## 15. Open questions

- [ ] Python agent service (option A) or all-PHP (option B)?
- [ ] Which provider and model tiers? Price the per-turn token volume once chosen.
- [ ] Hindi in Devanagari: reply in Devanagari, or Hinglish?
- [ ] Who fills `open_hours` and `best_time` for new places: field team, hosts, or both?
- [ ] Consent wording and retention period for episodic memory.
- [ ] When to replace haversine walk estimates with self-hosted OSRM routing.

## References

- [Model Context Protocol — specification and SDKs](https://modelcontextprotocol.io)
- [Agent2Agent (A2A) protocol](https://a2a-protocol.org)
- [Anthropic — Building effective agents (workflows vs agents)](https://www.anthropic.com/engineering/building-effective-agents)
- [MySQL 8 spatial functions — `ST_Distance_Sphere`](https://dev.mysql.com/doc/refman/8.0/en/spatial-convenience-functions.html)
- [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)
- [OSRM routing engine](https://project-osrm.org)
