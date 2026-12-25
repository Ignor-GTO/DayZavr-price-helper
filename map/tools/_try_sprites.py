import os
import sys
import time
from pathlib import Path

from PIL import Image

from build_map import GAME
from objects import model_index
from sprites import Textures, export_meshes, render

out = Path(os.environ["TEMP"]) / "dzmap" / "sprites"
t = time.time()
idx = model_index(GAME)
tex = Textures(GAME)
print("index", len(idx), len(tex.idx), round(time.time() - t, 1))
pick = []
for s in sys.argv[1:]:
    pick += [n for n in idx if s in n][:10]
meshes = export_meshes(pick, idx, out / "work")
sheet = Image.new("RGBA", (1600, 1200), (242, 238, 226, 255))
x = y = rowh = 0
for name in pick:
    m = meshes.get(name)
    r = render(m, tex) if m else None
    print(name, "нет" if r is None else r[0].size)
    if r is None:
        continue
    im = r[0]
    if x + im.width > sheet.width:
        x, y, rowh = 0, y + rowh + 8, 0
    sheet.alpha_composite(im, (x, y))
    x += im.width + 8
    rowh = max(rowh, im.height)
sheet = sheet.crop((0, 0, 800, min(1200, y + rowh + 8)))
sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(out / "sheet.png")
print(out / "sheet.png")
