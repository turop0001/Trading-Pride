"""23.12.2026: дополнения к сигналу для личного бота (лоты по правилам советника PultPortfolio v1.56/v1.61_GOLD5):
  reg      — режим рынка как RegUpdate() советника: 1 высокая волатильность, -1 низкая (A и RNG ×0,4), 0 нет данных (×1);
  news     — красные новости по валютам инструмента: UTC-секунды (фильтр Funded, ±6 минут);
  fu_block — стороны ORB, которые Funded не берёт (встречный незакрытый FVG H1 не дальше 0,6 диапазона).
Любая ошибка даёт пустое поле: сигнал уходит в любом случае."""
import json, os, time, statistics, tempfile, urllib.request, datetime as dt

PAIRS = ('EURUSD=X', 'GBPUSD=X', 'JPY=X', 'AUDUSD=X', 'CAD=X', 'CHF=X', 'NZDUSD=X')
MED = 250
CUR = {'NAS100': ('USD',), 'US500': ('USD',), 'US30': ('USD',), 'XAUUSD': ('USD',), 'GER40': ('EUR',), 'UK100': ('GBP',)}
_C = {}


def _ratios(rows):
    """rows: [(day, h, l, c)] от старых к новым -> {день: ATR14/ATR100} (простое среднее TR, как в советнике)."""
    tr = [max(rows[i][1] - rows[i][2], abs(rows[i][1] - rows[i - 1][3]), abs(rows[i][2] - rows[i - 1][3])) for i in range(1, len(rows))]
    out = {}
    for i in range(99, len(tr)):
        out[rows[i + 1][0]] = (sum(tr[i - 13:i + 1]) / 14) / (sum(tr[i - 99:i + 1]) / 100)
    return out


def regime_from(series, day):
    """series: список словарей день->отношение по парам. Состояние на день day считается по закрытым дням до него."""
    ok = [s for s in series if len([d for d in s if d < day]) >= MED + 1]
    if len(ok) < 4: return 0
    days = sorted(set.intersection(*[set(s) for s in ok]))
    days = [d for d in days if d < day][-(MED + 1):]
    if len(days) < MED + 1: return 0
    mm = [statistics.median(s[d] for s in ok) for d in days]
    return 1 if mm[-1] > statistics.median(mm[:-1]) else -1


def _series():
    import yfinance as yf
    out = []
    for p in PAIRS:
        try:
            d = yf.Ticker(p).history(period='2y', interval='1d', auto_adjust=False)
            out.append(_ratios([(i.strftime('%Y-%m-%d'), float(r.High), float(r.Low), float(r.Close)) for i, r in d.iterrows() if i.weekday() < 5]))
        except Exception as e:
            print('режим:', p, str(e)[:60])
    return out


def regime(now=None):
    day = dt.datetime.utcfromtimestamp((now or time.time()) + 7200).strftime('%Y-%m-%d')
    if _C.get('reg', (None,))[0] == day: return _C['reg'][1]
    fp = os.path.join(tempfile.gettempdir(), 'pult_regime.json')
    try:
        j = json.load(open(fp))
        if j['day'] == day: _C['reg'] = (day, j['v']); return j['v']
    except Exception: pass
    v = regime_from(_series(), day)
    if v:
        _C['reg'] = (day, v)
        try: json.dump({'day': day, 'v': v}, open(fp, 'w'))
        except Exception: pass
    return v


def news_near(sym, now=None, span=900):
    now = now or time.time()
    c = _C.get('news')
    if not c or now - c[0] > 1800:
        import news as N
        req = urllib.request.Request(N.URL, headers={'User-Agent': 'Mozilla/5.0'})
        c = _C['news'] = (now, json.loads(urllib.request.urlopen(req, timeout=10).read().decode('utf-8')))
    cur = CUR.get(sym) or (sym[:3], sym[3:6])
    out = []
    for e in c[1]:
        if e.get('impact') != 'High' or e.get('country') not in cur: continue
        try: t = dt.datetime.fromisoformat(e['date']).timestamp()
        except Exception: continue
        if abs(t - now) <= span: out.append(int(t))
    return sorted(set(out))


def fvg_against(h1, side, E, sd, dist=0.6, days=10):
    """Порт FvgAgainst() советника: h1 = [[t,o,h,l,c],…], последняя свеча формируется; side 1 = BUY, -1 = SELL."""
    r = h1[-(days * 24 + 1):]; last = len(r) - 1
    if last < 4: return False
    for i in range(2, last):
        if r[i][3] > r[i - 2][2]: kind, bot, top = 1, r[i - 2][2], r[i][3]
        elif r[i][2] < r[i - 2][3]: kind, bot, top = -1, r[i][2], r[i - 2][3]
        else: continue
        if kind == side: continue
        if any((x[2] >= top) if kind == -1 else (x[3] <= bot) for x in r[i + 1:]): continue
        if side == 1 and top >= E and bot <= E + dist * sd: return True
        if side == -1 and bot <= E and top >= E - dist * sd: return True
    return False


def orb_blocked(sym, hi, lo, h1=None, now=None):
    """Стороны, которые Funded не ставит. Считаем на момент выставления ордеров (свечи H1 до конца диапазона)."""
    if h1 is None:
        import live_check as lc
        h1 = (((lc._feed() or {}).get('syms') or {}).get(sym) or {}).get('H1') or []
    import pult_orb as O
    now = now or time.time(); cfg = O.SYMS[sym]
    day = dt.datetime.fromtimestamp(now, O.ZoneInfo(cfg['tz'])).date()
    t_end = O._day_bounds(day, cfg)[1]
    bars = [b for b in h1 if b[0] < min(now, t_end)]
    return [n for n, s, E in (('buy', 1, hi), ('sell', -1, lo)) if fvg_against(bars, s, E, hi - lo)]


def enrich(sg):
    for k, f in (('reg', lambda: regime() if sg['sys'] in ('A', 'RNG') else None),
                 ('news', lambda: news_near(sg['sym'])),
                 ('fu_block', lambda: orb_blocked(sg['sym'], max(sg['entry'], sg['sl']), min(sg['entry'], sg['sl'])) if sg['sys'] == 'ORB' else None)):
        try:
            v = f()
            if v not in (None, [], 0): sg[k] = v
        except Exception as e:
            print('сигнал, поле', k, 'не посчитано:', str(e)[:80])
    return sg
