// Показывает ход обновления программы, если локальный сервер его сообщает.
(function () {
  const box = document.getElementById("update-live");
  if (!box) return;
  box.innerHTML = '<div></div><div class="bar"><i></i></div>';
  const [line, bar] = box.children, fill = bar.firstChild;
  let shown = "", hideAt = 0;
  async function tick() {
    let next = 3000;   // пока ничего не скачивается, спрашиваем редко
    try {
      const r = await fetch("/api/update", { cache: "no-store" });
      if (!r.ok) { await r.arrayBuffer(); throw new Error("нет статуса"); }
      const d = await r.json();
      const text = d.text || "", busy = typeof d.pct === "number" && !d.ready;
      if (text !== shown) {
        shown = text;
        line.textContent = text;
        hideAt = busy ? 0 : Date.now() + 20000;   // итог висит 20 секунд и карту не закрывает
      }
      bar.hidden = !busy;
      if (busy) { fill.style.width = Math.max(0, Math.min(100, d.pct)) + "%"; next = 700; }
      box.hidden = !text || (hideAt > 0 && Date.now() > hideAt);
    } catch (e) {
      box.hidden = true;
    }
    setTimeout(tick, next);
  }
  tick();
})();
