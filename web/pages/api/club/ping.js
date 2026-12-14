// Раз в сутки обращается к Supabase, чтобы бесплатный проект не уходил на паузу после 7 дней без активности (запуск: Vercel Cron).
const db = require('../../../lib/club/db');
const { keyOk } = require('../../../lib/auth');

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const cron = String(req.headers['user-agent'] || '').startsWith('vercel-cron');
  if (!cron && !keyOk(req)) return res.status(403).send('bad key');
  try {
    const r = await db.select('accounts', { select: 'id', limit: 1 });
    return res.status(200).json({ ok: true, rows: Array.isArray(r) ? r.length : 0 });
  } catch (e) { return res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 200) }); }
}
