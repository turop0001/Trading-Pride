// Красные новости на сегодня для кабинета: из state/pult_state.json отдаётся только поле _news
// (время по Риге, валюта, название). Остальное состояние Пульта наружу не уходит.
export default async function handler(req, res) {
  const token = process.env.GH_TOKEN, repo = process.env.GH_REPO || 'turop0001/Trading-Pride';
  res.setHeader('Cache-Control', 's-maxage=600, stale-while-revalidate=1800');
  if (!token) { res.status(200).json({ items: [], err: true }); return; }
  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/contents/state/pult_state.json?ref=state`, {
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github.raw', 'X-GitHub-Api-Version': '2022-11-28' }, cache: 'no-store' });
    if (!r.ok) { res.status(200).json({ items: [], err: true }); return; }
    const n = (JSON.parse(await r.text()) || {})._news || {};
    const items = (n.items || []).map((x) => ({ t: String(x.t || ''), cur: String(x.cur || ''), title: String(x.title || '').slice(0, 120) }));
    res.status(200).json({ date: n.date || null, items, err: !!n.err });
  } catch (e) { res.status(200).json({ items: [], err: true }); }
}
