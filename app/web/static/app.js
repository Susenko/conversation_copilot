"use strict";
// Карточки приходят по WebSocket. Текст вставляется только через textContent.
const root = document.getElementById("cards");
const state = document.getElementById("state");
const MAX_CARDS = 200;
const cards = new Map();
let delay = 500;

function show(card) {
  document.getElementById("empty")?.remove();
  const atBottom = innerHeight + scrollY >= document.body.scrollHeight - 40;
  let el = cards.get(card.id);
  if (!el) {
    el = document.createElement("article");
    cards.set(card.id, el);
    root.append(el);
  }
  el.className = "card";
  el.dataset.kind = card.kind;
  el.dataset.mode = card.mode;
  const title = document.createElement("h2");
  title.textContent = card.title;
  const lines = card.lines.map((text) => {
    const p = document.createElement("p");
    p.textContent = text;
    return p;
  });
  el.replaceChildren(title, ...lines);
  while (cards.size > MAX_CARDS) {
    const [id, old] = cards.entries().next().value;
    old.remove();
    cards.delete(id);
  }
  if (atBottom) scrollTo(0, document.body.scrollHeight);
}

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => {
    delay = 500;
    cards.forEach((el) => el.remove()); // сервер пришлёт актуальные карточки заново
    cards.clear();
    state.textContent = "на связи";
  };
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.v === 1 && message.type === "card") show(message);
  };
  ws.onclose = () => {
    state.textContent = "нет связи, переподключаюсь…";
    setTimeout(connect, delay);
    delay = Math.min(delay * 2, 5000);
  };
}
connect();
