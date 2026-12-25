// Вход в кабинет по коду доступа и паролю + админка кодов.
// POST {a:'redeem',code,login,pass,name} | {a:'login',login,pass} | {a:'passwd',old,pass} | {a:'setowner',login,pass}
// Админ (только владелец): {a:'codeNew',note,days,reset} {a:'codeDel',h} {a:'userDel',uid} {a:'userBlock',uid,v} {a:'userReset',uid}; GET -> {me, admin?}
import { randomBytes, createHash } from 'crypto';
import { loadUsers, mutate, who, hashPw, checkPw, pwOk, loginOk, newCode, codeHash, makeToken, eaToken, throttle, DAYS, mail, siteUrl } from '../../lib/users';

const emailOk = (e) => /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$/.test(e) && e.length <= 254;
const site = siteUrl;
const pub = (id, u) => ({ uid: id, login: u.login, email: u.email || '', name: u.name || '', created: u.created, last: u.last || 0, tg: u.tg || '', auto: u.auto !== false && !!u.tgid, blocked: !!u.blocked, until: u.until || 0, plan: u.plan || '', pays: (u.pays || []).slice(-20).reverse(), logins: Object.keys(u.lg || {}) });

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  try {
    const w = await who(req);
    if (req.method === 'GET') {
      if (!w) { res.status(401).json({ error: 'нет доступа' }); return; }
      const { d } = await loadUsers(true);
      const u = d.users[w.uid];
      const out = { me: { tgbound: !!(u && u.tgchat), kbot: !!(u && u.kbot), uid: w.uid, owner: !!w.owner, login: u ? u.login : '', email: u ? u.email || '' : '', mail: !!process.env.RESEND_API_KEY, name: u ? u.name : '', hasPw: !!u, viaKey: !!w.key, until: u ? u.until || 0 : 0, plan: u ? u.plan || '' : '', blocked: false, pays: u ? (u.pays || []).slice(-12).reverse() : [] }, ea: u ? eaToken(w.uid) : '' };
      if (w.owner) {
        out.users = Object.entries(d.users).filter(([id]) => id !== 'owner').map(([id, x]) => pub(id, x));
        out.trash = Object.entries(d.trash || {}).map(([id, t]) => ({ uid: id, login: t.u.login, name: t.u.name || '', email: t.u.email || '', plan: t.u.plan || '', until: t.u.until || 0, ts: t.ts })).sort((a, b) => b.ts - a.ts);
        out.paid = Object.entries(d.paid || {}).map(([k, v]) => ({ k, until: v.until, plan: v.plan, tg: v.un || '', tgid: v.tgid || '' }));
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
      if (!u || !checkPw(String(b.pass || ''), u.pw)) { res.status(401).json({ error: 'неверный логин или пароль' }); return; }
      if (u.blocked) { res.status(403).json({ error: 'доступ закрыт, напиши менеджеру' }); return; }
      if (u.until && u.until < Date.now()) { res.status(403).json({ error: 'срок доступа закончился. Все твои данные и журнал сохранены: оплати подписку в Tribute (или напиши менеджеру), и кабинет откроется со всей историей' }); return; }
      u.last = Date.now();
      mutate((x) => { if (x.users[id]) x.users[id].last = u.last; }, 'users: login').catch(() => {});
      res.status(200).json({ ok: true, token: makeToken(u, id), owner: id === 'owner' }); return;
    }

    if (b.a === 'redeem') {
      if (!throttle('r' + ip)) { res.status(429).json({ error: 'слишком много попыток, подожди 10 минут' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      const email = String(b.email || '').trim().toLowerCase();
      const tg = String(b.tg || '').replace(/^@/, '').trim().toLowerCase();
      const h = codeHash(b.code || '');
      let uid = '', tok = null;
      const r = await mutate((d) => {
        const c = d.codes[h];
        if (!c || c.used) return { error: 'код не найден или уже использован' };
        if (c.exp && c.exp < Date.now()) return { error: 'срок кода истёк' };
        if (c.un && !c.reset && tg !== c.un) return { error: 'Ник не совпадает с тем, с которого прошла оплата. Укажи свой ник из Telegram (Настройки → Имя пользователя): он начинается на «' + c.un.slice(0, 2) + '», всего ' + c.un.length + ' символов, без @.' };
        if (c.reset) {
          const u = d.users[c.reset]; if (!u) return { error: 'пользователь удалён' };
          u.pw = hashPw(b.pass); u.pv = (u.pv || 1) + 1; uid = c.reset; tok = u;
        } else if (c.pk && d.paid && d.paid[c.pk] && Object.keys(d.users).some((k) => k !== 'owner' && d.users[k].email === email && !d.users[k].tgid && !d.users[k].tg)) {
          // Продление через Tribute для аккаунта без привязки к Telegram: оплата присоединяется к старому аккаунту (пароль не меняем, токен не выдаём)
          const eid = Object.keys(d.users).find((k) => k !== 'owner' && d.users[k].email === email && !d.users[k].tgid && !d.users[k].tg);
          const eu = d.users[eid], pk = d.paid[c.pk];
          eu.until = Math.max(eu.until || 0, pk.until || 0); eu.plan = pk.plan || eu.plan; eu.auto = pk.auto !== false; eu.blocked = false;
          if (pk.tgid) eu.tgid = pk.tgid; if (pk.un) eu.tg = pk.un; else if (tg) eu.tg = tg;
          eu.pays = [...(eu.pays || []), ...(pk.pays || [])].slice(-40);
          delete d.paid[c.pk]; c.used = Date.now(); c.usedBy = eid;
          return { ok: true, linked: true };
        } else {
          if (!loginOk(login)) return { error: 'логин: 3-32 символа, латиница, цифры, . _ -' };
          if (!emailOk(email)) return { error: 'укажи рабочий email: на него придёт ссылка, если забудешь пароль' };
          if (Object.values(d.users).some((u) => u.email === email)) return { error: 'этот email уже используется' };
          if (Object.values(d.users).some((u) => u.login === login)) return { error: 'такой логин уже занят' };
          if (tg && !/^[a-z0-9_]{4,32}$/.test(tg)) return { error: 'Telegram-ник: латиница, цифры, _ (от 4 символов)' };
          uid = randomBytes(4).toString('hex');
          tok = { login, email, name: String(b.name || '').slice(0, 40), pw: hashPw(b.pass), pv: 1, created: Date.now(), last: Date.now(), lg: {}, ...(tg ? { tg } : {}), ...(c.acc ? { until: Date.now() + c.acc * DAYS } : {}) };
          const pkKey = (c.pk && d.paid && d.paid[c.pk]) ? c.pk : (tg ? 'u:' + tg : ''); const pk = pkKey && d.paid && d.paid[pkKey];   // оплата в Tribute до регистрации
          if (pk) { tok.until = Math.max(tok.until || 0, pk.until); tok.plan = pk.plan; tok.auto = pk.auto !== false; if (pk.tgid) tok.tgid = pk.tgid; if (!tok.tg && pk.un) tok.tg = pk.un; tok.pays = pk.pays || []; delete d.paid[pkKey]; }
          d.users[uid] = tok;
        }
        c.used = Date.now(); c.usedBy = uid;
        return { ok: true };
      }, 'users: redeem');
      if (r.error) { res.status(400).json(r); return; }
      if (r.linked) { res.status(200).json({ ok: true, linked: true, msg: 'Оплата привязана к твоему старому аккаунту с этим email. Войди со своим прежним логином и паролем: все данные на месте.' }); return; }
      res.status(200).json({ ok: true, token: makeToken(tok, uid) }); return;
    }

    if (b.a === 'forgot') {
      const email = String(b.email || '').trim().toLowerCase();
      if (!throttle('f' + ip) || !throttle('e' + email)) { res.status(429).json({ error: 'слишком много запросов, подожди 10 минут' }); return; }
      if (!process.env.RESEND_API_KEY) { res.status(200).json({ ok: true, nomail: true }); return; }
      const raw = randomBytes(24).toString('hex'); let sendTo = '';
      await mutate((d) => {
        const id = Object.keys(d.users).find((k) => d.users[k].email === email && !d.users[k].blocked);
        if (!id) return { ok: true };
        d.resets = d.resets || {};
        for (const k of Object.keys(d.resets)) if (d.resets[k].exp < Date.now()) delete d.resets[k];
        d.resets[createHash('sha256').update(raw).digest('hex')] = { uid: id, exp: Date.now() + 30 * 60000 };
        sendTo = email; return { ok: true };
      }, 'users: forgot');
      if (sendTo) await mail(sendTo, 'Trading Pride: сброс пароля', 'Чтобы задать новый пароль, открой ссылку (действует 30 минут):\n' + site() + '/cabinet?reset=' + raw + '\n\nЕсли ты не просил сброс, просто проигнорируй письмо: пароль не изменится.');
      res.status(200).json({ ok: true }); return;   // ответ одинаковый независимо от того, есть ли такой email
    }
    if (b.a === 'resetpw') {
      if (!throttle('p' + ip)) { res.status(429).json({ error: 'слишком много попыток, подожди 10 минут' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      const h = createHash('sha256').update(String(b.token || '')).digest('hex'); let uid = '', tok = null;
      const r = await mutate((d) => {
        const t = d.resets && d.resets[h];
        if (!t || t.exp < Date.now() || !d.users[t.uid]) return { error: 'ссылка устарела, запроси новую' };
        const u = d.users[t.uid]; u.pw = hashPw(b.pass); u.pv = (u.pv || 1) + 1; delete d.resets[h]; uid = t.uid; tok = u; return { ok: true };
      }, 'users: reset');
      if (r.error) { res.status(400).json(r); return; }
      res.status(200).json({ ok: true, token: makeToken(tok, uid) }); return;
    }

    if (!w) { res.status(401).json({ error: 'нет доступа' }); return; }

    if (b.a === 'tglink') {   // ссылка привязки личного Telegram (бот «TP | Менеджер»)
      const { tgBindToken, KB_USER } = await import('../../lib/mgr');
      res.status(200).json({ ok: true, url: 'https://t.me/' + KB_USER() + '?start=b_' + tgBindToken(w.uid) }); return;
    }
    if (b.a === 'setemail') {
      const email = String(b.email || '').trim().toLowerCase();
      if (!emailOk(email)) { res.status(400).json({ error: 'некорректный email' }); return; }
      const r = await mutate((d) => {
        const u = d.users[w.uid]; if (!u) return { error: 'сначала задай логин и пароль' };
        if (!checkPw(String(b.old || ''), u.pw)) return { error: 'текущий пароль неверный' };
        if (Object.entries(d.users).some(([k, x]) => k !== w.uid && x.email === email)) return { error: 'этот email уже используется' };
        u.email = email; return { ok: true };
      }, 'users: email');
      res.status(r.error ? 400 : 200).json(r); return;
    }

    if (b.a === 'setowner') {   // личный пароль владельца (только по ключу из адреса или своей сессии)
      if (!w.owner) { res.status(403).json({ error: 'только владелец' }); return; }
      if (!pwOk(b.pass)) { res.status(400).json({ error: 'пароль: минимум 8 символов' }); return; }
      let tok = null;
      const r = await mutate((d) => {
        const ex = d.users.owner;
        if (ex && !checkPw(String(b.old || ''), ex.pw)) return { error: 'текущий пароль неверный' };
        const em = String(b.email || (ex && ex.email) || '').trim().toLowerCase();
        if (!emailOk(em)) return { error: 'укажи email для восстановления пароля' };
        if (Object.entries(d.users).some(([k, u]) => k !== 'owner' && u.email === em)) return { error: 'этот email уже используется' };
        const l = login || (ex && ex.login);
        if (!loginOk(l)) return { error: 'логин: 3-32 символа, латиница, цифры, . _ -' };
        if (Object.entries(d.users).some(([k, u]) => k !== 'owner' && u.login === l)) return { error: 'такой логин занят' };
        d.users.owner = { login: l, email: em, name: (ex && ex.name) || 'Владелец', pw: hashPw(b.pass), pv: ex ? (ex.pv || 1) + 1 : 1, created: ex ? ex.created : Date.now(), lg: {} };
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
      const r = await mutate((d) => { d.codes[h] = { note: String(b.note || '').slice(0, 60), created: Date.now(), exp: Date.now() + days * DAYS, acc: Math.max(0, Math.min(3650, +b.access || 0)), ...(b.reset ? { reset: String(b.reset) } : {}) }; return { ok: true }; }, 'users: code');
      res.status(r.error ? 400 : 200).json(r.error ? r : { ok: true, code, h }); return;
    }
    if (b.a === 'codeDel') { const r = await mutate((d) => { delete d.codes[String(b.h)]; return { ok: true }; }, 'users: code del'); res.status(200).json(r); return; }
    if (b.a === 'userExtend') {   // days>0: продлить от большей из дат (сейчас / текущий срок); days=0: без срока
      const r = await mutate((d) => { const u = d.users[String(b.uid)]; if (!u || b.uid === 'owner') return { error: 'нет такого' }; const n = Math.max(0, Math.min(3650, +b.days || 0)); u.until = n ? Math.max(Date.now(), u.until || 0) + n * DAYS : 0; if (n) u.blocked = false; return { ok: true, until: u.until }; }, 'users: extend');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    if (b.a === 'userPay') {   // фиксирует оплату: тариф, сумма, дата, продление срока от большей из дат (сейчас / текущий срок)
      const r = await mutate((d) => {
        const u = d.users[String(b.uid)]; if (!u || b.uid === 'owner') return { error: 'нет такого' };
        const n = Math.max(1, Math.min(3650, +b.days || 0)), amt = Math.max(0, Math.min(1e6, +b.amount || 0));
        const from = Math.max(Date.now(), u.until || 0); u.until = from + n * DAYS; u.blocked = false;
        if (b.plan) u.plan = String(b.plan).slice(0, 30);
        (u.pays = u.pays || []).push({ ts: Date.now(), amount: amt, days: n, plan: u.plan || '', note: String(b.note || '').slice(0, 80), from, to: u.until });
        return { ok: true, until: u.until };
      }, 'users: pay');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    if (b.a === 'userTg') {
      const tg = String(b.tg || '').replace(/^@/, '').trim().toLowerCase();
      if (tg && !/^[a-z0-9_]{4,32}$/.test(tg)) { res.status(400).json({ error: 'ник: латиница, цифры, _ (от 4 символов)' }); return; }
      const r = await mutate((d) => { const u = d.users[String(b.uid)]; if (!u) return { error: 'нет такого' }; u.tg = tg; const pk = tg && d.paid && d.paid['u:' + tg]; if (pk) { u.until = Math.max(u.until || 0, pk.until); u.plan = pk.plan; u.pays = [...(u.pays || []), ...(pk.pays || [])]; delete d.paid['u:' + tg]; } return { ok: true }; }, 'users: tg');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    if (b.a === 'certHide') {   // убрать скрин из Админа и результатов; у участника в «Мои скрины» он остаётся. v:false возвращает
      const uid = String(b.uid || ''), cid = String(b.cid || '').slice(0, 40);
      const r = await mutate((d) => {
        if (!cid || !d.users[uid]) return { error: 'нет такого' };
        const h = d.certHide = d.certHide || {}, l = (h[uid] || []).filter((x) => x !== cid);
        if (b.v !== false) l.push(cid);
        if (l.length) h[uid] = l.slice(-200); else delete h[uid];
        return { ok: true };
      }, 'users: certHide');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    if (b.a === 'userBlock') { const r = await mutate((d) => { const u = d.users[String(b.uid)]; if (!u || b.uid === 'owner') return { error: 'нет такого' }; u.blocked = !!b.v; return { ok: true }; }, 'users: block'); res.status(r.error ? 400 : 200).json(r); return; }
    if (b.a === 'userDel') {   // не стирает: переносит в d.trash, вернуть можно действием userRestore
      const r = await mutate((d) => {
        const id = String(b.uid); if (id === 'owner' || !d.users[id]) return { error: 'нет такого' };
        const lg = Object.keys(d.logins).filter((k) => d.logins[k] === id);
        (d.trash = d.trash || {})[id] = { u: d.users[id], logins: lg, ts: Date.now() };
        delete d.users[id]; for (const k of lg) delete d.logins[k]; return { ok: true };
      }, 'users: del');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    if (b.a === 'userRestore') {
      const r = await mutate((d) => {
        const id = String(b.uid), t = d.trash && d.trash[id]; if (!t) return { error: 'нет в удалённых' };
        if (d.users[id]) return { error: 'участник уже в списке' };
        const em = t.u.email;
        if (t.logins.some((k) => d.logins[k]) || (em && Object.values(d.users).some((x) => x.email === em))) return { error: 'логин или почта уже заняты новым кабинетом этого участника' };
        d.users[id] = t.u; for (const k of t.logins) d.logins[k] = id; delete d.trash[id]; return { ok: true };
      }, 'users: restore');
      res.status(r.error ? 400 : 200).json(r); return;
    }
    res.status(400).json({ error: 'неизвестное действие' });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e) }); }
}
