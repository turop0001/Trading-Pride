// Личный бот-кабинет владельца (@TradingPride_privatLK_bot): приветствие, меню, статус счетов, итоги, уведомления, инструкция.
// Один раз: /api/me/bot?setup=1&k=<ключ Пульта> — веб-хук, команды, описание. Привязка: кнопка «Подключить Telegram» в Настройках кабинета.
import { keyOk } from '../../../lib/auth';
import { loadUsers, mutate } from '../../../lib/users';
import { tgBindCheck } from '../../../lib/mgr';
import { notifyWork } from '../../../lib/work';
import { onCallback as pCallback, onText as pText, findByChat, isPremium, MENU as PMENU, HEAD as PHEAD } from '../../../lib/pbot';
import { tg, send, esc, loadCfg, patchCfg, loadAll, summarize, bindCode, hookSecret, BOT_USER, SITE, money, pct, bar, MULTS, pickedAccounts, lotAccounts, toggleAcct, guardLines } from '../../../lib/me';

const HEAD = '🦁 <b>Trading Pride</b> · личный кабинет';
const MENU = (cfg) => ({ inline_keyboard: [
  [{ text: '📊 Мои счета', callback_data: 'm:status' }, { text: '📅 Сегодня', callback_data: 'm:today' }],
  [{ text: '🗓 Неделя', callback_data: 'm:week' }, { text: '🛡 Защита', callback_data: 'm:guard' }],
  [{ text: '💼 Счета для лотов', callback_data: 'm:accts' }, { text: '🔔 Уведомления', callback_data: 'm:notify' }],
  [{ text: '📖 Инструкция', callback_data: 'm:guide' }],
  [{ text: '🌐 Открыть кабинет', url: `${SITE()}/c/${process.env.PULT_KEY}` }],
] });
const BACK = { inline_keyboard: [[{ text: '⬅️ Меню', callback_data: 'm:menu' }]] };
const WELCOME = `${HEAD}\n\nПривет! Бот привязан к твоему кабинету. Теперь всё важное приходит сюда лично:\n\n` +
  '🔔 <b>Сигналы Пульта</b> — входы, вынос, перенос стопа, TP / SL / БУ\n' +
  '💼 <b>Сделки по твоим счетам</b> — закрылась сделка, сразу результат\n' +
  '🛡 <b>Защита счёта</b> — предупреждение, когда дневной лимит или общая просадка приближаются к границе\n' +
  '💼 <b>Лоты под твои счета</b> — в каждом сигнале расчёт лота для выбранных счетов\n' +
  '🧾 <b>Итоги дня и недели</b> — картинкой и цифрами\n\nВыбери раздел в меню ниже.';
const GUIDE = `📖 <b>Как пользоваться</b>\n\n` +
  '<b>1. Что приходит само</b>\nСигналы Пульта (A, RNG, GOLD, GOLD5, ORB; SMT, WAVE и JPY только для Funded), результаты закрытых сделок по твоим счетам, предупреждения защиты, отчёты дня и недели. Ничего нажимать не нужно.\n\n' +
  '<b>2. Меню</b>\n📊 Мои счета — баланс, эквити, результат от старта\n📅 Сегодня — результат дня по каждому счёту\n🗓 Неделя — результат с понедельника\n🛡 Защита — сколько осталось до лимитов и какие правила системы сейчас действуют, подробности по кнопке счёта\n🔔 Уведомления — включить или выключить каждый тип\n\n' +
  '<b>3. Команды</b>\n/menu · /status · /today · /week · /guard · /accounts · /notify · /guide\n\n' +
  '<b>4. Лоты</b>\nВ сигнале входа под текстом идёт блок «Лоты по твоим счетам»: лот = риск системы × баланс счёта / стоп в деньгах. Счета выбираются в меню 💼, а множитель риска (×0.5 … ×2) можно задать каждому счёту. Стоимость пункта берётся из твоих же закрытых сделок по символу, пока их мало — стоит пометка «оценка».\n\n<b>5. Данные счетов</b>\nБаланс и сделки берутся из кабинета: советник CabinetSync на MT5 шлёт их раз в минуту. Если счёта нет в списке, проверь, что у него в кабинете указан логин MT5.\n\n' +
  '<b>6. Важно</b>\nСообщения — это расчёт по правилам системы, не инвестиционная рекомендация. Решения по сделкам принимаешь сам.';

const cur = (s) => s.pnl >= 0 ? '🟢' : '🔴';
async function snap() { const { state, ea } = await loadAll(); return summarize(state, ea, Date.now()); }
const ago = (ts) => { const m = Math.round((Date.now() / 1000 - ts) / 60); return m < 1 ? 'только что' : m < 90 ? m + ' мин назад' : Math.round(m / 60) + ' ч назад'; };

async function statusText() {
  const L = await snap(); if (!L.length) return '📊 Счетов с подключённым MT5 пока нет. В кабинете укажи логин MT5 в карточке счёта.';
  return '📊 <b>Мои счета</b>\n\n' + L.map((s) => `${cur(s)} <b>${esc(s.name)}</b> · ${s.kindName}\nБаланс ${money(s.bal)} · эквити ${money(s.eq)}\nОт старта ${money(s.pnl, true)} (${pct(s.pct)}) · сделок ${s.n}\n<i>данные ${ago(s.ts)}</i>`).join('\n\n');
}
async function todayText() {
  const L = await snap(); if (!L.length) return '📅 Нет данных по счетам.';
  const tot = L.reduce((a, s) => a + s.today, 0);
  return '📅 <b>Сегодня</b>\n\n' + L.map((s) => `${s.today >= 0 ? '🟢' : '🔴'} ${esc(s.name)}: <b>${money(s.today, true)}</b> (${pct(s.today / (s.bal - s.pnl) * 100)})`).join('\n') + `\n\nИтого: <b>${money(tot, true)}</b>`;
}
async function weekText() {
  const L = await snap(); if (!L.length) return '🗓 Нет данных по счетам.';
  const tot = L.reduce((a, s) => a + s.week, 0);
  return '🗓 <b>Неделя</b> (с понедельника)\n\n' + L.map((s) => `${s.week >= 0 ? '🟢' : '🔴'} ${esc(s.name)}: <b>${money(s.week, true)}</b> (${pct(s.week / (s.bal - s.pnl) * 100)})`).join('\n') + `\n\nИтого: <b>${money(tot, true)}</b>`;
}
// 🛡 Защита: список счетов коротко, по кнопке счёта подробности, «К счетам» возвращает список
async function guardView(id) {
  const { state, ea } = await loadAll(); const L = lotAccounts(state, ea, Date.now()).filter((s) => !s.nomt5);
  if (!L.length) return { text: '🛡 Счетов с подключённым MT5 пока нет.', kb: BACK };
  const dot = (s) => (s.dayUsed >= .8 || s.maxUsed >= .8 ? '🔴' : s.dayUsed >= .5 || s.maxUsed >= .5 ? '🟡' : '🟢');
  const head = (s) => `${dot(s)} <b>${esc(s.name)}</b> · ${s.kindName} · ${money(s.bal)}`;
  const s = id && L.find((x) => String(x.id) === id);
  if (s) return { text: `🛡 <b>Защита счёта</b>\n\n${head(s)}\n` + (s.prop ? `День (лимит ${s.dayLim}%): ${bar(s.dayUsed)} ${Math.round(s.dayUsed * 100)}% · осталось ${money(s.roomDay)}\nОбщая (лимит ${s.maxLim}%): ${bar(s.maxUsed)} ${Math.round(s.maxUsed * 100)}% · осталось ${money(s.roomMax)}\n` : '') + '\n' + guardLines(s, ea[s.login], true) + `\n\n<i>данные ${ago(s.ts)}</i>`,
    kb: { inline_keyboard: [[{ text: '🔄 Обновить', callback_data: 'g:' + s.id }, { text: '⬅️ К счетам', callback_data: 'm:guard' }]] } };
  return { text: '🛡 <b>Защита счетов</b>\n\n' + L.map((x) => head(x) + '\n' + guardLines(x, ea[x.login], 'short')).join('\n\n') + '\n\nНажми на счёт, чтобы открыть подробности.',
    kb: { inline_keyboard: [...L.map((x) => [{ text: `${dot(x)} ${x.name} · подробнее`, callback_data: 'g:' + x.id }]), [{ text: '🔄 Обновить', callback_data: 'm:guard' }, { text: '⬅️ Меню', callback_data: 'm:menu' }]] } };
}
const mfmt = (m) => '×' + m;
async function acctsView(cfg) {
  const { state, ea } = await loadAll(); const list = lotAccounts(state, ea, Date.now());
  if (!list.length) return { text: '💼 Счетов пока нет.', kb: BACK };
  const sel = pickedAccounts(cfg, list).map((s) => s.id);
  const rows = list.map((s, i) => [{ text: `${sel.includes(s.id) ? '✅' : '⬜️'} ${s.name}`, callback_data: `a:${i}` },
    { text: `⚙️ риск ${mfmt((cfg.mult || {})[s.id] || 1)}`, callback_data: `x:${i}` }]);
  rows.push([{ text: '⬅️ Меню', callback_data: 'm:menu' }]);
  return { text: '💼 <b>Счета для лотов</b>\n\nОтмеченные счета получают расчёт лота в каждом сигнале, новые счета добавляются сами. «Риск ×» умножает риск системы для этого счёта (×1 = как в Пульте).', kb: { inline_keyboard: rows }, list };
}
function notifyView(cfg) {
  const on = (k) => (cfg[k] ? '✅' : '⬜️');
  return { text: `🔔 <b>Уведомления</b>\n\nНажми, чтобы включить или выключить:`, kb: { inline_keyboard: [
    [{ text: `${on('signals')} Сигналы Пульта`, callback_data: 't:signals' }],
    [{ text: `${on('deals')} Закрытые сделки по счетам`, callback_data: 't:deals' }],
    [{ text: `${on('guard')} Защита счетов`, callback_data: 't:guard' }],
    [{ text: `${on('reports')} Итоги дня и недели`, callback_data: 't:reports' }],
    [{ text: '⬅️ Меню', callback_data: 'm:menu' }]] } };
}

async function body(cmd) {
  if (cmd === 'status') return statusText(); if (cmd === 'today') return todayText();
  if (cmd === 'week') return weekText(); return '';
}


// ---- Участники клуба (15.12.2026): тот же бот «TP | Кабинет», личное меню и сигналы с лотами по их счетам
const P_WELCOME = `${PHEAD}\n\nПривет! Telegram подключён к твоему кабинету. Что дальше:\n\n1️⃣ <b>Счета.</b> В кабинете добавь счёт и укажи логин MT5, чтобы я видел баланс и считал лоты.\n2️⃣ <b>CabinetSync.</b> Подключи советник к MT5, инструкция в кабинете, раздел «Инструкция».\n3️⃣ <b>Лоты.</b> Нажми «Счета для лотов» и отметь счета, по которым нужен расчёт.\n\nДальше сигналы входа будут приходить сюда с лотами по твоим счетам. Если что-то не получается, нажми «Написать менеджеру», поможем с подключением.`;
const P_NOPLAN = 'Личное меню доступно с активным тарифом Премиум. Оформить или продлить можно в кабинете или у менеджера в боте «TP | Менеджер».';
const P_LINK = `${PHEAD}\n\nЭто личный бот участников клуба. Чтобы подключить его, открой кабинет → <b>Настройки</b> → «Подключить Telegram» и нажми Start здесь по ссылке.`;
async function onParticipant(msg, cmd, arg) {
  const chat = msg.chat.id;
  const bm = /^b_(\S+)/.exec(arg || '');
  if (cmd === 'start' && bm) {
    const uid = tgBindCheck(bm[1]);
    if (!uid) return send(chat, 'Ссылка привязки неверная или устарела. Открой кабинет и нажми «Подключить Telegram» заново.');
    const id = String((msg.from && msg.from.id) || chat);
    const r = await mutate((x) => { const u = x.users && x.users[uid]; if (!u) return { error: 1 }; u.tgchat = id; if (!u.tgid) u.tgid = id; u.kbot = true; return { ok: true, prem: isPremium(u), name: u.name || u.login }; }, 'users: tg bind (cabinet bot)');
    if (!r || !r.ok) return send(chat, 'Не нашёл твой кабинет. Открой кабинет и нажми «Подключить Telegram» заново.');
    try { await notifyWork('clients', '🔗 Участник привязал «TP | Кабинет»: ' + (r.name || uid) + (msg.from && msg.from.username ? ' @' + msg.from.username : '') + (r.prem ? ' (Премиум)' : ' (без Премиума)')); } catch (e) { /* не критично */ }
    return send(chat, r.prem ? P_WELCOME : P_NOPLAN, r.prem ? { reply_markup: PMENU() } : undefined);
  }
  const { d } = await loadUsers(true); const f = findByChat(d, chat);
  if (!f) return send(chat, P_LINK);
  const [uid, u] = f;
  if (!u.kbot) { try { await mutate((x) => { if (x.users && x.users[uid]) x.users[uid].kbot = true; return { ok: true }; }, 'users: kbot'); } catch (e) { /* не критично */ } }
  if (!isPremium(u)) return send(chat, P_NOPLAN);
  if (cmd === 'start') return send(chat, P_WELCOME, { reply_markup: PMENU() });
  if (await pText(msg, d, tg)) return;
  return send(chat, `${PHEAD}\n\nВыбери раздел:`, { reply_markup: PMENU() });
}

async function onMessage(msg) {
  if (msg.chat.type !== 'private') return;
  const chat = msg.chat.id; const text = (msg.text || '').trim();
  const cmd = text.startsWith('/') ? text.split(/\s+/)[0].split('@')[0].slice(1).toLowerCase() : '';
  const arg = text.split(/\s+/).slice(1).join(' ');
  const { cfg } = await loadCfg();
  if (cmd === 'start' && arg && arg === bindCode()) {
    if (cfg.chat && cfg.chat !== chat) return send(chat, 'Бот уже привязан к другому аккаунту.');
    await patchCfg((c) => { c.chat = chat; });
    return send(chat, WELCOME, { reply_markup: MENU(cfg) });
  }
  if (!cfg.chat || cfg.chat !== chat) return onParticipant(msg, cmd, arg);
  if (cmd === 'start') return send(chat, WELCOME, { reply_markup: MENU(cfg) });
  if (cmd === 'menu') return send(chat, `${HEAD}\n\nВыбери раздел:`, { reply_markup: MENU(cfg) });
  if (cmd === 'guide' || cmd === 'help') return send(chat, GUIDE, { reply_markup: BACK });
  if (cmd === 'accounts') { const v = await acctsView(cfg); return send(chat, v.text, { reply_markup: v.kb }); }
  if (cmd === 'notify') { const v = notifyView(cfg); return send(chat, v.text, { reply_markup: v.kb }); }
  if (cmd === 'guard') { const v = await guardView(); return send(chat, v.text, { reply_markup: v.kb }); }
  if (['status', 'today', 'week'].includes(cmd)) return send(chat, await body(cmd), { reply_markup: BACK });
  return send(chat, `${HEAD}\n\nВыбери раздел:`, { reply_markup: MENU(cfg) });
}

async function onCallback(cb) {
  const chat = cb.message.chat.id; const mid = cb.message.message_id; const d = cb.data || '';
  const { cfg } = await loadCfg();
  if (!cfg.chat || cfg.chat !== chat) { await pCallback(cb, tg); return; }   // участники клуба
  await tg('answerCallbackQuery', { callback_query_id: cb.id });
  const edit = (text, kb) => tg('editMessageText', { chat_id: chat, message_id: mid, text, parse_mode: 'HTML', disable_web_page_preview: true, reply_markup: kb });
  if (d === 'm:menu') return edit(`${HEAD}\n\nВыбери раздел:`, MENU(cfg));
  if (d === 'm:guide') return edit(GUIDE, BACK);
  if (d === 'm:accts') { const v = await acctsView(cfg); return edit(v.text, v.kb); }
  if (d.startsWith('a:') || d.startsWith('x:')) {
    const v0 = await acctsView(cfg); const s = v0.list && v0.list[+d.slice(2)]; if (!s) return;
    const c = await patchCfg((x) => {
      if (d[0] === 'a') toggleAcct(x, s.id);
      else { x.mult = x.mult || {}; const i = MULTS.indexOf(x.mult[s.id] || 1); x.mult[s.id] = MULTS[(i + 1) % MULTS.length]; }
    });
    const v = await acctsView(c || cfg); return edit(v.text, v.kb);
  }
  if (d === 'm:notify') { const v = notifyView(cfg); return edit(v.text, v.kb); }
  if (d.startsWith('t:')) {
    const k = d.slice(2); if (!['signals', 'deals', 'guard', 'reports'].includes(k)) return;
    const c = await patchCfg((x) => { x[k] = !x[k]; }); const v = notifyView(c || cfg); return edit(v.text, v.kb);
  }
  if (d === 'm:guard' || d.startsWith('g:')) {
    try { const v = await guardView(d.startsWith('g:') ? d.slice(2) : ''); return edit(v.text, v.kb); }
    catch (e) { return edit('Не получилось прочитать данные кабинета. Попробуй чуть позже.', BACK); }
  }
  if (d.startsWith('m:')) {
    await edit('⏳ Считаю…', BACK);
    try { return edit(await body(d.slice(2)), { inline_keyboard: [[{ text: '🔄 Обновить', callback_data: d }, { text: '⬅️ Меню', callback_data: 'm:menu' }]] }); }
    catch (e) { return edit('Не получилось прочитать данные кабинета. Попробуй чуть позже.', BACK); }
  }
}

async function setup(req, res) {
  const base = `https://${(req.headers['x-forwarded-host'] || req.headers.host || '').split(',')[0]}`;
  const o = {};
  o.webhook = await tg('setWebhook', { url: `${base}/api/me/bot`, secret_token: hookSecret(), allowed_updates: ['message', 'callback_query'] });
  o.commands = await tg('setMyCommands', { commands: [
    { command: 'menu', description: 'Меню' }, { command: 'status', description: 'Мои счета' }, { command: 'today', description: 'Результат за сегодня' },
    { command: 'week', description: 'Результат за неделю' }, { command: 'guard', description: 'Защита счетов' },
    { command: 'accounts', description: 'Счета для лотов' }, { command: 'notify', description: 'Уведомления' }, { command: 'guide', description: 'Инструкция' }] });
  o.about = await tg('setMyDescription', { description: 'Личный кабинет Trading Pride: сигналы Пульта, результаты сделок, защита счетов и итоги дня и недели прямо в Telegram.' });
  o.short = await tg('setMyShortDescription', { short_description: 'Личные сигналы и кабинет Trading Pride' });
  o.menu = await tg('setChatMenuButton', { menu_button: { type: 'commands' } });
  return res.status(200).json(o);
}

export default async function handler(req, res) {
  try {
    if (req.method === 'GET') {
      if (req.query.setup && keyOk(req)) return setup(req, res);
      return res.status(200).send('ok');
    }
    if (req.method !== 'POST') return res.status(405).end();
    if (req.headers['x-telegram-bot-api-secret-token'] !== hookSecret()) return res.status(401).end();
    const u = req.body || {};
    try { if (u.message) await onMessage(u.message); else if (u.callback_query) await onCallback(u.callback_query); }
    catch (e) { console.error('me bot', e.message); }
    return res.status(200).json({ ok: true });
  } catch (e) { return res.status(200).json({ ok: true }); }
}
