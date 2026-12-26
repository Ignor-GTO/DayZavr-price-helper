"""Значки бумажной карты DayZ: DZ/gear/navigation/data/map_*_ca.paa -> map/img/icons/*.png.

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
NAMES = ["border_cross", "bunker", "busstop", "camp", "factory", "fir", "firedep", "govoffice", "hospital",
         "police", "quay", "ruin", "station", "store", "viewpoint", "viewtower", "vineyard", "waterpump"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    nav = Pbo(GAME / "addons" / "gear_navigation.pbo")
    for name in NAMES:
        alpha = read_paa(nav.read(f"data\\map_{name}_ca.paa")).getchannel("A")
        alpha = alpha.crop(alpha.point(lambda a: 255 if a > 24 else 0).getbbox())
        k = SIZE / max(alpha.size)
        alpha = alpha.resize((round(alpha.width * k), round(alpha.height * k)), Image.Resampling.LANCZOS)
        mask = Image.new("L", (SIZE, SIZE), 0)
        mask.paste(alpha, ((SIZE - alpha.width) // 2, (SIZE - alpha.height) // 2))
        Image.merge("LA", (Image.new("L", mask.size, 255), mask)).save(OUT / f"{name}.png", optimize=True)
    print(f"Готово: {len(NAMES)} значков в {OUT}")


if __name__ == "__main__":
    main()
