// Трансляция: второе устройство показывает карту хозяина — его ник, друзей, маршрут, метки и фильтры.
// Компьютер отдаёт это программе, устройство забирает оттуда. Свои вкладку и панель устройства не трогаем.
(function () {
  const REMOTE = !["127.0.0.1", "localhost", "::1"].includes(location.hostname);
  const URL_ = "/api/shared";
  const listeners = [];
  const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };

  // ---------- компьютер: отдаём ----------
  if (!REMOTE) {
    let sent = "", off = false;
    const collect = () => {
      const out = {
        name: (localStorage.getItem("dzmap.name") || "").trim().slice(0, 20),
        url: (localStorage.getItem("dzmap.sheet_url") || "").trim(),
        on: localStorage.getItem("dzmap.peer_on") === "1",
        marks: {}, routes: {}, filters: read("dzmap.ui") || {},
      };
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || "";
        if (k.startsWith("dzmap.marks.")) out.marks[k.slice(12)] = read(k) || [];
        else if (k.startsWith("dzmap.route.")) out.routes[k.slice(12)] = read(k);
      }
      return JSON.stringify(out);
    };
    const push = async () => {
      if (off) return;
      const body = collect();
      if (body === sent) return;
      try {
        const r = await fetch(URL_, { method: "POST", headers: { "Content-Type": "application/json" }, body });
        await r.arrayBuffer();
        if (r.ok) sent = body;
        else if (r.status === 404 || r.status === 501) off = true;   // карта открыта не из программы
      } catch {}
    };
    push();
    setInterval(push, 1000);
    window.DZShare = { remote: false, peer: () => null, quiet: () => false, marks: () => [], takeRoute: () => false, note() {}, onChange() {} };
    return;
  }

  // ---------- второе устройство: забираем ----------
  let data = {}, lead = false, busy = false;
  try {
    // Один раз и до остальных скриптов: они сразу читают ник, маршрут и метки
    const x = new XMLHttpRequest();
    x.open("GET", URL_, false);
    x.send();
    if (x.status === 200) data = JSON.parse(x.responseText) || {};
  } catch {}

  const FILTER_KEYS = ["places", "grid", "tiers", "tiersOpacity", "marks", "events", "zones", "usages", "cats", "folded", "lootHi"];
  // Фильтры хозяина кладём в то же хранилище, откуда карта читает слои при открытии
  const storeFilters = (f) => {
    if (!f || typeof f !== "object") return;
    const cur = read("dzmap.ui") || {};
    let changed = false;
    for (const k of FILTER_KEYS) {
      if (!(k in f) || JSON.stringify(cur[k]) === JSON.stringify(f[k])) continue;
      cur[k] = f[k];
      changed = true;
    }
    if (changed) {
      try { localStorage.setItem("dzmap.ui", JSON.stringify(cur)); } catch {}
    }
  };
  storeFilters(data.filters);

  // Начало маршрута «от меня» едет вместе с игроком: из-за него маршрут заново не берём
  const routeSig = (r) => (r && r.pts && r.pts.length
    ? JSON.stringify([r.fromMe ? r.pts.slice(1) : r.pts, r.mode, !!r.fromMe, !!r.off, r.pick || 0]) : "");

  window.DZShare = {
    remote: true,
    // Ник и обмен хозяина. null — у него ник не задан, тогда устройство берёт свои
    peer: () => (data.name ? { name: data.name, url: data.url || "", on: !!data.on } : null),
    // Пока карта на компьютере открыта, место друзьям отправляет он сам
    quiet: () => !!data.name && !lead,
    marks: (key) => ((data.marks && data.marks[key]) || [])
      .filter((m) => m && isFinite(m.x) && isFinite(m.z)).map((m) => ({ ...m, owner: "с компьютера" })),
    filters: () => (data.filters && typeof data.filters === "object" ? data.filters : null),
    // Записать маршрут хозяина, если он поменялся. Построенный здесь иначе не трогаем
    takeRoute(key) {
      const r = (data.routes && data.routes[key]) || null, sig = routeSig(r), seen = "dzmap.share_route." + key;
      try {
        if ((localStorage.getItem(seen) || "") === sig) return false;
        localStorage.setItem(seen, sig);
        if (sig) localStorage.setItem("dzmap.route." + key, JSON.stringify(r));
        else localStorage.removeItem("dzmap.route." + key);
        return true;
      } catch { return false; }
    },
    // Ответ /api/cmds: кто сейчас главный и не поменялось ли что-нибудь у хозяина
    async note(d) {
      lead = !!d.lead;
      if (busy || d.shared === data.v) return;
      busy = true;
      try {
        const r = await fetch(URL_, { cache: "no-store" });
        if (!r.ok) { await r.arrayBuffer(); return; }
        const was = JSON.stringify(this.peer());
        data = (await r.json()) || {};
        storeFilters(data.filters);
        const peerChanged = JSON.stringify(this.peer()) !== was;
        listeners.forEach((fn) => { try { fn(peerChanged); } catch (e) { console.error(e); } });
      } catch {} finally { busy = false; }
    },
    onChange(fn) { listeners.push(fn); },
  };
})();
