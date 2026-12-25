"""Сопоставление распознанного текста с таблицей цен."""
import json
import unicodedata
import re
from collections import defaultdict

from rapidfuzz import fuzz, process

_BRACKETS = re.compile(r"\([^)]*\)")
_JUNK = re.compile(r"[^a-zа-я0-9 ]+")


def norm(s: str) -> str:
    s = s.lower().replace("ё", "е").replace("й", "й")
    # «Pájka» → «pajka»: убрать диакритику у латиницы, кириллицу не трогать
    s = "".join(c if "а" <= c <= "я" or c == "й" else
                "".join(x for x in unicodedata.normalize("NFKD", c)
                        if not unicodedata.combining(x)) for c in s)
    s = s.replace("×", " ").replace("x", "x")
    s = _JUNK.sub(" ", s)
    return " ".join(s.split())


_COUNT = re.compile(r"\s+[×xх]\s*\d+\s*$")  # « ×20», но не «7-35x56»
_ACTIONS = re.compile(
    r"^(взять|поднять|подобрать|осмотреть|открыть|надеть|снять|положить|"
    r"take|pick up|inspect|open)\s+"
)


def key_of(name: str) -> str:
    """Название без пояснений в скобках и без «×20» — так оно выглядит в игре."""
    return norm(_COUNT.sub(" ", _BRACKETS.sub(" ", name)))


# Одинаковые на вид буквы и цифры сводятся к одному знаку: OCR не различает
# латинскую «KA-M» и русскую «КА-М», «О» и «0», «I» и «l»
_FOLD = str.maketrans({
    "а": "a", "в": "b", "ь": "b", "е": "e", "к": "k", "м": "m", "н": "h", "р": "p",
    "с": "c", "т": "t", "у": "y", "х": "x", "о": "0", "o": "0", "з": "3", "б": "6",
    "i": "1", "l": "1", "s": "5"})


def fold(s):
    return s.translate(_FOLD)


class PriceBook:
    def __init__(self, path):
        """path — файл цен или уже готовый список строк."""
        if isinstance(path, list):
            self.rows = path
        else:
            with open(path, encoding="utf-8") as f:
                self.rows = json.load(f)
        self.by_key = defaultdict(list)
        for r in self.rows:
            self.by_key[key_of(r["name"])].append(r)
        self.keys = list(self.by_key)
        self.folded = {k: fold(k) for k in self.keys}

    def candidates(self, lines):
        """Строки OCR и пары соседних строк (длинные названия переносятся).
        lines — список строк или пар (строка, расстояние_до_курсора)."""
        items = [(l[0], l[1]) if isinstance(l, tuple) else (l, 0) for l in lines]
        clean = []
        for t, d in items:
            t = _COUNT.sub(" ", t)
            clean.append((_ACTIONS.sub("", norm(t)), d))
            if "(" in t:  # «Ёлочный шар (красный)» — и без скобок
                clean.append((_ACTIONS.sub("", norm(_BRACKETS.sub(" ", t))), d))
        clean = [(t, d) for t, d in clean if len(t) >= 2]
        out = []
        for i, (t, d) in enumerate(clean):
            out.append((t, d))
            if i + 1 < len(clean):
                out.append((t + " " + clean[i + 1][0], d))
        return out

    @staticmethod
    def words_agree(text, key):
        """Каждое слово названия должно найтись в тексте (с поправкой на ошибки OCR).
        Иначе «Строительная каска» совпадёт со «Строительная лампа» по первому слову."""
        tw = fold(text).split()
        for kw in key.split():
            if len(kw) < 3 and not kw.isdigit():
                continue
            fk = fold(kw)
            if any(c.isdigit() for c in kw):
                # цифры обязаны совпасть все: M82A1 — не M82A2
                nums = re.sub(r"\D", "", fk)
                need = 100 if kw.isdigit() else 60
                if not any(re.sub(r"\D", "", w) == nums and fuzz.ratio(fk, w) >= need
                           for w in tw):
                    return False
                continue
            need = 100 if len(kw) <= 3 else 72
            if not any(fuzz.ratio(fk, w) >= need for w in tw):
                return False
        return True

    def match(self, lines, min_score=82):
        """[(ключ, оценка, строки_таблицы)]: сначала ближайшее к курсору."""
        best = {}  # ключ -> (расстояние, оценка)
        for text, dist in self.candidates(lines):
            if len(text) > 90:
                continue
            for _, score, key in process.extract(
                fold(text), self.folded, scorer=fuzz.ratio, limit=3
            ):
                # короткие названия ("лом", "ключ") легко путаются — для них строже
                need = min_score if len(key) >= 6 else 95
                if score < need or not self.words_agree(text, key):
                    continue
                old = best.get(key)
                if old is None or (dist, -score) < (old[0], -old[1]):
                    best[key] = (dist, score)
        ranked = sorted(best.items(), key=lambda kv: (kv[1][0], -kv[1][1]))
        return [(k, s, self.by_key[k]) for k, (_, s) in ranked[:3]]

    def match_prefix(self, text):
        """Длинное название видно не целиком: подходит, только если такое начало
        есть ровно у одного предмета."""
        t = fold(norm(text))[:-2].strip()  # последние буквы обычно обрезаны
        if len(t) < 16:
            return []
        got = [k for k, f in self.folded.items()
               if len(f) > len(t) and fuzz.ratio(t, f[:len(t)]) >= 85]
        if len(got) != 1 or fuzz.ratio(t, self.folded[got[0]][:len(t)]) < 94:
            return []
        return [(got[0], 90, self.by_key[got[0]])]
