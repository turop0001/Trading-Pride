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
  if (mg >= 880700 && mg <= 880799) return 'Другое';
  if (/^PTAN?2?\b|^PTA2|^PTAN/.test(cm)) return 'A'; if (/^PTC/.test(cm)) return 'C'; if (/^ORB/i.test(cm)) return 'ORB';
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
  const out = [];
  for (const a of state.accounts || []) {
    if (a.status === 'planned' || a.status === 'closed' || a.status === 'failed') continue;
    const e = a.login ? ea[String(a.login)] : null; if (!e) continue;
    const c = co(a.co); const sb = +a.startBal || +a.size || 0; if (!sb) continue;
    const ps = a.phaseStart || a.start || 0;
    const tr = (e.trades || []).filter((t) => t.tc * 1000 >= ps && !(a.phaseStart0 && t.tc * 1000 < a.phaseStart0));
    const net = (t) => t.profit + (t.comm || 0) + (t.swap || 0);
    const tk = dayKey(now); const today = tr.filter((t) => dayKey(t.tc * 1000) === tk).reduce((s, t) => s + net(t), 0);
    const wd = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].indexOf(new Date(now).toLocaleDateString('en-US', { timeZone: TZ, weekday: 'short' }));
    const wk0 = dayKey(now - Math.max(0, wd) * 86400000);
    const week = tr.filter((t) => dayKey(t.tc * 1000) >= wk0).reduce((s, t) => s + net(t), 0);
    const bal = +e.bal, eq = +e.eq; const pnl = bal - sb;
    const kindName = a.kind === 'personal' ? 'личный' : a.kind === 'funded' ? 'фандед' : 'этап ' + (a.phase === 2 ? 2 : 1);
    const prop = a.kind !== 'personal';
    const floorMax = sb * (1 - c.max / 100), floorDay = (bal - today) - sb * c.daily / 100;
    out.push({ id: a.id, login: String(a.login), name: `${c.name} ${sb >= 1000 ? sb / 1000 + 'k' : sb}${a.name ? ' · ' + a.name : ''}`, kind: a.kind, kindName, prop,
      bal, eq, pnl, pct: pnl / sb * 100, today, week, n: tr.length, ts: e.ts,
      dayUsed: prop ? Math.max(0, Math.min(1, ((bal - today) - eq) / (sb * c.daily / 100))) : 0,
      maxUsed: prop ? Math.max(0, Math.min(1, (sb - Math.min(eq, sb)) / (sb * c.max / 100))) : 0,
      roomDay: eq - floorDay, roomMax: eq - floorMax, dayLim: c.daily, maxLim: c.max });
  }
  return out;
}
export const bar = (f) => { const n = Math.round(f * 10); return '▰'.repeat(n) + '▱'.repeat(10 - n); };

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
  if (cfg.deals) for (const t of fresh) {
    const net = t.profit + (t.comm || 0) + (t.swap || 0);
    msgs.push(`🛎️ ${esc([sysLabel(sysFromMagic(t.magic, t.comment)), dtLabel(t.tc * 1000)].filter(Boolean).join(' · '))}\n\n${net > 0.005 ? '🟢' : net < -0.005 ? '🔴' : '🟤'} <b>${esc(t.sym)}</b> ${t.side === 'sell' ? '🔻 SHORT' : '▲ LONG'} · ${t.lot} лота\nЗакрыта: <b>${money(net, true)}</b> (${pct(net / (acc.bal - acc.pnl) * 100)})\n<i>${esc(acc.name)} · баланс ${money(acc.bal)}</i>`);
  }
  if (cfg.guard && acc.prop) {
    const tk = dayKey(now); const S = cfg.sent || (cfg.sent = {});
    for (const k of Object.keys(S)) if (/^d:/.test(k) && !k.includes(tk)) { delete S[k]; dirty = true; }
    const lv = (f) => (f >= 1 ? 100 : f >= 0.8 ? 80 : f >= 0.5 ? 50 : 0);
    const dl = lv(acc.dayUsed), ml = lv(acc.maxUsed);
    for (const L of [50, 80, 100]) {
      const kd = `d:${acc.id}:${tk}:${L}`, km = `m:${acc.id}:${L}`;
      if (dl >= L && !S[kd]) { S[kd] = 1; dirty = true; if (dl === L) msgs.push(`${L >= 100 ? '⛔️' : L >= 80 ? '🔴' : '🟡'} <b>Защита · ${esc(acc.name)}</b>\nДневной лимит использован на <b>${L}%</b> ${bar(acc.dayUsed)}\nДо лимита осталось ${money(acc.roomDay)}${L >= 80 ? '\nЛучше остановить торговлю на сегодня.' : ''}`); }
      if (ml >= L && !S[km]) { S[km] = 1; dirty = true; if (ml === L) msgs.push(`${L >= 100 ? '⛔️' : L >= 80 ? '🔴' : '🟡'} <b>Защита · ${esc(acc.name)}</b>\nОбщая просадка использована на <b>${L}%</b> ${bar(acc.maxUsed)}\nДо лимита осталось ${money(acc.roomMax)}${L >= 80 ? '\nСнизь риск или сделай паузу.' : ''}`); }
    }
    for (const L of [50, 80, 100]) if (acc.maxUsed < (L === 50 ? 0.4 : L === 80 ? 0.7 : 0.9) && S[`m:${acc.id}:${L}`]) { delete S[`m:${acc.id}:${L}`]; dirty = true; }
  }
  if (dirty) await saveCfg(cfg, sha);
  for (const m of msgs) await send(cfg.chat, m);
}

// ---------- Лоты по выбранным счетам для личных сигналов ----------
// Риск модуля в % баланса по типу счёта (профили из Пульта: A 2% / 1,5%, RNG, GOLD, ORB, GOLD5 = база модели × вес счёта)
const GF_BASE = { M1: 0.40, M2: 0.30, M3: 0.75, M4: 0.50, M5: 0.35 };
const GF_W = { challenge: 2, funded: 1, personal: 3 };
// Риски из финальных сетов советника (ОСНОВНАЯ, 11.12.2026): Challenge ORB11+GOLD5 ×2, Funded_GOLD5_v1.61_C0.5 (C вдвое меньше A), Личный L3 ×5 + GOLD5 ×3 (без ORB).
const RISK = {
  challenge: { A: 1.5, C: 1.5, RNG: 0.7875, GOLD: 0.375, ORB: 0.2 },
  funded: { A: 1.575, C: 0.7875, RNG: 0.590625, GOLD: 0.375, ORB: 0.2 },
  personal: { A: 7.875, C: 7.875, RNG: 2.95312, GOLD: 1.875, ORB: 0 },
};
export function riskPct(sys, kind, model, sym) {
  const t = RISK[kind] || RISK.challenge;
  if (sys === 'GOLD5') return (GF_BASE[model] || 0.35) * (GF_W[kind] || 1);
  return (t[sys] || 0) * (sys === 'A' && sym === 'USDJPY' ? 1.5 : 1);
}
// Доллары за 1.0 хода цены на 1 лот. Лучше всего — по собственным закрытым сделкам счёта (точно для брокера), иначе оценка.
const PV_FALLBACK = { XAUUSD: 100, NAS100: 1, US30: 1, US500: 1, GER40: 1.1, UK100: 1.3, EURUSD: 100000, AUDUSD: 100000, GBPUSD: 100000, USDJPY: 640 };
export function pointValue(sym, trades) {
  const v = [];
  for (const t of trades || []) {
    if (t.sym !== sym || !t.lot) continue;
    const mv = (t.close - t.open) * (t.side === 'sell' ? -1 : 1);
    if (Math.abs(mv) < 1e-9) continue;
    const x = t.profit / (t.lot * mv);
    if (isFinite(x) && x > 0) v.push(x);
  }
  if (v.length >= 3) { v.sort((a, b) => a - b); return { pv: v[Math.floor(v.length / 2)], learned: true }; }
  return PV_FALLBACK[sym] ? { pv: PV_FALLBACK[sym], learned: false } : null;
}
export const MULTS = [0.5, 0.75, 1, 1.25, 1.5, 2];
export function pickedAccounts(cfg, list) {
  const sel = Array.isArray(cfg.accts) ? list.filter((s) => cfg.accts.includes(s.id)) : list;
  return sel;
}
export async function lotsBlock(sig, cfg, data, opt) {
  const { state, ea } = data || await loadAll();
  const list = summarize(state, ea, Date.now());
  const sel = pickedAccounts(cfg, list);
  if (!sel.length) return Array.isArray(cfg.accts) ? '' : '';
  const dist = Math.abs(sig.entry - sig.sl); if (!dist) return '';
  const rows = [];
  for (const s of sel) {
    const kind = s.kind === 'personal' ? 'personal' : s.kind === 'funded' ? 'funded' : 'challenge';
    const mult = (cfg.mult || {})[s.id] || 1;
    const rp = riskPct(sig.sys, kind, sig.model, sig.sym) * mult;
    const pv = pointValue(sig.sym, (ea[s.login] || {}).trades);
    if (opt && opt.skipSys && opt.skipSys.includes(sig.sys)) { rows.push(`• ${esc(s.name)} — лот ${esc(sig.sys)} смотри в Пульте/сообщении сигнала`); continue; }
    if (!rp) { rows.push(`• ${esc(s.name)} — ${esc(sig.sys)} на этом типе счёта не торгуется`); continue; }
    if (!pv) { rows.push(`• ${esc(s.name)} — нет данных по ${esc(sig.sym)}`); continue; }
    const risk = s.bal * rp / 100;
    const lot = Math.floor(risk / (dist * pv.pv) / 0.01 + 1e-9) * 0.01;
    const m = mult !== 1 ? ` ×${mult}` : '';
    rows.push(lot < 0.01 ? `• ${esc(s.name)} — лот меньше 0.01, пропусти` : `• <b>${esc(s.name)}</b> — <b>${lot.toFixed(2)}</b> лота · риск ${rp.toFixed(2)}% = ${money(risk)}${m}${pv.learned ? '' : ' (оценка)'}`);
  }
  return `\n\n💼 <b>Лоты по твоим счетам</b>\n${rows.join('\n')}`;
}
