// Клиентский бот «TP | Менеджер»: Томми (Claude), выдача кода доступа по /start, эскалация в «Срочное» рабочей группы.
// Окружение Vercel: TG_MANAGER_BOT_TOKEN, ANTHROPIC_API_KEY, PULT_KEY. Один раз открыть: /api/mgrbot?setup=1&k=<ключ кабинета>
import { keyOk } from '../../lib/auth';
import { loadUsers, mutate, siteUrl, who } from '../../lib/users';
import { mgrTok, mgrSecret, tgM, codeText, tgBindCheck, KB_USER } from '../../lib/mgr';
import { TOMMY_SYS, LINKS, askClaude, cleanMsgs } from '../../lib/tommy';
import { notifyWork } from '../../lib/work';
import { isPremium } from '../../lib/pbot';

// Личное меню, счета и сигналы с лотами живут в боте «TP | Кабинет»; этот бот только общение, приветствие и помощь с подключением
const CAB = () => ({ inline_keyboard: [[{ text: '📲 Открыть TP | Кабинет', url: 'https://t.me/' + KB_USER() }]] });

const hits = new Map();
const HELLO = 'Привет! Я Томми, ИИ-ассистент клуба Trading Pride. Помогу с пакетами, оплатой, кабинетом и MT5. Что тебя интересует?';


// Гайд «Как не слить челлендж» за подписку на канал: /start guide → проверка подписки → PDF
const CH = '@trading_pride', GUIDE_URL = () => siteUrl() + '/g/5424f8a5/kak-ne-slit-challenge.pdf';
async function sendGuide(chatId, uid, un, name) {
  let st = null;
  try { const r = await tgM('getChatMember', { chat_id: CH, user_id: +uid }); st = r && r.ok ? r.result.status : null; } catch (e) { st = null; }
  if (st === 'left' || st === 'kicked') {
    await tgM('sendMessage', { chat_id: chatId, text: '📘 Гайд «Как не слить челлендж» дарим подписчикам канала Trading Pride.\n\n1️⃣ Подпишись на канал\n2️⃣ Вернись сюда и нажми «Я подписался»', reply_markup: { inline_keyboard: [[{ text: '📣 Подписаться на канал', url: 'https://t.me/trading_pride' }], [{ text: '✅ Я подписался', callback_data: 'g:chk' }]] } });
    return false;
  }
  await tgM('sendDocument', { chat_id: chatId, document: GUIDE_URL(), caption: '📘 Твой гайд «Как не слить челлендж»: 10 правил и чек-лист перед сделкой.\n\nВопросы про клуб, тарифы и подключение пиши прямо сюда, я отвечу 🤝' });
  await notifyWork('clients', '📘 Гайд получил: ' + (name || '') + (un ? ' @' + un : '') + ' · tg:' + uid + (st ? '' : ' (подписку проверить не удалось)'));
  return true;
}

export default async function handler(req, res) {
  if (req.method === 'GET') {
    if (req.query.setup && (keyOk(req) || ((await who(req)) || {}).owner)) {
      if (!mgrTok()) { res.status(200).json({ error: 'TG_MANAGER_BOT_TOKEN не задан' }); return; }
      const a = await tgM('setWebhook', { url: siteUrl() + '/api/mgrbot', secret_token: mgrSecret(), allowed_updates: ['message', 'callback_query'] });
      const b = await tgM('setMyCommands', { commands: [{ command: 'start', description: 'Начать и получить код доступа' }, { command: 'menu', description: 'Личный кабинет в TP | Кабинет' }] });
      res.status(200).json({ webhook: a, commands: b }); return;
    }
    res.status(200).json({ ok: true }); return;
  }
  if (req.method !== 'POST') { res.status(405).end(); return; }
  if (req.headers['x-telegram-bot-api-secret-token'] !== mgrSecret()) { res.status(401).end(); return; }
  try {
    const cbq = (req.body || {}).callback_query;
    if (cbq && cbq.message && cbq.message.chat.type === 'private') { await tgM('answerCallbackQuery', { callback_query_id: cbq.id }); if (cbq.data === 'g:chk') { await sendGuide(cbq.message.chat.id, String(cbq.from.id), String(cbq.from.username || '').toLowerCase(), cbq.from.first_name || ''); res.status(200).end(); return; } if (/^p[:atx]/.test(cbq.data || '')) await tgM('sendMessage', { chat_id: cbq.message.chat.id, text: 'Личное меню теперь в боте «TP | Кабинет».', reply_markup: CAB() }); res.status(200).end(); return; }
    const m = (req.body || {}).message;
    if (!m || !m.text || !m.from || m.chat.type !== 'private') { res.status(200).end(); return; }
    const id = String(m.from.id), un = String(m.from.username || '').toLowerCase();
    const say = (text, markup) => tgM('sendMessage', { chat_id: m.chat.id, text, reply_markup: markup, disable_web_page_preview: true });
    const now = Date.now(); const arr = (hits.get(id) || []).filter((t) => now - t < 600000);
    if (arr.length >= 30) { res.status(200).end(); return; }
    arr.push(now); hits.set(id, arr); if (hits.size > 2000) hits.clear();

    if (/^\/start\s+guide\b/.test(m.text.trim())) { await sendGuide(m.chat.id, id, un, m.from.first_name || ''); res.status(200).end(); return; }

    // 0. Привязка личного Telegram из кабинета: /start b_<uid>_<подпись>
    const bm = /^\/start\s+b_(\S+)/.exec(m.text.trim());
    if (bm) {
      const uid = tgBindCheck(bm[1]);
      if (!uid) { await say('Ссылка привязки неверная или устарела. Открой кабинет и нажми «Подключить Telegram» заново.'); res.status(200).end(); return; }
      const r = await mutate((x) => { const u = x.users && x.users[uid]; if (!u) return { error: 1 }; u.tgchat = id; if (!u.tgid) u.tgid = id; return { ok: true, name: u.name || u.login }; }, 'users: tg bind');
      const u0 = (await loadUsers(true)).d.users[uid]; await say(r.ok ? '✅ Готово, Telegram привязан к кабинету' + (r.name ? ' (' + r.name + ')' : '') + '.\n\n🔔 Сюда будут приходить напоминания о подписке и важные сообщения клуба.\n💬 Вопросы можно писать прямо здесь, я отвечу 24/7.' + (isPremium(u0) ? '\n\n💎 У тебя активен Премиум: личный кабинет со счетами, итогами и лотами в сигналах работает в боте «TP | Кабинет». Нажми кнопку ниже и Start.' : '') : 'Не нашёл твой кабинет. Напиши менеджеру.', r.ok && isPremium(u0) ? CAB() : undefined);
      if (r.ok) await notifyWork('clients', '🔗 Участник привязал Telegram: ' + (r.name || uid) + (un ? ' @' + un : ''));
      res.status(200).end(); return;
    }

    // 1. Код доступа: /start (или любое сообщение), если есть оплата без выданного кода
    const { d } = await loadUsers(true);
    const pkKey = Object.keys(d.paid || {}).find((k) => { const v = d.paid[k]; return v.code && ((v.tgid && String(v.tgid) === id) || (un && v.un === un)); });
    if (pkKey) {
      const code = d.paid[pkKey].code;
      const ok = await say(codeText(code));
      if (ok.ok) {
        await mutate((x) => { const v = x.paid && x.paid[pkKey]; if (v) { v.tgid = v.tgid || id; delete v.code; v.codeSent = Date.now(); } return { ok: true }; }, 'users: code sent');
        await notifyWork('pay', '🔑 Код доступа отправлен клиенту ' + (un ? '@' + un : id) + ' (он нажал /start у Томми).');
      }
      res.status(200).end(); return;
    }
    if (/^\/(menu|status|today|week|guard|accounts)\b/.test(m.text.trim())) { await say('Личный кабинет со счетами, итогами и лотами теперь в боте «TP | Кабинет».', CAB()); res.status(200).end(); return; }
    if (m.text.trim().startsWith('/start')) {
      const fu = Object.entries(d.users || {}).find(([, u]) => u && String(u.tgchat) === id);
      if (fu) {
        const nm = fu[1].name || fu[1].login || '';
        const PRE = '🦁 Привет' + (nm ? ', ' + nm : '') + '! Добро пожаловать в Trading Pride 🤝\n\nЯ Томми, ИИ-ассистент клуба 🤖 Работаю 24/7 и помогаю с тарифами, оплатой, кабинетом и подключением MT5.\n\n✅ Твой Telegram привязан к кабинету, сюда будут приходить напоминания о подписке и важные сообщения клуба.\n';
        if (isPremium(fu[1])) { await say(PRE + '\n💎 Тариф Премиум активен. Личный кабинет со счетами, итогами, защитой и лотами в каждом сигнале работает в боте «TP | Кабинет». Нажми кнопку ниже и Start, дальше помогу с подключением счетов, если нужно.\n\n💬 Любой вопрос можно написать прямо сюда, отвечу сам, а если нужен человек, позову менеджера.', CAB()); res.status(200).end(); return; }
        await say(PRE + '\n💎 Личное меню со счетами, итогами и лотами в сигналах открывается с тарифом Премиум.\n\n💬 Если хочешь узнать про тарифы, оплату или подключение MT5, просто напиши сюда, отвечу.'); res.status(200).end(); return;
      }
      await say(HELLO); res.status(200).end(); return; }

    // 2. Диалог: если уже эскалирован, Томми молчит, сообщение уходит менеджеру
    const ch = (d.chats && d.chats[id]) || { h: [] };
    const who = (m.from.first_name || '') + (un ? ' @' + un : '') + ' · tg:' + id;
    const kb = { inline_keyboard: [[{ text: '🤖 Вернуть Томми', callback_data: 'w:ret:' + id }, { text: '✔ Решено', callback_data: 'w:done' }]] };
    if (ch.esc) {
      await mutate((x) => { x.chats = x.chats || {}; const c = x.chats[id] || { h: [] }; c.h = [...(c.h || []), { role: 'user', content: m.text.slice(0, 600), at: Date.now(), src: 'tg' }].slice(-40); x.chats[id] = c; return { ok: true }; }, 'tg esc msg');
      await notifyWork('urgent', '💬 Новое сообщение в эскалированном диалоге\n' + who + '\n\n' + m.text.slice(0, 800) + '\n\nОтветь на это сообщение реплаем, и ответ уйдёт клиенту.', kb);
      res.status(200).end(); return;
    }
    const msgs = cleanMsgs([...(ch.h || []), { role: 'user', content: m.text }]);
    await tgM('sendChatAction', { chat_id: m.chat.id, action: 'typing' });
    // Тариф собеседника из оплат Tribute и кабинета: Томми знает, с кем говорит (Базовый, Премиум или без оплаты)
    const nowT = Date.now(); let planNote = '';
    const pv = Object.values(d.paid || {}).filter((v) => (v.until || 0) > nowT && ((v.tgid && String(v.tgid) === id) || (un && v.un === un)));
    const uv = Object.values(d.users || {}).filter((u) => u && (u.until || 0) > nowT && !u.blocked && (String(u.tgchat) === id || String(u.tgid) === id));
    const act = [...pv, ...uv]; const dt = (x) => new Date(x).toISOString().slice(0, 10);
    const prem = act.find((x) => x.plan === 'Премиум'), bas = act.find((x) => x.plan === 'Базовый');
    if (prem) planNote = '\n\nСтатус собеседника: у него оплачен Премиум до ' + dt(prem.until) + '. Помогай как участнику Премиума.';
    else if (bas) planNote = '\n\nСтатус собеседника: у него оплачен Базовый до ' + dt(bas.until) + '. Он получает общие сигналы в закрытом канале. Отвечай на вопросы по тарифу, оплате, каналу и чтению сигналов. Про Премиум говори мягко и только когда вопрос упирается в то, что есть лишь в нём (лот под счёт, кабинет, журнал, MT5, индикаторы, комьюнити, поддержка 24/7), не в каждом ответе. Если он готов перейти, поставь метку [[PAY_PREMIUM]]. Менеджеру передавай только оплату, возврат и жалобы.';
    const a = await askClaude(TOMMY_SYS + planNote, msgs, 900);
    if (a.error) { await say('Что-то со связью. Напиши ещё раз через минуту, а если срочно, менеджер скоро ответит.'); await notifyWork('system', '⚠️ Томми не ответил: ' + String(a.error).slice(0, 200)); res.status(200).end(); return; }
    const rows = [];
    if (a.actions.includes('PAY_PREMIUM')) rows.push([{ text: 'Оформить Премиум', url: LINKS.premium }]);
    if (a.actions.includes('PAY_BASIC')) rows.push([{ text: 'Базовый: 7 дней бесплатно', url: LINKS.basic }]);
    await say(a.reply || '...', rows.length ? { inline_keyboard: rows } : undefined);
    const esc = a.actions.includes('ESCALATE');
    await mutate((x) => { x.chats = x.chats || {}; const c = x.chats[id] || { h: [] }; c.h = [...(c.h || []), { role: 'user', content: m.text.slice(0, 600), at: Date.now(), src: 'tg' }, { role: 'assistant', content: (a.reply || '').slice(0, 600), at: Date.now() + 1, src: 'tg' }].slice(-40); if (esc) c.esc = true; c.un = un; c.ts = Date.now(); x.chats[id] = c; return { ok: true }; }, 'chat tommy');
    if (esc) await notifyWork('urgent', '🔥 Томми зовёт менеджера\n' + who + '\n\nКлиент: ' + m.text.slice(0, 500) + '\nТомми: ' + (a.reply || '').slice(0, 400) + '\n\nОтветь на это сообщение реплаем, и ответ уйдёт клиенту.', kb);
    else if (a.actions.some((x) => x.startsWith('PAY'))) await notifyWork('clients', '👥 Клиент готов оплатить (Томми)\n' + who);
  } catch (e) { /* 200, чтобы Telegram не повторял */ }
  res.status(200).end();
}
