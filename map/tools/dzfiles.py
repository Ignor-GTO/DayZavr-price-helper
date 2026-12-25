"""Чтение файлов игры: архивы PBO, текстуры PAA, бинарный конфиг config.bin."""
import struct
from pathlib import Path

from PIL import Image


class Pbo:
    """Архив игры: оглавление в начале, дальше файлы подряд."""

    def __init__(self, path):
        self.path = Path(path)
        self.files = {}
        self.props = {}
        with open(self.path, "rb") as f:
            first = True
            items = []
            while True:
                name = self._cstr(f)
                method, _orig, _res, _ts, size = struct.unpack("<5I", f.read(20))
                if first and method == 0x56657273:  # «Vers»: заголовок со свойствами
                    while True:
                        k = self._cstr(f)
                        if not k:
                            break
                        self.props[k] = self._cstr(f)
                    first = False
                    continue
                first = False
                if not name:
                    break
                items.append((name, method, size))
            off = f.tell()
        for name, method, size in items:
            self.files[name.lower().replace("/", "\\")] = (off, size, method)
            off += size

    @staticmethod
    def _cstr(f):
        b = bytearray()
        while True:
            c = f.read(1)
            if not c or c == b"\0":
                return b.decode("utf-8", "replace")
            b += c

    def names(self, prefix=""):
        prefix = prefix.lower()
        return [n for n in self.files if n.startswith(prefix)]

    def read(self, name):
        off, size, method = self.files[name.lower().replace("/", "\\")]
        if method not in (0,):
            raise ValueError(f"{name}: сжатие PBO {method:#x} не поддерживается")
        with open(self.path, "rb") as f:
            f.seek(off)
            return f.read(size)


def lzo1x_decompress(src, out_len):
    """LZO1X: им сжаты мип-уровни в PAA."""
    dst = bytearray()
    ip = 0
    n = len(src)

    def length(t, mask):
        nonlocal ip
        if t == 0:
            t = mask
            while src[ip] == 0:
                t += 255
                ip += 1
            t += src[ip]
            ip += 1
        return t

    def copy_match(dist, cnt):
        start = len(dst) - dist
        if start < 0:
            raise ValueError("LZO: плохая ссылка")
        if dist >= cnt:
            dst.extend(dst[start:start + cnt])
        else:
            for i in range(cnt):
                dst.append(dst[start + i])

    t = src[ip]
    state = 0
    if t > 17:
        ip += 1
        t -= 17
        dst += src[ip:ip + t]
        ip += t
        state = 4 if t >= 4 else t
    while ip < n:
        t = src[ip]
        ip += 1
        if t < 16:
            if state == 0:
                t = length(t, 15) + 3
                dst += src[ip:ip + t]
                ip += t
                state = 4
                continue
            if state == 4:
                dist = 1 + 0x0800 + (t >> 2) + (src[ip] << 2)
                ip += 1
                copy_match(dist, 3)
            else:
                dist = 1 + (t >> 2) + (src[ip] << 2)
                ip += 1
                copy_match(dist, 2)
        elif t >= 64:
            dist = 1 + ((t >> 2) & 7) + (src[ip] << 3)
            ip += 1
            copy_match(dist, (t >> 5) - 1 + 2)
        elif t >= 32:
            cnt = length(t & 31, 31) + 2
            dist = 1 + ((src[ip] >> 2) + (src[ip + 1] << 6))
            ip += 2
            copy_match(dist, cnt)
        else:
            cnt = length(t & 7, 7) + 2
            dist = (t & 8) << 11
            dist += (src[ip] >> 2) + (src[ip + 1] << 6)
            ip += 2
            if dist == 0:
                break  # конец потока
            copy_match(dist + 0x4000, cnt)
        state = src[ip - 2] & 3
        if state:
            dst += src[ip:ip + state]
            ip += state
        if len(dst) >= out_len:
            break
    return bytes(dst[:out_len])


def lzss_decompress(src, out_len):
    """Старое сжатие PAA для несжатых DXT-форматов (ARGB и т.п.)."""
    dst = bytearray()
    ip = 0
    while len(dst) < out_len and ip < len(src):
        flags = src[ip]
        ip += 1
        for bit in range(8):
            if len(dst) >= out_len or ip >= len(src):
                break
            if flags & (1 << bit):
                dst.append(src[ip])
                ip += 1
            else:
                rpos = src[ip] | ((src[ip + 1] & 0xF0) << 4)
                cnt = (src[ip + 1] & 0x0F) + 3
                ip += 2
                rpos = len(dst) - rpos
                for i in range(cnt):
                    p = rpos + i
                    dst.append(dst[p] if 0 <= p < len(dst) else 0x20)
    return bytes(dst[:out_len])


PAA_TYPES = {0xFF01: ("bcn", 1), 0xFF02: ("bcn", 2), 0xFF03: ("bcn", 2),
             0xFF04: ("bcn", 3), 0xFF05: ("bcn", 3)}


def read_paa(data, level=0):
    """PAA → картинка Pillow. level — номер мип-уровня (0 — самый крупный)."""
    kind = struct.unpack_from("<H", data, 0)[0]
    ip = 2
    while data[ip:ip + 4] == b"GGAT":
        size = struct.unpack_from("<I", data, ip + 8)[0]
        ip += 12 + size
    pal = struct.unpack_from("<H", data, ip)[0]
    ip += 2 + pal * 3
    lvl = 0
    while ip + 4 <= len(data):
        w, h = struct.unpack_from("<HH", data, ip)
        if w == 0 or h == 0:
            break
        size = int.from_bytes(data[ip + 4:ip + 7], "little")
        body = data[ip + 7:ip + 7 + size]
        ip += 7 + size
        if lvl < level:
            lvl += 1
            continue
        lzo = bool(w & 0x8000)
        w &= 0x7FFF
        if kind in PAA_TYPES:
            dec, fmt = PAA_TYPES[kind]
            raw_len = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * (8 if fmt == 1 else 16)
            raw = lzo1x_decompress(body, raw_len) if lzo else body
            return Image.frombytes("RGBA", (w, h), raw, "bcn", fmt)
        if kind == 0x4444:  # ARGB4444
            raw = body if len(body) == w * h * 2 else lzss_decompress(body, w * h * 2)
            px = bytearray()
            for i in range(0, len(raw), 2):
                v = raw[i] | (raw[i + 1] << 8)
                px += bytes((((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17, (v >> 12) * 17))
            return Image.frombytes("RGBA", (w, h), bytes(px))
        if kind == 0x8888:
            raw = body if len(body) == w * h * 4 else lzss_decompress(body, w * h * 4)
            b, g, r, a = Image.frombytes("RGBA", (w, h), raw).split()
            return Image.merge("RGBA", (r, g, b, a))
        raise ValueError(f"формат PAA {kind:#x} не поддерживается")
    raise ValueError("в PAA нет нужного мип-уровня")


# ---------- config.bin (rapified) ----------

def _cstr(data, ip):
    end = data.index(b"\0", ip)
    return data[ip:end].decode("utf-8", "replace"), end + 1


def _cint(data, ip):
    v, shift = 0, 0
    while True:
        b = data[ip]
        ip += 1
        v |= (b & 0x7F) << shift
        if b < 0x80:
            return v, ip
        shift += 7


def _array(data, ip):
    n, ip = _cint(data, ip)
    out = []
    for _ in range(n):
        t = data[ip]
        ip += 1
        if t == 0:
            v, ip = _cstr(data, ip)
        elif t == 1:
            v = struct.unpack_from("<f", data, ip)[0]
            ip += 4
        elif t == 2:
            v = struct.unpack_from("<i", data, ip)[0]
            ip += 4
        elif t == 3:
            v, ip = _array(data, ip)
        elif t == 4:
            v, ip = _cstr(data, ip)
        else:
            raise ValueError(f"config.bin: тип элемента {t}")
        out.append(v)
    return out, ip


def read_config(data):
    """Rapified config.bin → вложенные словари."""
    if data[:4] != b"\0raP":
        raise ValueError("это не config.bin")
    root_off = 16

    def cls(ip):
        _parent, ip = _cstr(data, ip)
        n, ip = _cint(data, ip)
        out = {}
        for _ in range(n):
            t = data[ip]
            ip += 1
            if t == 1:
                sub = data[ip]
                ip += 1
                name, ip = _cstr(data, ip)
                if sub in (0, 4):
                    v, ip = _cstr(data, ip)
                elif sub == 1:
                    v = struct.unpack_from("<f", data, ip)[0]
                    ip += 4
                elif sub == 2:
                    v = struct.unpack_from("<i", data, ip)[0]
                    ip += 4
                else:
                    raise ValueError(f"config.bin: значение {sub}")
                out[name] = v
            elif t in (2, 5):
                if t == 5:
                    ip += 4  # флаги «+=»
                name, ip = _cstr(data, ip)
                v, ip = _array(data, ip)
                out[name] = v
            elif t == 0:
                name, ip = _cstr(data, ip)
                off = struct.unpack_from("<I", data, ip)[0]
                ip += 4
                out[name] = cls(off)
            elif t == 3:
                name, ip = _cstr(data, ip)
                out[name] = None  # внешний класс
            elif t == 4:
                name, ip = _cstr(data, ip)
                out.pop(name, None)
            else:
                raise ValueError(f"config.bin: запись {t}")
        return out
    return cls(root_off)
