"""Общая таблица цен: Google Таблица, из которой программа сама берёт обновления."""
import csv
import io
import re
import urllib.error
import urllib.request

SHEET_ID = "1UoZ3C9Y9QrDhgs7DaojoIl9Vv3t6BPTcHLjdRCt4doM"
SHEET_TAB = "797701535"
CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={SHEET_TAB}"
WORDS_TAB = "20261223"  # вкладка «Исключения»
WORDS_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={WORDS_TAB}"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid={SHEET_TAB}"
SCRIPT_URL = "https://script.google.com/macros/s/AKfycbwajvOF4DD0xLyCGlLMEnQVvjFVxOGPWPcY7LuW316L7VkFJMLo6hO2iz7127U3Km2R8w/exec"

# колонки ищутся по началу заголовка, поэтому их можно переставлять
COLUMNS = {"name": "назв", "sell": "прод", "trader": "торг", "size": "разм",
           "cap": "вмест", "buy": "покуп", "note": "прим"}
NOT_TAKEN = ("не берёт", "не берет", "не берут", "нет", "-", "—")


def number(text):
    """«1 200 ₽» → 1200. Не число — ValueError."""
    t = re.sub(r"[\s\u00a0\u202f₽]|руб\.?", "", text.lower()).replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        raise ValueError(text)
    return round(float(t))


def parse(text):
    """CSV таблицы → (строки цен, [замечания]). Плохие строки пропускаются."""
    table = list(csv.reader(io.StringIO(text)))
    if not table:
        raise ValueError("таблица пустая")
    head = [h.strip().lower() for h in table[0]]
    col = {k: next((i for i, h in enumerate(head) if h.startswith(v)), None)
           for k, v in COLUMNS.items()}
    if col["name"] is None or col["sell"] is None:
        raise ValueError("нет колонок «Название» и «Продажа» в первой строке")
    rows, bad = [], []
    for n, line in enumerate(table[1:], 2):
        def cell(k):
            i = col[k]
            return line[i].strip() if i is not None and i < len(line) else ""
        name, sell = cell("name"), cell("sell")
        if not any(x.strip() for x in line):
            continue
        if not re.search(r"\w", name):
            bad.append(f"строка {n}: нет названия")
            continue
        try:
            # None — не берёт, 0 — цену ещё не вписали
            price = None if sell.lower() in NOT_TAKEN else number(sell or "0")
        except ValueError:
            bad.append(f"строка {n} «{name[:20]}»: цена не число")
            continue
        extra = {}
        for k in ("cap", "buy"):
            try:
                extra[k] = number(cell(k)) if cell(k) else None
            except ValueError:
                extra[k] = None
        rows.append({"name": name, "size": cell("size"), "buy": extra["buy"], "sell": price,
                     "cap": extra["cap"], "note": cell("note") or None,
                     "trader": cell("trader") or "Торговец"})
    return rows, bad


def parse_words(text):
    """CSV вкладки «Исключения» → список слов: первая колонка без заголовка."""
    lines = list(csv.reader(io.StringIO(text)))[1:]
    words = [x[0].strip().lower() for x in lines if x and re.search(r"\w{2}", x[0])]
    return list(dict.fromkeys(words))


def download(url=CSV_URL):
    """Скачать таблицу. PermissionError — к ней не открыт доступ по ссылке."""
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            if "csv" not in r.headers.get("Content-Type", ""):
                raise PermissionError("нет доступа")
            return r.read().decode("utf-8-sig")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise PermissionError("нет доступа") from e
        raise


def download_script(kind):
    """Взять CSV вкладки через Apps Script. Пустой ответ — скрипт ещё старый."""
    import json
    req = urllib.request.Request(SCRIPT_URL + "?" + kind + "=1", headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = json.loads(r.read().decode("utf-8"))
    text = data.get("csv") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise ValueError("скрипт не отдал таблицу")
    return text


def download_prices():
    """Цены через Apps Script. Пока скрипт не обновлён — прежнее чтение таблицы."""
    try:
        return download_script("prices")
    except Exception:
        return download(CSV_URL)


def download_words():
    """Исключения через Apps Script. Пока скрипт не обновлён — прежнее чтение таблицы."""
    try:
        return download_script("words")
    except Exception:
        return download(WORDS_URL)
