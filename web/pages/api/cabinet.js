// Кабинет трейдера: состояние (счета, сделки, выплаты) в feed/cabinet.json и данные советника CabinetSync в feed/cabinet_ea.json (ветка feed — деплой от неё отключён).
// GET -> {rev, state, ea}; POST {state, base} -> {ok, rev} | {conflict, rev, state}; POST ?part=ea {login, ...} — приём от советника.
import { readBig, writeJson, ensureBranch } from '../../lib/gh';
import { who, mutate, loadUsers } from '../../lib/users';
import { onEa } from '../../lib/me';
import { onEaMember } from '../../lib/pbot';
import { notifyWork, adminTok, tgA } from '../../lib/work';
/* ошибки хранилища кабинета -> рабочая группа, тема «Система», не чаще раза в 30 минут на экземпляр */
let lastAlert = 0;
/* короткий кэш чтений (15 с): меньше запросов к GitHub при частых опросах кабинета и приёме от советника */
const RC = {};
async function curC(path) { const h = RC[path]; if (h && Date.now() - h.t < 15000) return h.v; const v = await cur(path); RC[path] = { t: Date.now(), v }; return v; }
async function alertSys(msg) {
  if (Date.now() - lastAlert < (/rate limit/i.test(msg) ? 12 : 3) * 3600 * 1000) return; lastAlert = Date.now();
  const text = '⚠️ Кабинет: ' + msg + '\nДанные в GitHub целы, участники видят последнюю сохранённую копию. Повтор идёт автоматически.';
  try { const r = await notifyWork('system', text); if (!r.ok && adminTok() && process.env.CP_OWNER_ID) await tgA('sendMessage', { chat_id: process.env.CP_OWNER_ID, text }); } catch (e) { /* без шума */ }
}
/* приём от советника: без изменений в сделках/ордерах и моложе 300 с — GitHub не трогаем (экономия лимита; кабинет считает связь живой до 600 с) */
const EAL = {};
const eaSig = (b) => JSON.stringify([Math.floor((+b.equity || 0) / (+b.balance || 1) * 100), (b.trades || []).length, ((b.trades || []).slice(-1)[0] || {}).tc || 0, (b.open || []).map(t => [t.pos, t.sl, t.tp]), (b.orders || []).map(t => [t.pos, t.price])]);
const P_STATE = 'feed/cabinet.json', P_EA = 'feed/cabinet_ea.json', BR = 'feed';
export const config = { api: { bodyParser: { sizeLimit: '4mb' } } };

async function cur(path) {
  try { return await readBig(path, null, BR); }
  catch (e) { await ensureBranch(BR); return readBig(path, null, BR); }
}

async function writeRetry(path, build, msg) {
  let again = false;   // 23.12.2026: был сбой GitHub 5xx; запись могла и пройти, поэтому build получает признак повтора
  for (let a = 0; a < 4; a++) {
    const { data, sha } = await cur(path);
    const r = build(data, again);
    if (r.stop) return r.stop;
    try { await writeJson(path, r.data, sha, msg, BR, true); delete RC[path]; return { ok: true, rev: r.data.rev }; }
    catch (e) { if (e.status === 409 || e.status === 422) continue; if (e.status >= 500 && a < 3) { again = true; await new Promise(f => setTimeout(f, 500 * (a + 1))); continue; } await alertSys(e.status === 403 ? 'GitHub отказал в записи (403: лимит запросов или права токена)' : 'не удалось записать в GitHub: ' + String(e.message)); return { ok: false, error: e.status === 403 ? 'нет права записи у GH_TOKEN' : String(e.message) }; }
  }
  return { ok: false, error: 'конфликт записи' };
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const w = await who(req, { ea: req.query.part === 'ea' });
  if (!w) { res.status(401).json({ error: 'нет доступа' }); return; }
  const SP = w.owner ? P_STATE : `feed/u/${w.uid}.json`;   // участник — своё состояние
  try {
    if (req.method === 'GET') {
      const [s, e] = await Promise.all([curC(SP).catch(() => ({ data: null })), curC(P_EA)]);
      let ea = e.data || { byLogin: {} };
      if (!w.owner) { const by = {}; for (const [l, r] of Object.entries(ea.byLogin || {})) if (r && r.by === w.uid) by[l] = r; ea = { byLogin: by }; }
      res.status(200).json({ rev: s.data ? s.data.rev : 0, state: s.data ? s.data.state : null, ea });
      return;
    }
    if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
    const body = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    if (req.query.part === 'ea') {
      const login = String(body.login || '').replace(/\D/g, '');
      if (!login) { res.status(400).json({ ok: false, error: 'нет login' }); return; }
      if (!w.owner) {   // участник: логин закрепляется за ним, чужие записи не трогаем
        const { d } = await loadUsers(true);
        const own = d.logins[login];
        if (own && own !== w.uid) { res.status(403).json({ ok: false, error: 'этот логин MT5 уже подключён другим участником' }); return; }
        const ex = (await curC(P_EA)).data;
        const old = ex && ex.byLogin && ex.byLogin[login];
        if (old && old.by !== w.uid) { res.status(403).json({ ok: false, error: 'этот логин MT5 занят' }); return; }
        if (!own) { const r0 = await mutate((x) => { if (x.logins[login] && x.logins[login] !== w.uid) return { error: 'занят' }; x.logins[login] = w.uid; if (x.users[w.uid]) (x.users[w.uid].lg = x.users[w.uid].lg || {})[login] = 1; return { ok: true }; }, 'users: claim ' + login); if (r0.error) { res.status(403).json({ ok: false, error: r0.error }); return; } }
      }
      const sig = eaSig(body), lk = login + (w.owner ? '' : ':' + w.uid), la = EAL[lk];
      if (la && la.sig === sig && Date.now() - la.t < 300000) { res.status(200).json({ ok: true, skipped: true }); return; }
      const rec = {
        ...(w.owner ? {} : { by: w.uid }),
        ver: +body.ver || 100,
        orders: (Array.isArray(body.orders) ? body.orders : []).slice(0, 100).map(t => ({
          pos: String(t.pos), sym: String(t.sym || '').replace(/[.#].*$/, '').toUpperCase(), kind: String(t.kind || '').slice(0, 12),
          lot: +t.lot || 0, price: +t.price || 0, sl: +t.sl || 0, tp: +t.tp || 0, magic: +t.magic || 0,
        })),
        open: (Array.isArray(body.open) ? body.open : []).slice(0, 200).map(t => ({
          pos: String(t.pos), sym: String(t.sym || '').replace(/[.#].*$/, '').toUpperCase(), side: t.side === 'sell' ? 'sell' : 'buy',
          lot: +t.lot || 0, open: +t.open || 0, cur: +t.cur || 0, sl: +t.sl || 0, tp: +t.tp || 0, to: +t.to || 0,
          profit: +t.profit || 0, comm: +t.comm || 0, swap: +t.swap || 0, magic: +t.magic || 0, comment: String(t.comment || '').slice(0, 40),
        })),
        ts: Math.floor(Date.now() / 1000), server: String(body.server || ''), company: String(body.company || ''), cur: String(body.currency || ''),
        bal: Number(body.balance), eq: Number(body.equity),
        trades: (Array.isArray(body.trades) ? body.trades : []).slice(-3000).map(t => ({
          pos: String(t.pos), sym: String(t.sym || '').replace(/[.#].*$/, '').toUpperCase(), side: t.side === 'sell' ? 'sell' : 'buy',
          lot: +t.lot || 0, open: +t.open || 0, close: +t.close || 0, sl: +t.sl || 0, tp: +t.tp || 0,
          to: +t.to || 0, tc: +t.tc || 0, profit: +t.profit || 0, comm: +t.comm || 0, swap: +t.swap || 0, magic: +t.magic || 0, comment: String(t.comment || '').slice(0, 40),
        })),
      };
      let prev = null;
      const r = await writeRetry(P_EA, (d, again) => { const x = d || { byLogin: {} }; x.byLogin = x.byLogin || {}; if (!again) prev = x.byLogin[login] || null; x.byLogin[login] = rec; x.rev = (x.rev || 0) + 1; return { data: x }; }, 'cabinet: ea ' + login);
      if (r.ok && prev && w.owner) { try { await onEa(login, prev, rec); } catch (e) { console.error('me hook', String(e.message || e)); } }
      if (r.ok && prev && !w.owner) { try { await onEaMember(w.uid, login, prev, rec); } catch (e) { console.error('member hook', String(e.message || e)); } }
      if (r.ok) EAL[lk] = { t: Date.now(), sig };
      res.status(200).json(r.ok ? { ok: true } : r);
      return;
    }
    const { state, base, force } = body;
    if (!state || typeof state !== 'object' || !Array.isArray(state.accounts)) { res.status(400).json({ error: 'bad state' }); return; }
    const r = await writeRetry(SP, (d, again) => {
      const rev = d ? d.rev : 0;
      if (again && d && JSON.stringify(d.state) === JSON.stringify(state)) return { stop: { ok: true, rev } };   // прошлая попытка всё же записалась
      if (!force && d && (base || 0) !== rev) return { stop: { conflict: true, rev, state: d.state } };
      return { data: { rev: rev + 1, ts: Date.now(), state } };
    }, w.owner ? 'cabinet: sync' : 'cabinet: sync ' + w.uid);
    res.status(200).json(r);
  } catch (e) { await alertSys(String(e.message || e)); res.status(200).json({ ok: false, error: String(e.message || e) }); }
}
