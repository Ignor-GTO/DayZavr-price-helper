"""Добавить карту: найти все карты в игре и модах, выбрать и собрать (тайлы, здания, дороги, лут — что есть)."""
import sys

import build_map as B


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("Ищу карты в папке игры и модах (около минуты)…\n")
    B.scan()
    maps = B.all_maps()
    keys = [k for k, s in maps.items() if (B.GAME / s["sat"][0]).exists()]
    print()
    for n, k in enumerate(keys, 1):
        s = maps[k]
        done = (B.ROOT / "data" / f"{k}.js").exists()
        extra = []
        if B.wrp_name(s):
            extra.append("здания и дороги")
        if s.get("ce"):
            extra.append("лут и спавны")
        mod = f", мод {s['mod']}" if s.get("mod") else ""
        print(f"  {n}. {s['title']:<22} {'[собрана]' if done else '[новая]  '}  {', '.join(extra)}{mod}")
    print("\nКарта мода появляется здесь после того, как лаунчер её скачал (зайдите на сервер хотя бы раз).")
    ans = input("\nНомер карты для сборки (или несколько через пробел, Enter — выход): ").split()
    chosen = [keys[int(a) - 1] for a in ans if a.isdigit() and 0 < int(a) <= len(keys)]
    if not chosen:
        return
    print("\nСборка идёт долго: с объектами около часа на карту. Окно можно свернуть.\n")
    for k in chosen:
        B.build(k, maps[k], [("sat", 78), ("paper", 85)])
    B.write_index(maps)
    print("\nГотово. Откройте карту через «Открыть карту.bat».")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
