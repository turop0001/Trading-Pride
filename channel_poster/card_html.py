#!/usr/bin/env python3
"""Карточки канала в стиле недельных/месячных отчётов: HTML (Carlito, стеклянные карточки, градиенты) -> PNG 1080x1350
через headless Chrome (тот же способ, что report_image.py). Три схемы: тёмно-синяя, светлая, чёрная с золотом.
Свечной график рисуется в SVG: для дневника это реальные дневные свечи эквити из кабинета, для остальных рубрик декоративные.
Возвращает False, если браузера нет или рендер не вышел: тогда run.py рисует запасную карточку через PIL."""
import os, re, glob, json, html, shutil, random, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.abspath(os.path.join(HERE, '..', 'report_assets'))
LOGOS = os.path.abspath(os.path.join(HERE, '..', 'web', 'public', 'logos'))
GOLD = '#d4af5a'
THEMES = [
    {'n': 'navy', 'bg': '#060b18', 'bg2': '#10285a', 'glow': 'rgba(70,120,235,.38)', 'glow2': 'rgba(212,175,90,.10)', 'ink': '#ffffff', 'mut': '#9fb2d4',
     'card': 'rgba(255,255,255,.055)', 'line': 'rgba(255,255,255,.13)', 'acc': '#d9b865', 'pos': '#19d6a1', 'neg': '#ff4d6e', 'logo': ''},
    {'n': 'light', 'bg': '#f7f2e7', 'bg2': '#e8dcc0', 'glow': 'rgba(222,178,84,.38)', 'glow2': 'rgba(255,255,255,.7)', 'ink': '#1b1812', 'mut': '#6f6550',
     'card': 'rgba(255,255,255,.62)', 'line': 'rgba(60,45,10,.13)', 'acc': '#9c7424', 'pos': '#0c9a6f', 'neg': '#d1305a', 'logo': 'brightness(.32)'},
]
CAT_THEME = {'diary': 0, 'review': 1, 'trade': 0, 'poll': 0, 'story': 0, 'club': 0, 'clubq': 1, 'stats': 0, 'thought': 1, 'motiv': 0, 'smart': 1, 'news': 1, 'humor': 1}
TAGS = {'stats': 'ЦИФРЫ КЛУБА', 'club': 'ЗАКРЫТЫЙ КЛУБ', 'clubq': 'TRADING PRIDE CLUB', 'trade': 'РАЗБОР СДЕЛКИ', 'poll': 'ОПРОС', 'news': 'НОВОСТИ РЫНКА', 'smart': 'ТРЕЙДЕРУ НА ЗАМЕТКУ',
        'humor': 'ТРЕЙДЕРСКИЙ ЮМОР', 'diary': 'ДНЕВНИК ЧЕЛЛЕНДЖА', 'review': 'ИТОГ НЕДЕЛИ', 'thought': 'МЫСЛЬ ДНЯ', 'story': 'ИСТОРИЯ', 'motiv': 'РОСТ И ДИСЦИПЛИНА'}


def logo_for(*names):
    """Файл логотипа проп-компании по id или названию (ftmo, The 5%ers, Funding Pips ...)."""
    files = {os.path.splitext(f)[0]: f for f in os.listdir(LOGOS)} if os.path.isdir(LOGOS) else {}
    for n in names:
        k = re.sub(r'[^a-z0-9]', '', str(n or '').lower().replace('%', ''))
        if not k: continue
        for key, f in files.items():
            if key == k or key in k or k in key: return os.path.join(LOGOS, f)
    return ''


def browser():
    for c in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome'):
        p = shutil.which(c)
        if p: return p
    for g in ('/opt/pw-browsers/chromium-*/chrome-linux*/chrome', os.path.expanduser('~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome')):
        r = sorted(glob.glob(g))
        if r: return r[-1]
    return ''


def _candles_svg(cs, w, h, T, deco):
    """cs: [(o,h,l,c)]. Хрупкие данные: нормализуем в рамку, свечи со скруглением, сетка, линия последней цены."""
    n = len(cs); pad = 14; lo = min(c[2] for c in cs); hi = max(c[1] for c in cs); span = (hi - lo) or 1.0
    Y = lambda v: pad + (1 - (v - lo) / span) * (h - 2 * pad)
    step = w / n; bw = min(26, step * 0.56)
    out = ['<svg viewBox="0 0 %d %d" width="%d" height="%d" xmlns="http://www.w3.org/2000/svg">' % (w, h, w, h)]
    out.append('<defs><linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%s" stop-opacity=".30"/><stop offset="1" stop-color="%s" stop-opacity="0"/></linearGradient>'
               '<filter id="gl" x="-20%%" y="-20%%" width="140%%" height="140%%"><feGaussianBlur stdDeviation="3"/></filter></defs>' % (T['pos'], T['pos']))
    for g in range(5):
        y = pad + g * (h - 2 * pad) / 4; out.append('<line x1="0" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="1" stroke-dasharray="2 8"/>' % (w, y, y, T['line']))
    pts = ['%.1f,%.1f' % (i * step + step / 2, Y(c[3])) for i, c in enumerate(cs)]
    if n > 1:
        out.append('<polygon points="%s %.1f,%d %.1f,%d" fill="url(#ar)"/>' % (' '.join(pts), (n - 1) * step + step / 2, h, step / 2, h))
    for i, (o, hh, ll, c) in enumerate(cs):
        cx = i * step + step / 2; up = c >= o; col = T['pos'] if up else T['neg']
        top, bot = Y(max(o, c)), Y(min(o, c)); bh = max(3.0, bot - top)
        out.append('<line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="2.4" stroke-linecap="round"/>' % (cx, cx, Y(hh), Y(ll), col))
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="4" fill="%s"/>' % (cx - bw / 2, top, bw, bh, col))
    if n > 2:
        ma = [sum(c[3] for c in cs[max(0, i - 4):i + 1]) / len(cs[max(0, i - 4):i + 1]) for i in range(n)]
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.5" stroke-opacity=".75" stroke-linejoin="round"/>' % (' '.join('%.1f,%.1f' % (i * step + step / 2, Y(v)) for i, v in enumerate(ma)), T['acc']))
    ly = Y(cs[-1][3]); out.append('<line x1="0" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-opacity=".55" stroke-width="1.5" stroke-dasharray="6 6"/>' % (w, ly, ly, T['acc']))
    out.append('<circle cx="%.1f" cy="%.1f" r="6" fill="%s"/></svg>' % ((n - 1) * step + step / 2, ly, T['acc']))
    return ''.join(out)


def _deco_candles(seed, n=26):
    rnd = random.Random(seed); px = 50.0; cs = []
    for _ in range(n):
        o = px; c = o + rnd.uniform(-4.5, 6.5) + 0.8; cs.append((o, max(o, c) + rnd.uniform(.8, 4), min(o, c) - rnd.uniform(.8, 4), c)); px = c
    return cs


def _photo_file(url):
    """Скачивает стоковое фото (Pexels) для героя карточки; при любой ошибке '' (тогда рисуется инфографика)."""
    try:
        if os.path.isfile(url): return url   # 20.12.2026: фото из своей библиотеки photo_lib
        import urllib.request, hashlib
        from PIL import Image
        path = os.path.join(tempfile.gettempdir(), 'hero_%s.jpg' % hashlib.md5(url.encode()).hexdigest()[:12])
        if not os.path.exists(path):
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; TradingPrideBot/1.0)'})
            with urllib.request.urlopen(req, timeout=30) as r: data = r.read()
            open(path, 'wb').write(data)
        Image.open(path).verify()
        return path
    except Exception as e:
        print('card_html: фото не загрузилось:', str(e)[:100]); return ''


def _photo_panel(card, ch_h, T, E):
    pf = _photo_file(card.get('photo_url') or '') if card.get('photo_url') else ''
    if not pf: return '', ''
    tags = card.get('photo_tags') or []
    top = ''.join('<span class="neg">%s</span>' % E(str(t[0])) for t in tags if len(t) == 2 and t[1] == 'neg')
    bot = ''.join('<span class="%s">%s</span>' % ('pos' if t[1] == 'pos' else 'acc', E(str(t[0]))) for t in tags if len(t) == 2 and t[1] != 'neg')
    wd = card.get('photo_widget') or {}; wh = ''
    if wd.get('type') == 'check':   # стеклянная плашка: растущая линия и три галочки
        sp = ''.join('<polyline points="0,46 22,40 44,42 66,30 88,28 110,18 132,14 156,6" fill="none" stroke="%s" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>' % T['pos'])
        rows = ''.join('<div class="wr"><i><svg width="22" height="22" viewBox="0 0 22 22"><circle cx="11" cy="11" r="10" fill="%s" fill-opacity=".22"/><path d="M6 11.5l3.4 3.4L16 8" fill="none" stroke="%s" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg></i><span>%s</span></div>' % (T['pos'], T['pos'], E(str(x))) for x in (wd.get('items') or [])[:3])
        wh = '<div class="wg r"><div class="wt">%s</div><svg class="sp" viewBox="0 0 160 52" width="160" height="52">%s</svg>%s</div>' % (E(str(wd.get('title', 'СИСТЕМА'))), sp, rows)
    elif wd.get('type') == 'bars':   # стеклянная плашка: растущие столбики недели
        hs = [14, 22, 18, 30, 26, 40, 48]
        bars = ''.join('<rect x="%d" y="%d" width="22" height="%d" rx="6" fill="%s" fill-opacity="%s"/>' % (i * 34, 56 - h, h, T['pos'], '1' if i == len(hs) - 1 else '.55') for i, h in enumerate(hs))
        wh = '<div class="wg r bw"><div class="wt">%s</div><svg viewBox="0 0 238 58" width="100%%">%s</svg><div class="wsub">%s</div></div>' % (E(str(wd.get('title', 'НЕДЕЛЯ'))), bars, E(str(wd.get('sub', ''))))
    elif wd.get('type') == 'ring':   # стеклянная плашка: кольцо с галочкой и подписью
        ring = '<svg width="120" height="120" viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" fill="none" stroke="rgba(255,255,255,.18)" stroke-width="10"/><circle cx="60" cy="60" r="50" fill="none" stroke="%s" stroke-width="10" stroke-linecap="round" stroke-dasharray="250 314" transform="rotate(-90 60 60)"/><path d="M40 62l15 15 28-32" fill="none" stroke="%s" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/></svg>' % (T['pos'], T['pos'])
        wh = '<div class="wg r rw2">%s<div><div class="wt">%s</div><div class="wbig">%s</div></div></div>' % (ring, E(str(wd.get('title', ''))), E(str(wd.get('text', ''))))
    elif wd.get('type') == 'steps':   # стеклянная цепочка из трёх шагов
        st_ = wd.get('items') or []
        wh = '<div class="wg s st">%s</div>' % '<div class="ar">\u203a</div>'.join('<div class="wk2"><small>%d</small><b>%s</b></div>' % (i + 1, E(str(x))) for i, x in enumerate(st_[:3]))
    elif wd.get('type') == 'stats':   # три стеклянные плитки с цифрами
        wh = '<div class="wg s">%s</div>' % ''.join('<div class="wk2"><small>%s</small><b>%s</b></div>' % (E(str(a_)), E(str(b_))) for a_, b_ in (wd.get('items') or [])[:3])
    html_ = ('<div class="gc chart phw" style="height:%dpx"><img class="ph" src="file://%s"><div class="shade"></div>%s%s%s</div>' % (
        ch_h, pf, ('<div class="tg t">%s</div>' % top) if top else '', wh, ('<div class="tg b">%s</div>' % bot) if bot and not wd else ''))
    css = ('.phw{position:relative;padding:0;display:block}.phw img.ph{position:absolute;left:0;top:0;width:100%%;height:100%%;object-fit:cover;object-position:50%% 28%%;filter:brightness(.78) saturate(1.04)}'
           '.phw .shade{position:absolute;left:0;top:0;right:0;bottom:0;background:linear-gradient(180deg,rgba(6,10,20,.38) 0%%,rgba(6,10,20,.16) 38%%,rgba(6,10,20,.86) 100%%)}'
           '.phw .tg{position:absolute;display:flex;gap:12px;flex-wrap:wrap}.phw .tg.t{left:24px;top:24px;right:24px}.phw .tg.b{left:24px;right:24px;bottom:24px}'
           '.phw .tg span{font-size:28px;font-weight:700;letter-spacing:2px;padding:10px 22px;border-radius:40px;color:#fff;border:1.5px solid rgba(255,255,255,.45);background:rgba(10,14,24,.5);backdrop-filter:blur(8px)}'
           '.phw .tg span.neg{border-color:%s;color:#ffd9e0;background:rgba(120,10,35,.55)}'
           '.phw .tg span.pos{border-color:%s;color:#d6fff1;background:rgba(5,90,66,.62);font-size:30px;letter-spacing:.5px}'
           '.phw .tg span.acc{border-color:%s;color:#fff3d0;background:rgba(80,55,10,.6)}'
           '.phw .wg{position:absolute;background:rgba(8,14,28,.66);border:1.5px solid rgba(255,255,255,.2);border-radius:26px;backdrop-filter:blur(14px)}'
           '.phw .wg.r{right:22px;bottom:22px;width:372px;padding:18px 22px 16px}.phw .wt{font-size:22px;font-weight:700;letter-spacing:4px;color:%s;margin-bottom:6px}'
           '.phw .wg .sp{display:block;width:100%%;height:auto;margin:2px 0 10px}.phw .wr{display:flex;align-items:center;gap:12px;font-size:25px;font-weight:700;color:#fff;margin-top:8px}.phw .wr i{display:flex}'
           '.phw .wg.s{left:22px;right:22px;bottom:22px;display:flex;gap:14px;background:none;border:none;backdrop-filter:none}.phw .wk2{flex:1;background:rgba(8,14,28,.66);border:1.5px solid rgba(255,255,255,.2);border-radius:22px;padding:12px 18px;backdrop-filter:blur(14px)}'
           '.phw .wg.bw{width:340px;padding:16px 22px 14px}.phw .wsub{margin-top:8px;font-size:24px;font-weight:700;color:#fff}.phw .wg.rw2{display:flex;align-items:center;gap:18px;padding:16px 26px 16px 18px;width:auto}.phw .wbig{font-size:34px;font-weight:700;color:#fff;line-height:1.1}.phw .wg.st{align-items:stretch}.phw .wg.st .wk2{flex:1}.phw .wg.st .wk2 b{font-size:30px;color:#fff}.phw .wg.st .ar{align-self:center;font-size:44px;color:%s;margin:0 -4px}'
           '.phw .wk2 small{display:block;font-size:20px;letter-spacing:3px;color:#b9c6e4;text-transform:uppercase}.phw .wk2 b{font-size:40px;color:%s}') % (T['neg'], T['pos'], T['acc'], T['pos'], T['acc'], T['acc'])
    return html_, css


def build_html(cat, card, alt=0):
    T = THEMES[(CAT_THEME.get(cat, 0) + alt) % len(THEMES)]; E = html.escape; fm = lambda v: ('%+.1f' % v).replace('.', ',') + '%'
    title = E((card.get('title') or '').strip()); sub = E((card.get('sub') or '').strip())
    logo = 'file://' + os.path.join(ASSETS, 'logo.png')
    cs = card.get('candles') or []
    deco = not cs and not card.get('progress') and not card.get('week') and not card.get('stats')
    if not cs: cs = _deco_candles(title + str(alt))
    blocks = []
    pts = card.get('points') or []
    if pts:
        blocks.append('<div class="pts">%s</div>' % ''.join('<div class="pt"><svg width="26" height="26" viewBox="0 0 26 26"><circle cx="13" cy="13" r="12" fill="none" stroke="%s" stroke-width="2"/><path d="M7.5 13.5l4 4 7-8" fill="none" stroke="%s" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg><span>%s</span></div>' % (T['acc'], T['acc'], E(p)) for p in pts[:4]))
    for pr in (card.get('progress') or [])[:2]:
        pct = float(pr.get('pct', 0)); tg = float(pr.get('target', 10) or 10); fr = max(0.0, min(1.0, pct / tg)) * 100
        lg = pr.get('logo'); lgi = ('<span class="lg"><img src="file://%s"></span>' % lg) if lg else ''
        val = E(pr.get('right') or '%s из %g%%' % (fm(pct), tg)); neg = pct < 0
        blocks.append('<div class="gc pg">%s<div class="pm"><div class="pn">%s</div><div class="ps">%s</div></div><div class="pv%s">%s</div><div class="bar"><i style="width:%.1f%%"></i></div></div>' % (lgi, E(pr.get('name', pr.get('label', ''))), E(pr.get('sublabel', '')), ' dn' if neg else '', val, fr))
    rows = (card.get('rows') or [])[:6]
    nr = len(rows); big = nr <= 2
    for rw in rows:
        pct = float(rw.get('pct', 0)); tg = float(rw.get('target', 10) or 10); fr = max(0.0, min(1.0, pct / tg)) * 100
        lg = rw.get('logo'); lgi = ('<span class="lg%s"><img src="file://%s"></span>' % (' xl' if big else '', lg)) if lg else ''
        started = rw.get('started', True)
        pv = fm(pct) if started else 'старт'
        mini = ''.join('<div><small>%s</small><b>%s</b></div>' % (E(str(k)), E(str(v))) for k, v in (rw.get('mini') or []))
        blocks.append('<div class="gc rw%s">%s<div class="rm"><div class="pn">%s</div><div class="ps">%s</div></div><div class="rv%s">%s</div><div class="bar"><i style="width:%.1f%%"></i></div><div class="mini">%s</div></div>' % (' big' if big else '', lgi, E(rw.get('name', '')), E(rw.get('sublabel', '')), ' dn' if (started and pct < 0) else '', pv, fr, mini))
    wk = card.get('week')
    if wk and len(wk) == 5:
        cells = ''.join('<div class="wd%s"><small>%s</small><b>%s</b></div>' % ('' if v is None else (' up' if v >= 0 else ' dn'), d, '·' if v is None else ('%+.1f' % v).replace('.', ',')) for d, v in zip(('Пн', 'Вт', 'Ср', 'Чт', 'Пт'), wk))
        blocks.append('<div class="wk">%s</div>' % cells)
    st = [s for s in (card.get('stats') or []) if isinstance(s, (list, tuple)) and len(s) == 2][:3]
    if st:
        blocks.append('<div class="kp">%s</div>' % ''.join('<div class="gc k"><small>%s</small><b class="%s">%s</b></div>' % (E(str(a)), 'dn' if str(b).strip().startswith(('-', '−')) else '', E(str(b))) for a, b in st))
    chips = card.get('chips') or []
    if chips and not card.get('progress'):
        blocks.append('<div class="chips">%s</div>' % ''.join('<span>%s</span>' % E(c) for c in chips[:4]))
    chart = ''; photo_css = ''
    L = max(1, -(-len(title) // 19)); used = 56 + 170 + 34 + 52 + 26 + 104 * L + (54 if sub else 0) + 31 + 30 + 64
    bh = (nr * (300 if big else 200) if nr else 0) + (len(pts[:4]) * 70 if pts else 0) + 128 * len((card.get('progress') or [])[:2]) + (100 if wk and len(wk) == 5 else 0) + (118 if st else 0) + (70 if chips and not card.get('progress') else 0)
    nb = nr + len([1 for x in (bool(pts), bool(card.get('progress')), bool(wk), bool(st), bool(chips and not card.get('progress'))) if x]) + len((card.get('progress') or [])[:2]) - (1 if card.get('progress') else 0)
    avail = 1350 - used - bh - 16 * nb + 90
    if cs and avail >= 170 and not nr:
        ch_h = min(430, avail - 70)
        if card.get('photo_url'): ch_h = min(620, avail + 40)
        cap = E(card.get('chart_cap') or '')
        svg = ''
        if deco and ch_h >= 380:  # 16.12.2026: тематическая иллюстрация вместо случайных свечей (card_art.py); при нехватке места остаются свечи
            try:
                import card_art
                svg = card_art.art_svg(cat, card, T, seed=title + str(alt))[0]
            except Exception as e:
                print('card_art:', str(e)[:100]); svg = ''
        chart = '<div class="gc chart">%s%s</div>' % (('<div class="cap">%s</div>' % cap) if cap else '', svg or _candles_svg(cs, 940, int(ch_h), T, deco))
        if card.get('photo_url') and ch_h >= 300:   # 20.12.2026: реальное фото по теме + плашки вместо инфографики
            _ph, _phcss = _photo_panel(card, int(ch_h), T, E)
            if _ph: chart = _ph; photo_css = _phcss
    day = E(str(card.get('day_label') or ''))
    serif = ''
    css = '''
@font-face{font-family:Carlito;font-weight:400;src:url("file://%(A)s/Carlito-Regular.ttf")}
@font-face{font-family:Carlito;font-weight:700;src:url("file://%(A)s/Carlito-Bold.ttf")}
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;font-family:Carlito,'DejaVu Sans',sans-serif;color:%(ink)s;position:relative;overflow:hidden;padding:56px 70px 64px;display:flex;flex-direction:column;
background:radial-gradient(900px 620px at 88%% -6%%,%(glow)s 0%%,transparent 62%%),radial-gradient(700px 520px at 0%% 100%%,%(glow2)s 0%%,transparent 60%%),linear-gradient(160deg,%(bg)s 0%%,%(bg2)s 140%%)}
.top{display:flex;align-items:center;justify-content:space-between;height:170px}
.top img{height:170px;margin-left:-14px;filter:%(lf)s}
.day{font-size:26px;letter-spacing:3px;color:%(mut)s;text-transform:uppercase;border:1px solid %(line)s;background:%(card)s;border-radius:40px;padding:10px 24px}
.tag{margin-top:34px;display:inline-block;align-self:flex-start;font-size:24px;font-weight:700;letter-spacing:5px;color:%(acc)s;border:1.5px solid %(acc)s;border-radius:40px;padding:9px 26px}
h1{margin-top:26px;font-size:104px;line-height:1.03;font-weight:700;letter-spacing:-1px;background:linear-gradient(180deg,%(ink)s 55%%,%(mut)s 140%%);-webkit-background-clip:text;color:transparent;text-wrap:balance}
.sub{margin-top:14px;font-size:40px;color:%(mut)s}
.ln{margin-top:26px;width:110px;height:5px;border-radius:3px;background:linear-gradient(90deg,%(acc)s,transparent)}
.stack{margin-top:30px;flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:16px;min-height:0}
.gc{background:%(card)s;border:1px solid %(line)s;border-radius:28px;backdrop-filter:blur(6px)}
.chart{padding:18px 20px 14px;display:flex;flex-direction:column;justify-content:center;overflow:hidden}.chart svg{width:100%%;height:auto}
.cap{font-size:22px;letter-spacing:3px;color:%(mut)s;text-transform:uppercase;margin:0 6px 4px}
.pg{display:grid;grid-template-columns:auto 1fr auto;column-gap:20px;align-items:center;padding:20px 26px 22px}
.lg{width:68px;height:68px;border-radius:18px;background:#fff;display:flex;align-items:center;justify-content:center;overflow:hidden;border:1px solid %(line)s}.lg img{width:100%%;height:100%%;object-fit:contain}
.rw{display:grid;grid-template-columns:auto 1fr auto;column-gap:22px;align-items:center;padding:22px 28px 24px}
.lg.xl{width:92px;height:92px;border-radius:24px}
.rw .pn{font-size:40px;font-weight:700}.rw .ps{font-size:29px;color:%(ink)s;font-weight:700;margin-top:3px}
.rv{font-size:42px;font-weight:700;color:%(pos)s;text-align:right}.rv.dn{color:%(neg)s}.rw.big .rv{font-size:62px}.rw.big .pn{font-size:48px}.rw.big .ps{font-size:36px;color:%(ink)s;font-weight:700}
.rw .bar{grid-column:1 / 4;margin-top:16px}
.mini{grid-column:1 / 4;display:flex;gap:34px;margin-top:16px}.mini small{display:block;font-size:20px;letter-spacing:2px;color:%(mut)s;text-transform:uppercase}.mini b{font-size:34px;color:%(acc)s}.rw.big .mini b{font-size:42px}
.pn{font-size:36px;font-weight:700}.ps{font-size:23px;color:%(mut)s;margin-top:2px}
.pv{font-size:36px;font-weight:700;color:%(pos)s;text-align:right}.pv.dn{color:%(neg)s}
.bar{grid-column:1 / 4;margin-top:16px;height:14px;border-radius:8px;background:%(line)s;overflow:hidden}.bar i{display:block;height:100%%;min-width:14px;border-radius:8px;background:linear-gradient(90deg,%(acc)s,%(pos)s)}
.wk{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}
.wd{text-align:center;padding:14px 0 12px;border-radius:22px;background:%(card)s;border:1px solid %(line)s}.wd small{display:block;font-size:22px;color:%(mut)s;letter-spacing:2px}.wd b{display:block;font-size:34px;margin-top:2px;color:%(mut)s}
.wd.up{border-color:%(pos)s}.wd.up b{color:%(pos)s}.wd.dn{border-color:%(neg)s}.wd.dn b{color:%(neg)s}
.kp{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.k{padding:16px 22px}.k small{display:block;font-size:22px;color:%(mut)s;letter-spacing:1px;text-transform:uppercase}.k b{display:block;font-size:58px;line-height:1.05;margin-top:2px;color:%(acc)s}.k b.dn{color:%(neg)s}
.chips{display:flex;gap:12px;flex-wrap:wrap}.chips span{font-size:28px;font-weight:700;color:%(acc)s;border:1px solid %(acc)s;border-radius:40px;padding:10px 26px;background:%(card)s}
.pts{display:flex;flex-direction:column;gap:12px}.pt{display:flex;align-items:center;gap:16px;font-size:34px;padding:14px 22px;border-radius:22px;background:%(card)s;border:1px solid %(line)s}
''' % {'A': ASSETS, 'ink': T['ink'], 'mut': T['mut'], 'bg': T['bg'], 'bg2': T['bg2'], 'glow': T['glow'], 'glow2': T['glow2'], 'card': T['card'], 'line': T['line'], 'acc': T['acc'], 'pos': T['pos'], 'neg': T['neg'], 'lf': T['logo'] or 'none'}
    if nr >= 3: css += '.top,.top img{height:120px}h1{font-size:76px;margin-top:18px}.sub{display:none}.tag{margin-top:18px}.ln{margin-top:16px}.stack{margin-top:18px;gap:12px}.rw{padding:14px 26px 16px}.lg{width:64px;height:64px}.rw .bar{margin-top:10px}.mini{margin-top:8px}.rv{font-size:38px}.rw .ps{font-size:27px}.rw .pn{font-size:36px}'
    if nr >= 5: css += 'h1{font-size:64px;margin-top:10px}.top,.top img{height:100px}.tag{margin-top:10px}.stack{margin-top:12px;gap:10px}.rw{padding:10px 24px 12px}.lg{width:54px;height:54px}.rw .pn{font-size:32px}.rw .ps{font-size:23px}.rv{font-size:34px}.rw .bar{display:none}.mini{margin-top:4px;gap:30px}.mini b{font-size:26px}.mini small{font-size:16px}.top,.tag,h1,.ln{flex-shrink:0}'
    if nr and nr <= 2: css += '.rw.big{padding:30px 30px 32px}.rw.big .bar{margin-top:22px;height:18px}.rw.big .mini{margin-top:22px}'
    css += photo_css
    bgc = ''
    if nr:
        css += '.bgc{position:absolute;left:0;top:150px;width:1080px;opacity:.22;z-index:0;pointer-events:none;-webkit-mask-image:linear-gradient(180deg,#000 40%,transparent 100%)}.bgc svg{width:100%;height:auto;display:block}.top,.tag,h1,.sub,.ln,.stack{position:relative;z-index:1}'
        bgc = '<div class="bgc">%s</div>' % _candles_svg(_deco_candles(title + 'bg' + str(alt), 34), 1080, 420, T, True)
    return '<!doctype html><html><head><meta charset="utf-8"><style>%s</style></head><body>%s<div class="top"><img src="%s">%s</div><div class="tag">%s</div><h1>%s</h1>%s<div class="ln"></div><div class="stack">%s%s</div></body></html>' % (
        css, bgc, logo, ('<div class="day">%s</div>' % day) if day else '', E(TAGS.get(cat, 'TRADING PRIDE')), title, ('<div class="sub">%s</div>' % sub) if sub else '', chart, ''.join(blocks))


def render_card(cat, card, path, alt=0):
    br = browser()
    if not br: print('card_html: браузер не найден'); return False
    tmp = tempfile.mkdtemp(prefix='card_')
    try:
        hp = os.path.join(tmp, 'c.html'); open(hp, 'w', encoding='utf-8').write(build_html(cat, card, alt))
        subprocess.run([br, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', '--window-size=1080,1350', '--virtual-time-budget=3000',
                        '--allow-file-access-from-files', '--user-data-dir=%s/prof' % tmp, '--screenshot=' + path, 'file://' + hp], capture_output=True, timeout=90)
        ok = os.path.exists(path) and os.path.getsize(path) > 20000
        if ok:
            from PIL import Image
            im = Image.open(path).convert('RGB')
            if im.size != (1080, 1350): c = Image.new('RGB', (1080, 1350), (6, 8, 12)); c.paste(im.crop((0, 0, 1080, 1350)), (0, 0)); c.save(path)
        return ok
    except Exception as e:
        print('card_html: ошибка рендера:', str(e)[:120]); return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
