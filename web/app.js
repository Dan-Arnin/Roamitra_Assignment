// Vanilla JS chat. All server text is inserted with textContent, never as HTML.
const $ = (id) => document.getElementById(id);
const EXAMPLES = [
  "Cheap food in Bandra but a good café.",
  "Something closer to the station.",
  "Bandra mein sasta aur accha khana kahan milega?",
  "Best rooftop bar in Lower Parel?",
  "A quiet cafe to work in Bandra, then a cheap dinner nearby",
  "Plan a food trip for me",
];

let sessionId = null;
const clientId = localStorage.getItem("roamini-client") || crypto.randomUUID();
localStorage.setItem("roamini-client", clientId);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function show(node) {
  $("chat").append(node);
  $("chat").scrollTop = $("chat").scrollHeight;
  return node;
}

function placeCard(place) {
  const card = el("div", "card");
  const body = el("div", "card-body p-2");
  if (place.day) body.append(el("span", "badge text-bg-primary mb-1", `Day ${place.day}`));
  body.append(el("div", "fw-semibold", place.name));
  body.append(el("div", "text-secondary", `${place.area} · ${place.type} · ★ ${place.rating}`));
  body.append(el("div", "", place.cost));
  body.append(el("div", "", place.walk));
  if (place.from_previous) body.append(el("div", "fw-semibold", place.from_previous));
  body.append(el("div", "", `Best time: ${place.best_time}`));
  body.append(el("div", "mt-1 fst-italic", `Local tip: ${place.tip}`));
  card.append(body);
  return card;
}

function showTrace(data) {
  $("stats").textContent = `${data.ms} ms · ${data.tokens} tokens`;
  $("trace").replaceChildren(...data.trace.map((step) => {
    const item = el("li", "list-group-item");
    item.append(el("div", "fw-semibold", step.step), el("div", "detail", step.detail));
    return item;
  }));
}

async function send(message) {
  show(el("div", "bubble me", message));
  const waiting = show(el("div", "bubble bot text-secondary", "Looking…"));
  $("input").disabled = true;
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, session_id: sessionId, client_id: clientId, remember: $("remember").checked }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed");
    sessionId = data.session_id;
    waiting.classList.remove("text-secondary");
    waiting.textContent = data.reply;
    if (data.cards.length) {
      const grid = el("div", "places");
      grid.append(...data.cards.map(placeCard));
      show(grid);
    }
    showTrace(data);
  } catch (error) {
    waiting.textContent = `Sorry, something went wrong. ${error.message}`;
  } finally {
    $("input").disabled = false;
    $("input").focus();
    document.body.dataset.turns = String(Number(document.body.dataset.turns || 0) + 1);
  }
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  const message = $("input").value.trim();
  if (!message || $("input").disabled) return;
  $("input").value = "";
  send(message);
});

for (const text of EXAMPLES) {
  const chip = el("button", "btn btn-sm btn-outline-primary", text);
  chip.type = "button";
  chip.addEventListener("click", () => { if (!$("input").disabled) send(text); });
  $("chips").append(chip);
}

$("reset").addEventListener("click", () => location.reload());

fetch("/api/health").then((r) => r.json()).then((h) => { $("engine").textContent = `model: ${h.model}`; });
