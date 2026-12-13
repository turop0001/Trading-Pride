// Приём оплат из Tribute (вебхуки подписок): продлевает срок доступа участника в кабинете.
// Переменная окружения Vercel: TRIBUTE_API_KEY (ключ из Creator Dashboard → Settings → API Keys, им же подписываются вебхуки).
// URL вебхука в Tribute: https://<сайт>/api/tribute. Подпись: заголовок trbt-signature = HMAC-SHA256(тело запроса, ключ), hex или base64.
// Участник находится по Telegram: @ник (поле при регистрации) или числовой id. Оплата без аккаунта ждёт регистрации (d.paid).
import crypto from 'crypto';
import { mutate, newCode, codeHash, DAYS } from '../../lib/users';
import { sendCode } from '../../lib/mgr';
import { notifyWork } from '../../lib/work';

export const config = { api: { bodyParser: false } };

const raw = (req) => new Promise((ok, no) => { const c = []; req.on('data', (x) => c.push(x)); req.on('end', () => ok(Buffer.concat(c))); req.on('error', no); });
const planOf = (n) => { const s = String(n || '').toLowerCase(); return /менто|1\s*на\s*1|персонал/.test(s) ? 'Менторство' : /копи|copy/.test(s) ? 'Копитрейдинг' : /прем|полн|premium/.test(s) ? 'Премиум' : /баз|basic/.test(s) ? 'Базовый' : String(n || '').slice(0, 30); };
export const tgKey = (u) => String(u || '').replace(/^@/, '').trim().toLowerCase();

export default async function handler(req, res) {
  if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
  const key = process.env.TRIBUTE_API_KEY;
  const body = await raw(req);
  if (!key) { res.status(503).json({ error: 'TRIBUTE_API_KEY не задан' }); return; }
  const sig = String(req.headers['trbt-signature'] || '');
  const hex = crypto.createHmac('sha256', key).update(body).digest('hex'), b64 = crypto.createHmac('sha256', key).update(body).digest('base64');
  const same = (a, b) => a.length === b.length && crypto.timingSafeEqual(Buffer.from(a), Buffer.from(b));
  if (!sig || !(same(sig, hex) || same(sig, b64))) { res.status(401).json({ error: 'bad signature' }); return; }
  let ev; try { ev = JSON.parse(body.toString('utf8')); } catch (e) { res.status(400).json({ error: 'bad json' }); return; }
  const name = ev.name, p = ev.payload || {};
  if (!['new_subscription', 'renewed_subscription', 'cancelled_subscription'].includes(name)) { res.status(200).json({ status: 'ok', ignored: name }); return; }
  const exp = Date.parse(p.expires_at); const tgid = String(p.telegram_user_id || ''), un = tgKey(p.telegram_username);
  if (!isFinite(exp)) { res.status(400).json({ error: 'нет expires_at' }); return; }
  const evKey = [name, p.subscription_id, p.period_id, p.expires_at, tgid].join('|');
  const r = await mutate((d) => {
    d.tev = d.tev || [];
    if (d.tev.includes(evKey)) return { ok: true, dup: true };
    d.tev.push(evKey); d.tev = d.tev.slice(-300);
    const plan = planOf(p.subscription_name);
    const id = Object.keys(d.users).find((k) => k !== 'owner' && ((tgid && d.users[k].tgid === tgid) || (un && d.users[k].tg === un)));
    if (name === 'cancelled_subscription') {
      if (id) { d.users[id].auto = false; d.users[id].cancelNote = String(p.cancel_reason || '').slice(0, 80); }
      else { d.paid = d.paid || {}; const k = un ? 'u:' + un : 'i:' + tgid; if (d.paid[k]) d.paid[k].auto = false; }
      return { ok: true, matched: !!id };
    }
    // сумма: Tribute присылает в минимальных единицах валюты (центы) — подтвердить первым тестовым платежом
    const amt = Math.round((+p.amount || 0)) / 100;
    const pay = { ts: Date.now(), amount: amt, days: Math.max(1, Math.round((exp - Date.now()) / 864e5)), plan, note: 'Tribute · ' + (p.period || '') + (p.type && p.type !== 'regular' ? ' · ' + p.type : ''), from: Date.now(), to: exp, src: 'tribute' };
    if (id) {
      const u = d.users[id]; u.until = Math.max(u.until || 0, exp); u.plan = plan; u.blocked = false; u.auto = true; u.cancelNote = '';
      if (tgid) u.tgid = tgid; (u.pays = u.pays || []).push(pay);
    } else {
      d.paid = d.paid || {}; const k = un ? 'u:' + un : 'i:' + tgid;
      d.paid[k] = { until: Math.max((d.paid[k] && d.paid[k].until) || 0, exp), plan, tgid, un, auto: true, pays: [...((d.paid[k] && d.paid[k].pays) || []), pay].slice(-20) };
    }
    const out = { ok: true, matched: !!id };
    // Премиум без кабинета: сразу выдаём код доступа (клиенту уйдёт от Томми)
    if (!id && plan === 'Премиум' && name === 'new_subscription') {
      const k = un ? 'u:' + un : 'i:' + tgid, pk = d.paid[k];
      if (pk && !pk.codeSent && !(pk.codeHash && d.codes[pk.codeHash] && !d.codes[pk.codeHash].used)) {
        const code = newCode(), h = codeHash(code);
        d.codes[h] = { note: 'Tribute авто ' + (un ? '@' + un : tgid), created: Date.now(), exp: Date.now() + 30 * DAYS, acc: 0, auto: true, pk: k, ...(un ? { un } : {}), ...(tgid ? { tgid } : {}) };
        pk.code = code; pk.codeHash = h; out.code = code; out.h = h; out.k = k;
      }
    }
    return out;
  }, 'users: tribute ' + name);
  if (r.error) { res.status(500).json({ error: r.error }); return; }   // Tribute повторит доставку
  // После записи: код клиенту (если он уже нажимал /start у Томми) и карточка в «Оплаты»
  try {
    let sentNow = false;
    if (r.code && tgid) { sentNow = await sendCode(tgid, r.code); if (sentNow) await mutate((d) => { const v = d.paid && d.paid[r.k]; if (v) { delete v.code; v.codeSent = Date.now(); } return { ok: true }; }, 'users: code sent'); }
    const who = un ? '@' + un : 'id ' + tgid;
    const ttl = name === 'new_subscription' ? '💰 Новая подписка' : name === 'renewed_subscription' ? '🔁 Продление' : '🚫 Отмена подписки';
    const line = ttl + ': ' + plan + '\n' + who + (name === 'cancelled_subscription' ? '\nПричина: ' + String(p.cancel_reason || '—').slice(0, 80) : '\nСумма из Tribute: ' + p.amount + ' ' + (p.currency || '') + ' (проверь единицы)\nДо: ' + new Date(exp).toISOString().slice(0, 10)) + (r.matched ? '\nКабинет: найден' : '\nКабинет: ещё не зарегистрирован');
    const extra = r.code ? (sentNow ? '\n🔑 Код отправлен клиенту автоматически.' : '\n🔑 Код выдан и ждёт: клиент получит его, когда нажмёт /start у Томми.') : '';
    await notifyWork('pay', line + extra, r.h ? { inline_keyboard: [[{ text: '↩ Отозвать код', callback_data: 'w:rv:' + r.h.slice(0, 20) }]] } : undefined);
  } catch (e) { /* уведомления не ломают приём оплаты */ }
  res.status(200).json({ status: 'ok' });
}
