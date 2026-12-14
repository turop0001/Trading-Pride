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

export async function readJson(path, fallback, branch) {
  if (!process.env.GH_TOKEN) throw new Error('GH_TOKEN не задан в переменных окружения Vercel');
  const r = await fetch(`https://api.github.com/repos/${repo()}/contents/${path}${branch ? `?ref=${branch}` : ''}`, { headers: hdr(), cache: 'no-store' });
  if (r.status === 404) return { data: fallback, sha: null };
  if (!r.ok) throw await ghErr(r);
  const j = await r.json();
  return { data: JSON.parse(Buffer.from(j.content, j.encoding || 'base64').toString('utf-8')), sha: j.sha };
}

export async function writeJson(path, data, sha, message, branch, compact) {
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
  await mirror(path, branch, data, out && out.content && out.content.sha);
  return out;
}

// Большой файл (>1 МБ) Contents API отдаёт без content — читаем «сырым» + sha отдельно.
export async function readBig(path, fallback, branch) {
  const q = `https://api.github.com/repos/${repo()}/contents/${path}${branch ? `?ref=${branch}` : ''}`;
  const m = await fetch(q, { headers: { ...hdr(), Accept: 'application/vnd.github.object+json' }, cache: 'no-store' });
  if (m.status === 404) return { data: fallback, sha: null, missingRef: true };
  if (!m.ok) throw await ghErr(m);
  const meta = await m.json();
  const r = await fetch(q, { headers: { ...hdr(), Accept: 'application/vnd.github.raw' }, cache: 'no-store' });
  if (!r.ok) throw await ghErr(r);
  return { data: JSON.parse(await r.text()), sha: meta.sha };
}

export async function ensureBranch(branch) {
  const b = await fetch(`https://api.github.com/repos/${repo()}/git/ref/heads/${branch}`, { headers: hdr(), cache: 'no-store' });
  if (b.ok) return;
  const m = await fetch(`https://api.github.com/repos/${repo()}/git/ref/heads/main`, { headers: hdr(), cache: 'no-store' });
  const sha = (await m.json()).object.sha;
  await fetch(`https://api.github.com/repos/${repo()}/git/refs`, { method: 'POST', headers: { ...hdr(), 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: `refs/heads/${branch}`, sha }) });
}
