// Общий маршрутизатор по дорогам DayZ (для 2D и 3D карт)
(() => {
  'use strict';

  const CELL = 250;
  // скорости (м/с) для весов A*: [0: бездорожье, 1: трасса, 2: асфальт/город, 3: грунтовка, 4: тропа]
  const SPD_CAR  = [2.0, 21.0, 15.0, 10.0, 3.2];
  const SPD_FOOT = [4.5,  5.6,  5.6,  5.5, 5.5];
  const CLS_NAME = { 0: 'бездорожье', 1: 'трассу', 2: 'асфальт', 3: 'грунтовку', 4: 'тропу' };
  const CLS_COLOR = { 0: '#9aa3a0', 1: '#3b82f6', 2: '#38bdf8', 3: '#f59e0b', 4: '#a3e635' };
  // допуск упрощения пути (м): 1.2 м сохраняет плавную дугу дороги без срезки по траве
  const SIMPLIFY_CAR = 1.2;
  const SIMPLIFY_FOOT = 1.0;

  const cache = new Map();

  function buildGraph(key) {
    if (cache.has(key)) return cache.get(key);
    const raw = window.DZ_ROADS && window.DZ_ROADS[key];
    if (!raw || !raw.n || !raw.e) return null;
    const n = raw.n, e = raw.e;
    const V = n.length >> 1;
    const adj = new Array(V);
    for (let i = 0; i < V; i++) adj[i] = [];
    for (let i = 0; i < e.length; i += 3) {
      const u = e[i], v = e[i + 1], cls = e[i + 2];
      const d = Math.hypot(n[v * 2] - n[u * 2], n[v * 2 + 1] - n[u * 2 + 1]);
      adj[u].push(v, d, cls);
      adj[v].push(u, d, cls);
    }
    const grid = new Map();
    for (let i = 0; i < V; i++) {
      if (!adj[i].length) continue;
      const gx = (n[i * 2] / CELL) | 0, gz = (n[i * 2 + 1] / CELL) | 0;
      const k = (gx << 12) | gz;
      let b = grid.get(k);
      if (!b) grid.set(k, (b = []));
      b.push(i);
    }
    const g = { n, V, adj, grid };
    cache.set(key, g);
    return g;
  }

  // Ближайшее РЕБРО дороги (проекция точки на отрезок), а не ближайший узел:
  // точка на обочине привязывается к своей дороге, а не к далёкому узлу соседнего куска.
  function nearestEdge(g, x, z, maxR = 2500) {
    const gx = (x / CELL) | 0, gz = (z / CELL) | 0;
    const maxRing = Math.ceil(maxR / CELL);
    let best = null;
    for (let r = 0; r <= maxRing; r++) {
      for (let dx = -r; dx <= r; dx++) {
        for (let dz = -r; dz <= r; dz++) {
          if (Math.abs(dx) !== r && Math.abs(dz) !== r) continue;
          const b = g.grid.get(((gx + dx) << 12) | (gz + dz));
          if (!b) continue;
          for (let i = 0; i < b.length; i++) {
            const u = b[i];
            const nb = g.adj[u];
            for (let j = 0; j < nb.length; j += 3) {
              const v = nb[j], len = nb[j + 1], cls = nb[j + 2];
              const ax = g.n[u * 2], az = g.n[u * 2 + 1];
              const vx = g.n[v * 2] - ax, vz = g.n[v * 2 + 1] - az;
              const l2 = vx * vx + vz * vz || 1;
              let t = ((x - ax) * vx + (z - az) * vz) / l2;
              t = t < 0 ? 0 : t > 1 ? 1 : t;
              const px = ax + t * vx, pz = az + t * vz;
              const d2 = (px - x) * (px - x) + (pz - z) * (pz - z);
              if (!best || d2 < best.d2) best = { d2, u, v, len, cls, t, px, pz };
            }
          }
        }
      }
      if (best && (r * CELL) * (r * CELL) > best.d2) break;
    }
    return best;
  }

  // Несколько кандидатов-рёбер рядом с точкой (в пределах +SLACK м от ближайшего).
  // A* потом выбирает, с какого из них реально быстрее выехать: точка в поле
  // может быть одинаково близко к двум дорогам, а связаны они по-разному.
  function nearestEdges(g, x, z, maxR = 2500, slack = 90, maxN = 8) {
    const first = nearestEdge(g, x, z, maxR);
    if (!first) return [];
    const R2 = Math.sqrt(first.d2) + slack;
    const rings = Math.ceil(R2 / CELL);
    const gx = (x / CELL) | 0, gz = (z / CELL) | 0;
    const seen = new Map();
    for (let dx = -rings; dx <= rings; dx++) {
      for (let dz = -rings; dz <= rings; dz++) {
        const b = g.grid.get(((gx + dx) << 12) | (gz + dz));
        if (!b) continue;
        for (const u of b) {
          const nb = g.adj[u];
          for (let j = 0; j < nb.length; j += 3) {
            const v = nb[j], len = nb[j + 1], cls = nb[j + 2];
            const key = u < v ? u * g.V + v : v * g.V + u;
            if (seen.has(key)) continue;
            const ax = g.n[u * 2], az = g.n[u * 2 + 1];
            const vx = g.n[v * 2] - ax, vz = g.n[v * 2 + 1] - az;
            const l2 = vx * vx + vz * vz || 1;
            let t = ((x - ax) * vx + (z - az) * vz) / l2;
            t = t < 0 ? 0 : t > 1 ? 1 : t;
            const px = ax + t * vx, pz = az + t * vz;
            const d2 = (px - x) * (px - x) + (pz - z) * (pz - z);
            if (Math.sqrt(d2) > R2) { seen.set(key, true); continue; }
            seen.set(key, { d2, u, v, len, cls, t, px, pz });
          }
        }
      }
    }
    const list = [];
    for (const val of seen.values()) if (val !== true) list.push(val);
    list.sort((p, q) => p.d2 - q.d2);
    return list.slice(0, maxN);
  }

  // Бинарная куча для A*
  class MinHeap {
    constructor() { this.k = []; this.v = []; }
    push(key, val) {
      const k = this.k, v = this.v;
      let i = k.length; k.push(key); v.push(val);
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (k[p] <= key) break;
        k[i] = k[p]; v[i] = v[p]; i = p;
      }
      k[i] = key; v[i] = val;
    }
    pop() {
      const k = this.k, v = this.v;
      const top = v[0];
      const lk = k.pop(), lv = v.pop();
      if (k.length) {
        let i = 0, len = k.length;
        while (true) {
          let l = i * 2 + 1, r = l + 1, s = i;
          if (l < len && k[l] < lk) s = l;
          if (r < len && k[r] < (s === i ? lk : k[s])) s = r;
          if (s === i) break;
          k[i] = k[s]; v[i] = v[s]; i = s;
        }
        k[i] = lk; v[i] = lv;
      }
      return top;
    }
    get size() { return this.k.length; }
  }

  // A* от двух концов ребра старта до двух концов ребра финиша.
  // Стоимость — время (с); стартовые/финишные «хвосты» считаются по проекции точки на ребро.
  // Съезд с обочины до дороги (≈3 м/с) — учитываем как время, чтобы выбирать «правильный» кандидат
  const OFF_ROAD_SPEED = 3.0;

  function edgeAstar(g, eAs, eBs, mode, avoid) {
    const { n, V, adj } = g;
    const spd = mode === 'foot' ? SPD_FOOT : SPD_CAR;
    const maxS = mode === 'foot' ? 5.6 : 21.0;
    const sp = (c) => spd[c] || 5.0;
    const avoidPenalty = 4;
    const tgt = eBs[0];
    const hx = tgt.px, hz = tgt.pz;
    const h = (u) => Math.hypot(n[u * 2] - hx, n[u * 2 + 1] - hz) / maxS;

    // Хвосты до концов рёбер B (с учётом съезда с обочины)
    const goalCost = new Map();
    const putGoal = (node, c) => { if (c < (goalCost.get(node) ?? Infinity)) goalCost.set(node, c); };
    for (const eB of eBs) {
      const conn = eB.d2 > 0 ? Math.sqrt(eB.d2) / OFF_ROAD_SPEED : 0;
      putGoal(eB.u, conn + eB.t * eB.len / sp(eB.cls));
      putGoal(eB.v, conn + (1 - eB.t) * eB.len / sp(eB.cls));
    }

    // Массивы на 60 тысяч узлов одни на все расчёты: новые на каждый маршрут — это мегабайт мусора
    const w = g.work || (g.work = { gScore: new Float64Array(V), prev: new Int32Array(V), prevCls: new Uint8Array(V), closed: new Uint8Array(V) });
    const gScore = w.gScore.fill(Infinity), prev = w.prev.fill(-1);
    const prevCls = w.prevCls.fill(0), closed = w.closed.fill(0);
    const heap = new MinHeap();
    for (const eA of eAs) {
      const conn = Math.sqrt(eA.d2) / OFF_ROAD_SPEED;
      const starts = [
        [eA.u, conn + eA.t * eA.len / sp(eA.cls)],
        [eA.v, conn + (1 - eA.t) * eA.len / sp(eA.cls)],
      ];
      for (const [u, c] of starts) {
        if (c < gScore[u]) {
          gScore[u] = c;
          prevCls[u] = eA.cls;
          heap.push(c + h(u), u);
        }
      }
    }

    let bestEnd = -1, bestTot = Infinity;
    while (heap.size) {
      const u = heap.pop();
      if (closed[u]) continue;
      if (gScore[u] + h(u) >= bestTot) break;
      closed[u] = 1;
      const gc = goalCost.get(u);
      if (gc !== undefined && gScore[u] + gc < bestTot) {
        bestTot = gScore[u] + gc;
        bestEnd = u;
      }
      const gu = gScore[u];
      const nb = adj[u];
      for (let i = 0; i < nb.length; i += 3) {
        const v = nb[i];
        if (closed[v]) continue;
        const d = nb[i + 1], cls = nb[i + 2];
        let cost = d / sp(cls);
        // Штраф на рёбра лучшего маршрута: второй поиск уходит на другую дорогу
        if (avoid) {
          const ek = u < v ? u * V + v : v * V + u;
          if (avoid.has(ek)) cost *= avoidPenalty;
        }
        const ng = gu + cost;
        if (ng < gScore[v]) {
          gScore[v] = ng;
          prev[v] = u;
          prevCls[v] = cls;
          heap.push(ng + h(v), v);
        }
      }
    }
    if (bestEnd < 0) return null;
    const path = [];
    for (let u = bestEnd; u >= 0; u = prev[u]) path.push({ u, cls: prevCls[u] || 2 });
    path.reverse();
    return path;
  }

  // Упрощение Дугласа–Пекера, но по участкам одного класса дороги,
  // чтобы точки смены дороги (перекрёстки) сохранялись.
  function simplifyRun(P, eps) {
    const keep = new Uint8Array(P.length);
    keep[0] = 1; keep[P.length - 1] = 1;
    const stack = [[0, P.length - 1]];
    while (stack.length) {
      const [i0, i1] = stack.pop();
      const a = P[i0], b = P[i1];
      const vx = b.x - a.x, vz = b.z - a.z;
      const l = Math.hypot(vx, vz) || 1;
      let dmax = 0, idx = -1;
      for (let i = i0 + 1; i < i1; i++) {
        const d = Math.abs((P[i].x - a.x) * vz - (P[i].z - a.z) * vx) / l;
        if (d > dmax) { dmax = d; idx = i; }
      }
      if (dmax > eps && idx > 0) {
        keep[idx] = 1;
        stack.push([i0, idx], [idx, i1]);
      }
    }
    return P.filter((_, i) => keep[i]);
  }

  // Сглаживание «пилы» на плавных поворотах (2 прохода [0.25, 0.5, 0.25]),
  // сохраняя концы участка и резкие перекрёстки (> 70°).
  function smoothRun(P, passes = 2) {
    if (P.length < 3) return P;
    let cur = P.map(p => ({ x: p.x, z: p.z, cls: p.cls }));
    for (let pass = 0; pass < passes; pass++) {
      const next = cur.map(p => ({ x: p.x, z: p.z, cls: p.cls }));
      for (let i = 1; i < cur.length - 1; i++) {
        const a = cur[i - 1], b = cur[i], c = cur[i + 1];
        const l1 = Math.hypot(b.x - a.x, b.z - a.z), l2 = Math.hypot(c.x - b.x, c.z - b.z);
        if (l1 < 0.1 || l2 < 0.1) continue;
        const cos = ((b.x - a.x) * (c.x - b.x) + (b.z - a.z) * (c.z - b.z)) / (l1 * l2);
        // Резкий реальный поворот (> 70°) на длинных сегментах оставляем чётким
        if (cos < 0.34 && l1 > 12 && l2 > 12) continue;
        next[i].x = 0.25 * a.x + 0.5 * b.x + 0.25 * c.x;
        next[i].z = 0.25 * a.z + 0.5 * b.z + 0.25 * c.z;
      }
      cur = next;
    }
    return cur;
  }

  function simplifyPts(list, eps) {
    // Сначала сглаживаем всю линию целиком (убирает Z-ступеньки на стыках и перекрёстках)
    const sm = list.length > 2 ? smoothRun(list, 3) : list;
    const out = [];
    let s = 0;
    while (s < sm.length) {
      let e = s;
      while (e + 1 < sm.length && sm[e + 1].cls === sm[s].cls) e++;
      const run = sm.slice(s, e + 1);
      const simp = run.length > 2 ? simplifyRun(run, eps) : run;
      for (const p of simp) out.push(p);
      s = e + 1;
    }
    return out;
  }

  function nearestPlace(places, x, z, maxD = 450) {
    if (!places) return '';
    let best = '', bd = maxD;
    for (const p of places) {
      if (p.type !== 'Capital' && p.type !== 'City' && p.type !== 'Village') continue;
      const d = Math.hypot(p.x - x, p.z - z);
      if (d < bd) { bd = d; best = p.name; }
    }
    return best;
  }

  function buildManeuvers(pts, places, key) {
    if (pts.length < 2) return [];
    const events = [];
    let along = 0, lastTown = '';
    const bearing = (a, b) => Math.atan2(b.x - a.x, b.z - a.z);
    for (let i = 1; i < pts.length - 1; i++) {
      const d = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
      along += d;
      if (along < 60) continue;
      // Считаем угол поворота на окне ~25 м до и после точки
      let a = i - 1;
      while (a > 0 && Math.hypot(pts[i].x - pts[a].x, pts[i].z - pts[a].z) < 25) a--;
      let b = i + 1;
      while (b < pts.length - 1 && Math.hypot(pts[b].x - pts[i].x, pts[b].z - pts[i].z) < 25) b++;
      let ang = (bearing(pts[i], pts[b]) - bearing(pts[a], pts[i])) * 180 / Math.PI;
      while (ang > 180) ang -= 360;
      while (ang < -180) ang += 360;
      if (Math.abs(ang) >= TURN_DEG) {
        const dir = ang > 0 ? (ang > 115 ? '↱' : '→') : (ang < -115 ? '↰' : '←');
        const word = ang > 0 ? (ang > 115 ? 'Резко направо' : 'Поверните направо') : (ang < -115 ? 'Резко налево' : 'Поверните налево');
        const cls = pts[b].cls;
        const town = nearestPlace(places, pts[i].x, pts[i].z, 400);
        const townTxt = town && town !== lastTown ? ` (${town})` : '';
        if (town) lastTown = town;
        events.push({ x: pts[i].x, z: pts[i].z, dir, along, text: `${word} на ${CLS_NAME[cls] || 'дорогу'}${townTxt}` });
      }
    }
    if (key) {
      for (const fork of routeForks(key, pts)) {
        if (events.some((ev) => Math.hypot(ev.x - fork.x, ev.z - fork.z) < 22)) continue;
        events.push({ x: fork.x, z: fork.z, dir: fork.dir, along: fork.along, text: fork.text });
      }
    }
    events.sort((a, b) => a.along - b.along);
    const out = [];
    let prevAlong = 0;
    for (const ev of events) {
      if (out.length && ev.along - prevAlong < 35) continue;
      out.push({ x: ev.x, z: ev.z, dir: ev.dir, dist: ev.along - prevAlong, text: ev.text });
      prevAlong = ev.along;
    }
    const end = pts[pts.length - 1], prev = pts[pts.length - 2];
    let total = 0;
    for (let i = 1; i < pts.length; i++) total += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
    const endTown = nearestPlace(places, end.x, end.z, 500);
    out.push({ x: end.x, z: end.z, dir: '🏁', dist: Math.max(0, total - prevAlong), text: endTown ? `Прибытие (${endTown})` : 'Прибытие в точку назначения' });
    return out;
  }

  function findRoute(key, waypoints, mode = 'car', places = null, avoid = null) {
    const g = buildGraph(key);
    if (!g || !waypoints || waypoints.length < 2) return null;
    const simpEps = mode === 'foot' ? SIMPLIFY_FOOT : SIMPLIFY_CAR;
    const pts = [];
    const nodes = [];
    for (let s = 0; s < waypoints.length - 1; s++) {
      const A = waypoints[s], B = waypoints[s + 1];
      const direct = Math.hypot(B.x - A.x, B.z - A.z);
      const eAs = nearestEdges(g, A.x, A.z);
      const eBs = nearestEdges(g, B.x, B.z);
      let path = null;
      let sameEdge = false;
      if (eAs.length && eBs.length) {
        const a0 = eAs[0], b0 = eBs[0];
        sameEdge = (a0.u === b0.u && a0.v === b0.v) || (a0.u === b0.v && a0.v === b0.u);
        if (sameEdge) path = [];
        else path = edgeAstar(g, eAs, eBs, mode, avoid);
      }
      // В режиме «пешком», если дорога сильно длиннее прямой — идём напрямик
      if (mode === 'foot' && path && path.length) {
        let rDist = Math.hypot(g.n[path[0].u * 2] - A.x, g.n[path[0].u * 2 + 1] - A.z)
          + Math.hypot(g.n[path[path.length - 1].u * 2] - B.x, g.n[path[path.length - 1].u * 2 + 1] - B.z);
        for (let i = 1; i < path.length; i++) {
          const p0 = path[i - 1].u, p1 = path[i].u;
          rDist += Math.hypot(g.n[p1 * 2] - g.n[p0 * 2], g.n[p1 * 2 + 1] - g.n[p0 * 2 + 1]);
        }
        if (rDist > direct * 1.45) path = null;
      }

      // Узлы до обрезки хвостов: по ним штрафуем рёбра лучшего маршрута
      if (path && path.length) {
        for (const step of path) {
          if (!nodes.length || nodes[nodes.length - 1] !== step.u) nodes.push(step.u);
        }
      }
      // Кусок маршрута от A до B (в своей системе точек, затем упрощаем)
      const leg = [{ x: A.x, z: A.z, cls: 0 }];
      if (!path) {
        leg.push({ x: B.x, z: B.z, cls: 0 });
      } else if (sameEdge) {
        // Обе точки у одного куска дороги. По полю идём только до дороги и от дороги,
        // а между ними — по самой дороге, даже если точки стоят по разные стороны.
        const a0 = eAs[0], b0 = eBs[0];
        if (Math.hypot(a0.px - A.x, a0.pz - A.z) > 2) leg.push({ x: a0.px, z: a0.pz, cls: 0 });
        if (Math.hypot(b0.px - B.x, b0.pz - B.z) > 2) {
          leg.push({ x: b0.px, z: b0.pz, cls: a0.cls });
          leg.push({ x: B.x, z: B.z, cls: 0 });
        } else {
          leg.push({ x: B.x, z: B.z, cls: a0.cls });
        }
      } else {
        // Если первый/последний отрезок пути уходит назад мимо проекции точки А/Б на дорогу — начинаем с проекции
        const a0 = eAs[0], b0 = eBs[0];
        if (path.length >= 2 && (path[0].u === a0.u || path[0].u === a0.v)) {
          const p0x = g.n[path[0].u * 2], p0z = g.n[path[0].u * 2 + 1];
          const p1x = g.n[path[1].u * 2], p1z = g.n[path[1].u * 2 + 1];
          if (Math.hypot(a0.px - p1x, a0.pz - p1z) < Math.hypot(p0x - p1x, p0z - p1z)) {
            if (Math.hypot(a0.px - A.x, a0.pz - A.z) > 2) leg.push({ x: a0.px, z: a0.pz, cls: 0 });
            path = path.slice(1);
          }
        }
        for (let i = 0; i < path.length; i++) {
          const ni = path[i].u;
          leg.push({ x: g.n[ni * 2], z: g.n[ni * 2 + 1], cls: i === 0 && leg.length === 1 ? 0 : path[i].cls });
        }
        if (path.length >= 1) {
          const last = path[path.length - 1].u;
          if (Math.hypot(B.x - g.n[last * 2], B.z - g.n[last * 2 + 1]) > 2) {
            if (Math.hypot(b0.px - B.x, b0.pz - B.z) > 2 && Math.hypot(b0.px - g.n[last * 2], b0.pz - g.n[last * 2 + 1]) < 40) {
              leg.push({ x: b0.px, z: b0.pz, cls: b0.cls });
            }
            leg.push({ x: B.x, z: B.z, cls: 0 });
          }
        }
      }
      const simp = simplifyPts(leg, simpEps);
      // первая точка леги совпадает с предыдущей (B предыдущего отрезка) — не дублируем
      for (let i = pts.length ? 1 : 0; i < simp.length; i++) pts.push(simp[i]);
    }

    // Считаем дистанцию, время и группируем отрезки по классу для раскраски
    let dist = 0, tCar = 0;
    const segs = [];
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      const d = Math.hypot(b.x - a.x, b.z - a.z);
      if (d < 0.1) continue;
      dist += d;
      tCar += d / (SPD_CAR[b.cls] || 5.0);
      const last = segs[segs.length - 1];
      if (last && last.cls === b.cls) last.pts.push([b.x, b.z]);
      else segs.push({ cls: b.cls, pts: [[a.x, a.z], [b.x, b.z]] });
    }
    return {
      pts, segs, dist, nodes,
      eta: { car: tCar, run: dist / 5.5, walk: dist / 2.3 },
      maneuvers: buildManeuvers(pts, places, key),
      mode,
    };
  }

  function edgeKey(V, u, v) { return u < v ? u * V + v : v * V + u; }

  function distToPoly(pts, x, z) {
    let best = Infinity;
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      const dx = b.x - a.x, dz = b.z - a.z;
      const len2 = dx * dx + dz * dz || 1;
      let t = ((x - a.x) * dx + (z - a.z) * dz) / len2;
      t = Math.max(0, Math.min(1, t));
      const off = Math.hypot(x - a.x - dx * t, z - a.z - dz * t);
      if (off < best) best = off;
    }
    return best;
  }

  // Доля точек альтернативы, которые идут рядом с основным маршрутом
  function routeOverlap(main, alt) {
    const pts = alt.pts;
    if (!pts || pts.length < 2 || !main.pts || main.pts.length < 2) return 1;
    let close = 0, n = 0, acc = 0;
    const consider = (p) => { n++; if (distToPoly(main.pts, p.x, p.z) < 30) close++; };
    consider(pts[0]);
    for (let i = 1; i < pts.length; i++) {
      acc += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
      if (acc >= 35) { consider(pts[i]); acc = 0; }
    }
    consider(pts[pts.length - 1]);
    return n ? close / n : 1;
  }

  function usefulAlt(main, alt) {
    if (!alt || !(alt.dist > 0) || !alt.pts || alt.pts.length < 2) return false;
    if (alt.dist + 12 < main.dist) return false;
    if (alt.dist > main.dist * 1.9 + 1200) return false;
    const ov = routeOverlap(main, alt);
    if (ov > 0.72) return false;
    if ((1 - ov) * alt.dist < 180) return false;
    return true;
  }

  // Лучший маршрут и, если дорога реально другая, альтернатива подлиннее
  function findRouteOptions(key, waypoints, mode = 'car', places = null) {
    const main = findRoute(key, waypoints, mode, places);
    if (!main) return [];
    const g = buildGraph(key);
    if (!g || !main.nodes || main.nodes.length < 2) return [main];
    const avoid = new Set();
    for (let i = 1; i < main.nodes.length; i++) {
      if (main.nodes[i] !== main.nodes[i - 1]) avoid.add(edgeKey(g.V, main.nodes[i - 1], main.nodes[i]));
    }
    if (!avoid.size) return [main];
    const alt = findRoute(key, waypoints, mode, places, avoid);
    if (!usefulAlt(main, alt)) return [main];
    return [main, alt];
  }

  function fmtDist(m) { return m >= 1000 ? `${(m / 1000).toFixed(2)} км` : `${Math.round(m)} м`; }
  function fmtTime(sec) {
    const s = Math.max(1, Math.round(sec));
    if (s < 60) return `${s} сек`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m} мин`;
    return `${Math.floor(m / 60)} ч ${m % 60} мин`;
  }
  function loadSaved(key) {
    if (window.DZShare) DZShare.takeRoute(key);   // на втором устройстве — маршрут с компьютера
    try { return JSON.parse(localStorage.getItem('dzmap.route.' + key) || 'null'); } catch { return null; }
  }
  function saveRoute(key, state) {
    try {
      if (!state || !state.pts || !state.pts.length) localStorage.removeItem('dzmap.route.' + key);
      else localStorage.setItem('dzmap.route.' + key, JSON.stringify(state));
    } catch {}
  }

  // 30°: излом около 32° на глаз уже поворот, а порог 42° его пропускал и подсказка называла следующий изгиб в другую сторону.
  const TURN_DEG = 30;

  function angDelta(from, to) {
    return ((to - from + 540) % 360) - 180;
  }
  function headingOf(a, b) {
    return (Math.atan2(b.x - a.x, b.z - a.z) * 180 / Math.PI + 360) % 360;
  }
  function locateOnRoute(pts, x, z) {
    if (!pts || pts.length < 2) return null;
    let best = null, along = 0;
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      const dx = b.x - a.x, dz = b.z - a.z;
      const len = Math.hypot(dx, dz) || 1;
      let t = ((x - a.x) * dx + (z - a.z) * dz) / (len * len);
      t = Math.max(0, Math.min(1, t));
      const px = a.x + dx * t, pz = a.z + dz * t;
      const off = Math.hypot(x - px, z - pz);
      if (!best || off < best.off) {
        best = { off, along: along + len * t, heading: headingOf(a, b), x: px, z: pz, i };
      }
      along += len;
    }
    best.total = along;
    return best;
  }
  // Доехал ли игрок до следующей точки маршрута (pts[1]). seen хранит наблюдение за ней между вызовами.
  // Ответ: 'next' — пройдена ближайшая точка, 'end' — приехали в конец, иначе ''.
  // Конец при непройденных точках засчитываем, только если игрок и по линии уже в конце:
  // в кольцевом маршруте конец лежит рядом со стартом.
  const REACH = 30;          // м: промежуточная точка достигнута
  const REACH_END = 60;      // м: конец маршрута достигнут
  const REACH_HOLD = 700;    // мс рядом с точкой: одиночный сбой координат её не снимет
  function reachedNext(seen, route, res, x, z, now) {
    const pt = route.pts[1], end = route.pts[route.pts.length - 1];
    if (!pt) return '';
    if (seen.pt !== pt || seen.end !== end) Object.assign(seen, { pt, end, near: 0, nearEnd: 0, min: Infinity, away: false });
    const d = Math.hypot(pt.x - x, pt.z - z), dEnd = Math.hypot(end.x - x, end.z - z);
    if (d > (pt === end ? REACH_END : REACH) + 30) seen.away = true;
    // Маршрут не «от меня» могли строить, уже стоя в точке: снимаем её, только если к ней приехали.
    if (!route.fromMe && !seen.away) return '';
    const me = res && (dEnd <= REACH_END || d < 200) ? locateOnRoute(res.pts, x, z) : null;
    if (dEnd <= REACH_END && (pt === end || (me && me.total - me.along < REACH_END * 2))) {
      if (!seen.nearEnd) seen.nearEnd = now;
      if (now - seen.nearEnd >= REACH_HOLD) return 'end';
    } else seen.nearEnd = 0;
    if (pt === end) return '';
    if (d <= REACH) {
      if (!seen.near) seen.near = now;
      return now - seen.near >= REACH_HOLD ? 'next' : '';
    }
    seen.near = 0;
    seen.min = Math.min(seen.min, d);
    // Промежуточная точка в стороне от дороги: проехал рядом и уже едешь дальше по линии.
    if (seen.min > 120 || d < seen.min + 25 || !me) return '';
    const at = locateOnRoute(res.pts, pt.x, pt.z);
    return at && me.off < 35 && me.along > at.along + 25 ? 'next' : '';
  }
  function turnAt(pts, i) {
    let a = i - 1;
    while (a > 0 && Math.hypot(pts[i].x - pts[a].x, pts[i].z - pts[a].z) < 25) a--;
    let b = i + 1;
    while (b < pts.length - 1 && Math.hypot(pts[b].x - pts[i].x, pts[b].z - pts[i].z) < 25) b++;
    let ang = angDelta(headingOf(pts[a], pts[i]), headingOf(pts[i], pts[b]));
    if (Math.abs(ang) < TURN_DEG) return null;
    const right = ang > 0;
    const mag = Math.abs(ang);
    const text = mag >= 155 ? 'Развернитесь'
      : mag > 115 ? (right ? 'Резко направо' : 'Резко налево')
      : mag >= 70 ? (right ? 'Направо' : 'Налево')
      : (right ? 'Плавно направо' : 'Плавно налево');
    return {
      x: pts[i].x, z: pts[i].z, ang,
      dir: right ? '→' : '←',
      text,
    };
  }
  // Выходы из пятна перекрёстка: сетка часто режет одну развилку на несколько узлов.
  function clusterExits(g, x, z) {
    const inside = [];
    const gx = (x / CELL) | 0, gz = (z / CELL) | 0;
    for (let ix = gx - 1; ix <= gx + 1; ix++) {
      for (let iz = gz - 1; iz <= gz + 1; iz++) {
        const bucket = g.grid.get((ix << 12) | iz);
        if (!bucket) continue;
        for (const u of bucket) {
          if (g.adj[u].length && Math.hypot(g.n[u * 2] - x, g.n[u * 2 + 1] - z) <= 16) inside.push(u);
        }
      }
    }
    const set = new Set(inside);
    const outs = [];
    for (const u of inside) {
      const adj = g.adj[u];
      for (let k = 0; k < adj.length; k += 3) {
        const v = adj[k];
        if (set.has(v)) continue;
        let prev = u, cur = v;
        let cx = g.n[cur * 2], cz = g.n[cur * 2 + 1];
        // До 22 м берём направление выхода, дальше идём до 40 м: две линии одной дороги к этому месту ещё рядом, а настоящая ветка уже отходит.
        let hx = cx, hz = cz, headed = false;
        for (let step = 0; step < 16; step++) {
          const here = Math.hypot(cx - x, cz - z);
          if (!headed && here >= 22) { hx = cx; hz = cz; headed = true; }
          if (here >= 40) break;
          let next = -1, best = here;
          const near = g.adj[cur];
          for (let i = 0; i < near.length; i += 3) {
            const w = near[i];
            if (w === prev) continue;
            const d = Math.hypot(g.n[w * 2] - x, g.n[w * 2 + 1] - z);
            if (d > best + 0.4) { best = d; next = w; }
          }
          if (next < 0) break;
          prev = cur;
          cur = next;
          cx = g.n[cur * 2]; cz = g.n[cur * 2 + 1];
        }
        if (!headed) { hx = cx; hz = cz; }
        const len = Math.hypot(cx - x, cz - z);
        if (len < 34) continue;
        const heading = headingOf({ x, z }, { x: hx, z: hz });
        if (outs.some((o) => Math.abs(angDelta(o.heading, heading)) < 28 || Math.hypot(o.x - cx, o.z - cz) < 16)) continue;
        outs.push({ heading, len, x: cx, z: cz });
      }
    }
    return outs;
  }
  let forkLast = null;
  // Развилка: две дороги уходят вперёд, а линия маршрута сама почти не поворачивает.
  function routeForks(key, pts) {
    if (forkLast && forkLast.key === key && forkLast.pts === pts) return forkLast.list;
    const g = buildGraph(key);
    const list = [];
    if (g && pts && pts.length > 2) {
      let total = 0;
      for (let i = 1; i < pts.length; i++) total += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
      // Упрощение оставляет длинные прямые без вершин, а развилка часто стоит посередине отрезка.
      for (let along = 12; along <= total - 12; along += 8) {
        const here = pointAlong(pts, along);
        const x = here.x, z = here.z;
        if (list.some((f) => Math.hypot(f.x - x, f.z - z) < 28)) continue;
        const branches = clusterExits(g, x, z);
        if (branches.length < 3) continue;
        const before = pointAlong(pts, Math.max(0, along - 22));
        const after = pointAlong(pts, along + 22);
        const hin = headingOf(before, here);
        const hout = headingOf(here, after);
        const back = (hin + 180) % 360;
        let arrive = 0, arriveD = 999;
        branches.forEach((b, idx) => {
          const d = Math.abs(angDelta(back, b.heading));
          if (d < arriveD) { arriveD = d; arrive = idx; }
        });
        if (arriveD > 55) continue;
        const forward = branches.filter((_, idx) => idx !== arrive);
        if (forward.length < 2) continue;
        let chosen = forward[0], chosenD = 999;
        for (const b of forward) {
          const d = Math.abs(angDelta(hout, b.heading));
          if (d < chosenD) { chosenD = d; chosen = b; }
        }
        if (chosenD > 40) continue;
        let straight = forward[0], straightD = 999;
        for (const b of forward) {
          const d = Math.abs(angDelta(hin, b.heading));
          if (d < straightD) { straightD = d; straight = b; }
        }
        const other = forward.some((b) => b !== chosen
          && Math.abs(angDelta(hin, b.heading)) <= 80
          && Math.abs(angDelta(chosen.heading, b.heading)) >= 32
          && Math.hypot(b.x - chosen.x, b.z - chosen.z) >= 12);
        if (!other) continue;
        const ang = angDelta(hin, chosen.heading);
        let text, dir, arrow;
        if (Math.abs(angDelta(straight.heading, chosen.heading)) < 25 && Math.abs(ang) < TURN_DEG) {
          text = 'Прямо'; dir = '↑'; arrow = 0;
        } else if (Math.abs(ang) >= TURN_DEG) {
          const right = ang > 0, mag = Math.abs(ang);
          text = mag >= 155 ? 'Развернитесь'
            : mag > 115 ? (right ? 'Резко направо' : 'Резко налево')
            : mag >= 70 ? (right ? 'Направо' : 'Налево')
            : (right ? 'Плавно направо' : 'Плавно налево');
          dir = right ? '→' : '←';
          arrow = ang;
        } else {
          const right = angDelta(straight.heading, chosen.heading) > 0;
          text = right ? 'Правее' : 'Левее';
          dir = right ? '→' : '←';
          arrow = right ? Math.max(28, Math.abs(ang)) : -Math.max(28, Math.abs(ang));
        }
        list.push({
          x, z, along,
          ang: arrow, dir, text,
        });
      }
    }
    forkLast = { key, pts, list };
    return list;
  }
  function nextTurn(pts, x, z, key) {
    const loc = locateOnRoute(pts, x, z);
    if (!loc) return null;
    let along = 0, turn = null;
    for (let i = 1; i < pts.length - 1; i++) {
      along += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
      if (along + 8 < loc.along) continue;
      const cand = turnAt(pts, i);
      if (!cand) continue;
      const dist = along - loc.along;
      if (dist < -12) continue;
      turn = { ...cand, dist: Math.max(0, dist), off: loc.off };
      break;
    }
    if (!key) return turn;
    let fork = null;
    for (const item of routeForks(key, pts)) {
      const dist = item.along - loc.along;
      if (dist < -12) continue;
      fork = { ...item, dist: Math.max(0, dist), off: loc.off };
      break;
    }
    if (!fork) return turn;
    if (!turn || fork.dist + 18 < turn.dist) return fork;
    return turn;
  }
  function pointAlong(pts, along) {
    let acc = 0;
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i], len = Math.hypot(b.x - a.x, b.z - a.z);
      if (len > 0 && acc + len >= along) {
        const t = Math.max(0, (along - acc) / len);
        return { x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t };
      }
      acc += len;
    }
    return pts[pts.length - 1];
  }
  // Игрок дольше двух секунд едет или смотрит против маршрута: пора развернуться.
  // Сверяем с точкой в 45 м впереди по линии: после пересчёта маршрут начинается коротким съездом вбок,
  // и направление одного этого отрезка ничего не говорит. Счёт времени пересчёт тоже переживает.
  function wrongWay(course, pts, x, z, now) {
    if (!course || course.target == null || !(course.facing || course.speed > 2.5)) return null;
    const loc = locateOnRoute(pts, x, z);
    if (!loc || loc.off > (course.wrongAt ? 90 : 35)) return null;
    const to = pointAlong(pts, loc.along + 45);
    const wrong = loc.total - loc.along >= 40
      && Math.abs(angDelta(course.target, headingOf({ x, z }, to))) >= 115
      && Math.abs(angDelta(course.target, loc.heading)) >= 75;
    if (!wrong) {
      // короткий сбой стрелки подсказку не сбрасывает
      if (course.wrongAt && now - course.wrongSeen > 600) course.wrongAt = 0;
      if (!course.wrongAt || now - course.wrongAt < 2000) return null;
    } else {
      course.wrongSeen = now;
      if (!course.wrongAt) course.wrongAt = now;
    }
    return now - course.wrongAt >= 2000 ? { ang: 180, text: 'Развернитесь', dist: 0, off: 0 } : null;
  }
  function createCourse() {
    return { shown: null, arrow: null, target: null, facing: false, wrongAt: 0, wrongSeen: 0, speed: 0, px: null, pz: null, pt: 0 };
  }
  // facing: heading прочитан по стрелке игрока в игре. Он верен всегда: на месте, задним ходом, против маршрута.
  function noteCourse(course, x, z, heading, now, routePts, facing) {
    if (course.px != null) {
      const dt = Math.max(0.05, (now - course.pt) / 1000);
      const inst = Math.hypot(x - course.px, z - course.pz) / dt;
      course.speed = course.speed ? course.speed * 0.65 + inst * 0.35 : inst;
    }
    course.px = x; course.pz = z; course.pt = now;
    let target = typeof heading === 'number' ? heading : null;
    course.facing = !!facing && target != null;
    if (course.facing) { course.target = target; return; }
    // Стрелку не видно, курс посчитан по пути. Линией маршрута его уточняем, но не разворачиваем.
    if (target != null && routePts && routePts.length > 1 && course.speed > 2) {
      const loc = locateOnRoute(routePts, x, z);
      if (loc && loc.off < 28 && Math.abs(angDelta(target, loc.heading)) < 60) target = loc.heading;
    }
    if (typeof target === 'number' && (course.speed > 2.2 || course.target == null)) course.target = target;
  }
  function stepCourse(course, dt) {
    if (course.target == null) return course;
    if (course.shown == null) {
      course.shown = course.arrow = course.target;
      return course;
    }
    const da = angDelta(course.arrow, course.target);
    course.arrow = (course.arrow + da * (1 - Math.exp(-dt / (course.facing ? 0.15 : 0.28))) + 360) % 360;
    if (course.speed < 2 && !course.facing) return course;
    const d = angDelta(course.shown, course.target);
    if (Math.abs(d) < 4.5) return course;
    course.shown = (course.shown + d * (1 - Math.exp(-dt / (course.facing ? 0.5 : 1.15))) + 360) % 360;
    return course;
  }

  function turnArrowSvg(ang) {
    const a = Number.isFinite(ang) ? ang : 0;
    const mag = Math.abs(a);
    const kind = mag >= 155 ? 'uturn' : mag > 115 ? 'sharp' : mag >= 70 ? 'turn' : mag >= 25 ? 'slight' : 'straight';
    const paths = {
      straight: 'M23 40 V14',
      slight: 'M17 40 V27 C17 16 24 13 32 11',
      turn: 'M16 40 V19 H33',
      sharp: 'M16 40 V25 L33 33',
      uturn: 'M15 40 V17 C15 8 31 8 31 17 V32',
    };
    const heads = {
      straight: '23,6 16,18 30,18',
      slight: '36,8 24,10 33,20',
      turn: '41,19 29,12 29,26',
      sharp: '38,36 27,29 34,24',
      uturn: '31,40 24,28 38,28',
    };
    const flip = a < 0 ? ' transform="translate(46 0) scale(-1 1)"' : '';
    return `<svg viewBox="0 0 46 46" width="46" height="46" aria-hidden="true"><g${flip} fill="none" stroke="#ff7a2f" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[kind]}"/></g><g${flip}><polygon points="${heads[kind]}" fill="#ff7a2f"/></g></svg>`;
  }

  window.DZ_ROUTER = {
    findRoute, findRouteOptions, fmtDist, fmtTime, loadSaved, saveRoute, CLS_COLOR,
    locateOnRoute, reachedNext, nextTurn, wrongWay, createCourse, noteCourse, stepCourse, TURN_DEG, turnArrowSvg,
  };
})();
