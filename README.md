# Roamini prototype

A small working version of Roamini, an AI travel guide for Mumbai. The design is in
[Roamini_Design_Note.pdf](Roamini_Design_Note.pdf); this repository is Part B.

**The idea:** the AI model reads the request and writes the reply. Which places, prices, walking times
and tips are shown is decided by code, from the database. All places are made-up sample data.

## Setup

Needs Python 3.10 or newer (tested on 3.12). A free [Groq](https://console.groq.com) API key is optional.

```bash
git clone https://github.com/Dan-Arnin/Roamitra_Assignment.git
cd Roamitra_Assignment
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
cp .env.example .env            # then put your key after GROQ_KEY=
python -m uvicorn roamini.main:app --port 8000
```

Open <http://127.0.0.1:8000>.

Without a key the app still runs: a simple rule-based reader replaces the model and replies use fixed
templates. That mode handles the example questions, not free-form chat.

- Terminal chat: `python -m roamini.cli`
- Tests (no key or network needed): `python -m pytest`
- MCP tool server on its own (stdio): `python -m roamini.mcp_server`

## Screenshots

Taken from the running app with the live model. The right-hand panel shows each step and stop check.

### "Cheap food in Bandra but a good café."
![Three cafés with cost, walk time, best time and local tip](docs/screenshots/1-bandra-cafe.png)

### "Something closer to the station." (only the location changes)
![The same request, re-ranked by walking distance](docs/screenshots/2-closer-to-station.png)

### Hinglish
![Reply in Hinglish covering all kinds of food](docs/screenshots/3-hinglish.png)

### Not in our data
![An honest reply with no invented place](docs/screenshots/4-not-in-data.png)

### A linked request (the agent chooses the tools)
![Café, then dinner near it, with the walk between them](docs/screenshots/5-agent-tool-loop.png)

### Short questions when details are missing
![Roamini asks for days, then budget](docs/screenshots/6-asks-short-questions.png)

[Phone-sized view](docs/screenshots/7-mobile.png)

## How one message is handled

| Step | Who | File |
|---|---|---|
| Mask names, phones and emails; block injection attempts (G0) | code | `roamini/privacy.py` |
| 1 Understand: fill a fixed form, then keep only what the message really says (G1) | model, then code | `roamini/understand.py` |
| 2 Update trip memory: change only what the traveller changed | code | `roamini/pipeline.py` |
| 3 Stop checks: city covered? key details present? ask once (G2, G3) | code | `roamini/pipeline.py` |
| 4 Find places through MCP tools; relax one filter at most (G5) | code | `roamini/mcp_server.py` |
| 4b Linked requests: bounded tool loop, at most 4 steps, 6 calls, 8 s (G4) | model | `roamini/agent_loop.py` |
| 5 Rank; a small model judges "vibe" words only | code | `roamini/ranking.py` |
| Re-read each place from the database (G6) | code | `roamini/pipeline.py` |
| 6 Write the reply, using `{P1}` tokens instead of place names | model | `roamini/responder.py` |
| 7 Final check: no invented names, numbers, claims or contacts (G8, G9) | code | `roamini/responder.py` |

If the reply fails the check, the model gets one retry. After that a plain template built from the
database is sent.

**Changing the model or provider:** set `LLM_BASE_URL`, `LLM_SMALL_MODEL` and `LLM_MAIN_MODEL` in `.env`.
Any OpenAI-compatible API works. The defaults are Groq's `openai/gpt-oss-20b` (reading and writing)
and `openai/gpt-oss-120b` (tool loop).

## Where the prototype differs from the design note

| Design | Prototype |
|---|---|
| PHP backend as the front door | FastAPI serves the page and the API directly |
| MySQL 8 with spatial functions | SQLite, with distances calculated in Python |
| MCP server as a separate private service | Same MCP server, connected in-process through an MCP client |
| Geocoder for unknown landmarks | Not built: only the listed areas and stations are known |
| Preference summary written by a model | Code saves only budget and "vegetarian", with consent |
| Research helper that drafts new places | Not built: unanswered requests are only logged |
| About 50 test conversations | A smaller set of automated tests in `tests/` |

The sample data has no coordinates, opening hours or "best time" field:

- Coordinates are made up so that they match each listed walk time.
- "Best time" is filled only where the local tip implies one. Otherwise the card says "not recorded yet".
- Opening hours are unknown, so Roamini never states them.

## Limits and open questions

- **Name masking is basic.** Phones and emails are caught by pattern. Names are caught only after phrases
  such as "my name is". A real launch needs the logged-in user's name from PHP and a better detector.
- **The final check is not proof against every claim.** It blocks invented names, numbers, hours and a
  list of claims (free, famous, rooftop and so on). A vague compliment can still get through.
- **The understanding step can misread unusual wording.** The code safety nets cover the common cases;
  I would grow the test set from real chats.
- **Hindi and Hinglish** were checked on only a few sentences.
- **Free-tier rate limits** can make a reply slow or fall back to the template.

## Privacy

The model receives the masked message, recent masked messages and public place fields. Place names are
left out of the reply-writing step. Contact details are in a separate table that no tool can read.
Chat logs are kept in the local database file, which is not committed.

## Use of AI tools

I used Claude (Anthropic) to help with the design, and Claude Code to write this prototype from the
design note, including its tests and screenshots. Inside the app, models hosted by Groq read messages,
plan tool calls and write replies.
