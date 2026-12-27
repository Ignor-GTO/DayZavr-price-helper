"""Автообновление собранного DayZavrPrices.exe с релизов GitHub.

Проверка идёт в фоне. Новый файл скачивается рядом с программой и
подменяет её при следующем запуске, чтобы не обрывать игру.
Оборванная загрузка продолжается с того же места.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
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


def shared_env() -> dict:
    """Окно карты живёт внутри работающей программы и берёт уже распакованные ею файлы.

    Со сбросом окружения exe распаковывался второй раз: лишние секунды запуска
    и ещё одна папка _MEI во временных файлах.
    """
    env = os.environ.copy()
    env.pop("PYINSTALLER_RESET_ENVIRONMENT", None)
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


SPARE = 300 * 1024 * 1024   # столько места на диске оставляем свободным
TRIES = 6                   # обрывов подряд без единого нового байта


class UpdateError(Exception):
    """Понятная человеку причина, почему обновление не скачалось."""


def _part() -> Path:
    return _exe().with_name(_exe().name + ".new.part")


def _part_info() -> Path:
    return _exe().with_name(_exe().name + ".new.part.txt")


def _drop(*paths) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _save_sha(dest: Path, digest: str, ver: str) -> None:
    st = dest.stat()
    _sha_file().write_text(f"{digest} {ver} {st.st_size} {st.st_mtime_ns}", encoding="utf-8")


def download_update(exe_url: str, sha_url: str | None, progress=None, ver: str = "") -> None:
    """Скачать exe и проверить его. При неудаче — UpdateError с причиной."""
    dest, part, info = _pending(), _part(), _part_info()
    expect = ""
    if sha_url:
        try:
            expect = (_get(sha_url).decode("utf-8").split() or [""])[0].strip().lower()
        except (urllib.error.URLError, TimeoutError, OSError):
            raise UpdateError("нет связи с GitHub") from None
    # Продолжаем только тот же самый файл
    mark = f"{ver} {expect}"
    try:
        same = info.read_text(encoding="utf-8") == mark
    except OSError:
        same = False
    if not same:
        _drop(part, info)
    digest = hashlib.sha256()
    done = 0
    if part.is_file():
        with open(part, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
                done += len(chunk)
    total, fails = 0, 0
    while True:
        before = done
        try:
            headers = {"User-Agent": f"DayZavrPrices/{APP_VERSION}"}
            if done:
                headers["Range"] = f"bytes={done}-"
            req = urllib.request.Request(exe_url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                if done and resp.status != 206:   # сервер отдаёт файл сначала
                    digest, done = hashlib.sha256(), 0
                total = done + int(resp.headers.get("Content-Length") or 0)
                free = shutil.disk_usage(dest.parent).free
                if total - done + SPARE > free:
                    need = (total - done + SPARE - free) // (1024 * 1024) + 1
                    raise UpdateError(f"на диске не хватает {need} МБ")
                info.write_text(mark, encoding="utf-8")
                with open(part, "ab" if done else "wb") as out:
                    while True:
                        if progress:
                            progress(done, total)
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
            if done >= total:
                break
        except urllib.error.HTTPError as e:
            if e.code == 416 and done:   # на диске уже весь файл или больше: решит контрольная сумма
                break
            if e.code in (403, 404):
                raise UpdateError(f"GitHub ответил {e.code}") from None
        except PermissionError:
            raise UpdateError("нет прав на запись в папку программы") from None
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException):
            pass
        fails = 0 if done > before else fails + 1
        if fails >= TRIES:
            raise UpdateError("связь оборвалась, скачанное сохранено")
        time.sleep(min(20, 2 * (fails + 1)))
    if done < 1_000_000 or (expect and digest.hexdigest() != expect):
        _drop(part, info)
        raise UpdateError("файл скачался с ошибкой")
    try:
        os.replace(part, dest)
        _save_sha(dest, digest.hexdigest(), ver)
    except OSError:
        raise UpdateError("нет прав на запись в папку программы") from None
    _drop(info)


def pending_ready() -> bool:
    dest = _pending()
    if not dest.is_file() or dest.stat().st_size < 1_000_000:
        return False
    try:
        digest, ver, size, mtime = (_sha_file().read_text(encoding="utf-8").split() + [""] * 4)[:4]
    except OSError:
        digest = ver = size = mtime = ""
    # Программу могли обновить вручную, а старый скачанный файл остался рядом.
    # Без этой проверки он откатил бы её назад. Файл без версии скачала старая сборка.
    if not newer(ver):
        _drop(dest, _sha_file())
        return False
    try:
        st = dest.stat()
        # Сумма сверена при скачивании. Файл с тех пор не менялся — 830 МБ заново не читаем.
        if size and mtime:
            return (str(st.st_size), str(st.st_mtime_ns)) == (size, mtime)
        if _sha256(dest) != digest.lower():
            return False
        _save_sha(dest, digest, ver)
        return True
    except OSError:
        return False


def pending_version() -> str:
    try:
        return (_sha_file().read_text(encoding="utf-8").split() + ["", ""])[1]
    except OSError:
        return ""


def cleanup() -> None:
    """Убрать остатки прошлых запусков и обновлений. Зовётся в фоне, когда программа уже работает."""
    if not getattr(sys, "frozen", False):
        return
    _drop(_exe().with_name(_exe().name + ".old"))
    tmp = Path(tempfile.gettempdir())
    for script in tmp.glob("DayZavrPrices-install-*.ps1"):
        try:
            if time.time() - script.stat().st_mtime > 3600:
                _drop(script)
        except OSError:
            pass
    clean_unpacked(tmp, Path(getattr(sys, "_MEIPASS", tmp)))


def clean_unpacked(tmp: Path, own: Path, age: float = 1800, pause: float = 3) -> int:
    """Удалить брошенные папки распаковки. Чужие программы на PyInstaller не трогаем."""
    count = 0
    for d in list(tmp.glob("_MEI*")):
        try:
            if d.name.endswith(".old"):
                shutil.rmtree(d, ignore_errors=True)
                continue
            if not d.is_dir() or d.resolve() == own.resolve() or time.time() - d.stat().st_mtime < age:
                continue
            if not ((d / "prices.json").is_file() and (d / "webview").is_dir() and any(d.glob("winocr*"))):
                continue
            # Папку, из которой ещё кто-то работает, Windows переименовать не даст
            gone = d.with_name(d.name + ".old")
            os.rename(d, gone)
        except OSError:
            continue
        shutil.rmtree(gone, ignore_errors=True)
        count += 1
        time.sleep(pause)   # папок бывают десятки, диск нужен игре
    return count


class UpdateDialog:
    """Окно хода обновления: без рамки Windows, по центру экрана, с полосой прогресса.
    Установщик рисует такое же, см. _write_install_script."""

    WIDTH = 420
    BAR_W = 374

    def __init__(self, master, on_restart=None):
        import tkinter as tk

        self.tk = tk
        self.on_restart = on_restart
        self.hidden = False
        self.ready = False
        self.win = tk.Toplevel(master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#ff7a2f")

        body = tk.Frame(self.win, bg="#161a1d", padx=22, pady=18)
        body.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(body, text="Обновление DayzHelper", bg="#161a1d", fg="#f3efe8",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x")
        self.label = tk.Label(body, text="", bg="#161a1d", fg="#d5dbe0",
                              font=("Segoe UI", 11), anchor="w", justify="left",
                              wraplength=self.BAR_W)
        self.label.pack(fill="x", pady=(10, 12))
        self.bar = tk.Canvas(body, width=self.BAR_W, height=8, bg="#2a3136",
                             highlightthickness=0, bd=0)
        self.fill = self.bar.create_rectangle(0, 0, 0, 8, fill="#3fae62", width=0)
        self.actions = tk.Frame(body, bg="#161a1d")
        self.actions.pack(fill="x", pady=(14, 0))
        self.restart_btn = self._button("Перезапустить", self._restart, accent=True)
        self.hide_btn = self._button("Скрыть", self.hide)
        self.hide_btn.pack(side="right")

    def _button(self, text, command, accent=False):
        return self.tk.Button(
            self.actions, text=text, command=command, cursor="hand2",
            bg="#ff7a2f" if accent else "#1b1c20",
            fg="#1a100c" if accent else "#f3efe8",
            activebackground="#ff8d4d" if accent else "#3a2418",
            activeforeground="#1a100c" if accent else "#f3efe8",
            relief="flat", bd=0, padx=12, pady=4,
            font=("Segoe UI", 10, "bold" if accent else "normal"),
        )

    def hide(self):
        self.hidden = True
        self.win.withdraw()

    def _restart(self):
        self.restart_btn.config(state="disabled", text="Перезапуск…")
        self.win.update_idletasks()
        if self.on_restart:
            self.on_restart()

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def _place(self):
        """По центру. Двигаем, только когда поменялся размер: на каждом проценте окно дёргалось."""
        self.win.update_idletasks()
        size = max(self.win.winfo_reqwidth(), self.WIDTH), self.win.winfo_reqheight()
        if size != getattr(self, "size", None):
            self.size = size
            x = (self.win.winfo_screenwidth() - size[0]) // 2
            y = (self.win.winfo_screenheight() - size[1]) // 2
            self.win.geometry(f"{size[0]}x{size[1]}+{max(0, x)}+{max(0, y)}")

    def set(self, text, pct=None, ready=False):
        if not self.alive():
            return
        self.label.config(text=text or "")
        if isinstance(pct, (int, float)):
            self.bar.coords(self.fill, 0, 0, int(self.BAR_W * max(0, min(100, pct)) / 100), 8)
            if not self.bar.winfo_manager():
                self.bar.pack(before=self.actions, anchor="w")
        else:
            self.bar.pack_forget()
        if ready != self.ready:
            self.ready = ready
            self.restart_btn.config(state="normal", text="Перезапустить")
            self.restart_btn.pack(side="left") if ready else self.restart_btn.pack_forget()
            self.hide_btn.config(text="Позже" if ready else "Скрыть")
            self.hidden = False   # файл скачан: показываем ещё раз, здесь кнопка перезапуска
        self._place()
        if not self.hidden and not self.win.winfo_viewable():
            self.win.deiconify()
            self.win.lift()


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
    """Скрипт ждёт выхода программы, подменяет exe и запускает новую версию.

    Сам DayZavrPrices.exe нельзя подменять изнутри: карта читает из него файлы,
    а Windows не даёт переименовать файл, который процесс держит открытым.
    Если подмена не удалась, запускается прежняя версия.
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
$ids = @({pid_list}) | Where-Object {{ $_ -gt 0 }}
function Log($text) {{
    try {{ Add-Content -LiteralPath $log -Value ((Get-Date -Format 'dd.MM HH:mm:ss ') + $text) -Encoding UTF8 }} catch {{ }}
}}
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
function Color($hex) {{ [System.Drawing.ColorTranslator]::FromHtml($hex) }}
$form = New-Object System.Windows.Forms.Form
$form.Text = 'DayzHelper'
$form.AutoScaleMode = 'None'
$form.FormBorderStyle = 'None'
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.ShowInTaskbar = $false
$g = $form.CreateGraphics(); $k = $g.DpiX / 96; $g.Dispose()
function Px($n) {{ [int]($n * $k) }}
$form.ClientSize = New-Object System.Drawing.Size((Px 420), (Px 122))
$form.BackColor = Color '#ff7a2f'
$body = New-Object System.Windows.Forms.Panel
$body.SetBounds(1, 1, $form.ClientSize.Width - 2, $form.ClientSize.Height - 2)
$body.BackColor = Color '#161a1d'
$form.Controls.Add($body)
$title = New-Object System.Windows.Forms.Label
$title.SetBounds((Px 19), (Px 16), (Px 380), (Px 28))
$title.ForeColor = Color '#f3efe8'
$title.Font = New-Object System.Drawing.Font('Segoe UI', 13, [System.Drawing.FontStyle]::Bold)
$title.Text = 'Обновление DayzHelper'
$label = New-Object System.Windows.Forms.Label
$label.SetBounds((Px 19), (Px 50), (Px 380), (Px 24))
$label.ForeColor = Color '#d5dbe0'
$label.Font = New-Object System.Drawing.Font('Segoe UI', 11)
$bar = New-Object System.Windows.Forms.Panel
$bar.SetBounds((Px 22), (Px 88), (Px 374), (Px 8))
$bar.BackColor = Color '#2a3136'
$fill = New-Object System.Windows.Forms.Panel
$fill.SetBounds(0, 0, (Px 90), (Px 8))
$fill.BackColor = Color '#3fae62'
$bar.Controls.Add($fill)
$body.Controls.AddRange(@($title, $label, $bar))
$clock = [System.Diagnostics.Stopwatch]::StartNew()
function Tick {{
    $span = $bar.Width + $fill.Width
    $fill.Left = [int](($clock.ElapsedMilliseconds * 0.32 * $k) % $span) - $fill.Width
    [System.Windows.Forms.Application]::DoEvents()
    Start-Sleep -Milliseconds 30
}}
function Alive {{ @(Get-Process -Id $ids -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -eq $exe }}) }}

$label.Text = 'Закрываю прежнюю версию…'
$form.Show()
$limit = (Get-Date).AddSeconds(20)
while ($ids -and (Alive).Count -and (Get-Date) -lt $limit) {{ Tick }}
if ($ids) {{ Alive | Stop-Process -Force -ErrorAction SilentlyContinue }}

$label.Text = 'Устанавливаю новую версию…'
$ok = $false
$why = ''
$limit = (Get-Date).AddSeconds(40)
while (-not $ok -and (Get-Date) -lt $limit) {{
    try {{
        if (-not (Test-Path -LiteralPath $new)) {{ $why = 'скачанный файл пропал'; break }}
        if (Test-Path -LiteralPath $bak) {{ Remove-Item -LiteralPath $bak -Force }}
        Move-Item -LiteralPath $exe -Destination $bak -Force
        try {{
            Move-Item -LiteralPath $new -Destination $exe -Force
            $ok = $true
        }} catch {{
            if (-not (Test-Path -LiteralPath $exe)) {{ Move-Item -LiteralPath $bak -Destination $exe -Force }}
            throw
        }}
    }} catch {{
        $why = $_.Exception.Message
        for ($i = 0; $i -lt 14; $i++) {{ Tick }}
    }}
}}
$env:PYINSTALLER_RESET_ENVIRONMENT = '1'
if ($ok) {{
    Log 'установлено'
    Remove-Item -LiteralPath $sha -Force -ErrorAction SilentlyContinue
    $label.Text = 'Запускаю новую версию…'
}} else {{
    Log ('не установлено: ' + $why)
    $env:DAYZAVR_SKIP_UPDATE = '1'
    $label.Text = 'Не получилось. Запускаю прежнюю версию…'
}}
try {{ Start-Process -FilePath $exe }} catch {{ Log ('запуск: ' + $_.Exception.Message); $why = $_.Exception.Message; $ok = $false }}
# Окно висит, пока программа не поднимется, иначе кажется, что ничего не происходит
$limit = (Get-Date).AddSeconds(30)
$up = $null
while ((Get-Date) -lt $limit) {{
    if ([System.Threading.EventWaitHandle]::TryOpenExisting('DayZavrPrices-show', [ref]$up)) {{ $up.Dispose(); break }}
    Tick
}}
$form.Close()
if ($ok) {{
    Remove-Item -LiteralPath $bak -Force -ErrorAction SilentlyContinue
}} else {{
    [System.Windows.Forms.MessageBox]::Show("Обновление не установилось: $why`n`nРаботает прежняя версия. Следующая попытка будет при новом запуске.", 'DayzHelper') | Out-Null
}}
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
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
    """Запустить установщик, который дождётся выхода."""
    _spawn_installer(_installer_pids())


def launch_pending() -> bool:
    """Если обновление уже скачано, запустить подмену и выйти из текущей копии."""
    # Установщик только что не справился и вернул прежнюю версию: второй раз подряд не пробуем
    skip = os.environ.pop("DAYZAVR_SKIP_UPDATE", None)
    if skip or not getattr(sys, "frozen", False) or not pending_ready():
        return False
    release_and_install()
    return True


def check_and_download(report=None, manual=False) -> str | None:
    """Скачать более новую сборку. Возвращает версию, если файл готов к установке.

    report(текст, проценты, готово). При ручной проверке сообщает и об уже установленной
    последней версии, и об ошибке сети.
    """
    def say(text, pct=None, ready=False):
        if report:
            report(text, pct, ready)

    if not getattr(sys, "frozen", False):
        if manual:
            say("Проверка обновлений работает в собранной программе.")
        return None
    if manual:
        say("Проверяю обновления…")
    have = pending_version() if pending_ready() else ""
    info = latest_release()
    if have and (not info or not newer(info[0], have)):
        say(f"Версия {have} скачана. Установится при следующем запуске.", 100, True)
        return have
    if not info:
        if manual:
            say("Не удалось проверить обновления: нет связи с GitHub.")
        return None
    tag, exe_url, sha_url = info
    if not newer(tag):
        _drop(_part(), _part_info())
        if manual:
            say(f"Установлена последняя версия {APP_VERSION}.")
        return None
    ver = tag.lstrip("vV")
    last = [None]

    def progress(done, total):
        pct = max(0, min(100, int(done * 100 / total))) if total > 0 else None
        mb = done // (1024 * 1024)
        step = pct if pct is not None else mb
        if step == last[0]:
            return
        last[0] = step
        size = f"{mb} из {total // (1024 * 1024)} МБ" if total > 0 else f"{mb} МБ"
        say(f"Скачивается версия {ver}: {size}", pct)

    say(f"Скачивается версия {ver}…", 0)
    try:
        download_update(exe_url, sha_url, progress, ver)
    except UpdateError as e:
        say(f"Версия {ver} не скачалась: {e}.")
        return None
    say(f"Версия {ver} скачана. Установится при следующем запуске.", 100, True)
    return ver
