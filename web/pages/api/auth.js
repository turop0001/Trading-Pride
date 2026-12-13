// Вход в кабинет по коду доступа и паролю + админка кодов.
// POST {a:'redeem',code,login,pass,name} | {a:'login',login,pass} | {a:'passwd',old,pass} | {a:'setowner',login,pass}
// Админ (только владелец): {a:'codeNew',note,days,reset} {a:'codeDel',h} {a:'userDel',uid} {a:'userBlock',uid,v} {a:'userReset',uid}; GET -> {me, admin?}
import { randomBytes } from 'crypto';
import { loadUsers, mutate, who, hashPw, checkPw, pwOk, loginOk, newCode, codeHash, makeToken, eaToken, throttle, DAYS } from '../../lib/users';

const pub = (id, u) => ({ uid: id, login: u.login, name: u.name || '', created: u.created, last: u.last || 0, blocked: !!u.blocked, logins: Object.keys(u.lg || {}) });

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  try {
    const w = await who(req);
    if (req.method === 'GET') {
      if (!w) { res.status(401).json({ error: 'нет доступа' }); return; }
      const { d } = await loadUsers(true);
      const u = d.users[w.uid];
      const out = { me: { uid: w.uid, owner: !!w.owner, login: u ? u.login : '', name: u ? u.name : '', hasPw: !!u, viaKey: !!w.key }, ea: u ? eaToken(w.uid) : '' };
      if (w.owner) {
        out.users = Object.entries(d.users).filter(([id]) => id !== 'owner').map(([id, x]) => pub(id, x));
        out.codes = Object.entries(d.codes).map(([h, c]) => ({ h, note: c.note || '', created: c.created, exp: c.exp, reset: c.reset || '', used: c.used || 0, usedBy: c.usedBy || '' }));
      }
      res.status(200).json(out); return;
    }
    if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
    const b = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    const ip = String(req.headers['x-forwarded-for'] || '').split(',')[0] || 'x';
    const login = String(b.login || '').trim().toLowerCase();

    if (b.a === 'login') {
      if (!throttle('l' + ip) || !throttle('u' + login)) { res.status(429).json({ error: 'слишком много попыток, подожди 10 минут' }); return; }
      const { d } = await loadUsers(true);
      const id = Object.keys(d.users).find((k) => d.users[k].login === login);
      const u = id && d.users[id];
      if (!u || u.blocked || !checkPw(String(b.pass || ''), u.pw)) { res.status(401).json({ error: 'неверный логин или пароль' }); return; }
      u.last = Date.now();
      mutate((x) => { if (x.users[id]) x.users[id].last = u.last; }, 'users: login').catch(() => {});
      res.status(200).json({ ok: true, token: makeToken(u, id), owner: id === 'owner' }); return;
    }

    if (b.a === 'redeem') {
      if (!throttle('r' + ip)) { res.status(429).json({ error: 'слишком много попыток, подожди 10 минут' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      const h = codeHash(b.code || '');
      let uid = '', tok = null;
      const r = await mutate((d) => {
        const c = d.codes[h];
        if (!c || c.used) return { error: 'код не найден или уже использован' };
        if (c.exp && c.exp < Date.now()) return { error: 'срок кода истёк' };
        if (c.reset) {
          const u = d.users[c.reset]; if (!u) return { error: 'пользователь удалён' };
          u.pw = hashPw(b.pass); u.pv = (u.pv || 1) + 1; uid = c.reset; tok = u;
        } else {
          if (!loginOk(login)) return { error: 'логин: 3-32 символа, латиница, цифры, . _ -' };
          if (Object.values(d.users).some((u) => u.login === login)) return { error: 'такой логин уже занят' };
          uid = randomBytes(4).toString('hex');
          tok = { login, name: String(b.name || '').slice(0, 40), pw: hashPw(b.pass), pv: 1, created: Date.now(), lg: {} };
          d.users[uid] = tok;
        }
        c.used = Date.now(); c.usedBy = uid;
        return { ok: true };
      }, 'users: redeem');
      if (r.error) { res.status(400).json(r); return; }
      res.status(200).json({ ok: true, token: makeToken(tok, uid) }); return;
    }

    if (!w) { res.status(401).json({ error: 'нет доступа' }); return; }

    if (b.a === 'setowner') {   // личный пароль владельца (только по ключу из адреса или своей сессии)
      if (!w.owner) { res.status(403).json({ error: 'только владелец' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      let tok = null;
      const r = await mutate((d) => {
        const ex = d.users.owner;
        if (ex && !w.key && !checkPw(String(b.old || ''), ex.pw)) return { error: 'текущий пароль неверный' };
        const l = login || (ex && ex.login);
        if (!loginOk(l)) return { error: 'логин: 3-32 символа, латиница, цифры, . _ -' };
        if (Object.entries(d.users).some(([k, u]) => k !== 'owner' && u.login === l)) return { error: 'такой логин занят' };
        d.users.owner = { login: l, name: (ex && ex.name) || 'Владелец', pw: hashPw(b.pass), pv: ex ? (ex.pv || 1) + 1 : 1, created: ex ? ex.created : Date.now(), lg: {} };
        tok = d.users.owner; return { ok: true };
      }, 'users: owner pw');
      if (r.error) { res.status(400).json(r); return; }
      res.status(200).json({ ok: true, token: makeToken(tok, 'owner') }); return;
    }

    if (b.a === 'passwd') {
      if (w.key) { res.status(400).json({ error: 'открыто по ключу: задай личный пароль владельца (setowner)' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      let tok = null;
      const r = await mutate((d) => {
        const u = d.users[w.uid];
        if (!u || !checkPw(String(b.old || ''), u.pw)) return { error: 'текущий пароль неверный' };
        u.pw = hashPw(b.pass); u.pv = (u.pv || 1) + 1; tok = u; return { ok: true };
      }, 'users: passwd');
      if (r.error) { res.status(400).json(r); return; }
      res.status(200).json({ ok: true, token: makeToken(tok, w.uid) }); return;
    }

    if (!w.owner) { res.status(403).json({ error: 'только админ' }); return; }

    if (b.a === 'codeNew') {
      const code = newCode(), h = codeHash(code), days = Math.max(1, Math.min(90, +b.days || 14));
      const r = await mutate((d) => { d.codes[h] = { note: String(b.note || '').slice(0, 60), created: Date.now(), exp: Date.now() + days * DAYS, ...(b.reset ? { reset: String(b.reset) } : {}) }; return { ok: true }; }, 'users: code');
      res.status(r.error ? 400 : 200).json(r.error ? r : { ok: true, code, h }); return;
    }
    if (b.a === 'codeDel') { const r = await mutate((d) => { delete d.codes[String(b.h)]; return { ok: true }; }, 'users: code del'); res.status(200).json(r); return; }
    if (b.a === 'userBlock') { const r = await mutate((d) => { const u = d.users[String(b.uid)]; if (!u || b.uid === 'owner') return { error: 'нет такого' }; u.blocked = !!b.v; return { ok: true }; }, 'users: block'); res.status(r.error ? 400 : 200).json(r); return; }
    if (b.a === 'userDel') {
      const r = await mutate((d) => {
        const id = String(b.uid); if (id === 'owner' || !d.users[id]) return { error: 'нет такого' };
        delete d.users[id]; for (const k of Object.keys(d.logins)) if (d.logins[k] === id) delete d.logins[k]; return { ok: true };
      }, 'users: del');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    res.status(400).json({ error: 'неизвестное действие' });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e) }); }
}
