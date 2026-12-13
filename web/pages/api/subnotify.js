// Ежедневные напоминания о конце подписки: за 7 и за 1 день письмом на email участника. Запуск: Vercel Cron или ?k=<ключ>.
// Каждое напоминание уходит один раз на срок (после продления отсчёт начинается заново). Без RESEND_API_KEY письма не отправляются, в кабинете остаётся баннер.
import { keyOk } from '../../lib/auth';
import { loadUsers, mutate, mail, siteUrl, DAYS } from '../../lib/users';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const cron = String(req.headers['user-agent'] || '').startsWith('vercel-cron');
  if (!cron && !keyOk(req)) return res.status(403).send('bad key');
  try {
    if (!process.env.RESEND_API_KEY) return res.status(200).json({ ok: true, skipped: 'нет RESEND_API_KEY' });
    const now = Date.now(), todo = [];
    const { d } = await loadUsers(true);
    for (const [id, u] of Object.entries(d.users)) {
      if (id === 'owner' || u.blocked || !u.until || !u.email) continue;
      const left = Math.ceil((u.until - now) / DAYS);
      const stage = u.until < now ? 0 : left <= 1 ? 1 : left <= 7 ? 7 : 99;
      if (stage === 99) continue;
      const sent = u.nt && u.nt.until === u.until ? u.nt.sent || [] : [];
      if (sent.includes(stage)) continue;
      todo.push({ id, stage, email: u.email, until: u.until, login: u.login, plan: u.plan || '' });
    }
    const done = [];
    for (const t of todo) {
      const when = new Date(t.until).toLocaleDateString('ru-RU', { timeZone: 'Europe/Riga' });
      const subj = t.stage === 0 ? 'Trading Pride: доступ закончился' : 'Trading Pride: подписка заканчивается ' + when;
      const body = (t.stage === 0
        ? `Срок подписки закончился ${when}, доступ к кабинету отключён.`
        : `Подписка${t.plan ? ' «' + t.plan + '»' : ''} заканчивается ${when} (осталось дней: ${Math.max(0, Math.ceil((t.until - now) / DAYS))}). После этой даты доступ к кабинету будет отключён.`)
        + `\n\nЧтобы продлить, напиши менеджеру в Telegram. Вход: ${siteUrl()}/cabinet (логин: ${t.login}).`;
      if (await mail(t.email, subj, body)) done.push(t);
    }
    if (done.length) await mutate((x) => { for (const t of done) { const u = x.users[t.id]; if (!u) continue; const same = u.nt && u.nt.until === t.until; u.nt = { until: t.until, sent: [...(same ? u.nt.sent : []), t.stage] }; } return { ok: true }; }, 'users: notified');
    return res.status(200).json({ ok: true, checked: todo.length, sent: done.length });
  } catch (e) { return res.status(500).send('ERR ' + String(e.message || e)); }
}
