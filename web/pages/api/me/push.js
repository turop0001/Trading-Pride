// Личная копия сообщений Пульта в Telegram владельцу. Вызывает Python (notify.py): POST {text, kind: signal|report, photo?: base64 png}.
// Авторизация: заголовок x-pult-key (ключ Пульта). Если бот не привязан или тип уведомлений выключен — тихо ничего не делает.
import { keyOk } from '../../../lib/auth';
import { fanout } from '../../../lib/pbot';
import { loadCfg, tg, lotsBlock, esc } from '../../../lib/me';
export const config = { api: { bodyParser: { sizeLimit: '4mb' } } };

export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).end();
  if (!keyOk(req)) return res.status(401).json({ ok: false });
  try {
    const b = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    let fan = 0;
    if (b.sig && !b.photo && b.kind !== 'report') { try { fan = await fanout(b); } catch (e) { /* участникам не ушло */ } }
    const { cfg } = await loadCfg();
    if (!cfg.chat) return res.status(200).json({ ok: true, skipped: 'not bound', fan });
    const kind = b.kind === 'report' ? 'reports' : 'signals';
    if (!cfg[kind]) return res.status(200).json({ ok: true, skipped: 'muted', fan });
    let text = String(b.text || '').slice(0, 3500); let mode = {};
    if (b.sig && !b.photo && cfg.lots !== false) {
      try { const lb = await lotsBlock(b.sig, cfg); if (lb) { text = esc(text) + lb; mode = { parse_mode: 'HTML' }; } } catch (e) { /* без лотов */ }
    }
    if (b.photo) {
      const fd = new FormData();
      fd.append('chat_id', String(cfg.chat)); fd.append('caption', text.slice(0, 1024));
      fd.append('photo', new Blob([Buffer.from(b.photo, 'base64')], { type: 'image/png' }), 'report.png');
      const tok = process.env.ME_BOT_TOKEN || process.env.CLUB_BOT_TOKEN;
      const r = await fetch(`https://api.telegram.org/bot${tok}/sendPhoto`, { method: 'POST', body: fd }).then((x) => x.json());
      return res.status(200).json({ ok: !!r.ok });
    }
    const r = await tg('sendMessage', Object.assign({ chat_id: cfg.chat, text, disable_web_page_preview: true }, mode));
    return res.status(200).json({ ok: !!r.ok });
  } catch (e) { return res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
