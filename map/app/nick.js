// Ник обязателен: без него GPS не включается. Общее окно для 2D и 3D.
(function () {
  const KEY = "dzmap.name";
  const REMOTE = !["127.0.0.1", "localhost", "::1"].includes(location.hostname);
  const get = () => (localStorage.getItem(KEY) || "").trim().slice(0, 20);
  const listeners = [];
  let box = null, after = null;

  const make = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  function close() {
    if (box) box.remove();
    box = after = null;
  }

  function build() {
    box = make("div", "nick-back");
    const form = make("form", "nick-box");
    form.setAttribute("role", "dialog");
    form.setAttribute("aria-label", "Игровой никнейм");
    const input = make("input");
    input.id = "nick-input";
    input.maxLength = 20;
    input.autocomplete = "off";
    input.placeholder = "Например: Stalker";
    const ok = make("button", "nick-ok", "Сохранить");
    ok.type = "submit";
    ok.disabled = true;
    const later = make("button", "nick-later", "Позже");
    later.type = "button";
    later.addEventListener("click", close);
    const row = make("div", "nick-row");
    row.append(later, ok);
    form.append(make("b", null, "Задайте игровой никнейм"),
      make("p", null, "Под ним вас увидят друзья на карте. Без ника Live GPS не включается."), input, row);
    input.addEventListener("input", () => { ok.disabled = !input.value.trim(); });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const name = input.value.trim().slice(0, 20);
      if (!name) return;
      localStorage.setItem(KEY, name);
      const then = after;
      close();
      listeners.forEach((fn) => { try { fn(name); } catch (err) { console.error(err); } });
      if (then) then();
    });
    // Буквы ника не должны срабатывать как клавиши карты
    for (const type of ["keydown", "keyup", "keypress"]) {
      box.addEventListener(type, (e) => {
        e.stopPropagation();
        if (type === "keydown" && e.key === "Escape") close();
      });
    }
    box.append(form);
    document.body.append(box);
    input.focus();
  }

  window.DZNick = {
    get,
    // На втором устройстве ник хозяина карты, его спрашивает компьютер
    need: () => !REMOTE && !get(),
    // then — что сделать, когда ник зададут
    ask(then) {
      if (then) after = then;
      if (!box) build();
    },
    onSet(fn) { listeners.push(fn); },
  };
  if (window.DZNick.need()) setTimeout(() => { if (window.DZNick.need()) window.DZNick.ask(); }, 600);
})();
