// Показывает ход обновления программы, если локальный сервер его сообщает.
(function () {
  const box = document.getElementById("update-live");
  if (!box) return;
  async function tick() {
    try {
      const r = await fetch("/api/update", { cache: "no-store" });
      if (!r.ok) throw new Error("нет статуса");
      const d = await r.json();
      const text = (d && d.text) || "";
      if (!text) {
        box.hidden = true;
        return;
      }
      box.hidden = false;
      const pct = typeof d.pct === "number" ? Math.max(0, Math.min(100, d.pct)) : null;
      box.innerHTML = "";
      const line = document.createElement("div");
      line.textContent = text;
      box.appendChild(line);
      if (pct !== null) {
        const bar = document.createElement("div");
        bar.className = "bar";
        const fill = document.createElement("i");
        fill.style.width = pct + "%";
        bar.appendChild(fill);
        box.appendChild(bar);
      }
    } catch (e) {
      box.hidden = true;
    }
  }
  tick();
  setInterval(tick, 500);
})();
