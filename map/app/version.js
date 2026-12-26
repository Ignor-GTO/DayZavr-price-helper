// Версия берётся у локального сервера программы, чтобы совпадать с установленной сборкой.
(function () {
  const el = document.getElementById("app-ver");
  if (!el) return;
  fetch("/api/version", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      const v = d && typeof d.version === "string" ? d.version.trim() : "";
      if (v) el.textContent = "Версия: " + v;
    })
    .catch(() => {});
})();
