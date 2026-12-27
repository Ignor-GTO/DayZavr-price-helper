"""Значки карты -> map/img/icons/*.png.

Основа: бумажная карта DayZ, DZ/gear/navigation/data/map_*_ca.paa.
Чего на ней нет (машины, вертолёт, лодка, костёр), берём с карты сервера: мод @INT_VppMap_CL,
gui/textures/int/icons/int_vpp_ic_*_ca.paa. Эти файлы получают приставку s_.

Запуск: py -3 map/tools/build_icons.py ["папка DayZ"]
Форма берётся из игры, сохраняем её белой. Цвета (MapDefaults в dz.pbo и CfgLocationTypes
в gear_navigation.pbo) и соответствие слоям записаны в map/app/icons.js.
"""
import sys
from pathlib import Path

from PIL import Image

from dzfiles import Pbo, read_paa

GAME = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files (x86)\Steam\steamapps\common\DayZ")
OUT = Path(__file__).resolve().parent.parent / "img" / "icons"
SIZE = 64
NAMES = ["bunker", "busstop", "factory", "fir", "firedep", "govoffice", "hospital",
         "police", "quay", "ruin", "station", "store"]
SERVER = ["apple", "backpack", "base", "bear", "bike", "boat", "campfire", "car", "chest", "deer", "drop", "fence", "flag",
          "heli", "lock", "paw", "radiation", "star", "tent", "truck", "zombie"]


def save(alpha, name):
    alpha = alpha.crop(alpha.point(lambda a: 255 if a > 24 else 0).getbbox())
    k = SIZE / max(alpha.size)
    alpha = alpha.resize((round(alpha.width * k), round(alpha.height * k)), Image.Resampling.LANCZOS)
    mask = Image.new("L", (SIZE, SIZE), 0)
    mask.paste(alpha, ((SIZE - alpha.width) // 2, (SIZE - alpha.height) // 2))
    Image.merge("LA", (Image.new("L", mask.size, 255), mask)).save(OUT / f"{name}.png", optimize=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    nav = Pbo(GAME / "addons" / "gear_navigation.pbo")
    for name in NAMES:
        save(read_paa(nav.read(f"data\\map_{name}_ca.paa")).getchannel("A"), name)
    vpp = Pbo(GAME / "@INT_VppMap_CL" / "addons" / "INT_VppMap_CL.pbo")
    for name in SERVER:
        save(read_paa(vpp.read(f"gui\\textures\\int\\icons\\int_vpp_ic_{name}_ca.paa")).getchannel("A"), "s_" + name)
    print(f"Готово: {len(NAMES) + len(SERVER)} значков в {OUT}")


if __name__ == "__main__":
    main()
