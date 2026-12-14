# Roamini — Design note

**AI Architect Assignment · Dharshan AN · December 2026**  
Code and docs: [github.com/Dan-Arnin/Roamitra_Assignment](https://github.com/Dan-Arnin/Roamitra_Assignment)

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

I used Claude (Anthropic's AI assistant) as a thinking partner. It helped me compare architecture options, draft this note and the diagram, and check the note against the brief. Claude Code also wrote the prototype code in the GitHub repository from this design. The direction is mine: the multi-agent setup, MCP tools, stop checks, validation, location-based distances and episodic memory. I reviewed every decision and can explain each one.

<div class="pb appx">

## Appendix — AI agent HLD

![Figure 2. Roamini AI agent: high-level design](agent_hld.svg)

</div>
