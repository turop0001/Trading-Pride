// Чат менеджера на лендинге (Елена). Нужна переменная Vercel ANTHROPIC_API_KEY (необязательно SITE_CHAT_MODEL).
// Принимает {sid, messages:[{role:'user'|'assistant',content}]}, отвечает {reply, actions:[...]}.
import { ELENA_SYS, LINKS, askClaude, cleanMsgs } from '../../lib/tommy';
import { notifyWork } from '../../lib/work';

const sent = new Map(); // sid|kind -> время, чтобы не слать одну карточку дважды
const hits = new Map(); // ip -> [timestamps], простая защита от флуда (на экземпляр функции)

export default async function handler(req, res) {
  if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
  if (!process.env.ANTHROPIC_API_KEY) { res.status(200).json({ error: 'nokey' }); return; }
  const ip = String(req.headers['x-forwarded-for'] || req.socket.remoteAddress || '').split(',')[0].trim();
  const now = Date.now(); const arr = (hits.get(ip) || []).filter((t) => now - t < 600000);
  if (arr.length >= 40) { res.status(429).json({ error: 'rate' }); return; }
  arr.push(now); hits.set(ip, arr); if (hits.size > 2000) hits.clear();
  try {
    const msgs = cleanMsgs(req.body && req.body.messages);
    if (!msgs.length || msgs[msgs.length - 1].role !== 'user') { res.status(400).json({ error: 'bad' }); return; }
    const a = await askClaude(ELENA_SYS, msgs, 350);
    if (a.error) { res.status(200).json({ error: a.error }); return; }
    const { reply: txt, actions } = a;
    // Карточки в рабочую группу: эскалация -> Срочное, готов оплатить -> Клиенты. Ошибки не мешают ответу.
    const sid = String((req.body && req.body.sid) || '').slice(0, 24) || 'anon';
    const kind = actions.includes('ESCALATE') ? 'urgent' : (actions.includes('PAY_PREMIUM') || actions.includes('PAY_BASIC')) ? 'clients' : '';
    if (kind && !(sent.get(sid + kind) > Date.now() - 1800000)) {
      sent.set(sid + kind, Date.now()); if (sent.size > 500) sent.clear();
      const log = msgs.slice(-6).map((m) => (m.role === 'user' ? 'Клиент: ' : 'Елена: ') + m.content.slice(0, 300)).join('\n');
      const head = kind === 'urgent' ? '🔥 Срочное с сайта (чат Елены)' : '👥 Клиент готов оплатить (чат Елены)';
      await notifyWork(kind, head + '\nСессия: ' + sid + '\n\n' + log + '\nЕлена: ' + txt.slice(0, 500), { inline_keyboard: [[{ text: '✔ Решено', callback_data: 'w:done' }]] });
    }
    res.status(200).json({ ok: true, reply: txt, actions, links: LINKS });
  } catch (e) { res.status(200).json({ error: String(e.message || e) }); }
}
