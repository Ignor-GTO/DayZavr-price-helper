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
import tempfile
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


def download_update(exe_url: str, sha_url: str | None, progress=None, ver: str = "") -> bool:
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
        _sha_file().write_text(f"{digest} {ver}", encoding="utf-8")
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
    try:
        digest, ver = (_sha_file().read_text(encoding="utf-8").split() + ["", ""])[:2]
    except OSError:
        digest = ver = ""
    # Программу могли обновить вручную, а старый скачанный файл остался рядом.
    # Без этой проверки он откатил бы её назад. Файл без версии скачала старая сборка.
    if not newer(ver):
        for path in (dest, _sha_file()):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        return False
    try:
        return _sha256(dest) == digest.lower()
    except OSError:
        return False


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


class UpdateDialog:
    """Окно хода обновления: без рамки Windows, по центру экрана, с полосой прогресса."""

    WIDTH = 420
    BAR_W = 372

    def __init__(self, master=None, allow_hide=False, on_restart=None):
        import tkinter as tk

        self.tk = tk
        self.owned = master is None
        self.on_restart = on_restart
        self.hidden = False
        self.win = tk.Tk() if self.owned else tk.Toplevel(master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#ff7a2f")
        self.win.resizable(False, False)

        body = tk.Frame(self.win, bg="#161a1d", padx=22, pady=18)
        body.pack(fill="both", expand=True, padx=1, pady=1)

        tk.Label(body, text="Обновление DayzHelper", bg="#161a1d", fg="#f3efe8",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x")
        self.label = tk.Label(body, text="", bg="#161a1d", fg="#d5dbe0",
                              font=("Segoe UI", 11), anchor="w", justify="left",
                              wraplength=self.BAR_W)
        self.label.pack(fill="x", pady=(10, 12))

        row = tk.Frame(body, bg="#161a1d")
        row.pack(fill="x")
        self.bar = tk.Canvas(row, width=self.BAR_W, height=14, bg="#2a3136",
                             highlightthickness=0, bd=0)
        self.bar.pack(side="left")
        self.fill = self.bar.create_rectangle(0, 0, 0, 14, fill="#3fae62", width=0)
        self.pct = tk.Label(body, text="", bg="#161a1d", fg="#f3efe8",
                            font=("Segoe UI", 11, "bold"), anchor="e")
        self.pct.pack(fill="x", pady=(8, 0))

        self.actions = tk.Frame(body, bg="#161a1d")
        self.actions.pack(fill="x", pady=(12, 0))
        self.restart_btn = None
        if on_restart:
            self.restart_btn = self._button(self.actions, "Перезапустить", self._restart, accent=True)
        if allow_hide:
            self._button(self.actions, "Скрыть", self.hide).pack(side="right")

        self.win.update_idletasks()
        self._center()
        self.win.deiconify()
        self.win.lift()
        self.pump()

    def _button(self, parent, text, command, accent=False):
        return self.tk.Button(
            parent, text=text, command=command, cursor="hand2",
            bg="#ff7a2f" if accent else "#1b1c20",
            fg="#1a100c" if accent else "#f3efe8",
            activebackground="#ff8d4d" if accent else "#3a2418",
            activeforeground="#1a100c" if accent else "#f3efe8",
            relief="flat", bd=0, padx=12, pady=4,
            font=("Segoe UI", 10, "bold" if accent else "normal"),
        )

    def hide(self):
        self.hidden = True
        try:
            self.win.withdraw()
        except Exception:
            pass

    def _restart(self):
        if self.restart_btn:
            self.restart_btn.config(state="disabled", text="Перезапуск…")
        if self.on_restart:
            self.on_restart()

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def _center(self):
        self.win.update_idletasks()
        w = max(self.win.winfo_reqwidth(), self.WIDTH)
        h = max(self.win.winfo_reqheight(), 1)
        x = max(0, (self.win.winfo_screenwidth() - w) // 2)
        y = max(0, (self.win.winfo_screenheight() - h) // 2)
        self.win.geometry(f"{w}x{h}+{x}+{y}")

    def set(self, text, pct=None):
        if not self.alive():
            return
        self.label.config(text=text or "")
        if isinstance(pct, (int, float)):
            value = max(0, min(100, int(pct)))
            self.pct.config(text=f"{value}%")
            self.bar.coords(self.fill, 0, 0, int(self.BAR_W * value / 100), 14)
        else:
            self.pct.config(text="")
            self.bar.coords(self.fill, 0, 0, 0, 14)
        ready = "скачано" in (text or "")
        if self.restart_btn:
            if ready:
                self.restart_btn.pack(side="left")
            else:
                self.restart_btn.pack_forget()
        # Скрытое окно не открываем снова на каждом проценте загрузки.
        # Когда файл скачан, показываем его ещё раз — там кнопка перезапуска.
        if ready:
            self.hidden = False
        if not self.hidden and not self.win.winfo_viewable():
            self.win.deiconify()
        self._center()
        self.pump()

    def pump(self):
        try:
            self.win.update_idletasks()
            self.win.update()
        except Exception:
            pass

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


def _install_window():
    """Окно на время подмены exe. Если графики нет, установка идёт молча."""
    try:
        dialog = UpdateDialog(allow_hide=False)
    except Exception:
        return None
    dialog.set("Устанавливается обновление…", None)
    return dialog


def _ps_quote(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _process_image(pid: int) -> str:
    if pid <= 0:
        return ""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    finally:
        kernel32.CloseHandle(handle)


def _installer_pids(extra=()) -> list[int]:
    """PID этой копии и родителя-распаковщика, если он тот же exe."""
    pids = []
    for pid in (*extra, os.getpid(), os.getppid()):
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        if pid > 0 and pid not in pids:
            pids.append(pid)
    exe = os.path.normcase(str(_exe()))
    kept = []
    for pid in pids:
        if pid in extra or pid == os.getpid():
            kept.append(pid)
            continue
        image = _process_image(pid)
        if image and os.path.normcase(str(Path(image).resolve())) == exe:
            kept.append(pid)
    return kept


def _write_install_script(pids: list[int]) -> Path:
    """Скрипт ждёт выхода программы и только потом подменяет exe.

    Сам DayZavrPrices.exe нельзя подменять изнутри: карта открывает его как ZIP,
    а Windows не даёт переименовать файл, который процесс держит открытым.
    """
    exe = _exe()
    script = Path(tempfile.gettempdir()) / f"DayZavrPrices-install-{os.getpid()}.ps1"
    log = Path(tempfile.gettempdir()) / "DayZavrPrices-update.log"
    pid_list = ", ".join(str(pid) for pid in pids) or "0"
    body = f"""$ErrorActionPreference = 'Stop'
$exe = {_ps_quote(exe)}
$new = {_ps_quote(_pending())}
$bak = {_ps_quote(exe.with_name(exe.name + '.old'))}
$sha = {_ps_quote(_sha_file())}
$log = {_ps_quote(log)}
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$form = New-Object System.Windows.Forms.Form
$form.Text = 'DayzHelper'
$form.FormBorderStyle = 'None'
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.Width = 420
$form.Height = 88
$form.BackColor = [System.Drawing.Color]::FromArgb(22, 26, 29)
$label = New-Object System.Windows.Forms.Label
$label.Dock = 'Fill'
$label.TextAlign = 'MiddleCenter'
$label.ForeColor = [System.Drawing.Color]::FromArgb(243, 239, 232)
$label.Font = New-Object System.Drawing.Font('Segoe UI', 11)
$label.Text = 'Устанавливается обновление…'
$form.Controls.Add($label)
$form.Show()
[System.Windows.Forms.Application]::DoEvents()
foreach ($procId in @({pid_list})) {{
    if ($procId -le 0) {{ continue }}
    try {{ Wait-Process -Id $procId -Timeout 60 -ErrorAction SilentlyContinue }} catch {{ }}
    [System.Windows.Forms.Application]::DoEvents()
}}
$ok = $false
$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {{
    [System.Windows.Forms.Application]::DoEvents()
    try {{
        if (-not (Test-Path -LiteralPath $new)) {{ throw 'missing update' }}
        if (Test-Path -LiteralPath $bak) {{ Remove-Item -LiteralPath $bak -Force }}
        Move-Item -LiteralPath $exe -Destination $bak -Force
        try {{
            Move-Item -LiteralPath $new -Destination $exe -Force
            $ok = $true
            break
        }} catch {{
            if ((-not (Test-Path -LiteralPath $exe)) -and (Test-Path -LiteralPath $bak)) {{
                Move-Item -LiteralPath $bak -Destination $exe -Force
            }}
            throw
        }}
    }} catch {{
        Start-Sleep -Milliseconds 400
    }}
}}
if (-not $ok) {{
    Add-Content -LiteralPath $log -Value ((Get-Date -Format 'HH:mm:ss') + ' replace failed') -Encoding UTF8
    $form.Close()
    [System.Windows.Forms.MessageBox]::Show('Не удалось установить обновление', 'DayzHelper') | Out-Null
    exit 1
}}
Remove-Item -LiteralPath $sha -Force -ErrorAction SilentlyContinue
$env:PYINSTALLER_RESET_ENVIRONMENT = '1'
Start-Process -FilePath $exe
Start-Sleep -Milliseconds 800
Remove-Item -LiteralPath $bak -Force -ErrorAction SilentlyContinue
$form.Close()
"""
    script.write_text(body, encoding="utf-8-sig")
    return script


def _spawn_installer(pids: list[int]) -> None:
    script = _write_install_script(pids)
    subprocess.Popen(
        [
            "powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
            "-WindowStyle", "Hidden", "-File", str(script),
        ],
        close_fds=True,
        creationflags=0x08000000,  # CREATE_NO_WINDOW
        env=child_env(),
    )


def finish_update(pid: int) -> None:
    """Передать подмену внешнему установщику и выйти, чтобы освободить exe."""
    _spawn_installer(_installer_pids((pid,)))


def release_and_install() -> None:
    """Закрыть ZIP программы и запустить установщик, который дождётся выхода."""
    _spawn_installer(_installer_pids())


def relaunch_after(pid: int) -> None:
    """Дождаться выхода текущей копии и запустить программу снова, уже с установкой обновления."""
    deadline = time.time() + 30
    while _pid_alive(pid) and time.time() < deadline:
        time.sleep(0.2)
    subprocess.Popen([str(_exe())], close_fds=True, env=child_env())


def launch_pending() -> bool:
    """Если обновление уже скачано, запустить подмену и выйти из текущей копии."""
    if not getattr(sys, "frozen", False) or not pending_ready():
        return False
    release_and_install()
    return True


def check_and_download(report=None, manual=False) -> str | None:
    """Скачать более новую сборку. Возвращает версию, если файл готов к установке.

    При ручной проверке сообщает и об уже установленной последней версии, и об ошибке сети.
    """
    def say(text, pct=None):
        if report:
            report(text, pct)

    if not getattr(sys, "frozen", False):
        if manual:
            say("Проверка обновлений работает в собранной программе.")
        return None
    if pending_ready():
        say("Обновление скачано. Оно установится при следующем запуске.", 100)
        return "скачано"
    if manual:
        say("Проверяю обновления…")
    info = latest_release()
    if not info:
        if manual:
            say("Не удалось проверить обновления.")
        return None
    tag, exe_url, sha_url = info
    if not newer(tag):
        if manual:
            say(f"Установлена последняя версия {APP_VERSION}.")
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
    if download_update(exe_url, sha_url, progress, ver) and pending_ready():
        say(f"Обновление {ver} скачано. Оно установится при следующем запуске.", 100)
        return ver
    say("Обновление не скачалось. Попробую при следующем запуске.")
    return None
