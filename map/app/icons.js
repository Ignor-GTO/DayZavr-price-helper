// Значки ванильной карты DayZ для слоёв с флажками: события, транспорт, лут.
// Файлы: DZ/gear/navigation/data/map_*_ca.paa, цвета: MapDefaults и CfgLocationTypes игры.
(function () {
  const COLOR = {
    border_cross: "#c7000d", bunker: "#000", busstop: "#2642de", camp: "#70614d", factory: "#000", fir: "#406633",
    firedep: "#c20000", govoffice: "#383682", hospital: "#2642de", police: "#1c1a40", quay: "#000", ruin: "#000",
    station: "#000", store: "#000", viewpoint: "#c7000d", viewtower: "#000", vineyard: "#406633", waterpump: "#3373b3",
  };
  // Машин, вертолётов и животных на ванильной карте нет: у них остаётся прежний символ.
  const EVENT = {
    StaticPoliceCar: "police", StaticPoliceSituation: "police", StaticAmbulance: "hospital", StaticMilitaryConvoy: "bunker",
    StaticTrain: "station", StaticChristmasTree: "fir", StaticBonfire: "camp", StaticContaminatedArea: "border_cross",
    StaticWaterTruck: "waterpump", StaticBoatFishing: "quay", StaticBoatMilitary: "quay",
    VehicleBoat: "quay", VehicleMilitaryBoat: "quay", VehicleTransitBus: "busstop",
  };
  const USAGE = {
    Military: "bunker", Police: "police", Medic: "hospital", Firefighter: "firedep", Prison: "viewtower", Hunting: "camp",
    Industrial: "factory", Farm: "vineyard", Office: "govoffice", Town: "store", Village: "waterpump", Coast: "quay",
    Lunapark: "viewpoint", Historical: "ruin", ContaminatedArea: "border_cross", SeasonalEvent: "fir",
  };
  const own = (o, k) => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : "");
  const url = (file) => `img/icons/${file}.png`;
  const shape = (file, color) => `<i class="dz-m" style="-webkit-mask-image:url(${url(file)});mask-image:url(${url(file)});background:${color}"></i>`;

  // Событие: светлый кружок цвета бумажной карты, на нём значок в родном цвете.
  function event(name, symbol) {
    const file = own(EVENT, name);
    return `<span class="dz-plate">${file ? shape(file, COLOR[file]) : symbol}</span>`;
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
