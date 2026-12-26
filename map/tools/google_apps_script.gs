// Вставить целиком в таблицу: Расширения → Apps Script, затем
// Развернуть → Управление развёртываниями → карандаш → Новая версия.
// Доступ веб-приложения: «Все».

function doGet(e) {
  const p = (e && e.parameter) || {};
  // Цены и исключения читаются без общей блокировки, чтобы не задерживать обмен координатами.
  if (p.prices === '1') return json_({ csv: sheetCsv_(797701535) });
  if (p.words === '1') return json_({ csv: sheetCsv_(20261223) });

  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    return handle_(e);
  } finally {
    lock.releaseLock();
  }
}

function json_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function sheetCsv_(gid) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheets = ss.getSheets();
  let sh = null;
  for (let i = 0; i < sheets.length; i++) {
    if (sheets[i].getSheetId() === gid) { sh = sheets[i]; break; }
  }
  if (!sh) return '';
  const rows = sh.getDataRange().getDisplayValues();
  return rows.map(function (line) {
    return line.map(function (cell) {
      const s = String(cell == null ? '' : cell);
      return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    }).join(',');
  }).join('\n');
}

function handle_(e) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const p = (e && e.parameter) || {};
  const now = Date.now();

  const cord = ss.getSheetByName('CORD') || ss.insertSheet('CORD');
  if (cord.getLastRow() === 0) cord.appendRow(['name', 'x', 'z', 'h', 'ts']);

  if (p.n && p.x !== undefined && p.z !== undefined && !p.ma && !p.md && !p.mw) {
    const name = String(p.n).slice(0, 20);
    const x = Number(p.x), z = Number(p.z), h = p.h !== undefined ? Number(p.h) : '';
    const rows = cord.getDataRange().getValues();
    let found = -1;
    for (let i = 1; i < rows.length; i++) {
      if (String(rows[i][0]) === name) { found = i + 1; break; }
    }
    if (found > 0) cord.getRange(found, 1, 1, 5).setValues([[name, x, z, h, now]]);
    else cord.appendRow([name, x, z, h, now]);
  }

  const fresh = cord.getDataRange().getValues();
  const players = [];
  const offline = [];
  for (let i = 1; i < fresh.length; i++) {
    const n = fresh[i][0], x = fresh[i][1], z = fresh[i][2], h = fresh[i][3], ts = fresh[i][4];
    const px = Number(x), pz = Number(z);
    if (!n || !isFinite(px) || !isFinite(pz)) continue;
    const row = { n: String(n), x: px, z: pz, h: h === '' ? null : Number(h), ts: Number(ts) || 0 };
    if (now - row.ts > 90000) offline.push(row);
    else players.push(row);
  }

  const marksSh = marksSheet_(ss);
  const owner = String(p.n || '').slice(0, 20);
  if (p.ma === '1' && owner && p.id) upsertMark_(marksSh, owner, p, now);
  if (p.md === '1' && owner && p.id) deleteMark_(marksSh, owner, String(p.id));
  if (p.mw === '1' && owner && p.map) wipeMarks_(marksSh, owner, String(p.map).slice(0, 24));

  return json_({ players: players, offline: offline, marks: readMarks_(marksSh) });
}

function marksSheet_(ss) {
  const sh = ss.getSheetByName('Метки') || ss.insertSheet('Метки');
  if (sh.getLastRow() === 0) {
    sh.appendRow(['id', 'owner', 'map', 'x', 'z', 'name', 'note', 'icon', 'color', 'updated']);
  }
  return sh;
}

function clean_(value, max) {
  return String(value == null ? '' : value).replace(/[\r\n]+/g, ' ').slice(0, max);
}

function upsertMark_(sh, owner, p, now) {
  const id = clean_(p.id, 24);
  if (!id) return;
  const row = [
    id,
    owner,
    clean_(p.map, 24),
    Number(p.x),
    Number(p.z),
    clean_(p.nm, 40),
    clean_(p.nt, 160),
    clean_(p.ic, 8) || '⭐',
    clean_(p.cl, 16),
    now,
  ];
  const rows = sh.getDataRange().getValues();
  for (let i = 1; i < rows.length; i++) {
    if (String(rows[i][0]) === id && String(rows[i][1]) === owner) {
      sh.getRange(i + 1, 1, 1, 10).setValues([row]);
      return;
    }
  }
  sh.appendRow(row);
}

function deleteMark_(sh, owner, id) {
  const rows = sh.getDataRange().getValues();
  for (let i = rows.length - 1; i >= 1; i--) {
    if (String(rows[i][0]) === id && String(rows[i][1]) === owner) sh.deleteRow(i + 1);
  }
}

function wipeMarks_(sh, owner, map) {
  const rows = sh.getDataRange().getValues();
  for (let i = rows.length - 1; i >= 1; i--) {
    if (String(rows[i][1]) === owner && String(rows[i][2]) === map) sh.deleteRow(i + 1);
  }
}

function readMarks_(sh) {
  const rows = sh.getDataRange().getValues();
  const out = [];
  for (let i = 1; i < rows.length; i++) {
    const id = rows[i][0], owner = rows[i][1], map = rows[i][2];
    const x = Number(rows[i][3]), z = Number(rows[i][4]);
    if (!id || !owner || !isFinite(x) || !isFinite(z)) continue;
    out.push({
      id: String(id),
      owner: String(owner),
      map: String(map),
      x: x,
      z: z,
      name: String(rows[i][5] || ''),
      note: String(rows[i][6] || ''),
      icon: String(rows[i][7] || '⭐'),
      color: String(rows[i][8] || ''),
      updated: Number(rows[i][9]) || 0,
    });
  }
  return out;
}
