// Связь с MT5: GET владельцем → список молчащих счетов для админки; Vercel Cron (раз в 10 минут) → проверка и сообщения в рабочую группу.
import { who } from '../../lib/users';
import { links, checkLinks, say, SILENT_S } from '../../lib/link';
import { checkErrors } from '../../lib/errwatch';
import { checkHoliday } from '../../lib/holiday';
import { checkMiles } from '../../lib/miles';
let told = 0;   // о сбое самой проверки пишем не чаще раза в 3 часа (на экземпляр)
export const config = { maxDuration: 30 };
export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  try {
    if (String(req.headers['user-agent'] || '').startsWith('vercel-cron')) {
      const out = {}, bad = [];
      for (const [k, f] of [['hol', checkHoliday], ['link', checkLinks], ['errs', checkErrors], ['miles', checkMiles]]) { try { out[k] = await f(); } catch (e) { out[k] = { ok: false, error: String(e.message || e).slice(0, 120) }; bad.push(out[k].error); } }
      if (bad.length && Date.now() - told > 3 * 3600e3) { told = Date.now(); await say('⚠️ Проверка сервера не выполнилась\n\n• ' + bad.join('\n• ') + '\n\nПовторю через 10 минут.').catch(() => {}); }
      res.status(200).json(out); return;
    }
    const w = await who(req); if (!w || !w.owner) { res.status(401).json({ error: 'нет доступа' }); return; }
    const { list } = await links(), now = Date.now() / 1000;
    res.status(200).json({ ok: true, list: list.filter((x) => now - x.ts > SILENT_S).sort((a, b) => a.ts - b.ts) });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
