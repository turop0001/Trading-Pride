// Чтение и запись JSON-файлов в GitHub-репозитории через Contents API (токен GH_TOKEN из Vercel).
const repo = () => process.env.GH_REPO || 'turop0001/Trading-Pride';
const hdr = () => ({
  Authorization: `Bearer ${process.env.GH_TOKEN}`,
  Accept: 'application/vnd.github+json',
  'X-GitHub-Api-Version': '2022-11-28',
});

// Ошибка GitHub с причиной (текст ответа и остаток лимита запросов), чтобы в алерте было видно, что именно не так.
async function ghErr(r) {
  let t = ''; try { const j = await r.clone().json(); t = j.message || ''; } catch (e) { /* без тела */ }
  const rem = r.headers.get('x-ratelimit-remaining');
  const e = new Error(`GitHub API ${r.status}${t ? ': ' + String(t).slice(0, 90) : ''}${rem != null ? ' (осталось запросов ' + rem + ')' : ''}`);
  e.status = r.status; return e;
}

// 16.12.2026: «горячие» файлы кабинета (состояние, данные советника, участники, конфиг личного бота) живут в Supabase (таблица gh_mirror):
// чтение и запись идут туда, лимит GitHub их не касается. В GitHub уходит резервная копия не чаще раза в 5 минут (её читают скрипты Actions).
// Конкурентная запись — по sha-токену (PATCH ... sha=eq.старый); при конфликте status 409, вызывающий код повторяет, как и с GitHub.
// Если Supabase не настроен (KV_MIRROR!=1 / нет ключей) или не отвечает — всё работает через GitHub, как раньше.
const HOT = /^(feed\/(cabinet|cabinet_ea|users)\.json|feed\/u\/[^/]+\.json|me\/bot\.json)$/;
const sbOn = () => process.env.KV_MIRROR === '1' && process.env.SUPABASE_URL && process.env.SUPABASE_SERVICE_ROLE_KEY;
const sbH = (x) => { const k = process.env.SUPABASE_SERVICE_ROLE_KEY; return { apikey: k, Authorization: `Bearer ${k}`, 'Content-Type': 'application/json', ...(x || {}) }; };
const sbQ = (path, branch) => `${process.env.SUPABASE_URL}/rest/v1/gh_mirror?branch=eq.${encodeURIComponent(branch || '')}&path=eq.${encodeURIComponent(path)}`;
async function sbFetch(url, opt) { const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 4000); try { return await fetch(url, { ...opt, signal: ctl.signal, cache: 'no-store' }); } finally { clearTimeout(t); } }
const hot = (path) => HOT.test(path) && sbOn();
const GB = {}; // когда в последний раз писали резервную копию в GitHub (на экземпляр)

async function sbRead(path, branch) {
  try {
    const r = await sbFetch(sbQ(path, branch) + '&select=data,sha', { headers: sbH() });
    if (!r.ok) return undefined;
    const a = await r.json();
    return a && a[0] ? { data: a[0].data, sha: a[0].sha || 'sb' } : null; // null — строки нет (первый запуск), undefined — Supabase недоступен
  } catch (e) { return undefined; }
}
async function sbSeed(path, branch, data, sha) {
  try { await sbFetch(`${process.env.SUPABASE_URL}/rest/v1/gh_mirror?on_conflict=branch,path`, { method: 'POST', headers: sbH({ Prefer: 'resolution=ignore-duplicates,return=minimal' }), body: JSON.stringify({ branch: branch || '', path, data, sha: sha || 'sb', updated_at: new Date().toISOString() }) }); } catch (e) { /* не критично */ }
}
async function ghBackup(path, data, message, branch, compact) {
  const k = gkey(path, branch);
  if (GB[k] && Date.now() - GB[k] < 300000) return;
  GB[k] = Date.now();
  try {
    const q = `https://api.github.com/repos/${repo()}/contents/${path}${branch ? `?ref=${branch}` : ''}`;
    const g = await fetch(q, { headers: hdr(), cache: 'no-store' });
    const sha = g.ok ? (await g.json()).sha : null;
    if (!g.ok && g.status !== 404) return;
    await fetch(`https://api.github.com/repos/${repo()}/contents/${path}`, { method: 'PUT', headers: { ...hdr(), 'Content-Type': 'application/json' }, body: JSON.stringify({ message: message + ' (копия)', content: Buffer.from(compact ? JSON.stringify(data) : JSON.stringify(data, null, 2), 'utf-8').toString('base64'), ...(sha ? { sha } : {}), ...(branch ? { branch } : {}) }) });
  } catch (e) { /* резерв не критичен */ }
}

// Этап 1 переноса на Supabase: после успешной записи в GitHub копия файла кладётся в таблицу gh_mirror.
// Включается переменной Vercel KV_MIRROR=1 (нужны SUPABASE_URL и SUPABASE_SERVICE_ROLE_KEY); любая ошибка зеркала молча игнорируется и работу не ломает.
async function mirror(path, branch, data, sha) {
  if (process.env.KV_MIRROR !== '1' || !process.env.SUPABASE_URL || !process.env.SUPABASE_SERVICE_ROLE_KEY) return;
  try {
    const k = process.env.SUPABASE_SERVICE_ROLE_KEY, ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 2500);
    await fetch(`${process.env.SUPABASE_URL}/rest/v1/gh_mirror?on_conflict=branch,path`, {
      method: 'POST', signal: ctl.signal,
      headers: { apikey: k, Authorization: `Bearer ${k}`, 'Content-Type': 'application/json', Prefer: 'resolution=merge-duplicates,return=minimal' },
      body: JSON.stringify({ branch: branch || '', path, data, sha: sha || null, updated_at: new Date().toISOString() }),
    });
    clearTimeout(t);
  } catch (e) { /* зеркало не критично */ }
}

// 16.12.2026: экономия лимита GitHub (5000/ч на токен). Условные запросы (If-None-Match) с ответом 304 лимит не тратят;
// копия файла хранится в памяти экземпляра. При ошибке лимита/500 отдаём последнюю сохранённую копию, а не падаем.
const GC = {};
const gkey = (path, branch) => (branch || '') + ':' + path;
const hit = (c) => ({ data: JSON.parse(c.str), sha: c.sha }); // копия, чтобы правки вызывающего не портили кэш
const stale = (e) => e && (e.status === 403 || e.status === 429 || e.status >= 500);

export async function readJson(path, fallback, branch) {
  if (hot(path)) { const x = await sbRead(path, branch); if (x) return x; const g = await readJsonGh(path, fallback, branch); if (x === null && g.sha) await sbSeed(path, branch, g.data, g.sha); return g; }
  return readJsonGh(path, fallback, branch);
}
async function readJsonGh(path, fallback, branch) {
  if (!process.env.GH_TOKEN) throw new Error('GH_TOKEN не задан в переменных окружения Vercel');
  const k = gkey(path, branch), c = GC[k];
  let r;
  try {
    r = await fetch(`https://api.github.com/repos/${repo()}/contents/${path}${branch ? `?ref=${branch}` : ''}`, { headers: { ...hdr(), ...(c && c.etag ? { 'If-None-Match': c.etag } : {}) }, cache: 'no-store' });
  } catch (e) { if (c) return hit(c); throw e; }
  if (r.status === 304 && c) return hit(c);
  if (r.status === 404) return { data: fallback, sha: null };
  if (!r.ok) { const e = await ghErr(r); if (c && stale(e)) return hit(c); throw e; }
  const j = await r.json();
  const data = JSON.parse(Buffer.from(j.content, j.encoding || 'base64').toString('utf-8'));
  GC[k] = { etag: r.headers.get('etag'), str: JSON.stringify(data), sha: j.sha };
  return { data, sha: j.sha };
}

export async function writeJson(path, data, sha, message, branch, compact) {
  if (hot(path)) {
    const ns = Math.random().toString(36).slice(2) + Date.now().toString(36);
    const row = { branch: branch || '', path, data, sha: ns, updated_at: new Date().toISOString() };
    let ok = false, conflict = false;
    try {
      const r = sha
        ? await sbFetch(sbQ(path, branch) + `&sha=eq.${encodeURIComponent(sha)}`, { method: 'PATCH', headers: sbH({ Prefer: 'return=representation' }), body: JSON.stringify({ data, sha: ns, updated_at: row.updated_at }) })
        : await sbFetch(`${process.env.SUPABASE_URL}/rest/v1/gh_mirror?on_conflict=branch,path`, { method: 'POST', headers: sbH({ Prefer: 'resolution=merge-duplicates,return=representation' }), body: JSON.stringify(row) });
      if (r.ok) { const a = await r.json(); if (a && a.length) ok = true; else conflict = true; }
    } catch (e) { /* упадём на GitHub */ }
    if (conflict) { const e = new Error('конфликт записи (Supabase)'); e.status = 409; throw e; }
    if (ok) { await ghBackup(path, data, message, branch, compact); return { content: { sha: ns } }; }
    // Supabase недоступен: пишем в GitHub, как раньше (sha тут может быть токеном Supabase — тогда читаем актуальный из GitHub)
    if (sha && !/^[0-9a-f]{40}$/.test(String(sha))) { const g = await readJsonGh(path, null, branch).catch(() => ({ sha: null })); sha = g.sha; }
  }
  const body = {
    message,
    content: Buffer.from(compact ? JSON.stringify(data) : JSON.stringify(data, null, 2), 'utf-8').toString('base64'),
    ...(sha ? { sha } : {}),
    ...(branch ? { branch } : {}),
  };
  const r = await fetch(`https://api.github.com/repos/${repo()}/contents/${path}`, {
    method: 'PUT', headers: { ...hdr(), 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!r.ok) throw await ghErr(r);
  const out = await r.json();
  GC[gkey(path, branch)] = { etag: null, str: JSON.stringify(data), sha: out && out.content && out.content.sha };
  await mirror(path, branch, data, out && out.content && out.content.sha);
  return out;
}

// Большой файл (>1 МБ) Contents API отдаёт без content — читаем «сырым» + sha отдельно.
export async function readBig(path, fallback, branch) {
  if (hot(path)) { const x = await sbRead(path, branch); if (x) return x; const g = await readBigGh(path, fallback, branch); if (x === null && g.sha) await sbSeed(path, branch, g.data, g.sha); return g; }
  return readBigGh(path, fallback, branch);
}
async function readBigGh(path, fallback, branch) {
  const q = `https://api.github.com/repos/${repo()}/contents/${path}${branch ? `?ref=${branch}` : ''}`;
  const k = gkey(path, branch), c = GC[k];
  let m;
  try {
    m = await fetch(q, { headers: { ...hdr(), Accept: 'application/vnd.github.object+json', ...(c && c.etag ? { 'If-None-Match': c.etag } : {}) }, cache: 'no-store' });
  } catch (e) { if (c) return hit(c); throw e; }
  if (m.status === 304 && c) return hit(c);
  if (m.status === 404) return { data: fallback, sha: null, missingRef: true };
  if (!m.ok) { const e = await ghErr(m); if (c && stale(e)) return hit(c); throw e; }
  const meta = await m.json();
  const etag = m.headers.get('etag');
  let data;
  if (meta.content && meta.encoding === 'base64') data = JSON.parse(Buffer.from(meta.content, 'base64').toString('utf-8')); // файл до 1 МБ: один запрос вместо двух
  else {
    const r = await fetch(q, { headers: { ...hdr(), Accept: 'application/vnd.github.raw' }, cache: 'no-store' });
    if (!r.ok) { const e = await ghErr(r); if (c && stale(e)) return hit(c); throw e; }
    data = JSON.parse(await r.text());
  }
  GC[k] = { etag, str: JSON.stringify(data), sha: meta.sha };
  return { data, sha: meta.sha };
}

export async function ensureBranch(branch) {
  const b = await fetch(`https://api.github.com/repos/${repo()}/git/ref/heads/${branch}`, { headers: hdr(), cache: 'no-store' });
  if (b.ok) return;
  const m = await fetch(`https://api.github.com/repos/${repo()}/git/ref/heads/main`, { headers: hdr(), cache: 'no-store' });
  const sha = (await m.json()).object.sha;
  await fetch(`https://api.github.com/repos/${repo()}/git/refs`, { method: 'POST', headers: { ...hdr(), 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: `refs/heads/${branch}`, sha }) });
}
