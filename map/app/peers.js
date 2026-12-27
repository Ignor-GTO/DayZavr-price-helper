// Обмен позициями друзей. Работает и на 2D, и на 3D: страница задаёт window.DZ_PEER_POS.
(function () {
  const DEFAULT_URL = "https://script.google.com/macros/s/AKfycbwajvOF4DD0xLyCGlLMEnQVvjFVxOGPWPcY7LuW316L7VkFJMLo6hO2iz7127U3Km2R8w/exec";
  const listeners = [];
  let timer = null;
  let busy = false;
  let others = [];
  let status = "";
  let marksReady = null;

  // На устройстве с трансляцией — ник и обмен хозяина карты
  const host = () => (window.DZShare ? DZShare.peer() : null);
  const nick = () => host()?.name || (localStorage.getItem("dzmap.name") || "").trim().slice(0, 20);
  const url = () => (host() ? host().url : localStorage.getItem("dzmap.sheet_url") || "").trim() || DEFAULT_URL;
  const enabled = () => host() ? host().on : localStorage.getItem("dzmap.peer_on") === "1";

  function setStatus(text) {
    status = text;
    const el = document.getElementById("peer-status");
    if (el) el.textContent = text;
    const live = document.getElementById("peer-live");
    if (live) {
      live.hidden = !enabled();
      live.textContent = text;
    }
  }

  function notify() {
    listeners.forEach((fn) => { try { fn(others); } catch (e) {} });
  }

  function readPos() {
    if (typeof window.DZ_PEER_POS !== "function") return null;
    try {
      const p = window.DZ_PEER_POS();
      if (!p || !isFinite(p.x) || !isFinite(p.z)) return null;
      return p;
    } catch (e) {
      return null;
    }
  }

  async function sync() {
    if (!enabled() || busy) return;
    const me = nick();
    if (!me) {
      others = [];
      notify();
      setStatus("Задай ник — без него обмен не начинается.");
      return;
    }
    busy = true;
    try {
      const qs = new URLSearchParams();
      const pos = readPos();
      if (pos && !(window.DZShare && DZShare.quiet())) {
        qs.set("n", me);
        qs.set("x", String(Math.round(pos.x)));
        qs.set("z", String(Math.round(pos.z)));
        if (typeof pos.h === "number" && isFinite(pos.h)) qs.set("h", String(Math.round(pos.h)));
      }
      const base = url();
      const sep = base.includes("?") ? "&" : "?";
      const r = await fetch(base + sep + qs.toString(), { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const text = await r.text();
      let d;
      try { d = JSON.parse(text); }
      catch { throw new Error("ответ не JSON — проверь доступ «Все» у Apps Script"); }
      marksReady = Array.isArray(d.marks);
      const next = [];
      const take = (list, off) => {
        for (const p of Array.isArray(list) ? list : []) {
          if (!p || !p.n) continue;
          if (typeof p.x !== "number" || typeof p.z !== "number") continue;
          // Свою живую точку рисует Live GPS. Когда игры нет, последняя
          // позиция из таблицы всё равно нужна на карте.
          if (p.n === me && pos) continue;
          next.push({ n: p.n, x: p.x, z: p.z, h: p.h, off: off || p.n === me, me: p.n === me });
        }
      };
      take(d.players, false);
      take(d.offline, true);
      others = next;
      notify();
      const live = next.filter((p) => !p.off).length;
      let textStatus;
      if (!pos) textStatus = "Обмен включён. Включи Live GPS, чтобы друзья видели тебя.";
      else if (live) textStatus = "Друзей на карте: " + live;
      else textStatus = "Обмен включён. Других игроков сейчас нет.";
      if (marksReady === false) textStatus += " Метки не приходят: в таблице старый Apps Script.";
      setStatus(textStatus);
    } catch (e) {
      setStatus("Ошибка связи с таблицей: " + e.message);
    } finally {
      busy = false;
    }
  }

  function start() {
    if (timer) { clearInterval(timer); timer = null; }
    if (!enabled()) {
      others = [];
      notify();
      setStatus("Обмен выключен.");
      return;
    }
    sync();
    timer = setInterval(sync, 2500);
  }

  function ensureOn() {
    if (host()) return host().on;
    if (localStorage.getItem("dzmap.peer_on") === "0") return false;
    if (!nick()) return false;
    localStorage.setItem("dzmap.peer_on", "1");
    return true;
  }

  window.DZPeers = {
    others: () => others.slice(),
    onChange(fn) { listeners.push(fn); },
    start,
    sync,
    ensureOn,
    enabled,
    marksReady: () => marksReady,
    status: () => status,
  };
})();
