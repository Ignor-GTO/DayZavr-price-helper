import os
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops

import build_map as B
from objects import World

key = sys.argv[1] if len(sys.argv) > 1 else "chernarus"
x0, x1, y0, y1 = map(int, sys.argv[2:6])
spec = B.MAPS[key]
t = time.time()
w = World(B.pbo(spec["config"][0]).read(B.wrp_name(spec)), spec["size"], B.Geo(spec).mosaic, B.GAME, spec.get("summer", False),
          None if "--boxes" in sys.argv else B.SPRITES)
w.set_level(128, 2)
print("объектов", len(w.mi), f"{time.time() - t:.0f} с")
for layer in ("sat", "paper"):
    g = B.Geo(spec)
    src = B.Source(spec[layer], layer, g)
    sat = B.Source(spec["sat"], "sat", g) if layer == "paper" else None
    out = Image.new("RGB", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))
    t = time.time()
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            tile = src.crop(tx * 128, ty * 128, 128)
            if sat:
                base = B.faded(sat.crop(tx * 128, ty * 128, 128))
                tile = Image.composite(tile, base, ImageChops.difference(tile, Image.new("RGB", tile.size, B.PAPER))
                                       .convert("L").point(lambda v: 255 if v > 10 else 0))
            tile = tile.resize((256, 256), Image.BICUBIC)
            out.paste(w.draw(tile, tx, ty, layer), ((tx - x0) * 256, (ty - y0) * 256))
    n = (x1 - x0 + 1) * (y1 - y0 + 1)
    print(layer, f"{(time.time() - t) / n:.2f} с/тайл")
    p = Path(os.environ["TEMP"]) / "dzmap" / f"try_{key}_{layer}.png"
    out.save(p)
    print(p)
