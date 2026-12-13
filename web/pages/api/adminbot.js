// Админ-бот рабочей группы (tradingpride_admin_bot). Окружение Vercel: TG_ADMIN_BOT_TOKEN, CP_OWNER_ID (команды принимает только владелец), PULT_KEY.
// Один раз открыть в браузере: /api/adminbot?setup=1&k=<ключ кабинета> — регистрирует веб-хук и команды.
// В каждой теме группы владелец пишет /bind urgent | clients | pay | system — бот запоминает id группы и темы.
import { keyOk } from '../../lib/auth';
import { adminTok, hookSecret, tgA, bindTopic, getWork, KINDS } from '../../lib/work';
import { mutate } from '../../lib/users';
import { tgM } from '../../lib/mgr';

const OWNER = () => String(process.env.CP_OWNER_ID || '');

export default async function handler(req, res) {
  if (req.method === 'GET') {
    if (req.query.setup && keyOk(req)) {
      if (!adminTok()) { res.status(200).json({ error: 'TG_ADMIN_BOT_TOKEN не задан' }); return; }
      const site = process.env.PULT_SITE || 'https://trading-pride-three.vercel.app';
      const a = await tgA('setWebhook', { url: site + '/api/adminbot', secret_token: hookSecret(), allowed_updates: ['message', 'callback_query'] });
      const b = await tgA('setMyCommands', { commands: [{ command: 'bind', description: 'Привязать тему: urgent, clients, pay, system' }, { command: 'status', description: 'Что привязано' }] });
      res.status(200).json({ webhook: a, commands: b }); return;
    }
    res.status(200).json({ ok: true }); return;
  }
  if (req.method !== 'POST') { res.status(405).end(); return; }
  if (req.headers['x-telegram-bot-api-secret-token'] !== hookSecret()) { res.status(401).end(); return; }
  try {
    const u = req.body || {};
    if (u.callback_query) {
      const q = u.callback_query;
      if (String(q.from.id) !== OWNER()) { await tgA('answerCallbackQuery', { callback_query_id: q.id, text: 'Нет доступа' }); res.status(200).end(); return; }
      if (q.data === 'w:done' && q.message) {
        await tgA('editMessageText', { chat_id: q.message.chat.id, message_id: q.message.message_id, text: '✔ Решено\n\n' + (q.message.text || '').slice(0, 3800) });
      }
      if (q.data && q.data.startsWith('w:ret:')) {
        const cid = q.data.slice(6);
        await mutate((d) => { if (d.chats && d.chats[cid]) d.chats[cid].esc = false; return { ok: true }; }, 'chat return tommy');
        if (q.message) await tgA('editMessageText', { chat_id: q.message.chat.id, message_id: q.message.message_id, text: '🤖 Томми возвращён в диалог\n\n' + (q.message.text || '').slice(0, 3800) });
      }
      if (q.data && q.data.startsWith('w:rv:')) {
        const pre = q.data.slice(5); let n = 0;
        await mutate((d) => { Object.keys(d.codes || {}).forEach((h) => { if (h.startsWith(pre) && !d.codes[h].used) { delete d.codes[h]; n++; } }); return { ok: true }; }, 'code revoke');
        if (q.message) await tgA('editMessageText', { chat_id: q.message.chat.id, message_id: q.message.message_id, text: (n ? '↩ Код отозван\n\n' : 'Код уже использован или удалён\n\n') + (q.message.text || '').slice(0, 3800) });
      }
      await tgA('answerCallbackQuery', { callback_query_id: q.id });
      res.status(200).end(); return;
    }
    const m = u.message;
    if (!m || !m.text || String(m.from && m.from.id) !== OWNER()) { res.status(200).end(); return; }
    const reply = (t) => tgA('sendMessage', { chat_id: m.chat.id, message_thread_id: m.message_thread_id || undefined, text: t });
    // Реплай на карточку с tg:<id> = ответ клиенту от имени менеджера
    const rp = m.reply_to_message && m.reply_to_message.text; const tgm = rp && /tg:(\d+)/.exec(rp);
    if (tgm && !m.text.startsWith('/')) {
      const r = await tgM('sendMessage', { chat_id: tgm[1], text: m.text });
      await reply(r.ok ? '✅ Отправлено клиенту' : 'Не отправилось: ' + ((r && r.description) || 'ошибка'));
      res.status(200).end(); return;
    }
    const cmd = m.text.trim().split(/[\s@]/)[0];
    if (cmd === '/bind') {
      const kind = (m.text.trim().split(/\s+/)[1] || '').toLowerCase();
      if (!KINDS[kind]) { await reply('Напиши /bind urgent, /bind clients, /bind pay или /bind system в нужной теме.'); res.status(200).end(); return; }
      const r = await bindTopic(m.chat.id, kind, m.message_thread_id || 0);
      await reply(r.error ? 'Не записалось: ' + r.error : '✅ Тема привязана: ' + KINDS[kind]);
    } else if (cmd === '/status' || cmd === '/start') {
      const w = await getWork();
      await reply('Группа: ' + (w.chat || 'не привязана') + '\n' + Object.keys(KINDS).map((k) => KINDS[k] + ': ' + ((w.th && w.th[k] !== undefined) ? 'привязана' : 'нет')).join('\n'));
    }
  } catch (e) { /* ответ 200, чтобы Telegram не повторял */ }
  res.status(200).end();
}
