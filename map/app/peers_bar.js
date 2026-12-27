// Список друзей на карте: кто где, сколько до него и в какую сторону. Общий для 2D и 3D.
// Страница задаёт window.DZ_PEER_VIEW: go(p), home() → удалось ли, route(p), rot(), toast(text).
(function () {
  const FOLD = "dzmap.peerbar";   // что свёрнуто: { all, off }
  const view = () => window.DZ_PEER_VIEW;
  const say = (text) => view() && view().toast(text);
  let fold = {};
  try { fold = JSON.parse(localStorage.getItem(FOLD) || "{}") || {}; } catch {}
  let picked = null;    // ник друга, на которого сейчас смотрим
  let shape = "";
  const rows = new Map();

  // Порядок по нику, а не по расстоянию: на ходу список не прыгает, и клавиша перебирает всех подряд.
  function people() {
    const list = window.DZPeers ? DZPeers.others().filter((p) => !p.me) : [];
    return list.sort((a, b) => !!a.off - !!b.off || a.n.localeCompare(b.n, "ru"));
  }

  const make = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const button = (cls, text, title, fn) => {
    const b = make("button", cls, text);
    b.type = "button";
    b.title = title;
    b.addEventListener("click", () => { b.blur(); fn(); });   // без фокуса: пробел не нажмёт кнопку снова
    return b;
  };

  const box = make("div");
  box.id = "peer-bar";
  box.hidden = true;
  (document.getElementById("map-wrap") || document.body).append(box);

  function setFold(key) {
    fold[key] = !fold[key];
    try { localStorage.setItem(FOLD, JSON.stringify(fold)); } catch {}
    draw();
  }

  function build(list) {
    box.textContent = "";
    rows.clear();
    const live = list.filter((p) => !p.off), off = list.filter((p) => p.off);
    const head = make("div", "pb-head");
    head.append(
      button("pb-fold", `👥 Друзья: ${live.length} ${fold.all ? "▸" : "▾"}`, "Свернуть или развернуть список", () => setFold("all")),
      button("pb-act", "📍", "Вернуться ко мне (Num 7)", home),
    );
    box.append(head);
    if (fold.all) return;
    const body = make("div", "pb-list");
    const add = (p) => {
      const row = make("div", "pb-row" + (p.off ? " off" : "") + (p.n === picked ? " on" : ""));
      const go = button("pb-go", null, p.off ? `Последнее место, где видели: ${p.n}` : `Показать на карте: ${p.n}`, () => show(p.n));
      const arrow = make("i", "pb-arrow", "↑"), dist = make("span", "pb-dist");
      go.append(make("i", "pb-dot"), make("span", "pb-name", p.n), arrow, dist);
      row.append(go, button("pb-act", "🧭", `Маршрут до друга: ${p.n} (Num 8)`, () => route(p.n)));
      body.append(row);
      rows.set(p.n, { arrow, dist });
    };
    live.forEach(add);
    if (off.length) {
      // Из таблицы приходят все, кто когда-либо заходил: офлайн прячем, пока не попросят
      body.append(button("pb-fold pb-off", `Не в сети: ${off.length} ${fold.off ? "▾" : "▸"}`, "Последние места тех, кто не в сети", () => setFold("off")));
      if (fold.off) off.forEach(add);
    }
    box.append(body);
  }

  function draw() {
    const list = people();
    box.hidden = !list.length;
    if (!list.length) { shape = ""; return; }
    // Строки пересоздаём, только если поменялся состав: иначе нажатие терялось бы посреди обновления
    const now = JSON.stringify([list.map((p) => [p.n, !!p.off]), fold, picked]);
    if (now !== shape) { shape = now; build(list); }
    const me = typeof window.DZ_PEER_POS === "function" ? window.DZ_PEER_POS() : null;
    const rot = (view() && view().rot()) || 0;
    for (const p of list) {
      const r = rows.get(p.n);
      if (!r) continue;
      const m = me ? Math.hypot(p.x - me.x, p.z - me.z) : null;
      const text = m == null ? "" : m >= 1000 ? `${(m / 1000).toFixed(1).replace(".", ",")} км` : `${Math.round(m)} м`;
      if (r.dist.textContent !== text) r.dist.textContent = text;
      r.arrow.hidden = m == null || m < 10;
      if (!r.arrow.hidden) r.arrow.style.transform = `rotate(${Math.round(Math.atan2(p.x - me.x, p.z - me.z) * 180 / Math.PI - rot)}deg)`;
    }
  }

  const find = (name) => people().find((p) => p.n === name);
  function nobody() {
    if (!window.DZPeers || !DZPeers.enabled()) say("Обмен с друзьями выключен. Включи его в «Настройках» 2D-карты");
    else say("Друзей на карте сейчас нет");
  }

  function show(name) {
    const p = find(name);
    if (!p || !view()) return nobody();
    picked = p.n;
    view().go(p);
    say(p.off ? `${p.n} не в сети, это последнее место` : `👤 ${p.n}`);
    draw();
  }
  function home() {
    if (!view()) return;
    if (!view().home()) return say("Сначала включи 📡 Live GPS");
    picked = null;
    say("📍 Ты здесь");
    draw();
  }
  // Клавиша перебирает тех, кто в сети, после последнего — снова первый. Никого нет — последние места остальных.
  function next() {
    const all = people(), live = all.filter((p) => !p.off), list = live.length ? live : all;
    if (!list.length) return nobody();
    show(list[(list.findIndex((p) => p.n === picked) + 1) % list.length].n);
  }
  // Без имени — к выбранному, а если никого не выбирали, к ближайшему в сети
  function route(name) {
    const me = typeof window.DZ_PEER_POS === "function" ? window.DZ_PEER_POS() : null;
    if (!me) return say("Сначала включи 📡 Live GPS");
    let p = find(name || picked);
    if (!p) {
      const far = (q) => Math.hypot(q.x - me.x, q.z - me.z);
      p = people().filter((q) => !q.off).sort((a, b) => far(a) - far(b))[0];
    }
    if (!p) return nobody();
    view().route(p);
    say(`🧭 Маршрут до друга: ${p.n}${p.off ? " (последнее место, не в сети)" : ""}`);
  }

  window.DZPeerBar = {
    next, home, route, show, draw,
    // Для строки поиска: друзья, чей ник подходит
    hits(query) {
      const norm = (s) => String(s).toLowerCase().replace(/ё/g, "е").trim();
      const q = norm(query);
      return q ? people().filter((p) => norm(p.n).includes(q)).slice(0, 6) : [];
    },
    // Команда из приложения. true — команда наша
    command(c) {
      if (c === "map_peer") next();
      else if (c === "map_me") home();
      else if (c === "map_peer_route") route();
      else return false;
      return true;
    },
    KEYS: { Numpad6: "map_peer", Numpad7: "map_me", Numpad8: "map_peer_route" },
  };
  if (window.DZPeers) DZPeers.onChange(draw);
  setInterval(() => { if (!box.hidden && !document.hidden) draw(); }, 1000);
})();
