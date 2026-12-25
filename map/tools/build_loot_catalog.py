"""Собирает русский справочник лута и сопоставляет постройки lootProtos с 3D-моделями: data/loot_catalog.js.

  py -3 tools\\build_loot_catalog.py
"""
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from dzfiles import Pbo

ROOT = Path(__file__).resolve().parent.parent
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\DayZ")


LANG = "russian"   # колонка stringtable.csv: english / russian


def load_strings(lang=LANG):
    pbo = Pbo(GAME / "dta" / "languagecore.pbo")
    text = pbo.read("stringtable.csv").decode("utf-8", "replace")
    reader = csv.reader(io.StringIO(text))
    hdr = [h.strip().lower() for h in next(reader)]
    li = hdr.index(lang)
    en_i = hdr.index("english")
    out = {}
    for row in reader:
        if len(row) <= li:
            continue
        k = row[0].strip().lower()
        val = (row[li] or row[en_i] or "").strip()
        if k and val:
            out[k] = val
    return out


def lookup_item_text(cls, strings):
    c = cls.lower()
    # стандартные ключи DayZ: cfgvehicles_<cls>0 (название), cfgvehicles_<cls>1 (описание)
    # для цветных вариантов (например Barrel_Blue) пробуем также базовое имя до последнего '_'
    bases = [c]
    if "_" in c:
        bases.append(c.rsplit("_", 1)[0])
        bases.append(c.split("_", 1)[0])
    name = desc = ""
    for b in bases:
        for pref in ("cfgvehicles_", "cfgweapons_", "cfgmagazines_", "cfgammo_", ""):
            if not name:
                name = strings.get(pref + b + "0", "") or strings.get("str_" + pref + b + "0", "")
            if not desc:
                desc = strings.get(pref + b + "1", "") or strings.get("str_" + pref + b + "1", "")
        if name:
            break
    if not name:
        name = cls.replace("_", " ")
    elif "_" in cls:
        # если нашли имя по базе (например «Бочка»), допишем цвет/вариант в скобках
        suf = cls.rsplit("_", 1)[1]
        if suf.lower() not in name.lower() and suf in ("Blue", "Green", "Red", "Yellow", "Black", "White", "Brown", "Grey", "Olive", "Tan", "Camo", "Pink", "Orange"):
            name = f"{name} ({suf})"
    return name, desc


def load_types(strings):
    pbo = Pbo(GAME / "Addons" / "worlds_chernarusplus_ce.pbo")
    root = ET.fromstring(pbo.read("db\\types.xml"))
    items = []
    for t in root.findall("type"):
        cls = t.attrib.get("name", "")
        nom = int((t.findtext("nominal") or "0").strip() or 0)
        mn = int((t.findtext("min") or "0").strip() or 0)
        if nom <= 0 and mn <= 0:
            continue
        cat_el = t.find("category")
        cat = cat_el.attrib.get("name", "lootdispatch") if cat_el is not None else "lootdispatch"
        usage = [u.attrib["name"] for u in t.findall("usage") if "name" in u.attrib]
        if not usage:
            continue
        tiers = []
        for v in t.findall("value"):
            vn = v.attrib.get("name", "")
            m = re.match(r"Tier(\d+)", vn)
            if m:
                tiers.append(int(m.group(1)))
            elif vn == "Unique":
                tiers.append(5)
        name, desc = lookup_item_text(cls, strings)
        items.append({
            "id": cls,
            "n": name,
            "d": desc[:140],
            "c": cat,
            "u": usage,
            "t": sorted(set(tiers)),
        })
    items.sort(key=lambda x: x["n"].lower())
    return items


def match_proto_models():
    t = (ROOT / "data" / "chernarus.js").read_text(encoding="utf-8")
    i = t.index('DZ_DATA["chernarus"]')
    i = t.index("{", i)
    data, _ = json.JSONDecoder().raw_decode(t, i)
    protos = [p["name"] for p in data["lootProtos"]]

    models = json.loads((ROOT / "data" / "3d" / "chernarus" / "models.json").read_text(encoding="utf-8"))
    by_stem = {}
    for idx, m in enumerate(models):
        stem = Path(m["n"].replace("\\", "/")).stem.lower()
        by_stem.setdefault(stem, idx)

    mapping = {}
    for name in protos:
        low = name.lower()
        cands = [low]
        for pref in ("land_", "staticobj_", "wreck_"):
            if low.startswith(pref):
                cands.append(low[len(pref):])
        for c in cands:
            if c in by_stem:
                mapping[name] = by_stem[c]
                break
    return mapping, len(protos)


def main():
    print(f"Читаю stringtable.csv ({LANG})...", flush=True)
    strings = load_strings(LANG)
    print(f"  строк локализации: {len(strings)}", flush=True)
    items = load_types(strings)
    print(f"  предметов лута: {len(items)}", flush=True)
    ovr_file = ROOT / "data" / "loot_ru_overrides.json"
    if ovr_file.exists():
        ovr = json.loads(ovr_file.read_text(encoding="utf-8"))
        applied = 0
        for it in items:
            o = ovr.get(it["id"])
            if not o:
                continue
            if o.get("n"):
                it["n"] = o["n"]
            if "d" in o:
                it["d"] = o["d"]
            applied += 1
        print(f"  русских оверрайдов применено: {applied}", flush=True)
    # финальный проход: английские цвета в хвосте названия -> русские
    suf_ru = {"blue": "синий", "green": "зелёный", "red": "красный", "yellow": "жёлтый", "black": "чёрный",
              "white": "белый", "brown": "коричневый", "grey": "серый", "olive": "оливковый", "tan": "песочный",
              "camo": "камуфляж", "pink": "розовый", "orange": "оранжевый"}
    for it in items:
        m = re.search(r"\((\w+)\)$", it["n"])
        if m and m.group(1).lower() in suf_ru:
            it["n"] = it["n"][:m.start()] + f"({suf_ru[m.group(1).lower()]})"
    mapping, total_p = match_proto_models()
    print(f"  сопоставлено построек с 3D-моделями: {len(mapping)} / {total_p}", flush=True)
    out = ROOT / "data" / "loot_catalog.js"
    payload = json.dumps({"items": items, "protoModels": mapping}, ensure_ascii=False, separators=(",", ":"))
    out.write_text(f"window.DZ_LOOT_CATALOG = {payload};\n", encoding="utf-8")
    print(f"Готово: {out} ({out.stat().st_size / 1e3:.0f} КБ)", flush=True)


if __name__ == "__main__":
    main()
