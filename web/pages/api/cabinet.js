// Кабинет трейдера: состояние (счета, сделки, выплаты) в feed/cabinet.json и данные советника CabinetSync в feed/cabinet_ea.json (ветка feed — деплой от неё отключён).
// GET -> {rev, state, ea}; POST {state, base} -> {ok, rev} | {conflict, rev, state}; POST ?part=ea {login, ...} — приём от советника.
import { readBig, writeJson, ensureBranch } from '../../lib/gh';
import { keyOk } from '../../lib/auth';
import { onEa } from '../../lib/me';
const P_STATE = 'feed/cabinet.json', P_EA = 'feed/cabinet_ea.json', BR = 'feed';
export const config = { api: { bodyParser: { sizeLimit: '4mb' } } };

async function cur(path) {
  try { return await readBig(path, null, BR); }
  catch (e) { await ensureBranch(BR); return readBig(path, null, BR); }
}

async function writeRetry(path, build, msg) {
  for (let a = 0; a < 4; a++) {
    const { data, sha } = await cur(path);
    const r = build(data);
    if (r.stop) return r.stop;
    try { await writeJson(path, r.data, sha, msg, BR, true); return { ok: true, rev: r.data.rev }; }
    catch (e) { if (e.status === 409 || e.status === 422) continue; return { ok: false, error: e.status === 403 ? 'нет права записи у GH_TOKEN' : String(e.message) }; }
  }
  return { ok: false, error: 'конфликт записи' };
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (!keyOk(req)) { res.status(401).json({ error: 'нет доступа' }); return; }
  try {
    if (req.method === 'GET') {
      const [s, e] = await Promise.all([cur(P_STATE), cur(P_EA)]);
      res.status(200).json({ rev: s.data ? s.data.rev : 0, state: s.data ? s.data.state : null, ea: e.data || { byLogin: {} } });
      return;
    }
    if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
    const body = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    if (req.query.part === 'ea') {
      const login = String(body.login || '').replace(/\D/g, '');
      if (!login) { res.status(400).json({ ok: false, error: 'нет login' }); return; }
      const rec = {
        ts: Math.floor(Date.now() / 1000), server: String(body.server || ''), company: String(body.company || ''), cur: String(body.currency || ''),
        bal: Number(body.balance), eq: Number(body.equity),
        trades: (Array.isArray(body.trades) ? body.trades : []).slice(-3000).map(t => ({
          pos: String(t.pos), sym: String(t.sym || '').replace(/[.#].*$/, '').toUpperCase(), side: t.side === 'sell' ? 'sell' : 'buy',
          lot: +t.lot || 0, open: +t.open || 0, close: +t.close || 0, sl: +t.sl || 0, tp: +t.tp || 0,
          to: +t.to || 0, tc: +t.tc || 0, profit: +t.profit || 0, comm: +t.comm || 0, swap: +t.swap || 0, magic: +t.magic || 0, comment: String(t.comment || '').slice(0, 40),
        })),
      };
      let prev = null;
      const r = await writeRetry(P_EA, (d) => { const x = d || { byLogin: {} }; x.byLogin = x.byLogin || {}; prev = x.byLogin[login] || null; x.byLogin[login] = rec; x.rev = (x.rev || 0) + 1; return { data: x }; }, 'cabinet: ea ' + login);
      if (r.ok && prev) { try { await onEa(login, prev, rec); } catch (e) { console.error('me hook', String(e.message || e)); } }
      res.status(200).json(r.ok ? { ok: true } : r);
      return;
    }
    const { state, base, force } = body;
    if (!state || typeof state !== 'object' || !Array.isArray(state.accounts)) { res.status(400).json({ error: 'bad state' }); return; }
    const r = await writeRetry(P_STATE, (d) => {
      const rev = d ? d.rev : 0;
      if (!force && d && (base || 0) !== rev) return { stop: { conflict: true, rev, state: d.state } };
      return { data: { rev: rev + 1, ts: Date.now(), state } };
    }, 'cabinet: sync');
    res.status(200).json(r);
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e) }); }
}
