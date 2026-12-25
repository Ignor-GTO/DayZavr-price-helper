# DayZavr

Офлайн-помощник для DayZ: цены предметов, карта Черноруси и других карт, Live GPS по мини-карте.

Готовый файл появляется в [релизах](https://github.com/Ignor-GTO/DayZavr-price-helper/releases): `DayZavrPrices.exe`.

Сборка на каждый пуш в `main` лежит в артефактах GitHub Actions. Релиз публикуется по тегу `v1.0.1` и выше.

Программа при запуске сама проверяет последний релиз и скачивает новую версию. Установка происходит при следующем запуске.

Локальная сборка:

```bat
py -3 -m pip install -r requirements.txt
py -3 build_exe.py
```
