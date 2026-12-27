// Значки карты DayZ для слоёв с флажками: события, транспорт, лут.
// Без приставки: бумажная карта игры (DZ/gear/navigation/data/map_*_ca.paa) и её родные цвета.
// С приставкой s_: карта сервера (мод @INT_VppMap_CL), на бумажной таких обозначений нет.
(function () {
  const INK = "#1b1b1b", RED = "#b3151b", BLUE = "#2642de", GREEN = "#406633", ARMY = "#4c5a2a", BROWN = "#7a4a1e", WATER = "#2f6fae";
  // событие: [файл, цвет]
  const EVENT = {
    VehicleCivilianSedan: ["s_car", INK], VehicleSedan02: ["s_car", INK], VehicleHatchback02: ["s_car", INK],
    VehicleOffroadHatchback: ["s_car", GREEN], VehicleOffroad: ["s_car", GREEN], VehicleOffroad02: ["s_car", ARMY],
    VehicleTruck01: ["s_truck", INK], VehicleTransitBus: ["busstop", BLUE], VehicleMotorbike: ["s_bike", INK],
    VehicleBoat: ["s_boat", WATER], VehicleMilitaryBoat: ["s_boat", ARMY],
    StaticAmbulance: ["hospital", BLUE], StaticPoliceCar: ["police", "#1c1a40"], StaticPoliceSituation: ["police", RED],
    StaticMilitaryConvoy: ["s_truck", ARMY], StaticTrain: ["station", INK], StaticWaterTruck: ["s_drop", WATER],
    StaticHeliCrash: ["s_heli", RED], StaticHeliCrashBig: ["s_heli", RED], StaticAirplaneCrate: ["s_chest", ARMY],
    StaticContaminatedArea: ["s_radiation", "#5d7d00"], StaticScientist: ["s_tent", BLUE], StaticContainerLocked: ["s_lock", INK],
    StaticBoatFishing: ["s_boat", WATER], StaticBoatMilitary: ["s_boat", ARMY],
    StaticChristmasTree: ["fir", GREEN], StaticSantaCrash: ["s_star", RED], StaticBonfire: ["s_campfire", "#c4500c"],
    ItemPlanks: ["s_fence", BROWN], ItemBricks: ["s_fence", RED], Loot: ["s_backpack", INK],
    AnimalDeer: ["s_deer", BROWN], AnimalRoeDeer: ["s_deer", BROWN], AnimalBear: ["s_bear", BROWN], AnimalWolf: ["s_paw", RED],
    AnimalCow: ["s_paw", BROWN], AnimalSheep: ["s_paw", BROWN], AnimalWildBoar: ["s_paw", BROWN], AnimalGoat: ["s_paw", BROWN],
    AnimalPig: ["s_paw", BROWN],
  };
  const USAGE = {
    Military: "bunker", Police: "police", Medic: "hospital", Firefighter: "firedep", Prison: "s_lock", Hunting: "s_deer",
    Industrial: "factory", Farm: "s_apple", Office: "govoffice", School: "s_flag", Town: "store", Village: "s_base", Coast: "quay",
    Lunapark: "s_star", Historical: "ruin", ContaminatedArea: "s_radiation", SeasonalEvent: "fir",
  };
  const own = (o, k) => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : "");
  const url = (file) => `img/icons/${file}.png`;
  const shape = (file, color) => `<i class="dz-m" style="-webkit-mask-image:url(${url(file)});mask-image:url(${url(file)});background:${color}"></i>`;

  // Событие: светлый кружок цвета бумажной карты, на нём значок в родном цвете.
  function event(name, symbol) {
    const ev = own(EVENT, name) || (name.startsWith("Infected") ? ["s_zombie", GREEN] : null);
    return `<span class="dz-plate">${ev ? shape(ev[0], ev[1]) : symbol}</span>`;
  }
  // Лут: форма ванильная, цвет категории прежний, иначе 17 видов зданий не различить.
  function usage(name, color) {
    const file = own(USAGE, name);
    return file ? shape(file, color) : "";
  }

  // Для холста Leaflet: цветной значок с чёрной обводкой, готовый под нужный размер.
  const images = {}, ready = {};
  const loaded = Promise.all([...new Set(Object.values(USAGE))].map((file) => new Promise((done) => {
    const im = images[file] = new Image();
    im.onload = () => { im.ready = true; done(); };
    im.onerror = done;
    im.src = url(file);
  })));
  function tint(im, size, color) {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const g = c.getContext("2d");
    g.imageSmoothingQuality = "high";
    g.drawImage(im, 0, 0, size, size);
    g.globalCompositeOperation = "source-in";
    g.fillStyle = color;
    g.fillRect(0, 0, size, size);
    return c;
  }
  function canvas(name, color, size) {
    const im = images[own(USAGE, name)];
    if (!im || !im.ready) return null;   // размер известен раньше самой картинки, пустую в кэш не берём
    const key = `${name}|${color}|${size}`;
    if (ready[key]) return ready[key];
    const px = size * 2, edge = 3, c = document.createElement("canvas");
    c.width = c.height = px + edge * 2;
    const g = c.getContext("2d"), black = tint(im, px, "#000");
    for (let a = 0; a < 12; a++) g.drawImage(black, edge + Math.cos(a * Math.PI / 6) * edge, edge + Math.sin(a * Math.PI / 6) * edge);
    g.drawImage(tint(im, px, color), edge, edge);
    return ready[key] = c;
  }

  window.DZIcons = { event, usage, canvas, loaded };
})();
