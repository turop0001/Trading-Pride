// 24.12.2026: сбои на сервере → тема «Система» в «TP | Рабочая». Вызывается из /api/linkwatch (Vercel Cron, раз в 10 минут).
//  1) любой упавший запуск GitHub Actions (посты, публикация, отчёты, сигналы, скрины сделок);
//  2) расчёт сигналов золота/RNG/SMT/WAVE не обновлялся больше 40 минут в будни.
// Память: users.json, d.errs = { <id workflow>: { id: последний учтённый запуск, ts: когда сообщили }, sig: { ts } }.
import { readJson } from './gh';
import { loadUsers, mutate } from './users';
import { say, clock } from './link';

const repo = () => process.env.GH_REPO || 'turop0001/Trading-Pride';
const api = async (p) => {
  const r = await fetch(`https://api.github.com/repos/${repo()}/${p}`, { headers: { Authorization: `Bearer ${process.env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' }, cache: 'no-store' });
  if (!r.ok) throw new Error('GitHub API ' + r.status); return r.json();
};
const HOLD = 3 * 3600e3, BACK = 30 * 3600e3, STALE = 40 * 60e3;   // об одном и том же не чаще раза в 3 часа; смотрим запуски за 30 часов

async function runs(now) {
  const from = encodeURIComponent('>=' + new Date(now - BACK).toISOString().slice(0, 19) + 'Z');
  const a = await Promise.all(['failure', 'timed_out', 'startup_failure'].map((s) => api(`actions/runs?status=${s}&created=${from}&per_page=50`)));
  return a.flatMap((x) => x.workflow_runs || []);
}
// где упало и прошёл ли потом повторный запуск
async function detail(g) {
  let step = '', okAfter = false;
  try { const j = await api(`actions/runs/${g.last.id}/jobs?per_page=10`); for (const x of j.jobs || []) { const s = (x.steps || []).find((y) => y.conclusion === 'failure' || y.conclusion === 'timed_out'); if (s) { step = s.name; break; } } } catch (e) { /* без шага */ }
  try { const j = await api(`actions/workflows/${g.wf}/runs?status=success&per_page=1`); const s = (j.workflow_runs || [])[0]; okAfter = !!s && s.id > g.last.id; } catch (e) { /* неизвестно */ }
  return { ...g, step, okAfter };
}
const wfText = (g) => `⚠️ Сбой на сервере: ${g.name}\n\n• ${clock(Date.parse(g.last.updated_at) / 1000)}${g.n > 1 ? ' · сбоев: ' + g.n : ''}${g.step ? '\n• шаг: ' + g.step : ''}\n• ${g.okAfter ? 'следующий запуск прошёл успешно, делать ничего не нужно' : 'успешного запуска после сбоя пока не было'}\n\n${g.last.html_url}`;

export async function checkErrors() {
  if (!process.env.GH_TOKEN) return { off: 'no token' };
  const now = Date.now(), out = { ok: true, sent: 0 };
  const seen = (await loadUsers(true)).d.errs || {};
  const by = {};
  for (const r of await runs(now)) {
    const s = seen[r.workflow_id]; if (s && r.id <= s.id) continue;
    const g = by[r.workflow_id] = by[r.workflow_id] || { wf: r.workflow_id, name: r.name, n: 0, last: r };
    g.n++; if (r.id > g.last.id) g.last = r;
  }
  const fresh = Object.values(by).filter((g) => !(seen[g.wf] && now - seen[g.wf].ts < HOLD));
  const { data: rg } = await readJson('state/rg_state.json', null, 'rg');
  const chk = rg && rg.checked ? rg.checked * 1000 : 0, D = new Date(now), wd = D.getUTCDay(), h = D.getUTCHours();
  const work = wd >= 1 && wd <= 5 && !(wd === 1 && h < 1) && !(wd === 5 && h >= 22);   // расчёт идёт только в будни
  const stale = work && chk && now - chk > STALE && !seen.sig, back = seen.sig && chk && now - chk < STALE;
  if (!fresh.length && !stale && !back) return out;
  const msgs = [];
  for (const g of fresh) msgs.push([String(g.wf), wfText(await detail(g))]);
  if (stale) msgs.push(['sig', `⚠️ Расчёт сигналов остановился\n\n• последнее обновление: ${clock(chk / 1000)}\n• золото, RNG, SMT, WAVE и JPY: новые сигналы в Telegram не приходят\n\nСоветники в MT5 работают отдельно, их это не касается.`]);
  const put = (fn) => mutate((d) => { d.errs = d.errs || {}; fn(d.errs); return { ok: true }; }, 'users: errs');
  const was = JSON.parse(JSON.stringify(seen));
  const r = await put((e) => { fresh.forEach((g) => { e[g.wf] = { id: g.last.id, ts: now }; }); if (stale) e.sig = { ts: chk }; if (back) delete e.sig; });   // отметка до отправки: без двойных сообщений
  if (r.error) return { ok: false, why: r.error };
  const bad = [];
  for (const [k, t] of msgs) { if ((await say(t)).ok) out.sent++; else bad.push(k); }
  if (back) await say('✅ Расчёт сигналов снова работает');
  if (bad.length) await put((e) => bad.forEach((k) => { if (was[k]) e[k] = was[k]; else delete e[k]; }));   // не доставлено: повторим через 10 минут
  return out;
}
