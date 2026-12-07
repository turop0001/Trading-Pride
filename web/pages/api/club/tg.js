// Бот клуба Trading Pride (@TradingPride_privatLK_bot): регистрация по приглашению, согласие, счета, ключ моста, статус.
// Окружение Vercel: CLUB_BOT_TOKEN, CLUB_WEBHOOK_SECRET, CLUB_SETUP_KEY, CLUB_ADMIN_SECRET, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, (CLUB_BOT_USERNAME).
// Один раз: /api/club/tg?setup=1&k=<CLUB_SETUP_KEY> — регистрирует веб-хук, команды, описание.
const crypto = require('crypto');
const db = require('../../../lib/club/db');
const { FIRMS, buildGuard } = require('../../../lib/club/rules');
const { MODE_TEXT } = require('../../../lib/club/guard');
const { tg, send, edit, answer, kb } = require('../../../lib/club/tg');

const CONSENT_VERSION = '2026-12-07';
const CONSENT = 'Прежде чем начать, прочитай и подтверди.\n\nВсе сообщения этого бота это субъективные рекомендации и расчёты по правилам системы, а не инвестиционный совет. Риск потери средств, в том числе блокировки счёта компанией, есть всегда. Все решения о сделках я принимаю сам и сам отвечаю за них.';
const WARN = '\n\nВнимание: у твоей компании есть правила про копирование сигналов и одинаковые сделки на разных счетах. Проверь их на сайте компании.';
const MENU = kb([[{ text: '➕ Добавить счёт', callback_data: 'm:add' }, { text: '📊 Статус', callback_data: 'm:status' }], [{ text: '🔑 Ключ моста', callback_data: 'm:keys' }, { text: 'ℹ️ Помощь', callback_data: 'm:help' }]]);
const HELP = 'Бот клуба Trading Pride.\n\nЧто можно:\n/menu — меню\n/status — баланс, эквити и режим защиты по счетам\n/add — добавить счёт\n/keys — получить новый ключ моста\n\nПо каждому счёту бот считает режим защиты (понижение риска, пауза, стопы) по правилам системы. Данные приходят от советника-моста на твоём MT5. Он только отправляет баланс и сделки и никогда не торгует.';

const sha = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');
const host = (req) => (req.headers['x-forwarded-host'] || req.headers.host || '').split(',')[0];
const fmt = (n) => Number(n).toLocaleString('en-US', { maximumFractionDigits: 2 });
const BOT = () => process.env.CLUB_BOT_USERNAME || 'TradingPride_privatLK_bot';

async function getMember(uid) { const r = await db.select('members', { tg_user_id: 'eq.' + uid, select: '*', limit: 1 }); return r && r[0]; }
const setState = (m, state) => db.update('members', { id: 'eq.' + m.id }, { state });

async function showMenu(chat, text) { return send(chat, text || 'Главное меню.', MENU); }

async function askConsent(chat) {
  return send(chat, CONSENT, kb([[{ text: '✅ Согласен', callback_data: 'c:yes' }], [{ text: 'Не согласен', callback_data: 'c:no' }]]));
}

async function newInviteCode(note, by) {
  const A = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let code = ''; const b = crypto.randomBytes(8);
  for (let i = 0; i < 8; i++) code += A[b[i] % A.length];
  await db.insert('invites', [{ code, created_by: String(by), note: note || null, expires_at: new Date(Date.now() + 14 * 86400000).toISOString() }]);
  return code;
}

async function register(from, chat, code) {
  const rows = await db.select('invites', { code: 'eq.' + String(code).toUpperCase().trim(), select: '*', limit: 1 });
  const inv = rows && rows[0];
  if (!inv || inv.used_by || (inv.expires_at && Date.parse(inv.expires_at) < Date.now())) {
    return send(chat, 'Код не подошёл: он неверный, уже использован или просрочен. Запроси новый у администратора клуба.');
  }
  const m = (await db.insert('members', [{ tg_user_id: from.id, tg_chat_id: chat, tg_username: from.username || null, display_name: [from.first_name, from.last_name].filter(Boolean).join(' ') || null }]))[0];
  await db.update('invites', { code: 'eq.' + inv.code }, { used_by: m.id, used_at: new Date().toISOString() });
  return askConsent(chat);
}

function firmButtons() {
  const ids = Object.keys(FIRMS);
  const rows = []; for (let i = 0; i < ids.length; i += 2) rows.push(ids.slice(i, i + 2).map((id) => ({ text: FIRMS[id].name, callback_data: 'f:' + id })));
  return kb(rows);
}

async function listAccounts(m) { return db.select('accounts', { member_id: 'eq.' + m.id, status: 'neq.closed', select: '*', order: 'created_at.asc' }); }

async function finishAccount(m, chat, req, st) {
  const firm = FIRMS[st.firm]; const prog = st.program ? firm.programs[st.program] : null;
  const kind = firm.kind;
  const daily = kind === 'prop' ? (st.daily != null ? st.daily : prog && prog.daily != null ? prog.daily : null) : null;
  const max = kind === 'prop' ? (st.max != null ? st.max : prog && prog.max != null ? prog.max : null) : null;
  const guard = buildGuard(kind, daily, max);
  let title = `${firm.name}${prog && st.program !== 'custom' ? ' ' + prog.name : ''} ${fmt(st.deposit)}`; const existing = (await listAccounts(m)).map((a) => a.title);
  for (let i = 2; existing.includes(title); i++) title = title.replace(/ #\d+$/, '') + ' #' + i;
  const key = 'tpk_' + crypto.randomBytes(24).toString('hex');
  const acc = (await db.insert('accounts', [{ member_id: m.id, title, firm: st.firm, program: st.program || null, kind, phase: kind === 'personal' ? 'personal' : null, initial_balance: st.deposit,
    daily_loss_pct: daily, max_loss_pct: max, max_loss_type: prog ? prog.type : 'static', guard, bridge_key_hash: sha(key) }]))[0];
  await db.insert('guard_state', [{ account_id: acc.id, peak_balance: st.deposit }], { onConflict: 'account_id', merge: true });
  await setState(m, {});
  const base = `https://${host(req)}`;
  let t = `Счёт добавлен: ${title}.\n\nПороги защиты: ` + (kind === 'prop'
    ? `дневной стоп ${guard.day_stop_pct != null ? guard.day_stop_pct + '%' : 'нет'}, общий стоп ${guard.total_stop_pct}%, пауза ${guard.pause_pct}%, возврат при ${guard.pause_pct - guard.resume_pct}%, понижение риска при просадке ${guard.dd_thresh_pct}%.`
    : `понижение риска при просадке ${guard.dd_thresh_pct}% (коэффициент ${guard.dd_mult}).`);
  if (guard.preliminary) t += '\nПороги для таких лимитов предварительные: проверены тестами только на лимитах 10%/5%.';
  t += `\n\nКлюч моста (показывается один раз, никому не передавай):\n${key}\n\nАдрес сервера для советника:\n${base}/api/club/bridge\n\nКак подключить:\n1. Скачай советник: ${base}/club/PultClient_v1_00.mq5 и положи в MQL5/Experts, скомпилируй в MetaEditor.\n2. В MT5: Сервис, Настройки, Советники: включи «Разрешить WebRequest» и добавь адрес сервера выше.\n3. Перетащи PultClient на любой график, впиши ключ и адрес сервера.\n\nСоветник не торгует и пароли не использует.`;
  if (firm.warn) t += WARN;
  return send(chat, t, MENU);
}

async function statusText(m) {
  const accs = await listAccounts(m);
  if (!accs.length) return 'Счетов пока нет. Нажми «Добавить счёт».';
  const out = [];
  for (const a of accs) {
    const g = ((await db.select('guard_state', { account_id: 'eq.' + a.id, select: '*', limit: 1 })) || [])[0];
    const s = ((await db.select('balance_snapshots', { account_id: 'eq.' + a.id, select: 'balance,equity,ts', order: 'ts.desc', limit: 1 })) || [])[0];
    let line = `${a.title}\n`;
    if (!s) line += 'Данных от моста ещё нет. Проверь, что советник запущен.';
    else {
      const ago = Math.round((Date.now() - Date.parse(s.ts)) / 60000);
      const pl = (Number(s.balance) - Number(a.initial_balance)) / Number(a.initial_balance) * 100;
      line += `Баланс ${fmt(s.balance)}, эквити ${fmt(s.equity)} (${pl >= 0 ? '+' : ''}${pl.toFixed(2)}% от старта)\n${MODE_TEXT[(g && g.mode) || 'normal']}`;
      if (g && g.reason) line += `\n${g.reason}`;
      line += `\nДанные обновлены ${ago < 1 ? 'только что' : ago + ' мин назад'}${ago > 15 ? '. Мост давно молчит, проверь MT5.' : '.'}`;
    }
    out.push(line);
  }
  return out.join('\n\n');
}

async function onMessage(msg, req) {
  const chat = msg.chat.id; if (msg.chat.type !== 'private') return;
  const text = (msg.text || '').trim(); const from = msg.from;
  let m = await getMember(from.id);
  const cmd = text.startsWith('/') ? text.split(/\s+/)[0].split('@')[0].toLowerCase() : '';
  const arg = text.split(/\s+/).slice(1).join(' ');
  if (cmd === '/admin' && arg && arg === process.env.CLUB_ADMIN_SECRET) {
    if (!m) m = (await db.insert('members', [{ tg_user_id: from.id, tg_chat_id: chat, tg_username: from.username || null, display_name: from.first_name || null, is_admin: true }]))[0];
    else await db.update('members', { id: 'eq.' + m.id }, { is_admin: true });
    return m.consent_at ? showMenu(chat, 'Права администратора выданы. /invite выдаёт код приглашения.') : askConsent(chat);
  }
  if (!m) {
    const code = cmd === '/start' ? arg : cmd ? '' : text;
    if (code) return register(from, chat, code);
    return send(chat, 'Это закрытый бот клуба Trading Pride. Отправь код приглашения, который выдал администратор.');
  }
  if (m.tg_chat_id !== chat) await db.update('members', { id: 'eq.' + m.id }, { tg_chat_id: chat });
  if (!m.consent_at) return askConsent(chat);
  if (cmd === '/invite' && m.is_admin) {
    const code = await newInviteCode(arg, from.id);
    return send(chat, `Код приглашения (действует 14 дней, один раз):\n${code}\n\nСсылка: https://t.me/${BOT()}?start=${code}`);
  }
  if (cmd === '/start' || cmd === '/menu') return showMenu(chat);
  if (cmd === '/help') return send(chat, HELP, MENU);
  if (cmd === '/status') return send(chat, await statusText(m), MENU);
  if (cmd === '/add') { await setState(m, {}); return send(chat, 'Выбери компанию:', firmButtons()); }
  if (cmd === '/keys') return keysMenu(m, chat);
  const st = m.state || {};
  if (st.step) {
    const v = parseFloat(text.replace(/[\s,]/g, (c) => (c === ',' ? '.' : '')));
    if (st.step === 'deposit') {
      if (!isFinite(v) || v < 100 || v > 10000000) return send(chat, 'Введи начальный депозит числом, например 10000.');
      st.deposit = v; delete st.step;
      return nextAsk(m, chat, req, st);
    }
    if (st.step === 'daily') {
      if (!isFinite(v) || v < 0.5 || v > 20) return send(chat, 'Введи дневной лимит в процентах, например 5.');
      st.daily = v; delete st.step; return nextAsk(m, chat, req, st);
    }
    if (st.step === 'max') {
      if (!isFinite(v) || v < 1 || v > 50) return send(chat, 'Введи общий лимит просадки в процентах, например 10.');
      st.max = v; delete st.step; return nextAsk(m, chat, req, st);
    }
  }
  return showMenu(chat);
}

// После депозита спрашиваем недостающие лимиты, затем создаём счёт
async function nextAsk(m, chat, req, st) {
  const firm = FIRMS[st.firm]; const prog = st.program ? firm.programs[st.program] : null;
  if (firm.kind === 'prop' && prog) {
    if (prog.ask && st.daily === undefined && prog.daily === undefined && prog.askDaily !== false) { st.step = 'daily'; await setState(m, st); return send(chat, 'Введи дневной лимит убытка твоей программы в процентах (например 5). Если дневного лимита нет, напиши 20.'); }
    if (prog.askMax && st.max === undefined) { st.step = 'max'; await setState(m, st); return send(chat, 'Введи общий лимит просадки в процентах (например 10).'); }
  }
  return finishAccount(m, chat, req, st);
}

async function keysMenu(m, chat) {
  const accs = await listAccounts(m);
  if (!accs.length) return send(chat, 'Сначала добавь счёт.', MENU);
  return send(chat, 'Для какого счёта выдать новый ключ? Старый ключ перестанет работать.', kb(accs.map((a) => [{ text: a.title, callback_data: 'k:' + a.id }])));
}

async function onCallback(cb, req) {
  const chat = cb.message.chat.id; const mid = cb.message.message_id; const d = cb.data || '';
  let m = await getMember(cb.from.id);
  if (!m) { await answer(cb.id); return; }
  if (d === 'c:yes') {
    await db.update('members', { id: 'eq.' + m.id }, { consent_at: new Date().toISOString(), consent_version: CONSENT_VERSION, consent_text: CONSENT });
    await answer(cb.id, 'Принято'); await edit(chat, mid, 'Согласие принято.');
    return showMenu(chat, 'Добро пожаловать в клуб Trading Pride. Добавь свой первый счёт.');
  }
  if (d === 'c:no') { await answer(cb.id); return edit(chat, mid, 'Без согласия бот работать не может. Вернёшься — отправь /start.'); }
  if (!m.consent_at) { await answer(cb.id); return askConsent(chat); }
  await answer(cb.id);
  if (d === 'm:menu') return showMenu(chat);
  if (d === 'm:help') return send(chat, HELP, MENU);
  if (d === 'm:status') return send(chat, await statusText(m), MENU);
  if (d === 'm:keys') return keysMenu(m, chat);
  if (d === 'm:add') { await setState(m, {}); return send(chat, 'Выбери компанию:', firmButtons()); }
  if (d.startsWith('f:')) {
    const id = d.slice(2); const f = FIRMS[id]; if (!f) return;
    if (f.kind === 'personal') { await setState(m, { step: 'deposit', firm: id }); return send(chat, `${f.name}. Введи начальный депозит числом (например 5000).`); }
    const ids = Object.keys(f.programs);
    return send(chat, `${f.name}. Выбери программу:`, kb(ids.map((p) => [{ text: f.programs[p].name, callback_data: `p:${id}:${p}` }])));
  }
  if (d.startsWith('p:')) {
    const [, id, p] = d.split(':'); const f = FIRMS[id]; if (!f || !f.programs[p]) return;
    await setState(m, { step: 'deposit', firm: id, program: p });
    return send(chat, `${f.name}, ${f.programs[p].name}. Введи начальный размер счёта числом (например 10000).`);
  }
  if (d.startsWith('k:')) {
    const accs = await listAccounts(m); const a = accs.find((x) => x.id === d.slice(2)); if (!a) return;
    const key = 'tpk_' + crypto.randomBytes(24).toString('hex');
    await db.update('accounts', { id: 'eq.' + a.id }, { bridge_key_hash: sha(key), mt5_login: null, mt5_server: null });
    return send(chat, `Новый ключ для «${a.title}» (старый больше не работает):\n${key}\n\nАдрес сервера:\nhttps://${host(req)}/api/club/bridge`);
  }
}

async function setup(req, res) {
  const base = `https://${host(req)}`;
  const o = {};
  o.webhook = await tg('setWebhook', { url: `${base}/api/club/tg`, secret_token: process.env.CLUB_WEBHOOK_SECRET, allowed_updates: ['message', 'callback_query'] });
  o.commands = await tg('setMyCommands', { commands: [{ command: 'menu', description: 'Меню' }, { command: 'status', description: 'Баланс и режим защиты' }, { command: 'add', description: 'Добавить счёт' }, { command: 'keys', description: 'Новый ключ моста' }, { command: 'help', description: 'Помощь' }] });
  o.about = await tg('setMyDescription', { description: 'Личный кабинет клуба Trading Pride. Расчёты по правилам системы для твоих счетов. Не инвестиционная рекомендация, решения принимаешь сам.' });
  o.short = await tg('setMyShortDescription', { short_description: 'Кабинет клуба Trading Pride' });
  return res.status(200).json(o);
}

async function handler(req, res) {
  try {
    if (req.method === 'GET') {
      if (req.query.setup && req.query.k && process.env.CLUB_SETUP_KEY && req.query.k === process.env.CLUB_SETUP_KEY) return setup(req, res);
      return res.status(200).send('ok');
    }
    if (req.method !== 'POST') return res.status(405).end();
    if (!process.env.CLUB_WEBHOOK_SECRET || req.headers['x-telegram-bot-api-secret-token'] !== process.env.CLUB_WEBHOOK_SECRET) return res.status(401).end();
    const u = req.body || {};
    try {
      if (u.message) await onMessage(u.message, req);
      else if (u.callback_query) await onCallback(u.callback_query, req);
    } catch (e) { console.error('club tg', e.message); }
    return res.status(200).json({ ok: true });
  } catch (e) { console.error('club tg top', e.message); return res.status(200).json({ ok: true }); }
}

module.exports = handler;
