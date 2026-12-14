# Roamini — Design note

**AI Architect Assignment · Dharshan AN · December 2026**

## Part A — How Roamini works

### 1. The idea in brief

Roamini only recommends places that Roamitra knows. The AI model does two language jobs: it reads what the traveller wants and writes a friendly reply. Everything factual (which places, prices, walking times, opening hours) comes from Roamitra's own database, through a small set of tools that our code controls. Between steps, **stop checks** decide whether Roamini can answer. If a key detail is missing, it asks one short question; if we have no data, it says so honestly instead of guessing.

Most messages follow a fixed 7-step path (figure 1), so cost and behaviour are predictable. For unusual requests (say, "a quiet café, then cheap dinner nearby"), the AI may choose which tools to call itself. That freedom is capped at 4 steps, 6 tool calls and 8 seconds.

![Figure 1 — Roamini architecture](architecture.svg)

*Figure 1. One message passes through 7 steps. Only steps 1 and 6 use the AI model; data is reached only through the tool server.*

### 2. Working out what the traveller wants

Step 1 sends the masked message and the saved trip details to the AI model. The model must answer in a fixed form (JSON), not free text. It fills in **area or nearby landmark, type, budget, quality, mood, number of days, language** (English, Hindi or Hinglish) and **change** (`new` request, `refine` of the last one, or `answer` to our question). For "Cheap food in Bandra but a good café":

`{area: "Bandra West", type: "café", budget: "low", quality: "good", mood: null, language: "en", change: "new"}`

Our code then turns words into exact values from a word list: "Bandra" → the Bandra West area; "cheap" or "sasta" → at most ₹300 per person; "good" or "accha" → favour higher ratings. Because the model only fills a form, a wrong guess is caught by the form's rules, and the model is asked once to fix it.

### 3. What data to collect, and how to store it

Everything lives in **MySQL**, which works natively with PHP and can calculate distances from map coordinates. I extended the sample table so that answers work in any city without the AI knowing the city:

| Data | Fields | Why |
|---|---|---|
| **Places** | name, area, type, cost range and average (₹), rating, tags, **best time**, **opening hours**, local tip, **latitude/longitude**, last verified date, source | Every fact in a reply comes from here. Walking time is calculated from coordinates, not typed by hand. |
| **Locations** | stations, areas and landmarks, with coordinates and alternative spellings (Hindi, Hinglish) | "Near the station" becomes a point on the map. |
| **Contacts** | phone, email, owner for places, hosts, rentals | Kept in a separate table that no chat tool can read. |
| **Sessions and memory** | saved trip details per chat; preferences of returning travellers (with consent) | Follow-ups and personalisation. |
| **Logs** | masked messages, what the AI understood, tools called, results shown, feedback, requests we couldn't answer | Debugging, testing, and the data for our own model (Part C). |

Hosts and rentals use the same pattern: public details in one table, contacts in another.

### 4. Searching: how the AI and our code share the work

The agent reaches data only through a **tool server** built on **MCP** (Model Context Protocol). MCP is an open standard for connecting tools to AI models: if we switch AI provider, the tools stay as they are.

| AI model does | Our code does (as MCP tools) |
|---|---|
| Reads the request in any language | Turns words into filters (area, ₹ limit) |
| Picks tools for unusual requests (capped loop) | Searches places: `search_places` with typed filters |
| Judges "vibe" on the top 5 (see §5) | Finds coordinates: our locations table, then OpenStreetMap (free, cached) for unknown landmarks |
| Writes the reply from the rows it is given | Walking time: straight-line distance × 1.3 for streets ÷ 80 m per minute, shown as "about N min" |
| | Ranks, checks facts, opening hours |

I deliberately avoided letting the AI write database queries (text-to-SQL). With a fixed search tool, the AI only fills in filters, so it cannot invent columns or run unsafe queries. Later, Roamini can work with partner companies' AI agents (for bookings, say) using the open **A2A** (agent-to-agent) standard; it isn't needed inside Roamini itself.

### 5. Ranking

First, hard filters remove anything that breaks the request: wrong area or type, over budget, too far, or closed at the asked time. The rest are scored in code:

**score = 0.30 × rating + 0.25 × budget fit + 0.20 × tag match + 0.20 × nearness + 0.05 × recently verified**

The weights sit in a settings file, so "closer to the station" simply raises nearness to 0.45. A small, cheap AI model may then re-order the top 5 on taste words ("good café", "quiet") that code can't judge. It can only score the places it is given, never add one. If fewer than 2 places remain, Roamini relaxes one filter once (for example, a wider radius) and says so.

### 6. Remembering the conversation

Each chat keeps **trip details** in the database (area, type, budget, mood, language, last results). A follow-up is marked `refine`, and code changes only the fields the traveller mentioned; the rest stay. The AI also sees the last 6 messages for context. For returning travellers who agree to it, a short preference summary ("vegetarian, prefers budget cafés") is saved and used as a default. Anything they say in the current chat overrides it.

### 7. Asking a short question

Each type of request lists its must-have details: *find a place* needs an area or landmark; *plan a trip* needs number of days and budget. If one is missing, Roamini asks **one** short question in the traveller's language and waits ("How many days are you in Mumbai?"). It asks about each detail only once. If the traveller skips it, a sensible default is used and stated ("I've assumed a mid-range budget").

### 8. Not making up places, prices or timings

- **No data, no AI.** If the search finds nothing, the AI is not called. A fixed reply says we don't have it yet, and the gap is logged for the data team.
- **The AI sees only what was found**, with an ID for each place, and must refer to places by ID.
- **Facts are printed from the database.** Prices, walking times, best times and opening hours appear on place cards filled by code; the AI's sentences are not allowed to contain them.
- **A final check in code** confirms every place name in the reply is one that was found. If not, the AI gets one retry, then Roamini falls back to a plain reply built straight from the data.
- **Privacy:** names, phones and emails are masked before anything reaches the AI, and no tool can read contact details.

### 9. The Bandra café conversation, step by step

**Message 1 — "Cheap food in Bandra but a good café."**

1. PHP receives the message, finds no personal details, and passes it on with the chat ID.
2. **Understand (AI):** `{area: Bandra West, type: café, budget: low, quality: good, language: en, change: new}`.
3. **Memory:** these details are saved for this chat.
4. **Stop checks:** Mumbai is covered; an area is given → no question needed.
5. **Find:** `search_places(area = Bandra West, type = café or Irani café, max ₹300)` → Sea Breeze Cafe, Station Side Irani Cafe, Chapel Lane Chai House. Pali Corner Bistro (₹550) is over budget.
6. **Rank and verify:** ratings 4.4, 4.2 and 4.1 put Sea Breeze first; all are open and within budget.
7. **Write (AI):** a short reply in English, naming only those three places.
8. **Final check** passes; the traveller sees the reply and three cards:

| Place | Area | Rough cost | Best time | Local tip |
|---|---|---|---|---|
| Sea Breeze Cafe | Bandra West, ~6 min from Bandra station | ₹250 | not recorded yet | Cold coffee and bun maska are the best value |
| Station Side Irani Cafe | Bandra West, ~2 min | ₹180 | before 10 am | Kheema pav before 10 am |
| Chapel Lane Chai House | Bandra West, ~9 min | ₹150 | before 4 pm | Busy with students after 4 pm |

*Best time is a new field. For the sample data I filled it from the tips; where we have nothing, the card says so rather than guessing.*

**Message 2 — "Something closer to the station."**

1. **Understand (AI):** `{change: refine, near: station}`.
2. **Memory:** only the location changes; café, low budget and good quality are kept.
3. **Find:** the nearest station to Bandra West is Bandra; search around it, then calculate walking times.
4. **Rank:** nearness now counts most → Station Side Irani Cafe (2 min), Sea Breeze Cafe (6 min), Chapel Lane Chai House (9 min). Hill Road Momos (4 min) is street food, not a café, so it stays out.
5. Reply, final check and save, as before.

**Hinglish — "Bandra mein sasta aur accha khana kahan milega?"** The AI marks the language as Hinglish. Code maps "sasta" to low budget and "khana" to any food type. Hill Road Momos, Station Side Irani Cafe and Sea Breeze Cafe are found, and the reply comes back in Hinglish ("Bandra West mein yeh teen jagah try karo…"). The cards are the same.

**Not in our data — "Best rooftop bar in Lower Parel?"** The search returns nothing, and still nothing after relaxing the rooftop filter. No AI is called: "I don't have rooftop bars in Lower Parel in Roamitra's list yet, so I won't guess. Want me to note it for our team?" The request is logged as a data gap.

### 10. Tech stack and cost

| Layer | Choice and reason |
|---|---|
| Website + front door | Existing Bootstrap/JS chat widget and PHP (login, rate limits, masking): no change to the current setup |
| Agent service + tool server | Small Python service (FastAPI) and an MCP server (official SDK) on the same machine, private network only: Python has the best-supported AI and MCP libraries |
| Database | MySQL 8 with built-in distance functions: fits PHP; no separate search or vector database needed at this size |
| AI model | Hosted small/mid model behind our own model gateway: provider can be changed in settings |
| Maps, hosting | OpenStreetMap geocoder (free, cached); one small cloud server for everything |

**Rough monthly cost** (estimates; AI prices change, so check before launch). Assume 300 users a day × 6 messages = 1,800 messages a day, 2–3 AI calls each: roughly 130 million input and 25 million output tokens (word pieces) a month. AI on a small-model tier: about **$25–100**. Server: about **$15–25**. Maps: free. **Total: roughly $40–125 a month (about ₹3,500–11,000).** Caching repeated questions and keeping most messages on the fixed path keep it low.

## Part C — Path to our own model (6–12 months)

**Principle.** Facts stay in our database whatever model we use. Our own model only needs to get better at *language*: reading Indian travellers' requests, including Hinglish, and writing in Roamitra's tone.

**Data to collect from day one:** every masked message with what the AI understood (step 1's form); corrections when the traveller says "no, I meant…"; which places were shown, clicked, saved or rated thumbs up or down; failed final checks; and questions we couldn't answer. A teammate reviews about 50 chats a week and marks the correct reading and a good reply. Consent and masking apply to all of it.

**Timeline**
- **Months 0–3:** use the hosted model; collect and review data; build the 50-conversation test set.
- **Months 3–6:** fine-tune a small open model (around 3–8 billion parameters, permissive licence) for **step 1 only**. It's a narrow form-filling job and the easiest to measure. Run it quietly in the background beside the hosted model and compare the results.
- **Months 6–12:** switch step 1 once it matches the hosted model on the test set, especially on Hinglish. Then consider the ranking helper and the reply writer. The model gateway keeps the hosted model as a fallback.

**When fine-tuning makes sense:** when we have roughly 3,000–5,000 reviewed examples; when the hosted model keeps making the same type of mistake (for example, Hinglish slang) that better prompts can't fix; or when AI bills or response times start to hurt. It does **not** make sense for teaching the model places or prices; that is the database's job.

**Costs.** Training a small model with an efficient method (LoRA) costs tens of dollars of rented GPU time per run. The real costs are people's time for reviewing data, and running the model: a GPU server costs hundreds of dollars a month. At a few hundred users a day, hosted AI stays cheaper, so self-hosting pays off only at much higher volume. Pay-per-use hosting of a fine-tuned open model is a cheaper middle step.

**Risks.** Quality drops, especially in Hindi and Hinglish; mitigation: the test set must pass before any switch, and the hosted model remains the fallback. Personal data leaking into training data; mitigation: masking, consent, and review. The maintenance load of running our own model. The base model's licence terms.

## Use of AI tools

I used Claude (Anthropic's AI assistant) as a thinking partner. It helped me compare architecture options, draft this note and the diagram, and check the note against the brief. The direction is mine: the multi-agent setup, MCP tools, stop checks, validation, location-based distances and episodic memory. I reviewed every decision and can explain each one.

<div class="pb appx">

## Appendix — Detailed agent design (HLD)

*This appendix is supporting detail for Part A: the components, tools, stop checks and data model behind Figure 1. Part A can be read without it.*

### A1. Design principles

Roamini is a **semi-deterministic agent**. Code drives a fixed sequence of stages with a **stop check (gate)** between each. Inside one stage, an orchestrator model may work in a short, bounded **tool loop**. Every fact comes from tools on Roamitra's **MCP server**, never from the model's memory.

1. The model may *choose and phrase*; only code and data may *state facts* (names, prices, timings, distances).
2. Every loop has a step limit, a cost cap and a timeout. Every stage has a gate that can stop the turn with an honest reply.
3. Deterministic checks come first. A model judges only what code cannot: taste and mood.
4. Simple requests take a **fast path** with no planning call; the agent loop is only for requests that need it.
5. Each part sits behind an interface (`LlmClient`, MCP tools), so the model provider, database or routing engine can be swapped.

### A2. Components and their roles

| Role | Implemented as | Model calls per turn | Why this form |
|---|---|---|---|
| Orchestrator | **Turn controller** (code state machine) + **Orchestrator** (model, bounded tool loop) | 0–2 | Code owns the order and the gates; the model plans tool calls only when the fast path can't handle the request. |
| Request processor and filter | **Understander** (model → JSON) + **Normalizer** (code) | 1 | The model reads intent, English, Hindi and Hinglish; code maps "sasta" → `budget: low` and area spellings → area IDs. |
| Relevance | Hard filters + score (code), then an optional small-model reranker | 0–1 | Hard limits are checked exactly; the model judges only "good café", "quiet", "aesthetic". |
| Validator | **Grounding validator** (code); an AI judge only in offline testing | 0 live | A second model checking the first tends to repeat its mistakes. Code checks every name and fact against the database. |
| Research | **Curation agent** (offline, human-reviewed) | Offline only | Live web research would put unverified places in answers. Offline, it turns data gaps into reviewed rows. |
| Tools | MCP tools: `search_places`, `resolve_location`, `compute_distances`, … | — | A typed search tool is as flexible as free text-to-SQL for this data, and cannot invent columns or run unsafe SQL. |
| Memory | Working, session and episodic memory tables in MySQL | 0–1 (summary at session end) | Working memory is structured trip details; episodic memory is consented, free of personal data. |

### A3. Deployment

| Part (see Figure 1) | Runs as | Talks to |
|---|---|---|
| Chat widget | Existing Bootstrap + vanilla JS site | PHP chat API |
| PHP backend (existing) | Front door: login, sessions, rate limits, masking of personal data | Agent service, over the private network |
| Agent service | Small Python (FastAPI) process on the same server: turn controller, understander, normalizer, orchestrator, relevance, validator, responder | MCP server (tools) and `LlmClient` gateway (model) |
| MCP server | Python, official MCP SDK, Streamable HTTP; private network only, service token | MySQL 8 and the cached geocoder |
| Hosted AI model | Any provider, behind `LlmClient` | Gets masked text and place rows only |

The agent service reaches data only through MCP tools, and the model only through the `LlmClient` gateway.

### A4. MCP tool catalogue

Every tool is read-only, except `memory_write` and `log_data_gap`. **No tool can read host, rental or place contact details.** Every result carries row IDs, so the validator can trace each fact to a row.

| Tool | Called by | Input → output | Deterministic logic |
|---|---|---|---|
| `check_coverage` | Code (G2) | `city` → `{covered, place_count, areas[]}` | Lookup in `cities`. |
| `resolve_location` | Model or code | `text`, `city_hint` → `{location_id, kind, lat, lng, confidence, source}` | 1) Our `locations` table with English, Hindi and Hinglish aliases. 2) Fallback: geocoder, limited to the city's bounding box and cached. 3) Low confidence → `ambiguous` with candidates. |
| `nearest_stations` | Model or code | `lat`, `lng`, `k` → `[{station_id, name, meters}]` | Distance on the sphere against station rows. |
| `search_places` | Model or code | `city`, `area_ids`, `near{lat,lng,radius_m}`, `types[]`, `max_cost`, `min_rating`, `tags`, `open_at`, `limit≤10` → place rows | Code builds parameterised SQL; radius uses `ST_Distance_Sphere` on a spatial index. Unknown values are rejected, not guessed. |
| `compute_distances` | Code | `origin`, `place_ids[]` → `[{place_id, meters, walk_min, approx}]` | Straight-line distance × 1.3 street factor ÷ 80 m/min. Later: self-hosted OSRM walking routes. |
| `get_place_details` | Code | `place_ids[]` → best time, hours, local tip, cost range, `verified_at` | Rows past the freshness limit are flagged `stale`. |
| `check_open` | Code or model | `place_ids[]`, `at` → `[{place_id, open, closes_at}]` | Evaluates opening hours in the city's time zone. |
| `memory_read` / `memory_write` | Code | `user_id` → preferences / `items[]` → saved | Consented, unexpired rows only; the masking step runs again on write. |
| `log_data_gap` | Code (G5) | `city`, `area`, `type`, masked query → `gap_id` | Feeds the curation queue. |

**A new city needs only data.** Distances come from coordinates, never from what the model knows about a city. Adding a city means one `cities` row (bounding box, time zone, `covered` flag), its stations and areas in `locations`, and its places with coordinates. No code changes. A landmark we don't hold ("near Phoenix mall") goes to the geocoder, which is limited to the city's area and cached; the public OpenStreetMap geocoder allows one request per second and requires caching.

### A5. Turn flow and stop checks

The happy path, with the gate checked at each step. Any failing gate leaves the path with an honest reply, a short question or a safe template (table below).

```mermaid
flowchart LR
    A([Message<br/>G0]) --> B[Understand<br/>G1] --> C[Merge state<br/>G2 G3] --> D[Find places<br/>G4 G5] --> E[Rank<br/>G7] --> F[Check facts<br/>G6] --> G[Write reply<br/>G8 G9] --> H([Send + save])
```

| Gate | Check (deterministic unless noted) | On fail |
|---|---|---|
| **G0 Input** | Mask names, phones and emails; length ≤ 1,000 characters; rate limit; known injection patterns | Safe reply; nothing sent to the model |
| **G1 Understanding** | Output matches the JSON schema; values valid; language detected | Retry once with the error; then ask the traveller to rephrase |
| **G2 Coverage** | `check_coverage(city)` | Honest "we don't cover this city yet"; log the gap |
| **G3 Completeness** | Key details for the intent are present (area or location; for trip plans, days and budget) | One short question in the traveller's language, asked once per detail, then a stated default |
| **G4 Loop budget** | ≤ 4 model steps, ≤ 6 tool calls, ≤ 6k tokens, ≤ 8 s | Stop; answer with what is verified, or an honest miss |
| **G5 Results** | ≥ 1 row; if fewer than 2, relax one filter once (wider radius or nearby area) and say so | Honest miss; log the gap |
| **G6 Facts** | Every place exists; cost ≤ budget; distance ≤ limit; open at the asked time; not stale | Drop the row; none left → honest miss |
| **G7 Relevance** | Combined score ≥ threshold (small model judges taste only) | Drop low rows; none left → honest miss |
| **G8 Grounding** | Every place name in the reply is in the given rows; no ₹ figures, times or distances in the model's text | Retry once; then a template reply built from the rows |
| **G9 Output privacy** | No phone, email or link patterns; no contact fields | Strip and log |

### A6. Fast path and bounded agent loop

**Fast path (most turns, no planning call).** The intent is "find a place", the area resolves cleanly and the filters map directly. Code calls `resolve_location → search_places → compute_distances → get_place_details`.

**Agent path.** Used for unclear locations, linked requests ("a quiet café to work near the sea, then cheap dinner nearby") or when the fast path finds fewer than 2 places. The orchestrator model sees the trip state and the tool list and picks the calls:

1. Plan → call a tool → read the result, at most 4 model steps and 6 tool calls.
2. Results come back with IDs; the model may refer only to those IDs.
3. A tool error is explained to the model once ("unknown type 'rooftop'; valid types: …"); a second error ends the loop.
4. The loop ends when the model returns `{done: true, candidate_ids: [...]}`, or when G4's budget runs out.
5. Every step is logged in `tool_calls` (tool, arguments, time taken, rows, error).
6. No tool writes places or reads contacts, so even a confused loop can do no harm.

Example of the agent path: `resolve_location("sea")` → ambiguous (Carter Road, Bandstand) → the model picks the one in the current area → `search_places(near=…, types=[cafe], tags=[quiet, wifi])` → `search_places(near=first result, types=[restaurant, street_food], max_cost=300)` → done. Ranking, validation and the reply then run as usual.

### A7. Memory and data model

| Memory layer | Holds | Stored in | Kept for |
|---|---|---|---|
| Working | Trip details (city, area, location, types, budget, quality, mood, language, pending question), last results | `sessions.trip_state` (JSON) | The session |
| Session history | Masked messages, parsed intent, result IDs, gate outcomes, feedback | `messages`, `tool_calls` | 90 days |
| Episodic | Consented preferences and short trip summaries ("vegetarian", "prefers budget cafés") | `user_memory` | Until deleted, or 12 months |
| Facts | Places, locations, tips | `places`, `locations` | Permanent, versioned |

Episodic memory is read at session start as soft defaults marked `source: memory`; anything the traveller says in the current session replaces it.

| Table | Key fields |
|---|---|
| `cities` | `id`, `name`, `covered`, `bbox`, `timezone` |
| `locations` | `id`, `city_id`, `kind` (station / area / landmark), `name`, `aliases`, `lat`, `lng`, `geo POINT` |
| `places` | `id`, `area_id`, `name`, `type`, `cost_min`, `cost_max`, `avg_cost_inr`, `rating`, `tags`, `best_time`, `open_hours`, `local_tip`, `lat`, `lng`, `geo POINT`, `verified_at`, `source` |
| `place_contacts` | `place_id`, `phone`, `email`, `owner`: no tool reads this table |
| `geocode_cache` | `query`, `city_id`, `lat`, `lng`, `confidence`, `fetched_at` |
| `sessions`, `messages`, `tool_calls` | Trip state, masked history, tool trace, tokens, cost, latency |
| `user_memory` | `user_id`, `kind`, `content`, `consent_at`, `expires_at` |
| `data_gaps`, `place_candidates` | Unmet requests; drafted places awaiting human review |

### A8. Offline jobs and quality targets

**Curation agent.** Reads `data_gaps` by how often each was asked, drafts candidate places from web sources with evidence links, and puts them in `place_candidates`. A person approves, edits or rejects each one; only approved rows reach `places`.

**Test set.** About 50 fixed conversations, including the four from the brief, run on every prompt, model or weight change. An AI judge scores helpfulness and tone on a sample; a person reviews disagreements.

| Metric | Target |
|---|---|
| Replies failing the grounding check (G8) | < 1% of turns |
| Wrong facts reaching the traveller (price, distance, hours) | 0 |
| Correct "not in our data" on gap cases | 100% |
| Follow-ups that keep earlier details | ≥ 95% |
| Median reply time, fast path / agent path | < 3 s / < 8 s |

### A9. Privacy, A2A and model swapping

- **Privacy.** The model gets masked text only (G0). Place data is passed in clearly marked data blocks, and host-written text such as tips is treated as data, never as instructions. G9 strips contact patterns from replies. Episodic memory needs explicit consent, expires, and can be deleted by the user.
- **A2A.** Not used between Roamini's own parts: they share one service and one state machine. It fits at the edges: an A2A agent card so partner apps can ask Roamini for local picks, and calls to partner agents for live booking or availability.
- **Model swapping.** `LlmClient` has one adapter per provider; prompts and JSON schemas are versioned files. A small, fast model handles understanding, reranking and memory summaries; a mid-tier model handles the orchestrator and the reply. Switching provider is a configuration change, checked against the test set.

</div>
