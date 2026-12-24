// Праздничные сообщения для групп («Private Club» и «Сигналы»): что нужно отправить сейчас. Опрашивает pult_rg_tick.py раз в минуту; здесь только расписание рынка, без счетов.
import { groupItems } from '../../lib/holiday';
export default function handler(req, res) {
  res.setHeader('Cache-Control', 's-maxage=30');
  try { res.status(200).json({ ok: true, items: groupItems(Date.now()) }); } catch (e) { res.status(200).json({ ok: false, items: [], error: String(e.message || e).slice(0, 120) }); }
}
