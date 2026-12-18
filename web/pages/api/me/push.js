// Личная копия сообщений Пульта в Telegram владельцу. Вызывает Python (notify.py): POST {text, kind: signal|report, photo?: base64 png}.
// Авторизация: заголовок x-pult-key (ключ Пульта). Если бот не привязан или тип уведомлений выключен — тихо ничего не делает.
import { keyOk } from '../../../lib/auth';
import { fanout } from '../../../lib/pbot';
import { loadCfg, tg, lotsBlock, esc } from '../../../lib/me';
export const config = { maxDuration: 30, api: { bodyParser: { sizeLimit: '4mb' } } };

export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).end();
  if (!keyOk(req)) return res.status(401).json({ ok: false });
  try {
    const b = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : (req.body || {});
    if (b.text) b.text = String(b.text).replace(/(\b\d{2}\.\d{2}(?:\.\d{2,4})?) (\d{1,2}:\d{2})\b/g, '$1 | $2');   // 16.12.2026: дата и время через « | » (только в личных ботах, группа и разбор сигналов не затронуты)
    // 15.12.2026: рассылка участникам идёт параллельно и не задерживает личное сообщение владельцу (раньше владелец ждал её и мог не успеть за таймаут)
    let fanP = Promise.resolve(0);
    if (!b.photo && !/^🔔 Тест/.test(String(b.text || ''))) { fanP = fanout(b).catch(() => 0); }   // 16.12.2026: участникам уходят ВСЕ сообщения группы «Сделки» (старт сессии, ордера, входы, итоги, отчёты); лоты — только к сигналам (b.sig)
    const { cfg, stale } = await loadCfg();
    if (!cfg.chat) return res.status(200).json({ ok: false, skipped: 'not bound', stale: !!stale, fan: await fanP });   // 16.12.2026: ok:false, чтобы Python повторил и в логе была причина
    // 17.12.2026: результаты сделок (СТОП / ТЕЙК / ИТОГ) в личный бот владельца не копируем: закрытые сделки приходят отдельно по данным счетов (с лотами, счётом, системой и временем)
    if (!b.photo && /^[^\n]*·\s*(СТОП|ТЕЙК|ИТОГ)\s*·/.test(String(b.text || ''))) return res.status(200).json({ ok: true, skipped: 'muted', why: 'result', fan: await fanP });
    const kind = b.kind === 'report' ? 'reports' : 'signals';
    if (!cfg[kind]) return res.status(200).json({ ok: true, skipped: 'muted', fan: await fanP });
    let text = String(b.text || '').slice(0, 3500); let mode = {};
    if (b.sig && !b.photo && cfg.lots !== false) {
      try { const lb = await Promise.race([lotsBlock(b.sig, cfg), new Promise((r) => setTimeout(() => r(''), 7000))]); if (lb) { text = esc(text.replace(/^[^\n]{0,4}Риск:\s*Челлендж[^\n]*\n?/m, '').replace(/^([^\n]{0,4})Риск:\s*[\d.,]+%\s*депозита\.\s*/m, '$1').replace(/^[^\n]{0,4}Лот по размеру счёта:[^\n]*\n(?:[ \t]+\d+k\s*→[^\n]*\n?)+\n?/m, '').trimEnd()) + lb; mode = { parse_mode: 'HTML' }; } } catch (e) { /* без лотов */ }   // не ждём расчёт дольше 7 с, чтобы вход не потерялся
    }
    if (b.photo) {
      const fd = new FormData();
      fd.append('chat_id', String(cfg.chat)); fd.append('caption', text.slice(0, 1024));
      fd.append('photo', new Blob([Buffer.from(b.photo, 'base64')], { type: 'image/png' }), 'report.png');
      const tok = process.env.ME_BOT_TOKEN || process.env.CLUB_BOT_TOKEN;
      const r = await fetch(`https://api.telegram.org/bot${tok}/sendPhoto`, { method: 'POST', body: fd }).then((x) => x.json());
      return res.status(200).json({ ok: !!r.ok });
    }
    let r = await tg('sendMessage', Object.assign({ chat_id: cfg.chat, text, disable_web_page_preview: true }, mode));
    // если Telegram не принял HTML-разметку, отправляем обычным текстом без лотов-форматирования, чтобы вход не пропал
    if (!r.ok && mode.parse_mode) r = await tg('sendMessage', { chat_id: cfg.chat, text: String(b.text || '').slice(0, 3500), disable_web_page_preview: true });
    const fan = await fanP;
    return res.status(200).json({ ok: !!r.ok, fan, err: r.ok ? undefined : String(r.description || '').slice(0, 100) });
  } catch (e) { return res.status(200).json({ ok: false, error: String(e.message || e).slice(0, 120) }); }
}
