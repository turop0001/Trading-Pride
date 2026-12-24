// Будильник канала @trading_pride независимо от расписания GitHub (09.11.2026).
// GitHub-cron опаздывал на 4–8 часов (черновики приходили в 14:00 МСК, посты выходили не в 10:00/19:00).
// Эту функцию дёргает /api/feed (MT5 шлёт свечи каждую минуту) и /api/chtick; всё идемпотентно, расписание GitHub остаётся запасным.
//  1) публикует одобренные посты (status=scheduled), чьё время `at` наступило; перед отправкой «занимает» пост (status=publishing с sha) — двойной публикации нет;
//  2) если сегодня (после 06:30 МСК) нет утреннего или вечернего черновика — запускает channel_posts.yml именно для недостающего, при повторе пишет владельцу.
import { readJson, writeJson } from './gh';
import { notifyWork } from './work';

const CP = () => process.env.CP_BOT_TOKEN || '';
const CHANNEL = () => process.env.CP_CHANNEL || '@trading_pride';
const tg = (m, body) => fetch(`https://api.telegram.org/bot${CP()}/${m}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());
const MK = { photo: ['sendPhoto', 'photo'], video: ['sendVideo', 'video'], animation: ['sendAnimation', 'animation'] };
const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const htmlText = (t) => { const i = t.indexOf('\n'); return i < 0 ? '<b>' + esc(t) + '</b>' : '<b>' + esc(t.slice(0, i)) + '</b>' + esc(t.slice(i)); };
const DR = 'channel/drafts.json', BR = 'channel';
const ghh = () => ({ Authorization: `Bearer ${process.env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' });
const repo = () => process.env.GH_REPO || 'turop0001/Trading-Pride';

async function publishDue(data, sha, now) {
  let done = 0;
  for (const id of Object.keys(data).sort()) {
    const d = data[id];
    if (d.status === 'publishing' && !d.pub && d.claim && now - new Date(d.claim) > 5 * 60e3) d.status = 'scheduled';   // зависший захват (сбой между захватом и отправкой)
    if (d.status !== 'scheduled' || !d.at || new Date(d.at) > now) continue;
    d.status = 'publishing'; d.claim = now.toISOString();
    let w;
    try { w = await writeJson(DR, data, sha, 'channel: ' + id + ' публикуется', BR, true); } catch (e) { return { done, stop: 'conflict' }; }
    sha = w.content.sha;
    const cap = htmlText(d.text);
    const m = d.photo ? MK[d.kind] || MK.photo : null;
    let r;
    try { r = d.poll ? await tg('sendPoll', { chat_id: CHANNEL(), question: d.poll.q, options: d.poll.opts, is_anonymous: true }) : m ? await tg(m[0], { chat_id: CHANNEL(), [m[1]]: d.photo, caption: cap.slice(0, 1024), parse_mode: 'HTML' }) : await tg('sendMessage', { chat_id: CHANNEL(), text: cap, parse_mode: 'HTML' }); } catch (e) { r = { ok: false, description: String(e.message || e) }; }
    if (!r.ok) {
      d.status = 'scheduled'; d.err = String(r.description || '').slice(0, 120);
      try { w = await writeJson(DR, data, sha, 'channel: ' + id + ' не опубликован', BR, true); sha = w.content.sha; } catch (e) {}
      continue;
    }
    d.status = 'published'; d.pub = now.toISOString(); d.msg_id = r.result && r.result.message_id; delete d.at; delete d.err; delete d.claim;
    for (let k = 0; k < 3; k++) {
      try { w = await writeJson(DR, data, sha, 'channel: ' + id + ' опубликован', BR, true); sha = w.content.sha; break; }
      catch (e) { const f = await readJson(DR, {}, BR); Object.assign(data, f.data, { [id]: d }); sha = f.sha; }
    }
    done++;
    try {
      if (d.owner_chat && d.owner_mid) {
        const ch = CHANNEL().replace(/^@/, '');
        const hm = new Date(now.getTime() + 3 * 3600e3).toISOString().slice(11, 16);
        await tg('editMessageReplyMarkup', { chat_id: d.owner_chat, message_id: d.owner_mid, reply_markup: { inline_keyboard: [[{ text: '✅ Опубликовано ' + hm, callback_data: 'x:' + id }], [{ text: '🔗 Открыть в канале', url: `https://t.me/${ch}/${d.msg_id}` }]] } });
      }
    } catch (e) {}
  }
  return { done };
}

// Утро (слот 10:00 МСК) = новость; вечер (19:00 МСК) = недельный календарь рубрик, как в channel_poster/run.py.
// Цель (11.11.2026): каждое утро к 07:00 МСК оба черновика у владельца. Окно проверки с 06:30 МСК (03:30 UTC); не хватает одного из двух — дозаказываем именно его.
const WEEK = ['diary', 'trade', 'clubq', 'club', 'review', 'humor', 'clubq'];   // пн..вс, как в channel_poster/run.py
const eveningCat = (now) => WEEK[(now.getUTCDay() + 6) % 7];
const HOLIDAY = { '2026-12-25': false, '2026-12-31': true };   // дни поздравлений (channel_poster/holiday_posts.json); true = вместо вечерней рубрики
const pollDay = (now) => [0, 2, 4, 6].includes((now.getUTCDay() + 6) % 7);   // опрос в слоте 14:00 МСК: пн, ср, пт, вс
async function alertOwner(data, text) {
  const chat = process.env.CP_OWNER_ID || (Object.values(data).find((x) => x.owner_chat) || {}).owner_chat;
  if (chat) { try { await tg('sendMessage', { chat_id: chat, text }); } catch (e) {} }
}

async function ensureDrafts(data, now) {
  const h = now.getUTCHours() + now.getUTCMinutes() / 60;
  if (h < 3.5 || h >= 15) return 'off';
  const today = now.toISOString().slice(0, 10);
  const mine = Object.values(data).filter((x) => !x.urgent && String(x.ts || '').slice(0, 10) === today);
  const needNews = !mine.some((x) => x.cat === 'news');
  const needHol = today in HOLIDAY && !mine.some((x) => x.cat === 'holiday');
  const needEve = !HOLIDAY[today] && !mine.some((x) => x.cat !== 'news' && x.cat !== 'poll' && x.cat !== 'holiday');
  const needPoll = pollDay(now) && !mine.some((x) => x.cat === 'poll');
  if (!needNews && !needEve && !needPoll && !needHol) return 'have';
  const r = await fetch(`https://api.github.com/repos/${repo()}/actions/workflows/channel_posts.yml/runs?created=%3E%3D${today}&per_page=20`, { headers: ghh(), cache: 'no-store' });
  if (!r.ok) return 'api' + r.status;
  const runs = (await r.json()).workflow_runs || [];
  if (runs.some((x) => x.status !== 'completed')) return 'running';                                   // запуск уже идёт
  const last = runs.reduce((m, x) => Math.max(m, new Date(x.updated_at).getTime()), 0);
  if (last && now.getTime() - last < 8 * 60e3) return 'wait';                                          // дать данным подтянуться после завершённого запуска
  if (runs.length >= 8) return 'limit';                                                                // не больше 6 запусков в сутки
  const miss = [needNews && 'news', needPoll && 'poll', needEve && eveningCat(now), needHol && 'holiday'].filter(Boolean);
  const only = miss.length === 1 + (pollDay(now) ? 1 : 0) + (HOLIDAY[today] ? 0 : 1) + (today in HOLIDAY ? 1 : 0) ? '' : miss[0];   // не хватает всего: полный запуск; иначе по одной рубрике за раз
  const d = await fetch(`https://api.github.com/repos/${repo()}/actions/workflows/channel_posts.yml/dispatches`, { method: 'POST', headers: { ...ghh(), 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: 'main', inputs: only ? { dry: '0', cat: only } : { dry: '0' } }) });
  if (d.status !== 204) return 'dispatch' + d.status;
  if (runs.length === 4) await notifyWork('system', '⚠️ Черновики для канала не готовы после ' + runs.length + ' запусков\n\n• не хватает: ' + miss.map((x) => (x === 'news' ? 'утренняя новость' : x === 'poll' ? 'опрос' : x === 'holiday' ? 'поздравление' : 'вечерний пост')).join(', ') + '\n• запустил ещё раз');
  if (runs.length === 1 || runs.length === 4) await alertOwner(data, '⚠️ К 07:30 МСК черновики на сегодня не готовы' + (only ? ' (не хватает: ' + (only === 'news' ? 'утренней новости' : only === 'holiday' ? 'поздравления' : 'вечернего поста') + ')' : '') + '. Запустил подготовку повторно, пришлю через 1–3 минуты.');
  return 'dispatched' + (only ? ':' + only : '');
}

export async function channelTick() {
  if (!CP() || !process.env.GH_TOKEN) return { off: 'no env' };
  const now = new Date();
  const { data, sha } = await readJson(DR, {}, BR);
  const pub = await publishDue(data, sha, now);
  let gen = 'skip';
  try { gen = await ensureDrafts(data, now); } catch (e) { gen = 'err'; }
  return { pub: pub.done, stop: pub.stop, gen };
}
