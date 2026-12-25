"""Хранилище программы: настройки и цены.

У exe всё лежит в реестре Windows (HKCU\\Software\\DayZavrPrices), поэтому никаких файлов
рядом с программой нет. При запуске из исходников — обычные файлы JSON в папке программы."""
import os
import sys
import zlib
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
CHECK = "--check" in sys.argv  # самопроверка не трогает настоящие настройки
KEY = r"Software\DayZavrPrices" + ("-check" if CHECK else "")
DATA = Path(__file__).parent


def read(name):
    """Текст или None, если такого ещё нет."""
    if not FROZEN:
        f = DATA / f"{name}.json"
        return f.read_text(encoding="utf-8") if f.exists() else None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return zlib.decompress(winreg.QueryValueEx(k, name)[0]).decode("utf-8")
    except (OSError, zlib.error, UnicodeError, TypeError):
        return None


def write(name, text):
    """Сохранить. OSError — не получилось."""
    if not FROZEN:
        tmp = DATA / f"{name}.new.json"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, DATA / f"{name}.json")
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_BINARY, zlib.compress(text.encode("utf-8"), 9))


def wipe():
    """Стереть всё сохранённое. OSError — не получилось."""
    if not FROZEN:  # в исходниках prices.json — сама таблица, её не трогаем
        for name in ("settings", "prices.shared", "words"):
            (DATA / f"{name}.json").unlink(missing_ok=True)
        return
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass


def adopt_old_files():
    """Прошлые версии держали файлы рядом с exe и в %APPDATA%: забрать их и убрать."""
    if not FROZEN:
        return
    near = Path(sys.executable).parent
    places = [near]
    if os.environ.get("APPDATA"):
        places.append(Path(os.environ["APPDATA"]) / "DayZavrPrices")
    for d in places:
        for name in ("settings", "prices.shared", "prices", "prices.old"):
            f = d / f"{name}.json"
            try:
                if not f.exists():
                    continue
                if read(name) is None:
                    write(name, f.read_text(encoding="utf-8-sig"))
                # prices.json рядом с exe мог положить сам человек — его не удаляем
                if not (d == near and name.startswith("prices") and name != "prices.shared"):
                    f.unlink()
            except (OSError, UnicodeError):
                pass
    if len(places) == 2:
        try:
            (places[1] / "log.txt").unlink(missing_ok=True)
            places[1].rmdir()  # удалится, только если папка пустая
        except OSError:
            pass
