// Личный бот владельца (13.12.2026): привязка кабинета к Telegram, личные сигналы, итоги, защита счетов.
// Окружение Vercel: CLUB_BOT_TOKEN (или ME_BOT_TOKEN), PULT_KEY, GH_TOKEN. Состояние: ветка `channel`, me/bot.json.
import crypto from 'crypto';
import { readJson, writeJson, readBig } from './gh';

export const BOT_USER = () => process.env.CLUB_BOT_USERNAME || 'TradingPride_privatLK_bot';
export const SITE = () => process.env.PULT_SITE || 'https://trading-pride-three.vercel.app';
const TOK = () => process.env.ME_BOT_TOKEN || process.env.CLUB_BOT_TOKEN || '';
const hm = (tag) => crypto.createHmac('sha256', process.env.PULT_KEY || '').update(tag).digest('hex');
export const bindCode = () => hm('me-bind').slice(0, 16);
export const hookSecret = () => hm('me-hook').slice(0, 40);
export const DEF = { chat: null, signals: true, reports: true, guard: true, deals: true, sent: {} };

export async function tg(method, body) {
  const r = await fetch(`https://api.telegram.org/bot${TOK()}/${method}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  return r.json();
}
export const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
export const send = (chat, text, extra) => tg('sendMessage', Object.assign({ chat_id: chat, text, parse_mode: 'HTML', disable_web_page_preview: true }, extra || {}));

let lastCfg = null;
// 16.12.2026: раньше при любой ошибке GitHub (лимит запросов) конфиг считался пустым и личные сигналы тихо пропускались.
// Теперь: свежий конфиг; при ошибке последний удачный; если и его нет, чат владельца из CP_OWNER_ID (флаг stale запрещает запись).
let cfgAt = 0, cfgSha = null;
export async function loadCfg() {
  // 16.12.2026: кэш на 45 с — минутные опросы Пульта и сигналы больше не выбирают лимит GitHub API (из-за него личные сигналы тихо пропадали)
  if (lastCfg && Date.now() - cfgAt < 45000 && !process.env.ME_NO_CACHE) return { cfg: Object.assign({}, lastCfg), sha: cfgSha };
  try {
    const { data, sha } = await readJson('me/bot.json', null, 'channel');
    const cfg = Object.assign({}, DEF, data || {}); lastCfg = cfg; cfgAt = Date.now(); cfgSha = sha;
    return { cfg, sha };
  } catch (e) {
    const base = lastCfg || Object.assign({}, DEF, { chat: process.env.CP_OWNER_ID ? Number(process.env.CP_OWNER_ID) : null });
    return { cfg: Object.assign({}, base), sha: null, stale: true };
  }
}
export async function saveCfg(cfg, sha) {
  try { await writeJson('me/bot.json', cfg, sha, 'me bot', 'channel'); return true; } catch (e) { return false; }
}
export async function patchCfg(fn) {
  for (let i = 0; i < 3; i++) {
    const { cfg, sha, stale } = await loadCfg(); if (stale) return null; fn(cfg);
    if (await saveCfg(cfg, sha)) return cfg;
  }
  return null;
}

const TZ = 'Europe/Riga';
export const dayKey = (ms) => new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(ms));
// 17.12.2026: система по магику/комментарию сделки (то же правило, что sysFromMagic в кабинете) и время закрытия «17.12 | 17:50 (UTC+2)»
export function sysFromMagic(mg, cm) {
  mg = +mg || 0; cm = String(cm || '');
  if (mg === 770083) return /PTC/.test(cm) ? 'C' : 'A';
  if (mg === 770082 || mg === 770077) return 'C';
  if (mg === 771001) return 'RNG';
  if (mg >= 26120931 && mg <= 26120935) return 'GOLD5 M' + (mg - 26120930);
  if (mg === 26112602) return 'GOLD';
  if (mg === 26120501) return 'ORB';
  if (mg === 26122330) return 'SMT'; if (mg === 26122320) return 'WAVE'; if (mg === 26122501) return 'JPY'; if (mg === 26122311) return 'NOISE';
  if (mg >= 880700 && mg <= 880799) return 'Другое';
  if (/^PTAN?2?\b|^PTA2|^PTAN/.test(cm)) return 'A'; if (/^PTC/.test(cm)) return 'C'; if (/^ORB/i.test(cm)) return 'ORB'; if (/^NQ-SMT/i.test(cm)) return 'SMT'; if (/^GOLD-WAVE/i.test(cm)) return 'WAVE'; if (/^JPY-DAY/i.test(cm)) return 'JPY'; if (/^NQ-NOISE/i.test(cm)) return 'NOISE';
  { const q = cm.match(/^GFVG\s?([1-5])|GOLD\s?5\s?M?([1-5])/i); if (q) return 'GOLD5 M' + (q[1] || q[2]); if (/^GFVG|GOLD\s?5/i.test(cm)) return 'GOLD5'; }
  if (/^GD\b|^GD\d|^GD_/i.test(cm)) return 'GOLD'; if (/RNG/i.test(cm)) return 'RNG'; if (/GRID/i.test(cm)) return 'Другое';
  if (/GOLD|XAU/i.test(cm)) return 'GOLD'; if (/\bC\b|_C|TypeC/i.test(cm)) return 'C'; if (/\bA\b|_A|TypeA/i.test(cm)) return 'A'; return '';
}
export const sysLabel = (s) => (s === 'A' || s === 'C' ? 'Тип ' + s : String(s).replace(/^(GOLD5) (M[1-5])$/, '$1 ($2)'));
export function dtLabel(ms) {
  const d = new Date(ms); const f = (o) => new Intl.DateTimeFormat('en-GB', Object.assign({ timeZone: TZ }, o)).format(d);
  let z = 'UTC+2'; try { z = new Intl.DateTimeFormat('en-US', { timeZone: TZ, timeZoneName: 'shortOffset' }).formatToParts(d).find((x) => x.type === 'timeZoneName').value.replace('GMT', 'UTC'); } catch (e) { /* UTC+2 */ }
  return f({ day: '2-digit', month: '2-digit' }).replace('/', '.') + ' | ' + f({ hour: '2-digit', minute: '2-digit', hour12: false }) + ' (' + z + ')';
}
export const money = (v, sign) => { const a = Math.abs(v); return (v < 0 ? '−' : sign && v > 0 ? '+' : '') + '$' + a.toLocaleString('en-US', { maximumFractionDigits: a >= 1000 ? 0 : 2 }); };
export const pct = (v) => (v < 0 ? '−' : v > 0 ? '+' : '') + Math.abs(v).toFixed(2) + '%';

let allCache = null, allAt = 0;
export async function loadAll() {
  if (allCache && Date.now() - allAt < 40000) return allCache;
  try { allCache = await loadAll0(); allAt = Date.now(); return allCache; } catch (e) { if (allCache) return allCache; throw e; }
}
async function loadAll0() {
  const [s, e] = await Promise.all([readBig('feed/cabinet.json', null, 'feed'), readBig('feed/cabinet_ea.json', null, 'feed')]);
  return { state: s.data && s.data.state, ea: (e.data && e.data.byLogin) || {} };
}

// Сводка по счетам (та же логика, что M() в кабинете, без интерфейса)
export function summarize(state, ea, now) {
  if (!state) return [];
  const co = (id) => (state.companies || []).find((c) => c.id === id) || { name: id, daily: 5, max: 10, p1: 10, p2: 5 };
  const wd = +((state.set || {}).wd) || 2, out = [];
  for (const a of state.accounts || []) {
    if (a.status === 'planned' || a.status === 'closed' || a.status === 'failed') continue;
    const e = a.login ? ea[String(a.login)] : null; if (!e) continue;
    const c = co(a.co); const sb = +a.startBal || +a.size || 0; if (!sb) continue;
    const ps = a.phaseStart || a.start || 0;
    const tr = (e.trades || []).filter((t) => t.tc * 1000 >= ps && !(a.phaseStart0 && t.tc * 1000 < a.phaseStart0));
    const net = (t) => t.profit + (t.comm || 0) + (t.swap || 0);
    const tk = dayKey(now); const today = tr.filter((t) => dayKey(t.tc * 1000) === tk).reduce((s, t) => s + net(t), 0);
    const wdi = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].indexOf(new Date(now).toLocaleDateString('en-US', { timeZone: TZ, weekday: 'short' }));
    const wk0 = dayKey(now - Math.max(0, wdi) * 86400000);
    const week = tr.filter((t) => dayKey(t.tc * 1000) >= wk0).reduce((s, t) => s + net(t), 0);
    const bal = +e.bal, eq = +e.eq; const pnl = bal - sb;
    const kindName = a.kind === 'personal' ? 'личный' : a.kind === 'funded' ? 'фандед' : 'этап ' + (a.phase === 2 ? 2 : 1);
    const prop = a.kind !== 'personal';
    const tgt = a.kind === 'challenge' ? (a.phase === 2 ? +c.p2 || 5 : +c.p1 || 10) : a.kind === 'funded' ? (a.wd != null && a.wd !== '' ? +a.wd : wd) : 0;   // цель этапа или вывода, % (как в кабинете)
    const floorMax = sb * (1 - c.max / 100), floorDay = (bal - today) - sb * c.daily / 100;
    out.push({ id: a.id, login: String(a.login), name: `${a.kind === 'personal' ? a.broker || 'Личный' : c.name} ${sb >= 1000 ? sb / 1000 + 'k' : sb}${a.name ? ' · ' + a.name : ''}`, kind: a.kind, kindName, prop,
      bal, eq, pnl, pct: pnl / sb * 100, today, week, n: tr.length, ts: e.ts,
      dayUsed: prop ? Math.max(0, Math.min(1, ((bal - today) - eq) / (sb * c.daily / 100))) : 0,
      maxUsed: prop ? Math.max(0, Math.min(1, (sb - Math.min(eq, sb)) / (sb * c.max / 100))) : 0,
      roomDay: eq - floorDay, roomMax: eq - floorMax, dayLim: c.daily, maxLim: c.max,
      co: a.co, status: a.status, phase: a.phase, ps, cs: a.cycleStart || ps, tgt, toT: tgt ? sb * (1 + tgt / 100) - bal : 0, days: new Set(tr.map((t) => dayKey(t.tc * 1000))).size, minDays: +c.minDays || 0, split: +c.split || 80 });
  }
  return out;
}
export const bar = (f) => { const n = Math.round(f * 10); return '▰'.repeat(n) + '▱'.repeat(10 - n); };

// Связь с MT5: данных нет больше 30 минут (тот же порог, что в кабинете и в lib/link.js)
export const STALE_S = 1800;
export const ageTxt = (ts) => { const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)); return m < 1 ? 'только что' : m < 90 ? m + ' мин' : m < 2880 ? Math.round(m / 60) + ' ч' : Math.round(m / 1440) + ' дн.'; };
export const isStale = (s) => !!(s.ts && Date.now() / 1000 - s.ts > STALE_S);
const ageLine = (s) => (isStale(s) ? `⚠️ MT5 не на связи ${ageTxt(s.ts)}, цифры могли устареть` : `<i>данные ${ageTxt(s.ts)}${ageTxt(s.ts) === 'только что' ? '' : ' назад'}</i>`);
// «📊 Мои счета»: баланс, результат и сколько осталось до цели этапа или вывода
function goalLine(s) {
  if (!s.tgt) return '';
  const f = Math.max(0, Math.min(1, s.pnl / (s.bal - s.pnl) * 100 / s.tgt)), what = s.kind === 'funded' ? `вывода (+${s.tgt}%)` : `этапа ${s.phase === 2 ? 2 : 1} (+${s.tgt}%)`;
  if (s.toT <= 0) { const n = Math.max(0, s.minDays - s.days); return `\n🎯 Цель ${what} есть${s.kind === 'challenge' && n ? `, осталось торговых дней: ${n}` : ' ✅'}`; }
  return `\n🎯 До цели ${what}: <b>${money(s.toT)}</b>\n${bar(f)} выполнено ${Math.floor(f * 100)}%`;
}
// 30.12.2026: счета в сообщениях идут разделами: Челлендж, Live · Funded, Личный депозит
export const KINDS = [['challenge', '🏁 Челлендж'], ['funded', '💎 Live · Funded'], ['personal', '🏦 Личный депозит']];
export const kindOf = (s) => (s.kind === 'personal' ? 'personal' : s.kind === 'funded' ? 'funded' : 'challenge');
export const byKind = (L) => KINDS.map(([k, title]) => ({ k, title, items: L.filter((s) => kindOf(s) === k) })).filter((g) => g.items.length);
export const sections = (L, row, sep, tail) => byKind(L).map((g) => `<b>${g.title}</b>${tail ? tail(g.items) : ''}\n${g.items.map(row).join(sep || '\n')}`).join('\n\n');
// Итог периода по типам счетов (blocks из Python: {challenge, funded, personal}): только те типы, что есть у человека
export async function kindTail(blocks, head, data) {
  try {
    const { state, ea } = data || await loadAll(); const have = new Set(lotAccounts(state, ea, Date.now()).map(kindOf));
    const t = KINDS.filter(([k]) => have.has(k) && blocks[k]).map(([k]) => blocks[k]);
    return t.length ? String(head || '\n\n') + t.join('\n\n') : '';
  } catch (e) { return ''; }
}
// кнопки счетов с заголовками разделов; row(s, i) получает номер счёта в исходном списке, hdr: кнопка-заголовок ничего не делает
export const kindRows = (L, row, hdr) => byKind(L).flatMap((g) => [[{ text: `${g.title}`, callback_data: hdr }], ...g.items.map((s) => row(s, L.indexOf(s)))]);
export const statusText = (L) => '📊 <b>Мои счета</b>\n\n' + sections(L, (s) => `${s.pnl >= 0 ? '🟢' : '🔴'} <b>${esc(s.name)}</b>${s.kind === 'challenge' ? ' · ' + s.kindName : ''}\nБаланс ${money(s.bal)} · эквити ${money(s.eq)}\nОт старта ${money(s.pnl, true)} (${pct(s.pct)}) · сделок ${s.n}${goalLine(s)}\n${ageLine(s)}`, '\n\n');
// «📅 Результаты»: сегодня или неделя, переключатель под сообщением (px: префикс кнопок, m: владелец, p: участник)
export function resultsText(L, per) {
  const k = per === 'week' ? 'week' : 'today', tot = L.reduce((a, s) => a + s[k], 0), old = L.filter(isStale);
  return `📅 <b>Результаты · ${k === 'week' ? 'неделя' : 'сегодня'}</b>${k === 'week' ? ' (с понедельника)' : ''}\n\n` + sections(L, (s) => `${s[k] > 0.005 ? '🟢' : s[k] < -0.005 ? '🔴' : '⚪️'} ${esc(s.name)}: <b>${money(s[k], true)}</b> (${pct(s[k] / (s.bal - s.pnl) * 100)})`, '\n', (G) => (G.length > 1 ? ` · ${money(G.reduce((a, s) => a + s[k], 0), true)}` : '')) + `\n\nИтого: <b>${money(tot, true)}</b>` + (old.length ? `\n\n⚠️ MT5 не на связи: ${old.map((s) => esc(s.name) + ' ' + ageTxt(s.ts)).join(', ')}` : '');
}
export const resultsKb = (px, per) => ({ inline_keyboard: [[{ text: (per === 'week' ? '' : '• ') + 'Сегодня', callback_data: px + ':today' }, { text: (per === 'week' ? '• ' : '') + 'Неделя', callback_data: px + ':week' }], [{ text: '🔄 Обновить', callback_data: `${px}:${per === 'week' ? 'week' : 'today'}` }, { text: '⬅️ Меню', callback_data: px + ':menu' }]] });
// Команды бота; CMD_V поднять при изменении списка: lib/miles.js обновит их в Telegram сам
export const CMD_V = 2;
export const setCommands = () => tg('setMyCommands', { commands: [
  { command: 'menu', description: 'Меню' }, { command: 'status', description: 'Мои счета' }, { command: 'today', description: 'Результаты: сегодня и неделя' }, { command: 'guard', description: 'Защита счетов' },
  { command: 'accounts', description: 'Мои лоты' }, { command: 'notify', description: 'Уведомления' }, { command: 'guide', description: 'Инструкция' }] });
// Сделка закрылась в MT5: результат сразу (владелец и участники). Больше пяти сразу: остальные одной строкой
export function dealMsgs(acc, fresh) {
  const net = (t) => t.profit + (t.comm || 0) + (t.swap || 0), ic = (v) => (v > 0.005 ? '🟢' : v < -0.005 ? '🔴' : '🟤'), p = (v) => pct(v / (acc.bal - acc.pnl) * 100), foot = `<i>${esc(acc.name)} · баланс ${money(acc.bal)}</i>`;
  const out = fresh.slice(0, 5).map((t) => `🛎️ ${esc([sysLabel(sysFromMagic(t.magic, t.comment)), dtLabel(t.tc * 1000)].filter(Boolean).join(' · '))}\n\n${ic(net(t))} <b>${esc(t.sym)}</b> ${t.side === 'sell' ? '🔻 SHORT' : '▲ LONG'} · ${t.lot} лота\nЗакрыта: <b>${money(net(t), true)}</b> (${p(net(t))})\n${foot}`);
  const rest = fresh.slice(5), v = rest.reduce((a, t) => a + net(t), 0);
  if (rest.length) out.push(`🛎️ Ещё закрыто сделок: ${rest.length}\n\n${ic(v)} Итог по ним: <b>${money(v, true)}</b> (${p(v)})\n${foot}`);
  return out;
}
// Предупреждения «лимит выбран на 50 / 80 / 100%» (владелец и участники). S — уже отправленные пороги: дневной раз в день, общий снова после восстановления.
export function guardMsgs(acc, S, now) {
  const msgs = []; let dirty = false;
  const tk = dayKey(now), left = (v) => (v > 0 ? `До лимита осталось ${money(v)}` : v > -1 ? 'Лимит выбран полностью' : `Лимит превышен на ${money(-v)}`);
  for (const k of Object.keys(S)) if (/^d:/.test(k) && !k.includes(tk)) { delete S[k]; dirty = true; }
  const lv = (f) => (f >= 1 ? 100 : f >= 0.8 ? 80 : f >= 0.5 ? 50 : 0);
  const dl = lv(acc.dayUsed), ml = lv(acc.maxUsed);
  for (const L of [50, 80, 100]) {
    const kd = `d:${acc.id}:${tk}:${L}`, km = `m:${acc.id}:${L}`;
    if (dl >= L && !S[kd]) { S[kd] = 1; dirty = true; if (dl === L) msgs.push(`${L >= 100 ? '⛔️' : L >= 80 ? '🔴' : '🟡'} <b>Защита · ${esc(acc.name)}</b>\nДневной лимит использован на <b>${L}%</b> ${bar(acc.dayUsed)}\n${left(acc.roomDay)}${L >= 80 ? '\nЛучше остановить торговлю на сегодня.' : ''}`); }
    if (ml >= L && !S[km]) { S[km] = 1; dirty = true; if (ml === L) msgs.push(`${L >= 100 ? '⛔️' : L >= 80 ? '🔴' : '🟡'} <b>Защита · ${esc(acc.name)}</b>\nОбщая просадка использована на <b>${L}%</b> ${bar(acc.maxUsed)}\n${left(acc.roomMax)}${L >= 80 ? '\nСнизь риск или сделай паузу.' : ''}`); }
  }
  for (const L of [50, 80, 100]) if (acc.maxUsed < (L === 50 ? 0.4 : L === 80 ? 0.7 : 0.9) && S[`m:${acc.id}:${L}`]) { delete S[`m:${acc.id}:${L}`]; dirty = true; }
  return { msgs, dirty };
}

// Хук приёма данных советника (cabinet.js, раз в минуту): закрытые сделки и предупреждения защиты.
export async function onEa(login, prev, rec) {
  const { cfg, sha } = await loadCfg(); if (!cfg.chat || !prev) return;
  const now = Date.now();
  const seen = new Set((prev.trades || []).map((t) => t.pos));
  const fresh = (rec.trades || []).filter((t) => !seen.has(t.pos) && t.tc * 1000 > now - 6 * 3600e3);
  const risk = Number(rec.eq) < Number(rec.bal) * 0.998 || Number(rec.bal) < Number(prev.bal) - 0.01;
  if (!(cfg.deals && fresh.length) && !(cfg.guard && risk)) return;
  const { state, ea } = await loadAll().catch(() => ({}));
  if (!state) return;
  const all = summarize(state, Object.assign({}, ea, { [login]: rec }), now);
  const acc = all.find((s) => s.login === String(login)); if (!acc) return;
  const msgs = []; let dirty = false;
  if (cfg.deals) msgs.push(...dealMsgs(acc, fresh));
  if (cfg.guard && acc.prop) {
    const g = guardMsgs(acc, cfg.sent || (cfg.sent = {}), now); msgs.push(...g.msgs); dirty = g.dirty;
  }
  if (dirty) await saveCfg(cfg, sha);
  for (const m of msgs) await send(cfg.chat, m);
}

// ---------- Лоты по счетам для личных сигналов ----------
// 23.12.2026: расчёт как в советнике PultPortfolio по рабочим сетам: Challenge v1.56 ORB11+GOLD5, Funded_GOLD5_v1.61_C0.5, личный TP_Personal_v3 (26.12.2026).
const GF_BASE = { M1: 0.40, M2: 0.30, M3: 0.75, M4: 0.50, M5: 0.35 };
const GF_W = { challenge: 2, funded: 1, personal: 4.5 };
const RISK = {
  challenge: { A: 1.5, C: 0.75, RNG: 0.7875, GOLD: 0.375, ORB: 0.2, SMT: 0, WAVE: 0, JPY: 0 },   // 24.12.2026: C 1,5 → 0,75 (10 окон MT5)
  funded: { A: 1.575, C: 0.7875, RNG: 0.590625, GOLD: 0.375, ORB: 0.2, SMT: 0.3, WAVE: 0.5, JPY: 0.2 },   // 24.12.2026: SMT и WAVE, 25.12.2026: JPY — только на Funded
  personal: { A: 7.875, C: 7.875, RNG: 2.95312, GOLD: 1.875, ORB: 0, SMT: 1.5, WAVE: 2.5, JPY: 1.5 },   // 26.12.2026: личный v3 (NOISE 2% и сетка только в советнике)
};
// dd: просадка баланса от пика % → множитель A/C; rdd: то же для RNG; ser: 3 SL подряд A+C; gf: просадка группы GOLD5 % → множитель;
// pause/resume: пауза новых A, C, RNG ниже старта на N % и возврат; day/total: дневной и общий стоп; cushion: запас дневного бюджета; news: минуты вокруг красной новости
const PROP = { dd: [3, 0.5], rdd: [3, 0.6], ser: 0.5, gf: [4, 0.33], pause: 5, resume: 2, day: 3, total: 8.5, cushion: 0.4, friday: 1260, news: 0 };
const RULES = {
  challenge: PROP,
  funded: Object.assign({}, PROP, { total: 8, news: 6, orbFvg: true }),
  personal: { dd: [5, 0.6], rdd: [3, 0.6], ser: 0.5, gf: [4, 0.33], pause: 0, day: 0, total: 0, cushion: 0, friday: 0, news: 0 },
};
// 26.12.2026: остановка привязана к лимиту компании: общий стоп не глубже 85% её общего лимита (10% → 8,5%, 8% → 6,8%), дневной не глубже 75% дневного
export function rulesFor(s) {
  const R = RULES[s.kind === 'personal' ? 'personal' : s.kind === 'funded' ? 'funded' : 'challenge'], r1 = (v) => Math.round(v * 100) / 100;
  if (s.kind === 'personal') return R;
  return Object.assign({}, R, { total: s.maxLim > 0 ? Math.min(R.total, r1(s.maxLim * 0.85)) : R.total, day: s.dayLim > 0 ? Math.min(R.day, r1(s.dayLim * 0.75)) : R.day });
}
// если расчётный лот меньше 0.01: советник берёт 0.01, пока риск не больше N целей (0 = пропускает вход)
const MINLOT = { RNG: 2, GOLD: 1.6, ORB: 1.6, SMT: 1.6, WAVE: 1.6, JPY: 1.6 };
const LOWVOL = { A: 0.4, RNG: 0.4 };   // спокойный рынок (Reg_A_Low, Reg_RG_Low)

export function riskPct(sys, kind, model, sym) {
  const t = RISK[kind] || RISK.challenge;
  if (sys === 'GOLD5') return (GF_BASE[model] || 0.35) * (GF_W[kind] || 1);
  return (t[sys] || 0) * (sys === 'A' && sym === 'USDJPY' ? 1.5 : 1);
}
const ALIAS = { US100: 'NAS100', USTEC: 'NAS100', NDX100: 'NAS100', SP500: 'US500', SPX500: 'US500', DJ30: 'US30', DJI30: 'US30', WS30: 'US30', DAX40: 'GER40', DE40: 'GER40', GER30: 'GER40', DAX: 'GER40', FTSE100: 'UK100', GOLD: 'XAUUSD' };
export const boldFunded = (h) => String(h).replace(/Только Funded аккаунты|Только Funded и личный депозит/g, '<b>$&</b>');   // h уже прошёл esc()
// 24.12.2026: сообщения SMT и WAVE идут только тем, у кого среди выбранных счетов есть Funded или личный депозит (26.12.2026)
export const fundedOnly = (t) => /^[^\n]*(?:^|\s)(?:SMT|WAVE|JPY) ·/.test(String(t || ''));
export const hasFunded = (cfg, data) => pickedAccounts(cfg || {}, lotAccounts(data.state, data.ea, Date.now())).some((s) => s.kind === 'funded' || s.kind === 'personal');
export const canonSym = (s) => { const x = String(s || '').toUpperCase().replace(/[.#_-].*$/, ''); return ALIAS[x] || x; };
// Доллары за 1.0 хода цены на 1 лот: по закрытым сделкам счёта (точно для брокера), иначе оценка.
const PV_FALLBACK = { XAUUSD: 100, NAS100: 1, US30: 1, US500: 1, GER40: 1.1, UK100: 1.3, EURUSD: 100000, AUDUSD: 100000, GBPUSD: 100000, USDJPY: 640 };
const IDX = ['NAS100', 'US30', 'US500', 'GER40', 'UK100'];
function learnedPv(sym, trades) {
  const v = [];
  for (const t of trades || []) {
    if (canonSym(t.sym) !== sym || !t.lot) continue;
    const mv = (t.close - t.open) * (t.side === 'sell' ? -1 : 1);
    if (Math.abs(mv) < 1e-9 || Math.abs(t.profit) < 1) continue;   // мелкий результат округлён до цента и даёт неточную цену пункта
    const x = t.profit / (t.lot * mv); if (isFinite(x) && x > 0) v.push(x);
  }
  if (!v.length) return 0; v.sort((a, b) => a - b); return v[Math.floor(v.length / 2)];
}
export function pointValue(sym0, trades, co, px) {   // px: цена входа, для USDJPY пункт считаем по курсу
  const sym = canonSym(sym0), l = learnedPv(sym, trades); if (l) return { pv: l, learned: true };
  const f = sym === 'USDJPY' && px > 0 ? 100000 / px : PV_FALLBACK[sym]; if (!f) return null;
  if (!IDX.includes(sym)) return { pv: f, learned: false };
  // размер контракта индексов у брокера бывает 10 вместо 1: смотрим по другим индексам этого счёта
  let k = co === 'fundednext' ? 10 : 1;
  for (const s of IDX) { const p = learnedPv(s, trades); if (p) { const r = p / PV_FALLBACK[s]; k = r > 4 ? 10 : r < 0.25 ? 0.1 : 1; break; } }
  return { pv: f * k, learned: false };
}

// Все счета для лотов: с MT5 по данным советника, без MT5 по балансу из кабинета (ручной или стартовый)
export function lotAccounts(state, ea, now) {
  if (!state) return [];
  const L = summarize(state, ea, now), have = new Set(L.map((s) => s.id)), out = [];
  for (const a of state.accounts || []) {
    if (a.status === 'planned' || a.status === 'closed' || a.status === 'failed') continue;
    const sb = +a.startBal || +a.size || 0; if (!sb) continue;
    const c = (state.companies || []).find((x) => x.id === a.co) || { name: a.co };
    const base = { co: a.co, start: sb, ps: a.phaseStart || a.start || 0, target: a.kind === 'challenge' ? (a.phase === 2 ? +c.p2 || 5 : +c.p1 || 10) : 0 };
    const s = L.find((x) => x.id === a.id);
    if (s) { out.push(Object.assign({}, s, base)); continue; }
    const bal = a.balManual != null && a.balManual !== '' ? +a.balManual : sb;
    out.push(Object.assign({ id: a.id, login: '', name: `${a.co === 'personal' ? a.broker || 'Личный' : c.name} ${sb >= 1000 ? sb / 1000 + 'k' : sb}${a.name ? ' · ' + a.name : ''}`, kind: a.kind, prop: a.kind !== 'personal', dayLim: +c.daily || 0, maxLim: +c.max || 0, bal, eq: bal, pnl: bal - sb, today: 0, nomt5: true }, base));
  }
  return out;
}
// cfg.off: выключенные счета. Новые счета получают лоты сами (раньше хранился список включённых, и новые счета в него не попадали)
export const pickedAccounts = (cfg, list) => list.filter((s) => !(cfg.off || []).includes(s.id));
export function toggleAcct(c, id) { const o = c.off || []; c.off = o.includes(id) ? o.filter((i) => i !== id) : o.concat(id); delete c.accts; }

const netOf = (t) => (+t.profit || 0) + (+t.comm || 0) + (+t.swap || 0);
// Состояние защиты счёта по его сделкам: то, что советник держит в памяти (пик, серия, пауза, просадка GOLD5)
export function guardState(s, trades, kind) {
  const R = RULES[kind], tr = (trades || []).filter((t) => t.tc * 1000 >= s.ps).sort((a, b) => a.tc - b.tc);
  let bal = s.bal - tr.reduce((q, t) => q + netOf(t), 0), peak = Math.max(bal, s.start), pause = false;
  const step = () => { if (!R.pause) return; if (!pause && bal < s.start * (1 - R.pause / 100) - 1e-9) pause = true; else if (pause && bal >= s.start * (1 - (R.pause - R.resume) / 100) - 1e-9) pause = false; };
  step(); for (const t of tr) { bal += netOf(t); if (bal > peak) peak = bal; step(); }
  let streak = 0, cum = 0, pk = 0; const from = Date.now() / 1000 - 120 * 86400;
  for (const t of (trades || []).slice().sort((a, b) => a.tc - b.tc)) {
    const y = sysFromMagic(t.magic, t.comment), n = netOf(t);
    if ((y === 'A' || y === 'C') && t.tc >= from) { const b = s.bal * RISK[kind][y] / 100; if (n > 0.15 * b) streak = 0; else if (n < -0.2 * b) streak++; }
    if (/^GOLD5/.test(y)) { cum += n; if (cum > pk) pk = cum; }
  }
  return { dd: peak > 0 ? (peak - s.bal) / peak * 100 : 0, peak, streak, pause, gdd: (pk - cum) / s.start * 100, gneed: (pk - cum) - RULES[kind].gf[0] / 100 * s.start };
}
// Раздел «Защита»: какие ограничения системы действуют на счёте сейчас и когда снимутся (23.12.2026).
// full = владелец (пороги и названия систем). Участникам только режим, без параметров системы.
export function guardLines(s, rec, full) {
  const kind = s.kind === 'personal' ? 'personal' : s.kind === 'funded' ? 'funded' : 'challenge';
  const R = rulesFor(s), g = guardState(s, (rec && rec.trades) || [], kind), low = Math.min(s.eq, s.bal), day0 = s.bal - s.today;
  const totalAt = R.total ? s.start * (1 - R.total / 100) : 0, dayAt = R.day ? day0 * (1 - R.day / 100) : 0;
  const stop = R.total && low < totalAt, day = R.day && low < dayAt, goal = s.target && s.bal >= s.start * (1 + s.target / 100);
  const ddOn = g.dd >= R.dd[0], rOn = g.dd >= R.rdd[0], serOn = g.streak >= 3, gfOn = g.gdd >= R.gf[0];
  if (s.prop && s.maxLim > 0 && s.maxLim < 5) return '⚪️ Лоты для этой компании не считаем: слишком маленький лимит';
  if (!full) return stop ? '⛔️ Режим: торговля остановлена' : day ? '⛔️ Режим: пауза до завтра' : goal ? '🎯 Режим: цель этапа есть, новые входы не нужны'
    : g.pause ? '⏸ Режим: часть сигналов на паузе, пока баланс не восстановится' : ddOn || rOn || serOn || gfOn ? '🟡 Режим: риск временно снижен защитой' : '🟢 Режим: обычный';
  if (full === 'short') {   // строка для списка счетов: только то, что сработало
    if (stop) return `⛔️ Общий стоп −${R.total}%: торговля остановлена`; if (day) return `⛔️ Дневной стоп −${R.day}%: до завтра не входим`;
    if (goal) return '🎯 Цель этапа есть, новые входы не нужны';
    const q = []; if (g.pause) q.push('⏸ A, C, RNG выключены');
    else { const m = (ddOn ? R.dd[1] : 1) * (serOn ? R.ser : 1); if (m < 1) q.push(`🟡 A и C: риск ×${+m.toFixed(2)}`); if (rOn) q.push(`🟡 RNG: риск ×${R.rdd[1]}`); }
    if (gfOn) q.push(`🟡 GOLD5: риск ×${R.gf[1]}`);
    return q.length ? q.join('\n') : '🟢 Ограничений нет, риск обычный';
  }
  const o = [], up = (v) => `${money(v)} (ещё ${money(Math.max(0, v - s.bal), true)})`, n = (v) => v.toFixed(1) + '%', x = (v) => '×' + v;
  if (R.pause) { const on = s.start * (1 - R.pause / 100), back = s.start * (1 - (R.pause - R.resume) / 100);
    o.push(g.pause ? `⏸ <b>A, C, RNG выключены</b>: баланс опускался ниже ${money(on)} (−${R.pause}%)\n     Вернутся с баланса ${up(back)}` : `🟢 A, C, RNG работают. Выключатся ниже ${money(on)} (−${R.pause}%)`); }
  o.push(ddOn ? `🟡 <b>A и C: риск ${x(R.dd[1])}</b>, просадка от пика ${n(g.dd)}\n     Обычный риск с баланса ${up(g.peak * (1 - R.dd[0] / 100))}` : `🟢 A и C: просадка от пика ${n(g.dd)} из ${R.dd[0]}%, дальше риск ${x(R.dd[1])}`);
  o.push(rOn ? `🟡 <b>RNG: риск ${x(R.rdd[1])}</b>, просадка от пика ${n(g.dd)}\n     Обычный риск с баланса ${up(g.peak * (1 - R.rdd[0] / 100))}` : `🟢 RNG: просадка от пика ${n(g.dd)} из ${R.rdd[0]}%, дальше риск ${x(R.rdd[1])}`);
  o.push(serOn ? `🟡 <b>${g.streak} стопа подряд (A и C): риск ещё ${x(R.ser)}</b>\n     До первой прибыльной сделки` : `🟢 Стопов подряд (A и C): ${g.streak} из 3, после третьего риск ${x(R.ser)}`);
  o.push(gfOn ? `🟡 <b>GOLD5: риск ${x(R.gf[1])}</b>, просадка GOLD5 ${n(g.gdd)}\n     Обычный риск, когда GOLD5 отыграет ${money(g.gneed)}` : `🟢 GOLD5: просадка ${n(g.gdd)} из ${R.gf[0]}%, дальше риск ${x(R.gf[1])}`);
  if (R.day) o.push(day ? `⛔️ <b>Дневной стоп −${R.day}%</b>: до завтра не входим` : `🟢 Дневной стоп −${R.day}%: осталось ${money(low - dayAt)}`);
  if (R.total) o.push(stop ? `⛔️ <b>Общий стоп −${R.total}%</b>: торговля остановлена` : `${low - totalAt < s.start * 0.015 ? '🟠' : '🟢'} Общий стоп −${R.total}% (${money(totalAt)}): осталось ${money(low - totalAt)}`);
  const orb = (RISK[kind].ORB ? ', ORB' : '') + (RISK[kind].SMT ? ', SMT, WAVE, JPY' : '') + (kind === 'personal' ? ', NOISE' : '');
  const now = stop || day ? 'ничего' : goal ? 'ничего, цель этапа есть' : (g.pause ? '' : 'A, C, RNG, ') + 'GOLD, GOLD5' + orb;
  return '<b>Правила системы</b>\n' + o.join('\n') + `\n▶️ Сейчас торгуют: <b>${now}</b>`;
}
const srvMin = (now) => { const p = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date(now)).reduce((o, x) => (o[x.type] = x.value, o), {}); return { d: p.weekday, m: (+p.hour % 24) * 60 + +p.minute }; };

// Решение по одному счёту: {skip, why} или {lot, rp, risk, cut, est}. why/cut — подробности для владельца; участникам текст общий.
export function planLot(sig, s, rec, now) {
  const kind = s.kind === 'personal' ? 'personal' : s.kind === 'funded' ? 'funded' : 'challenge';
  const R = rulesFor(s), sys = sig.sys, trades = (rec && rec.trades) || [];
  let rp = riskPct(sys, kind, sig.model, canonSym(sig.sym));
  if (!rp) return { skip: 'none' };
  if (kind !== 'personal' && s.maxLim > 0 && s.maxLim < 5) return { skip: 'co' };   // лимит слишком мал для риска системы (Topstep)
  const g = guardState(s, trades, kind), ac = sys === 'A' || sys === 'C', day0 = s.bal - s.today;
  if (R.total && Math.min(s.eq, s.bal) < s.start * (1 - R.total / 100)) return { skip: 'stop', why: `общий стоп −${R.total}%` };
  if (R.day && Math.min(s.eq, s.bal) < day0 * (1 - R.day / 100)) return { skip: 'day', why: `дневной стоп −${R.day}%` };
  if (s.target && s.bal >= s.start * (1 + s.target / 100)) return { skip: 'target', why: `цель +${s.target}% достигнута` };
  if (R.friday) { const t = srvMin(now); if ((t.d === 'Fri' && t.m >= R.friday) || t.d === 'Sat' || t.d === 'Sun') return { skip: 'weekend' }; }
  if (g.pause && (ac || sys === 'RNG')) return { skip: 'pause', why: `до баланса ${money(s.start * (1 - (R.pause - R.resume) / 100))}, сейчас ${money(s.bal)}` };
  if (R.news && (sig.news || []).some((t) => Math.abs(t * 1000 - now) <= R.news * 60000)) return { skip: 'news' };
  if (R.orbFvg && sys === 'ORB' && (sig.fu_block || []).length) {
    if (!sig.order && sig.fu_block.includes(sig.side)) return { skip: 'filter', why: 'встречный FVG H1' };
    if (sig.order && sig.fu_block.length > 1) return { skip: 'filter', why: 'встречный FVG H1 с обеих сторон' };
  }
  const cut = [], mul = (k, w) => { rp *= k; cut.push(`${w} ×${k}`); };
  if ((ac || sys === 'SMT' || sys === 'WAVE' || sys === 'JPY') && g.dd >= R.dd[0]) mul(R.dd[1], `просадка от пика ${g.dd.toFixed(1)}%`);
  if (ac && g.streak >= 3) mul(R.ser, `${g.streak} SL подряд`);
  if (sys === 'RNG' && g.dd >= R.rdd[0]) mul(R.rdd[1], `просадка от пика ${g.dd.toFixed(1)}%`);
  if (sys === 'GOLD5' && g.gdd >= R.gf[0]) mul(R.gf[1], `просадка GOLD5 ${g.gdd.toFixed(1)}%`);
  if (sig.reg === -1 && LOWVOL[sys]) mul(LOWVOL[sys], 'спокойный рынок');
  const pv = pointValue(sig.sym, trades, s.co, sig.entry); if (!pv) return { skip: 'nodata' };
  const per = Math.abs(sig.entry - sig.sl) * pv.pv;
  const goal = (sys === 'RNG' ? s.start : s.bal) * rp / 100;   // RNG считается от стартового депозита, остальные от текущего баланса
  let lot = Math.floor(goal / per / 0.01 + 1e-9) / 100;
  if (lot < 0.01) { if (0.01 * per > goal * (MINLOT[sys] || 0)) return { skip: 'small' }; lot = 0.01; }
  // дневной бюджет: риск открытых сделок + новой не должен доходить до дневного стопа
  if (R.cushion && rec) {
    let open = 0;
    for (const o of rec.open || []) { const y = sysFromMagic(o.magic, o.comment); if (!y || y === 'Другое' || !o.sl) continue; const p = pointValue(o.sym, trades, s.co); if (p) open += Math.max(0, (o.side === 'sell' ? o.sl - o.cur : o.cur - o.sl) * p.pv * o.lot); }
    const room = s.eq - day0 * (1 - R.day / 100) - day0 * R.cushion / 100 - open;
    if (lot * per > room) { lot = Math.floor(room / per / 0.01 + 1e-9) / 100; if (lot < 0.01) return { skip: 'guard', why: 'дневной бюджет риска занят' }; cut.push('дневной бюджет риска'); }
  }
  return { lot, risk: lot * per, rp: lot * per / s.bal * 100, cut, est: !pv.learned, only: sig.order && R.orbFvg && (sig.fu_block || []).length === 1 ? (sig.fu_block[0] === 'buy' ? 'SELL STOP' : 'BUY STOP') : '' };
}
const SKIP = { co: 'лот не считаем: у этой компании слишком маленький лимит, нужен отдельный расчёт', none: 'не торгуется на этом типе счёта', pause: '⏸ пауза, не входим', day: '⏸ пауза до завтра, не входим', stop: '⛔️ торговля остановлена, не входим', guard: 'не входим, риск на сегодня уже занят', target: '🎯 цель этапа есть, не входим', weekend: 'не входим, выходные', news: '⏸ важная новость, не входим', filter: 'не входим на этом счёте', small: 'не входим, даже 0.01 лота даёт слишком большой риск', nodata: 'нет данных по инструменту' };
export async function lotsBlock(sig, cfg, data, opt) {
  const { state, ea } = data || await loadAll(); const now = Date.now(), full = !!(opt && opt.full);
  const sel = pickedAccounts(cfg, lotAccounts(state, ea, now));
  if (!sel.length || !(Math.abs(sig.entry - sig.sl) > 0)) return '';
  const rows = sel.filter((s) => !['SMT', 'WAVE', 'JPY'].includes(sig.sys) || s.kind === 'funded' || s.kind === 'personal'), line = (s) => {
    const r = planLot(sig, s, s.login ? ea[s.login] : null, now), n = `• <b>${esc(s.name)}</b> — `;
    if (r.skip) return n + SKIP[r.skip] + (full && r.why ? (r.skip === 'pause' ? ' ' + esc(r.why) : ` (${esc(r.why)})`) : '');
    const notes = [r.cut.length ? (full ? r.cut.join(', ') : 'риск снижен защитой') : '', s.nomt5 ? 'MT5 не подключён, расчёт от ' + money(s.bal) : r.est ? 'оценка' : '', isStale(s) ? `⚠️ MT5 не на связи ${ageTxt(s.ts)}, лот может быть неточным` : ''].filter(Boolean);
    return `${n}<b>${r.lot.toFixed(2)}</b> лота · ${r.rp.toFixed(2)}% = ${money(r.risk)}${r.only ? ` · только ${r.only}` : ''}${notes.length ? `\n   <i>${esc(notes.join(' · '))}</i>` : ''}`;
  };
  if (!rows.length) return '';
  return `\n\n💼 <b>Лоты по твоим счетам</b>\n\n${sections(rows, line)}`;
}
// Текст сигнала для личного бота: без общих процентов и таблицы лотов «10k → …», они заменены лотами по счетам
export const ownText = (t) => String(t).replace(/^[^\n]{0,4}Лот по размеру счёта[^\n:]*:[^\n]*\n(?:[ \t]+\d+k\s*→[^\n]*\n?)+\n?/m, '')
  .replace(/^[^\n]{0,4}Риск:\s*(?:Челлендж|Funded|1R)[^\n]*\n?/m, '').replace(/^([^\n]{0,4})Риск:\s*[\d.,]+%\s*депозита(?:\.[ \t]+|\.?[ \t]*(?:\n|$))/m, (m, a) => (/\.[ \t]+$/.test(m) ? a : '')).trimEnd();
