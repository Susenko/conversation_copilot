"use strict";
// Карточки приходят по WebSocket. Текст вставляется только через textContent.
import { PracticePanel } from "./practice.mjs";

const root = document.getElementById("cards");
const state = document.getElementById("state");
const MAX_CARDS = 200;
const cards = new Map();
let socket = null;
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
  const tags = { heading: "h3", followup: "h3", code: "pre" };
  const blocks = (card.blocks ?? []).map((block) => {
    const node = document.createElement(tags[block.kind] ?? "p");
    node.textContent = block.text;
    if (block.kind === "followup") node.className = "followup";
    return node;
  });
  el.replaceChildren(title, ...lines, ...blocks);
  while (cards.size > MAX_CARDS) {
    const [id, old] = cards.entries().next().value;
    old.remove();
    cards.delete(id);
  }
  if (atBottom) scrollTo(0, document.body.scrollHeight);
}

const practice = new PracticePanel(document, (command) => {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(command));
});

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  socket = ws;
  ws.onopen = () => {
    delay = 500;
    cards.forEach((el) => el.remove()); // сервер пришлёт актуальные карточки заново
    cards.clear();
    state.textContent = "на связи";
    practice.setOnline(true);
  };
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.v !== 1) return;
    if (message.type === "card") {
      show(message);
      if (message.mode === "practice" && message.kind === "hint") {
        practice.attach(cards.get(message.id), message.id);
      }
    } else if (message.type === "remove") {
      cards.get(message.id)?.remove();
      cards.delete(message.id);
    } else if (message.type === "practice") {
      practice.update(message);
    }
  };
  ws.onclose = () => {
    if (socket === ws) socket = null;
    practice.setOnline(false);
    state.textContent = "нет связи, переподключаюсь…";
    setTimeout(connect, delay);
    delay = Math.min(delay * 2, 5000);
  };
}
connect();
