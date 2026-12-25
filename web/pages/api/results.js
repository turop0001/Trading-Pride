// Результаты Premium Club: сводка по кабинетам участников (без имён). GET /api/results (участник/владелец) или ?public=1 для сайта (только агрегаты, кэш).
// Владелец дополнительно получает members — разбивку по каждому участнику. Скриншоты выплат отдаются только когда их набралось 5 и больше.
import { readBig } from '../../lib/gh';
import { who, loadUsers } from '../../lib/users';
const BR = 'feed', MIN_PROOF = 5, MIN_PERSONAL = 5;
const net = (t) => (+t.profit || 0) + (+t.comm || 0) + (+t.swap || 0);
const rd = async (p) => { try { return (await readBig(p, null, BR)).data; } catch (e) { return null; } };

export default async function handler(req, res) {
  const pub = req.query.public === '1';
  let w = null;
  if (!pub) { w = await who(req); if (!w) { res.status(401).json({ error: 'нет доступа' }); return; } }
  res.setHeader('Cache-Control', pub ? 'public, s-maxage=1800, stale-while-revalidate=86400' : 'no-store');
  try {
    const { d } = await loadUsers(true);
    const ea = ((await rd('feed/cabinet_ea.json')) || {}).byLogin || {};
    const owner = await rd('feed/cabinet.json');
    const people = [{ uid: 'owner', u: d.users.owner || { login: 'owner', created: null }, st: owner && owner.state }];
    await Promise.all(Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && !u.blocked).map(async ([id, u]) => { const x = await rd(`feed/u/${id}.json`); people.push({ uid: id, u, st: x && x.state }); }));
    const now = Date.now(), nd = new Date(now), y0 = Date.UTC(nd.getUTCFullYear(), 0, 1), m0 = Date.UTC(nd.getUTCFullYear(), nd.getUTCMonth(), 1), q0 = Date.UTC(nd.getUTCFullYear(), Math.floor(nd.getUTCMonth() / 3) * 3, 1);
    const R = { participants: 0, withAccounts: 0, ch1: 0, ch2: 0, funded: 0, personal: 0, passed1: { all: 0 }, passed2: { all: 0 }, doneAll: 0, paid: { month: 0, year: 0, all: 0 }, payoutsN: 0, avgPayout: 0, wr: null, trades: 0, cos: {}, personalRet: null, proofs: [], kinds: { challenge: 0, funded: 0, personal: 0 }, chTotal: 0, series: { pay: {}, join: {} }, upd: now };
    let w1 = 0, l1 = 0, tn = 0, gw = 0, gl = 0; const prs = { m: [], q: [], y: [] }, personalPeople = new Set(), members = [];
    for (const { uid, u, st } of people) {
      R.participants++;
      const hid = new Set((d.certHide && d.certHide[uid]) || []);   // скрины, убранные владельцем из Админа
      if (u.created) { const dj = new Date(+u.created), kj = dj.getUTCFullYear() + '-' + String(dj.getUTCMonth() + 1).padStart(2, '0'); R.series.join[kj] = (R.series.join[kj] || 0) + 1; }
      const A = ((st && st.accounts) || []).filter((a) => a.status !== 'planned');
      if (A.length) R.withAccounts++;
      const rows = []; const doneN = ((st && st.done) || []).length; let mp1 = doneN, mf1 = 0, mf2 = 0; R.doneAll += doneN;
      for (const a of A) {
        const e = a.login ? ea[String(a.login)] : null, sb = +a.startBal || +a.size || 0;
        const c = R.cos[a.co] = R.cos[a.co] || { ch: 0, f: 0, p1: 0, p2: 0, pay: 0 };
        const act = a.status === 'active';
        if (R.kinds[a.kind] !== undefined) R.kinds[a.kind]++; if (a.kind === 'challenge' || a.kind === 'funded') R.chTotal++;   // фандед тоже когда-то был челленджем
        if (a.kind === 'challenge') { c.ch++; if (act) { if (a.phase === 2) R.ch2++; else R.ch1++; } if (a.phase === 2) { R.passed1.all++; c.p1++; } }
        if (a.kind === 'funded') { c.f++; R.passed1.all++; R.passed2.all++; c.p1++; c.p2++; if (act) R.funded++; }
        if (a.kind === 'personal') { R.personal++; personalPeople.add(uid); }
        const tr = e && Array.isArray(e.trades) ? e.trades : [];
        for (const t of tr) { tn++; const nt = net(t); if (nt > 0) { w1++; gw += nt; } else if (nt < 0) { l1++; gl -= nt; } }
        if (a.kind === 'personal' && sb) for (const [k, from] of [['m', m0], ['q', q0], ['y', y0]]) { const s = tr.filter((t) => t.tc * 1000 >= from).reduce((z, t) => z + net(t), 0); if (tr.length) prs[k].push(s / sb * 100); }
        if (a.kind === 'challenge') { if (a.phase === 2) mp1++; if (a.status === 'failed') { if (a.phase === 2) mf2++; else mf1++; } }
        rows.push({ certs: (a.certs || []).filter((c) => !hid.has(c.id)).slice(-6).map((c) => ({ id: c.id, stage: c.stage, ts: c.ts, img: c.img, ok: c.ok === true })), co: a.co, kind: a.kind, size: a.size, start: (a.kind === 'funded' ? a.phaseStart : a.start) || a.start || null, mt5: !!e, seen: e && act ? e.ts || null : null, phase: a.phase || 1, status: a.status, pct: sb && (e || (a.balManual != null && a.balManual !== '')) ? Math.round((((e ? +e.bal : +a.balManual) - sb) / sb) * 10000) / 100 : null, trades: tr.length, login: undefined });
      }
      const pays = ((st && st.payouts) || []).filter((p) => p.status === 'paid');
      for (const p of pays) {
        const t = +p.paidAt || +p.ts || 0, amt = +p.amount || 0; R.paid.all += amt; R.payoutsN++;
        if (t) { const dp = new Date(t), kp = dp.getUTCFullYear() + '-' + String(dp.getUTCMonth() + 1).padStart(2, '0'); R.series.pay[kp] = (R.series.pay[kp] || 0) + amt; }
        if (t >= y0) R.paid.year += amt; if (t >= m0) R.paid.month += amt;
        const a = A.find((x) => x.id === p.acc); if (a && R.cos[a.co]) R.cos[a.co].pay += amt;
        if (p.proof && p.proofOk !== false && !hid.has(p.id)) R.proofs.push({ co: a ? a.co : '', amount: Math.round(amt), ts: t, img: p.proof });
      }
      if (w && w.owner) members.push({ uid, login: u.login || uid, name: u.name || '', created: u.created || null, last: u.last || null, plan: u.plan || '', accounts: rows, proofs: pays.filter((p) => p.proof && !hid.has(p.id)).slice(-6).map((p) => ({ id: p.id, co: (A.find((x) => x.id === p.acc) || {}).co || '', amount: Math.round(+p.amount || 0), ts: +p.paidAt || +p.ts || 0, img: p.proof, ok: p.proofOk === true })), done: doneN, doneL: ((st && st.done) || []).map((d) => { const a = A.find((x) => x.id === d.acc), pre = !!d.pre || !!(a && a.kind === 'funded' && !a.p2At); return { pre, at: pre ? (a && a.phaseStart) || d.p2At || null : null, co: d.co, size: d.size, days: pre ? null : d.days || null, d1: d.p1At && d.start ? Math.max(1, Math.round((d.p1At - d.start) / 86400000)) : null }; }), p1: mp1, fail1: mf1, fail2: mf2, paid: Math.round(pays.reduce((z, p) => z + (+p.amount || 0), 0)) });
    }
    R.wr = tn ? Math.round(w1 / tn * 100) : null; R.trades = tn;
    R.pf = gl > 0 && gw > 0 ? Math.round(gw / gl * 100) / 100 : null;   // профит-фактор: сумма прибыльных / сумма убыточных сделок участников (число без денег)
    R.avgPayout = R.payoutsN ? Math.round(R.paid.all / R.payoutsN) : 0;
    for (const k of ['month', 'year', 'all']) R.paid[k] = Math.round(R.paid[k]);
    const avg = (a) => (a.length ? Math.round(a.reduce((x, y) => x + y, 0) / a.length * 100) / 100 : null);
    R.personalRet = personalPeople.size >= MIN_PERSONAL ? { n: personalPeople.size, month: avg(prs.m), quarter: avg(prs.q), year: avg(prs.y) } : { n: personalPeople.size, min: MIN_PERSONAL };
    for (const k of Object.keys(R.series.pay)) R.series.pay[k] = Math.round(R.series.pay[k]);
    R.proofs.sort((a, b) => b.ts - a.ts);
    R.proofsN = R.proofs.length;
    if (R.proofs.length < MIN_PROOF) R.proofs = []; else R.proofs = R.proofs.slice(0, 12);
    if (w && w.owner) R.members = members.sort((a, b) => (b.created || 0) - (a.created || 0));
    res.status(200).json(R);
  } catch (e) { res.status(200).json({ error: String(e.message || e).slice(0, 160) }); }
}
