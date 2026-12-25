@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\detect.ps1"
start "" "%~dp0index.html"
