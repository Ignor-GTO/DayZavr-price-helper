"""Собирает дорожный граф для маршрутизатора (2D и 3D) из данных 3D-экспорта: data/roads_<карта>.js.

  py -3 tools\\build_roads.py [chernarus]
"""
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def classify_road(name: str):
    low = name.lower().replace("/", "\\")
    base = low.rsplit("\\", 1)[-1]
    if any(s in low for s in ("\\sidewalks\\", "\\decals\\", "centerline", "panel_concrete", "panels_concrete", "path_panels")):
        return 0
    if "\\roads\\parts\\" in low:
        if base.startswith("asf1"):
            return 1  # главная трасса (асфальт)
        if base.startswith(("asf2", "asf3", "city", "taxiway", "kr_")):
            return 2  # асфальт / городская / перекрёсток
        if base.startswith(("grav", "mud")):
            return 3  # гравийка / грунтовка
        if base.startswith("path"):
            return 4  # тропа
    if "\\bridges\\" in low or base.startswith("bridge_"):
        return 2
    return 0


def extract_local_segments(model_entry, models_dir: Path):
    """Возвращает список локальных отрезков [((x1,y1,z1), (x2,y2,z2)), ...] в координатах models/*.bin."""
    lod0 = next((l for l in model_entry.get("l", []) if l), None)
    if not lod0:
        return []
    off, blen = lod0["pos"]
    raw = (models_dir / model_entry["f"]).read_bytes()[off:off + blen]
    pts = np.frombuffer(raw, dtype="<f4").reshape(-1, 3)
    if len(pts) < 2:
        return []

    base = model_entry["n"].lower().rsplit("\\", 1)[-1]
    xz = pts[:, [0, 2]]
    cx, cz = xz.mean(axis=0)
    cy = float(pts[:, 1].mean())

    # Перекрёстки kr_t_* (3 луча) и kr_x_* (4 луча): ищем самые дальние точки по секторам
    if base.startswith("kr_"):
        d = xz - np.array([cx, cz])
        r = np.hypot(d[:, 0], d[:, 1])
        rmax = float(r.max())
        if rmax < 1.0:
            return []
        ang = np.arctan2(d[:, 1], d[:, 0])
        # 16 угловых бинов, ищем локальные максимумы радиуса > 0.55 * rmax
        bins = 16
        b_idx = np.floor((ang + math.pi) / (2 * math.pi) * bins).astype(int) % bins
        best = [None] * bins
        for i in range(len(pts)):
            bi = b_idx[i]
            if best[bi] is None or r[i] > best[bi][0]:
                best[bi] = (float(r[i]), pts[i])
        arms = []
        for bi in range(bins):
            if best[bi] is None or best[bi][0] < rmax * 0.55:
                continue
            p = best[bi][1]
            # не дублировать соседние бины ближе 3 м
            if any(math.hypot(p[0] - a[0], p[2] - a[2]) < 3.0 for a in arms):
                continue
            arms.append(p)
        center = (float(cx), cy, float(cz))
        return [(center, (float(a[0]), float(a[1]), float(a[2]))) for a in arms]

    # Обычный сегмент дороги: в DayZ дорога всегда идёт вдоль локальной оси Z (от zmin к zmax).
    # Деревянные мосты без покрытия лежат вдоль X: если брать Z, получается короткий обрубок поперёк моста.
    z = pts[:, 2]
    zmin, zmax = float(z.min()), float(z.max())
    xs = pts[:, 0]
    xmin, xmax = float(xs.min()), float(xs.max())
    if base.startswith("bridge_") and (xmax - xmin) > (zmax - zmin):
        if xmax - xmin < 0.5:
            return []
        tol = min(0.3, (xmax - xmin) * 0.05)
        a = pts[xs <= xmin + tol].mean(axis=0)
        b = pts[xs >= xmax - tol].mean(axis=0)
        return [((float(a[0]), float(a[1]), float(a[2])), (float(b[0]), float(b[1]), float(b[2])))]
    if zmax - zmin < 0.5:
        return []
    tol = min(0.3, (zmax - zmin) * 0.05)
    a = pts[z <= zmin + tol].mean(axis=0)
    b = pts[z >= zmax - tol].mean(axis=0)
    return [((float(a[0]), float(a[1]), float(a[2])), (float(b[0]), float(b[1]), float(b[2])))]


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "chernarus"
    d3 = ROOT / "data" / "3d" / key
    world = json.loads((d3 / "world.json").read_text(encoding="utf-8"))
    models = json.loads((d3 / "models.json").read_text(encoding="utf-8"))
    chunk_sz = float(world["chunk"])
    mdir = d3 / "models"
    cdir = d3 / "chunks"

    road_models = {}
    bridge_ids = set()
    for idx, m in enumerate(models):
        cls = classify_road(m["n"])
        if not cls:
            continue
        segs = extract_local_segments(m, mdir)
        if segs:
            road_models[idx] = (cls, segs)
            base = m["n"].lower().replace("/", "\\").rsplit("\\", 1)[-1]
            if base.startswith("bridge_"):
                bridge_ids.add(idx)
    print(f"Дорожных моделей: {len(road_models)}", flush=True)

    # Сбор всех мировых отрезков из чанков
    rec_dt = np.dtype([("m", "<u2"), ("x", "<i2"), ("z", "<i2"), ("y", "<f4"), ("r", "<i2", 9)])
    world_segs = []  # (x1, z1, x2, z2, cls)
    bridge_segs = []  # торцы мостов: подъездная дорога часто не доходит до настила
    for cf in sorted(cdir.glob("*.bin")):
        cx, cz = map(int, cf.stem.split("_"))
        ox = (cx + 0.5) * chunk_sz
        oz = (cz + 0.5) * chunk_sz
        arr = np.frombuffer(cf.read_bytes(), dtype=rec_dt)
        for rec in arr:
            mi = int(rec["m"])
            if mi not in road_models:
                continue
            cls, segs = road_models[mi]
            X = ox + float(rec["x"]) / 128.0
            Z = oz + float(rec["z"]) / 128.0
            r = rec["r"].astype(np.float64) / 4096.0
            r0, r1, r2, r3, r4, r5, r6, r7, r8 = r
            for (ax, ay, az), (bx, by, bz) in segs:
                x1 = X + r0 * ax + r3 * ay - r6 * az
                z1 = Z + r2 * ax + r5 * ay - r8 * az
                x2 = X + r0 * bx + r3 * by - r6 * bz
                z2 = Z + r2 * bx + r5 * by - r8 * bz
                if math.hypot(x2 - x1, z2 - z1) >= 0.5:
                    world_segs.append((x1, z1, x2, z2, cls))
                    if mi in bridge_ids:
                        bridge_segs.append((x1, z1, x2, z2))
    print(f"Мировых сегментов дорог: {len(world_segs)}", flush=True)

    # Сварка узлов в радиусе SNAP м (пространственная сетка)
    SNAP = 5.5
    grid = defaultdict(list)
    nodes = []  # [x, z, count]

    def get_node(x, z):
        gx, gz = int(x // SNAP), int(z // SNAP)
        best_i, best_d = -1, SNAP * SNAP
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for ni in grid.get((gx + dx, gz + dz), ()):
                    nx, nz, _ = nodes[ni]
                    dd = (nx - x) ** 2 + (nz - z) ** 2
                    if dd < best_d:
                        best_d = dd
                        best_i = ni
        if best_i >= 0:
            nx, nz, c = nodes[best_i]
            nodes[best_i] = [(nx * c + x) / (c + 1), (nz * c + z) / (c + 1), c + 1]
            return best_i
        ni = len(nodes)
        nodes.append([x, z, 1])
        grid[(gx, gz)].append(ni)
        return ni

    edges_map = {}
    for x1, z1, x2, z2, cls in world_segs:
        u = get_node(x1, z1)
        v = get_node(x2, z2)
        if u == v:
            continue
        k = (u, v) if u < v else (v, u)
        if k not in edges_map or cls < edges_map[k]:
            edges_map[k] = cls

    # Дошивка Т-образных перекрёстков и стыков (даже внутри одной компоненты, если узлы не в 1-2 шагах)
    def build_adj():
        a = defaultdict(set)
        for (u, v) in edges_map:
            a[u].add(v); a[v].add(u)
        return a

    def close_in_graph(adj, u, v):
        if v == u or v in adj[u]:
            return True
        for nb in adj[u]:
            if v in adj[nb]:
                return True
        return False

    def node_best_cls(adj, u):
        best = 3
        for nb in adj[u]:
            k = (u, nb) if u < nb else (nb, u)
            c = edges_map.get(k, 3)
            if c < best:
                best = c
        return best

    # 1) Проекция тупиков на середины ближайших сегментов (Т-перекрёстки)
    adj = build_adj()
    ECELL = 30.0
    egrid = defaultdict(list)
    edge_list = list(edges_map.keys())
    for ei, (u, v) in enumerate(edge_list):
        x1, z1, _ = nodes[u]; x2, z2, _ = nodes[v]
        gx0, gx1 = int(min(x1, x2) // ECELL), int(max(x1, x2) // ECELL)
        gz0, gz1 = int(min(z1, z2) // ECELL), int(max(z1, z2) // ECELL)
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                egrid[(gx, gz)].append(ei)

    T_SNAP = 9.5
    splits = defaultdict(list)  # edge_key -> [(t, p, qx, qz)]
    for p in range(len(nodes)):
        if len(adj[p]) != 1:
            continue
        px, pz, _ = nodes[p]
        gx, gz = int(px // ECELL), int(pz // ECELL)
        best = None  # (d2, edge_key, t, qx, qz)
        seen = set()
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for ei in egrid.get((gx + dx, gz + dz), ()):
                    if ei in seen:
                        continue
                    seen.add(ei)
                    u, v = edge_list[ei]
                    if close_in_graph(adj, p, u) or close_in_graph(adj, p, v):
                        continue
                    x1, z1, _ = nodes[u]; x2, z2, _ = nodes[v]
                    vx, vz = x2 - x1, z2 - z1
                    l2 = vx * vx + vz * vz
                    if l2 < 1.0:
                        continue
                    t = ((px - x1) * vx + (pz - z1) * vz) / l2
                    if t <= 0.05 or t >= 0.95:
                        continue
                    qx, qz = x1 + t * vx, z1 + t * vz
                    d2 = (px - qx) ** 2 + (pz - qz) ** 2
                    if d2 < T_SNAP * T_SNAP and (best is None or d2 < best[0]):
                        best = (d2, (u, v), t, qx, qz)
        if best is not None:
            _, ek, t, qx, qz = best
            splits[ek].append((t, p, qx, qz))

    t_joined = 0
    for ek, pts in splits.items():
        if ek not in edges_map:
            continue
        cls = edges_map.pop(ek)
        u, v = ek
        pts.sort(key=lambda item: item[0])
        prev = u
        for _, p, qx, qz in pts:
            q = len(nodes)
            nodes.append([qx, qz, 1])
            k1 = (prev, q) if prev < q else (q, prev)
            edges_map[k1] = cls
            kp = (p, q) if p < q else (q, p)
            edges_map[kp] = min(cls, node_best_cls(adj, p))
            prev = q
            t_joined += 1
        k2 = (prev, v) if prev < v else (v, prev)
        edges_map[k2] = cls
    print(f"Т-перекрёстков сшито: {t_joined}", flush=True)

    # 2) Дошивка оставшихся тупиков к ближайшему узлу.
    # Ровно 12 м мало: куски одной дороги часто расходятся на 12.0–12.5 м,
    # и маршрут уходит в объезд вокруг квартала.
    adj = build_adj()
    BRIDGE = 12.6
    bgrid = defaultdict(list)
    for i, (x, z, _) in enumerate(nodes):
        bgrid[(int(x // BRIDGE), int(z // BRIDGE))].append(i)
    stitched = 0
    for u in range(len(nodes)):
        if len(adj[u]) != 1:
            continue
        ux, uz, _ = nodes[u]
        gx, gz = int(ux // BRIDGE), int(uz // BRIDGE)
        best_v, best_d = -1, BRIDGE * BRIDGE
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for v in bgrid.get((gx + dx, gz + dz), ()):
                    if close_in_graph(adj, u, v):
                        continue
                    vx, vz, _ = nodes[v]
                    dd = (vx - ux) ** 2 + (vz - uz) ** 2
                    if dd < best_d:
                        best_d = dd
                        best_v = v
        if best_v >= 0:
            k = (u, best_v) if u < best_v else (best_v, u)
            edges_map[k] = min(node_best_cls(adj, u), node_best_cls(adj, best_v))
            adj[u].add(best_v); adj[best_v].add(u)
            stitched += 1
    print(f"Дошито стыков: {stitched}", flush=True)

    # 3) Мост и дорога у настила: кусок подъезда бывает в 15–35 м, обычная дошивка 12 м его не берёт.
    # Стыкуем только вдоль оси моста и только если иначе объезд длинный или его нет.
    adj = build_adj()

    def nearest_node(x, z, max_d):
        best_i, best_d = -1, max_d * max_d
        gx, gz = int(x // 20), int(z // 20)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for ni in bgrid.get((gx + dx, gz + dz), ()):
                    nx, nz, _ = nodes[ni]
                    dd = (nx - x) ** 2 + (nz - z) ** 2
                    if dd < best_d:
                        best_d = dd
                        best_i = ni
        return best_i

    def graph_dist(src, dst, limit):
        if src == dst:
            return 0.0
        dist = {src: 0.0}
        queue = [src]
        qi = 0
        while qi < len(queue):
            u = queue[qi]
            qi += 1
            ux, uz, _ = nodes[u]
            for v in adj[u]:
                if v in dist:
                    continue
                vx, vz, _ = nodes[v]
                nd = dist[u] + math.hypot(vx - ux, vz - uz)
                if nd > limit:
                    continue
                dist[v] = nd
                if v == dst:
                    return nd
                queue.append(v)
        return None

    def heading_toward(u, tx, tz):
        ux, uz, _ = nodes[u]
        dx, dz = tx - ux, tz - uz
        length = math.hypot(dx, dz) or 1.0
        dx, dz = dx / length, dz / length
        best = -1.0
        for nb in adj[u]:
            hx, hz = ux - nodes[nb][0], uz - nodes[nb][1]
            hl = math.hypot(hx, hz) or 1.0
            best = max(best, (hx / hl) * dx + (hz / hl) * dz)
        return best

    def add_join(u, v):
        key = (u, v) if u < v else (v, u)
        if key in edges_map:
            return False
        edges_map[key] = min(node_best_cls(adj, u), node_best_cls(adj, v))
        adj[u].add(v)
        adj[v].add(u)
        return True

    # сетка шага 2 была с шагом 12 м; для поиска соседей моста пересоберём с шагом 20 м
    bgrid = defaultdict(list)
    for i, (x, z, _) in enumerate(nodes):
        bgrid[(int(x // 20), int(z // 20))].append(i)

    bridge_joins = 0
    for x1, z1, x2, z2 in bridge_segs:
        dx, dz = x2 - x1, z2 - z1
        length = math.hypot(dx, dz) or 1.0
        ux, uz = dx / length, dz / length
        for ex, ez, sx, sz in ((x1, z1, -ux, -uz), (x2, z2, ux, uz)):
            end = nearest_node(ex, ez, 6.0)
            if end < 0:
                continue
            best = None
            gx, gz = int(ex // 20), int(ez // 20)
            for ox in (-2, -1, 0, 1, 2):
                for oz in (-2, -1, 0, 1, 2):
                    for ni in bgrid.get((gx + ox, gz + oz), ()):
                        if ni == end or not adj[ni]:
                            continue
                        nx, nz, _ = nodes[ni]
                        vx, vz = nx - ex, nz - ez
                        along = vx * sx + vz * sz
                        lateral = abs(vx * sz - vz * sx)
                        dist = math.hypot(vx, vz)
                        if along < 8 or dist > 36 or lateral > 9:
                            continue
                        if best is None or dist < best[0]:
                            best = (dist, ni)
            if best is None:
                continue
            dist, ni = best
            # Короткий зазор — мост выходит на дорогу рядом. Длинный стык допустим,
            # только если дорога сама смотрит на мост, а не проходит мимо.
            if dist > 20 and heading_toward(ni, nodes[end][0], nodes[end][1]) < 0.75:
                continue
            linked = graph_dist(end, ni, 55)
            if linked is not None and linked < dist + 25:
                continue
            if add_join(end, ni):
                bridge_joins += 1
                print(f"  мост {nodes[end][0]:.1f},{nodes[end][1]:.1f} -> {nodes[ni][0]:.1f},{nodes[ni][1]:.1f} {dist:.1f} м", flush=True)
    print(f"Мостов состыковано с дорогой: {bridge_joins}", flush=True)

    # Разрыв подъезда сразу за мостом: оба куска смотрят друг на друга, но между ними 12–20 м.
    gap_joins = 0
    centers = [((a + c) * 0.5, (b + d) * 0.5) for a, b, c, d in bridge_segs]
    near = []
    for i, (x, z, _) in enumerate(nodes):
        if adj[i] and any((x - cx) ** 2 + (z - cz) ** 2 < 45 * 45 for cx, cz in centers):
            near.append(i)
    for i in near:
        ix, iz, _ = nodes[i]
        for j in near:
            if j <= i or j in adj[i]:
                continue
            jx, jz, _ = nodes[j]
            dist = math.hypot(jx - ix, jz - iz)
            if dist < 8 or dist > 20:
                continue
            if heading_toward(i, jx, jz) < 0.9 or heading_toward(j, ix, iz) < 0.9:
                continue
            linked = graph_dist(i, j, 60)
            if linked is not None:
                continue
            if add_join(i, j):
                gap_joins += 1
    print(f"Разрывов у мостов закрыто: {gap_joins}", flush=True)

    # Округляем координаты до 0.5 м для компактности
    flat_n = []
    for x, z, _ in nodes:
        flat_n.append(round(x, 1))
        flat_n.append(round(z, 1))
    flat_e = []
    for (u, v), cls in edges_map.items():
        flat_e.extend((u, v, cls))

    print(f"Граф: узлов {len(nodes)}, рёбер {len(edges_map)}", flush=True)
    out = ROOT / "data" / f"roads_{key}.js"
    payload = json.dumps({"n": flat_n, "e": flat_e}, separators=(",", ":"))
    out.write_text(f'window.DZ_ROADS = window.DZ_ROADS || {{}}; window.DZ_ROADS["{key}"] = {payload};\n', encoding="utf-8")
    print(f"Готово: {out} ({out.stat().st_size / 1e3:.0f} КБ)", flush=True)


if __name__ == "__main__":
    main()
