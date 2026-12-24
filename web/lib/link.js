// 24.12.2026: контроль связи с MT5. Счёт молчит больше 30 минут (CabinetSync не шлёт данные) → сообщение в рабочую группу (тема «Система») и отметка в админке.
// Одно сообщение на обрыв и одно при восстановлении. Память об отправленных: users.json, d.link = { логин MT5: { ts } }.
import { readBig } from './gh';
import { loadUsers, mutate } from './users';
import { notifyWork, adminTok, tgA } from './work';
import { summarize } from './me';
import { notifyUser } from './mgr';

export const SILENT_S = 1800, BR = 'feed', TZ = 'Europe/Riga';
const rd = async (p) => { const r = await readBig(p, null, BR); return r && r.data; };
// группа ещё не привязана командой /bind system → сообщение приходит владельцу лично от админ-бота
export async function say(t) {
  const w = await notifyWork('system', t); if (w.ok) return w;
  if (!adminTok() || !process.env.CP_OWNER_ID) return w;
  try { const r = await tgA('sendMessage', { chat_id: process.env.CP_OWNER_ID, text: t }); return { ok: !!r.ok }; } catch (e) { return { ok: false }; }
}
const hm = (ts) => new Intl.DateTimeFormat('ru-RU', { timeZone: TZ, hour: '2-digit', minute: '2-digit' }).format(ts * 1000);
const day = (ts) => new Intl.DateTimeFormat('ru-RU', { timeZone: TZ, day: '2-digit', month: '2-digit' }).format(ts * 1000);
const tz = (ts) => new Intl.DateTimeFormat('en-US', { timeZone: TZ, timeZoneName: 'shortOffset' }).formatToParts(ts * 1000).find((x) => x.type === 'timeZoneName').value.replace('GMT', 'UTC');
export const clock = (ts) => `${day(ts)} | ${hm(ts)} (${tz(ts)})`;
export const dur = (s) => { const m = Math.max(0, Math.round(s / 60)), h = Math.floor(m / 60), d = Math.floor(h / 24); return d ? `${d} дн. ${h % 24} ч` : h ? `${h} ч ${m % 60} мин` : `${m} мин`; };

// Все активные счета с логином MT5, от которых хоть раз приходили данные: [{uid, who, login, name, ts}]
export async function links() {
  const [{ d }, eaD, own] = await Promise.all([loadUsers(true), rd('feed/cabinet_ea.json'), rd('feed/cabinet.json')]);
  const ea = (eaD && eaD.byLogin) || {}, now = Date.now(), out = [];
  const ppl = [['owner', { login: 'Мои счета' }, own && own.state]];
  await Promise.all(Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && !u.blocked).map(async ([id, u]) => { let s = null; try { s = await rd(`feed/u/${id}.json`); } catch (e) { /* нет состояния */ } ppl.push([id, u, s && s.state]); }));
  for (const [uid, u, st] of ppl) {
    if (!st || !Array.isArray(st.accounts)) continue;
    const act = new Set(st.accounts.filter((a) => a.login && a.status === 'active').map((a) => String(a.login)));
    for (const s of summarize(st, ea, now)) {
      const r = ea[s.login]; if (!act.has(s.login) || !r || !r.ts || (uid === 'owner' ? r.by : r.by !== uid)) continue;
      out.push({ uid, who: u.login + (u.name ? ' · ' + u.name : ''), login: s.login, name: s.name, kind: s.kind, ts: r.ts });
    }
  }
  return { list: out, sent: d.link || {}, ea };
}

function text(rows, title, line, foot) {
  const by = {}; for (const r of rows) (by[r.who] = by[r.who] || []).push(r);
  return title + '\n\n' + Object.entries(by).map(([w, a]) => `👤 ${w}\n` + a.map((r) => '• ' + r.name + ' · ' + line(r)).join('\n')).join('\n\n') + (foot ? '\n\n' + foot : '');
}

// Участнику в его личный бот «TP | Кабинет»: только про его счета, с тем, что проверить
async function toUsers(rows, build) {
  const by = {}; for (const r of rows) if (r.uid !== 'owner') (by[r.uid] = by[r.uid] || []).push(r);
  if (!Object.keys(by).length) return 0;
  const { d } = await loadUsers(true);
  return (await Promise.all(Object.entries(by).map(([uid, a]) => notifyUser(d, uid, build(a)).catch(() => false)))).filter(Boolean).length;
}
const since = (x, now) => `с ${now - x.ts > 72000 ? day(x.ts) + ' | ' : ''}${hm(x.ts)} (${tz(x.ts)})`;
const lostText = (now) => (a) => '⚠️ MT5 не на связи больше 30 минут\n\n' + a.map((x) => `• ${x.name} · ${since(x, now)}`).join('\n')
  + '\n\nПока связи нет, кабинет не видит новые сделки, а советник на этом счёте может не работать.\n\nПроверь:\n1. Компьютер или VPS включён, интернет есть\n2. MT5 открыт и вошёл в нужный счёт\n3. CabinetSync стоит на графике, «Алготрейдинг» включён\n\nКогда связь вернётся, я напишу.';
const backText = (a) => '✅ MT5 снова на связи\n\n' + a.map((x) => `• ${x.name} · не было ${dur(x.ts - x.was)}`).join('\n') + '\n\nПроверь открытые позиции и ордера: за это время советник мог пропустить входы.';

export async function checkLinks() {
  const { list, sent } = await links(), now = Math.floor(Date.now() / 1000);
  const p = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, weekday: 'short', hour: '2-digit', hour12: false }).formatToParts(new Date()).reduce((o, x) => (o[x.type] = x.value, o), {});
  const quiet = p.weekday === 'Sat' || p.weekday === 'Sun' || (p.weekday === 'Fri' && +p.hour === 23);   // рынок закрыт: новых тревог не шлём
  const live = new Map(list.map((x) => [x.login, x]));
  const lost = quiet ? [] : list.filter((x) => now - x.ts > SILENT_S && !sent[x.login]);
  const back = list.filter((x) => now - x.ts <= SILENT_S && sent[x.login]).map((x) => ({ ...x, was: sent[x.login].ts }));
  const gone = Object.keys(sent).filter((l) => !live.has(l));   // счёт закрыт или удалён: просто забываем
  if (!lost.length && !back.length && !gone.length) return { ok: true, silent: list.filter((x) => now - x.ts > SILENT_S).length, sent: 0 };
  let L = [], B = [];
  const r = await mutate((d) => {   // отметка ставится до отправки: два запуска подряд не дадут двойного сообщения
    d.link = d.link || {};
    L = lost.filter((x) => !d.link[x.login]); B = back.filter((x) => d.link[x.login]);
    if (!L.length && !B.length && !gone.some((l) => d.link[l])) return { error: 'уже отправлено' };
    L.forEach((x) => { d.link[x.login] = { ts: x.ts }; }); B.forEach((x) => { delete d.link[x.login]; }); gone.forEach((l) => { delete d.link[l]; });
    return { ok: true };
  }, 'users: link');
  if (r.error) return { ok: false, why: r.error };
  let n = 0;
  let told = 0;
  if (L.length) {
    const w = await say(text(L, '⚠️ Нет связи с MT5 больше 30 минут', (x) => since(x, now), 'Проверить: открыт ли MT5 и стоит ли CabinetSync на графике.'));
    told = await toUsers(L, lostText(now));
    if (w.ok) n++; else if (!told) await mutate((d) => { L.forEach((x) => { if (d.link) delete d.link[x.login]; }); return { ok: true }; }, 'users: link retry');   // не доставлено: повторим через 10 минут
  }
  if (B.length && (await say(text(B, '✅ Связь с MT5 восстановлена', (x) => 'не было ' + dur(x.ts - x.was)))).ok) n++;
  if (B.length) told += await toUsers(B, backText);
  return { ok: true, lost: L.length, back: B.length, sent: n, users: told };
}
