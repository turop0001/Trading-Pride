// Данные для персональных недельных отчётов (20.12.2026): для каждого участника с привязанным ботом и Премиумом (и владельца) — сделки по его счетам за неделю.
// since (30.12.2026): отсечка прошлого отчёта; сделки, закрытые в пятницу после неё, относятся к понедельнику.
// GET ?from=YYYY-MM-DD&to=YYYY-MM-DD[&cut=ms] с заголовком x-pult-key. Рендерит картинки и шлёт Python (GitHub Actions), см. report_image.personal_week.
import { keyOk } from '../../../lib/auth';
import { loadUsers } from '../../../lib/users';
import { readBig } from '../../../lib/gh';
import { isPremium } from '../../../lib/pbot';
import { loadCfg, dayKey, sysFromMagic } from '../../../lib/me';
export const config = { maxDuration: 30 };
const rd = async (p) => { try { return (await readBig(p, null, 'feed')).data; } catch (e) { return null; } };
const net = (t) => (+t.profit || 0) + (+t.comm || 0) + (+t.swap || 0);

export default async function handler(req, res) {
  if (!keyOk(req)) return res.status(401).json({ ok: false });
  const from = String(req.query.from || ''), to = String(req.query.to || ''), cut = +req.query.cut || 0, since = +req.query.since || 0;
  if (!/^\d{4}-\d\d-\d\d$/.test(from) || !/^\d{4}-\d\d-\d\d$/.test(to)) return res.status(400).json({ ok: false, error: 'from/to' });
  try {
    const { d } = await loadUsers(true);
    const ea = ((await rd('feed/cabinet_ea.json')) || {}).byLogin || {};
    const people = [];
    const { cfg } = await loadCfg();
    if (cfg.chat && cfg.reports !== false) { const o = await rd('feed/cabinet.json'); people.push({ uid: 'owner', st: o && o.state }); }
    const now = Date.now();
    await Promise.all(Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && u.tgchat && isPremium(u, now) && (u.pbot || {}).reports !== false).map(async ([id]) => { const x = await rd(`feed/u/${id}.json`); people.push({ uid: id, st: x && x.state }); }));
    const members = [];
    for (const { uid, st } of people) {
      const accounts = [];
      for (const a of ((st && st.accounts) || [])) {
        if (a.status === 'planned' || !a.login) continue;
        const e = ea[String(a.login)]; if (!e || !Array.isArray(e.trades)) continue;
        const sb = +a.startBal || +a.size || 0; if (!sb) continue;
        const tr = e.trades.filter((t) => { const k = dayKey(t.tc * 1000); return (k >= from || (since && t.tc * 1000 > since)) && k <= to && (!cut || t.tc * 1000 <= cut); }).map((t) => ({ d: dayKey(t.tc * 1000) < from ? from : dayKey(t.tc * 1000), n: Math.round(net(t) * 100) / 100, s: sysFromMagic(t.magic, t.comment) }));
        accounts.push({ co: a.co, kind: a.kind, phase: a.phase || 1, size: +a.size || 0, sb, broker: a.broker || '', bal: Number.isFinite(+e.bal) ? +e.bal : null, cur: e.cur || '', trades: tr });
      }
      if (accounts.length) members.push({ uid, accounts });
    }
    res.status(200).json({ ok: true, members });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
