// 26.12.2026: события по счетам в личный бот: цель этапа достигнута (поздравление и «Загрузить скрин») и дата выплаты на Funded.
// Вызывается из /api/linkwatch (Vercel Cron, раз в 10 минут). Память: users.json, d.miles = { uid: { ключ: когда отправлено } }.
import { readBig } from './gh';
import { loadUsers, mutate } from './users';
import { loadCfg, send, summarize, esc, money, pct, SITE, setCommands, CMD_V } from './me';
import { notifyUser } from './mgr';

const D = 86400e3, rd = async (p) => { const r = await readBig(p, null, 'feed'); return r && r.data; };
const hourR = (now) => +new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Riga', hour: '2-digit', hour12: false }).format(now) % 24;
// первая выплата и период, дней: по условиям программ из кабинета; у остальных компаний 14
const PAY = { fundednext: [21, 14] };
export function payDue(s, paidBefore, now) {   // номер цикла, если дата подошла не раньше двух дней назад, иначе 0
  const [first, step] = PAY[s.co] || [14, 14], f = paidBefore ? step : first, el = (now - s.cs) / D - f;
  if (!s.cs || el < 0) return 0;
  return el % step < 2 ? Math.floor(el / step) + 1 : 0;
}
const btn = (uid, tag, id, text) => ({ reply_markup: { inline_keyboard: [[{ text, url: (uid === 'owner' ? `${SITE()}/c/${process.env.PULT_KEY}` : `${SITE()}/cabinet`) + `#${tag}=${encodeURIComponent(id)}` }]] } });

export function eventsFor(uid, state, ea, now) {
  const out = [];
  for (const s of summarize(state, ea, now)) {
    if (s.status !== 'active' || !(now / 1000 - s.ts < 2 * 86400)) continue;
    const open = ((ea[s.login] || {}).open || []).length;
    if (s.kind === 'challenge' && s.toT <= 0) {
      const st = s.phase === 2 ? 2 : 1, need = Math.max(0, s.minDays - s.days), k = `${need ? 'goal' : 'pass'}:${s.id}:${s.ps}`;
      const head = `<b>${esc(s.name)}</b>\nБаланс ${money(s.bal)} · ${pct(s.pct)} от старта` + (open ? `\n\n⚠️ Есть открытые сделки: ${open}. Пока они открыты, результат может измениться.` : '');
      if (need) out.push({ k, text: `🎯 <b>Цель этапа ${st} есть!</b>\n\n${head}\n\nОсталось торговых дней: <b>${need}</b> (нужно ${s.minDays}, есть ${s.days}). Добери их без лишнего риска.` });
      else out.push({ k, text: `🎉 <b>Поздравляю! ${st === 2 ? 'Челлендж пройден' : 'Этап 1 пройден'}</b>\n\n${head}\n\n📸 Когда компания подтвердит прохождение, отметь его в кабинете и загрузи скрин или сертификат.`, extra: btn(uid, 'shot', s.id, '📸 Загрузить скрин') });
    }
    const h = hourR(now), P = state.payouts || [];
    if (s.kind === 'funded' && s.pnl > 0 && h >= 9 && h < 21 && !P.some((p) => p.acc === s.id && p.status === 'requested')) {
      const n = payDue(s, P.some((p) => p.acc === s.id && p.status === 'paid'), now);
      if (n) out.push({ k: `pay:${s.id}:${s.cs}:${n}`, text: `💸 <b>Подошла дата выплаты</b>\n\n<b>${esc(s.name)}</b>\nПрибыль ${money(s.pnl, true)} · к выплате около <b>${money(s.pnl * s.split / 100)}</b> (${s.split}%)` + (open ? `\n\n⚠️ Есть открытые сделки: ${open}. Перед заявкой их обычно нужно закрыть.` : '') + '\n\nТочную дату и условия проверь в кабинете компании.', extra: btn(uid, 'pay', s.id, '💸 Отметить заявку в кабинете') });
    }
  }
  return out;
}

export async function checkMiles(now = Date.now()) {
  const h = hourR(now); if (h < 8 || h >= 23) return { ok: true, sent: 0 };
  const [{ d }, eaD] = await Promise.all([loadUsers(true), rd('feed/cabinet_ea.json')]), all = (eaD && eaD.byLogin) || {}, jobs = [];
  const ppl = ['owner', ...Object.entries(d.users || {}).filter(([id, u]) => id !== 'owner' && !u.blocked && u.tgchat).map(([id]) => id)];
  await Promise.all(ppl.map(async (uid) => {
    let x = null; try { x = await rd(uid === 'owner' ? 'feed/cabinet.json' : `feed/u/${uid}.json`); } catch (e) { return; }
    if (!x || !x.state) return;
    const ea = {}; for (const [l, r] of Object.entries(all)) if (r && (uid === 'owner' ? !r.by : r.by === uid)) ea[l] = r;
    for (const e of eventsFor(uid, x.state, ea, now)) if (!((d.miles || {})[uid] || {})[e.k]) jobs.push({ uid, ...e });
  }));
  if (d.cmdV !== CMD_V) { try { if ((await setCommands()).ok) await mutate((u) => { u.cmdV = CMD_V; return { ok: true }; }, 'users: commands'); } catch (e) { /* в следующий раз */ } }
  if (!jobs.length) return { ok: true, sent: 0 };
  let todo = [];
  const r = await mutate((u) => {   // отметка до отправки: без двойных сообщений; заодно чистим старое
    const m = u.miles = u.miles || {}; todo = jobs.filter((j) => !(m[j.uid] || {})[j.k]); if (!todo.length) return { error: 'уже отправлено' };
    for (const o of Object.values(m)) for (const k of Object.keys(o)) if (o[k] < now - 200 * D) delete o[k];
    todo.forEach((j) => { (m[j.uid] = m[j.uid] || {})[j.k] = now; }); return { ok: true };
  }, 'users: miles');
  if (r.error) return { ok: false, why: r.error };
  const { cfg } = await loadCfg(), fail = [];
  for (const j of todo) {
    let ok = false;
    try { ok = j.uid === 'owner' ? !!(cfg.chat && (await send(cfg.chat, j.text, j.extra)).ok) : await notifyUser(d, j.uid, j.text, { parse_mode: 'HTML', ...(j.extra || {}) }); } catch (e) { /* повторим */ }
    if (!ok) fail.push(j);
  }
  if (fail.length) await mutate((u) => { fail.forEach((j) => { if (u.miles && u.miles[j.uid]) delete u.miles[j.uid][j.k]; }); return { ok: true }; }, 'users: miles retry');
  return { ok: !fail.length, sent: todo.length - fail.length };
}
