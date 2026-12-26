"""Автообновление собранного DayZavrPrices.exe с релизов GitHub.

Проверка идёт в фоне. Новый файл скачивается рядом с программой и
подменяет её при следующем запуске, чтобы не обрывать игру.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from version import APP_VERSION, GITHUB_REPO

ASSET = "DayZavrPrices.exe"
API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def _exe() -> Path:
    return Path(sys.executable).resolve()


def child_env() -> dict:
    """Новый запуск того же onefile EXE не должен цепляться к уже завершённому родителю."""
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _pending() -> Path:
    return _exe().with_name(_exe().name + ".new")


def _sha_file() -> Path:
    return _exe().with_name(_exe().name + ".new.sha256")


def parse_version(text: str) -> tuple[int, ...]:
    text = (text or "").strip().lstrip("vV")
    parts = []
    for bit in text.split("."):
        num = ""
        for ch in bit:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num or 0))
    return tuple(parts or (0,))


def newer(remote: str, local: str = APP_VERSION) -> bool:
    return parse_version(remote) > parse_version(local)


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": f"DayZavrPrices/{APP_VERSION}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def latest_release():
    """(версия, ссылка на exe, ссылка на sha256 или None) либо None."""
    try:
        data = json.loads(_get(API).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    tag = str(data.get("tag_name") or "")
    exe_url = sha_url = None
    for asset in data.get("assets") or []:
        name = asset.get("name")
        url = asset.get("browser_download_url")
        if name == ASSET:
            exe_url = url
        elif name == ASSET + ".sha256":
            sha_url = url
    if not tag or not exe_url:
        return None
    return tag, exe_url, sha_url


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_update(exe_url: str, sha_url: str | None, progress=None) -> bool:
    dest = _pending()
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        req = urllib.request.Request(exe_url, headers={"User-Agent": f"DayZavrPrices/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            if progress:
                progress(0, total)
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if part.stat().st_size < 1_000_000:
            part.unlink(missing_ok=True)
            return False
        digest = _sha256(part)
        if sha_url:
            expect = _get(sha_url).decode("utf-8").split()[0].strip().lower()
            if expect and digest != expect:
                part.unlink(missing_ok=True)
                return False
        os.replace(part, dest)
        _sha_file().write_text(digest, encoding="utf-8")
        return True
    except (urllib.error.URLError, TimeoutError, OSError):
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def pending_ready() -> bool:
    dest = _pending()
    if not dest.is_file() or dest.stat().st_size < 1_000_000:
        return False
    sha = _sha_file()
    if sha.is_file():
        try:
            return _sha256(dest) == sha.read_text(encoding="utf-8").strip().lower()
        except OSError:
            return False
    return True


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def _install_window():
    """Окно на время подмены exe. Если графики нет, установка идёт молча."""
    try:
        import tkinter as tk
    except Exception:
        return None, None, None
    root = tk.Tk()
    root.title("DayZavr — обновление")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    root.configure(bg="#1c2124")
    label = tk.Label(root, text="Устанавливается обновление…", bg="#1c2124", fg="#f3efe8",
                     font=("Segoe UI", 11), padx=18, pady=14)
    label.pack()
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = root.winfo_screenwidth() - w - 24
    y = root.winfo_screenheight() - h - 72
    root.geometry(f"+{x}+{y}")
    root.update()
    return root, label, tk


def finish_update(pid: int) -> None:
    """Дождаться выхода старой программы, подменить exe и запустить новую."""
    root, label, tk = _install_window()

    def say(text):
        if label is None:
            return
        label.config(text=text)
        root.update()

    exe = _exe()
    new = _pending()
    deadline = time.time() + 60
    while _pid_alive(pid) and time.time() < deadline:
        say("Устанавливается обновление…")
        time.sleep(0.25)
    if not new.is_file():
        if root is not None:
            root.destroy()
        return
    bak = exe.with_name(exe.name + ".old")
    replaced = False
    for _ in range(40):
        say("Устанавливается обновление…")
        try:
            if bak.exists():
                bak.unlink()
            os.replace(exe, bak)
            os.replace(new, exe)
            replaced = True
            break
        except OSError:
            time.sleep(0.25)
    if not replaced:
        say("Не удалось установить обновление")
        if root is not None:
            root.after(4000, root.destroy)
            root.mainloop()
        return
    try:
        _sha_file().unlink(missing_ok=True)
    except OSError:
        pass
    say("Обновление установлено, запускаю программу…")
    subprocess.Popen([str(exe)], close_fds=True, env=child_env())
    try:
        bak.unlink(missing_ok=True)
    except OSError:
        pass
    if root is not None:
        root.after(800, root.destroy)
        root.mainloop()


def launch_pending() -> bool:
    """Если обновление уже скачано, запустить подмену и выйти из текущей копии."""
    if not getattr(sys, "frozen", False) or not pending_ready():
        return False
    subprocess.Popen(
        [str(_exe()), "--finish-update", str(os.getpid())],
        close_fds=True,
        env=child_env(),
    )
    return True


def check_and_download(report=None) -> str | None:
    """Скачать более новую сборку. Возвращает версию, если файл готов к установке."""
    def say(text, pct=None):
        if report:
            report(text, pct)

    if not getattr(sys, "frozen", False):
        return None
    if pending_ready():
        say("Обновление скачано. Оно установится при следующем запуске.", 100)
        return "скачано"
    info = latest_release()
    if not info:
        return None
    tag, exe_url, sha_url = info
    if not newer(tag):
        return None
    ver = tag.lstrip("vV")
    last_pct = [-1]

    def progress(done, total):
        if total > 0:
            pct = max(0, min(100, int(done * 100 / total)))
            if pct == last_pct[0]:
                return
            last_pct[0] = pct
            say(f"Скачивается обновление {ver}: {pct}%", pct)
        else:
            say(f"Скачивается обновление {ver}: {done // (1024 * 1024)} МБ", None)

    say(f"Скачивается обновление {ver}: 0%", 0)
    if download_update(exe_url, sha_url, progress) and pending_ready():
        say(f"Обновление {ver} скачано. Оно установится при следующем запуске.", 100)
        return ver
    say("Обновление не скачалось. Попробую при следующем запуске.")
    return None
