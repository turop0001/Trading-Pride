// Отправка картинки одному участнику в его личный бот (20.12.2026). POST {uid, photo: base64 png, caption} + x-pult-key.
// Владелец (uid='owner') — чат из me/bot.json; участник — u.tgchat через «TP | Кабинет», запасной «TP | Менеджер».
import { keyOk } from '../../../lib/auth';
import { loadUsers } from '../../../lib/users';
import { kbTok } from '../../../lib/mgr';
import { mgrTok } from '../../../lib/mgr';
import { loadCfg } from '../../../lib/me';
export const config = { maxDuration: 30, api: { bodyParser: { sizeLimit: '4mb' } } };

const sendPhoto = async (tok, chat, photo, caption) => {
  if (!tok) return false;
  const fd = new FormData(); fd.append('chat_id', String(chat)); fd.append('caption', String(caption || '').slice(0, 1024));
  fd.append('photo', new Blob([Buffer.from(photo, 'base64')], { type: 'image/png' }), 'report.png');
  const r = await fetch(`https://api.telegram.org/bot${tok}/sendPhoto`, { method: 'POST', body: fd }).then((x) => x.json()).catch(() => ({}));
  return !!r.ok;
};

export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).end();
  if (!keyOk(req)) return res.status(401).json({ ok: false });
  try {
    const b = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    if (!b.uid || !b.photo) return res.status(400).json({ ok: false });
    let chat, toks;
    if (b.uid === 'owner') { const { cfg } = await loadCfg(); chat = cfg.chat; toks = [kbTok()]; }
    else { const { d } = await loadUsers(true); const u = (d.users || {})[b.uid]; chat = u && u.tgchat; toks = u && u.kbot ? [kbTok(), mgrTok()] : [mgrTok()]; }
    if (!chat) return res.status(200).json({ ok: false, skipped: 'not bound' });
    for (const t of toks) if (await sendPhoto(t, chat, b.photo, b.caption)) return res.status(200).json({ ok: true });
    res.status(200).json({ ok: false });
  } catch (e) { res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
