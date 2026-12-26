// 24.12.2026: короткие и нерабочие дни. Утром в личный бот «TP | Кабинет» приходит расписание, перед ранним закрытием — напоминание тем, у кого остались сделки или ордера.
// Зачем: советник закрывает сделки в 22:55, а в короткий день рынок закрывается раньше, и сделка висит до следующего торгового дня.
// Вызывается из /api/linkwatch (Vercel Cron, раз в 10 минут). Время в таблице серверное (Нью-Йорк + 7 ч). Память: users.json, d.hol = { ключ: когда отправлено }.
import { loadUsers, mutate } from './users';
import { loadCfg, send, esc, sysFromMagic } from './me';
import { links, clock, say } from './link';
import { notifyUser } from './mgr';

const G = {
  us: { i: '🇺🇸', n: 'NAS100 · US500 · US30', re: /^(US100|USTEC|NAS|NDX|US500|SPX|SP500|US30|DJ|WS30|US2000)/ },
  au: { i: '🥇', n: 'Золото', re: /^(XAU|XAG|GOLD|SILVER)/ },
  uk: { i: '🇬🇧', n: 'UK100', re: /^(UK100|FTSE)/ },
  de: { i: '🇩🇪', n: 'GER40', re: /^(GER|DE40|DE30|DAX)/ },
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

const lab = (g) => g.map((k) => G[k].i + ' ' + G[k].n).join('\n');
const usd = (v) => (v < 0 ? '−' : '+') + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
// Тексты в HTML (жирный шрифт), короткие и со значками (24.12.2026)
export function dayText(day) {
  const h = DAYS[day], c = closes(day), nx = nextOpen(day), tomorrow = add(day, 1), off = h && Array.isArray(h.closed) ? h.closed : [], L = [];
  if (!c.length && !off.length) return '';
  const ea = c.filter((x) => !x.hold), q = h && h.ftmo ? '' : '≈ ', gone = !wknd(tomorrow) && shut(tomorrow) ? `📅 ${dm(tomorrow)} торгов нет, откроемся ${dm(nx)}` : '';
  L.push(`🎄 <b>${ea.length ? 'Короткий день' : c.length ? 'Завтра праздник' : 'Праздничный день'} · ${dm(day)}</b>`, '');
  if (ea.length) L.push(`⏰ <b>Закрой сделки и ордера до (${zone(ea[0].t)}):</b>`, ...ea.flatMap((x) => x.g.map((k) => `${G[k].i} ${G[k].n} — <b>${q}${tm(x.act)}</b>`)), '');
  for (const k of off) L.push(`⛔️ ${G[k].n} сегодня закрыт`);
  if (gone) L.push(gone);
  if (!c.length) L.push('✅ Остальные рынки работают');
  else {
    if (!ea.length) L.push(`⏰ Проверь сделки и ордера до <b>${tm(c[0].act)}</b> (${zone(c[0].t)})`);
    L.push('', '🔔 Перед закрытием напомню');
    if (ea.length) L.push(h.ftmo ? 'ℹ️ Время FTMO, у других брокеров проверь в MT5' : 'ℹ️ Время примерное, точное проверь у брокера');
  }
  return L.join('\n').replace(/\n{3,}/g, '\n\n');
}

// Что осталось на счёте к этому закрытию
export function left(rec, x, kind) {
  const hit = (t) => x.g.some((k) => G[k].re.test(t.sym)), y = (t) => sysFromMagic(t.magic, t.comment);
  if (x.hold && kind === 'personal') return { open: [], orders: [] };   // личный счёт может держать сделки через выходные
  const skip = (t) => (x.hold && /^(ORB|GOLD5|SMT|JPY|NOISE)/.test(y(t))) || (kind === 'personal' && /^(GOLD|WAVE)$/.test(y(t)));   // закроются сами в 22:55 / на личном держим
  return { open: (rec.open || []).filter((t) => hit(t) && !skip(t)), orders: (rec.orders || []).filter((t) => hit(t) && !skip(t)) };
}
const mins = (n) => n + ' ' + (n % 10 === 1 && n % 100 !== 11 ? 'минута' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'минуты' : 'минут');
export function remText(rows, x, day, now) {
  const min = Math.max(1, Math.round((x.act - now) / M)), L = [`⏰ <b>${min % 10 === 1 && min % 100 !== 11 ? 'Осталась' : 'Осталось'} ${mins(min)}!</b>`];
  L.push(...(x.hold ? ['🎄 Завтра рынок закрыт'] : [lab(x.g), `🔒 Закрытие в ${tm(x.t)} (${zone(x.t)})`]), '');
  for (const r of rows) {
    L.push(`💼 <b>${esc(r.name)}</b>`);
    for (const t of r.open) { const p = t.profit + t.swap + t.comm; L.push(`${p < 0 ? '🔴' : '🟢'} ${esc(t.sym)} ${t.side === 'sell' ? '🔻 SHORT' : '▲ LONG'} · ${t.lot} · <b>${usd(p)}</b>`); }
    for (const t of r.orders) L.push(`⏳ Ордер ${esc(t.sym)} · ${t.lot} · ${t.price}`);
    if (r.stale) L.push('⚠️ Нет связи с MT5, проверь счёт сам');
    L.push('');
  }
  if (!rows.length) { L.push(`❗️ Закрой сделки и удали ордера до <b>${tm(x.act)}</b>, иначе останутся до ${dm(nextOpen(day))}`); return L.join('\n').replace(/\n{3,}/g, '\n\n'); }   // для групп: без счетов
  const o = rows.some((r) => r.open.length), w = rows.some((r) => r.orders.length);
  L.push(o || w ? `❗️ ${o && w ? 'Закрой сделки и удали ордера' : o ? 'Закрой' : 'Удали'} до <b>${tm(x.act)}</b>, иначе ${rows.reduce((n, r) => n + r.open.length + r.orders.length, 0) > 1 ? 'останутся' : 'останется'} до ${dm(nextOpen(day))}` : `❗️ Проверь до <b>${tm(x.act)}</b>`);
  return L.join('\n');
}

// Для групп: утреннее расписание и общее напоминание перед закрытием. «Утро» — с 8:00 до последнего закрытия дня.
export function groupItems(now) {
  const day = srvDay(now), cl = closes(day), out = [];
  if (shut(day)) return out;
  if ((DAYS[day] || cl.length) && +tm(now).slice(0, 2) >= 8 && now < (cl.length ? cl[cl.length - 1].act : at(day, '18:00'))) out.push({ k: day + ':day', text: dayText(day) });
  for (const x of cl) if (now >= x.act - 10 * M && now < x.act) out.push({ k: day + ':' + x.g.join('+') + (x.hold ? ':h' : ''), text: remText([], x, day, now) });
  return out.filter((x) => x.text);
}

export async function checkHoliday(now = Date.now()) {
  const day = srvDay(now), h = DAYS[day], cl = closes(day), hour = +tm(now).slice(0, 2), jobs = [];
  if (day > LAST) jobs.push({ k: 'table', table: true });
  if (!shut(day)) {
    const end = cl.length ? cl[cl.length - 1].act : at(day, '18:00');
    if ((h || cl.length) && hour >= 8 && now < end) { const text = dayText(day); jobs.push({ k: day + ':own', text, own: true }, { k: day + ':day', text }); }   // владелец и участники отмечаются отдельно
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
  const { cfg } = await loadCfg(), own = async (t) => { if (!cfg.chat) return false; try { return !!(await send(cfg.chat, t)).ok; } catch (e) { return false; } };
  const ids = Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && !u.blocked && u.tgchat).map(([id]) => id);
  let sent = 0; const fail = [];
  for (const j of todo) {
    if (j.table) { await say('🗓 Календарь праздников заканчивается. Нужно добавить даты на следующий год, иначе напоминания о коротких днях не придут.'); continue; }
    let to;
    if (j.text) to = j.own ? [['owner', j.text]] : ids.map((id) => [id, j.text]);
    else {
      const by = {};
      for (const a of acc.list) {
        const l = left(acc.ea[a.login] || {}, j.x, a.kind), stale = now / 1000 - a.ts > 1800 && !(j.x.hold && a.kind === 'personal');
        if (l.open.length || l.orders.length || stale) (by[a.uid] = by[a.uid] || []).push({ name: a.name, ...l, stale });
      }
      to = Object.entries(by).map(([uid, rows]) => [uid, remText(rows, j.x, day, now)]);
    }
    const ok = await Promise.all(to.map(([uid, t]) => (uid === 'owner' ? own(t) : notifyUser(d, uid, t, { parse_mode: 'HTML' }).catch(() => false))));
    sent += ok.filter(Boolean).length;
    if (to.length && !ok.some(Boolean)) fail.push(j.k);
  }
  if (fail.length) await mutate((u) => { fail.forEach((k) => { if (u.hol) delete u.hol[k]; }); return { ok: true }; }, 'users: holiday retry');   // никому не дошло: повторим через 10 минут
  return { ok: !fail.length, sent };
}
