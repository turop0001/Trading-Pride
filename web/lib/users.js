// Участники кабинета: коды доступа, пароли (scrypt-хэш), сессии. Хранилище: feed/users.json (ветка feed).
// Токен сессии: uid.pv.exp.sig, подпись HMAC от PULT_KEY; смена пароля меняет pv и гасит старые токены.
// Владелец: ключ PULT_KEY из адреса /c/<ключ> или токен пользователя uid='owner' (личный пароль владельца).
import crypto from 'crypto';
import { readBig, writeJson, ensureBranch } from './gh';

const P = 'feed/users.json', BR = 'feed';
const secret = () => process.env.PULT_KEY || '';
const hmac = (s) => crypto.createHmac('sha256', secret()).update(s).digest('base64url').slice(0, 32);
const sha = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');
export const DAYS = 86400000;
export const siteUrl = () => process.env.PULT_SITE || 'https://trading-pride-three.vercel.app';
export async function mail(to, subject, text) {
  const key = process.env.RESEND_API_KEY; if (!key) return false;
  try {
    const r = await fetch('https://api.resend.com/emails', { method: 'POST', headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' }, body: JSON.stringify({ from: process.env.MAIL_FROM || 'Trading Pride <onboarding@resend.dev>', to: [to], subject, text }) });
    return r.ok;
  } catch (e) { return false; }
}

let cache = null, cacheAt = 0;
export async function loadUsers(fresh) {
  if (!fresh && cache && Date.now() - cacheAt < 15000) return cache;
  let r;
  try { r = await readBig(P, null, BR); } catch (e) { await ensureBranch(BR); r = await readBig(P, null, BR); }
  const d = r.data || { codes: {}, users: {}, logins: {} };
  d.codes = d.codes || {}; d.users = d.users || {}; d.logins = d.logins || {};
  cache = { d, sha: r.sha }; cacheAt = Date.now();
  return cache;
}
// fn меняет объект d; возвращает {error} для отказа или значение
export async function mutate(fn, msg) {
  for (let a = 0; a < 4; a++) {
    const { d, sha: s } = await loadUsers(true);
    const out = fn(d);
    if (out && out.error) return out;
    try { await writeJson(P, d, s, msg || 'users', BR, true); cache = null; return out || { ok: true }; }
    catch (e) { if (e.status === 409 || e.status === 422) continue; return { error: 'не записалось: ' + (e.message || e) }; }
  }
  return { error: 'конфликт записи, повтори' };
}

export function hashPw(pass) {
  const salt = crypto.randomBytes(16).toString('hex');
  return salt + ':' + crypto.scryptSync(String(pass), salt, 32).toString('hex');
}
export function checkPw(pass, stored) {
  if (!stored) return false;
  const [salt, h] = stored.split(':');
  const x = crypto.scryptSync(String(pass), salt, 32).toString('hex');
  return x.length === h.length && crypto.timingSafeEqual(Buffer.from(x), Buffer.from(h));
}
export const pwOk = (p) => typeof p === 'string' && p.length >= 8 && p.length <= 200;
export const loginOk = (l) => /^[a-z0-9._-]{3,32}$/.test(l);
export const newCode = () => 'TP-' + crypto.randomBytes(5).toString('hex').toUpperCase().replace(/(.{5})(.{5})/, '$1-$2');
export const codeHash = (c) => sha(String(c).trim().toUpperCase());

export function makeToken(u, uid) {
  const exp = Date.now() + 30 * DAYS;
  const body = `${uid}.${u.pv || 1}.${exp}`;
  return body + '.' + hmac('tok|' + body);
}
export const eaToken = (uid) => `ea.${uid}.${hmac('ea|' + uid)}`;

// -> {owner:bool, uid, user} | null
export async function who(req, opts) {
  const k = String(req.headers['x-pult-key'] || req.query.k || '');
  if (!k) return null;
  if (secret() && k === secret()) return { owner: true, uid: 'owner', key: true };
  if (k.startsWith('ea.')) {
    if (!(opts && opts.ea)) return null;
    const [, uid, sig] = k.split('.');
    if (!uid || sig !== hmac('ea|' + uid)) return null;
    const { d } = await loadUsers();
    return d.users[uid] && !d.users[uid].blocked ? { owner: uid === 'owner', uid, user: d.users[uid], ea: true } : null;
  }
  const p = k.split('.');
  if (p.length !== 4) return null;
  const [uid, pv, exp, sig] = p;
  if (sig !== hmac(`tok|${uid}.${pv}.${exp}`) || +exp < Date.now()) return null;
  const { d } = await loadUsers();
  const u = d.users[uid];
  if (!u || String(u.pv || 1) !== pv || u.blocked || (u.until && u.until < Date.now())) return null;
  const now = Date.now();
  if (!u.last || now - u.last > 600000) {   // «был в кабинете»: пишем не чаще раза в 10 минут
    if (!seenAt.get(uid) || now - seenAt.get(uid) > 600000) {
      seenAt.set(uid, now); u.last = now;
      mutate((x) => { if (x.users[uid]) x.users[uid].last = now; }, 'users: seen').catch(() => {});
    }
  }
  return { owner: uid === 'owner', uid, user: u };
}
const seenAt = new Map();

// грубое ограничение попыток входа (в памяти инстанса)
const tries = new Map();
export function throttle(key) {
  const now = Date.now(); const a = (tries.get(key) || []).filter((t) => now - t < 600000);
  if (a.length >= 8) return false;
  a.push(now); tries.set(key, a); return true;
}
