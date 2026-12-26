// Версия берётся у локального сервера программы, чтобы совпадать с установленной сборкой.
(function () {
  const els = document.querySelectorAll(".app-ver");
  if (!els.length) return;
  fetch("/api/version", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      const v = d && typeof d.version === "string" ? d.version.trim() : "";
      if (v) els.forEach((el) => { el.textContent = "Версия: " + v; });
    })
    .catch(() => {});
})();
