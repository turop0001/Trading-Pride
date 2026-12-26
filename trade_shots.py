"""Скрины M5/H1 для КАЖДОЙ закрытой сделки из советника CabinetSync (13.12.2026).

Берёт закрытые сделки из feed/cabinet_ea.json (ветка feed), для тех, у кого ещё нет скрина, рисует M5 и H1
по свечам брокера из моста PultBridge (feed/hist.json) в стиле скринов Пульта: сессии, зоны SL/TP, вход, выход,
непробитые H1 FVG и ликвидность. Картинки и index.json кладёт в отдельную ветку `trade-shots`
(не трогает ветку state, которую пересоздаёт минутный цикл). Кабинет подхватывает index.json сам.
Запуск: python trade_shots.py  (в GitHub Actions раз в час, пн-сб; нужен GITHUB_TOKEN для чтения фида).
"""
import os, sys, io, json, shutil, subprocess, time, datetime as dt
from zoneinfo import ZoneInfo
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import shots as S          # готовые рисовалки Пульта (свечи, сессии, зоны, FVG)
import live_check as lc    # свечи брокера из фида MT5
import pult_orb as ORBM    # правила ORB (диапазон открытия)

WT = os.path.join(ROOT, '_ts')
BR = 'trade-shots'
OUT = 'trade_shots'
DAYS = 10            # M5 в фиде хранится ~12 суток
RIGA = ZoneInfo('Europe/Riga')
CANON = {'US100': 'NAS100', 'USTEC': 'NAS100', 'NAS100': 'NAS100', 'DE40': 'GER40', 'DAX40': 'GER40', 'GER40': 'GER40', 'GER30': 'GER40', 'DAX': 'GER40',
         'NDX100': 'NAS100', 'SP500': 'US500', 'SPX500': 'US500', 'DJ30': 'US30', 'DJI30': 'US30', 'WS30': 'US30', 'FTSE100': 'UK100',
         'UK100': 'UK100', 'US30': 'US30', 'US500': 'US500', 'XAUUSD': 'XAUUSD', 'GOLD': 'XAUUSD'}
LABEL = {'NAS100': 'US100'}


def canon_of(sym):
    s = str(sym).upper()
    for ch in '.#_-': s = s.split(ch)[0]   # 23.12.2026: суффиксы брокеров
    return CANON.get(s, s)


def sh(*a, cwd=ROOT):
    return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True)


def system_of(mg, cm):
    """Та же логика, что sysFromMagic в кабинете."""
    mg = int(mg or 0); cm = str(cm or '')
    if mg == 770083: return 'C' if 'PTC' in cm else 'A'
    if mg in (770082, 770077): return 'C'
    if mg == 771001: return 'RNG'
    if 26120931 <= mg <= 26120935: return 'GOLD5 M%d' % (mg - 26120930)
    if mg == 26112602: return 'GOLD'
    if mg == 26120501: return 'ORB'
    if mg == 26122330: return 'SMT'
    if mg == 26122320: return 'WAVE'
    if mg == 26122501: return 'JPY'
    if mg == 26122311: return 'NOISE'
    if 880700 <= mg <= 880799: return 'Другое'
    u = cm.upper()
    if u.startswith('PTC'): return 'C'
    if u.startswith('PTA'): return 'A'
    if u.startswith('ORB'): return 'ORB'
    if u.startswith('NQ-SMT'): return 'SMT'
    if u.startswith('GOLD-WAVE'): return 'WAVE'
    if u.startswith('JPY-DAY'): return 'JPY'
    if u.startswith('NQ-NOISE'): return 'NOISE'
    if u.startswith('GFVG') and len(u) > 4 and u[4] in '12345': return 'GOLD5 M' + u[4]
    if 'GOLD' in u or 'XAU' in u: return 'GOLD'
    return ''


def load_ea():
    # 23.12.2026: сначала по HTTP (запуск из цикла pult_rg_tick не должен трогать git основной папки), git остаётся запасным путём
    try:
        import pult_real as PR
        PR._CACHE.pop('d', None); d = PR._feed()
        if d and d.get('byLogin'): return d
    except Exception as e:
        print('feed по HTTP не прочитан:', str(e)[:100])
    r = sh('git', 'fetch', '-q', '--depth=1', 'origin', 'feed')
    if r.returncode: print('feed: fetch failed', (r.stderr or '')[-200:]); return None
    p = sh('git', 'show', 'FETCH_HEAD:feed/cabinet_ea.json')
    if p.returncode or not p.stdout: print('feed: нет cabinet_ea.json'); return None
    return json.loads(p.stdout)


def wt_init():
    if not os.path.isdir(os.path.join(WT, '.git')):
        os.makedirs(WT, exist_ok=True)
        sh('git', 'init', '-q', cwd=WT)
        url = sh('git', 'remote', 'get-url', 'origin').stdout.strip()
        sh('git', 'remote', 'add', 'origin', url, cwd=WT)
        hdr = sh('git', 'config', '--get-all', 'http.https://github.com/.extraheader').stdout.split('\n')
        for h in [x for x in hdr if x.strip()]:
            sh('git', 'config', '--add', 'http.https://github.com/.extraheader', h, cwd=WT)
        sh('git', 'config', 'user.name', 'pult-bot', cwd=WT)
        sh('git', 'config', 'user.email', 'pult-bot@users.noreply.github.com', cwd=WT)
    r = sh('git', 'fetch', '-q', '--depth=1', 'origin', BR, cwd=WT)
    if r.returncode == 0:
        sh('git', 'checkout', '-q', '-f', '-B', 'ts', 'FETCH_HEAD', cwd=WT)
    else:
        sh('git', 'checkout', '-q', '-B', 'ts', cwd=WT)


def frames(canon):
    t = lc.TICKERS.get(canon)
    if not t: return None, None
    m5 = lc.mt5_frame(t, 'M5', max_age_h=24 * DAYS)
    h1 = lc.mt5_frame(t, 'H1', max_age_h=24 * DAYS)
    return m5, h1


CH = {}


def draw(kind, d, tr, canon, sysname, base):
    from matplotlib.patches import Rectangle
    t_in = pd.Timestamp(tr['to'], unit='s', tz='UTC'); t_out = pd.Timestamp(tr['tc'], unit='s', tz='UTC')
    off = t_in.tz_convert(RIGA).utcoffset().total_seconds() / 3600
    tz = 'UTC+%d' % off
    long_ = tr['side'] == 'buy'
    op, cl = tr['open'], tr['close']
    stp = tr['sl'] or op; tp = tr['tp'] or cl
    rr = abs(tp - op) / abs(op - stp) if stp != op else 0
    dec = 2 if canon == 'XAUUSD' else (1 if canon in ('US500', 'NAS100', 'US30', 'GER40', 'UK100') else 5)
    sig = {'entry': op, 'stop': stp, 'tp': tp, 'rr': round(rr, 2) if rr else 0,
           'time': t_in.tz_convert(RIGA).strftime('%H:%M')}
    if kind == 'm5':
        w = d[(d.index >= t_in - pd.Timedelta(hours=6)) & (d.index <= t_out + pd.Timedelta(hours=1))]
    else:
        w = d[(d.index >= t_in - pd.Timedelta(days=5)) & (d.index <= t_out + pd.Timedelta(hours=3))]
    w = w[['Open', 'High', 'Low', 'Close']].dropna()
    if len(w) < 20: return None
    CH[kind] = [[int(t.timestamp()), round(float(r.Open), 6), round(float(r.High), 6), round(float(r.Low), 6), round(float(r.Close), 6)]
                for t, r in zip(w.index, w.itertuples())]
    CH['off'] = off; CH['dec'] = dec
    fig, ax = plt.subplots(figsize=(13, 6.2), dpi=110)
    S._candles(ax, w, 0.6 if kind == 'm5' else 0.62)
    S._sessions(ax, w, off, 0.6 if kind == 'm5' else 0.45, kind == 'm5')
    if kind == 'h1': S._fvg_liq(ax, w, t_in)
    ie = max(int((w.index <= t_in).sum()) - 1, 0)
    ix = max(int((w.index <= t_out).sum()) - 1, ie)
    ax.scatter([ie], [op], marker='^' if long_ else 'v', s=140, color=S.C_ENTRY, zorder=6, edgecolor='white')
    S._levels(ax, len(w), sig, dec, ie, w)
    ax.scatter([ix], [cl], marker='X', s=150, color='#111', zorder=8, edgecolor='white')
    net = tr['profit'] + tr['comm'] + tr['swap']
    ax.annotate(f"ВЫХОД {cl:.{dec}f}  {net:+.2f}$", (ix, cl), xytext=(0, 16), textcoords='offset points', ha='center',
                fontsize=9, fontweight='bold', color='white', zorder=9,
                bbox=dict(boxstyle='round,pad=0.25', fc='#111', ec='#111', alpha=0.9))
    S._xticks(ax, w, off, '%H:%M' if kind == 'm5' else '%d.%m %H:%M', n=8 if kind == 'm5' else 10)
    res = 'профит' if net > 0 else ('убыток' if net < 0 else 'ноль')
    ttl = f"{LABEL.get(canon, canon)} · {sysname or 'сделка'} · {'LONG' if long_ else 'SHORT'} · {res}"
    per = 'M5' if kind == 'm5' else 'H1 · 5 дней до входа'
    S._style(fig, ax, ttl, f"{per} · {t_in.tz_convert(RIGA).strftime('%d.%m.%Y')} · Азия жёлтая, Лондон синий, Нью-Йорк фиолетовый · время {tz}")
    fig.text(0.01, 0.005, f"{sysname or 'без системы'} · лот {tr['lot']:g} · вход {op:.{dec}f} ({t_in.tz_convert(RIGA).strftime('%d.%m %H:%M')}) → "
             f"выход {cl:.{dec}f} ({t_out.tz_convert(RIGA).strftime('%d.%m %H:%M')}) · {net:+.2f}$", fontsize=8.5, color='#444', va='bottom')
    p = os.path.join(WT, OUT, base + f'_{kind}.png')
    fig.savefig(p); plt.close(fig)
    return f'{OUT}/{base}_{kind}.png'


def main():
    ea = load_ea()
    if not ea: return 1
    wt_init()
    os.makedirs(os.path.join(WT, OUT), exist_ok=True)
    ip = os.path.join(WT, OUT, 'index.json')
    idx = json.load(open(ip, encoding='utf-8')) if os.path.exists(ip) else {}
    now = time.time(); new = 0
    for login, rec in (ea.get('byLogin') or {}).items():
        todo = [t for t in (rec.get('trades') or []) if t.get('tc') and t['tc'] >= now - DAYS * 86400 and t.get('to')
                and (f"{login}_{t['pos']}" not in idx or (idx[f"{login}_{t['pos']}"].get('v') != 2 and ('skip' not in idx[f"{login}_{t['pos']}"] or canon_of(t['sym']) in lc.TICKERS)))]   # раньше пропущенные (GER30, SP500) дорисовываются
        for tr in todo:
            key = f"{login}_{tr['pos']}"
            canon = canon_of(tr['sym'])
            m5, h1 = frames(canon)
            if m5 is None and h1 is None:
                if canon not in lc.TICKERS: idx[key] = {'skip': 'нет свечей брокера для ' + canon, 'sym': canon}
                continue
            sysname = system_of(tr.get('magic'), tr.get('comment'))
            e = {'sym': canon, 'sys': sysname, 'tc': tr['tc'], 'v': 2}
            CH.clear()
            try:
                if m5 is not None:
                    p = draw('m5', m5, tr, canon, sysname, key)
                    if p: e['m5'] = p
                if h1 is not None:
                    p = draw('h1', h1, tr, canon, sysname, key)
                    if p: e['h1'] = p
            except Exception as ex:
                print('draw failed', key, repr(ex)[:200]); continue
            if e.get('m5') or e.get('h1'):
                net = tr['profit'] + tr['comm'] + tr['swap']
                J = {'sym': canon, 'sys': sysname, 'side': tr['side'], 'open': tr['open'], 'close': tr['close'],
                     'sl': tr.get('sl') or 0, 'tp': tr.get('tp') or 0, 'to': tr['to'], 'tc': tr['tc'], 'net': round(net, 2),
                     'lot': tr.get('lot'), 'off': CH.get('off', 2), 'dec': CH.get('dec', 2),
                     'title': f"{LABEL.get(canon, canon)} · {sysname or 'сделка'} · {'LONG' if tr['side'] == 'buy' else 'SHORT'}",
                     'm5': CH.get('m5', []), 'h1': CH.get('h1', [])}
                try:
                    if sysname == 'ORB' and canon in ORBM.SYMS and m5 is not None:
                        cfg = ORBM.SYMS[canon]
                        day = pd.Timestamp(tr['to'], unit='s', tz='UTC').tz_convert(cfg['tz']).date()
                        o0, o1, oc = ORBM._day_bounds(day, cfg)
                        rg = m5[(m5.index >= pd.Timestamp(o0, unit='s', tz='UTC')) & (m5.index < pd.Timestamp(o1, unit='s', tz='UTC'))]
                        if len(rg):
                            J['orb'] = {'t0': o0, 't1': o1, 'end': oc, 'k': cfg['K'], 'hi': round(float(rg.High.max()), 6), 'lo': round(float(rg.Low.min()), 6)}
                except Exception as ex:
                    print('orb range failed', key, repr(ex)[:120])
                jp = os.path.join(WT, OUT, key + '.json')
                json.dump(J, open(jp, 'w', encoding='utf-8'), separators=(',', ':'))
                e['json'] = f'{OUT}/{key}.json'
                idx[key] = e; new += 1
    print('новых сделок со скринами:', new)
    if not new and not any('skip' in v for v in idx.values()):
        return 0
    json.dump(idx, open(ip, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    v = os.path.join(ROOT, 'web', 'vercel.json')
    if os.path.exists(v):
        os.makedirs(os.path.join(WT, 'web'), exist_ok=True); shutil.copy2(v, os.path.join(WT, 'web', 'vercel.json'))
    sh('git', 'add', '-A', cwd=WT)
    if sh('git', 'diff', '--cached', '--quiet', cwd=WT).returncode == 0:
        return 0
    sh('git', 'commit', '-q', '-m', 'trade shots ' + dt.datetime.utcnow().strftime('%d.%m %H:%M UTC'), cwd=WT)
    for _ in range(3):
        r = sh('git', 'push', '-q', 'origin', f'ts:refs/heads/{BR}', cwd=WT)
        if r.returncode == 0: return 0
        print('push failed', (r.stderr or '')[-200:]); time.sleep(3)
    return 1


if __name__ == '__main__':
    sys.exit(main())
