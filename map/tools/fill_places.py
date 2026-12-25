"""Названия мест Sakhal и Nasdara.

В клиенте DayZ у этих карт нет class Names, поэтому координаты взяты из
опубликованных таблиц игровых конфигов (метры от юго-западного угла).
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# name, latin, type, x, z
SAKHAL = [
    ("Петропавловск-Сахалинский", "Petropavlovsk-Sakhalskiy", "Capital", 4749, 10695),
    ("Анива", "Aniva", "City", 12895, 7273),
    ("Бурукан", "Burukan", "City", 2706, 6540),
    ("Ногово", "Nogovo", "City", 7814, 7949),
    ("Рудногорск", "Rudnogorsk", "City", 13587, 12152),
    ("Североморск", "Severomorsk", "City", 9544, 13656),
    ("Байково", "Baykovo", "Village", 14571, 9794),
    ("Болотное", "Bolotnoe", "Village", 5040, 8667),
    ("Дудино", "Dudino", "Village", 6233, 7245),
    ("Эвай", "Evay", "Village", 7954, 13512),
    ("Лесогоровка", "Lesogorovka", "Village", 10969, 9695),
    ("Матросово", "Matrosovo", "Village", 14233, 11586),
    ("Орлово", "Orlovo", "Village", 10373, 13348),
    ("Подгорное", "Podgornoe", "Village", 10985, 13209),
    ("Рыбное", "Rybnoe", "Village", 12471, 12667),
    ("Сахалаг", "Sakhalag", "Village", 12163, 9698),
    ("Шантар", "Shantar", "Village", 2278, 3413),
    ("Шумное", "Shumnoe", "Village", 14383, 8842),
    ("Советское", "Sovetskoe", "Village", 6413, 12783),
    ("Туманово", "Tumanovo", "Village", 8417, 13646),
    ("Восток", "Vostok", "Village", 13910, 8337),
    ("Высокое", "Vysokoe", "Village", 11186, 7966),
    ("Ясноморск", "Yasnomorsk", "Village", 6951, 13331),
    ("Южное", "Yuzhnoe", "Village", 10972, 6323),
    ("Жупаново", "Zhupanovo", "Village", 5741, 12516),
    ("Аян", "Ayan", "Local", 1243, 3022),
    ("Черепаха", "Cherepakha", "Local", 835, 11285),
    ("Чёрный Мыс", "Chernyy Mys", "Local", 5084, 3592),
    ("Долиновка", "Dolinovka", "Local", 9831, 9835),
    ("Елизарово", "Elizarovo", "Local", 13492, 5178),
    ("Горячево", "Goryachevo", "Local", 8774, 10059),
    ("Итуруп", "Iturup", "Local", 10371, 10700),
    ("Кекра", "Kekra", "Local", 7188, 4235),
    ("Кетой", "Ketoy", "Local", 5755, 2066),
    ("Мрак", "Mrak", "Local", 8443, 1328),
    ("Неран", "Neran", "Local", 2666, 9297),
    ("Ракетная бухта", "Raketnaya bukhta", "Marine", 4396, 7269),
    ("Сахалинская ГеоЭС", "Sakhalskaya GeoES", "Local", 8407, 10204),
    ("Сломанный", "Slomannyy", "Local", 6313, 6454),
    ("Солиско", "Solisko", "Local", 12653, 2121),
    ("Спутник", "Sputnik", "Local", 7786, 14802),
    ("Таранай", "Taranay", "Local", 9706, 6584),
    ("Тихое", "Tikhoe", "Local", 6260, 8669),
    ("Точка", "Tochka", "Local", 3755, 14402),
    ("Тугур", "Tugur", "Local", 1738, 6131),
    ("Тунгар", "Tungar", "Local", 12630, 14135),
    ("Уруп", "Urup", "Local", 1537, 891),
    ("Ушки", "Ushki", "Local", 10817, 14631),
    ("Утичий", "Utichiy", "Local", 8628, 5146),
    ("Утёс", "Utyos", "Local", 5453, 14535),
    ("Ясная Поляна", "Yasnaya Polyana", "Local", 8116, 9191),
    ("Звёздный никель", "Zvezdnyy nikel", "Local", 12033, 10323),
    ("Ледяной гребень", "Ledyanoy greben", "Hill", 10756, 8669),
    ("Одинокий вулкан", "Odinokiy vulkan", "Hill", 10029, 12087),
    ("Острый", "Ostryy", "Hill", 11546, 11669),
    ("Пик Волчий", "Pik Volchiy", "Hill", 8196, 11668),
    ("Пик Восточный", "Pik Vostochnyy", "Hill", 12835, 9418),
    ("Сторож", "Storozh", "Hill", 8776, 12791),
    ("Тройка", "Troyka", "Hill", 9016, 9268),
    ("Тупой", "Tupoy", "Hill", 11898, 11267),
]

NASDARA_CITY = {
    "Bam-e Sabz", "Bustanshahr", "Dar-e Ardis", "Dashtabad", "Gandomabad", "Gard Abad",
    "Jui Bar District", "Kamar Zir", "Karkhana District", "Khorramabad", "Kucha Dar",
    "No Abad", "OKB-754", "Pesh Kuh", "Registan District", "Sabzabad", "Shah Yailaq",
    "Terminal Nas", "Ziarat District",
}
NASDARA_VILLAGE = {
    "Anar Juy", "Bad Asyab", "Bagh-e Dara", "Bagh-e Mir", "Bala Kalay", "Bar Kalay",
    "Bazar-e Kohna", "Chahar Tut", "Chashme Sabz", "Dahana", "Dahaneh-e Kavir", "Dara-e Nur",
    "Darvazeh-e Gharb", "Dashtabad Airbase", "Dehqankalay", "Dost Kalay", "Gul Dara", "Gul Zar",
    "Kariz-e Marz", "Karizak", "Kati Golzar", "Mal Kalay", "Manda Marz", "Marz-e Lut",
    "Mian Dara", "Mian Deh", "Nasdar-Beton factory", "Panj Asyab", "Pay-e Kuh", "Payan Kalay",
    "Pesh Dasht", "Pir Kalay", "Qala-e Kuhna", "Sabz Pashan", "Salar Abad", "Sar-e Deh",
    "Sarman-Naft refinery", "Shinkalay", "Shinkay Wadi", "Suvin Shahr", "Tor Dara", "Tut Dara",
    "Tut Mian", "Varzaneh", "Yak Chinar", "Zulfiqar missile base",
}
NASDARA_HILL = {
    "Kuh-e Shamal", "Loy Tapa", "Sabz Tapa", "Sar-e Band", "Se Khah", "Shana Kuh",
    "Spinkay Tapa", "Tak Tapa", "Zanu Ghar",
}
NASDARA_WATER = {"Hamoon-e Sarman", "Sadd-e Marek", "Sefid Darya", "Sefid-Darya", "Siyah Darya"}


def sakhal_places():
    out = []
    for i, (name, aka, kind, x, z) in enumerate(SAKHAL):
        out.append({"name": name, "aka": aka, "type": kind, "x": x, "z": z, "id": f"sakhal_{i}"})
    return out


def nasdara_type(name):
    if name == "Nasdara":
        return "Capital"
    if name in NASDARA_CITY:
        return "City"
    if name in NASDARA_VILLAGE:
        return "Village"
    if name in NASDARA_HILL:
        return "Hill"
    if name in NASDARA_WATER:
        return "Marine"
    return "Local"


def nasdara_places(table_path):
    rows = []
    for line in Path(table_path).read_text(encoding="utf-8").splitlines():
        if not line.startswith("| ") or line.startswith("| Place") or line.startswith("| ---"):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 2 or " / " not in parts[1]:
            continue
        name = parts[0]
        x_s, z_s = [p.strip() for p in parts[1].split("/")]
        try:
            x, z = float(x_s), float(z_s)
        except ValueError:
            continue
        rows.append((name, x, z))
    # таблица городов повторяется в общем списке
    seen = set()
    out = []
    for name, x, z in rows:
        key = (name, x, z)
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": name, "type": nasdara_type(name), "x": x, "z": z, "id": f"nasdara_{len(out)}"})
    return out


def patch_js(key, places):
    path = DATA / f"{key}.js"
    text = path.read_text(encoding="utf-8")
    start = text.find('{"key"')
    data = json.loads(text[start:].rstrip().rstrip(";"))
    data["places"] = places
    js = "window.DZ_DATA = window.DZ_DATA || {};\nDZ_DATA[%s] = %s;\n" % (
        json.dumps(key), json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    path.write_text(js, encoding="utf-8")
    print(key, "places", len(places))


def main():
    table = Path(r"C:\Users\virus\.grok\agent-host-daemon\projects\c-Games-dayz-DayZavr-price-helper\agent-tools\e597ffb2-a7c8-475f-a965-b91e1c62372b.txt")
    fallback = {"sakhal": sakhal_places(), "nasdara": nasdara_places(table)}
    (DATA / "places_fallback.json").write_text(json.dumps(fallback, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, places in fallback.items():
        patch_js(key, places)


if __name__ == "__main__":
    main()
