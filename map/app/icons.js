// Значки карты для слоёв с флажками: события, транспорт, постройки.
// Вид как на iZurvive и xam.nu: цветной кружок со светлым ободком и светлым рисунком.
// У заметных построек свой рисунок по типу здания, обычные дома и сараи остаются точками.
(function () {
  const CREAM = "#f7f3e3";
  const MIL = "#b31212", POL = "#0b74c9", MED = "#a608a4", FIRE = "#e06a00", JAIL = "#7a1c1c";
  const HUNT = "#3f8f0c", IND = "#b06a0a", FARM = "#4fb012", SCHOOL = "#4b4fd0", OFFICE = "#1d63a8";
  const TOWN = "#0a4fb5", VILLAGE = "#2f78b8", COAST = "#3f9fe8", WATER = "#08a6a3", WRECK = "#757575";
  const CRASH = "#d81b60", VEH = "#df830e", HOLIDAY = "#f0173f", GAS = "#a51fc0";

  // цвет категории лута
  const COLORS = {
    Military: MIL, MilitaryEast: MIL, MilitaryWest: "#c23a1a", Police: POL, Medic: MED, Firefighter: FIRE, Prison: JAIL,
    Hunting: HUNT, Industrial: IND, Farm: FARM, School: SCHOOL, Office: OFFICE, Town: TOWN, Village: VILLAGE,
    Coast: COAST, Lunapark: "#c2186b", Historical: "#7a5c3e", ContaminatedArea: GAS, SeasonalEvent: HOLIDAY,
    Special: "#00897b", Underground: "#5d4a3a",
  };

  // Рисунки в квадрате 24×24. Заливка, а линии заданы обводкой.
  const S = (d, w = 2.4) => `<path d="${d}" fill="none" stroke="#000" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
  const P = (d) => `<path d="${d}" fill-rule="evenodd"/>`;
  const R = (x, y, w, h, r = 0) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"/>`;
  const C = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}"/>`;
  const G = {
    cross: P("M9.5 3h5v6.5H21v5h-6.5V21h-5v-6.5H3v-5h6.5z"),
    medic: S("M12 3.5v17M4.6 7.8l14.8 8.4M19.4 7.8L4.6 16.2", 3.6),
    tent: P("M12 3l10 17h-7l-3-7-3 7H2z"),
    medtent: P("M12 3l10 17H2zM11 9v3H8v2h3v3h2v-3h3v-2h-3V9z"),
    shield: P("M12 2l8 3v6c0 5-3.4 9-8 11-4.6-2-8-6-8-11V5zM12 7l1.3 2.8 3 .3-2.3 2 .7 3-2.7-1.6-2.7 1.6.7-3-2.3-2 3-.3z"),
    extinguisher: R(7, 8, 8, 13, 3) + R(9.5, 5, 3, 3) + R(7, 3, 9, 2.2, 1) + S("M15 5c3 0 4 2 4 5v3", 2),
    fuel: P("M4 3h11v18H4zM6.5 5.5v5h6v-5z") + R(3, 19.5, 13, 2.5) + S("M15 11h1.5a1.5 1.5 0 0 1 1.5 1.5v4a1.5 1.5 0 0 0 3 0V8l-3-3.5", 2),
    cart: S("M2.5 4h3l2.5 11h11", 2.4) + P("M6.5 6.5H21l-2 6.5H8z") + C(9, 19.5, 2) + C(18, 19.5, 2),
    mug: P("M4 6h12v15H4zM7 9v9h1.8V9zM11.2 9v9H13V9z") + S("M16 9h2.5a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H16", 2.4) + R(4, 3, 12, 2, 1),
    school: P("M12 4l11 5.5L12 15 1 9.5z") + P("M6 13.5l6 3 6-3V18c-3.5 2.5-8.5 2.5-12 0z") + R(20.5, 10, 1.6, 7),
    briefcase: P("M3 7h18v13H3zM3 11.5v1.6h7.5v1.6h3v-1.6H21v-1.6z") + S("M9 7V4.5h6V7", 2.2),
    bus: P("M5 3h14a2 2 0 0 1 2 2v13H3V5a2 2 0 0 1 2-2zM5.5 6v5h13V6zM6 15a1.4 1.4 0 1 0 2.8 0A1.4 1.4 0 0 0 6 15zM15.2 15a1.4 1.4 0 1 0 2.8 0 1.4 1.4 0 0 0-2.8 0z") + R(5, 18, 3, 3) + R(16, 18, 3, 3),
    piano: C(6.5, 18, 3.2) + C(16.5, 16, 3.2) + P("M7.5 18V5l11-3v14h-2.2V6.2L9.7 8.2V18z"),
    helmet: P("M3 15a9 9 0 0 1 18 0zM10.5 8.5v2h-2v2h2v2h3v-2h2v-2h-2v-2z") + R(1.5, 15.5, 21, 3, 1.5),
    container: P("M2 6h20v12H2zM5 8.5v7h1.8v-7zM9.2 8.5v7H11v-7zM13 8.5v7h1.8v-7zM17.2 8.5v7H19v-7z"),
    tower: P("M5 6l7-4 7 4z") + R(7, 7, 10, 4) + S("M8 11l-2 11M16 11l2 11M7.5 14l9.5 5M16.5 14L7 19", 1.9),
    siren: P("M6 17v-5a6 6 0 0 1 12 0v5z") + R(4, 18, 16, 3, 1) + S("M12 1.5v1.8M4 5l1.3 1.3M20 5l-1.3 1.3", 2),
    bars: S("M4 3v18M9.3 3v18M14.7 3v18M20 3v18M3 8h18M3 16h18", 2.2),
    radar: S("M12 12l6-6", 2.4) + `<circle cx="12" cy="12" r="8.5" fill="none" stroke="#000" stroke-width="2.4"/>` + `<circle cx="12" cy="12" r="4.3" fill="none" stroke="#000" stroke-width="2"/>` + C(12, 12, 1.8),
    bunker: P("M2 19v-5a10 7 0 0 1 20 0v5zM7 13v2.5h10V13z"),
    deerstand: P("M7 5l5-3 5 3z") + R(8, 6, 8, 5) + S("M8.5 11L6 22M15.5 11L18 22M7.5 15h9M6.8 18.5h10.4", 1.9),
    barn: P("M3 21V9l4-4 5-3 5 3 4 4v12zM8 13v8h8v-8z") + S("M8.5 13.5l7 7M15.5 13.5l-7 7", 1.6),
    feed: P("M2 8l10-5 10 5z") + R(5, 8, 2.2, 13) + R(16.8, 8, 2.2, 13) + R(7, 12, 10, 4),
    garage: P("M2 9l10-6 10 6v12h-3V11H5v10H2z") + R(6.5, 12.5, 11, 2) + R(6.5, 16, 11, 2) + R(6.5, 19.5, 11, 1.5),
    stack: P("M8 21l1.5-15h5L16 21z") + R(8.5, 4, 7, 2.2) + R(5, 20, 14, 2),
    factory: P("M2 21V11l6 3.5V11l6 3.5V4h4v17zM5 17v2h2v-2zM10 17v2h2v-2z"),
    boat: P("M11 3v12H4zM13 6v9h6zM2 17h20l-3 4H5z"),
    ship: P("M2 13h20l-3 6H5zM6 8h9v4H6zM8 4h3v3H8z") + S("M2 21.5h20", 1.6),
    anchor: S("M12 7v14M8 10h8M4 14c0 4 3.5 7 8 7s8-3 8-7", 2.4) + `<circle cx="12" cy="4.8" r="2.2" fill="none" stroke="#000" stroke-width="2.2"/>`,
    tap: R(4, 9, 10, 4) + P("M13 9h4a3 3 0 0 1 3 3v2h-4v-1h-3z") + R(8, 5, 2.5, 4) + R(5.5, 3.5, 7.5, 2.2, 1) + P("M18 16c1.2 1.8 2 2.8 2 3.8a2 2 0 0 1-4 0c0-1 .8-2 2-3.8z"),
    church: P("M11 1h2v2h2v2h-2v3h-2V5H9V3h2zM12 8l6 5v8h-4v-5h-4v5H6v-8z"),
    castle: P("M3 21V5h3v3h2.5V5h3v3h1V5h3v3H18V5h3v16h-6.5v-5a2.5 2.5 0 0 0-5 0v5z"),
    crane: R(7, 4, 2.6, 18) + R(2, 4, 20, 2.4) + R(2, 6.4, 4, 3) + R(18, 6.4, 1.5, 6) + R(16.8, 12.4, 4, 2.5) + R(4.5, 20.5, 7.5, 2),
    lighthouse: P("M8 22l2-13h4l2 13z") + R(9, 5, 6, 3) + P("M8.5 4.5L12 1l3.5 3.5z") + S("M6.5 6.5H3M17.5 6.5H21", 1.8),
    wheel: `<circle cx="12" cy="10.5" r="8" fill="none" stroke="#000" stroke-width="2"/>` + S("M12 2.5v16M4 10.5h16M6.3 4.8l11.4 11.4M17.7 4.8L6.3 16.2", 1.4) + S("M12 10.5L7 22M12 10.5l5 11.5", 2.2),
    radio: S("M12 7l-5 15M12 7l5 15M9.5 15h5M8.5 18.5h7", 2) + C(12, 6, 2.2) + S("M7.5 2.5a6 6 0 0 0 0 7M16.5 2.5a6 6 0 0 1 0 7", 1.8),
    watertower: P("M6 6l6-4 6 4v6H6z") + S("M8 12l-2 10M16 12l2 10M7.3 15.5l9.8 4.5M16.7 15.5L6.9 20", 1.8),
    house: P("M12 3l10 9h-3v9h-5v-6h-4v6H5v-9H2z"),
    ruin: P("M3 21V6h2.5v2.5h2V6H10v8h3v-3h3v3h2v-2h3v9z"),
    car: P("M2 16v-4l2.5-1 2.5-4.5h9l3.5 4.5 2.5 1v4zM8 8l-1.5 3H11V8zM12.8 8v3h4.7l-2.3-3z") + C(7, 17, 2.6) + C(17, 17, 2.6),
    jeep: P("M2 16V7h13l3 4.5 4 .5v4zM4.5 9v2.5H9V9zM11 9v2.5h4.5L14 9z") + C(7, 17, 2.8) + C(17, 17, 2.8),
    truck: R(1.5, 5, 13, 11, 1) + P("M15.5 8.5H19l3.5 4V16h-7zM17 10v2.5h3.3L19 10z") + C(6, 17.5, 2.6) + C(18, 17.5, 2.6),
    bike: `<circle cx="5.5" cy="16" r="3.5" fill="none" stroke="#000" stroke-width="2.2"/><circle cx="18.5" cy="16" r="3.5" fill="none" stroke="#000" stroke-width="2.2"/>` + S("M5.5 16l4-6h5l4 6M13 6h3l2.5 10M8 10H6", 2.2),
    heli: R(3, 4, 18, 2, 1) + R(11, 6, 2, 3) + P("M8 9h7a5 5 0 0 1 5 5v2H8zM14 11v3h4a3 3 0 0 0-3-3z") + R(2, 11, 7, 2.2) + R(1.5, 9, 2, 4) + S("M8 19.5h11M10 16v3.5M16 16v3.5", 1.8),
    crate: P("M3 5h18v15H3zM6 8v9h12V8z") + S("M6 8l12 9M18 8L6 17", 2),
    train: P("M7 2.5h10a3 3 0 0 1 3 3V16a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5.5a3 3 0 0 1 3-3zM6.5 6v5h11V6zM7 14.5a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 0 0-2.6 0zM14.4 14.5a1.3 1.3 0 1 0 2.6 0 1.3 1.3 0 0 0-2.6 0z") + S("M8 18l-3 4M16 18l3 4", 2),
    planks: R(2, 5, 20, 3.5, 1) + R(4, 10.3, 18, 3.5, 1) + R(2, 15.6, 20, 3.5, 1),
    bricks: R(2, 5, 9, 4) + R(13, 5, 9, 4) + R(2, 10.5, 4, 4) + R(7.5, 10.5, 9, 4) + R(18, 10.5, 4, 4) + R(2, 16, 9, 4) + R(13, 16, 9, 4),
    flame: P("M12 2c1 4 6 6.5 6 12a6 6 0 0 1-12 0c0-2.5 1.2-4 2.5-5 .2 2 1 3 2 3.5C10 9 10.5 5 12 2z"),
    bonfire: P("M12 2c1 3 4.5 5 4.5 9a4.5 4.5 0 0 1-9 0c0-2 1-3 2-4 .2 1.5.8 2.2 1.5 2.5C10.5 7 11 4 12 2z") + S("M4 21l16-4M20 21L4 17", 2.4),
    tree: P("M12 1.5l5 6.5h-2.5l4.5 6h-3l4 5.5h-6.5V22h-3v-2.5H4l4-5.5H5l4.5-6H7z"),
    star: P("M12 2l3 6.5 7 .8-5.2 4.8 1.4 7L12 17.6l-6.2 3.5 1.4-7L2 9.3l7-.8z"),
    bio: C(12, 7, 4) + C(7.5, 15, 4) + C(16.5, 15, 4),
    lock: P("M5 10h14v11H5zM11 13.5v4h2v-4z") + S("M8 10V7a4 4 0 0 1 8 0v3", 2.4),
    drop: P("M12 2c3 5 7 9 7 13a7 7 0 0 1-14 0c0-4 4-8 7-13z"),
    flask: P("M9 2h6v2h-1v5l6 10a2 2 0 0 1-1.7 3H5.7A2 2 0 0 1 4 19l6-10V4H9zM10.5 13l-2 3.5h7l-2-3.5z"),
    backpack: P("M7 5h10a3 3 0 0 1 3 3v13H4V8a3 3 0 0 1 3-3zM8 14v4h8v-4z") + S("M9.5 5V3.5h5V5", 2),
    paw: `<ellipse cx="12" cy="16" rx="5.5" ry="4.5"/>` + C(5, 10, 2.3) + C(9.3, 5.8, 2.3) + C(14.7, 5.8, 2.3) + C(19, 10, 2.3),
    skull: P("M12 2a9 8.5 0 0 0-5 15.5V21h10v-3.5A9 8.5 0 0 0 12 2zM8.5 9a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4zM15.5 9a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z"),
    wrench: P("M15 2.5a5.5 5.5 0 0 0-5 7.8L3 17.3a2.6 2.6 0 0 0 3.7 3.7l7-7a5.5 5.5 0 0 0 7.8-5l-3.3 3.3-3-1-1-3z"),
    deer: S("M8 21v-6l-4-4V3M4 8L1.5 6M8 15l-1-6M16 21v-6l4-4V3M20 8l2.5-2M16 15l1-6", 2.2) + P("M8 14h8l-2 7h-4z"),
  };

  const own = (o, k) => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : "");
  const glyphSvg = (g) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="96" height="96" fill="#000">${G[g]}</svg>`;
  const dataUrl = (g) => "data:image/svg+xml;charset=utf-8," + encodeURIComponent(glyphSvg(g));

  const css = document.createElement("style");
  css.textContent = Object.keys(G).map((g) => `.dz-g-${g}{-webkit-mask-image:url("${dataUrl(g)}");mask-image:url("${dataUrl(g)}")}`).join("\n");
  document.head.append(css);

  // событие: [рисунок, цвет]
  const EVENT = {
    VehicleCivilianSedan: ["car", VEH], VehicleSedan02: ["car", VEH], VehicleHatchback02: ["car", VEH],
    VehicleOffroadHatchback: ["jeep", VEH], VehicleOffroad: ["jeep", VEH], VehicleOffroad02: ["jeep", VEH],
    VehicleTruck01: ["truck", VEH], VehicleTransitBus: ["bus", VEH], VehicleMotorbike: ["bike", VEH],
    VehicleBoat: ["boat", VEH], VehicleMilitaryBoat: ["boat", VEH],
    StaticAmbulance: ["cross", CRASH], StaticPoliceCar: ["shield", CRASH], StaticPoliceSituation: ["siren", CRASH],
    StaticMilitaryConvoy: ["truck", CRASH], StaticTrain: ["train", CRASH], StaticWaterTruck: ["drop", WATER],
    StaticHeliCrash: ["heli", CRASH], StaticHeliCrashBig: ["heli", CRASH], StaticAirplaneCrate: ["crate", CRASH],
    StaticContaminatedArea: ["bio", GAS], StaticScientist: ["flask", CRASH], StaticContainerLocked: ["lock", CRASH],
    StaticBoatFishing: ["boat", COAST], StaticBoatMilitary: ["boat", CRASH],
    StaticChristmasTree: ["tree", HOLIDAY], StaticSantaCrash: ["star", CRASH], StaticBonfire: ["bonfire", HOLIDAY],
    ItemPlanks: ["planks", "#5d4037"], ItemBricks: ["bricks", "#8d4a32"], Loot: ["backpack", "#5d4037"],
  };
  // категория в списке слоёв
  const USAGE = {
    Military: "helmet", MilitaryEast: "helmet", MilitaryWest: "helmet", Police: "shield", Medic: "cross",
    Firefighter: "extinguisher", Prison: "bars", Hunting: "deer", Industrial: "factory", Farm: "barn",
    Office: "briefcase", School: "school", Town: "cart", Village: "house", Coast: "anchor", Lunapark: "wheel",
    Historical: "castle", ContaminatedArea: "bio", SeasonalEvent: "tree", Special: "star", Underground: "bunker",
  };

  // Постройка: [шаблон имени, рисунок, цвет, вид]. Вид "flat" — рисунок без кружка.
  // Цвет null означает цвет категории, по которой постройку показали.
  const BUILDINGS = [
    [/wreck_.*(truck|ural|mtvr|trailer|ikarus|caravan|bradley|btr)/, "truck", WRECK, "flat"],
    [/wreck_.*(c130|mi8|uh1)/, "heli", WRECK, "flat"],
    [/wreck_.*offroad/, "jeep", WRECK, "flat"],
    [/wreck_/, "car", WRECK, "flat"],
    [/well_pump/, "tap", WATER],
    [/hospital/, "cross", MED],
    [/healthcare|medical_room|basement_medical|shelter_medical|containerhabitat_medical/, "medic", MED],
    [/medical_tent/, "medtent", MED],
    [/policestation/, "shield", POL],
    [/firestation/, "extinguisher", FIRE],
    [/prison_(main|side)|storage_prison/, "bars", JAIL],
    [/fuelstation/, "fuel", TOWN],
    [/store_carservice|repair_center/, "wrench", IND],
    [/(city|village)_store|store_street|bazaar_flat$|bazaar_flat_entrance/, "cart", TOWN],
    [/school/, "school", SCHOOL],
    [/^land_office|office_municipal/, "briefcase", OFFICE],
    [/_pub$|houseblock_1f_corner$/, "mug", TOWN],
    [/house_2b03$/, "piano", VILLAGE],
    [/busstop|busstation/, "bus", TOWN],
    [/rail_station/, "train", TOWN],
    [/deerstand/, "deerstand", HUNT],
    [/feedshack/, "feed", HUNT],
    [/camp_house/, "tent", HUNT],
    [/barn_|farm_cowshed/, "barn", FARM],
    [/^land_garage_/, "garage", IND],
    [/smokestack|coolingstack/, "stack", IND],
    [/boat_small|patrolboat/, "boat", COAST],
    [/ship_(big|medium)/, "ship", COAST],
    [/containerlocked/, "lock", null],
    [/^land_container_/, "container", null],
    [/mil_atc|controltower|airfield_small_control|airport_small_main|tisy_radar|tisy_launchcontrol|mil_radome/, "radar", MIL],
    [/(tisy|rocketbase)_garages|hangar|aircraftshelter/, "garage", null],
    [/guardtower|watchtower|hbarriertower/, "tower", MIL],
    [/guardhouse|guardbox|guardshed/, "siren", MIL],
    [/barracks|airfield_hq|tisy_hq/, "helmet", MIL],
    [/mil_tent/, "tent", MIL],
    [/containerhabitat/, "container", null],
    [/^land_bunker|tunnel_single_bunker|underground_entrance|bunker_facility|warheadstorage_main|missilestorage/, "bunker", null],
    [/tradtent/, "tent", null],
    [/train_742/, "train", null],
    [/mi8_civilian/, "heli", null],
    [/supplybox/, "crate", null],
    [/mobilelaboratory/, "flask", null],
    [/^bonfire$/, "bonfire", HOLIDAY],
    [/^christmastree/, "tree", HOLIDAY],
    [/church|chapel/, "church", "#fff", "flat"],
    [/castle_bergfrit|castle_bastion|mosque_big_main|tajbegpalace_middle|mausoleum/, "castle", "#fff", "flat"],
    [/lighthouse/, "lighthouse", "#fff", "flat"],
    [/construction_crane|pier_crane/, "crane", "#fff", "flat"],
    [/lunapark/, "wheel", "#fff", "flat"],
    [/tower_tc|radar_tall|radio_building/, "radio", "#fff", "flat"],
    [/watertower/, "watertower", "#fff", "flat"],
  ];
  // Частые мелкие постройки: на среднем масштабе остаются точками, чтобы не закрывать карту.
  const MINOR = new Set(["container", "garage", "car", "truck", "jeep", "boat", "barn", "crane", "mug", "bus", "piano"]);
  const kinds = new Map();
  function kindOf(name) {
    let k = kinds.get(name);
    if (k === undefined) {
      const n = String(name).toLowerCase();
      k = BUILDINGS.find((b) => b[0].test(n)) || null;
      kinds.set(name, k);
    }
    return k;
  }
  // Значок постройки или null, если это обычная точка.
  function building(proto, usage) {
    const k = kindOf(proto.name);
    if (!k) return null;
    let color = k[2] || own(COLORS, usage) || "#888";
    if (color === WRECK && (usage === "Police" || usage === "Medic" || usage === "Firefighter")) color = COLORS[usage];
    return { g: k[1], color, flat: k[3] === "flat", minor: MINOR.has(k[1]) };
  }

  const shape = (g, color) => `<i class="dz-m dz-g-${g}" style="background:${color}"></i>`;
  const plate = (g, color) => `<span class="dz-plate" style="background:${color}">${shape(g, CREAM)}</span>`;
  const flats = new Set();
  function flat(g, color) {
    const cls = `dz-f-${g}-${color.slice(1)}`;
    if (!flats.has(cls)) {
      flats.add(cls);
      const paint = (c) => G[g].replaceAll("#000", c);
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -2 28 28">` +
        `<g fill="#000" stroke="#000" stroke-width="3" stroke-linejoin="round">${paint("#000").replace(/stroke-width="([\d.]+)"/g, (_, w) => `stroke-width="${+w + 3}"`)}</g>` +
        `<g fill="${color}">${paint(color)}</g></svg>`;
      css.textContent += `\n.${cls}{background:url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}") center/contain no-repeat}`;
    }
    return `<span class="dz-flat ${cls}"></span>`;
  }

  function event(name, symbol) {
    const ev = own(EVENT, name) || (name.startsWith("Infected") ? ["skull", "#8d6e63"] : name.startsWith("Animal") ? ["paw", "#6d6d6d"] : null);
    return ev ? plate(ev[0], ev[1]) : `<span class="dz-plate" style="background:#555">${symbol}</span>`;
  }
  function usage(name, color) {
    const g = own(USAGE, name);
    return g ? plate(g, color || COLORS[name]) : "";
  }
  function loot(b, color) {
    if (!b) return `<span class="dz-dot" style="background:${color}"></span>`;
    return b.flat ? flat(b.g, b.color) : plate(b.g, b.color);
  }

  // Для холста Leaflet: готовая картинка нужного размера.
  const images = {}, ready = {};
  const loaded = Promise.all(Object.keys(G).map((g) => new Promise((done) => {
    const im = images[g] = new Image();
    im.onload = () => { im.ready = true; done(); };
    im.onerror = done;
    im.src = dataUrl(g);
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
  function canvas(b, size) {
    const im = b && images[b.g];
    if (!im || !im.ready) return null;   // размер известен раньше самой картинки, пустую в кэш не берём
    const key = `${b.g}|${b.color}|${b.flat}|${size}`;
    if (ready[key]) return ready[key];
    const px = size * 2, c = document.createElement("canvas");
    c.width = c.height = px;
    const g = c.getContext("2d"), m = px / 2;
    if (b.flat) {
      const edge = 2.5, inner = px - edge * 2, black = tint(im, inner, "#000");
      for (let a = 0; a < 12; a++) g.drawImage(black, edge + Math.cos(a * Math.PI / 6) * edge, edge + Math.sin(a * Math.PI / 6) * edge);
      g.drawImage(tint(im, inner, b.color), edge, edge);
    } else {
      const ring = px * 0.08;
      g.fillStyle = "rgba(0,0,0,.55)";
      g.beginPath(); g.arc(m, m, m, 0, Math.PI * 2); g.fill();
      g.fillStyle = CREAM;
      g.beginPath(); g.arc(m, m, m - 1, 0, Math.PI * 2); g.fill();
      g.fillStyle = b.color;
      g.beginPath(); g.arc(m, m, m - 1 - ring, 0, Math.PI * 2); g.fill();
      const inner = Math.round(px * 0.6);
      g.drawImage(tint(im, inner, CREAM), (px - inner) / 2, (px - inner) / 2);
    }
    return ready[key] = c;
  }

  window.DZIcons = { event, usage, building, loot, canvas, loaded, colors: COLORS };
})();
