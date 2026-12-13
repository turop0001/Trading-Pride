// Рабочая группа «TP | Рабочая»: админ-бот (TG_ADMIN_BOT_TOKEN) шлёт карточки в темы Срочное/Клиенты/Оплаты/Система.
// id группы и тем хранятся в feed/users.json (d.work), их записывает команда /bind <тема> в нужной теме.
import crypto from 'crypto';
import { loadUsers, mutate } from './users';

export const KINDS = { urgent: '🔥 Срочное', clients: '👥 Клиенты', pay: '💰 Оплаты', system: '⚙️ Система' };
export const adminTok = () => process.env.TG_ADMIN_BOT_TOKEN || '';
export const hookSecret = () => crypto.createHmac('sha256', process.env.PULT_KEY || 'x').update('adminbot').digest('hex').slice(0, 40);
export const tgA = (m, body) => fetch(`https://api.telegram.org/bot${adminTok()}/${m}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());
export const getWork = async () => { const { d } = await loadUsers(true); return d.work || {}; };
export const bindTopic = (chat, kind, thread) => mutate((d) => { d.work = d.work || {}; d.work.chat = chat; d.work.th = d.work.th || {}; d.work.th[kind] = thread || 0; return { ok: true }; }, 'work bind ' + kind);

// Отправка карточки в тему. Тихо возвращает {ok:false}, если токен или привязка ещё не настроены.
export async function notifyWork(kind, text, markup) {
  try {
    if (!adminTok()) return { ok: false, why: 'no token' };
    const w = await getWork();
    if (!w.chat) return { ok: false, why: 'no chat' };
    const body = { chat_id: w.chat, text: String(text).slice(0, 3900), disable_web_page_preview: true };
    const th = w.th && w.th[kind]; if (th) body.message_thread_id = th;
    if (markup) body.reply_markup = markup;
    const r = await tgA('sendMessage', body);
    return { ok: !!r.ok, r };
  } catch (e) { return { ok: false, why: String(e.message || e) }; }
}
