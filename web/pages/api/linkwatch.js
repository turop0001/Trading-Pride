// Связь с MT5: GET владельцем → список молчащих счетов для админки; Vercel Cron (раз в 10 минут) → проверка и сообщения в рабочую группу.
import { who } from '../../lib/users';
import { links, checkLinks, SILENT_S } from '../../lib/link';
export const config = { maxDuration: 30 };
export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  try {
    if (String(req.headers['user-agent'] || '').startsWith('vercel-cron')) { res.status(200).json(await checkLinks()); return; }
    const w = await who(req); if (!w || !w.owner) { res.status(401).json({ error: 'нет доступа' }); return; }
    const { list } = await links(), now = Date.now() / 1000;
    res.status(200).json({ ok: true, list: list.filter((x) => now - x.ts > SILENT_S).sort((a, b) => a.ts - b.ts) });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
