// API моста MT5 (советник PultClient): POST JSON {key,type:'snapshot'|'deals',...}. Только приём данных, команд торговли не отдаёт.
const crypto = require('crypto');
const db = require('../../../lib/club/db');
const { evaluate, MODE_TEXT, NOTE } = require('../../../lib/club/guard');
const { moduleOf } = require('../../../lib/club/rules');
const { send } = require('../../../lib/club/tg');

const sha = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');
const num = (v) => (v === null || v === undefined || v === '' || !isFinite(Number(v)) ? null : Number(v));
const iso = (t, off) => new Date((Number(t) - (off || 0)) * 1000).toISOString();

async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') return res.status(405).json({ ok: false, error: 'POST' });
  try {
    const b = req.body || {};
    if (typeof b.key !== 'string' || b.key.length < 16 || b.key.length > 128) return res.status(401).json({ ok: false, error: 'key' });
    const accs = await db.select('accounts', { bridge_key_hash: 'eq.' + sha(b.key), select: '*', limit: 1 });
    const acc = accs && accs[0];
    if (!acc || acc.status === 'closed') return res.status(401).json({ ok: false, error: 'key' });
    const login = num(b.login);
    if (acc.mt5_login && login && Number(acc.mt5_login) !== login) return res.status(403).json({ ok: false, error: 'key bound to another MT5 account' });
    const off = num(b.srv_off) || 0;

    const patch = { bridge_last_seen: new Date().toISOString() };
    if (!acc.mt5_login && login) { patch.mt5_login = login; patch.mt5_server = String(b.server || '').slice(0, 80); }
    await db.update('accounts', { id: 'eq.' + acc.id }, patch);

    if (b.type === 'snapshot') {
      const bal = num(b.balance), eq = num(b.equity);
      if (bal === null || eq === null) return res.status(400).json({ ok: false, error: 'balance' });
      await db.insert('balance_snapshots', [{ account_id: acc.id, ts: new Date().toISOString(), balance: bal, equity: eq, margin_free: num(b.margin_free) }]);
      const sts = await db.select('guard_state', { account_id: 'eq.' + acc.id, select: '*', limit: 1 });
      const prev = sts && sts[0];
      const next = evaluate(acc, prev, { balance: bal, equity: eq }, off);
      await db.insert('guard_state', [Object.assign({ account_id: acc.id }, next)], { onConflict: 'account_id', merge: true });
      const was = prev ? prev.mode : 'normal';
      if (next.mode !== was) {
        await db.insert('events', [{ account_id: acc.id, kind: 'guard_' + next.mode, details: { from: was, reason: next.reason, balance: bal, equity: eq }, notified: true }]);
        const m = (await db.select('members', { id: 'eq.' + acc.member_id, select: 'tg_chat_id', limit: 1 }))[0];
        if (m) await send(m.tg_chat_id, `Счёт «${acc.title}»: ${NOTE[next.mode]}.\n${MODE_TEXT[next.mode]}${next.reason ? '\nПричина: ' + next.reason + '.' : ''}\n\nЭто расчёт по правилам системы, не рекомендация входить или не входить: решение твоё.`);
      }
      return res.status(200).json({ ok: true, mode: next.mode });
    }

    if (b.type === 'deals') {
      const list = Array.isArray(b.deals) ? b.deals.slice(0, 100) : [];
      const rows = list.filter((d) => d && num(d.ticket) !== null && num(d.time_close) !== null).map((d) => ({
        account_id: acc.id, ticket: num(d.ticket), position_id: num(d.position_id),
        time_open: num(d.time_open) ? iso(d.time_open, off) : null, time_close: iso(d.time_close, off),
        symbol: String(d.symbol || '').slice(0, 30), side: d.side === 'sell' ? 'sell' : 'buy', volume: num(d.volume) || 0,
        price_open: num(d.price_open), price_close: num(d.price_close), sl: num(d.sl), tp: num(d.tp),
        profit: num(d.profit) || 0, commission: num(d.commission) || 0, swap: num(d.swap) || 0,
        magic: num(d.magic), module: moduleOf(d.magic), comment: String(d.comment || '').slice(0, 60),
      }));
      if (rows.length) await db.insert('deals', rows, { onConflict: 'account_id,ticket', merge: true });
      return res.status(200).json({ ok: true, saved: rows.length });
    }
    return res.status(400).json({ ok: false, error: 'type' });
  } catch (e) {
    console.error('bridge', e.message);
    return res.status(500).json({ ok: false, error: 'server' });
  }
}

module.exports = handler;
module.exports.config = { api: { bodyParser: { sizeLimit: '256kb' } } };
