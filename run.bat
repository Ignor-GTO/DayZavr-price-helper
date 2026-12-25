@echo off
chcp 65001 >nul
rem Игра (BattlEye) работает с правами администратора — без них клавиши в игре не ловятся
net session >nul 2>&1 || (
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
  exit /b
)
cd /d "%~dp0"
set PY=py -3
set PYW=pyw -3
%PY% --version >nul 2>&1 || (set PY=python& set PYW=pythonw)
%PY% --version >nul 2>&1 || (echo Python не найден. Установите Python 3.10+ с python.org, отметив "Add python.exe to PATH". & pause & exit /b)
if not exist ".deps_ok2" (
  echo Устанавливаю библиотеки, это один раз...
  %PY% -m pip install --user -q rapidfuzz keyboard mss pillow winocr pystray || (echo Не удалось установить библиотеки. & pause & exit /b)
  echo ok> .deps_ok2
)
start "" %PYW% dayz_price.py
