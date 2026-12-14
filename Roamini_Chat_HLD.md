# Roamitra chat system — High-level design

*As of 2026-12-14*

## Overview

Roamini is built as a fixed, code-driven workflow with the AI model used at exactly two bounded steps: understanding the message and writing the reply. Our code owns the conversation state, the search, the ranking and the facts, so the model can never introduce a place, price or timing that is not in Roamitra's data.

**What it must handle (from the brief)**

- "Cheap food in Bandra but a good café" → 2–3 places from our data, each with area, rough cost, best time and a local tip.
- "Something closer to the station" → keep the earlier request, change only the location.
- Hinglish in, Hinglish out ("Bandra mein sasta aur accha khana kahan milega?").
- "Best rooftop bar in Lower Parel?" with no matching data → say so honestly, invent nothing.
- A short question when a key detail (budget, number of days) is missing.

**Constraints that shape the design**

- Current stack: Bootstrap + vanilla JS front end, PHP backend, a hosted model over an API.
- Low budget at a few hundred users a day; a few hundred places at launch, growing city by city.
- Model provider must be swappable.
- No traveller names, phones or emails sent to the model; no host or rental contacts shown in chat.

**Why a workflow, not a free-roaming agent.** Each turn follows the same predictable steps, so a fixed pipeline is cheaper, easier to test and safer than letting the model decide which tools to call. The pipeline is built from small tools behind one interface, so it can later grow into a tool-calling agent for open-ended jobs such as multi-day itineraries.

## Architecture

**Our code owns state, search and facts; the model only parses and writes.**

```mermaid
flowchart TD
    B["Traveller's browser<br/><small>Bootstrap + vanilla JS chat widget</small>"]
    API["Chat API<br/><small>POST /api/chat, PHP</small>"]
    PG["Privacy guard<br/><small>mask names, phones, emails</small>"]
    U["Understander (model)<br/><small>message to intent + slots (JSON)</small>"]
    SM["State manager<br/><small>merge only the changed slots</small>"]
    CL["Clarifier<br/><small>key slot missing: ask one question</small>"]
    RR["Retriever + ranker<br/><small>SQL filters, weighted score, top 3</small>"]
    RS["Responder (model)<br/><small>reply from given rows, same language</small>"]
    GC["Grounding check<br/><small>names and prices must match rows</small>"]

    GW["Model gateway<br/><small>LlmClient + adapters<br/>hosted model, swappable</small>"]
    DBS[("sessions<br/><small>trip_state, last_results</small>")]
    DBP[("places<br/><small>no contact fields</small>")]
    DBM[("messages log<br/><small>masked text, eval data</small>")]

    B <-->|"message / reply + place cards"| API
    API --> PG --> U --> SM --> CL
    CL -->|"key slots present"| RR
    RR -->|"1 to 3 rows found"| RS --> GC

    U <-->|parse| GW
    RS <-->|write reply| GW
    SM <--> DBS
    DBP --> RR
    GC --> DBM

    classDef model fill:#e3efff,stroke:#2f6fdb,stroke-width:2px;
    class U,RS model;
```

A message runs top to bottom through seven steps in the PHP backend; only the two highlighted steps (model calls) reach the model, through one swappable gateway.

## Components

Eight small components, all in the existing PHP backend; only two of them call the model.

| # | Component | Owner | Responsibility |
| --- | --- | --- | --- |
| 1 | Chat API | Code | `POST /api/chat` with `session_id` + message; rate limiting; returns the reply plus place cards as JSON. |
| 2 | Privacy guard | Code | Masks names, phone numbers and emails (regex + known-profile fields) before any text leaves our server. |
| 3 | Understander | Model | Turns the message into a structured JSON intent: `intent`, `language`, `op` (new / refine / clarify-answer) and slot changes (area, near station, type, budget, quality, mood, days). Uses the provider's JSON / function-calling mode. |
| 4 | State manager | Code | Merges slot changes into the saved trip state. A refine changes only the slots named; everything else stays. |
| 5 | Clarifier | Code | Checks the required slots for the intent; if one is missing, returns one short question (in the traveller's language) instead of searching. |
| 6 | Retriever + ranker | Code | SQL filters on the places table, then a weighted score; returns the top 3 rows with IDs. |
| 7 | Responder | Model | Writes the reply in the traveller's language using only the rows it is given, referencing each by `place_id`. |
| 8 | Grounding check | Code | Rejects any reply that names a place or figure not in the given rows; retries once, then falls back to a template built straight from the rows. |

**Model gateway.** Components 3 and 7 call one PHP interface (`LlmClient::extract()`, `LlmClient::compose()`) with an adapter per provider. Prompts and JSON schemas live in versioned files, not in code. Swapping provider = a new adapter + a config change.

## Conversation state machine

**Every turn ends in one of four replies: answer, question, honest miss or template.**

```mermaid
stateDiagram-v2
    [*] --> MessageReceived
    MessageReceived --> Understood: text masked, session loaded
    Understood --> StateMerged: intent + slot changes parsed
    StateMerged --> AskQuestion: required slot missing
    StateMerged --> Searching: key slots present
    Searching --> HonestMiss: 0 rows
    Searching --> Composing: 1 to 3 rows
    Composing --> TemplateReply: grounding fails after 1 retry
    Composing --> AnswerSent: names, prices match

    AskQuestion --> MessageReceived: traveller answers
    HonestMiss --> MessageReceived: next message
    TemplateReply --> MessageReceived: next message
    AnswerSent --> MessageReceived: next message, trip state kept

    MessageReceived: Message received (PII masked, session loaded)
    Understood: Understood (intent, language, new or refine)
    StateMerged: State merged (only the named slots change)
    Searching: Searching (filter + rank places)
    Composing: Composing reply (model writes from rows only)
    AskQuestion: Ask one short question (saved as pending_question)
    HonestMiss: Honest no-match reply (no model call, gap logged)
    TemplateReply: Template reply from rows
    AnswerSent: Answer sent (2 to 3 places, state saved)
```

Three checks in code decide how each turn ends; every ending saves the trip state, so the next message (an answer to the question, or a refinement like "closer to the station") starts from what is already known.

| From | Event | To |
| --- | --- | --- |
| Message received | text masked, session loaded | Understood |
| Understood | intent + slot changes parsed | State merged |
| State merged | a required slot is empty | Ask one short question |
| State merged | all required slots filled | Searching |
| Searching | 0 rows after relaxing one filter | Honest no-match reply |
| Searching | 1–3 rows | Composing reply |
| Composing reply | grounding check fails twice | Template reply from rows |
| Composing reply | grounding check passes | Answer sent |
| Any ending | next message arrives | Message received |

## Request flow: the Bandra café conversation

Each turn costs two model calls at most; the follow-up reuses saved state, so only the changed slot is sent.

**Turn 1 — "Cheap food in Bandra but a good café."**

1. Chat API loads session `s_42` (empty trip state) and saves the message.
2. Privacy guard finds no personal data; text passes through unchanged.
3. Understander returns `{intent: "find_place", op: "new", language: "en", slots: {area: "Bandra West", type: ["cafe"], budget: "low", quality: "good"}}`.
4. State manager writes these slots into the trip state.
5. Clarifier: `find_place` needs only `area`, which is present → no question.
6. Retriever: `area = Bandra West AND type IN (cafe, irani_cafe) AND avg_cost <= 300` → Sea Breeze Cafe, Chapel Lane Chai House, Station Side Irani Cafe.
7. Ranker scores rating, budget fit and tag match ("budget", "coffee") → Sea Breeze Cafe (₹250, 4.4) first.
8. Responder gets the 3 rows (IDs 1, 3, 6) and writes the reply with area, rough cost, best time and local tip for each.
9. Grounding check confirms every name and ₹ figure matches a row → reply and place cards are returned; IDs 1, 3, 6 are saved as `last_results`.

**Turn 2 — "Something closer to the station."**

1. Understander sees the saved state and returns `{op: "refine", slots: {near_station: "Bandra", prefer: "short_walk"}}`.
2. State manager changes only the location slots; `type`, `budget` and `quality` are kept.
3. Ranker now weights walk time heavily → Station Side Irani Cafe (2 min) first, then Sea Breeze Cafe (6 min). Hill Road Momos (4 min) is street food, so it only appears if the traveller widens the type.
4. Responder and grounding check run as before.

**Other turns from the brief**

- *Hinglish:* the Understander tags `language: "hinglish"`; slots are the same as English, and the Responder is told to reply in Hinglish.
- *Rooftop bar in Lower Parel:* the Retriever returns 0 rows → no Responder call. A template says Roamitra has no rooftop bars in Lower Parel yet and offers what we do have nearby, or to note the request. The miss is logged as a data gap.

## Data model

Four MySQL tables cover launch; MySQL already fits the PHP stack and handles a few hundred places per city without a vector database.

| Table | Key fields | Notes |
| --- | --- | --- |
| `places` | `id`, `city`, `area`, `name`, `type`, `cost_min`, `cost_max`, `avg_cost_inr`, `rating`, `nearest_station`, `walk_min`, `tags` (JSON), `best_time`, `open_hours` (JSON), `local_tip`, `lat`, `lng`, `verified_at`, `source` | One row per place. `best_time` and `open_hours` are structured so timings come from data, never the model. `verified_at` lets us hide stale rows. |
| `place_contacts` | `place_id`, `phone`, `email`, `owner` | Separate table, never read by the chat path. Same split for hosts and rentals. |
| `sessions` | `id`, `user_id` (nullable), `language`, `trip_state` (JSON), `last_results` (JSON), `updated_at` | `trip_state` is the memory for follow-ups. |
| `messages` | `id`, `session_id`, `role`, `text_masked`, `parsed_intent` (JSON), `result_ids`, `feedback`, `latency_ms`, `tokens` | Masked text only. Doubles as the dataset for evaluation and future fine-tuning. |

**Trip state example (after turn 2)**

```json
{"intent": "find_place", "city": "Mumbai", "area": "Bandra West",
 "near_station": "Bandra", "prefer": "short_walk",
 "type": ["cafe"], "budget": "low", "quality": "good", "mood": null,
 "days": null, "language": "en", "pending_question": null}
```

Hosts and rentals get their own tables with the same pattern (public fields + a separate contacts table). Free-text fields such as `local_tip` can later get an embedding column for fuzzy matching ("aesthetic", "chill vibe") once the data grows.

## Ranking, guardrails and growth

**Ranking.** Hard filters first (city, area or station, type, budget ceiling, open now if asked), then a weighted score in code:

```
score = w_r·rating + w_b·budget_fit + w_t·tag_match + w_d·proximity + w_f·freshness
```

Weights live in config, so "closer to the station" simply raises the proximity weight. Fewer than 2 hits → relax one filter (for example a nearby area) and say so in the reply.

**Guardrails against made-up answers**

- The Responder sees only the retrieved rows, each with a `place_id`; it is told to use nothing else.
- Prices, ratings, walk times and opening hours are copied into the reply card from the database, not generated.
- The grounding check compares every place name and ₹ figure in the reply against the rows; a mismatch triggers one retry, then a template reply.
- Zero rows means no model call: an honest "not in our data yet" template, so the model has no chance to fill the gap.

**Clarifying questions.** Each intent declares its required slots (`find_place`: area; `plan_trip`: days and budget). If one is missing, the Clarifier asks one short question and saves it as `pending_question`. It asks at most once per slot; if the traveller skips it, a sensible default is used (budget = mid) and stated in the reply.

**Growth hooks**

- New intents (hosts, rentals, itineraries) = a new slot schema + a new retriever, registered in one intent table.
- New city = new rows in `places`; no code change.
- Provider swap = a new `LlmClient` adapter.
- When conversations get open-ended (multi-day plans), the same retrievers can be exposed as tools to a tool-calling agent loop with a step limit.
- Caching: identical normalised queries reuse the Understander output for 24 hours.

## Open questions and next steps

- [ ] Which hosted model and tier? Volume is roughly 2 calls × ~1,500 tokens per turn; a few hundred users × ~6 turns is a few million tokens a day, so a small, cheap model should do. Cost to be priced once the provider is picked.
- [ ] Should Hindi in Devanagari get its own reply style, or be treated like Hinglish?
- [ ] How do we fill `best_time` for each place: field team, host input, or both?
- [ ] Merge Understander and Responder into one call later to halve cost? Trade-off: harder to test each step.
- [ ] Next: write the Part C path-to-own-model note, then a PHP prototype of this flow on the sample data.
