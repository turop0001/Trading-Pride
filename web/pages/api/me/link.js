// Ссылка привязки Telegram для кабинета: GET ?k=<ключ> -> {url, bound}
import { keyOk } from '../../../lib/auth';
import { bindCode, BOT_USER, loadCfg, patchCfg } from '../../../lib/me';
export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (!keyOk(req)) return res.status(401).json({ error: 'нет доступа' });
  try {
    if (req.method === 'POST') {
      const b = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
      await patchCfg((c) => { for (const k of ['signals', 'reports', 'guard', 'deals']) if (typeof b[k] === 'boolean') c[k] = b[k]; });
      return res.status(200).json({ ok: true });
    }
    const { cfg } = await loadCfg();
    return res.status(200).json({ url: `https://t.me/${BOT_USER()}?start=${bindCode()}`, bot: BOT_USER(), bound: !!cfg.chat, signals: cfg.signals, reports: cfg.reports, guard: cfg.guard, deals: cfg.deals });
  } catch (e) { return res.status(200).json({ error: String(e.message || e) }); }
}
