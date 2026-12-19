// Админ-бот рабочей группы (tradingpride_admin_bot). Окружение Vercel: TG_ADMIN_BOT_TOKEN, CP_OWNER_ID (команды принимает только владелец), PULT_KEY.
// Один раз открыть в браузере: /api/adminbot?setup=1&k=<ключ кабинета> — регистрирует веб-хук и команды.
// В каждой теме группы владелец пишет /bind urgent | clients | pay | system — бот запоминает id группы и темы.
import { keyOk } from '../../lib/auth';
import { adminTok, hookSecret, tgA, bindTopic, getWork, KINDS } from '../../lib/work';
import { mutate, loadUsers, who } from '../../lib/users';
import { notifyWork } from '../../lib/work';
import { tgM, notifyUser } from '../../lib/mgr';

const OWNER = () => String(process.env.CP_OWNER_ID || '');

export default async function handler(req, res) {
  if (req.method === 'GET') {
    if (req.query.setup && (keyOk(req) || ((await who(req)) || {}).owner)) {
      if (!adminTok()) { res.status(200).json({ error: 'TG_ADMIN_BOT_TOKEN не задан' }); return; }
      const site = process.env.PULT_SITE || 'https://trading-pride-three.vercel.app';
      const a = await tgA('setWebhook', { url: site + '/api/adminbot', secret_token: hookSecret(), allowed_updates: ['message', 'callback_query', 'chat_member', 'channel_post'] });
      const b = await tgA('setMyCommands', { commands: [{ command: 'vip', description: 'Включить привратника в этой группе: /vip Премиум или /vip Базовый' }, { command: 'bind', description: 'Привязать тему: urgent, clients, pay, system' }, { command: 'status', description: 'Что привязано' }] });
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
    // Привратник: новый участник закрытой группы должен быть в списке оплативших
    if (u.chat_member) {
      const cm = u.chat_member, nu = cm.new_chat_member && cm.new_chat_member.user, ns = cm.new_chat_member && cm.new_chat_member.status, os = cm.old_chat_member && cm.old_chat_member.status;
      if (nu && !nu.is_bot && ['member', 'restricted'].includes(ns) && ['left', 'kicked'].includes(os) && String(nu.id) !== OWNER()) {
        const cid = String(cm.chat.id);
        const chk = async () => {
          const { d } = await loadUsers(true); const need = d.work && d.work.vip && d.work.vip[cid]; if (!need) return null;
          const id = String(nu.id), un = String(nu.username || '').toLowerCase(), now = Date.now();
          const okPlan = (pl) => need !== 'Премиум' || pl === 'Премиум';
          const hit = Object.values(d.users || {}).some((x) => !x.blocked && (x.until || 0) > now && okPlan(x.plan) && ((x.tgid && String(x.tgid) === id) || (x.tgchat && String(x.tgchat) === id) || (un && x.tg && String(x.tg).toLowerCase() === un)))
            || Object.values(d.paid || {}).some((v) => (v.until || 0) > now && okPlan(v.plan) && ((v.tgid && String(v.tgid) === id) || (un && v.un === un)));
          return hit ? 'ok' : 'no';
        };
        let r = await chk();
        if (r === 'no') { await new Promise((z) => setTimeout(z, 8000)); r = await chk(); }   // вебхук Tribute мог ещё не дойти
        if (r === 'no') {
          await tgA('banChatMember', { chat_id: cm.chat.id, user_id: nu.id });
          await tgA('unbanChatMember', { chat_id: cm.chat.id, user_id: nu.id, only_if_banned: true });
          await notifyWork('pay', '🚪 Привратник выгнал: ' + [nu.first_name, nu.username ? '@' + nu.username : '', 'id ' + nu.id].filter(Boolean).join(' ') + '\nОплаты не найдено. Если это клиент, он может зайти снова после оплаты.');
        }
      }
      res.status(200).end(); return;
    }
    // Пост в канале пишут только админы канала, поэтому /vip из канала принимаем без проверки автора (в постах канала нет from)
    const chPost = u.channel_post && u.channel_post.text && /^\/vip(\s|@|$)/.test(u.channel_post.text.trim()) ? u.channel_post : null;
    const m = u.message || chPost;
    if (!m || !m.text || (!chPost && String(m.from && m.from.id) !== OWNER())) { res.status(200).end(); return; }
    const reply = (t) => tgA('sendMessage', { chat_id: m.chat.id, message_thread_id: m.message_thread_id || undefined, text: t });
    // Реплай на карточку с tg:<id> = ответ клиенту от имени менеджера
    const rp = m.reply_to_message && m.reply_to_message.text; const tgm = rp && /tg:(\d+)/.exec(rp);
    const cabm = rp && /cab:([\w-]+)/.exec(rp);
    if (cabm && !tgm && !m.text.startsWith('/')) {   // ответ менеджера в чат кабинета + уведомление в Telegram участника
      const uid = cabm[1]; const ck = 'cab_' + uid; const at = Date.now();
      const r = await mutate((x) => { x.chats = x.chats || {}; const c = x.chats[ck] || { h: [] }; c.h = (c.h || []).concat([{ role: 'manager', content: m.text.slice(0, 1500), at, src: 'lk' }]).slice(-60); x.chats[ck] = c; return { ok: true }; }, 'cab manager reply');
      let tgOk = false;
      try { const { d } = await loadUsers(true); tgOk = await notifyUser(d, uid, '💬 Менеджер ответил в чате кабинета:\n\n' + m.text.slice(0, 1500) + '\n\nОтветить можно в кабинете, раздел «Чат с менеджером».'); } catch (e) { /* не критично */ }
      await reply(r && r.ok ? '✅ Отправлено в кабинет' + (tgOk ? ' и в Telegram участника' : ' (Telegram не привязан или не доставлен)') : 'Не отправилось');
      res.status(200).end(); return;
    }
    if (tgm && !m.text.startsWith('/')) {
      const r = await tgM('sendMessage', { chat_id: tgm[1], text: m.text });
      await reply(r.ok ? '✅ Отправлено клиенту' : 'Не отправилось: ' + ((r && r.description) || 'ошибка'));
      res.status(200).end(); return;
    }
    const cmd = m.text.trim().split(/[\s@]/)[0];
    if (cmd === '/vip') {
      const pl = /баз/i.test(m.text) ? 'Базовый' : /прем/i.test(m.text) ? 'Премиум' : '';
      if (!pl) { await reply('Напиши /vip Премиум или /vip Базовый в закрытой группе или канале.'); res.status(200).end(); return; }
      await mutate((d) => { d.work = d.work || {}; d.work.vip = d.work.vip || {}; d.work.vip[String(m.chat.id)] = pl; return { ok: true }; }, 'work vip');
      const me = await tgA('getChatMember', { chat_id: m.chat.id, user_id: (await tgA('getMe', {})).result.id });
      const adm = me.result && me.result.status === 'administrator' && me.result.can_restrict_members;
      // В самой группе ничего не оставляем: команду удаляем, подтверждение уходит в рабочую группу
      await tgA('deleteMessage', { chat_id: m.chat.id, message_id: m.message_id }).catch(() => {});
      await notifyWork('system', '🚪 Привратник включён в «' + (m.chat.title || m.chat.id) + '»: ' + pl + (adm ? '' : '\n⚠️ Дай боту право «Блокировка пользователей», иначе не сможет выгонять.'));
      res.status(200).end(); return;
    }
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
