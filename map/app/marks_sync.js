// Обмен метками через Google Apps Script и вкладку «Метки».
// Свои метки остаются в dzmap.marks.<карта>. Чужие лежат в dzmap.shared_marks.<карта>.
(function () {
  const DEFAULT_URL = "https://script.google.com/macros/s/AKfycbwajvOF4DD0xLyCGlLMEnQVvjFVxOGPWPcY7LuW316L7VkFJMLo6hO2iz7127U3Km2R8w/exec";
  const listeners = [];
  let timer = null;
  let mapKey = "";
  let busy = false;

  // На устройстве с трансляцией — ник и обмен хозяина карты
  const host = () => (window.DZShare ? DZShare.peer() : null);
  const me = () => (host()?.name || localStorage.getItem("dzmap.name") || "Игрок").slice(0, 20);
  const url = () => (host() ? host().url : localStorage.getItem("dzmap.sheet_url")) || DEFAULT_URL;
  const sharing = () => host() ? host().on : localStorage.getItem("dzmap.peer_on") === "1";
  const sharedKey = (key) => "dzmap.shared_marks." + key;

  function shared(key) {
    const own = window.DZShare ? DZShare.marks(key || mapKey) : [];   // метки хозяина трансляции
    if (!sharing()) return own;
    try { return own.concat(JSON.parse(localStorage.getItem(sharedKey(key || mapKey)) || "[]")); }
    catch { return own; }
  }

  function accept(list, key) {
    const mine = me();
    const rows = (Array.isArray(list) ? list : []).filter((m) =>
      m && m.map === key && m.owner && m.owner !== mine && isFinite(m.x) && isFinite(m.z));
    localStorage.setItem(sharedKey(key), JSON.stringify(rows));
    if (key === mapKey) listeners.forEach((fn) => { try { fn(); } catch (e) {} });
  }

  async function call(params) {
    const base = url();
    if (!base) throw new Error("нет ссылки Apps Script");
    const qs = new URLSearchParams(params);
    const sep = base.includes("?") ? "&" : "?";
    const r = await fetch(base + sep + qs.toString(), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const text = await r.text();
    return JSON.parse(text);
  }

  async function pull(key) {
    if (!sharing() || busy) return;
    key = key || mapKey;
    if (!key) return;
    busy = true;
    try {
      const d = await call({ mk: "1" });
      if (Array.isArray(d.marks)) accept(d.marks, key);
      else throw new Error("таблица ещё не принимает метки");
    } finally {
      busy = false;
    }
  }

  async function publish(key, m) {
    if (!sharing() || !m || !m.id) return;
    const d = await call({
      ma: "1",
      n: me(),
      id: String(m.id).slice(0, 24),
      map: key,
      x: Math.round(m.x),
      z: Math.round(m.z),
      nm: String(m.name || "").slice(0, 40),
      nt: String(m.note || "").slice(0, 160),
      ic: String(m.icon || "⭐").slice(0, 8),
      cl: String(m.color || "").slice(0, 16),
      mk: "1",
    });
    if (!Array.isArray(d.marks)) throw new Error("таблица ещё не принимает метки");
    accept(d.marks, key);
  }

  async function remove(key, id) {
    if (!sharing() || !id) return;
    const d = await call({ md: "1", n: me(), id: String(id).slice(0, 24), map: key, mk: "1" });
    if (!Array.isArray(d.marks)) throw new Error("таблица ещё не принимает метки");
    accept(d.marks, key);
  }

  async function clear(key, ids) {
    if (!sharing()) return;
    if (host()) {   // под этим ником в таблице и метки компьютера: убираем только свои
      for (const id of ids || []) if (id) await remove(key, id);
      return;
    }
    const d = await call({ mw: "1", n: me(), map: key, mk: "1" });
    if (!Array.isArray(d.marks)) throw new Error("таблица ещё не принимает метки");
    accept(d.marks, key);
  }

  async function publishAll(key, marks) {
    if (!sharing() || !Array.isArray(marks)) return 0;
    let n = 0;
    for (const m of marks) {
      if (m && m.id) { await publish(key, m); n++; }
    }
    return n;
  }

  function storedMaps() {
    const keys = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i) || "";
      if (k.indexOf("dzmap.marks.") === 0) keys.push(k.slice("dzmap.marks.".length));
    }
    return keys;
  }

  async function publishMine() {
    const name = host()?.name || (localStorage.getItem("dzmap.name") || "").trim();
    if (!name) throw new Error("сначала задай ник");
    localStorage.setItem("dzmap.peer_on", "1");
    let n = 0;
    for (const key of storedMaps()) {
      let list = [];
      try { list = JSON.parse(localStorage.getItem("dzmap.marks." + key) || "[]"); }
      catch { list = []; }
      let changed = false;
      for (const m of list) {
        if (m && !m.id) {
          m.id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
          changed = true;
        }
      }
      if (changed) localStorage.setItem("dzmap.marks." + key, JSON.stringify(list));
      n += await publishAll(key, list);
    }
    if (mapKey) start(mapKey);
    return n;
  }

  function start(key) {
    mapKey = key || mapKey;
    if (timer) { clearInterval(timer); timer = null; }
    if (!sharing() || !mapKey) {
      if (mapKey) localStorage.removeItem(sharedKey(mapKey));
      listeners.forEach((fn) => { try { fn(); } catch (e) {} });
      return;
    }
    const tick = () => { pull(mapKey).catch(() => {}); };
    tick();
    timer = setInterval(tick, 8000);
  }

  window.DZMarks = { shared, onChange(fn) { listeners.push(fn); }, pull, publish, remove, clear, publishAll, publishMine, start };
})();
