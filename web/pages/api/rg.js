// Серверный роут: читает state/rg_state.json (золото GD и RNG) из ветки rg приватного репозитория через
// Contents API. Ветку пишет pult_rg_tick.py (отдельный от pult_state.json запуск), сборка Vercel для неё отключена.
// Те же права и тот же GH_TOKEN, что у /api/state; кэш на уровне CDN — несколько секунд.
export default async function handler(req, res) {
  const token = process.env.GH_TOKEN;
  const repo = process.env.GH_REPO || 'turop0001/Trading-Pride';

  if (!token) {
    res.status(500).json({ error: 'GH_TOKEN не задан в переменных окружения Vercel' });
    return;
  }

  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/contents/state/rg_state.json?ref=rg`, {
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      cache: 'no-store',
    });

    if (r.status === 404) {
      res.setHeader('Cache-Control', 's-maxage=10');
      res.status(200).json({ empty: true });
      return;
    }
    if (!r.ok) {
      const body = await r.text();
      res.status(r.status).json({ error: `GitHub API ${r.status}`, body: body.slice(0, 200) });
      return;
    }

    const data = await r.json();
    const text = Buffer.from(data.content, data.encoding || 'base64').toString('utf-8');
    const st = JSON.parse(text);
    // наружу уходит только то, что рисует сайт (без служебного списка отправленных событий)
    const { seen, ...pub } = st;
    res.setHeader('Cache-Control', 's-maxage=8, stale-while-revalidate=20');
    res.status(200).json(pub);
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
}
