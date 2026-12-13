// Приём оплат из Tribute (вебхуки подписок): продлевает срок доступа участника в кабинете.
// Переменная окружения Vercel: TRIBUTE_API_KEY (ключ из Creator Dashboard → Settings → API Keys, им же подписываются вебхуки).
// URL вебхука в Tribute: https://<сайт>/api/tribute. Подпись: заголовок trbt-signature = HMAC-SHA256(тело запроса, ключ), hex или base64.
// Участник находится по Telegram: @ник (поле при регистрации) или числовой id. Оплата без аккаунта ждёт регистрации (d.paid).
import crypto from 'crypto';
import { mutate } from '../../lib/users';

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
    return { ok: true, matched: !!id };
  }, 'users: tribute ' + name);
  if (r.error) { res.status(500).json({ error: r.error }); return; }   // Tribute повторит доставку
  res.status(200).json({ status: 'ok' });
}
