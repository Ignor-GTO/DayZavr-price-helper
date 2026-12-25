@echo off
chcp 65001 >nul
cd /d "%~dp0tools"
py -3 add_map.py
pause
