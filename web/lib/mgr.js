// Клиентский бот «TP | Менеджер» (tradingpride_manager_bot): Томми. Окружение Vercel: TG_MANAGER_BOT_TOKEN.
import crypto from 'crypto';
import { siteUrl } from './users';

export const mgrTok = () => process.env.TG_MANAGER_BOT_TOKEN || '';
export const mgrSecret = () => crypto.createHmac('sha256', process.env.PULT_KEY || 'x').update('mgrbot').digest('hex').slice(0, 40);
export const MGR_USER = () => process.env.TG_MANAGER_BOT_USERNAME || 'tradingpride_manager_bot';
export const tgBindToken = (uid) => uid + '_' + crypto.createHmac('sha256', process.env.PULT_KEY || 'x').update('bind' + uid).digest('hex').slice(0, 12);
export const tgBindCheck = (t) => { const i = String(t).lastIndexOf('_'); const uid = t.slice(0, i); return i > 0 && tgBindToken(uid) === t ? uid : ''; };
export const tgM = (m, body) => fetch(`https://api.telegram.org/bot${mgrTok()}/${m}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());

// Бот «TP | Кабинет» (@TradingPride_privatLK_bot): личное меню, сигналы с лотами и уведомления участников
export const kbTok = () => process.env.ME_BOT_TOKEN || process.env.CLUB_BOT_TOKEN || '';
export const tgK = (m, body) => fetch(`https://api.telegram.org/bot${kbTok()}/${m}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());
export const KB_USER = () => process.env.CLUB_BOT_USERNAME || 'TradingPride_privatLK_bot';

export const codeText = (code) => `Оплата получена, спасибо! Твой код доступа к кабинету:\n\n${code}\n\nКак войти:\n1. Открой ${siteUrl()}/cabinet и выбери «У меня код».\n2. Задай пароль и e-mail. В поле Telegram-ник впиши свой ник из Telegram (Настройки → Имя пользователя), тот же, с которого платил в Tribute. По нему кабинет сам продлевает доступ.\n3. Добавь свои счета и подключи MT5, там есть подсказка по шагам.\n\nЕсли что-то не получится, просто напиши мне здесь.`;

// Отправка кода клиенту. Бот может писать первым только тем, кто уже нажимал /start.
export async function sendCode(chatId, code) {
  try { if (!mgrTok() || !chatId) return false; const r = await tgM('sendMessage', { chat_id: chatId, text: codeText(code), disable_web_page_preview: true }); return !!r.ok; } catch (e) { return false; }
}

// Личное сообщение участнику, если он привязал Telegram в кабинете.
export async function notifyUser(d, uid, text, extra) {
  const u = d.users && d.users[uid]; if (!u || !u.tgchat) return false;
  try {
    if (u.kbot) { const k = await tgK('sendMessage', { chat_id: u.tgchat, text, disable_web_page_preview: true, ...(extra || {}) }); if (k.ok) return true; }
    const r = await tgM('sendMessage', { chat_id: u.tgchat, text, disable_web_page_preview: true, ...(extra || {}) }); return !!r.ok;
  } catch (e) { return false; }
}
