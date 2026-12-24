// 24.12.2026: короткие и нерабочие дни. Утром в личный бот «TP | Кабинет» приходит расписание, перед ранним закрытием — напоминание тем, у кого остались сделки или ордера.
// Зачем: советник закрывает сделки в 22:55, а в короткий день рынок закрывается раньше, и сделка висит до следующего торгового дня.
// Вызывается из /api/linkwatch (Vercel Cron, раз в 10 минут). Время в таблице серверное (Нью-Йорк + 7 ч). Память: users.json, d.hol = { ключ: когда отправлено }.
import { loadUsers, mutate } from './users';
import { loadCfg, send, esc, money, sysFromMagic } from './me';
import { links, clock, say } from './link';
import { notifyUser } from './mgr';

const G = {
  us: { n: 'NAS100, US500, US30', re: /^(US100|USTEC|NAS|NDX|US500|SPX|SP500|US30|DJ|WS30|US2000)/ },
  au: { n: 'Золото', re: /^(XAU|XAG|GOLD|SILVER)/ },
  uk: { n: 'UK100', re: /^(UK100|FTSE)/ },
  de: { n: 'GER40', re: /^(GER|DE40|DE30|DAX)/ },
};
const ALL = 'all';   // рынок закрыт полностью
// early: раннее закрытие; closed: инструмент закрыт весь день; ftmo: время взято из расписания FTMO, иначе по прошлым годам (≈)
const US = { us: '20:00', au: '21:30' };
export const DAYS = {
  '2026-12-24': { ftmo: 1, early: { uk: '14:50', us: '20:15', au: '20:45' }, closed: ['de'] },
  '2026-12-25': { closed: ALL },
  '2026-12-28': { ftmo: 1, closed: ['uk'] },
  '2026-12-31': { early: { uk: '14:50', us: '22:00', au: '22:00' }, closed: ['de'] },
  '2027-01-01': { closed: ALL },
  '2027-01-18': { early: US }, '2027-02-15': { early: US },
  '2027-03-26': { closed: ALL }, '2027-03-29': { closed: ['uk', 'de'] },
  '2027-05-03': { closed: ['uk'] }, '2027-05-31': { early: US, closed: ['uk'] },
  '2027-06-18': { early: { us: '20:00', au: '20:00' } }, '2027-07-05': { early: US },
  '2027-08-30': { closed: ['uk'] }, '2027-09-06': { early: US },
  '2027-11-25': { early: US }, '2027-11-26': { early: { us: '20:15', au: '21:45' } },
  '2027-12-24': { closed: ALL }, '2027-12-27': { closed: ['uk'] }, '2027-12-28': { closed: ['uk'] },
  '2027-12-31': { early: { uk: '14:50', us: '22:00', au: '22:00' }, closed: ['de'] },
};
const LAST = '2027-12-20';   // после этой даты таблицу пора продлить
const M = 60e3, D = 86400e3;
const nyOff = (ms) => { const p = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric' }).formatToParts(ms).reduce((o, x) => (o[x.type] = +x.value, o), {}); return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - Math.floor(ms / M) * M; };
const srvOff = (ms) => nyOff(ms) + 7 * 3600e3;
const srvDay = (ms) => new Date(ms + srvOff(ms)).toISOString().slice(0, 10);
const at = (day, hm) => { const g = Date.parse(day + 'T' + hm + ':00Z'); return g - srvOff(g - 2 * 3600e3); };   // серверное время → момент UTC
const add = (day, n) => new Date(Date.parse(day + 'T00:00:00Z') + n * D).toISOString().slice(0, 10);
const wknd = (day) => { const w = new Date(day + 'T00:00:00Z').getUTCDay(); return w === 0 || w === 6; };
const shut = (day) => wknd(day) || (DAYS[day] && DAYS[day].closed === ALL);
const dm = (day) => day.slice(8) + '.' + day.slice(5, 7);
const tm = (ms) => clock(ms / 1000).slice(8, 13);           // время как во всех сообщениях бота
const zone = (ms) => clock(ms / 1000).slice(14).replace(/[()]/g, '');
export const nextOpen = (day) => { let d = add(day, 1); while (shut(d)) d = add(d, 1); return d; };

// Закрытия дня: [{ g: [группы], t: закрытие, act: успеть до, from: когда напоминать, hold }]
export function closes(day) {
  const h = DAYS[day], out = [];
  if (shut(day)) return out;
  const by = {}; for (const [g, hm] of Object.entries((h && h.early) || {})) (by[hm] = by[hm] || []).push(g);
  for (const [hm, g] of Object.entries(by)) out.push({ g, t: at(day, hm) });
  const tomorrow = add(day, 1);
  if (!wknd(tomorrow) && shut(tomorrow) && !(h && h.early)) out.push({ g: Object.keys(G), t: at(day, '22:55'), hold: true });   // обычный день, а завтра праздник: пятничного закрытия советника не будет
  for (const x of out) { x.act = x.t - 5 * M; x.from = Math.floor((x.act - 10 * M) / (10 * M)) * 10 * M; }
  return out.sort((a, b) => a.t - b.t);
}
const names = (g) => g.map((k) => G[k].n).join(', ');

export function dayText(day) {
  const h = DAYS[day], c = closes(day), nx = nextOpen(day), tomorrow = add(day, 1), L = [];
  if (!c.length && !(h && Array.isArray(h.closed))) return '';
  const ea = c.filter((x) => !x.hold), z = zone(c.length ? c[0].t : at(day, '12:00')), q = h && h.ftmo ? '' : '≈ ';
  L.push(`🗓 ${ea.length ? 'Короткий торговый день' : c.length ? 'Завтра рынок закрыт' : 'Праздничный день'} · ${dm(day)}`);
  if (ea.length || (h && Array.isArray(h.closed))) L.push('');
  if (ea.length) L.push(`Сегодня рынок закрывается раньше (${z}):`);
  for (const x of ea) L.push(`• ${names(x.g)}: ${q}${tm(x.t)}`);
  if (h && Array.isArray(h.closed)) L.push(`• ${names(h.closed)}: закрыт весь день`);
  if (!wknd(tomorrow) && shut(tomorrow)) L.push('', `Завтра, ${dm(tomorrow)}, торгов нет. Рынок откроется ${dm(nx)}.`);
  if (ea.length) L.push('', 'Советник может не успеть закрыть сделки. Если сделка ещё открыта, закрой её вручную, отложенные ордера удали:', ...ea.map((x) => `• ${names(x.g)}: до ${tm(x.act)}`), '', 'Перед закрытием напомню, если у тебя останутся сделки или ордера.');
  else if (c.length) L.push('', `Не оставляй сделки и ордера на праздник: проверь счета до ${tm(c[0].act)}. Перед этим напомню.`);
  if (ea.length) L.push('', h.ftmo ? 'Время указано для FTMO. У других брокеров оно может отличаться, проверь в MT5.' : 'Время примерное, по прошлым годам. Точное проверь у своего брокера.');
  return L.join('\n');
}

// Что осталось на счёте к этому закрытию
export function left(rec, x, kind) {
  const hit = (t) => x.g.some((k) => G[k].re.test(t.sym)), y = (t) => sysFromMagic(t.magic, t.comment);
  if (x.hold && kind === 'personal') return { open: [], orders: [] };   // личный счёт может держать сделки через выходные
  const skip = (t) => (x.hold && /^(ORB|GOLD5|SMT)/.test(y(t))) || (kind === 'personal' && /^(GOLD|WAVE)$/.test(y(t)));   // закроются сами в 22:55 / на личном держим
  return { open: (rec.open || []).filter((t) => hit(t) && !skip(t)), orders: (rec.orders || []).filter((t) => hit(t) && !skip(t)) };
}
export function remText(rows, x, day, now) {
  const min = Math.max(1, Math.round((x.act - now) / M)), L = [`⏰ ${x.hold ? 'Завтра рынок закрыт' : 'Рынок скоро закроется'}: осталось ${min} мин`, ''];
  if (!x.hold) L.push(`${names(x.g)}: закрытие в ${tm(x.t)} (${zone(x.t)})`, '');
  for (const r of rows) {
    L.push(`👤 ${r.name}`);
    for (const t of r.open) L.push(`• ${t.sym} ${t.side === 'sell' ? '🔻 SHORT' : '▲ LONG'} · ${t.lot} лота · ${money(t.profit + t.swap + t.comm, true)}`);
    for (const t of r.orders) L.push(`• ордер ${t.sym} · ${t.lot} лота по ${t.price}`);
    if (r.stale) L.push(`• нет свежих данных из MT5, проверь счёт сам`);
    L.push('');
  }
  L.push(`Закрой сделки и удали ордера до ${tm(x.act)}, иначе они останутся до ${dm(nextOpen(day))}.`);
  return L.join('\n');
}

export async function checkHoliday(now = Date.now()) {
  const day = srvDay(now), h = DAYS[day], cl = closes(day), hour = +tm(now).slice(0, 2), jobs = [];
  if (day > LAST) jobs.push({ k: 'table', table: true });
  if (!shut(day)) {
    const end = cl.length ? cl[cl.length - 1].act : at(day, '18:00');
    if ((h || cl.length) && hour >= 8 && now < end) jobs.push({ k: day + ':day', text: dayText(day) });
    for (const x of cl) if (now >= x.from && now < x.t) jobs.push({ k: day + ':' + x.g.join('+') + (x.hold ? ':h' : ''), x });
  }
  if (!jobs.length) return { ok: true, sent: 0 };
  const { d } = await loadUsers(true), todo = jobs.filter((j) => !(d.hol || {})[j.k]);
  if (!todo.length) return { ok: true, sent: 0 };
  const acc = todo.some((j) => j.x) ? await links() : null;
  const r = await mutate((u) => {   // отметка до отправки: без двойных сообщений; заодно чистим старое
    u.hol = u.hol || {}; if (todo.some((j) => u.hol[j.k])) return { error: 'уже отправлено' };
    for (const k of Object.keys(u.hol)) if (u.hol[k] < now - 30 * D && k !== 'table') delete u.hol[k];
    todo.forEach((j) => { u.hol[j.k] = now; }); return { ok: true };
  }, 'users: holiday');
  if (r.error) return { ok: false, why: r.error };
  const { cfg } = await loadCfg(), own = async (t) => { if (!cfg.chat) return false; try { return !!(await send(cfg.chat, esc(t))).ok; } catch (e) { return false; } };
  const ids = Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && !u.blocked && u.tgchat).map(([id]) => id);
  let sent = 0; const fail = [];
  for (const j of todo) {
    if (j.table) { await say('🗓 Календарь праздников заканчивается. Нужно добавить даты на следующий год, иначе напоминания о коротких днях не придут.'); continue; }
    let to;
    if (j.text) to = [['owner', j.text], ...ids.map((id) => [id, j.text])];
    else {
      const by = {};
      for (const a of acc.list) {
        const l = left(acc.ea[a.login] || {}, j.x, a.kind), stale = now / 1000 - a.ts > 1800 && !(j.x.hold && a.kind === 'personal');
        if (l.open.length || l.orders.length || stale) (by[a.uid] = by[a.uid] || []).push({ name: a.name, ...l, stale });
      }
      to = Object.entries(by).map(([uid, rows]) => [uid, remText(rows, j.x, day, now)]);
    }
    const ok = await Promise.all(to.map(([uid, t]) => (uid === 'owner' ? own(t) : notifyUser(d, uid, t).catch(() => false))));
    sent += ok.filter(Boolean).length;
    if (to.length && !ok.some(Boolean)) fail.push(j.k);
  }
  if (fail.length) await mutate((u) => { fail.forEach((k) => { if (u.hol) delete u.hol[k]; }); return { ok: true }; }, 'users: holiday retry');   // никому не дошло: повторим через 10 минут
  return { ok: !fail.length, sent };
}
