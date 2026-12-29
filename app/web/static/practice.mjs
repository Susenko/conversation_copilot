// Панель тренировки: поле с условием и кнопка «следующая подсказка».
// Состояние хранит сервер; здесь — только несохранённая правка в поле.
export class PracticePanel {
  constructor(doc, send) {
    this.doc = doc;
    this.panel = doc.getElementById("task-panel");
    this.text = doc.getElementById("task-text");
    this.save = doc.getElementById("task-save");
    this.hint = doc.getElementById("hint-next");
    this.message = doc.getElementById("task-message");
    this.state = null;
    this.online = false;
    this.awaiting = false; // прокручивать только к тому, что попросили в этой вкладке
    this.footers = new Map();
    this.request = (command) => {
      this.awaiting = true;
      this.state = { ...this.state, busy: true }; // до ответа сервера, чтобы не было двойного клика
      this.render();
      send({ v: 1, ...command });
    };
    this.text.addEventListener("input", () => this.render());
    this.save.addEventListener("click", () => send({ v: 1, type: "set_task", text: this.text.value }));
    this.hint.addEventListener("click", () => this.request({ type: "next_hint" }));
  }

  dirty() {
    return this.text.value.trim() !== (this.state?.task ?? "");
  }

  update(state) {
    const untouched = !this.state || !this.dirty();
    const typedBeforeStart = !this.state && this.text.value.trim() !== "";
    if (state.task !== this.state?.task) this.footers.clear();
    if (!state.busy) this.awaiting = false; // карточка приходит раньше этого состояния
    this.state = state;
    if (untouched && !typedBeforeStart && this.text.value.trim() !== state.task) this.text.value = state.task;
    this.panel.hidden = false;
    this.doc.body.classList.add("practice");
    this.render();
  }

  // Карточка урока перерисована: вернуть под неё кнопки (с недописанным вопросом) и показать новое.
  attach(card, id) {
    if (!this.footers.has(id)) this.footers.set(id, this.createFooter(Number(id.replace("hint-", "")) - 1));
    card.append(this.footers.get(id).root);
    this.render();
    if (this.awaiting) ([...card.querySelectorAll(".followup")].at(-1) ?? card).scrollIntoView({ block: "start" });
  }

  createFooter(level) {
    const make = (tag, props) => Object.assign(this.doc.createElement(tag), props);
    const root = make("form", { className: "lesson-actions" });
    const simpler = make("button", { type: "button", textContent: "Не понял, объясни проще" });
    const next = make("button", { type: "button" });
    const question = make("input", { type: "text", maxLength: 1000, placeholder: "Свой вопрос по этому уроку" });
    question.setAttribute("aria-label", "Свой вопрос по этому уроку");
    const ask = make("button", { type: "submit", textContent: "Спросить" });
    simpler.addEventListener("click", () => this.request({ type: "simpler", level }));
    next.addEventListener("click", () => this.request({ type: "next_hint" }));
    question.addEventListener("input", () => this.render());
    root.addEventListener("submit", (event) => {
      event.preventDefault();
      if (ask.disabled) return;
      this.request({ type: "ask", level, text: question.value.trim() });
      question.value = "";
    });
    root.append(simpler, next, question, ask);
    return { root, level, simpler, next, question, ask };
  }

  setOnline(online) {
    this.online = online;
    this.render();
  }

  render() {
    if (!this.state) return;
    const { task, busy, next, message } = this.state;
    const dirty = this.dirty();
    this.save.disabled = !this.online || !dirty || !this.text.value.trim();
    this.hint.disabled = !this.online || busy || dirty || !task || !next;
    this.hint.textContent = next ? `Получить подсказку: ${next}` : "Подсказок больше нет";
    const waiting = !this.online || busy;
    const last = Math.max(...[...this.footers.values()].map((footer) => footer.level));
    for (const footer of this.footers.values()) {
      footer.simpler.disabled = waiting;
      footer.ask.disabled = waiting || !footer.question.value.trim();
      footer.next.hidden = footer.level !== last || !next; // следующая — только под последним уроком
      footer.next.disabled = this.hint.disabled;
      footer.next.textContent = `Следующая подсказка: ${next}`;
    }
    this.message.textContent = dirty && task ? "Есть несохранённые изменения: сохраните задачу." : message;
  }
}
