// Личное меню участника в боте «TP | Менеджер» (только привязанные, с активным Премиумом) и рассылка сигналов с лотами.
import { loadUsers, mutate } from './users';
import { readBig } from './gh';
import { tgM, tgK, KB_USER, MGR_USER } from './mgr';
import { summarize, lotAccounts, lotsBlock, ownText, toggleAcct, esc, money, pct, bar, pickedAccounts, SITE, guardLines, guardMsgs, dealMsgs, statusText, sections, kindRows, resultsText, resultsKb, kindTail, ageTxt, isStale, fundedOnly, hasFunded, boldFunded } from './me';

export const isPremium = (u, now = Date.now()) => !!(u && !u.blocked && u.plan === 'Премиум' && u.until && u.until > now);
export const findByChat = (d, chat) => Object.entries(d.users || {}).find(([, u]) => u && String(u.tgchat) === String(chat));

export async function loadMine(uid, eaAll) {
  // eaAll: уже загруженный feed/cabinet_ea.json (при рассылке читаем его один раз на всех участников)
  const [s, e] = await Promise.all([readBig(`feed/u/${uid}.json`, null, 'feed'), eaAll || readBig('feed/cabinet_ea.json', null, 'feed')]);
  const by = {}; for (const [l, r] of Object.entries((e.data && e.data.byLogin) || {})) if (r && r.by === uid) by[l] = r;
  return { state: s.data && s.data.state, ea: by };
}
export const HEAD = '🦁 <b>Trading Pride</b> · личный кабинет';
export const MENU = () => ({ inline_keyboard: [
  [{ text: '📊 Мои счета', callback_data: 'p:status' }, { text: '📅 Результаты', callback_data: 'p:today' }],
  [{ text: '🛡 Защита', callback_data: 'p:guard' }, { text: '💼 Мои лоты', callback_data: 'p:accts' }],
  [{ text: '🔔 Уведомления', callback_data: 'p:notify' }, { text: '🌐 Кабинет', url: SITE() + '/cabinet' }],
  [{ text: '💬 Написать менеджеру', url: 'https://t.me/' + MGR_USER() }],
] });
const BACK = { inline_keyboard: [[{ text: '⬅️ Меню', callback_data: 'p:menu' }]] };
export const OFFER = { inline_keyboard: [[{ text: '📲 Открыть личный кабинет в Telegram', callback_data: 'p:menu' }]] };

async function text(cmd, uid) {
  const { state, ea } = await loadMine(uid); const L = summarize(state, ea, Date.now());
  if (!L.length) return '📊 Счетов с подключённым MT5 пока нет. В кабинете укажи логин MT5 в карточке счёта и подключи CabinetSync.';
  if (cmd === 'status') return statusText(L);
  if (cmd === 'today' || cmd === 'week') return resultsText(L, cmd);
  const P = lotAccounts(state, ea, Date.now()).filter((s) => s.prop && !s.nomt5); if (!P.length) return '🛡 Нет проп-счетов с подключённым MT5.';
  return '🛡 <b>Защита счетов</b>\n\n' + sections(P, (s) => {
    const w = s.dayUsed >= .8 || s.maxUsed >= .8 ? '🔴' : s.dayUsed >= .5 || s.maxUsed >= .5 ? '🟡' : '🟢';
    return `${w} <b>${esc(s.name)}</b>\nДень (лимит ${s.dayLim}%): ${bar(s.dayUsed)} ${Math.round(s.dayUsed * 100)}% · осталось ${money(s.roomDay)}\nОбщая (лимит ${s.maxLim}%): ${bar(s.maxUsed)} ${Math.round(s.maxUsed * 100)}% · осталось ${money(s.roomMax)}\n${guardLines(s, ea[s.login], false)}${isStale(s) ? `\n⚠️ MT5 не на связи ${ageTxt(s.ts)}, цифры могли устареть` : ''}`;
  }, '\n\n');
}
async function acctsView(u, uid) {
  const { state, ea } = await loadMine(uid); const list = lotAccounts(state, ea, Date.now()); const c = u.pbot || {};
  if (!list.length) return { text: '💼 Счетов пока нет. Добавь счёт в кабинете.', kb: BACK, list };
  const sel = pickedAccounts(c, list).map((s) => s.id);
  const rows = kindRows(list, (s, i) => [{ text: `${sel.includes(s.id) ? '✅' : '⬜️'} ${s.name}`, callback_data: `pa:${i}` }], 'pa:999');
  rows.push([{ text: '⬅️ Меню', callback_data: 'p:menu' }]);
  return { text: '💼 <b>Мои лоты</b>\n\nОтмеченные счета получают расчёт лота в каждом сигнале, новые счета добавляются сами. Нажми на счёт, чтобы включить или выключить.\n\nРиск считается по системе: от типа счёта, баланса и защиты.', kb: { inline_keyboard: rows }, list };
}
function notifyView(u) {
  const c = u.pbot || {}; const on = (k, t) => [{ text: `${c[k] !== false ? '✅' : '⬜️'} ${t}`, callback_data: 'pt:' + k }];
  return { text: '🔔 <b>Уведомления</b>\n\nНажми, чтобы включить или выключить.\n\n<b>Сигналы</b>: входы, перенос стопа, выходы и лоты\n<b>Закрытые сделки</b>: результат сразу после закрытия в MT5\n<b>Защита</b>: лимит дня или общий выбран на 50, 80 и 100%\n<b>Итоги</b>: отчёты дня и недели', kb: { inline_keyboard: [on('signals', 'Сигналы с лотами'), on('deals', 'Закрытые сделки'), on('guard', 'Защита счетов'), on('reports', 'Итоги дня и недели'), [{ text: '⬅️ Меню', callback_data: 'p:menu' }]] } };
}
const NOPLAN = 'Личное меню доступно с активным тарифом Премиум. Оформить или продлить можно в кабинете или у меня здесь.';

// Возвращает true, если обработано
export async function onCallback(cb, api = tgM) {
  const dta = cb.data || ''; if (!/^p[:atx]/.test(dta) || !(dta.startsWith('p:') || /^p[atx]:/.test(dta))) return false;
  const chat = cb.message.chat.id; const mid = cb.message.message_id;
  await api('answerCallbackQuery', { callback_query_id: cb.id });
  const { d } = await loadUsers(true); const f = findByChat(d, chat); if (!f) return true;
  const [uid, u] = f;
  const edit = (t, kb) => api('editMessageText', { chat_id: chat, message_id: mid, text: t, parse_mode: 'HTML', disable_web_page_preview: true, reply_markup: kb });
  if (!isPremium(u)) return edit(NOPLAN, undefined), true;
  if (dta === 'p:menu') return edit(`${HEAD}\n\nВыбери раздел:`, MENU()), true;
  if (dta === 'p:accts') { const v = await acctsView(u, uid); return edit(v.text, v.kb), true; }
  if (dta === 'p:notify') { const v = notifyView(u); return edit(v.text, v.kb), true; }
  if (/^p[ax]:/.test(dta)) {
    const v0 = await acctsView(u, uid); const s = v0.list[+dta.slice(3)]; if (!s) return true;
    if (dta[1] === 'a') await mutate((x) => { const q = x.users[uid]; q.pbot = q.pbot || {};
      toggleAcct(q.pbot, s.id);
      return { ok: true }; }, 'users: pbot cfg');
    const { d: d2 } = await loadUsers(true); const v = await acctsView(d2.users[uid], uid); return edit(v.text, v.kb), true;
  }
  if (/^pt:(signals|deals|guard|reports)$/.test(dta)) { const k = dta.slice(3); await mutate((x) => { const q = x.users[uid]; q.pbot = q.pbot || {}; q.pbot[k] = q.pbot[k] === false; return { ok: true }; }, 'users: pbot cfg'); const { d: d2 } = await loadUsers(true); const v = notifyView(d2.users[uid]); return edit(v.text, v.kb), true; }
  const k = dta.slice(2);
  if (['status', 'today', 'week', 'guard'].includes(k)) {
    await edit('⏳ Считаю…', BACK);
    try { await edit(await text(k, uid), k === 'today' || k === 'week' ? resultsKb('p', k) : { inline_keyboard: [[{ text: '🔄 Обновить', callback_data: dta }, { text: '⬅️ Меню', callback_data: 'p:menu' }]] }); }
    catch (e) { await edit('Не получилось прочитать данные кабинета. Попробуй чуть позже.', BACK); }
  }
  return true;
}
// Команды /menu /status ... Возвращает true, если обработано
export async function onText(m, d, api = tgM) {
  const cmd = (m.text || '').trim().startsWith('/') ? m.text.trim().split(/\s+/)[0].split('@')[0].slice(1).toLowerCase() : '';
  if (!['menu', 'status', 'today', 'week', 'guard', 'accounts', 'notify'].includes(cmd)) return false;
  const f = findByChat(d, m.chat.id); if (!f) return false;
  const [uid, u] = f;
  if (!isPremium(u)) { await api('sendMessage', { chat_id: m.chat.id, text: NOPLAN }); return true; }
  if (cmd === 'menu') { await api('sendMessage', { chat_id: m.chat.id, text: `${HEAD}\n\nВыбери раздел:`, parse_mode: 'HTML', reply_markup: MENU() }); return true; }
  if (cmd === 'accounts') { const v = await acctsView(u, uid); await api('sendMessage', { chat_id: m.chat.id, text: v.text, parse_mode: 'HTML', reply_markup: v.kb }); return true; }
  if (cmd === 'notify') { const v = notifyView(u); await api('sendMessage', { chat_id: m.chat.id, text: v.text, parse_mode: 'HTML', reply_markup: v.kb }); return true; }
  await api('sendMessage', { chat_id: m.chat.id, text: await text(cmd, uid), parse_mode: 'HTML', reply_markup: cmd === 'today' || cmd === 'week' ? resultsKb('p', cmd) : BACK }); return true;
}

// Данные MT5 участника: закрытые сделки сразу и предупреждение, когда лимит компании выбран на 50 / 80 / 100%
export async function onEaMember(uid, login, prev, rec) {
  if (!prev) return;
  const now = Date.now(), seen = new Set((prev.trades || []).map((t) => t.pos));
  const fresh = (rec.trades || []).filter((t) => !seen.has(t.pos) && t.tc * 1000 > now - 6 * 3600e3);
  const risk = Number(rec.eq) < Number(rec.bal) * 0.998 || Number(rec.bal) < Number(prev.bal) - 0.01;
  if (!fresh.length && !risk) return;
  const { d } = await loadUsers(), u = d.users[uid], c = (u && u.pbot) || {};
  if (!u || !u.tgchat || !isPremium(u, now)) return;
  const deals = fresh.length && c.deals !== false, guard = risk && c.guard !== false; if (!deals && !guard) return;
  const s = await readBig(`feed/u/${uid}.json`, null, 'feed');
  const acc = summarize(s.data && s.data.state, { [login]: rec }, now).find((x) => x.login === String(login)); if (!acc) return;
  const msgs = deals ? dealMsgs(acc, fresh) : [];
  if (guard && acc.prop && guardMsgs(acc, Object.assign({}, c.sent), now).dirty) {
    let g = [];
    const r = await mutate((x) => { const q = x.users[uid]; if (!q) return { error: 'нет' }; q.pbot = q.pbot || {}; const o = guardMsgs(acc, q.pbot.sent || (q.pbot.sent = {}), now); g = o.msgs; return o.dirty ? { ok: true } : { error: 'без изменений' }; }, 'users: guard');
    if (!r.error) msgs.push(...g);
  }
  for (const text of msgs) for (const api of (u.kbot ? [tgK, tgM] : [tgM])) { const k = await api('sendMessage', { chat_id: u.tgchat, text, parse_mode: 'HTML', disable_web_page_preview: true }); if (k.ok) break; }
}

// Рассылка сигнала Премиум-участникам с лотами по их счетам
export async function fanout(b) {
  const { d } = await loadUsers(true); const now = Date.now(); let n = 0;
  const eaAll = await readBig('feed/cabinet_ea.json', null, 'feed').catch(() => null);
  const flag = b.kind === 'report' ? 'reports' : 'signals';   // отчёты и сигналы выключаются отдельно
  const ids = Object.entries(d.users || {}).filter(([, u]) => u.tgchat && isPremium(u, now) && (u.pbot || {})[flag] !== false);
  await Promise.all(ids.map(async ([uid, u]) => {
    try {
      const mine = b.sig || b.blocks || fundedOnly(b.text) ? await loadMine(uid, eaAll).catch(() => null) : null;
      if (fundedOnly(b.text) && !(mine && hasFunded(u.pbot, mine))) return;
      const full = String(b.text || '') + (b.blocks && mine ? await kindTail(b.blocks, b.blocksHead, mine) : '');
      let t = boldFunded(esc(full.slice(0, 3500)));
      // лоты не должны блокировать доставку: при ошибке или долгом расчёте (7 с) сигнал уходит без них
      if (b.sig) { try { const lb = await Promise.race([lotsBlock(b.sig, u.pbot || {}, mine || await loadMine(uid, eaAll)), new Promise((r) => setTimeout(() => r(''), 7000))]); if (lb) t = boldFunded(esc(ownText(String(b.text || '').slice(0, 3500)))) + lb; } catch (e) { /* без лотов */ } }
      // сначала «TP | Кабинет» (если участник его запускал), запасной канал «TP | Менеджер»; при отказе форматирования, обычный текст
      const chans = u.kbot ? [tgK, tgM] : [tgM];
      if (!u.kbot) t += `\n\n📲 Личный кабинет и сигналы с лотами теперь в боте «TP | Кабинет»: открой t.me/${KB_USER()} и нажми Start.`;
      const plain = full.slice(0, 3500); let done = false;
      for (const api of chans) {
        let r = await api('sendMessage', { chat_id: u.tgchat, text: t, parse_mode: 'HTML', disable_web_page_preview: true });
        if (!r.ok) r = await api('sendMessage', { chat_id: u.tgchat, text: plain, disable_web_page_preview: true });
        if (r.ok) { done = true; break; }
      }
      if (done) n++;
    } catch (e) { /* пропуск */ }
  }));
  return n;
}
