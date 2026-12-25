"""Сборка единого автономного exe/DayZavrPrices.exe (Цены + 2D/3D карта + Live GPS).

1. PyInstaller собирает --onefile --noconsole EXE (~30 МБ) со всеми Python-зависимостями.
2. Все файлы карты (index.html, 3d.html, app/, img/, tiles/, data/) упаковываются в ZIP
   и дописываются в конец самого EXE.
3. При запуске EXE читает карту напрямую из приклеенного ZIP без распаковки на диск.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_EXE = ROOT / "exe" / "DayZavrPrices.exe"
BUILD_DIR = ROOT / "_build_exe"
MAP_DIR = ROOT / "map"

# Расширения, которые уже сжаты — кладём ZIP_STORED для максимальной скорости
STORED_EXT = {".webp", ".png", ".jpg", ".jpeg", ".glb", ".woff2", ".gz", ".zip"}
SKIP_DIRS = {"tools", "__pycache__"}


def make_icon(path: Path) -> Path:
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (29, 35, 32, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((2, 2, 61, 61), outline=(224, 88, 58, 255), width=4)
    ok = (143, 209, 139, 255)
    d.line((24, 14, 24, 52), fill=ok, width=6)
    d.arc((14, 14, 48, 36), 270, 90, fill=ok, width=6)
    d.line((24, 16, 34, 16), fill=ok, width=6)
    d.line((14, 34, 34, 34), fill=ok, width=6)
    d.line((14, 43, 36, 43), fill=ok, width=5)
    img.save(path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    return path


def build_pyinstaller() -> Path:
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ico_path = make_icon(BUILD_DIR / "dayzavr.ico")
    dist_dir = BUILD_DIR / "dist"
    work_dir = BUILD_DIR / "work"
    spec_dir = BUILD_DIR / "spec"

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--noconsole",
        "--uac-admin",
        "--icon", str(ico_path),
        "--name", "DayZavrPrices",
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--specpath", str(spec_dir),
        "--paths", str(ROOT),
        "--paths", str(MAP_DIR / "tools"),
        "--add-data", f"{ROOT / 'prices.json'};.",
        "--hidden-import", "map_bridge",
        "--hidden-import", "live_tracker",
        "--hidden-import", "matcher",
        "--hidden-import", "shared",
        "--hidden-import", "store",
        "--hidden-import", "updater",
        "--hidden-import", "version",
        "--hidden-import", "winocr",
        "--hidden-import", "mss",
        "--hidden-import", "numpy",
        "--hidden-import", "PIL",
        "--hidden-import", "pystray",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "keyboard",
        "--hidden-import", "rapidfuzz",
        "--collect-all", "winocr",
        "--collect-all", "webview",
        "--hidden-import", "clr",
        "--hidden-import", "clr_loader",
        str(ROOT / "dayz_price.py"),
    ]
    print("[1/3] Запуск PyInstaller...")
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    exe = dist_dir / "DayZavrPrices.exe"
    if not exe.is_file():
        raise FileNotFoundError(f"PyInstaller не создал {exe}")
    print(f"      Базовый EXE: {exe.stat().st_size / 1048576:.1f} МБ")
    return exe


def append_map_zip(base_exe: Path, out_exe: Path) -> None:
    out_exe.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = BUILD_DIR / "map.zip"

    print("[2/3] Упаковка карты (2D + 3D) в ZIP...")
    t0 = time.perf_counter()
    count = 0
    with zipfile.ZipFile(tmp_zip, "w", allowZip64=True) as zf:
        for dirpath, dirnames, filenames in os.walk(MAP_DIR):
            rel_dir = Path(dirpath).relative_to(MAP_DIR)
            # Пропускаем tools/ и __pycache__/
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            if rel_dir.parts and rel_dir.parts[0] in SKIP_DIRS:
                continue
            for fn in filenames:
                if fn.endswith((".bat", ".pyc", ".py")):
                    continue
                fp = Path(dirpath) / fn
                arc = "map/" + fp.relative_to(MAP_DIR).as_posix()
                comp = zipfile.ZIP_STORED if fp.suffix.lower() in STORED_EXT else zipfile.ZIP_DEFLATED
                zf.write(fp, arc, compress_type=comp)
                count += 1
    print(f"      Упаковано {count} файлов за {time.perf_counter() - t0:.1f} с ({tmp_zip.stat().st_size / 1048576:.1f} МБ)")

    print(f"[3/3] Склейка в {out_exe}...")
    with open(out_exe, "wb") as out:
        with open(base_exe, "rb") as f_exe:
            shutil.copyfileobj(f_exe, out, length=4 * 1024 * 1024)
        with open(tmp_zip, "rb") as f_zip:
            shutil.copyfileobj(f_zip, out, length=4 * 1024 * 1024)

    # Проверка, что Python откроет приклеенный ZIP внутри EXE
    with zipfile.ZipFile(out_exe, "r") as zf:
        assert "map/index.html" in zf.namelist(), "map/index.html не найден в EXE"
        assert "map/3d.html" in zf.namelist(), "map/3d.html не найден в EXE"
    print(f"Готово! {out_exe} ({out_exe.stat().st_size / 1048576:.1f} МБ)")


def main() -> None:
    base_exe = build_pyinstaller()
    append_map_zip(base_exe, OUT_EXE)
    shutil.rmtree(BUILD_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
