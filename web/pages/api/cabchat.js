// Чат с менеджером внутри кабинета (15.12.2026). Авторизация: токен участника (x-pult-key), как у остальных API кабинета.
// GET: история. POST {text}: сообщение. Отвечает Томми (тот же мозг и база знаний); при эскалации диалог уходит менеджеру в «Срочное»,
// ответ человека (реплай на карточку в рабочей группе) попадает в этот чат и дублируется уведомлением в личный Telegram участника.
import { who, loadUsers, mutate } from '../../lib/users';
import { TOMMY_SYS, LINKS, askClaude, cleanMsgs } from '../../lib/tommy';
import { notifyWork } from '../../lib/work';
import { notifyUser, tgM } from '../../lib/mgr';

const hits = new Map();
const key = (uid) => 'cab_' + uid;
const pub = (c) => ({ h: (c.h || []).slice(-40).map((m) => ({ r: m.role, t: String(m.content || ''), at: m.at || 0 })), esc: !!c.esc });

// Для админки: переписка участника целиком, из кабинета (ЛК) и из Telegram (бот менеджера), с пометкой источника
function adminView(d, uid) {
  const u = (d.users && d.users[uid]) || {}; const tid = String(u.tgid || u.tgchat || '');
  const cab = ((d.chats && d.chats['cab_' + uid]) || { h: [] }); const tgc = (tid && d.chats && d.chats[tid]) || { h: [] };
  const h = [].concat((cab.h || []).map((m) => ({ r: m.role, t: String(m.content || ''), at: m.at || 0, src: m.src || 'lk' })), (tgc.h || []).filter((m) => !String(m.content || '').startsWith('[Менеджер] ')).map((m) => ({ r: m.role, t: String(m.content || ''), at: m.at || 0, src: m.src || 'tg' })));
  h.sort((a, b) => (a.at || 0) - (b.at || 0));
  return { ok: true, name: u.name || u.login || uid, tg: !!u.tgchat, h: h.slice(-80), esc: !!(cab.esc || tgc.esc) };
}

const CAB_NOTE = `\n\nКонтекст: человек пишет из своего кабинета на сайте, он уже участник клуба. Не предлагай оплачивать тарифы, если не спросил. Помогай с кабинетом, подключением MT5 и Telegram-бота «TP | Кабинет», со счетами и лотами, с вопросами по клубу. Если нужен человек, поставь метку эскалации.`;

export default async function handler(req, res) {
  const w = await who(req).catch(() => null);
  if (!w || !w.uid) { res.status(401).json({ error: 'auth' }); return; }
  const uid = w.uid; const k = key(uid);
  try {
    if (w.owner && (req.query.uid || (req.body && req.body.uid))) {   // админка: просмотр и ответ от имени менеджера
      const tu = String(req.query.uid || req.body.uid).slice(0, 40); const kk = key(tu);
      if (req.method === 'GET') { const { d } = await loadUsers(true); res.status(200).json(adminView(d, tu)); return; }
      if (req.method !== 'POST') { res.status(405).end(); return; }
      const b = req.body || {};
      if (b.ret) {   // вернуть Томми
        await mutate((x) => { const u = (x.users || {})[tu] || {}; [kk, String(u.tgid || u.tgchat || '')].forEach((i) => { if (i && x.chats && x.chats[i]) x.chats[i].esc = false; }); return { ok: true }; }, 'chat return tommy');
        const { d } = await loadUsers(true); res.status(200).json(adminView(d, tu)); return;
      }
      const tx = String(b.text || '').trim().slice(0, 1500); if (!tx) { res.status(400).json({ error: 'empty' }); return; }
      const at = Date.now(); let tgOk = false;
      await mutate((x) => {
        x.chats = x.chats || {}; const u = (x.users || {})[tu] || {}; const tid = String(u.tgid || u.tgchat || '');
        const c = x.chats[kk] || { h: [] }; c.h = (c.h || []).concat([{ role: 'manager', content: tx, at, src: 'lk' }]).slice(-60); c.esc = true; x.chats[kk] = c;
        if (tid) { const t = x.chats[tid] || { h: [] }; t.h = (t.h || []).concat([{ role: 'assistant', content: '[Менеджер] ' + tx.slice(0, 500), at, src: 'tg' }]).slice(-40); t.esc = true; x.chats[tid] = t; }
        return { ok: true };
      }, 'cab manager reply (admin)');
      try { const { d } = await loadUsers(true); tgOk = await notifyUser(d, tu, '💬 Менеджер:\n\n' + tx + '\n\nОтветить можно здесь или в кабинете, раздел «Чат с менеджером».'); } catch (e) { /* не критично */ }
      const { d } = await loadUsers(true); res.status(200).json(Object.assign(adminView(d, tu), { sentTg: tgOk })); return;
    }
    if (req.method === 'GET') {
      const { d } = await loadUsers(req.query.bg !== '1'); const c = (d.chats && d.chats[k]) || { h: [] };   // bg=1: фоновая проверка новых сообщений, хватает общего кэша 15 с
      res.status(200).json(Object.assign({ ok: true }, pub(c))); return;
    }
    if (req.method !== 'POST') { res.status(405).end(); return; }
    const text = String((req.body && req.body.text) || '').trim().slice(0, 800);
    if (!text) { res.status(400).json({ error: 'empty' }); return; }
    const now = Date.now(); const arr = (hits.get(uid) || []).filter((t) => now - t < 600000);
    if (arr.length >= 25) { res.status(429).json({ error: 'rate' }); return; }
    arr.push(now); hits.set(uid, arr); if (hits.size > 2000) hits.clear();

    const { d } = await loadUsers(true); const u = (d.users && d.users[uid]) || w.user || {};
    const c0 = (d.chats && d.chats[k]) || { h: [] };
    const who2 = (u.name || u.login || uid) + ' · кабинет · cab:' + uid;
    const kb = { inline_keyboard: [[{ text: '🤖 Вернуть Томми', callback_data: 'w:ret:' + k }, { text: '✔ Решено', callback_data: 'w:done' }]] };
    const save = (hist, esc) => mutate((x) => { x.chats = x.chats || {}; const c = x.chats[k] || { h: [] }; c.h = hist.slice(-60); if (esc !== undefined) c.esc = esc; x.chats[k] = c; return { ok: true }; }, 'cab chat');
    const hist = (c0.h || []).concat([{ role: 'user', content: text, at: now, src: 'lk' }]);

    if (c0.esc) {   // диалог у менеджера: Томми молчит, сообщение уходит в рабочую группу
      await save(hist);
      await notifyWork('urgent', '💬 Новое сообщение в чате кабинета\n' + who2 + '\n\n' + text + '\n\nОтветь на это сообщение реплаем, и ответ уйдёт в кабинет участника (и уведомлением в его Telegram).', kb);
      res.status(200).json(Object.assign({ ok: true }, pub({ h: hist, esc: true }))); return;
    }
    const msgs = cleanMsgs(hist.map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', content: m.content })));
    const a = await askClaude(TOMMY_SYS + CAB_NOTE, msgs, 700);
    if (a.error) {
      await save(hist);
      await notifyWork('system', '⚠️ Чат кабинета: Томми не ответил (' + String(a.error).slice(0, 80) + ')\n' + who2 + '\n\n' + text.slice(0, 400), kb);
      const h2 = hist.concat([{ role: 'assistant', content: 'Сейчас не могу ответить сам, передал менеджеру, он ответит здесь.', at: Date.now(), src: 'lk' }]);
      await save(h2, true);
      res.status(200).json(Object.assign({ ok: true }, pub({ h: h2, esc: true }))); return;
    }
    const esc = a.actions.includes('ESCALATE');
    const h2 = hist.concat([{ role: 'assistant', content: a.reply || '...', at: Date.now(), src: 'lk' }]);
    await save(h2, esc);
    if (esc) await notifyWork('urgent', '🔥 Томми зовёт менеджера (чат кабинета)\n' + who2 + '\n\nУчастник: ' + text.slice(0, 500) + '\nТомми: ' + (a.reply || '').slice(0, 400) + '\n\nОтветь на это сообщение реплаем, и ответ уйдёт в кабинет участника (и уведомлением в его Telegram).', kb);
    res.status(200).json(Object.assign({ ok: true, links: LINKS }, pub({ h: h2, esc })));
  } catch (e) { res.status(200).json({ error: String(e.message || e).slice(0, 100) }); }
}
