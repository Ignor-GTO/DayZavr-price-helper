"""Файлы карты внутри DayZavrPrices.exe.

Порядок в файле: загрузчик | файлы карты | индекс | подпись | архив PyInstaller.

Архив PyInstaller обязан стоять последним. Загрузчик ищет его метку с конца файла, и пока
карта была приклеена в хвост, каждый процесс программы вычитывал при запуске все 790 МБ.
Индекс свой, а не ZIP: список из 71 тысячи имён открывался 0,4 с и занимал 34 МБ памяти.
"""
from __future__ import annotations

import hashlib
import os
import struct
import threading
import zlib
from bisect import bisect_left
from pathlib import Path

MAGIC = b"DZMAP01\0"
FOOT = struct.Struct("<8sQQQ")     # подпись, где индекс, сколько записей, запас
ENTRY = struct.Struct("<QQII")     # номер имени, где файл, сколько в exe, сколько на самом деле
COOKIE = struct.Struct("!8sI")     # начало метки PyInstaller: подпись и длина его архива
COOKIE_MAGIC = b"MEI\014\013\012\013\016"
COOKIE_SIZE = 88


def _key(name: str) -> int:
    return int.from_bytes(hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest(), "little")


def _archive_start(f) -> int | None:
    """Где начинается архив PyInstaller. None — метка не в самом конце файла."""
    size = f.seek(0, os.SEEK_END)
    if size < COOKIE_SIZE:
        return None
    f.seek(size - COOKIE_SIZE)
    magic, length = COOKIE.unpack(f.read(COOKIE.size))
    return size - length if magic == COOKIE_MAGIC and length <= size else None


def build(base_exe: Path, files, out_exe: Path) -> int:
    """Собрать exe с картой. files — тройки (имя, путь, сжимать ли). Возвращает число файлов."""
    entries = {}
    with open(base_exe, "rb") as src, open(out_exe, "wb") as out:
        start = _archive_start(src)
        if start is None:
            raise RuntimeError("не найден архив PyInstaller в конце базового exe")
        src.seek(0)
        out.write(src.read(start))
        for name, path, squeeze in files:
            raw = data = Path(path).read_bytes()
            if squeeze:
                small = zlib.compress(raw, 6)
                data = small if len(small) < len(raw) else raw
            key = _key(name)
            if key in entries:
                raise RuntimeError(f"совпали номера имён: {name}")
            entries[key] = (out.tell(), len(data), len(raw))
            out.write(data)
        index = out.tell()
        for key in sorted(entries):
            out.write(ENTRY.pack(key, *entries[key]))
        out.write(FOOT.pack(MAGIC, index, len(entries), 0))
        out.write(src.read())
    return len(entries)


class Pack:
    """Чтение файлов карты из exe."""

    def __init__(self, exe: Path):
        self._lock = threading.Lock()
        self._f = open(exe, "rb", buffering=0)
        try:
            start = _archive_start(self._f)
            if start is None:
                raise ValueError("в exe нет архива PyInstaller")
            self._f.seek(start - FOOT.size)
            magic, index, self._n, _ = FOOT.unpack(self._f.read(FOOT.size))
            if magic != MAGIC:
                raise ValueError("в exe нет файлов карты")
            self._f.seek(index)
            self._index = self._take(self._n * ENTRY.size)
        except Exception:
            self._f.close()
            raise

    def __len__(self):
        return self._n

    def _take(self, size: int) -> bytes:
        parts = []
        while size > 0:
            chunk = self._f.read(size)
            if not chunk:
                raise EOFError("файл программы оборван")
            parts.append(chunk)
            size -= len(chunk)
        return b"".join(parts)

    def read(self, name: str) -> bytes | None:
        key = _key(name)
        i = bisect_left(range(self._n), key, key=lambda n: ENTRY.unpack_from(self._index, n * ENTRY.size)[0])
        if i >= self._n:
            return None
        found, at, stored, size = ENTRY.unpack_from(self._index, i * ENTRY.size)
        if found != key:
            return None
        with self._lock:
            self._f.seek(at)
            data = self._take(stored)
        return zlib.decompress(data) if stored != size else data

    def close(self) -> None:
        self._f.close()
