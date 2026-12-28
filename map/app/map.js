(() => {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, html) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const store = {
    get(k, d) {
      try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch { return d; }
    },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* хранилище недоступно */ } },
  };

  // ---------- справочники ----------
  const USAGE = Object.fromEntries(Object.entries({
    Military: "Военные", MilitaryEast: "Военные (восток)", MilitaryWest: "Военные (запад)", Police: "Полиция",
    Medic: "Медицина", Firefighter: "Пожарные", Prison: "Тюрьма", Hunting: "Охота", Industrial: "Промзона",
    Farm: "Фермы", School: "Школы", Office: "Офисы", Town: "Город", Village: "Деревня", Coast: "Побережье",
    Lunapark: "Парк аттракционов", Historical: "Исторические", ContaminatedArea: "Заражённая зона",
    SeasonalEvent: "Праздничные", Special: "Особые", Underground: "Подземелья",
  }).map(([u, label]) => [u, [label, DZIcons.colors[u]]]));
  // разделы построек (как на iZurvive / xam.nu)
  const USAGE_SECTIONS = [
    ["Военные и силовые", ["Military", "Police", "Prison", "Firefighter"]],
    ["Медицина", ["Medic"]],
    ["Жилые и гражданские", ["Town", "Village", "Office", "School"]],
    ["Промышленность и фермы", ["Industrial", "Farm"]],
    ["Природа и побережье", ["Hunting", "Coast"]],
    ["Особые места", ["Historical", "Lunapark", "ContaminatedArea", "SeasonalEvent"]],
  ];
  const CATS = {
    weapons: "Оружие", clothes: "Одежда", food: "Еда", tools: "Инструменты",
    containers: "Сумки и ёмкости", explosives: "Взрывчатка", books: "Книги", lootdispatch: "Прочее",
  };
  // событие: [подпись, значок, группа]
  const EVENTS = {
    VehicleCivilianSedan: ["Седан Olga 24", "🚗", "veh"], VehicleSedan02: ["Sarka 120", "🚗", "veh"],
    VehicleHatchback02: ["Gunter 2", "🚗", "veh"], VehicleOffroadHatchback: ["Ada 4x4", "🚙", "veh"],
    VehicleOffroad02: ["M1025 (Хамви)", "🚙", "veh"], VehicleTruck01: ["Грузовик M3S", "🚚", "veh"],
    VehicleTransitBus: ["Автобус", "🚌", "veh"], VehicleMotorbike: ["Мотоцикл", "🏍", "veh"],
    VehicleBoat: ["Лодка", "⛵", "veh"], VehicleOffroad: ["Внедорожник", "🚙", "veh"],
    VehicleMilitaryBoat: ["Военный катер", "🚤", "veh"],
    StaticAmbulance: ["Скорая помощь", "🚑", "static"], StaticBoatFishing: ["Рыбацкая лодка", "🎣", "static"],
    StaticBoatMilitary: ["Военная лодка", "⚓", "static"], StaticContainerLocked: ["Запертый контейнер", "🔒", "static"],
    StaticScientist: ["Лагерь учёных", "🔬", "static"],
    StaticHeliCrash: ["Крушение вертолёта", "🚁", "static"], StaticPoliceCar: ["Полицейская машина", "🚓", "static"],
    StaticPoliceSituation: ["Полицейский кордон", "🚨", "static"], StaticMilitaryConvoy: ["Военный конвой", "🪖", "static"],
    StaticTrain: ["Поезд", "🚂", "static"], StaticAirplaneCrate: ["Груз самолёта", "📦", "static"],
    StaticContaminatedArea: ["Заражённая зона (динамическая)", "☣", "static"],
    StaticSantaCrash: ["Сани Санты", "🎅", "static"], StaticChristmasTree: ["Ёлка", "🎄", "static"],
    StaticHeliCrashBig: ["Крушение большого вертолёта", "🚁", "static"],
    StaticWaterTruck: ["Водовоз", "🚛", "static"], ItemBricks: ["Кирпичи", "🧱", "static"],
    StaticBonfire: ["Костёр", "🔥", "static"], ItemPlanks: ["Доски", "🪵", "static"], Loot: ["Лут", "🎒", "static"],
    InfectedVillage: ["Заражённые: деревня", "🧟", "inf"], InfectedSolitude: ["Заражённые: одиночки", "🧟", "inf"],
    InfectedArmy: ["Заражённые: военные", "🧟", "inf"], InfectedCity: ["Заражённые: город", "🧟", "inf"],
    InfectedMedic: ["Заражённые: медики", "🧟", "inf"], InfectedPolice: ["Заражённые: полиция", "🧟", "inf"],
    InfectedFirefighter: ["Заражённые: пожарные", "🧟", "inf"], InfectedPrisoner: ["Заражённые: заключённые", "🧟", "inf"],
    AnimalDeer: ["Олени", "🦌", "ani"], AnimalCow: ["Коровы", "🐄", "ani"], AnimalSheep: ["Овцы", "🐑", "ani"],
    AnimalRoeDeer: ["Косули", "🦌", "ani"], AnimalWolf: ["Волки", "🐺", "ani"], AnimalWildBoar: ["Кабаны", "🐗", "ani"],
    AnimalGoat: ["Козы", "🐐", "ani"], AnimalPig: ["Свиньи", "🐖", "ani"], AnimalBear: ["Медведи", "🐻", "ani"],
  };
  const EVENT_GROUPS = { veh: "Транспорт", static: "События", inf: "Заражённые", ani: "Животные", other: "Прочее" };
  const TERRITORY = {
    wolf: ["Волки", "#ff5d5d"], bear: ["Медведи", "#b07a3c"], zombie: ["Заражённые", "#9ccf3a"],
    red_deer: ["Олени", "#d9a066"], roe_deer: ["Косули", "#e6c08a"], wild_boar: ["Кабаны", "#a0705a"],
    wildboar: ["Кабаны (2)", "#a0705a"], hare: ["Зайцы", "#cfcfcf"], hen: ["Куры", "#ffe08a"],
    cattle: ["Коровы", "#f0f0f0"], domestic_animals: ["Домашние животные", "#e0d0b0"], pig: ["Свиньи", "#ffb0c0"],
    sheep_goat: ["Овцы и козы", "#f5f5dc"], fox: ["Лисы", "#ff8c3a"], reindeer: ["Северные олени", "#c8b8a0"],
    goat: ["Козы", "#e8e0c8"], sheep: ["Овцы", "#f5f5dc"], mouflon: ["Муфлоны", "#b8946a"],
    monitor: ["Вараны", "#8fa86a"], dobermann_shepherd: ["Собаки", "#8a6f5a"],
  };
  const PLACE_TYPES = {
    Capital: "Крупный город", City: "Город", Village: "Деревня", Local: "Местность", Hill: "Высота",
    Camp: "Лагерь", Marine: "Залив", Ruin: "Руины", RailroadStation: "Станция", LocalOffice: "Сельсовет",
  };
  const ICONS = ["⭐", "🏠", "⛺", "🚗", "🎒", "📦", "⚠", "💀", "🎯", "🏁", "💧", "🍖", "🔫", "💊", "🔑", "❓"];
  const COLORS = ["#e0583a", "#ff4d4d", "#ff9533", "#f2d43c", "#58c25a", "#2fb5a8", "#4d8dff", "#8c6cff", "#ff7ab8", "#7a7a7a", "#ffffff", "#222222"];
  const NOTHING = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

  const UI = Object.assign({
    map: null, base: "3d", places: true, grid: true, tiers: false, tiersOpacity: 70,
    usages: [], cats: [], events: [], zones: [], folded: [], lootHi: "", side: true, tab: "layers",
  }, store.get("dzmap.ui", {}));
  const saveUI = () => store.set("dzmap.ui", UI);

  // ---------- состояние ----------
  let map = null, D = null, base = null, tiersLayer = null, gridLayer = null;
  // null — ещё не знаем, отвечает ли приложение; Num 4 на странице только если его нет
  let appCmds = null;
  const groups = {};      // слои событий и зон по ключу
  let placeLayer = null, lootLayer = null, markLayer = null;
  let marks = [];
  const lootTip = L.tooltip({ className: "loot-tip", direction: "top", offset: [0, -6] });

  const maps = (window.DZ_MAPS || []).filter((m) => window.DZ_DATA && window.DZ_DATA[m.key]);

  // ---------- координаты ----------
  const pad = (n, w) => String(Math.max(0, Math.floor(n))).padStart(w, "0");
  const fmtPos = (x, z) => `${pad(x / 100, 3)} ${pad(z / 100, 3)}`;
  const fmtDist = (m) => (m >= 1000 ? `${(m / 1000).toFixed(2)} км` : `${Math.round(m)} м`);
  const toLL = (x, z) => L.latLng(z, x);

  const baseZoom = (d) => d.baseZoom ?? d.maxNative;   // уровень, на котором вся карта = mosaic пикселей

  function makeCRS(d) {
    const a = d.mosaic / (d.size * 2 ** baseZoom(d));
    return L.extend({}, L.CRS.Simple, {
      transformation: new L.Transformation(a, 0, -a, d.mosaic / 2 ** baseZoom(d)),
    });
  }

  function pxPerKm(z) {
    return 1000 * (D.mosaic / (D.size * 2 ** baseZoom(D))) * 2 ** z;
  }

  // Группа меток, которая держит на карте только то, что рядом с экраном. Каждая метка — отдельный
  // слой видеокарты: полтысячи подписей и значков за краем экрана занимали две трети каждого кадра.
  const NearGroup = L.LayerGroup.extend({
    onAdd(m) {
      this._near = new Set();
      m.on("moveend zoomend resize", this._sift, this);
      this._sift();
    },
    onRemove(m) {
      m.off("moveend zoomend resize", this._sift, this);
      for (const layer of this._near) m.removeLayer(layer);
      this._near.clear();
    },
    addLayer(layer) {
      this._layers[this.getLayerId(layer)] = layer;
      if (this._map) this._sift();
      return this;
    },
    _sift() {
      const m = this._map, size = m.getSize();
      if (!size.x || !size.y) return;
      const area = m.getBounds().pad(0.4);
      this.eachLayer((layer) => {
        const near = !(layer instanceof L.Marker) || area.contains(layer.getLatLng());
        if (near === this._near.has(layer)) return;
        if (near) { this._near.add(layer); m.addLayer(layer); }
        else { this._near.delete(layer); m.removeLayer(layer); }
      });
    },
  });

  // ---------- карта ----------
  function openMap(key, view) {
    D = window.DZ_DATA[key];
    UI.map = key;
    saveUI();
    if (map) map.remove();
    Object.keys(groups).forEach((k) => delete groups[k]);
    const W = D.size;
    const bounds = L.latLngBounds([0, 0], [W, W]);
    map = L.map("map", {
      crs: makeCRS(D), minZoom: 0, maxZoom: baseZoom(D) + 3, zoomSnap: 0.25, zoomDelta: 0.5,
      wheelPxPerZoomLevel: 110, preferCanvas: true, attributionControl: false, zoomControl: false,
      maxBounds: bounds.pad(0.25), maxBoundsViscosity: 0.8,
    });
    L.control.zoom({ position: "topright", zoomInTitle: "Приблизить", zoomOutTitle: "Отдалить" }).addTo(map);
    L.control.scale({ imperial: false, maxWidth: 160, position: "bottomright" }).addTo(map);
    const syncMinZoom = () => {
      const z = Math.floor(map.getBoundsZoom(bounds, false) * 4) / 4;
      map.setMinZoom(z);
      if (map.getZoom() < z) map.setZoom(z);
    };
    syncMinZoom();
    map.on("resize", syncMinZoom);
    if (view) map.setView(toLL(view.x, view.z), Math.max(view.zoom, map.getMinZoom()));
    else map.fitBounds(bounds);

    setBase(UI.base, false);
    tiersLayer = L.imageOverlay(`tiles/${key}/tiers.png`, bounds, {
      opacity: UI.tiersOpacity / 100, className: "tiers-img", interactive: false,
    });
    gridLayer = makeGrid();
    placeLayer = new NearGroup();
    for (const p of D.places) {
      L.marker(toLL(p.x, p.z), {
        icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<div class="place ${esc(p.type)}">${esc(p.name)}</div>` }),
        interactive: false, keyboard: false,
      }).addTo(placeLayer);
    }
    placeLayer.addTo(map);
    lootLayer = L.featureGroup().addTo(map);
    lootLayer.on("mouseover", (e) => {
      const o = e.layer.options;
      lootTip.setLatLng(e.layer.getLatLng()).setContent(lootHtml(o.proto, o.at));
      map.openTooltip(lootTip);
    });
    lootLayer.on("mouseout", () => map.closeTooltip(lootTip));
    lootLayer.on("click", (e) => {
      L.DomEvent.stop(e);
      const o = e.layer.options;
      openBuildingPanel(o.proto, o.at);
    });
    markLayer = L.layerGroup().addTo(map);

    map.on("zoomend", onZoom);
    map.on("move zoom resize", () => {
      if (following() && performance.now() - (gps.rulerTs || 0) < 180) return;
      gps.rulerTs = performance.now();
      updateRulers();
    });
    map.on("moveend", saveHash);
    map.on("mousemove", (e) => showCoords(e.latlng));
    map.on("mouseout", () => { $("#coords").textContent = coordsIdle(); });
    map.on("contextmenu", openMenu);
    map.on("click", onMapClick);
    map.on("dblclick", (e) => { if (ruler.on) { L.DomEvent.stop(e); finishRuler(); } });

    buildSideLists();
    applyToggles();
    refreshLoot();
    restoreLootHi();
    loadMarks();
    if (window.DZMarks) DZMarks.start(D.key);
    onZoom();
    $("#coords").textContent = coordsIdle();
    $("#map-select").value = key;
    $("#opt-places").closest("label").style.display = D.places.length ? "" : "none";
    resetRuler();
  }

  // старая «бумажная» подложка убрана; видны «sat» (подписана «Бумажная») и «3d» (подписана «Спутник»)
  function visibleBases() {
    return (D.bases || ["sat"]).filter((b) => b !== "paper");
  }
  function cycleBase() {
    const bs = visibleBases();
    setBase(bs[(bs.indexOf(UI.base) + 1) % bs.length]);
  }

  function setBase(kind, remember = true) {
    const bases = visibleBases();
    document.querySelectorAll("#base-select button").forEach((b) => { b.style.display = bases.includes(b.dataset.base) ? "" : "none"; });
    if (!bases.includes(kind)) { kind = bases[0]; remember = false; }
    if (remember) { UI.base = kind; saveUI(); }
    if (base) map.removeLayer(base);
    base = L.tileLayer(`tiles/${D.key}/${kind}/{z}/{x}/{y}.webp`, {
      tileSize: 256, maxNativeZoom: D.maxNative, minNativeZoom: 0, maxZoom: baseZoom(D) + 3,
      noWrap: true, bounds: L.latLngBounds([0, 0], [D.size, D.size]), errorTileUrl: NOTHING, keepBuffer: 3,
    }).addTo(map);
    base.bringToBack();
    document.querySelectorAll("#base-select button").forEach((b) => b.classList.toggle("on", b.dataset.base === kind));
    publishView();
    $("#map").style.background = kind === "paper" ? "#f2eee2" : "#0c0d10";
    $("#app").classList.toggle("paper", kind === "paper");
    if (gridLayer) gridLayer.redraw();
  }

  function onZoom() {
    const z = map.getZoom();
    const c = map.getContainer();
    for (const n of [2, 3, 4, 5]) c.classList.toggle(`z-lt${n}`, z < n);
    const r = lootRadius();
    if (r !== lootLayer._r) refreshLoot();
    updateRulers();
  }

  // ---------- сетка ----------
  function makeGrid() {
    const Grid = L.GridLayer.extend({
      createTile(coords) {
        const t = document.createElement("canvas");
        const dpr = window.devicePixelRatio || 1;
        const s = this.getTileSize();
        t.width = s.x * dpr; t.height = s.y * dpr;
        const g = t.getContext("2d");
        g.scale(dpr, dpr);
        const nw = map.unproject(coords.scaleBy(s), coords.z);
        const se = map.unproject(coords.add([1, 1]).scaleBy(s), coords.z);
        const x0 = nw.lng, x1 = se.lng, z0 = se.lat, z1 = nw.lat;
        const ppk = pxPerKm(coords.z);
        const ink = UI.base === "paper" ? "60,60,60" : "255,255,255";
        const steps = ppk >= 400 ? [[100, `rgba(${ink},.14)`], [1000, `rgba(${ink},.42)`]] : [[1000, `rgba(${ink},.36)`]];
        for (const [step, color] of steps) {
          g.strokeStyle = color;
          g.lineWidth = step === 1000 ? 1.2 : 1;
          g.beginPath();
          for (let x = Math.ceil(x0 / step) * step; x <= x1; x += step) {
            if (x < 0 || x > D.size) continue;
            const px = Math.round(((x - x0) / (x1 - x0)) * s.x) + 0.5;
            g.moveTo(px, Math.max(0, ((z1 - D.size) / (z1 - z0)) * s.y)); g.lineTo(px, Math.min(s.y, (z1 / (z1 - z0)) * s.y));
          }
          for (let z = Math.ceil(z0 / step) * step; z <= z1; z += step) {
            if (z < 0 || z > D.size) continue;
            const py = Math.round(((z1 - z) / (z1 - z0)) * s.y) + 0.5;
            g.moveTo(Math.max(0, (-x0 / (x1 - x0)) * s.x), py); g.lineTo(Math.min(s.x, ((D.size - x0) / (x1 - x0)) * s.x), py);
          }
          g.stroke();
        }
        return t;
      },
    });
    return new Grid({ tileSize: 256, pane: "overlayPane", zIndex: 5, noWrap: true });
  }

  function updateRulers() {
    const rx = $("#ruler-x"), ry = $("#ruler-y");
    if (!UI.grid || !map) { rx.innerHTML = ry.innerHTML = ""; return; }
    const ppk = pxPerKm(map.getZoom());
    const step = ppk >= 400 ? 100 : 1000;
    const b = map.getBounds();
    const size = map.getSize();
    let hx = "", hy = "";
    const label = (v) => (step === 100 ? pad(v / 100, 3) : pad(v / 1000, 2));
    for (let x = Math.ceil(Math.max(0, b.getWest()) / step) * step; x <= Math.min(D.size, b.getEast()); x += step) {
      const p = map.latLngToContainerPoint([0, x]).x;
      if (p > 30 && p < size.x - 10) hx += `<span class="${step === 100 && x % 1000 ? "minor" : ""}" style="left:${p}px">${label(x)}</span>`;
    }
    for (let z = Math.ceil(Math.max(0, b.getSouth()) / step) * step; z <= Math.min(D.size, b.getNorth()); z += step) {
      const p = map.latLngToContainerPoint([z, 0]).y;
      if (p > 18 && p < size.y - 10) hy += `<span class="${step === 100 && z % 1000 ? "minor" : ""}" style="top:${p}px">${label(z)}</span>`;
    }
    rx.innerHTML = hx; ry.innerHTML = hy;
  }

  // ---------- координаты под курсором ----------
  function coordsIdle() { return `${D.title}  ·  наведите на карту`; }
  function showCoords(ll) {
    const x = ll.lng, z = ll.lat;
    if (x < 0 || z < 0 || x > D.size || z > D.size) { $("#coords").textContent = coordsIdle(); return; }
    let s = `X ${pad(x, 5)}  Y ${pad(z, 5)}   ${fmtPos(x, z)}`;
    if (ruler.on && ruler.pts.length) {
      const last = ruler.pts[ruler.pts.length - 1];
      s += `\nот точки ${fmtDist(map.distance(last, ll))}, азимут ${azimuth(last, ll)}°`;
    }
    $("#coords").textContent = s;
  }

  // ---------- лут ----------
  function lootRadius() {
    const z = map.getZoom();
    return z < 2.5 ? 1.8 : z < 4 ? 3 : z < 5.5 ? 4.5 : 6;
  }

  function lootHtml(p, at) {
    const cat = window.DZ_LOOT_CATALOG;
    const hasImg = cat && cat.protoModels && cat.protoModels[p.name] !== undefined;
    const dots = p.usage.map((u) => `<i style="background:${(USAGE[u] || [0, "#ccc"])[1]}"></i>`).join("");
    const img = hasImg ? `<img src="img/buildings/${encodeURIComponent(p.name)}.webp" alt="">` : "";
    const us = p.usage.map((u) => (USAGE[u] ? USAGE[u][0] : u)).join(", ") || "—";
    return `${dots ? `<div class="lt-dots">${dots}</div>` : ""}${img}<b>${esc(p.name.toLowerCase())}</b>Тип: ${esc(us)}<br>Мест: ${p.points}, макс. вещей: ${p.max || "?"}<br><small>${fmtPos(at[0], at[1])} · клик — список лута</small>`;
  }

  // ---------- карточка здания (xam.nu) ----------
  let tierCtx = null, tierKey = null, curBldg = null;
  function ensureTierCanvas(key) {
    if (tierKey === key && tierCtx) return Promise.resolve(tierCtx);
    return new Promise((res) => {
      const im = new Image();
      im.onload = () => {
        const c = document.createElement("canvas");
        c.width = im.width; c.height = im.height;
        const g = c.getContext("2d", { willReadFrequently: true });
        g.drawImage(im, 0, 0);
        tierCtx = g; tierKey = key;
        res(g);
      };
      im.onerror = () => res(null);
      im.src = `tiles/${key}/tiers.png`;
    });
  }
  function sampleTier(g, x, z) {
    if (!g || !D) return 0;
    const px = Math.min(g.canvas.width - 1, Math.max(0, Math.floor((x / D.size) * g.canvas.width)));
    const py = Math.min(g.canvas.height - 1, Math.max(0, Math.floor((1 - z / D.size) * g.canvas.height)));
    const [r, gr, b, a] = g.getImageData(px, py, 1, 1).data;
    if (a < 30) return 0;
    const pal = [[1, 90, 200, 90], [2, 240, 220, 60], [3, 245, 140, 40], [4, 230, 50, 50], [5, 190, 80, 230]];
    let best = 0, bd = 1e9;
    for (const [t, pr, pg, pb] of pal) {
      const d = (r - pr) ** 2 + (gr - pg) ** 2 + (b - pb) ** 2;
      if (d < bd) { bd = d; best = t; }
    }
    return best;
  }

  function renderBuildingLoot() {
    const listEl = $("#bp-list");
    listEl.innerHTML = "";
    const cat = window.DZ_LOOT_CATALOG;
    if (!curBldg || !cat) return;
    const { p, tier } = curBldg;
    const q = ($("#bp-filter").value || "").trim().toLowerCase();
    const uSet = new Set(p.usage), cSet = new Set(p.cats);
    const byCat = {};
    for (const it of cat.items) {
      if (!it.u.some((u) => uSet.has(u))) continue;
      if (cSet.size && !cSet.has(it.c)) continue;
      if (tier && it.t.length && !it.t.includes(tier)) continue;
      if (q && !it.n.toLowerCase().includes(q) && !it.d.toLowerCase().includes(q) && !it.id.toLowerCase().includes(q)) continue;
      (byCat[it.c] = byCat[it.c] || []).push(it);
    }
    const keys = Object.keys(byCat).sort((a, b) => (CATS[a] || a).localeCompare(CATS[b] || b, "ru"));
    if (!keys.length) { listEl.innerHTML = '<div class="bp-item"><small>Ничего не найдено</small></div>'; return; }
    for (const ck of keys) {
      const arr = byCat[ck];
      const hdr = el("div", "bp-cat", `<span>${esc(CATS[ck] || ck)} (${arr.length})</span><span>−</span>`);
      const box = el("div", "");
      hdr.onclick = () => {
        const hide = box.style.display !== "none";
        box.style.display = hide ? "none" : "";
        hdr.lastChild.textContent = hide ? "+" : "−";
      };
      for (const it of arr) {
        box.append(el("div", "bp-item", `<b>${esc(it.n)}</b>${it.d ? `<small title="${esc(it.d)}">${esc(it.d)}</small>` : ""}`));
      }
      listEl.append(hdr, box);
    }
  }

  async function openBuildingPanel(p, at) {
    const panel = $("#bldg-panel");
    $("#bp-title").textContent = p.name.toLowerCase();
    $("#bp-title").title = p.name;
    const cat = window.DZ_LOOT_CATALOG;
    const modelIdx = cat && cat.protoModels ? cat.protoModels[p.name] : undefined;
    const hasImg = modelIdx !== undefined;
    const wrap = $("#bp-img-wrap");
    wrap.style.display = hasImg ? "" : "none";
    $("#bp-img").hidden = false;
    $("#bp-3d").hidden = true;
    $("#bp-3d").src = "about:blank";
    $("#bp-toggle-3d").classList.remove("on");
    if (hasImg) $("#bp-img").src = `img/buildings/${encodeURIComponent(p.name)}.webp`;
    const g = D && D.tiers ? await ensureTierCanvas(D.key) : null;
    const tier = sampleTier(g, at[0], at[1]);
    const tierEl = $("#bp-tier");
    tierEl.textContent = tier === 5 ? "ОСОБЫЕ" : tier ? `УРОВЕНЬ ${tier}` : "";
    tierEl.style.display = tier ? "" : "none";
    const tags = $("#bp-tags");
    tags.innerHTML = "";
    for (const u of p.usage) {
      const bg = (USAGE[u] && USAGE[u][1]) || "#ccc";
      const sp = el("span", "bp-tag", esc(u));
      sp.style.background = bg;
      tags.append(sp);
    }
    $("#bp-filter").value = "";
    curBldg = { p, at, tier, modelIdx };
    renderBuildingLoot();
    panel.hidden = false;
    setTimeout(() => map && map.invalidateSize(), 50);
  }
  function setCard3D(on) {
    if (!curBldg || curBldg.modelIdx === undefined) return;
    $("#bp-img").hidden = on;
    $("#bp-3d").hidden = !on;
    $("#bp-3d").src = on ? `bldg3d.html?m=${curBldg.modelIdx}` : "about:blank";
    $("#bp-toggle-3d").classList.toggle("on", on);
  }
  function openBuildingModal(mode) {
    if (!curBldg || curBldg.modelIdx === undefined) return;
    $("#bm-title").textContent = curBldg.p.name.toLowerCase();
    $("#bm-img").src = `img/buildings/${encodeURIComponent(curBldg.p.name)}.webp`;
    setModalMode(mode);
    $("#bldg-modal").hidden = false;
  }
  function setModalMode(mode) {
    const is3d = mode === "3d";
    $("#bm-img").hidden = is3d;
    $("#bm-3d").hidden = !is3d;
    $("#bm-3d").src = is3d && curBldg ? `bldg3d.html?m=${curBldg.modelIdx}` : "about:blank";
    $("#bm-tab-img").classList.toggle("on", !is3d);
    $("#bm-tab-3d").classList.toggle("on", is3d);
  }
  function closeBuildingModal() {
    $("#bldg-modal").hidden = true;
    $("#bm-3d").src = "about:blank";
  }
  $("#bp-toggle-3d").onclick = () => setCard3D($("#bp-3d").hidden);
  $("#bp-zoom").onclick = () => openBuildingModal($("#bp-3d").hidden ? "img" : "3d");
  $("#bp-img").onclick = () => openBuildingModal("img");
  $("#bm-tab-img").onclick = () => setModalMode("img");
  $("#bm-tab-3d").onclick = () => setModalMode("3d");
  $("#bm-close").onclick = closeBuildingModal;
  $("#bldg-modal").onclick = (e) => { if (e.target.id === "bldg-modal") closeBuildingModal(); };
  $("#bp-close").onclick = () => { $("#bp-3d").src = "about:blank"; $("#bldg-panel").hidden = true; setTimeout(() => map && map.invalidateSize(), 50); };
  $("#bp-filter").oninput = renderBuildingLoot;

  // Точка лута со значком. Рисуется на том же холсте: зданий тысячи, отдельные элементы тормозили бы.
  const LootIcon = L.CircleMarker.extend({
    _updatePath() {
      const r = this._renderer;
      if (!r._drawing || this._empty()) return;
      const s = this.options.size;
      r._ctx.globalAlpha = 1;
      r._ctx.drawImage(this.options.img, this._point.x - s / 2, this._point.y - s / 2, s, s);
    },
  });
  DZIcons.loaded.then(() => refreshLoot());

  function refreshLoot() {
    if (!lootLayer) return;
    lootLayer.clearLayers();
    const r = lootRadius();
    lootLayer._r = r;
    if (!UI.usages.length) return;
    const on = new Set(UI.usages);
    const cats = new Set(UI.cats);
    // Общий холст карты: отдельный холст перекрывался маршрутом, и постройки переставали нажиматься.
    const renderer = map.getRenderer(lootLayer);
    const size = r < 2 ? 0 : r < 4 ? 14 : r < 6 ? 18 : 22;   // издалека значок не разобрать, там точки
    const icons = [];
    for (const at of D.loot) {
      const p = D.lootProtos[at[2]];
      const u = p.usage.find((x) => on.has(x));
      if (!u) continue;
      if (cats.size && !p.cats.some((c) => cats.has(c))) continue;
      const b = DZIcons.building(p, u);
      const color = b && b.color !== "#fff" ? b.color : (USAGE[u] || [0, "#ccc"])[1];
      const img = size && b && !(b.minor && size < 18) && DZIcons.canvas(b, size);
      if (img) {
        icons.push(new LootIcon(toLL(at[0], at[1]), { renderer, radius: size / 2, weight: 1, img, size, proto: p, at }));
        continue;
      }
      L.circleMarker(toLL(at[0], at[1]), {
        renderer, radius: r, color: "#f7f3e3", weight: 1, opacity: 0.85,
        fillColor: color, fillOpacity: 0.95, proto: p, at,
      }).addTo(lootLayer);
    }
    for (const ic of icons) ic.addTo(lootLayer);   // значки поверх точек
  }

  // ---------- события и зоны ----------
  function eventLayer(name) {
    const [label, icon] = EVENTS[name] || [name, "•"];
    const g = new NearGroup();
    const isGas = name === "StaticContaminatedArea";
    const renderer = g._canvas = isGas ? L.canvas({ padding: 0.3 }) : null;
    for (const [x, z] of D.events[name]) {
      if (isGas) {
        L.circle(toLL(x, z), { radius: 120, renderer, color: "#c4ff3a", weight: 2, fillOpacity: 0.16, dashArray: "6 4" })
          .bindTooltip(`${esc(label)}<br><small>радиус 120 м · ${fmtPos(x, z)}</small>`).addTo(g);
      }
      L.marker(toLL(x, z), {
        icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<div class="ev-icon">${DZIcons.event(name, icon)}</div>` }),
        keyboard: false,
      }).bindTooltip(`${esc(label)}<br><small>${fmtPos(x, z)}</small>`, { direction: "top", offset: [0, -12] }).addTo(g);
    }
    return g;
  }

  function zoneLayer(key) {
    const g = L.layerGroup();
    const renderer = g._canvas = L.canvas({ padding: 0.3 });
    if (key === "areas") {
      for (const a of D.areas) {
        L.circle(toLL(a.x, a.z), { radius: a.r, renderer, color: "#c4ff3a", weight: 2, fillOpacity: 0.18, dashArray: "6 4" })
          .bindTooltip(`☣ Заражённая зона<br><small>${esc(a.name)} · радиус ${Math.round(a.r)} м</small>`).addTo(g);
      }
    } else if (key === "spawns") {
      for (const [x, z, grp] of D.spawns) {
        L.circleMarker(toLL(x, z), { radius: 5, renderer, color: "#fff", weight: 1, fillColor: "#3ddc84", fillOpacity: 0.9 })
          .bindTooltip(`Спавн игрока${grp ? ` · ${esc(grp)}` : ""}<br><small>${fmtPos(x, z)}</small>`).addTo(g);
      }
    } else if (key.startsWith("terr:")) {
      const kind = key.slice(5);
      const [label, color] = TERRITORY[kind] || [kind, "#ccc"];
      for (const [x, z, r, zname] of D.territories[kind]) {
        L.circle(toLL(x, z), { radius: r, renderer, color, weight: 1, fillOpacity: 0.12 })
          .bindTooltip(`${esc(label)}${zname ? ` · ${esc(zname)}` : ""}`).addTo(g);
      }
    }
    return g;
  }

  // Leaflet оставляет холст слоя на карте и после снятия слоя: убираем вместе
  function dropLayer(layer) {
    map.removeLayer(layer);
    if (layer._canvas) map.removeLayer(layer._canvas);
  }
  function toggleGroup(key, on, make) {
    if (on) {
      if (!groups[key]) groups[key] = make();
      groups[key].addTo(map);
    } else if (groups[key]) {
      dropLayer(groups[key]);
    }
  }

  // ---------- панель ----------
  function checkRow(parent, { label, on, count, dot, ico, change }) {
    const l = el("label", "chk");
    const i = el("input");
    i.type = "checkbox";
    i.checked = on;
    i.addEventListener("change", () => change(i.checked));
    l.append(i);
    if (dot && !ico) { const d = el("span", "dot"); d.style.background = dot; l.append(d); }
    if (ico) l.append(el("span", "ico", ico));
    l.append(el("span", "", esc(label)));
    if (count != null) l.append(el("span", "n", count));
    parent.append(l);
    return i;
  }

  const foldedSet = () => new Set(UI.folded || []);
  function rememberFold(key, folded) {
    const next = foldedSet();
    if (folded) next.add(key); else next.delete(key);
    UI.folded = [...next];
    saveUI();
  }
  function syncMaster(master, boxes) {
    if (!master) return;
    const n = boxes.filter((b) => b.checked).length;
    master.checked = boxes.length > 0 && n === boxes.length;
    master.indeterminate = n > 0 && n < boxes.length;
  }
  function addFoldHead(parent, title, key, boxes, setAll) {
    const h = el("h3", "fold");
    h.dataset.fold = key;
    h.dataset.foldInit = "1";
    const lab = el("label", "fold-all");
    const master = el("input");
    master.type = "checkbox";
    master.title = "Включить или выключить всю категорию";
    lab.append(master);
    lab.addEventListener("click", (e) => e.stopPropagation());
    master.addEventListener("change", () => {
      setAll(master.checked);
      for (const b of boxes) b.checked = master.checked;
      syncMaster(master, boxes);
    });
    h.append(el("span", "fold-title", title), lab);
    const body = el("div", "list");
    parent.append(h, body);
    const folded = foldedSet().has(key);
    h.classList.toggle("folded", folded);
    body.style.display = folded ? "none" : "";
    h.addEventListener("click", () => {
      const now = !h.classList.contains("folded");
      h.classList.toggle("folded", now);
      body.style.display = now ? "none" : "";
      rememberFold(key, now);
    });
    return { body, master, boxes };
  }

  function buildSideLists() {
    const ev = $("#event-list");
    const veh = $("#veh-list");
    ev.innerHTML = "";
    veh.innerHTML = "";
    const names = Object.keys(D.events);
    const groupOrder = [...Object.keys(EVENT_GROUPS).filter((g) => g !== "veh"), "veh"];
    for (const grp of groupOrder) {
      const list = names.filter((n) => ((EVENTS[n] || [])[2] || "other") === grp)
        .sort((a, b) => (EVENTS[a] || [a])[0].localeCompare((EVENTS[b] || [b])[0], "ru"));
      if (!list.length) continue;
      const boxes = [];
      const block = addFoldHead(grp === "veh" ? veh : ev, EVENT_GROUPS[grp], "ev:" + grp, boxes, (on) => {
        for (const n of list) {
          setIn(UI.events, n, on);
          toggleGroup("ev:" + n, on, () => eventLayer(n));
        }
      });
      for (const n of list) {
        const [label, icon] = EVENTS[n] || [n, "•"];
        const cb = checkRow(block.body, {
          label, ico: DZIcons.event(n, icon), count: D.events[n].length, on: UI.events.includes(n),
          change(v) {
            setIn(UI.events, n, v);
            toggleGroup("ev:" + n, v, () => eventLayer(n));
            syncMaster(block.master, boxes);
          },
        });
        boxes.push(cb);
      }
      syncMaster(block.master, boxes);
    }
    const zl = $("#zone-list");
    zl.innerHTML = "";
    const zones = [];
    if (D.areas.length) zones.push(["areas", "Заражённые зоны (статичные)", D.areas.length, "#c4ff3a"]);
    if (D.spawns.length) zones.push(["spawns", "Спавны игроков", D.spawns.length, "#3ddc84"]);
    for (const k of Object.keys(D.territories)) {
      const [label, color] = TERRITORY[k] || [k, "#ccc"];
      zones.push(["terr:" + k, "Территории: " + label.toLowerCase(), D.territories[k].length, color]);
    }
    const zoneBoxes = [];
    for (const [k, label, n, color] of zones) {
      zoneBoxes.push(checkRow(zl, {
        label, count: n, dot: color, on: UI.zones.includes(k),
        change(v) {
          setIn(UI.zones, k, v);
          toggleGroup("zone:" + k, v, () => zoneLayer(k));
          syncMaster($("#zones-head .fold-all input"), zoneBoxes);
        },
      }));
    }
    const zonesHead = $("#tab-layers h3[data-fold='zones']");
    if (zonesHead) {
      zonesHead.id = "zones-head";
      let master = zonesHead.querySelector(".fold-all input");
      if (!master) {
        const title = zonesHead.textContent.trim();
        zonesHead.textContent = "";
        const lab = el("label", "fold-all");
        master = el("input");
        master.type = "checkbox";
        master.title = "Включить или выключить всю категорию";
        lab.append(master);
        lab.addEventListener("click", (e) => e.stopPropagation());
        zonesHead.append(el("span", "fold-title", title), lab);
      }
      master.onchange = () => {
        for (let i = 0; i < zones.length; i++) {
          const k = zones[i][0];
          setIn(UI.zones, k, master.checked);
          zoneBoxes[i].checked = master.checked;
          toggleGroup("zone:" + k, master.checked, () => zoneLayer(k));
        }
        syncMaster(master, zoneBoxes);
      };
      syncMaster(master, zoneBoxes);
    }

    const ul = $("#usage-list");
    ul.innerHTML = "";
    const counts = {};
    for (const at of D.loot) for (const u of D.lootProtos[at[2]].usage) counts[u] = (counts[u] || 0) + 1;
    const known = new Set(USAGE_SECTIONS.flatMap((s) => s[1]));
    const sections = USAGE_SECTIONS.map(([t, list]) => [t, list.filter((u) => counts[u])]);
    const rest = Object.keys(counts).filter((u) => !known.has(u));
    if (rest.length) sections.push(["Прочее", rest]);
    for (const [title, list] of sections) {
      if (!list.length) continue;
      const boxes = [];
      const block = addFoldHead(ul, title, "loot:" + title, boxes, (on) => {
        for (const u of list) setIn(UI.usages, u, on);
        refreshLoot();
      });
      for (const u of list) {
        const [label, color] = USAGE[u] || [u, "#ccc"];
        boxes.push(checkRow(block.body, {
          label, dot: color, ico: DZIcons.usage(u, color), count: counts[u], on: UI.usages.includes(u),
          change(v) { setIn(UI.usages, u, v); refreshLoot(); syncMaster(block.master, boxes); },
        }));
      }
      syncMaster(block.master, boxes);
    }
    const cl = $("#cat-list");
    cl.innerHTML = "";
    const have = new Set(D.lootProtos.flatMap((p) => p.cats));
    for (const c of Object.keys(CATS).filter((c) => have.has(c))) {
      const b = el("button", UI.cats.includes(c) ? "on" : "", CATS[c]);
      b.addEventListener("click", () => {
        const v = !UI.cats.includes(c);
        setIn(UI.cats, c, v);
        b.classList.toggle("on", v);
        refreshLoot();
      });
      cl.append(b);
    }
    for (const h of document.querySelectorAll("#tab-layers h3, #tab-loot h3")) {
      if (h.dataset.foldInit || h.textContent.trim() === "Подложка") continue;
      h.dataset.foldInit = "1";
      h.classList.add("fold");
      if (!h.dataset.fold) h.dataset.fold = "h:" + h.textContent.trim();
      if (!h.querySelector(".fold-title")) {
        const title = h.textContent.trim();
        h.textContent = "";
        h.append(el("span", "fold-title", title));
      }
      const apply = (folded) => {
        h.classList.toggle("folded", folded);
        for (let node = h.nextElementSibling; node && node.tagName !== "H3" && node.id !== "veh-list"; node = node.nextElementSibling) {
          node.style.display = folded ? "none" : "";
        }
      };
      apply(foldedSet().has(h.dataset.fold));
      h.addEventListener("click", () => {
        const folded = !h.classList.contains("folded");
        apply(folded);
        rememberFold(h.dataset.fold, folded);
      });
    }
  }

  function setIn(arr, v, on) {
    const i = arr.indexOf(v);
    if (on && i < 0) arr.push(v);
    if (!on && i >= 0) arr.splice(i, 1);
    saveUI();
  }

  function applyToggles() {
    $("#opt-places").checked = UI.places;
    $("#opt-grid").checked = UI.grid;
    $("#opt-tiers").checked = UI.tiers;
    $("#tiers-opacity").value = UI.tiersOpacity;
    map.getContainer().classList.toggle("no-places", !UI.places);
    if (UI.grid) gridLayer.addTo(map); else map.removeLayer(gridLayer);
    if (UI.tiers && D.tiers) tiersLayer.addTo(map); else map.removeLayer(tiersLayer);
    $("#tiers-legend").classList.toggle("on", UI.tiers);
    $("#opt-tiers").closest("label").style.display = D.tiers ? "" : "none";
    for (const n of UI.events) if (D.events[n]) toggleGroup("ev:" + n, true, () => eventLayer(n));
    for (const k of UI.zones) {
      const ok = k === "areas" ? D.areas.length : k === "spawns" ? D.spawns.length : D.territories[k.slice(5)];
      if (ok) toggleGroup("zone:" + k, true, () => zoneLayer(k));
    }
    updateRulers();
  }

  function flip(opt) {
    UI[opt] = !UI[opt];
    saveUI();
    applyToggles();
  }

  // ---------- поиск ----------
  const norm = (s) => s.toLowerCase().replace(/ё/g, "е").trim();

  function parseCoords(q) {
    const m = q.match(/^\s*(\d{1,5}(?:[.,]\d+)?)\s*[\s,;:/x×]\s*(\d{1,5}(?:[.,]\d+)?)\s*$/i);
    if (!m) return null;
    let x = parseFloat(m[1].replace(",", ".")), z = parseFloat(m[2].replace(",", "."));
    if (m[1].length <= 3 && m[2].length <= 3) { x *= 100; z *= 100; }
    if (x > D.size || z > D.size) return null;
    return { x, z };
  }

  function searchResults(q) {
    const box = $("#search-results");
    box.innerHTML = "";
    const n = norm(q);
    if (!n) { box.classList.remove("on"); return []; }
    const out = [];
    const c = parseCoords(q);
    if (c) out.push({ label: `Перейти к ${fmtPos(c.x, c.z)}`, kind: `X ${Math.round(c.x)} · Y ${Math.round(c.z)}`, x: c.x, z: c.z, zoom: baseZoom(D) - 0.5, pulse: true });
    for (const p of window.DZPeerBar ? DZPeerBar.hits(q) : []) {
      out.push({ label: `👤 ${p.n}`, kind: p.off ? "друг · не в сети" : "друг · в сети", peer: p.n });
    }
    const hits = D.places.filter((p) => norm(p.name).includes(n) || norm(p.aka || "").includes(n))
      .sort((a, b) => (norm(a.name).startsWith(n) || norm(a.aka || "").startsWith(n) ? 0 : 1) - (norm(b.name).startsWith(n) || norm(b.aka || "").startsWith(n) ? 0 : 1) || a.name.localeCompare(b.name, "ru"));
    for (const p of hits.slice(0, 12)) {
      out.push({ label: p.name, kind: PLACE_TYPES[p.type] || p.type, x: p.x, z: p.z, zoom: p.type === "Capital" ? 4 : p.type === "City" ? 4.5 : 5 });
    }
    for (const m of marks.filter((m) => norm(m.name || "").includes(n)).slice(0, 6)) {
      out.push({ label: `${m.icon} ${m.name}`, kind: "моя метка", x: m.x, z: m.z, zoom: 5 });
    }
    for (const it of lootHits(n)) {
      out.push({ label: it.n, kind: "лут · " + lootBuildings(it).length + " зд.", loot: it });
    }
    if (!out.length) box.append(el("div", "", '<small>Ничего не найдено</small>'));
    out.forEach((r, i) => {
      const d = el("div", i === 0 ? "sel" : "", `<span>${esc(r.label)}</span><small>${esc(r.kind)}</small>`);
      d.addEventListener("mousedown", (e) => { e.preventDefault(); pickSearch(r); });
      box.append(d);
    });
    box.classList.add("on");
    return out;
  }

  let found = [];
  function lootHits(n) {
    const cat = window.DZ_LOOT_CATALOG;
    if (!cat || !cat.items || n.length < 2) return [];
    return cat.items.filter((it) => norm(it.n).includes(n) || norm(it.id).includes(n))
      .sort((a, b) => (norm(a.n).startsWith(n) ? 0 : 1) - (norm(b.n).startsWith(n) ? 0 : 1) || a.n.localeCompare(b.n, "ru"))
      .slice(0, 8);
  }
  function itemSpawnsIn(proto, it) {
    if (!it.u.some((u) => proto.usage.includes(u))) return false;
    if (proto.cats.length && !proto.cats.includes(it.c)) return false;
    return true;
  }
  function lootBuildings(it) {
    const ok = new Set();
    D.lootProtos.forEach((p, i) => { if (itemSpawnsIn(p, it)) ok.add(i); });
    return D.loot.filter((at) => ok.has(at[2]));
  }
  let lootHiLayer = null;
  function clearLootHi(forget) {
    if (lootHiLayer && map) dropLayer(lootHiLayer);
    lootHiLayer = null;
    if (forget) { UI.lootHi = ""; saveUI(); }
  }
  function highlightLoot(it, move) {
    if (!map || !it) return;
    clearLootHi(false);
    const pts = lootBuildings(it);
    lootHiLayer = L.layerGroup();
    const renderer = lootHiLayer._canvas = L.canvas({ padding: 0.4 });
    const bounds = [];
    for (const at of pts) {
      const mk = L.circleMarker(toLL(at[0], at[1]), {
        renderer, radius: 11, color: "#fff4c8", weight: 3, opacity: 1,
        fillColor: "#ff7a2f", fillOpacity: 0.95, proto: D.lootProtos[at[2]], at,
      });
      mk.on("click", (e) => { L.DomEvent.stop(e); openBuildingPanel(D.lootProtos[at[2]], at); });
      mk.addTo(lootHiLayer);
      bounds.push(toLL(at[0], at[1]));
    }
    lootHiLayer.addTo(map);
    UI.lootHi = it.id;
    saveUI();
    $("#search-results").classList.remove("on");
    $("#search").blur();
    if (move && bounds.length) map.fitBounds(L.latLngBounds(bounds), { padding: [36, 36], maxZoom: 5 });
    toast(pts.length ? `${it.n}: подсвечено зданий ${pts.length}` : `${it.n}: на этой карте не появляется`);
  }
  function restoreLootHi() {
    if (!UI.lootHi || !window.DZ_LOOT_CATALOG) return;
    const it = DZ_LOOT_CATALOG.items.find((x) => x.id === UI.lootHi);
    if (it) highlightLoot(it, false);
  }
  function pickSearch(r) {
    if (r.peer) { $("#search").blur(); $("#search-results").classList.remove("on"); DZPeerBar.show(r.peer); }
    else if (r.loot) highlightLoot(r.loot, true);
    else { clearLootHi(true); goTo(r); }
  }
  function goTo(r) {
    map.flyTo(toLL(r.x, r.z), Math.max(map.getZoom(), r.zoom), { duration: 0.8 });
    const p = L.marker(toLL(r.x, r.z), { icon: L.divIcon({ className: "", iconSize: [0, 0], html: '<div class="pulse"></div>' }), interactive: false }).addTo(map);
    setTimeout(() => map && map.hasLayer(p) && map.removeLayer(p), 4200);
    $("#search-results").classList.remove("on");
    $("#search").blur();
  }

  // ---------- метки ----------
  const marksKey = () => `dzmap.marks.${D.key}`;
  function loadMarks() {
    marks = store.get(marksKey(), []);
    drawMarks();
  }
  function saveMarks() { store.set(marksKey(), marks); drawMarks(); }
  function shareMark(m) { if (window.DZMarks) DZMarks.publish(D.key, m).catch(() => {}); }
  function unshareMark(id) { if (window.DZMarks) DZMarks.remove(D.key, id).catch(() => {}); }
  function sharedMarks() { return window.DZMarks ? DZMarks.shared(D.key) : []; }

  // Игроки лежат в своих слоях выше всех меток: иначе в толпе меток их не видно.
  function topPane(name, z) {
    if (!map.getPane(name)) map.createPane(name).style.zIndex = z;
    return name;
  }

  function markHtml(cls, color, icon, title) {
    return `<div class="mark"><div class="${cls}" style="background:${color}"><span>${icon}</span></div>${title ? `<div class="pin-label">${esc(title)}</div>` : ""}</div>`;
  }

  function drawMarks() {
    markLayer.clearLayers();
    for (const m of marks) {
      const mk = L.marker(toLL(m.x, m.z), {
        draggable: true, keyboard: false,
        icon: L.divIcon({
          className: "", iconSize: [0, 0],
          html: markHtml("pin", m.color, m.icon, m.name),
        }),
      }).addTo(markLayer);
      mk.bindTooltip(`${esc(m.name || "Метка")}${m.note ? `<br><small>${esc(m.note)}</small>` : ""}<br><small>${fmtPos(m.x, m.z)}</small>`, { direction: "top", offset: [0, m.name ? -58 : -36] });
      mk.on("click", () => editMark(m));
      mk.on("dragend", () => {
        const ll = mk.getLatLng();
        m.x = Math.round(ll.lng); m.z = Math.round(ll.lat);
        saveMarks();
        shareMark(m);
      });
    }
    const others = sharedMarks();
    for (const m of others) {
      const title = (m.name || "Метка") + " · " + m.owner;
      const mk = L.marker(toLL(m.x, m.z), {
        draggable: false, keyboard: false,
        icon: L.divIcon({
          className: "", iconSize: [0, 0],
          html: markHtml("pin shared", m.color || "#ff7a2f", esc(m.icon || "⭐"), title),
        }),
      }).addTo(markLayer);
      mk.bindTooltip(`${esc(title)}${m.note ? `<br><small>${esc(m.note)}</small>` : ""}<br><small>${fmtPos(m.x, m.z)}</small>`, { direction: "top", offset: [0, -58] });
      mk.on("click", () => goTo({ x: m.x, z: m.z, zoom: 5 }));
    }
    const list = $("#mark-list");
    list.innerHTML = "";
    if (!marks.length && !others.length) list.append(el("div", "empty", "Меток пока нет. Правый клик по карте → «Поставить метку»."));
    for (const m of marks) {
      const row = el("div", "", `<span class="ico" style="background:${m.color}">${m.icon}</span><span class="t"><b>${esc(m.name || "Метка")}</b><small>${fmtPos(m.x, m.z)}${m.note ? " · " + esc(m.note) : ""}</small></span>`);
      const e = el("button", "icon", "✎");
      e.title = "Изменить";
      e.addEventListener("click", (ev) => { ev.stopPropagation(); editMark(m); });
      row.append(e);
      row.addEventListener("click", () => goTo({ x: m.x, z: m.z, zoom: 5 }));
      list.append(row);
    }
    for (const m of others) {
      const row = el("div", "shared-mark", `<span class="ico" style="background:${m.color || "#ff7a2f"}">${esc(m.icon || "⭐")}</span><span class="t"><b>${esc(m.name || "Метка")}</b><small>${esc(m.owner)} · ${fmtPos(m.x, m.z)}${m.note ? " · " + esc(m.note) : ""}</small></span>`);
      row.addEventListener("click", () => goTo({ x: m.x, z: m.z, zoom: 5 }));
      list.append(row);
    }
  }

  let editing = null;
  function editMark(m, isNew) {
    editing = { m, isNew };
    $("#dlg-title").textContent = isNew ? "Новая метка" : "Метка";
    $("#dlg-name").value = m.name || "";
    $("#dlg-note").value = m.note || "";
    $("#dlg-pos").textContent = `Координаты: ${fmtPos(m.x, m.z)}  (X ${Math.round(m.x)}, Y ${Math.round(m.z)})`;
    $("#dlg-delete").style.display = isNew ? "none" : "";
    const icons = $("#dlg-icons"), colors = $("#dlg-colors");
    icons.innerHTML = colors.innerHTML = "";
    for (const i of ICONS) {
      const b = el("button", i === m.icon ? "on" : "", i);
      b.type = "button";
      b.addEventListener("click", () => { m.icon = i; icons.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); });
      icons.append(b);
    }
    for (const c of COLORS) {
      const b = el("button", c === m.color ? "on" : "");
      b.type = "button";
      b.style.setProperty("--c", c);
      b.addEventListener("click", () => { m.color = c; colors.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); });
      colors.append(b);
    }
    $("#dlg").hidden = false;
    setTimeout(() => $("#dlg-name").focus(), 30);
  }

  function addMark(x, z) {
    const last = marks[marks.length - 1];
    const m = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), x: Math.round(x), z: Math.round(z), name: "", note: "", icon: last ? last.icon : "⭐", color: last ? last.color : COLORS[0] };
    editMark(m, true);
  }

  function closeDlg() { $("#dlg").hidden = true; editing = null; }

  // ---------- линейка ----------
  const ruler = { on: false, pts: [], line: null, live: null, layer: null };
  function resetRuler() {
    if (ruler.layer && map) map.removeLayer(ruler.layer);
    ruler.on = false; ruler.pts = []; ruler.layer = null; ruler.line = null; ruler.live = null;
    if (map) { map.getContainer().classList.remove("measuring"); map.doubleClickZoom.enable(); }
    $("#measure-info").classList.remove("on");
    $("#ruler-btn").classList.remove("on");
  }
  function startRuler(from) {
    resetRuler();
    ruler.on = true;
    ruler.layer = L.layerGroup().addTo(map);
    ruler.line = L.polyline([], { color: "#ffd23c", weight: 3, dashArray: "8 6" }).addTo(ruler.layer);
    ruler.live = L.polyline([], { color: "#ffd23c", weight: 2, opacity: 0.6 }).addTo(ruler.layer);
    map.getContainer().classList.add("measuring");
    map.doubleClickZoom.disable();
    $("#ruler-btn").classList.add("on");
    if (from) addRulerPoint(from);
    rulerInfo();
  }
  function azimuth(a, b) {
    const deg = (Math.atan2(b.lng - a.lng, b.lat - a.lat) * 180) / Math.PI;
    return Math.round((deg + 360) % 360);
  }
  function addRulerPoint(ll) {
    const prev = ruler.pts[ruler.pts.length - 1];
    if (prev && map.latLngToContainerPoint(prev).distanceTo(map.latLngToContainerPoint(ll)) < 5) return;
    ruler.pts.push(ll);
    ruler.line.setLatLngs(ruler.pts);
    L.circleMarker(ll, { radius: 4, color: "#000", weight: 1, fillColor: "#ffd23c", fillOpacity: 1 }).addTo(ruler.layer);
    if (prev) {
      const mid = L.latLng((prev.lat + ll.lat) / 2, (prev.lng + ll.lng) / 2);
      L.tooltip({ permanent: true, direction: "center", className: "m-label" })
        .setLatLng(mid).setContent(`${fmtDist(map.distance(prev, ll))} · ${azimuth(prev, ll)}°`).addTo(ruler.layer);
    }
    rulerInfo();
  }
  function rulerTotal() {
    let t = 0;
    for (let i = 1; i < ruler.pts.length; i++) t += map.distance(ruler.pts[i - 1], ruler.pts[i]);
    return t;
  }
  function rulerInfo(done) {
    const info = $("#measure-info");
    info.classList.add("on");
    info.textContent = ruler.pts.length < 2
      ? "Линейка: кликайте по карте. Двойной клик или Esc — закончить."
      : `Всего ${fmtDist(rulerTotal())} · точек ${ruler.pts.length}${done ? " · R — новая линейка" : " · двойной клик — закончить"}`;
  }
  function finishRuler() {
    if (!ruler.on) return;
    ruler.on = false;
    ruler.live.setLatLngs([]);
    map.getContainer().classList.remove("measuring");
    setTimeout(() => map.doubleClickZoom.enable(), 300);
    if (ruler.pts.length < 2) resetRuler(); else rulerInfo(true);
  }

  function onMapClick(e) {
    hideMenu();
    if (ruler.on) addRulerPoint(e.latlng);
  }

  // ---------- контекстное меню ----------
  // ---------- навигатор по дорогам ----------
  const routeLayer = L.layerGroup();
  let routeState = { pts: [], mode: "car" };
  let routeRes = null;
  let routeAlts = [];
  let routePlanKey = "";
  let routeAlong = 0;
  let routePieces = [];

  function setRouteStart(x, z) {
    dropHidden();
    routeState.fromMe = false;
    if (!routeState.pts.length) routeState.pts = [{ x, z }];
    else routeState.pts[0] = { x, z };
    rebuildRoute();
  }
  function routeFromMe(x, z) {
    if (!gps.pos) { toast("Сначала включи 📡 Live GPS"); return; }
    const me = { x: gps.pos[0], z: gps.pos[1] };
    if (x !== undefined) routeState.pts = [me, { x, z }];
    else if (routeState.pts.length >= 2) routeState.pts[0] = me;
    else return;
    routeState.fromMe = true;
    routeState.off = false;
    gps.routeAt = { x: me.x, z: me.z, t: performance.now() };
    rebuildRoute();
  }
  // Ctrl + средняя кнопка на игровой карте: «route_to:x:z:мойX:мойZ»
  function routeToGameCursor(cmd) {
    const [x, z, mx, mz] = cmd.split(":").slice(1).map(Number);
    if (!map || !D || ![x, z, mx, mz].every(Number.isFinite)) return;
    gps.reach = {};
    if (gps.course) gps.course.wrongAt = 0;
    routeState.pts = [{ x: mx, z: mz }, { x, z }];
    routeState.fromMe = true;
    routeState.off = false;
    gps.routeAt = { x: mx, z: mz, t: performance.now() };
    rebuildRoute();
    toast(`🚩 Маршрут до ${x} ${z}`, 3000);
  }
  // Стереть маршрут с экрана: линия, метки, карточка, полоса сверху, подсказка в игре
  function wipeRoute() {
    routeRes = null;
    routeAlong = 0;
    routePieces = [];
    routeLayer.clearLayers();
    $("#route-card").hidden = true;
    const alts = $("#rt-alts");
    if (alts) { alts.hidden = true; alts.innerHTML = ""; }
    renderRouteHud(null);
    updateTurnHint();
  }
  // Num 5: убрать маршрут. Точки запоминаются, повторное нажатие строит его заново оттуда, где стоишь.
  function toggleRoute() {
    if (routeState.pts.length < 2) { toast("Маршрута нет"); return; }
    routeState.off = !routeState.off;
    gps.reach = {};
    if (gps.course) gps.course.wrongAt = 0;
    if (!routeState.off && routeState.fromMe && gps.pos) routeFromMe(); else rebuildRoute();
    toast(routeState.off ? "Маршрут убран. Num 5 — построить снова" : "Маршрут построен заново", 3000);
  }
  // Num 9: основной маршрут или запасной, если он есть
  function switchAltRoute() {
    if (routeState.pts.length < 2) { toast("Маршрута нет"); return; }
    if (routeState.off) { toast("Маршрут убран. Num 5 — построить снова"); return; }
    if (!routeAlts || routeAlts.length < 2) { toast("Другого маршрута нет"); return; }
    routeState.pick = routeState.pick === 1 ? 0 : 1;
    rebuildRoute();
    toast(routeState.pick === 1 ? "Альтернативный маршрут" : "Основной маршрут");
  }
  // Новый маршрут не должен собираться из точек убранного
  function dropHidden() {
    if (routeState.off) { routeState.pts = []; routeState.off = false; }
  }
  // Доехал до точки — она исчезает: дальше ведём к следующей, после последней маршрут убирается целиком
  function dropReachedPoint() {
    const R = window.DZ_ROUTER, P = routeState.pts;
    if (!R || !gps.pos || P.length < 2) return false;
    const [x, z] = gps.pos, now = performance.now();
    const got = R.reachedNext(gps.reach, routeState, routeRes, x, z, now);
    if (!got) return false;
    if (got === "end") {
      clearRoute();
      toast("🏁 Вы прибыли", 5000);
      return true;
    }
    routeState.pts = [{ x, z }, ...P.slice(2)];
    routeState.fromMe = true;
    gps.routeAt = { x, z, t: now };
    rebuildRoute();
    toast(`✓ Точка пройдена, осталось: ${P.length - 2}`, 3000);
    return true;
  }
  // Пока едешь — старт маршрута следует за GPS, маршрут пересчитывается
  function followRouteFromMe() {
    if (routeState.off || dropReachedPoint()) return;
    if (!routeState.fromMe || routeState.pts.length < 2 || !gps.pos) return;
    const [x, z] = gps.pos;
    const last = gps.routeAt, now = performance.now();
    const loc = routeRes && window.DZ_ROUTER && DZ_ROUTER.locateOnRoute(routeRes.pts, x, z);
    // Пока едем по линии, маршрут не пересчитываем: линия и полоса сами едут за игроком.
    if (loc && loc.off < 35) { updateRouteProgress(); return; }
    // Стоим в стороне от дороги — маршрут тот же, считать его заново каждые 2 секунды незачем.
    if (last && (now - last.t < 2000 || Math.hypot(x - last.x, z - last.z) < 15)) return;
    gps.routeAt = { x, z, t: now };
    routeState.pts[0] = { x, z };
    rebuildRoute();
  }
  function setRouteEnd(x, z) {
    dropHidden();
    if (!routeState.pts.length && gps.pos) return routeFromMe(x, z);
    if (!routeState.pts.length) { routeState.pts = [{ x, z }]; toast("Укажите точку отправления (ПКМ → Маршрут отсюда)"); }
    else if (routeState.pts.length === 1) routeState.pts.push({ x, z });
    else routeState.pts[routeState.pts.length - 1] = { x, z };
    rebuildRoute();
  }
  function addRouteVia(x, z) {
    dropHidden();
    if (routeState.pts.length < 2) return setRouteEnd(x, z);
    routeState.pts.splice(routeState.pts.length - 1, 0, { x, z });
    rebuildRoute();
  }
  function clearRoute() {
    routeState.pts = [];
    routeState.off = false;
    routeState.pick = 0;
    routePlanKey = "";
    wipeRoute();
    if (window.DZ_ROUTER) DZ_ROUTER.saveRoute(D.key, null);
  }
  // Список точек маршрута: порядок обхода меняется ↑ ↓, лишние промежуточные точки удаляются ✕
  function renderRoutePoints() {
    const box = $("#rt-points");
    if (!box) return;
    const P = routeState.pts;
    if (P.length < 2) { box.innerHTML = ""; return; }
    const label = (i) => (i === 0 ? "А" : i === P.length - 1 ? "Б" : String(i));
    box.innerHTML = P.map((p, i) => `<div class="rt-pt">
        <span class="rt-pt-n">${label(i)}</span>
        <span class="rt-pt-c">${Math.round(p.x)} ${Math.round(p.z)}</span>
        <button data-act="up" data-i="${i}" ${i < 2 ? "disabled" : ""} title="Раньше в маршруте">↑</button>
        <button data-act="down" data-i="${i}" ${i === 0 || i > P.length - 2 ? "disabled" : ""} title="Позже в маршруте">↓</button>
        <button data-act="del" data-i="${i}" ${i === 0 || i === P.length - 1 ? "disabled" : ""} title="Удалить точку">✕</button>
      </div>`).join("");
  }
  $("#rt-points")?.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-act]");
    if (!b) return;
    const i = +b.dataset.i, P = routeState.pts;
    if (b.dataset.act === "up" && i >= 2) [P[i - 1], P[i]] = [P[i], P[i - 1]];
    else if (b.dataset.act === "down" && i <= P.length - 2 && i >= 1) [P[i], P[i + 1]] = [P[i + 1], P[i]];
    else if (b.dataset.act === "del" && i >= 1 && i <= P.length - 2) P.splice(i, 1);
    else return;
    rebuildRoute();
  });

  function fmtHudDist(m) {
    if (m < 1000) return `${Math.round(m)} м`;
    return `${(m / 1000).toFixed(1).replace(".", ",")} км`;
  }
  function waypointAlongs(res) {
    const R = window.DZ_ROUTER;
    if (res.cum && res.cum.length === routeState.pts.length) return res.cum;
    return res.cum = routeState.pts.map((p) => {
      const loc = R && R.locateOnRoute(res.pts, p.x, p.z);
      return loc ? loc.along : 0;
    });
  }
  let hudHtml = "", hudAt = 0;
  function renderRouteHud(res, loc) {
    const hud = $("#route-hud");
    const wrap = $("#map-wrap");
    if (!hud) return;
    const P = routeState.pts;
    if (!res || P.length < 2) {
      hud.hidden = true;
      hud.innerHTML = hudHtml = "";
      wrap?.classList.remove("route-on");
      return;
    }
    const now = performance.now();
    if (loc && hudHtml && now - hudAt < 250) return;
    hudAt = now;
    const cum = waypointAlongs(res);
    const total = res.dist || cum[cum.length - 1] || 1;
    const along = loc && loc.off < 45 ? loc.along : 0;
    let next = P.length - 1;
    for (let i = 1; i < P.length; i++) {
      if (cum[i] > along + 25) { next = i; break; }
    }
    const startLbl = routeState.fromMe ? "Я" : "А";
    const marks = P.map((p, i) => {
      const pct = (cum[i] / total) * 100;
      const left = i === 0 ? 0 : Math.max(0, cum[i] - along);
      const lbl = i === 0 ? startLbl : `${String(i).padStart(2, "0")} · ${fmtHudDist(left)}`;
      const cls = cum[i] <= along + 25 && i < P.length - 1 ? "done" : i === next ? "next" : "";
      return `<div class="rh-pt ${cls}" style="left:calc(28px + (100% - 56px) * ${pct / 100})"><i></i><span>${lbl}</span></div>`;
    }).join("");
    const fill = Math.max(0, Math.min(100, (along / total) * 100));
    const html =
      `<div class="rh-side"><div class="rh-kicker"><i></i>МАРШРУТ</div><div class="rh-now">Точка ${next}</div></div>` +
      `<div class="rh-track"><div class="rh-line"><b style="width:${fill.toFixed(1)}%"></b></div>${marks}</div>`;
    if (html !== hudHtml) hud.innerHTML = hudHtml = html;
    hud.hidden = false;
    wrap?.classList.add("route-on");
  }
  function drawRouteGeometry(res) {
    routeLayer.clearLayers();
    routeState.pts.forEach((pt, idx) => {
      const isA = idx === 0, isB = idx === routeState.pts.length - 1 && routeState.pts.length > 1;
      if (isA && routeState.fromMe && gps.on) return;
      const cls = isA ? "a" : isB ? "b" : "v";
      const lbl = isA ? "А" : isB ? "Б" : String(idx);
      const mk = L.marker([pt.z, pt.x], {
        draggable: true,
        icon: L.divIcon({ className: "", html: `<div class="rt-pin ${cls}">${lbl}</div>`, iconSize: [24, 24], iconAnchor: [12, 12] }),
      }).addTo(routeLayer);
      mk.on("dragend", () => {
        const ll = mk.getLatLng();
        routeState.pts[idx] = { x: ll.lng, z: ll.lat };
        if (idx === 0) routeState.fromMe = false;
        rebuildRoute();
      });
    });
    drawAltRoute();
    drawRouteLines(res);
  }
  // Невыбранный вариант — тонкая сиреневая линия. Нажатие выбирает его
  function drawAltRoute() {
    if (!routeAlts || routeAlts.length < 2) return;
    const pick = routeState.pick === 1 ? 1 : 0;
    const other = routeAlts[pick === 1 ? 0 : 1];
    if (!other || !other.pts || other.pts.length < 2) return;
    const line = L.polyline(other.pts.map((p) => [p.z, p.x]), {
      color: "#c4b5fd", weight: 3, opacity: 0.88, interactive: true,
    }).addTo(routeLayer);
    line.on("click", (e) => {
      L.DomEvent.stop(e);
      routeState.pick = pick === 1 ? 0 : 1;
      rebuildRoute();
    });
  }
  function routeTime(res) {
    return routeState.mode === "foot" ? (res.eta?.walk || 0) : (res.eta?.car || 0);
  }
  function routeDiff(res, base) {
    const R = window.DZ_ROUTER;
    const dd = res.dist - base.dist, dt = routeTime(res) - routeTime(base);
    const distTxt = dd >= 1000
      ? `+${(dd / 1000).toFixed(1).replace(".", ",")} км`
      : `+${Math.max(0, Math.round(dd))} м`;
    if (Math.abs(dt) < 30) return distTxt;
    return `${distTxt} · ${dt > 0 ? "+" : "−"}${R.fmtTime(Math.abs(dt))}`;
  }
  function renderRouteAlts() {
    const box = $("#rt-alts");
    const R = window.DZ_ROUTER;
    if (!box || !R) return;
    if (!routeAlts || routeAlts.length < 2) { box.hidden = true; box.innerHTML = ""; return; }
    const pick = routeState.pick === 1 ? 1 : 0;
    const base = routeAlts[0];
    box.hidden = false;
    box.innerHTML = routeAlts.map((r, i) => {
      const diff = i === 0 ? "" : ` <span class="rt-diff">${routeDiff(r, base)}</span>`;
      return `<button type="button" class="rt-alt${i === pick ? " on" : ""}" data-pick="${i}">`
        + `<b>${i + 1} · ${R.fmtDist(r.dist)}</b>`
        + `<small>${R.fmtTime(routeTime(r))}${diff}</small></button>`;
    }).join("");
  }
  // Линия нарезана на куски по 24 точки. Пока едешь, меняется только кусок под колёсами:
  // раньше весь маршрут создавался и рисовался заново каждые 6 метров.
  function drawRouteLines(res) {
    const R = window.DZ_ROUTER;
    for (const p of routePieces) { routeLayer.removeLayer(p.out); routeLayer.removeLayer(p.line); }
    routePieces = [];
    if (!res || !R) return;
    let along = 0;
    for (const seg of res.segs) {
      for (let s = 0; s < seg.pts.length - 1; s += 23) {
        const pts = seg.pts.slice(s, s + 24).map(([x, z]) => [z, x]);
        const at = [along];
        for (let i = 1; i < pts.length; i++) at.push(along += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
        routePieces.push({
          pts, at, state: "full",
          out: L.polyline(pts, { color: "#000", weight: 7, opacity: 0.55, interactive: false }),
          line: L.polyline(pts, {
            color: R.CLS_COLOR[seg.cls] || "#38bdf8", weight: seg.cls === 0 ? 3 : 4.5, opacity: 0.95,
            dashArray: seg.cls === 0 ? "6 6" : null, interactive: false,
          }),
        });
      }
    }
    for (const p of routePieces) p.out.addTo(routeLayer);
    for (const p of routePieces) p.line.addTo(routeLayer);
  }
  function trimRouteLines(along) {
    for (const p of routePieces) {
      const n = p.at.length - 1;
      const state = p.at[n] <= along ? "gone" : p.at[0] < along ? "part" : "full";
      if (state === p.state && state !== "part") continue;
      if (state === "gone") {
        routeLayer.removeLayer(p.out); routeLayer.removeLayer(p.line);
      } else {
        let pts = p.pts;
        if (state === "part") {
          let i = 1;
          while (i < n && p.at[i] <= along) i++;
          const a = p.pts[i - 1], b = p.pts[i], t = (along - p.at[i - 1]) / (p.at[i] - p.at[i - 1] || 1);
          pts = [[a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], ...p.pts.slice(i)];
        }
        p.out.setLatLngs(pts); p.line.setLatLngs(pts);
        if (p.state === "gone") { p.out.addTo(routeLayer).bringToBack(); p.line.addTo(routeLayer); }
      }
      p.state = state;
    }
  }
  function updateRouteProgress() {
    if (!routeRes || !gps.pos || !window.DZ_ROUTER) return;
    const loc = DZ_ROUTER.locateOnRoute(routeRes.pts, gps.pos[0], gps.pos[1]);
    const along = loc && loc.off < 45 ? loc.along : 0;
    if (Math.abs(along - routeAlong) >= 6 || (along === 0 && routeAlong !== 0)) {
      routeAlong = along;
      trimRouteLines(along);
    }
    renderRouteHud(routeRes, loc);
  }

  function rebuildRoute() {
    if (map && !map.hasLayer(routeLayer)) routeLayer.addTo(map);
    routeAlong = 0;
    const R = window.DZ_ROUTER;
    if (!R || !routeState.pts.length) { wipeRoute(); return; }
    const plan = JSON.stringify([routeState.fromMe ? routeState.pts.slice(1) : routeState.pts, routeState.mode, !!routeState.fromMe]);
    if (routePlanKey && plan !== routePlanKey) routeState.pick = 0;
    routePlanKey = plan;
    if (routeState.pick !== 1) routeState.pick = 0;
    R.saveRoute(D.key, routeState);
    if (routeState.off) { wipeRoute(); return; }

    $("#rt-car").classList.toggle("on", routeState.mode === "car");
    $("#rt-foot").classList.toggle("on", routeState.mode === "foot");
    $("#rt-me").classList.toggle("on", !!routeState.fromMe);
    const card = $("#route-card");
    card.hidden = false;
    renderRoutePoints();

    if (routeState.pts.length < 2) {
      routeRes = null;
      routeAlts = [];
      drawRouteGeometry(null);
      renderRouteAlts();
      $("#rt-summary").innerHTML = "Точка <b>А</b> выбрана.<small>ПКМ по карте → «Маршрут сюда»</small>";
      $("#rt-steps").innerHTML = "";
      $("#rt-steps").hidden = true;
      renderRouteHud(null);
      updateTurnHint();
      return;
    }
    routeAlts = R.findRouteOptions(D.key, routeState.pts, routeState.mode, D.places);
    if (routeState.pick >= routeAlts.length) routeState.pick = 0;
    R.saveRoute(D.key, routeState);
    const res = routeAlts[routeState.pick] || null;
    routeRes = res;
    if (!res) {
      routeAlts = [];
      drawRouteGeometry(null);
      renderRouteAlts();
      $("#rt-summary").innerHTML = "Для этой карты дорожный граф не собран.";
      $("#rt-steps").innerHTML = "";
      renderRouteHud(null);
      updateTurnHint();
      return;
    }
    drawRouteGeometry(res);
    renderRouteAlts();
    renderRouteHud(res);
    updateTurnHint();
    $("#rt-summary").hidden = true;
    $("#rt-summary").innerHTML = "";
    const st = $("#rt-steps");
    st.innerHTML = "";
    for (const mv of res.maneuvers) {
      const row = el("div", "", `<span class="rt-dir">${mv.dir}</span><span>${esc(mv.text)}</span><span class="rt-d">${R.fmtDist(mv.dist)}</span>`);
      row.addEventListener("click", () => map.panTo([mv.z, mv.x]));
      st.append(row);
    }
    if (gps.on && gps.pos) updateRouteProgress();
  }
  $("#rt-car").addEventListener("click", () => { routeState.mode = "car"; rebuildRoute(); });
  $("#rt-foot").addEventListener("click", () => { routeState.mode = "foot"; rebuildRoute(); });
  $("#rt-swap").addEventListener("click", () => { if (routeState.pts.length >= 2) { routeState.fromMe = false; routeState.pts.reverse(); rebuildRoute(); } });
  $("#rt-me").addEventListener("click", () => {
    if (routeState.fromMe) { routeState.fromMe = false; rebuildRoute(); }
    else routeFromMe();
  });
  $("#rt-clear").addEventListener("click", clearRoute);
  $("#rt-alts")?.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-pick]");
    if (!b) return;
    const pick = +b.dataset.pick;
    if (pick === (routeState.pick || 0)) return;
    routeState.pick = pick;
    rebuildRoute();
  });
  $("#rt-steps-toggle").addEventListener("click", () => {
    const st = $("#rt-steps");
    st.hidden = !st.hidden;
    $("#rt-steps-toggle").textContent = st.hidden ? "Показать манёвры ▾" : "Скрыть манёвры ▴";
  });
  setTimeout(() => {
    const saved = window.DZ_ROUTER && DZ_ROUTER.loadSaved(D.key);
    if (saved && saved.pts && saved.pts.length) { routeState = saved; rebuildRoute(); }
  }, 50);

  function openMenu(e) {
    const ll = e.latlng, x = ll.lng, z = ll.lat;
    if (x < 0 || z < 0 || x > D.size || z > D.size) return;
    const m = $("#ctx");
    m.innerHTML = "";
    const item = (text, fn, cls) => {
      const d = el("div", cls || "", text);
      if (fn) d.addEventListener("click", () => { hideMenu(); fn(); });
      m.append(d);
    };
    if (gps.pos) item("📡 Маршрут от меня сюда", () => routeFromMe(x, z));
    item(`X ${pad(x, 5)}  Y ${pad(z, 5)}  ·  ${fmtPos(x, z)}`, null, "head");
    item("🚩 Маршрут отсюда", () => setRouteStart(x, z));
    item("🏁 Маршрут сюда", () => setRouteEnd(x, z));
    if (routeState.pts.length >= 2) item("➕ Через эту точку", () => addRouteVia(x, z));
    item("📍 Поставить метку", () => addMark(x, z));
    item("🌐 3D-вид с этого места", () => { location.href = `3d.html?map=${D.key}#${Math.round(x)},${Math.round(z)}`; });
    item("📏 Измерить отсюда", () => startRuler(ll));
    if (ruler.on) item("✔ Закончить измерение", finishRuler);
    else if (ruler.pts.length) item("✖ Убрать линейку", resetRuler);
    item("📋 Копировать координаты", () => copy(fmtPos(x, z)));
    item("📋 Копировать в метрах", () => copy(`${Math.round(x)} ${Math.round(z)}`));
    item("🎯 Центр сюда", () => map.panTo(ll));
    const ev = e.originalEvent;
    m.classList.add("on");
    const w = m.offsetWidth, h = m.offsetHeight;
    m.style.left = Math.min(ev.clientX, innerWidth - w - 6) + "px";
    m.style.top = Math.min(ev.clientY, innerHeight - h - 6) + "px";
  }
  function hideMenu() { $("#ctx").classList.remove("on"); }

  function copy(text) {
    const done = () => toast("Скопировано: " + text);
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
    } else fallbackCopy(text, done);
  }
  function fallbackCopy(text, done) {
    const t = el("textarea");
    t.value = text;
    document.body.append(t);
    t.select();
    try { document.execCommand("copy"); done(); } catch { toast(text); }
    t.remove();
  }

  let toastTimer = 0;
  function toast(text, ms = 2200) {
    const t = $("#toast");
    t.textContent = text;
    t.classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("on"), ms);
  }

  // ---------- адрес страницы ----------
  let hashTimer = 0;
  function saveHash() {
    if (!map) return;
    const write = () => {
      const c = map.getCenter();
      history.replaceState(null, "", `#${D.key}/${map.getZoom()}/${Math.round(c.lng)}/${Math.round(c.lat)}`);
      publishView();
    };
    if (following()) {
      if (hashTimer) return;
      hashTimer = setTimeout(() => { hashTimer = 0; write(); }, 250);
      return;
    }
    write();
  }

  // Ответ обязательно дочитываем: под каждый непрочитанный WebView2 держит буфер 2 МБ,
  // при отправке 5 раз в секунду за полтора часа набегало 26 ГБ и карта вставала.
  const ping = (url) => fetch(url, { cache: "no-store" }).then((r) => r.arrayBuffer()).catch(() => {});

  let viewPub = 0;
  function publishView() {
    if (REMOTE || !map || !D) return;
    clearTimeout(viewPub);
    viewPub = setTimeout(() => {
      const c = map.getCenter();
      const q = new URLSearchParams({
        set: "1", map: D.key, zoom: String(map.getZoom()),
        x: String(Math.round(c.lng)), z: String(Math.round(c.lat)),
        base: UI.base || "", follow: gps.follow ? "1" : "0", rot: gps.rot ? "1" : "0", who: who(),
      });
      ping("/api/view?" + q.toString());
    }, 80);
  }

  // «Следить», «Курс» и выбранный друг общие: нажатие на втором устройстве уходит компьютеру, а его состояние приходит с видом карты
  let viewSeen = "", zoomSeen = 0, buttonsHold = 0;
  function shareButtons() {
    if (!REMOTE) return;                      // компьютер отдаёт их вместе с видом, см. publishView
    buttonsHold = performance.now() + 2500;   // пока компьютер не ответил, его старое состояние не слушаем
    ping(`/api/buttons?follow=${gps.follow ? 1 : 0}&rot=${gps.rot ? 1 : 0}&who=${encodeURIComponent(who())}`);
  }
  // Фильтры слоёв и лута берём с основной карты. Своё нажатие на устройстве держится,
  // пока хозяин сам не поменяет фильтры.
  let hostFilterSig = "";
  function applyHostFilters() {
    if (!REMOTE || !window.DZShare || !DZShare.filters) return;
    const f = DZShare.filters();
    if (!f || !Object.keys(f).length) return;
    const sig = JSON.stringify(f);
    if (sig === hostFilterSig) return;
    hostFilterSig = sig;
    const wasEvents = UI.events.slice();
    const wasZones = UI.zones.slice();
    const wasHi = UI.lootHi || "";
    if ("places" in f) UI.places = !!f.places;
    if ("grid" in f) UI.grid = !!f.grid;
    if ("tiers" in f) UI.tiers = !!f.tiers;
    if (typeof f.tiersOpacity === "number") UI.tiersOpacity = f.tiersOpacity;
    if (Array.isArray(f.events)) UI.events = f.events.map(String);
    if (Array.isArray(f.zones)) UI.zones = f.zones.map(String);
    if (Array.isArray(f.usages)) UI.usages = f.usages.map(String);
    if (Array.isArray(f.cats)) UI.cats = f.cats.map(String);
    if (Array.isArray(f.folded)) UI.folded = f.folded.map(String);
    if (typeof f.lootHi === "string") UI.lootHi = f.lootHi;
    saveUI();
    if (!map || !D) return;
    for (const n of wasEvents) if (!UI.events.includes(n)) toggleGroup("ev:" + n, false);
    for (const k of wasZones) if (!UI.zones.includes(k)) toggleGroup("zone:" + k, false);
    buildSideLists();
    applyToggles();
    refreshLoot();
    if ((UI.lootHi || "") !== wasHi) {
      if (UI.lootHi) restoreLootHi();
      else clearLootHi(false);
    }
  }
  function applyButtons(d) {
    if (typeof d.who === "string" && window.DZPeerBar) DZPeerBar.setWho(d.who);
    const follow = typeof d.follow === "boolean" ? d.follow : gps.follow;
    const rot = typeof d.rot === "boolean" ? d.rot : gps.rot;
    if (follow === gps.follow && rot === gps.rot) return;
    gps.follow = follow;
    gps.rot = rot;
    updateGpsUi();
    setMapRotation(viewHeading());
  }
  async function pollShareView() {
    if (!REMOTE || !map) return;
    try {
      const r = await fetch("/api/view", { cache: "no-store" });
      if (!r.ok) return;
      const d = await r.json();
      const held = performance.now() < buttonsHold;
      if (d && !held) applyButtons(d);
      if (!d || !d.map || !window.DZ_DATA[d.map]) return;
      const key = [d.map, d.zoom, d.x, d.z, d.base || ""].join("/");
      if (key === viewSeen) return;
      viewSeen = key;
      const zoomed = +d.zoom !== zoomSeen;
      zoomSeen = +d.zoom;
      if (d.map !== D.key) openMap(d.map, { zoom: +d.zoom, x: +d.x, z: +d.z });
      else if (gps.follow && (who() ? DZPeerBar.track() : gps.live && gps.target)) {   // за игроком едем сами, так плавнее. С компьютера берём масштаб
        if (zoomed) map.setView(map.getCenter(), +d.zoom, { animate: false });
      } else if (!held) map.setView(toLL(+d.x, +d.z), +d.zoom, { animate: false });
      if (d.base && d.base !== UI.base) setBase(d.base, false);
    } catch {}
  }
  function readHash() {
    const m = location.hash.match(/^#(\w+)\/([\d.]+)\/(\d+)\/(\d+)/);
    return m ? { key: m[1], view: { zoom: +m[2], x: +m[3], z: +m[4] } } : null;
  }

  // ---------- кнопки и клавиши ----------
  function wire() {
    const sel = $("#map-select");
    for (const m of maps) sel.append(new Option(m.title, m.key));
    sel.addEventListener("change", () => {
      document.querySelector('#top-tabs .tt[data-view="map"]')?.click();
      openMap(sel.value);
    });

    document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
    document.querySelectorAll("#base-select button").forEach((b) => b.addEventListener("click", () => setBase(b.dataset.base)));
    $("#open-3d").addEventListener("click", () => {
      const c = map.getCenter();
      location.href = `3d.html?map=${D.key}#${Math.round(c.lng)},${Math.round(c.lat)}`;
    });
    $("#opt-places").addEventListener("change", () => flip("places"));
    $("#opt-grid").addEventListener("change", () => flip("grid"));
    $("#opt-tiers").addEventListener("change", () => flip("tiers"));
    $("#tiers-opacity").addEventListener("input", (e) => {
      UI.tiersOpacity = +e.target.value;
      tiersLayer.setOpacity(UI.tiersOpacity / 100);
      saveUI();
    });
    $("#loot-all").addEventListener("click", () => {
      UI.usages = [...new Set(D.lootProtos.flatMap((p) => p.usage))];
      saveUI(); buildSideLists(); refreshLoot();
    });
    $("#loot-none").addEventListener("click", () => { UI.usages = []; saveUI(); buildSideLists(); refreshLoot(); });

    const s = $("#search");
    s.addEventListener("input", () => { found = searchResults(s.value); });
    s.addEventListener("focus", () => { if (s.value) found = searchResults(s.value); });
    s.addEventListener("blur", () => setTimeout(() => $("#search-results").classList.remove("on"), 150));
    s.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && found.length) pickSearch(found[0]);
      if (e.key === "Escape") { s.value = ""; $("#search-results").classList.remove("on"); s.blur(); clearLootHi(true); }
    });

    $("#mark-center").addEventListener("click", () => { const c = map.getCenter(); addMark(c.lng, c.lat); });
    $("#ruler-btn").addEventListener("click", () => (ruler.on || ruler.pts.length ? resetRuler() : startRuler()));
    $("#mark-export").addEventListener("click", exportMarks);
    $("#mark-send")?.addEventListener("click", () => {
      if (!window.DZMarks) return;
      DZMarks.publishMine().then((n) => toast(n ? `В таблицу отправлено меток: ${n}` : "Своих меток пока нет")).catch((err) => toast("Метки не отправлены: " + err.message));
    });
    $("#mark-import").addEventListener("change", importMarks);
    $("#mark-clear").addEventListener("click", () => {
      if (marks.length && confirm(`Удалить все метки на карте ${D.title} (${marks.length})?`)) {
        const ids = marks.map((m) => m.id);
        marks = [];
        saveMarks();
        if (window.DZMarks) DZMarks.clear(D.key, ids).catch(() => {});
      }
    });

    $("#dlg-form").addEventListener("submit", (e) => {
      e.preventDefault();
      if (!editing) return;
      const { m, isNew } = editing;
      m.name = $("#dlg-name").value.trim();
      m.note = $("#dlg-note").value.trim();
      if (isNew) marks.push(m);
      saveMarks();
      shareMark(m);
      closeDlg();
    });
    $("#dlg-cancel").addEventListener("click", () => { closeDlg(); drawMarks(); });
    $("#dlg-delete").addEventListener("click", () => {
      if (!editing) return;
      const gone = editing.m;
      marks = marks.filter((x) => x !== gone);
      saveMarks();
      if (gone && gone.id) unshareMark(gone.id);
      closeDlg();
    });
    $("#dlg").addEventListener("mousedown", (e) => { if (e.target.id === "dlg") { closeDlg(); drawMarks(); } });

    $("#hide-side").addEventListener("click", () => toggleSide(false));
    $("#show-side").addEventListener("click", () => toggleSide(true));
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#ctx")) hideMenu();
      const a = e.target.closest("a[data-mark]");
      if (a) {
        e.preventDefault();
        const [x, z] = a.dataset.mark.split(",").map(Number);
        map.closePopup();
        addMark(x, z);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (!$("#dlg").hidden) { if (e.key === "Escape") { closeDlg(); drawMarks(); } return; }
      if (e.target.matches("input, textarea, select")) return;
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.code === "Numpad4") {
        e.preventDefault();
        if (appCmds === false) toggleSide(!UI.side);
        return;
      }
      if (e.code === "Numpad5") {
        e.preventDefault();
        if (appCmds === false) toggleRoute();
        return;
      }
      if (e.code === "Numpad9") {
        e.preventDefault();
        if (appCmds === false) switchAltRoute();
        return;
      }
      if (window.DZPeerBar && DZPeerBar.KEYS[e.code]) {
        e.preventDefault();
        if (appCmds === false) DZPeerBar.command(DZPeerBar.KEYS[e.code]);
        return;
      }
      const k = e.key.toLowerCase();
      const act = {
        escape: () => { hideMenu(); if (ruler.on) finishRuler(); else if (ruler.pts.length) resetRuler(); },
        r: () => (ruler.on ? finishRuler() : startRuler()), к: () => (ruler.on ? finishRuler() : startRuler()),
        g: () => flip("grid"), п: () => flip("grid"),
        t: () => flip("tiers"), е: () => flip("tiers"),
        l: () => flip("places"), д: () => flip("places"),
        b: cycleBase, и: cycleBase,
        m: () => { const c = map.getCenter(); addMark(c.lng, c.lat); }, ь: () => { const c = map.getCenter(); addMark(c.lng, c.lat); },
        f: fullscreen, а: fullscreen,
        "/": () => $("#search").focus(), ".": () => $("#search").focus(),
      }[k];
      if (act) { e.preventDefault(); act(); }
    });
    window.addEventListener("resize", () => map && map.invalidateSize());
  }

  function setTab(t) {
    UI.tab = t; saveUI();
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
    document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("on", s.id === "tab-" + t));
  }
  function toggleSide(on) {
    UI.side = on; saveUI();
    $("#app").classList.toggle("no-side", !on);
    if (map) setTimeout(() => { map.invalidateSize(); updateRulers(); }, 0);
  }
  function fullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen().catch(() => {});
  }

  function exportMarks() {
    const blob = new Blob([JSON.stringify({ map: D.key, marks }, null, 2)], { type: "application/json" });
    const a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = `dayz-metki-${D.key}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function importMarks(e) {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    f.text().then((t) => {
      const data = JSON.parse(t);
      const list = Array.isArray(data) ? data : data.marks;
      if (!Array.isArray(list)) throw new Error("нет списка меток");
      const ids = new Set(marks.map((m) => m.id));
      let n = 0;
      for (const m of list) {
        if (typeof m.x !== "number" || typeof m.z !== "number") continue;
        const id = m.id || Date.now().toString(36) + n;
        if (ids.has(id)) continue;
        const added = { id, x: m.x, z: m.z, name: String(m.name || ""), note: String(m.note || ""), icon: m.icon || "⭐", color: m.color || COLORS[0] };
        marks.push(added);
        shareMark(added);
        n++;
      }
      saveMarks();
      toast(`Загружено меток: ${n}`);
    }).catch((err) => toast("Не удалось загрузить: " + err.message));
  }

  // ---------- карта сервера, на котором вы играете (пишет tools\detect.ps1 при запуске через .bat) ----------
  const MOD_MAPS = { deerisle: "Deer Isle", pripyat: "Pripyat", namalsk: "Namalsk", nasdara: "Nasdara",
    newhorizons: "New Horizons", areadecay: "Area Decay", counterdayz: "Counter DayZ" };
  function detected() {
    const d = window.DZ_DETECTED;
    if (!d || !d.at || Date.now() - d.at > 3 * 60 * 1000) return null;
    const who = d.title ? d.title : d.host ? `Сервер ${d.host}` : "Одиночная игра";
    const when = d.running ? "" : " (последняя игра)";
    if (d.key && window.DZ_DATA[d.key]) {
      return { ok: true, key: d.key, text: `${who}${when} — открыта карта ${window.DZ_DATA[d.key].title}` };
    }
    if (d.map) return { ok: false, text: `${who}${when}: карта ${MOD_MAPS[d.map] || d.map} ещё не собрана — запустите «Добавить карту.bat» (после захода на сервер, чтобы мод карты скачался)` };
    if (d.host) return { ok: false, text: `${who}${when}: карта сервера неизвестна — выберите её вручную` };
    return null;
  }

  // ---------- Live GPS (из tools/live_tracker.py) ----------
  const GPS_URL = "/pos";
  const REMOTE = !["127.0.0.1", "localhost", "::1"].includes(location.hostname);
  const gps = { on: false, follow: true, rot: false, rotAngle: 0, timer: null, navTimer: null, marker: null, pos: null, errShown: false, routeAt: null, reach: {}, course: null };

  // За кем следит карта: ник друга или пусто, если за собой
  const who = () => (window.DZPeerBar ? DZPeerBar.who() : "");
  const following = () => gps.follow && (gps.on || !!who());
  // Чей курс крутит карту
  function viewHeading() {
    const h = who() ? (DZPeerBar.track() || {}).h : gps.dispHeading;
    return typeof h === "number" ? h : 0;
  }

  function routeTrip() {
    const R = window.DZ_ROUTER;
    if (!R || !routeRes || !(routeRes.dist >= 0)) return null;
    const pos = gps.disp || gps.pos;
    const loc = pos ? R.locateOnRoute(routeRes.pts, pos[0], pos[1]) : null;
    const along = loc && loc.off < 45 ? loc.along : 0;
    const left = Math.max(0, routeRes.dist - along);
    const scale = left / Math.max(1, routeRes.dist);
    return {
      left,
      pct: Math.max(0, Math.min(100, (along / Math.max(1, routeRes.dist)) * 100)),
      car: scale * (routeRes.eta?.car || 0),
      run: left / 5.5,
      walk: left / 2.3,
      mode: routeState.mode === "foot" ? "foot" : "car",
    };
  }

  let navPubAt = 0, navPubKey = "";
  function publishNav(turn, trip) {
    if (REMOTE) return;
    const q = !trip
      ? "set=1&on=0"
      : `set=1&on=1&left=${trip.left.toFixed(0)}&pct=${trip.pct.toFixed(1)}&car=${trip.car.toFixed(0)}&run=${trip.run.toFixed(0)}&walk=${trip.walk.toFixed(0)}&mode=${trip.mode}`
        + (turn
          ? `&man=1&dist=${turn.dist.toFixed(1)}&ang=${Number(turn.ang || 0).toFixed(1)}&text=${encodeURIComponent(turn.text || "")}`
          : "&man=0&dist=0&ang=0");
    const now = performance.now();
    if (q === navPubKey && now - navPubAt < 200) return;
    navPubKey = q;
    navPubAt = now;
    ping("/api/nav?" + q);
  }

  function updateTurnHint() {
    const box = $("#turn-hint");
    if (box) box.hidden = true;
    const R = window.DZ_ROUTER;
    const pos = gps.disp || gps.pos;
    const turn = R && routeRes && pos && gps.on
      ? R.wrongWay(gps.course, routeRes.pts, pos[0], pos[1], performance.now()) || R.nextTurn(routeRes.pts, pos[0], pos[1], D.key) : null;
    const show = !!(turn && turn.off <= 45 && turn.dist <= 100);
    const trip = routeTrip();
    const sum = $("#rt-summary");
    if (sum && trip) {
      sum.hidden = true;
      sum.innerHTML = "";
    } else if (sum) {
      sum.hidden = false;
    }
    publishNav(show ? turn : null, trip);
  }

  function setMapRotation(deg) {
    const el = $("#map");
    if (!el) return;
    if (!gps.rot || !(gps.on || who())) {
      el.classList.remove("nav-rot");
      el.style.removeProperty("--map-rot");
      el.style.removeProperty("transform");
      gps.labelRot = null;
      return;
    }
    gps.rotAngle = deg;
    el.classList.add("nav-rot");
    el.style.transform = `rotate(${(-deg).toFixed(2)}deg) scale(1.42)`;
    // --map-rot наследуют все подписи и значки: её смена заставляет браузер пересчитать тысячи
    // элементов и нарисовать их заново. Доворачиваем подписи, когда набрался градус.
    if (gps.labelRot == null || Math.abs(((deg - gps.labelRot + 540) % 360) - 180) >= 1) {
      gps.labelRot = deg;
      el.style.setProperty("--map-rot", `${deg.toFixed(1)}deg`);
    }
  }

  function gpsProgress(ts) {
    const dur = Math.max(1, gps.fixDur || 1);
    // Следующая точка может опоздать на один опрос. Короткое продолжение убирает остановку на месте.
    return Math.min(1.35, (ts - (gps.fixAt || ts)) / dur);
  }

  function followGps(ll) {
    const zoom = map.getZoom();
    const size = map.getSize();
    // Окно свёрнуто: размера нет, и каждый кадр карта сбрасывала бы вид целиком
    if (!size.x || !size.y) { map.invalidateSize({ pan: false, debounceMoveend: true }); return; }
    const pane = map.getPane("mapPane");
    if (!pane || !pane._leaflet_pos) { map.setView(ll, zoom, { animate: false }); return; }
    const projected = map.project(map._limitCenter(ll, zoom, map.options.maxBounds), zoom);
    const origin = map.getPixelOrigin();
    const shift = () => [
      size.x / 2 - (projected.x - origin.x + pane._leaflet_pos.x),
      size.y / 2 - (projected.y - origin.y + pane._leaflet_pos.y),
    ];
    let [dx, dy] = shift();
    if (Math.abs(dx) > size.x / 2 || Math.abs(dy) > size.y / 2) {
      map.setView(ll, zoom, { animate: false });
      gps.moveEndAt = performance.now();
      gps.moveEndPx = 0;
      return;
    }
    // setView на каждом кадре вызывал moveend, а по нему Leaflet заново создаёт все холсты карты.
    // 60 раз в секунду это съедало память, и окно карты падало. Двигаем только саму панель.
    const px = Math.trunc(dx), py = Math.trunc(dy);
    if (px || py) {
      map._rawPanBy(L.point(-px, -py));
      map.fire("move");
      saveHash();
      gps.moveEndPx = (gps.moveEndPx || 0) + Math.hypot(px, py);
      const now = performance.now();
      // Холсты нарисованы с запасом по краям: полная перерисовка нужна изредка.
      if (gps.moveEndPx > Math.min(size.x, size.y) * 0.12 || now - (gps.moveEndAt || 0) > 1000) {
        gps.moveEndAt = now;
        gps.moveEndPx = 0;
        map.fire("moveend");
      }
      [dx, dy] = shift();
    }
    const pos = pane._leaflet_pos;
    // Leaflet двигает карту только на целый пиксель. Доля оставляет игрока в центре.
    dx = Math.max(-2, Math.min(2, dx));
    dy = Math.max(-2, Math.min(2, dy));
    pane.style.transform = `translate3d(${(pos.x + dx).toFixed(2)}px, ${(pos.y + dy).toFixed(2)}px, 0)`;
  }

  // Плавная анимация на каждом кадре: позиция, камера, стрелка и поворот карты догоняют данные трекера
  function gpsAnimate(ts) {
    gps.raf = 0;
    if (!gps.on || !gps.target || !map) return;
    const dt = Math.min(0.1, (ts - (gps.lastTs || ts)) / 1000);
    gps.lastTs = ts;
    if (!gps.disp || !gps.from || Math.hypot(gps.target[0] - gps.disp[0], gps.target[1] - gps.disp[1]) > 450) {
      gps.disp = gps.target.slice();
    } else {
      const u = gpsProgress(ts);
      gps.disp[0] = gps.from[0] + (gps.target[0] - gps.from[0]) * u;
      gps.disp[1] = gps.from[1] + (gps.target[1] - gps.from[1]) * u;
    }
    const ll = L.latLng(gps.disp[1], gps.disp[0]);
    if (gps.marker) gps.marker.setLatLng(ll);
    const own = !who();   // смотрим на друга: своя метка едет, а карта — нет
    if (gps.follow && own) followGps(ll);

    const R = window.DZ_ROUTER;
    if (R && gps.course) {
      R.stepCourse(gps.course, dt);
      gps.dispHeading = gps.course.shown;
      const arrow = gps.marker && gps.marker.getElement() && gps.marker.getElement().querySelector(".gps-arrow");
      if (arrow && typeof gps.course.arrow === "number") {
        arrow.style.display = "";
        arrow.style.transform = `rotate(${gps.course.arrow.toFixed(1)}deg)`;
      }
      if (own && gps.rot && typeof gps.course.shown === "number") setMapRotation(gps.course.shown);
    }
    gps.raf = requestAnimationFrame(gpsAnimate);
  }

  // То же для друга: его метка, карта за ним и поворот по его курсу
  let friendRaf = 0, friendSnap = false;
  function friendAnimate() {
    friendRaf = 0;
    if (!who()) return;
    friendRaf = requestAnimationFrame(friendAnimate);
    const f = DZPeerBar.track();
    if (!f || !map) return;
    const ll = L.latLng(f.z, f.x);
    if (friendSnap) {
      friendSnap = false;
      map.stop();
      map.setView(ll, Math.max(map.getZoom(), 5), { animate: false });
    }
    for (const m of peer.watched) if (!m.getLatLng().equals(ll, 0)) m.setLatLng(ll);
    if (gps.follow) followGps(ll);
    if (gps.rot) setMapRotation(viewHeading());
    const arrow = peer.watched[1]?.getElement()?.querySelector(".peer-arrow");
    if (arrow) {
      arrow.style.display = f.h == null ? "none" : "";
      if (f.h != null) arrow.style.transform = `rotate(${(f.h - (gps.rot ? gps.rotAngle : 0)).toFixed(1)}deg)`;
    }
  }
  function watchFriend() {
    if (who() && !friendRaf) friendRaf = requestAnimationFrame(friendAnimate);
  }

  function updateGpsUi() {
    const b = $("#gps-toggle"), f = $("#gps-follow"), r = $("#gps-rot");
    const on = REMOTE ? !!gps.live : gps.on;   // GPS работает на компьютере: показываем, как там на самом деле
    if (b) { b.classList.toggle("on", on); b.textContent = on ? "📡 GPS вкл" : "📡 Live GPS"; }
    const shown = gps.on || who() ? "" : "none";
    if (f) { f.style.display = shown; f.classList.toggle("on", gps.follow); }
    if (r) { r.style.display = shown; r.classList.toggle("on", gps.rot); }
    publishView();
  }

  async function pollGps() {
    if (!gps.on || gps.busy) return;   // ответ ещё в пути: очередь запросов не копим
    gps.busy = true;
    try {
      const r = await fetch(GPS_URL, { cache: "no-store" });
      if (!r.ok) { await r.arrayBuffer(); throw new Error("HTTP " + r.status); }
      const d = await r.json();
      gps.errShown = false;
      const live = d.running !== false;
      if (live !== gps.live) { gps.live = live; if (REMOTE) updateGpsUi(); }
      if (d.ok && typeof d.x === "number" && typeof d.z === "number") {
        const fixTs = typeof d.ts === "number" && d.ts > 0 ? d.ts : performance.now() / 1000;
        if (gps.fixTs && fixTs + 0.001 < gps.fixTs) return;
        if (gps.fixTs !== fixTs) {
          const now = performance.now();
          const next = [d.x, d.z];
          if (!gps.disp || Math.hypot(d.x - gps.disp[0], d.z - gps.disp[1]) > 450) {
            gps.disp = next.slice();
            gps.from = next.slice();
            gps.fixDur = 1;
          } else {
            gps.from = gps.disp.slice();
            const gap = gps.fixTs ? Math.min(0.8, Math.max(0.12, fixTs - gps.fixTs)) : 0.35;
            gps.fixDur = gap * 1000;
          }
          gps.target = next;
          gps.fixAt = now;
          gps.fixTs = fixTs;
        }
        gps.pos = [d.x, d.z];
        gps.heading = typeof d.heading === "number" ? d.heading : null;
        if (window.DZ_ROUTER) {
          if (!gps.course) gps.course = DZ_ROUTER.createCourse();
          DZ_ROUTER.noteCourse(gps.course, d.x, d.z, gps.heading, performance.now(), routeRes && routeRes.pts, d.facing);
        }
        if (!gps.marker || !map.hasLayer(gps.marker)) {
          const html = `<div class="gps-pin"><div class="gps-ring"></div><div class="gps-arrow" style="display:none"></div><div class="gps-dot"></div></div>`;
          const ic = L.divIcon({ className: "", html, iconSize: [30, 30], iconAnchor: [15, 15] });
          if (gps.marker) gps.marker.remove();
          gps.marker = L.marker(L.latLng(d.z, d.x), { icon: ic, pane: topPane("me", 645), interactive: false }).addTo(map);
        }
        if (!gps.raf) gps.raf = requestAnimationFrame(gpsAnimate);
        if (!gps.navTimer) gps.navTimer = setInterval(updateTurnHint, 200);
        followRouteFromMe();
        if (!routeState.fromMe) updateRouteProgress();
      }
    } catch {
      if (!gps.errShown) {
        gps.errShown = true;
        toast("Live GPS не отвечает — нажми 📡 Live GPS ещё раз", 4500);
      }
    } finally {
      gps.busy = false;
    }
  }

  const GPS_KEY = "dzmap.gps";
  function saveGpsPref() {
    try { localStorage.setItem(GPS_KEY, JSON.stringify({ on: gps.on, follow: gps.follow, rot: gps.rot })); } catch {}
  }

  function toggleGps() {
    if (!gps.on && window.DZNick?.need()) { DZNick.ask(() => { if (!gps.on) toggleGps(); }); return; }
    gps.on = !gps.on;
    gps.errShown = false;
    if (gps.on) {
      if (!REMOTE) ping("/api/gps/start");
      pollGps();
      gps.timer = setInterval(pollGps, 100);
    } else {
      if (!REMOTE) ping("/api/gps/stop");
      clearInterval(gps.timer); gps.timer = null;
      clearInterval(gps.navTimer); gps.navTimer = null;
      if (gps.marker) { gps.marker.remove(); gps.marker = null; }
      if (gps.raf) { cancelAnimationFrame(gps.raf); gps.raf = 0; }
      gps.pos = gps.target = gps.disp = null;
      gps.dispHeading = null;
      gps.course = null;
      setMapRotation(viewHeading());
      updateTurnHint();
    }
    updateGpsUi();
    saveGpsPref();
    if (routeState.fromMe) rebuildRoute();
  }

  // Второе устройство: GPS включается на компьютере
  let hostGpsAt = 0;
  async function hostGps(on) {
    if (performance.now() - hostGpsAt < 2500) return;   // прошлое нажатие ещё выполняется
    hostGpsAt = performance.now();
    try {
      const r = await fetch(on ? "/api/gps/start" : "/api/gps/stop", { cache: "no-store" });
      const d = await r.json();
      if (d.ok) toast(on ? "📡 Включаю GPS на компьютере…" : "📡 Live GPS выключен");
      else if (d.why === "nick") toast("Сначала задайте игровой никнейм на компьютере: откройте там карту", 5000);
      else toast("Сначала включите Live GPS на компьютере: там нужно один раз обвести мини-карту", 5000);
    } catch { toast("Компьютер не отвечает"); }
  }
  function followPressed() {
    if (!REMOTE) return;
    shareButtons();
    if (!gps.follow || who()) return;
    if (!gps.live) hostGps(true);
    else if (!gps.pos) toast("GPS ещё ищет мини-карту в игре");
  }
  $("#gps-toggle")?.addEventListener("click", () => (REMOTE ? hostGps(!gps.live) : toggleGps()));
  $("#gps-follow")?.addEventListener("click", () => {
    if (REMOTE && gps.follow && !gps.live && !who()) { followPressed(); return; }   // уже включено, не хватает только GPS
    gps.follow = !gps.follow;
    updateGpsUi();
    saveGpsPref();
    if (gps.follow && gps.pos && !who()) map.panTo([gps.pos[1], gps.pos[0]]);
    followPressed();
  });
  $("#gps-rot")?.addEventListener("click", () => {
    gps.rot = !gps.rot;
    if (gps.rot) gps.follow = true;
    followPressed();
    updateGpsUi();
    saveGpsPref();
    setMapRotation(viewHeading());
  });

  // Горячие клавиши из приложения DayZavrPrices (Num 1/2/3, Num +/- — настраиваются в «Клавиши»)
  // На устройстве с трансляцией команды приходят, пока карта на компьютере закрыта или свёрнута.
  let cmdSeq = -1, cmdBusy = false, lead = false;
  function setLead(on) {
    if (on === lead) return;
    lead = on;
    if (!on) viewSeen = "";   // карту на компьютере снова открыли: показываем её вид
  }
  async function pollCmds() {
    if (cmdBusy) return;   // по Wi-Fi ответ идёт дольше 200 мс: второй запрос принёс бы ту же команду
    cmdBusy = true;
    try {
      const r = await fetch(REMOTE ? "/api/cmds?after=" + cmdSeq : "/api/cmds", { cache: "no-store" });
      if (!r.ok) { await r.arrayBuffer(); if (appCmds !== true) appCmds = false; return; }
      appCmds = true;
      const d = await r.json();
      if (REMOTE) { cmdSeq = d.seq ?? -1; setLead(!!d.lead); window.DZShare?.note(d); }
      for (const c of (d.cmds || [])) {
        if (c === "map_gps") toggleGps();
        else if (c === "gps_on" || c === "gps_off") toast(c === "gps_on" ? "📡 Live GPS включён" : "📡 Live GPS выключен");
        else if (c === "gps_start" || c === "gps_stop") {
          if (gps.on !== (c === "gps_start")) toggleGps();
          else ping(gps.on ? "/api/gps/start" : "/api/gps/stop");
        }
        else if (c === "map_follow") $("#gps-follow")?.click();
        else if (c === "map_rot") $("#gps-rot")?.click();
        else if (c === "follow_on" || c === "follow_off") { if (gps.follow !== (c === "follow_on")) $("#gps-follow")?.click(); }
        else if (c === "rot_on" || c === "rot_off") { if (gps.rot !== (c === "rot_on")) $("#gps-rot")?.click(); }
        else if (c === "map_route") toggleRoute();
        else if (c === "map_alt") switchAltRoute();
        else if (c.startsWith("route_to:")) routeToGameCursor(c);
        else if (window.DZPeerBar && DZPeerBar.command(c)) continue;
        else if (c === "map_side") toggleSide(!UI.side);
        else if (c === "map_zin" && map) map.zoomIn();
        else if (c === "map_zout" && map) map.zoomOut();
      }
    } catch {
      if (appCmds !== true) appCmds = false;
    } finally {
      cmdBusy = false;
    }
  }
  pollCmds();
  setInterval(pollCmds, 200);

  // Восстановление Live GPS после обновления страницы
  try {
    const gp = JSON.parse(localStorage.getItem(GPS_KEY) || "null");
    if (gp) {
      if (typeof gp.follow === "boolean") gps.follow = gp.follow;
      if (typeof gp.rot === "boolean") gps.rot = gp.rot;
      if (gp.on && !REMOTE) setTimeout(() => { if (!gps.on) toggleGps(); }, 200);
    }
  } catch {}

  // ---------- друзья: обмен координатами через Google-таблицу (вкладка CORD) ----------
  const DEFAULT_SHEET_URL = "https://script.google.com/macros/s/AKfycbwajvOF4DD0xLyCGlLMEnQVvjFVxOGPWPcY7LuW316L7VkFJMLo6hO2iz7127U3Km2R8w/exec";
  const peer = { layer: null, watched: [] };   // watched — ник и точка друга, за которым следим
  window.DZ_PEER_POS = () => {
    // Второе устройство само GPS не выключает: смотрим, работает ли он на компьютере
    if (!gps.on || !gps.pos || (REMOTE && !gps.live)) return null;
    return { x: gps.pos[0], z: gps.pos[1], h: typeof gps.heading === "number" ? gps.heading : null };
  };
  function updatePeerMarkers() {
    if (!map) return;
    if (!peer.layer) peer.layer = L.layerGroup();
    if (!map.hasLayer(peer.layer)) peer.layer.addTo(map);
    peer.layer.clearLayers();
    peer.watched = [];
    const list = window.DZPeers ? DZPeers.others() : [];
    const rot = gps.rot ? viewHeading() * Math.PI / 180 : 0;
    const f = who() && DZPeerBar.track();
    for (const q of list) {
      const watched = !!f && !q.me && q.n === who();
      const p = watched ? { ...q, x: f.x, z: f.z } : q;
      const off = !!p.off;
      // Ник ставим с дальней от себя стороны, чтобы он не закрывал свою точку.
      const up = gps.on && gps.pos && (p.x - gps.pos[0]) * Math.sin(rot) + (p.z - gps.pos[1]) * Math.cos(rot) > 0;
      const html = `<div class="peer-pin${off ? " off" : ""}">${watched ? '<div class="peer-arrow" style="display:none"></div>' : ""}<div class="peer-dot"></div></div>`;
      // Ник отдельно и выше своей стрелки: иначе она закрывает имя друга, который стоит рядом.
      const label = L.marker(L.latLng(p.z, p.x), {
        icon: L.divIcon({ className: "peer-icon", html: `<div class="peer-pin${off ? " off" : ""}${up ? " up" : ""}"><div class="peer-name">${esc(p.n)}</div></div>`, iconSize: [0, 0] }),
        interactive: false, keyboard: false, pane: topPane("peernames", 648), zIndexOffset: off ? 0 : 5000,
      }).addTo(peer.layer);
      const mk = L.marker(L.latLng(p.z, p.x), {
        icon: L.divIcon({ className: "peer-icon", html, iconSize: [0, 0] }),
        interactive: off, pane: topPane("peers", 640), zIndexOffset: off ? 0 : 5000,
      }).addTo(peer.layer);
      if (watched) peer.watched = [label, mk];
      if (off) mk.bindTooltip(p.me ? "Ты офлайн" : "Игрок офлайн", { direction: "top", offset: [0, -14], className: "peer-tip", opacity: 1 });
    }
  }
  // Список друзей (peers_bar.js): показать друга, вернуться к себе, маршрут к другу
  let peerBack = null;   // какой был масштаб, пока смотрели на себя
  window.DZ_PEER_VIEW = {
    // mine — нажали здесь. Иначе выбор пришёл с другого экрана, и «Следить» придёт оттуда же
    go(mine) {
      if (!map) return;
      if (peerBack == null) peerBack = map.getZoom();
      if (mine) gps.follow = true;
      friendSnap = true;
      updatePeerMarkers();
      updateGpsUi();
      if (mine) shareButtons();
      watchFriend();
    },
    home(quiet) {
      if (!map) return false;
      const here = gps.on && gps.pos;
      if (here && !quiet) gps.follow = true;
      if (here && gps.follow) {
        map.stop();
        map.setView(toLL(gps.pos[0], gps.pos[1]), peerBack == null ? map.getZoom() : peerBack, { animate: false });
      }
      peerBack = null;
      setMapRotation(viewHeading());
      updatePeerMarkers();
      updateGpsUi();
      if (!quiet) shareButtons();
      return !!here;
    },
    route: (p) => routeFromMe(p.x, p.z),
    rot: () => (gps.rot && (gps.on || who()) ? gps.rotAngle : 0),
    toast: (text) => toast(text, 3000),
  };
  function refreshPeerButton() {
    const btn = $("#peer-sync");
    const on = window.DZPeers ? DZPeers.enabled() : localStorage.getItem("dzmap.peer_on") === "1";
    if (btn) btn.textContent = on ? "Выключить обмен" : "Включить обмен";
  }
  function setPeerOn(on) {
    localStorage.setItem("dzmap.peer_on", on ? "1" : "0");
    refreshPeerButton();
    if (window.DZPeers) DZPeers.start();
    if (D && window.DZMarks) {
      DZMarks.start(D.key);
      if (on) DZMarks.publishAll(D.key, marks).catch(() => {});
    }
    if (!on) updatePeerMarkers();
    if (map) drawMarks();
  }
  if ($("#peer-name")) {
    $("#peer-name").value = localStorage.getItem("dzmap.name") || "";
    const commitNick = () => {
      const name = $("#peer-name").value.trim().slice(0, 20);
      $("#peer-name").value = name;
      localStorage.setItem("dzmap.name", name);
      if (name && localStorage.getItem("dzmap.peer_on") !== "0") setPeerOn(true);
    };
    $("#peer-name").addEventListener("change", commitNick);
    $("#peer-name").addEventListener("blur", commitNick);
    $("#peer-name").addEventListener("keydown", (e) => { if (e.key === "Enter") commitNick(); });
  }
  window.DZNick?.onSet((name) => {
    if (!$("#peer-name")) return;
    $("#peer-name").value = name;
    $("#peer-name").dispatchEvent(new Event("change"));   // дальше как при вводе в настройках
  });
  if ($("#peer-url")) {
    $("#peer-url").value = localStorage.getItem("dzmap.sheet_url") || DEFAULT_SHEET_URL;
    $("#peer-url").addEventListener("input", (e) => localStorage.setItem("dzmap.sheet_url", e.target.value.trim()));
  }
  $("#peer-toggle")?.addEventListener("click", () => { const b = $("#peer-box"); b.hidden = !b.hidden; });
  $("#peer-sync")?.addEventListener("click", () => setPeerOn(localStorage.getItem("dzmap.peer_on") !== "1"));

  function drawShare(info) {
    const checked = !!(info && info.on);
    const on = !!(checked && info.url);
    const box = $("#share-box");
    const status = $("#share-status");
    const tick = $("#share-on");
    if (tick) tick.checked = checked;
    if (box) box.hidden = !on;
    if (!on) {
      if (status) status.textContent = checked && !info.url ? "Нет адреса в локальной сети" : "";
      return;
    }
    if ($("#share-url")) $("#share-url").value = info.url;
    const more = $("#share-more");
    if (more) more.textContent = (info.urls || []).slice(1).map((u) => "Ещё адрес: " + u).join(" ");
    if (status) status.textContent = info.firewall === false ? "Windows может спросить доступ к сети" : "Трансляция включена";
    const qr = $("#share-qr");
    if (qr && window.qrcode) {
      const code = qrcode(0, "M");
      code.addData(info.url);
      code.make();
      qr.innerHTML = code.createSvgTag(4, 2);
    }
  }
  async function loadShare() {
    try {
      const r = await fetch("/api/share", { cache: "no-store" });
      if (!r.ok) throw new Error("share");
      drawShare(await r.json());
    } catch {
      const status = $("#share-status");
      if (status) status.textContent = "Трансляция доступна, когда карта открыта из DayzHelper";
    }
  }
  $("#share-on")?.addEventListener("change", async () => {
    const tick = $("#share-on");
    try {
      const r = await fetch(tick.checked ? "/api/share/start" : "/api/share/stop", { cache: "no-store" });
      if (!r.ok) throw new Error("share");
      drawShare(await r.json());
    } catch {
      if (tick) tick.checked = !tick.checked;
      const status = $("#share-status");
      if (status) status.textContent = "Не удалось переключить трансляцию";
    }
  });
  $("#share-copy")?.addEventListener("click", async () => {
    const url = $("#share-url")?.value || "";
    try { await navigator.clipboard.writeText(url); toast("Ссылка скопирована"); }
    catch { $("#share-url")?.select(); }
  });
  if (!REMOTE) loadShare();
  // Трансляция: ник и обмен задаются на компьютере, здесь их только видно
  const ownPeer = [$("#peer-name")?.value || "", $("#peer-url")?.value || ""];
  function showHostPeer() {
    const h = window.DZShare ? DZShare.peer() : null;
    if (!REMOTE || !$("#peer-name")) return;
    $("#peer-name").value = h ? h.name : ownPeer[0];
    $("#peer-url").value = h ? h.url || DEFAULT_SHEET_URL : ownPeer[1];
    for (const id of ["#peer-name", "#peer-url", "#peer-sync"]) $(id).disabled = !!h;
    $("#peer-host").hidden = !h;
    refreshPeerButton();
  }
  showHostPeer();
  window.DZShare?.onChange((peerChanged) => {
    if (peerChanged) {
      showHostPeer();
      window.DZPeers?.start();
      if (D) window.DZMarks?.start(D.key);
    }
    applyHostFilters();
    if (!map || !D) return;
    drawMarks();
    if (window.DZ_ROUTER && DZShare.takeRoute(D.key)) {
      routeState = DZ_ROUTER.loadSaved(D.key) || { pts: [], mode: "car" };
      gps.reach = {};
      rebuildRoute();
    }
  });
  if (window.DZPeers) DZPeers.onChange(() => updatePeerMarkers());
  if (window.DZMarks) DZMarks.onChange(() => { if (map) drawMarks(); });
  if (window.DZPeers && DZPeers.ensureOn()) setPeerOn(true);
  else {
    refreshPeerButton();
    if (localStorage.getItem("dzmap.peer_on") === "1") setPeerOn(true);
  }

  // ---------- верхние вкладки: Карта / Цены товаров ----------
  const pv = { items: null, sort: "sell", dir: -1 };
  const parseSlots = (sz) => {
    const m = String(sz || "").match(/(\d+)\s*[xх×]\s*(\d+)/i);
    return m ? Math.max(1, Number(m[1]) * Number(m[2])) : 0;
  };
  const fmtRub = (v) => (typeof v === "number" && Number.isFinite(v) ? v.toLocaleString("ru-RU") + " ₽" : "—");
  async function loadPricesView() {
    if (pv.items !== null) return;
    try {
      const r = await fetch("/api/prices", { cache: "no-store" });
      const arr = await r.json();
      pv.items = (Array.isArray(arr) ? arr : []).map((it) => {
        const slots = parseSlots(it.size);
        const sell = typeof it.sell === "number" ? it.sell : null;
        const buy = typeof it.buy === "number" ? it.buy : null;
        const perSlot = sell !== null && slots > 0 ? Math.round(sell / slots) : null;
        return {
          name: String(it.name || ""),
          trader: String(it.trader || ""),
          size: String(it.size || ""),
          slots, buy, sell, perSlot,
          note: [it.cap ? `лимит ${it.cap}` : "", it.note || ""].filter(Boolean).join(" · "),
        };
      });
      const sel = $("#pv-trader");
      if (sel) {
        const traders = [...new Set(pv.items.map((x) => x.trader).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ru"));
        for (const t of traders) {
          const o = document.createElement("option");
          o.value = t; o.textContent = t;
          sel.appendChild(o);
        }
      }
      renderPricesView();
    } catch (e) {
      const tb = $("#pv-body");
      if (tb) tb.innerHTML = `<tr><td colspan="7" class="pv-note">Не удалось загрузить цены: ${esc(e.message)}</td></tr>`;
    }
  }
  function renderPricesView() {
    if (!pv.items) return;
    const q = ($("#pv-q")?.value || "").trim().toLowerCase();
    const tr = $("#pv-trader")?.value || "";
    const list = pv.items.filter((it) => {
      if (tr && it.trader !== tr) return false;
      if (!q) return true;
      return it.name.toLowerCase().includes(q) || it.trader.toLowerCase().includes(q) || it.note.toLowerCase().includes(q);
    });
    const k = pv.sort, d = pv.dir;
    list.sort((a, b) => {
      const av = a[k], bv = b[k];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * d;
      return String(av).localeCompare(String(bv), "ru") * d;
    });
    document.querySelectorAll(".pv-tbl thead th").forEach((th) => {
      const base = th.dataset.label || (th.dataset.label = th.textContent);
      th.textContent = th.dataset.sort === k ? `${base} ${d > 0 ? "▲" : "▼"}` : base;
    });
    const cnt = $("#pv-count");
    if (cnt) cnt.textContent = `Найдено: ${list.length} из ${pv.items.length}`;
    const tb = $("#pv-body");
    if (!tb) return;
    tb.innerHTML = list.map((it) =>
      `<tr><td>${esc(it.name)}</td><td>${esc(it.trader)}</td><td>${esc(it.size || "—")}</td>` +
      `<td class="num pv-buy">${fmtRub(it.buy)}</td><td class="num pv-sell">${fmtRub(it.sell)}</td>` +
      `<td class="num">${fmtRub(it.perSlot)}</td><td class="pv-note">${esc(it.note)}</td></tr>`
    ).join("");
  }
  document.querySelectorAll("#top-tabs .tt").forEach((btn) => {
    btn.addEventListener("click", () => {
      const v = btn.dataset.view;
      document.querySelectorAll("#top-tabs .tt").forEach((b) => b.classList.toggle("on", b === btn));
      $("#app").style.display = v === "map" ? "" : "none";
      $("#prices-view").hidden = v !== "prices";
      $("#settings-view").hidden = v !== "settings";
      if (v !== "map") updateTurnHint();
      else updateTurnHint();
      if (v === "prices") loadPricesView();
      else if (v === "map" && map) setTimeout(() => map.invalidateSize(), 50);
    });
  });
  $("#pv-q")?.addEventListener("input", renderPricesView);
  $("#pv-trader")?.addEventListener("change", renderPricesView);
  document.querySelectorAll(".pv-tbl thead th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const s = th.dataset.sort;
      if (pv.sort === s) pv.dir = -pv.dir;
      else { pv.sort = s; pv.dir = (s === "name" || s === "trader" || s === "note") ? 1 : -1; }
      renderPricesView();
    });
  });

  // Часы в шапке: время компьютера. Следующий тик ставим на начало минуты, лишних пробуждений нет.
  function tickClock() {
    const d = new Date(), two = (n) => String(n).padStart(2, "0");
    $("#tb-clock").textContent = `${two(d.getHours())}:${two(d.getMinutes())}`;
    setTimeout(tickClock, 60000 - (Date.now() % 60000) + 20);
  }
  if ($("#tb-clock")) tickClock();

  $("#win-min")?.addEventListener("click", () => window.pywebview?.api?.minimize());
  $("#win-max")?.addEventListener("click", () => window.pywebview?.api?.toggle_max());
  $("#win-close")?.addEventListener("click", () => window.pywebview?.api?.close());

  // Второе устройство: полный экран и ярлык. Окном там управляет браузер.
  function wireRemoteButtons() {
    // Ключ доступа живёт в cookie до закрытия браузера. Держим его в адресе:
    // телефон сохраняет в ярлык именно адрес открытой страницы.
    const key = decodeURIComponent((document.cookie.match(/(?:^|; )dzshare=([^;]*)/) || [])[1] || "")
      || new URLSearchParams(location.search).get("k") || "";
    const link = `${location.origin}/?k=${encodeURIComponent(key)}`;
    if (key) {
      const u = new URL(location.href);
      u.searchParams.set("k", key);
      history.replaceState(null, "", u);
      const ico = document.createElement("link");
      ico.rel = "apple-touch-icon";
      ico.href = `app/icon.png?k=${encodeURIComponent(key)}`;  // iPhone берёт значок без cookie
      document.head.append(ico);
    }

    const full = $("#win-full");
    full.hidden = !document.fullscreenEnabled;  // на iPhone браузер этого не умеет
    full.addEventListener("click", () => { full.blur(); fullscreen(); });
    document.addEventListener("fullscreenchange", () => {
      const on = !!document.fullscreenElement;
      full.classList.toggle("on", on);
      full.title = on ? "Выйти из полного экрана (F или Esc)" : "Во весь экран (F)";
    });

    const btn = $("#win-link"), box = $("#link-help"), drag = $("#link-drag");
    btn.hidden = !key || navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
    const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    const android = /Android/.test(navigator.userAgent);
    if (ios || android) btn.title = "Ярлык на главный экран";
    $("#link-text").textContent = ios
      ? "Нажмите в браузере «Поделиться», затем «На экран „Домой“». С ярлыка карта откроется без адресной строки."
      : android
        ? "Откройте меню браузера (⋮) и выберите «Добавить на главный экран»."
        : "Перетащите мышкой этот значок на рабочий стол. Если браузер открыт на весь экран, сначала уменьшите его окно.";
    drag.hidden = ios || android;
    drag.href = link;
    drag.addEventListener("click", (e) => e.preventDefault());
    btn.addEventListener("click", () => { btn.blur(); box.hidden = !box.hidden; });
    $("#link-close").addEventListener("click", () => { box.hidden = true; });
  }

  // ---------- запуск ----------
  if (!maps.length) {
    document.body.innerHTML = '<p style="padding:30px;color:#eee;font:15px Segoe UI">Данных карт нет. Соберите их: <code>py -3 tools\\build_map.py</code></p>';
    return;
  }
  wire();
  setTab(UI.tab);
  toggleSide(REMOTE ? innerWidth >= 900 : UI.side !== false);
  if (REMOTE) {
    document.body.classList.add("remote-map");
    wireRemoteButtons();
    // Вид карты и кнопки «Следить» и «Курс» придут с компьютера. Если он их ещё не присылал, следим за игроком.
    gps.follow = true;
    gps.rot = false;
    gps.on = true;
    updateGpsUi();
    pollGps();
    gps.timer = setInterval(pollGps, 100);
    pollShareView();
    setInterval(pollShareView, 300);
  }
  const h = readHash();
  const det = detected();
  const start = det && det.ok ? det.key
    : h && window.DZ_DATA[h.key] ? h.key : (window.DZ_DATA[UI.map] ? UI.map : maps[0].key);
  openMap(start, h && h.key === start ? h.view : null);
  applyHostFilters();
  if (det) setTimeout(() => toast(det.text, 6000), 300);
  if (who()) { updateGpsUi(); friendSnap = gps.follow; watchFriend(); }   // пришли из 3D, где смотрели на друга
})();
