#!/usr/bin/env python3
"""Иллюстрации для карточек канала (16.12.2026): вместо случайного декоративного графика — тематическая векторная сцена
в стиле сайта (глубина, свечение, изометрия, стеклянные инфо-плашки). Сцена выбирается по теме поста (ключевые слова).
Все сцены рисуются в SVG 940x440 и не требуют внешних файлов."""
import math, random

W, H = 940, 440


def _rgba(hexcol, a):
    h = hexcol.lstrip('#')
    if len(h) == 3: h = ''.join(c * 2 for c in h)
    return 'rgba(%d,%d,%d,%.3f)' % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def _defs(T, k):
    acc, pos, neg = T['acc'], T['pos'], T['neg']
    return ('<defs>'
            '<linearGradient id="g%(k)s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%(acc)s" stop-opacity="1"/><stop offset="1" stop-color="%(acc)s" stop-opacity=".35"/></linearGradient>'
            '<linearGradient id="gold%(k)s" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff1c2"/><stop offset=".35" stop-color="#e8c56a"/><stop offset=".7" stop-color="#b98b2e"/><stop offset="1" stop-color="#8a6419"/></linearGradient>'
            '<linearGradient id="goldt%(k)s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff4cf"/><stop offset="1" stop-color="#e2b955"/></linearGradient>'
            '<linearGradient id="goldr%(k)s" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9a7020"/><stop offset="1" stop-color="#cfa23f"/></linearGradient>'
            '<linearGradient id="pos%(k)s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="%(pos)s" stop-opacity=".9"/><stop offset="1" stop-color="%(pos)s" stop-opacity="0"/></linearGradient>'
            '<linearGradient id="glass%(k)s" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity=".22"/><stop offset="1" stop-color="#ffffff" stop-opacity=".04"/></linearGradient>'
            '<radialGradient id="halo%(k)s" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="%(acc)s" stop-opacity=".55"/><stop offset="1" stop-color="%(acc)s" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="hpos%(k)s" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="%(pos)s" stop-opacity=".5"/><stop offset="1" stop-color="%(pos)s" stop-opacity="0"/></radialGradient>'
            '<filter id="bl%(k)s" x="-30%%" y="-30%%" width="160%%" height="160%%"><feGaussianBlur stdDeviation="9"/></filter>'
            '<filter id="bs%(k)s" x="-30%%" y="-30%%" width="160%%" height="160%%"><feGaussianBlur stdDeviation="3"/></filter>'
            '<filter id="sh%(k)s" x="-20%%" y="-20%%" width="140%%" height="160%%"><feDropShadow dx="0" dy="10" stdDeviation="9" flood-color="#000" flood-opacity=".38"/></filter>'
            '</defs>') % {'k': k, 'acc': acc, 'pos': pos, 'neg': neg}


def _stars(rnd, n, T, w=W, h=H, ymax=0.7):
    o = []
    for _ in range(n):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h * ymax); r = rnd.choice((0.8, 1.1, 1.4, 1.9))
        o.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" opacity="%.2f"/>' % (x, y, r, T['ink'], rnd.uniform(.18, .55)))
    return ''.join(o)


def _chip(x, y, label, val, T, k, col=None, w=170):
    col = col or T['acc']
    return ('<g transform="translate(%d,%d)" filter="url(#sh%s)"><rect width="%d" height="72" rx="20" fill="%s" stroke="%s" stroke-width="1.4"/>'
            '<rect width="%d" height="72" rx="20" fill="url(#glass%s)"/>'
            '<text x="20" y="28" font-size="19" letter-spacing="2" fill="%s" opacity=".85" font-family="Carlito">%s</text>'
            '<text x="20" y="58" font-size="32" font-weight="700" fill="%s" font-family="Carlito">%s</text></g>') % (x, y, k, w, T['card'], T['line'], w, k, T['mut'], label, col, val)


def _spark(x, y, w, h, T, k, seed, up=True, col=None):
    rnd = random.Random(seed); n = 14; v = 0.5; pts = []
    for i in range(n):
        v += rnd.uniform(-.12, .16 if up else .10) + (0.025 if up else -0.02); v = max(.05, min(.95, v)); pts.append(v)
    col = col or (T['pos'] if up else T['neg'])
    P = ['%.1f,%.1f' % (x + i * w / (n - 1), y + (1 - p) * h) for i, p in enumerate(pts)]
    return ('<polygon points="%s %.1f,%.1f %.1f,%.1f" fill="%s" opacity=".18"/><polyline points="%s" fill="none" stroke="%s" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>'
            '<circle cx="%s" cy="%s" r="5.5" fill="%s"/>') % (' '.join(P), x + w, y + h, x, y + h, col, ' '.join(P), col, P[-1].split(',')[0], P[-1].split(',')[1], col)


def _bar(x, y, w, hgt, T, k, rx=6, col=None):
    return '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%d" fill="%s"/>' % (x, y, w, hgt, rx, col or 'url(#g%s)' % k)


# ------------------------------------------------------------------ сцены
def scene_gold(T, k, rnd, chips):
    o = []
    cx, cy = 470, 230
    o.append('<circle cx="%d" cy="%d" r="250" fill="url(#halo%s)"/>' % (cx, cy, k))
    for i in range(18):  # лучи
        a = math.radians(i * 20 + 5); x2, y2 = cx + math.cos(a) * 520, cy + math.sin(a) * 520
        o.append('<polygon points="%d,%d %.1f,%.1f %.1f,%.1f" fill="%s" opacity="%.2f"/>' % (cx, cy, cx + math.cos(a - .045) * 520, cy + math.sin(a - .045) * 520, cx + math.cos(a + .045) * 520, cy + math.sin(a + .045) * 520, T['acc'], .05 if i % 2 else .09))
    # платформа
    o.append('<ellipse cx="%d" cy="%d" rx="330" ry="62" fill="#000" opacity=".28" filter="url(#bl%s)"/>' % (cx, 372, k))
    o.append('<ellipse cx="%d" cy="%d" rx="300" ry="54" fill="none" stroke="%s" stroke-width="1.5" opacity=".5"/>' % (cx, 360, T['acc']))
    o.append('<ellipse cx="%d" cy="%d" rx="240" ry="42" fill="none" stroke="%s" stroke-width="1.2" stroke-dasharray="3 9" opacity=".55"/>' % (cx, 360, T['acc']))

    def bar(x, y, w=190, h=46, d=34):  # изометрический слиток
        top = '%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f' % (x + d, y, x + w, y, x + w - d, y + d * .6, x, y + d * .6)
        # верх: параллелограмм
        s = ('<g>'
             '<polygon points="%(t)s" fill="url(#goldt%(k)s)"/>'
             '<polygon points="%(x).1f,%(y2).1f %(xe).1f,%(y2).1f %(xe).1f,%(y3).1f %(x).1f,%(y3).1f" fill="url(#gold%(k)s)"/>'
             '<polygon points="%(xe).1f,%(y2).1f %(xr).1f,%(y).1f %(xr).1f,%(y4).1f %(xe).1f,%(y3).1f" fill="#a87b25"/>'
             '<polygon points="%(t2)s" fill="#fff" opacity=".28"/>'
             '</g>') % {'t': top, 'k': k, 'x': x, 'y2': y + d * .6, 'y': y, 'xe': x + w - d, 'xr': x + w, 'y3': y + d * .6 + h, 'y4': y + h,
                        't2': '%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f' % (x + d + 40, y + 6, x + w - 30, y + 6, x + w - d - 22, y + d * .6 - 3, x + 30, y + d * .6 - 3)}
        return s
    # пирамида 3-2-1
    base_y = 300
    for i, xs in enumerate((cx - 330, cx - 120, cx + 90)):
        o.append(bar(xs, base_y + 12, 240, 52, 40))
    for i, xs in enumerate((cx - 225, cx - 15)):
        o.append(bar(xs, base_y - 52, 240, 52, 40))
    o.append(bar(cx - 120, base_y - 116, 240, 52, 40))
    # блеск
    for (x, y, r) in ((cx + 70, 176, 16), (cx - 150, 238, 11), (cx + 200, 290, 13)):
        o.append('<path d="M%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f Z" fill="#fff" opacity=".95"/>' % (
            x, y - r, x + r * .22, y - r * .22, x + r, y, x + r * .22, y + r * .22, x, y + r, x - r * .22, y + r * .22, x - r, y, x - r * .22, y - r * .22))
    # монеты
    for (x, y, r, rot) in ((130, 250, 46, -14), (832, 150, 38, 12), (800, 320, 30, -8)):
        o.append('<g transform="translate(%d,%d) rotate(%d)" filter="url(#sh%s)"><ellipse rx="%d" ry="%d" fill="url(#gold%s)"/><ellipse rx="%d" ry="%d" fill="none" stroke="#fff3c6" stroke-width="2.2" opacity=".85"/>'
                 '<text y="%d" text-anchor="middle" font-size="%d" font-weight="700" fill="#7a5513" font-family="Carlito">Au</text></g>' % (x, y, rot, k, r, r * .86, k, r * .78, r * .66, r * .17, int(r * .7)))
    o.append(_chip(54, 40, 'XAUUSD', chips[0], T, k, T['acc']))
    o.append(_chip(716, 40, 'ТРЕНД', chips[1], T, k, T['pos'], 170))
    o.append('<g opacity=".95">%s</g>' % _spark(742, 392, 150, 30, T, k, 7, True))
    return ''.join(o)


def scene_macro(T, k, rnd, chips):
    o = []; cx, cy = 470, 300
    o.append('<circle cx="%d" cy="%d" r="270" fill="url(#halo%s)" opacity=".8"/>' % (cx, cy, k))
    for r, a in ((250, .25), (200, .35), (150, .5)):
        o.append('<path d="M%d %d A%d %d 0 0 1 %d %d" fill="none" stroke="%s" stroke-width="1.3" stroke-dasharray="2 7" opacity="%.2f"/>' % (cx - r, cy, r, r, cx + r, cy, T['mut'], a))
    # дуга-шкала
    R = 190
    def arc(a0, a1, col, w):
        x0, y0 = cx + math.cos(math.radians(a0)) * R, cy + math.sin(math.radians(a0)) * R
        x1, y1 = cx + math.cos(math.radians(a1)) * R, cy + math.sin(math.radians(a1)) * R
        return '<path d="M%.1f %.1f A%d %d 0 0 1 %.1f %.1f" fill="none" stroke="%s" stroke-width="%d" stroke-linecap="round"/>' % (x0, y0, R, R, x1, y1, col, w)
    o.append(arc(180, 360, T['line'], 34))
    o.append(arc(180, 262, T['pos'], 34)); o.append(arc(266, 312, T['acc'], 34)); o.append(arc(316, 360, T['neg'], 34))
    for i in range(0, 37):
        a = math.radians(180 + i * 5); L = 16 if i % 3 == 0 else 8
        r1, r2 = R - 38, R - 38 - L
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%d" opacity=".6"/>' % (cx + math.cos(a) * r1, cy + math.sin(a) * r1, cx + math.cos(a) * r2, cy + math.sin(a) * r2, T['ink'], 2 if i % 3 == 0 else 1))
    na = math.radians(180 + 118)  # стрелка
    o.append('<g filter="url(#sh%s)"><line x1="%d" y1="%d" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="7" stroke-linecap="round"/><circle cx="%d" cy="%d" r="22" fill="url(#gold%s)"/><circle cx="%d" cy="%d" r="8" fill="#6a4a10"/></g>' % (
        k, cx, cy, cx + math.cos(na) * 150, cy + math.sin(na) * 150, T['ink'], cx, cy, k, cx, cy))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="64" font-weight="700" fill="%s" font-family="Carlito">%s</text>' % (cx, cy + 76, T['ink'], chips[0]))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="22" letter-spacing="4" fill="%s" font-family="Carlito">%s</text>' % (cx, cy + 104, T['mut'], 'ИНДИКАТОР РЫНКА'))
    # монета $
    o.append('<g transform="translate(120,150)" filter="url(#sh%s)"><circle r="58" fill="url(#gold%s)"/><circle r="46" fill="none" stroke="#fff3c6" stroke-width="2.5" opacity=".8"/><text y="22" text-anchor="middle" font-size="64" font-weight="700" fill="#7a5513" font-family="Carlito">$</text></g>' % (k, k))
    o.append('<g transform="translate(830,110)" filter="url(#sh%s)"><circle r="46" fill="none" stroke="%s" stroke-width="3"/><circle r="34" fill="%s"/><text y="14" text-anchor="middle" font-size="38" font-weight="700" fill="%s" font-family="Carlito">%%</text></g>' % (k, T['acc'], T['card'], T['acc']))
    o.append(_chip(54, 292, 'СТАВКА', chips[1], T, k, T['acc'], 160)); o.append(_chip(726, 292, 'ВОЛАТИЛЬНОСТЬ', chips[2], T, k, T['pos'], 200))
    return ''.join(o)


def scene_crypto(T, k, rnd, chips):
    o = []; cx, cy = 470, 220
    o.append('<circle cx="%d" cy="%d" r="260" fill="url(#halo%s)"/>' % (cx, cy, k))
    nodes = []
    for i in range(16):
        a = rnd.uniform(0, 6.28); r = rnd.uniform(130, 330); nodes.append((cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * .72))
    for i, (x, y) in enumerate(nodes):
        for j in range(i + 1, len(nodes)):
            d = math.hypot(x - nodes[j][0], y - nodes[j][1])
            if d < 220: o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.2" opacity="%.2f"/>' % (x, y, nodes[j][0], nodes[j][1], T['acc'], .35 - d / 900))
        o.append('<circle cx="%.1f" cy="%.1f" r="%d" fill="%s" opacity=".9"/><circle cx="%.1f" cy="%.1f" r="%d" fill="none" stroke="%s" opacity=".4"/>' % (x, y, 5, T['acc'], x, y, 11, T['acc']))
    def hexa(r, cx, cy, rot=0):
        return ' '.join('%.1f,%.1f' % (cx + math.cos(math.radians(60 * i + rot)) * r, cy + math.sin(math.radians(60 * i + rot)) * r) for i in range(6))
    o.append('<polygon points="%s" fill="none" stroke="%s" stroke-width="1.5" stroke-dasharray="4 8" opacity=".6"/>' % (hexa(190, cx, cy, 30), T['acc']))
    o.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="2" filter="url(#sh%s)"/>' % (hexa(130, cx, cy, 30), T['card'], T['acc'], k))
    o.append('<circle cx="%d" cy="%d" r="88" fill="url(#gold%s)" filter="url(#sh%s)"/><circle cx="%d" cy="%d" r="72" fill="none" stroke="#fff3c6" stroke-width="3" opacity=".8"/>' % (cx, cy, k, k, cx, cy))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="108" font-weight="700" fill="#6a4a10" font-family="Carlito">₿</text>' % (cx, cy + 36))
    o.append(_chip(54, 44, 'BTC', chips[0], T, k, T['acc'])); o.append(_chip(716, 326, 'ОБЪЁМ', chips[1], T, k, T['pos']))
    o.append('<g>%s</g>' % _spark(70, 330, 190, 60, T, k, 3, True))
    return ''.join(o)


def scene_index(T, k, rnd, chips):
    o = []
    o.append('<ellipse cx="470" cy="330" rx="420" ry="90" fill="url(#hpos%s)"/>' % k)
    x = 20; i = 0
    heights = [150, 220, 180, 280, 200, 330, 240, 300, 190, 260, 170, 230, 150]
    w = 66
    for hgt in heights:
        top = 400 - hgt
        o.append('<g opacity="%.2f"><rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="%s"/><rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="url(#glass%s)"/>' % (0.55 + 0.04 * (i % 4), x, top, w, hgt, T['card'], x, top, w, hgt, k))
        for r in range(int(hgt // 26)):
            for c in range(3):
                if rnd.random() < .55: o.append('<rect x="%d" y="%d" width="12" height="9" rx="2" fill="%s" opacity="%.2f"/>' % (x + 11 + c * 18, top + 12 + r * 26, T['acc'], rnd.uniform(.35, .9)))
        o.append('</g>'); x += w + 8; i += 1
    o.append('<line x1="0" x2="%d" y1="400" y2="400" stroke="%s" stroke-width="2" opacity=".6"/>' % (W, T['acc']))
    # линия роста
    pts = [(30 + i * 72, 330 - i * 16 - rnd.uniform(-26, 26) - (40 if i > 6 else 0)) for i in range(13)]
    pts[-1] = (900, 70)
    path = 'M' + ' L'.join('%.1f,%.1f' % p for p in pts)
    o.append('<path d="%s L900,400 L30,400 Z" fill="url(#pos%s)" opacity=".25"/>' % (path, k))
    o.append('<path d="%s" fill="none" stroke="%s" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" filter="url(#sh%s)"/>' % (path, T['pos'], k))
    o.append('<circle cx="900" cy="70" r="30" fill="url(#hpos%s)"/><circle cx="900" cy="70" r="9" fill="%s"/>' % (k, T['pos']))
    o.append(_chip(54, 34, 'ИНДЕКС', chips[0], T, k, T['pos'])); o.append(_chip(250, 34, 'ПОДДЕРЖКА', chips[1], T, k, T['acc'], 190))
    return ''.join(o)


def scene_mountain(T, k, rnd, chips):
    o = []
    o.append('<circle cx="700" cy="120" r="150" fill="url(#halo%s)"/><circle cx="700" cy="120" r="54" fill="url(#gold%s)" opacity=".95"/>' % (k, k))
    o.append(_stars(rnd, 36, T, W, 260, 1))
    def ridge(base, amp, seed, col, op, n=9):
        r = random.Random(seed); pts = [(0, base)]
        for i in range(n + 1): pts.append((i * W / n, base - r.uniform(amp * .25, amp) * (1 if i % 2 else .45)))
        pts.append((W, base))
        d = 'M0,%d ' % H + ' '.join('L%.1f,%.1f' % p for p in pts) + ' L%d,%d Z' % (W, H)
        return '<path d="%s" fill="%s" opacity="%.2f"/>' % (d, col, op)
    o.append(ridge(330, 170, 11, T['mut'], .16)); o.append(ridge(360, 140, 5, T['acc'], .14)); o.append(ridge(400, 110, 9, T['bg'], .88))
    # главный пик с тропой и флагом
    peak = (470, 96)
    o.append('<polygon points="250,420 470,96 690,420" fill="url(#glass%s)" stroke="%s" stroke-width="1.6" opacity=".95"/>' % (k, T['line']))
    o.append('<polygon points="470,96 560,258 505,238 470,282 420,238 392,254" fill="#fff" opacity=".45"/>')
    path = 'M330,420 C340,380 420,372 400,336 C380,300 470,300 440,262 C420,232 500,222 480,186 C468,160 480,140 470,112'
    o.append('<path d="%s" fill="none" stroke="%s" stroke-width="5" stroke-dasharray="2 12" stroke-linecap="round"/>' % (path, T['acc']))
    for (x, y) in ((400, 336), (440, 262), (480, 186)):
        o.append('<circle cx="%d" cy="%d" r="9" fill="%s"/><circle cx="%d" cy="%d" r="16" fill="none" stroke="%s" opacity=".5"/>' % (x, y, T['acc'], x, y, T['acc']))
    o.append('<line x1="470" y1="108" x2="470" y2="52" stroke="%s" stroke-width="4" stroke-linecap="round"/><polygon points="472,52 520,66 472,82" fill="%s"/>' % (T['ink'], T['pos']))
    o.append(_chip(54, 40, 'ЦЕЛЬ', chips[0], T, k, T['acc'])); o.append(_chip(716, 262, 'ПРОГРЕСС', chips[1], T, k, T['pos']))
    return ''.join(o)


def scene_risk(T, k, rnd, chips):
    """Изометрическая пирамида риск-менеджмента: три плиты с подписями и связями."""
    o = []; cx = 470
    o.append('<circle cx="%d" cy="230" r="270" fill="url(#halo%s)" opacity=".7"/>' % (cx, k))
    layers = [(335, 460, 130, 'ДЕПОЗИТ'), (245, 330, 100, 'РИСК 1%'), (160, 200, 70, 'СДЕЛКА')]
    cols = [T['acc'], T['pos'], T['neg']]
    for i, (y, w, h, lab) in enumerate(layers):
        dx = w / 2; dy = h * .42
        top = '%d,%d %d,%d %d,%d %d,%d' % (cx, y - dy, cx + dx, y, cx, y + dy, cx - dx, y)
        left = '%d,%d %d,%d %d,%d %d,%d' % (cx - dx, y, cx, y + dy, cx, y + dy + 34, cx - dx, y + 34)
        right = '%d,%d %d,%d %d,%d %d,%d' % (cx + dx, y, cx, y + dy, cx, y + dy + 34, cx + dx, y + 34)
        c = cols[i]
        o.append('<g filter="url(#sh%s)"><polygon points="%s" fill="%s" opacity=".55"/><polygon points="%s" fill="%s" opacity=".4"/><polygon points="%s" fill="%s" opacity=".9"/><polygon points="%s" fill="#fff" opacity=".18"/></g>' % (k, left, c, right, c, top, c, top))
        o.append('<text x="%d" y="%d" text-anchor="middle" font-size="22" font-weight="700" letter-spacing="3" fill="#0a1020" font-family="Carlito">%s</text>' % (cx, y + 7, lab))
    for (x, y, tx, ty) in ((cx + 190, 160, cx + 60, 196), (cx + 150, 300, cx + 92, 300), (cx - 210, 200, cx - 70, 262)):
        o.append('<path d="M%d,%d Q%d,%d %d,%d" fill="none" stroke="%s" stroke-width="1.6" stroke-dasharray="3 6" opacity=".7"/><circle cx="%d" cy="%d" r="5" fill="%s"/>' % (x, y, (x + tx) / 2, y - 30, tx, ty, T['acc'], x, y, T['acc']))
    o.append(_chip(716, 70, 'RISK : REWARD', chips[0], T, k, T['pos'], 200)); o.append(_chip(54, 70, 'ЛИМИТ РИСКА', chips[1], T, k, T['acc'], 190))
    o.append(_chip(716, 300, 'ДЕНЬ', chips[2], T, k, T['neg'], 160))
    return ''.join(o)


def scene_news(T, k, rnd, chips):
    o = []; cx, cy = 470, 225
    o.append('<circle cx="%d" cy="%d" r="250" fill="url(#halo%s)"/>' % (cx, cy, k))
    R = 168
    o.append('<circle cx="%d" cy="%d" r="%d" fill="%s" stroke="%s" stroke-width="2" filter="url(#sh%s)"/><circle cx="%d" cy="%d" r="%d" fill="url(#glass%s)"/>' % (cx, cy, R, T['card'], T['acc'], k, cx, cy, R, k))
    for lat in (-110, -55, 0, 55, 110):
        ry = R * math.sqrt(max(0, 1 - (lat / R) ** 2)); o.append('<ellipse cx="%d" cy="%d" rx="%.1f" ry="%.1f" fill="none" stroke="%s" stroke-width="1.2" opacity=".5"/>' % (cx, cy + lat, ry, ry * .18, T['acc']))
    for lon in (0, 40, 80, 120, 160):
        o.append('<ellipse cx="%d" cy="%d" rx="%.1f" ry="%d" fill="none" stroke="%s" stroke-width="1.2" opacity=".5"/>' % (cx, cy, R * abs(math.cos(math.radians(lon))), R, T['acc']))
    for (a, b, c) in ((-1.3, -.2, 'pos'), (.3, .6, 'acc'), (-.4, .1, 'neg'), (.9, -.5, 'pos')):
        x, y = cx + math.sin(a) * R * .8, cy + b * R * .8
        o.append('<circle cx="%.1f" cy="%.1f" r="26" fill="url(#hpos%s)"/><circle cx="%.1f" cy="%.1f" r="6" fill="%s"/><circle cx="%.1f" cy="%.1f" r="14" fill="none" stroke="%s" opacity=".6"/>' % (x, y, k, x, y, T[c], x, y, T[c]))
    for r, a in ((215, .5), (262, .3)):
        o.append('<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="none" stroke="%s" stroke-width="1.4" stroke-dasharray="3 9" opacity="%.2f" transform="rotate(-18 %d %d)"/>' % (cx, cy, r * 1.5, r * .42, T['mut'], a, cx, cy))
    o.append('<circle cx="840" cy="130" r="9" fill="%s" filter="url(#sh%s)"/>' % (T['acc'], k))
    o.append(_chip(54, 60, 'ГЛАВНОЕ', chips[0], T, k, T['acc'])); o.append(_chip(716, 300, 'ВЛИЯНИЕ', chips[1], T, k, T['pos']))
    # лента
    o.append('<g><rect x="54" y="360" width="250" height="46" rx="23" fill="%s" stroke="%s"/><circle cx="82" cy="383" r="7" fill="%s"/><text x="104" y="392" font-size="24" fill="%s" letter-spacing="2" font-family="Carlito">LIVE · РЫНОК</text></g>' % (T['card'], T['line'], T['neg'], T['ink']))
    return ''.join(o)


def scene_fun(T, k, rnd, chips):
    """Юмор: ракета на свечном следе летит к луне с очками, рядом стикер «SL»."""
    o = []
    o.append(_stars(rnd, 50, T, W, 300, 1))
    o.append('<circle cx="740" cy="140" r="120" fill="url(#halo%s)"/>' % k)
    o.append('<g filter="url(#sh%s)"><circle cx="740" cy="140" r="86" fill="url(#goldt%s)"/><circle cx="706" cy="112" r="14" fill="#c99a38" opacity=".55"/><circle cx="770" cy="170" r="20" fill="#c99a38" opacity=".45"/><circle cx="780" cy="104" r="9" fill="#c99a38" opacity=".5"/>'
             '<rect x="690" y="116" width="52" height="26" rx="10" fill="#10172b"/><rect x="750" y="116" width="52" height="26" rx="10" fill="#10172b"/><rect x="740" y="124" width="12" height="5" fill="#10172b"/>'
             '<path d="M708 172 Q745 198 786 172" fill="none" stroke="#10172b" stroke-width="5" stroke-linecap="round"/></g>' % (k, k))
    # свечной след
    x = 70; prev = 380
    for i in range(10):
        c = random.Random(i + 5); body = c.randint(30, 70); y = prev - body if i % 3 else prev + body // 2
        col = T['pos'] if i % 3 else T['neg']
        o.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="3"/><rect x="%d" y="%d" width="26" height="%d" rx="5" fill="%s"/>' % (x + 13, min(y, prev) - 16, x + 13, max(y, prev) + 16, col, x, min(y, prev), abs(body), col))
        prev = y if i % 3 else prev; x += 56
    # ракета
    o.append('<g transform="translate(560,150) rotate(38)" filter="url(#sh%s)"><path d="M0,-86 C34,-46 34,26 22,60 L-22,60 C-34,26 -34,-46 0,-86Z" fill="#f4f1ea"/><path d="M0,-86 C14,-70 22,-56 26,-44 L-26,-44 C-22,-56 -14,-70 0,-86Z" fill="%s"/>'
             '<circle cx="0" cy="-10" r="17" fill="#10172b"/><circle cx="0" cy="-10" r="11" fill="%s"/><path d="M-22,30 L-50,70 L-22,60Z M22,30 L50,70 L22,60Z" fill="%s"/>'
             '<path d="M-14,60 Q0,150 14,60Z" fill="#ffb02e"/><path d="M-7,60 Q0,112 7,60Z" fill="#fff4a8"/></g>' % (k, T['neg'], T['acc'], T['neg']))
    o.append('<g transform="translate(110,70) rotate(-7)" filter="url(#sh%s)"><rect width="190" height="104" rx="8" fill="#ffe27a"/><text x="95" y="52" text-anchor="middle" font-size="40" font-weight="700" fill="#5a3b00" font-family="Carlito">STOP LOSS</text><text x="95" y="82" text-anchor="middle" font-size="22" fill="#7a5513" font-family="Carlito">«я просто передвину...»</text></g>' % k)
    o.append(_chip(716, 332, 'НАСТРОЕНИЕ', chips[0], T, k, T['acc'], 190))
    return ''.join(o)


def _club_window(T, k, rnd):
    o = []
    # ---------- окно кабинета
    px, py, pw, ph = 360, 30, 552, 380
    o.append('<g filter="url(#sh%s)"><rect x="%d" y="%d" width="%d" height="%d" rx="26" fill="%s" stroke="%s" stroke-width="1.6"/></g>' % (k, px, py, pw, ph, T['card'], T['acc']))
    o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="26" fill="url(#glass%s)"/>' % (px, py, pw, ph, k))
    # боковое меню
    sbw = 74
    o.append('<path d="M%d,%d h%d v%d h-%d a26,26 0 0 1 -26,-26 v-%d a26,26 0 0 1 26,-26Z" fill="#000" opacity=".16"/>' % (px + 26, py, sbw - 26, ph, sbw - 26, ph - 52))
    o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="26" fill="#000" opacity=".0"/>' % (px, py, sbw, ph))
    ic = lambda i: (px + sbw / 2.0, py + 70 + i * 62)
    for i in range(4):
        x, y = ic(i); act = i == 0
        if act: o.append('<rect x="%.1f" y="%.1f" width="46" height="46" rx="14" fill="%s" opacity=".18"/><rect x="%.1f" y="%.1f" width="4" height="26" rx="2" fill="%s"/>' % (x - 23, y - 23, T['acc'], px + 2, y - 13, T['acc']))
        col = T['acc'] if act else T['mut']
        if i == 0: g = '<rect x="-10" y="-10" width="8" height="8" rx="2" fill="%s"/><rect x="2" y="-10" width="8" height="8" rx="2" fill="%s"/><rect x="-10" y="2" width="8" height="8" rx="2" fill="%s"/><rect x="2" y="2" width="8" height="8" rx="2" fill="%s"/>' % (col, col, col, col)
        elif i == 1: g = ''.join('<rect x="-11" y="%d" width="22" height="3.6" rx="1.8" fill="%s"/>' % (yy, col) for yy in (-9, -1, 7))
        elif i == 2: g = ''.join('<rect x="%d" y="%d" width="5" height="%d" rx="2" fill="%s"/>' % (xx, 11 - hh, hh, col) for xx, hh in ((-11, 8), (-3, 15), (5, 22)))
        else: g = '<rect x="-11" y="-8" width="22" height="16" rx="4" fill="none" stroke="%s" stroke-width="3"/><circle cx="5" cy="0" r="2.4" fill="%s"/>' % (col, col)
        o.append('<g transform="translate(%.1f,%.1f)">%s</g>' % (x, y, g))
    # шапка
    mx = px + sbw + 22; mw = pw - sbw - 44
    o.append('<text x="%d" y="%d" font-size="30" font-weight="700" fill="%s" font-family="Carlito">Обзор</text>' % (mx, py + 52, T['ink']))
    o.append('<rect x="%d" y="%d" width="104" height="30" rx="15" fill="none" stroke="%s" stroke-width="1.6"/><text x="%d" y="%d" text-anchor="middle" font-size="16" font-weight="700" letter-spacing="2" fill="%s" font-family="Carlito">PREMIUM</text>' % (mx + mw - 152, py + 28, T['acc'], mx + mw - 100, py + 49, T['acc']))
    o.append('<circle cx="%d" cy="%d" r="19" fill="url(#gold%s)"/><text x="%d" y="%d" text-anchor="middle" font-size="19" font-weight="700" fill="#5a3f0d" font-family="Carlito">TP</text>' % (mx + mw - 19, py + 43, k, mx + mw - 19, py + 50))
    # показатели
    kw = (mw - 24) / 3.0
    for i, (lab, val, col) in enumerate((('МЕСЯЦ', '+8,4%', T['pos']), ('ВИНРЕЙТ', '61%', T['ink']), ('ИТОГО', '+14,2R', T['acc']))):
        x = mx + i * (kw + 12)
        o.append('<rect x="%.1f" y="%d" width="%.1f" height="68" rx="16" fill="%s" stroke="%s"/>' % (x, py + 72, kw, T['card'], T['line']))
        o.append('<text x="%.1f" y="%d" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">%s</text><text x="%.1f" y="%d" font-size="34" font-weight="700" fill="%s" font-family="Carlito">%s</text>' % (x + 16, py + 96, T['mut'], lab, x + 16, py + 128, col, val))
    # эквити
    ey = py + 154; eh = 102
    o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="16" fill="%s" stroke="%s"/>' % (mx, ey, mw, eh, T['card'], T['line']))
    o.append('<text x="%d" y="%d" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">ЭКВИТИ · 30 ДНЕЙ</text>' % (mx + 16, ey + 28, T['mut']))
    rr = random.Random(11); v = 0.12; pts = []
    for i in range(32):
        v += rr.uniform(-.04, .08) + .012; v = max(.05, min(.95, v)); pts.append(v)
    gx0, gw, gy0, gh = mx + 16, mw - 32, ey + 40, eh - 56
    for g_ in range(3):
        yy = gy0 + g_ * gh / 2.0
        o.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-dasharray="2 7"/>' % (gx0, gx0 + gw, yy, yy, T['line']))
    P = ['%.1f,%.1f' % (gx0 + i * gw / 31.0, gy0 + (1 - p) * gh) for i, p in enumerate(pts)]
    o.append('<polygon points="%s %.1f,%.1f %.1f,%.1f" fill="url(#pos%s)" opacity=".38"/>' % (' '.join(P), gx0 + gw, gy0 + gh, gx0, gy0 + gh, k))
    o.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>' % (' '.join(P), T['pos']))
    lx, ly = P[-1].split(',')
    o.append('<circle cx="%s" cy="%s" r="7" fill="%s"/><circle cx="%s" cy="%s" r="15" fill="url(#hpos%s)"/>' % (lx, ly, T['pos'], lx, ly, k))
    # открытые сделки
    ty = ey + eh + 14
    o.append('<text x="%d" y="%d" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">ОТКРЫТЫЕ СДЕЛКИ</text>' % (mx + 4, ty + 12, T['mut']))
    for i, (sym, side, r, col) in enumerate((('XAUUSD', 'ЛОНГ', '+0,6R', T['pos']), ('US500', 'ШОРТ', '+0,3R', T['pos']))):
        y = ty + 22 + i * 44
        o.append('<rect x="%d" y="%d" width="%d" height="38" rx="12" fill="%s" stroke="%s"/>' % (mx, y, mw, T['card'], T['line']))
        o.append('<circle cx="%d" cy="%d" r="6" fill="%s"/><circle cx="%d" cy="%d" r="12" fill="url(#hpos%s)"/>' % (mx + 20, y + 19, T['pos'], mx + 20, y + 19, k))
        o.append('<text x="%d" y="%d" font-size="23" font-weight="700" fill="%s" font-family="Carlito">%s</text>' % (mx + 42, y + 27, T['ink'], sym))
        o.append('<text x="%d" y="%d" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">%s</text>' % (mx + 170, y + 25, T['mut'], side))
        o.append('<text x="%d" y="%d" text-anchor="end" font-size="25" font-weight="700" fill="%s" font-family="Carlito">%s</text>' % (mx + mw - 18, y + 28, col, r))
    return ''.join(o)


def scene_club(T, k, rnd, chips):
    """Клуб: слева аккуратный отсчёт до Нового года, справа окно личного кабинета (меню, показатели, эквити, открытые сделки). Только % и R."""
    o = []
    o.append('<ellipse cx="260" cy="220" rx="330" ry="230" fill="url(#halo%s)" opacity=".5"/>' % k)
    o.append(_stars(rnd, 26, T, W, H, 1))
    # ---------- отсчёт
    cx, cy, R, sw = 168, 196, 112, 18
    o.append('<circle cx="%d" cy="%d" r="%d" fill="none" stroke="%s" stroke-width="%d"/>' % (cx, cy, R, T['line'], sw))
    frac = 14 / 31.0; circ = 2 * math.pi * R
    o.append('<circle cx="%d" cy="%d" r="%d" fill="none" stroke="url(#gold%s)" stroke-width="%d" stroke-linecap="round" stroke-dasharray="%.1f %.1f" transform="rotate(-90 %d %d)" filter="url(#sh%s)"/>' % (cx, cy, R, k, sw, circ * frac, circ, cx, cy, k))
    for i in range(31):
        a = math.radians(-90 + i * 360 / 31.0); r1, r2 = R - 26, R - 33
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" opacity="%s"/>' % (cx + math.cos(a) * r1, cy + math.sin(a) * r1, cx + math.cos(a) * r2, cy + math.sin(a) * r2, T['acc'] if i < 14 else T['mut'], '.9' if i < 14 else '.35'))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="96" font-weight="700" fill="%s" font-family="Carlito">14</text>' % (cx, cy + 26, T['ink']))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="22" letter-spacing="6" fill="%s" font-family="Carlito">ДНЕЙ</text>' % (cx, cy + 56, T['acc']))
    o.append('<text x="%d" y="%d" text-anchor="middle" font-size="22" letter-spacing="4" fill="%s" font-family="Carlito">ДО НОВОГО ГОДА</text>' % (cx, cy + R + 58, T['ink']))
    o.append(_club_window(T, k, rnd))
    return ''.join(o)


def scene_club2(T, k, rnd, chips):
    """Клуб (коллаж): кабинет, журнал-календарь, уведомление о сигнале и значок отсчёта в одной картинке."""
    o = []
    o.append('<ellipse cx="470" cy="220" rx="430" ry="230" fill="url(#halo%s)" opacity=".5"/>' % k)
    o.append(_stars(rnd, 26, T, W, H, 1))
    # журнал-календарь (слева, на заднем плане)
    jx, jy, jw, jh = 14, 150, 380, 254
    o.append('<g filter="url(#sh%s)"><rect x="%d" y="%d" width="%d" height="%d" rx="24" fill="%s" stroke="%s" stroke-width="1.4"/></g><rect x="%d" y="%d" width="%d" height="%d" rx="24" fill="url(#glass%s)"/>' % (k, jx, jy, jw, jh, T['card'], T['line'], jx, jy, jw, jh, k))
    o.append('<text x="%d" y="%d" font-size="22" font-weight="700" fill="%s" font-family="Carlito">Журнал</text><text x="%d" y="%d" text-anchor="end" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">ДЕКАБРЬ</text>' % (jx + 22, jy + 38, T['ink'], jx + jw - 22, jy + 36, T['mut']))
    rr = random.Random(5)
    for r_ in range(5):
        for c_ in range(7):
            v = rr.random(); x = jx + 22 + c_ * 49; y = jy + 56 + r_ * 31
            if c_ in (5, 6): col, op = T['line'], .6
            elif v < .62: col, op = T['pos'], .35 + .5 * rr.random()
            elif v < .8: col, op = T['acc'], .5
            else: col, op = T['neg'], .6
            o.append('<rect x="%d" y="%d" width="42" height="25" rx="8" fill="%s" opacity="%.2f"/>' % (x, y, col, op))
    o.append('<text x="%d" y="%d" font-size="18" fill="%s" font-family="Carlito">Сделок: 42 · итого</text><text x="%d" y="%d" text-anchor="end" font-size="24" font-weight="700" fill="%s" font-family="Carlito">+14,2R</text>' % (jx + 22, jy + jh - 16, T['mut'], jx + jw - 22, jy + jh - 14, T['acc']))
    # кабинет (центр, крупнее)
    o.append('<g transform="translate(150,6) scale(.78)">%s</g>' % _club_window(T, k, rnd).replace('translate(', 'translate('))
    # уведомление о сигнале
    nx, ny = 566, 330
    o.append('<g filter="url(#sh%s)"><rect x="%d" y="%d" width="340" height="86" rx="20" fill="%s" stroke="%s" stroke-width="1.6"/></g>' % (k, nx, ny, T['card'], T['acc']))
    o.append('<rect x="%d" y="%d" width="340" height="86" rx="20" fill="url(#glass%s)"/><circle cx="%d" cy="%d" r="22" fill="url(#gold%s)"/><text x="%d" y="%d" text-anchor="middle" font-size="22" font-weight="700" fill="#5a3f0d" font-family="Carlito">TP</text>' % (nx, ny, k, nx + 38, ny + 43, k, nx + 38, ny + 51))
    o.append('<text x="%d" y="%d" font-size="16" letter-spacing="2" fill="%s" font-family="Carlito">СИГНАЛ · СЕЙЧАС</text><text x="%d" y="%d" font-size="25" font-weight="700" fill="%s" font-family="Carlito">XAUUSD · ТЕЙК</text><text x="%d" y="%d" text-anchor="end" font-size="30" font-weight="700" fill="%s" font-family="Carlito">+2,0R</text>' % (nx + 74, ny + 30, T['mut'], nx + 74, ny + 62, T['ink'], nx + 328, ny + 62, T['pos']))
    # значок отсчёта
    bx, by = 84, 68
    o.append('<g filter="url(#sh%s)"><circle cx="%d" cy="%d" r="64" fill="%s" stroke="url(#gold%s)" stroke-width="6"/></g><text x="%d" y="%d" text-anchor="middle" font-size="72" font-weight="700" fill="%s" font-family="Carlito">14</text><text x="%d" y="%d" text-anchor="middle" font-size="19" letter-spacing="4" fill="%s" font-family="Carlito">ДНЕЙ</text>' % (k, bx, by, T['card'], k, bx, by + 24, T['ink'], bx, by + 48, T['acc']))
    return ''.join(o)


def scene_emotion(T, k, rnd, chips):
    """Эмоции против системы (20.12.2026): слева хаос решений (FOMO, тильт, усталость), справа ровная линия и три пункта порядка."""
    o = []
    o.append('<circle cx="470" cy="220" r="300" fill="url(#halo%s)" opacity=".5"/>' % k)
    def panel(x, w, title, col):
        return ('<g filter="url(#sh%s)"><rect x="%d" y="44" width="%d" height="352" rx="26" fill="%s" stroke="%s" stroke-width="1.6"/><rect x="%d" y="44" width="%d" height="352" rx="26" fill="url(#glass%s)"/></g>'
                '<text x="%d" y="86" font-size="25" font-weight="700" letter-spacing="4" fill="%s" font-family="Carlito">%s</text><rect x="%d" y="98" width="46" height="4" rx="2" fill="%s"/>') % (k, x, w, T['card'], col, x, w, k, x + 28, col, title, x + 28, col)
    o.append(panel(36, 392, 'ЭМОЦИИ', T['neg']))
    o.append(panel(512, 392, 'СИСТЕМА', T['pos']))
    # хаотичная линия слева
    pts = [(64, 270), (96, 214), (124, 296), (152, 188), (186, 300), (214, 226), (246, 330), (276, 200), (308, 288), (338, 246), (372, 318), (402, 262)]
    o.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" opacity=".9"/>' % (' '.join('%d,%d' % q for q in pts), T['neg']))
    for (x, y) in pts[1::3]: o.append('<circle cx="%d" cy="%d" r="6" fill="%s"/>' % (x, y, T['neg']))
    for (x, y, tx, w) in ((60, 126, 'FOMO', 110), (190, 126, 'ТИЛЬТ', 112), (112, 352, 'УСТАЛОСТЬ', 168), (292, 352, 'АЗАРТ', 116)):
        o.append('<g transform="translate(%d,%d)"><rect width="%d" height="38" rx="19" fill="%s" opacity=".16" stroke="%s" stroke-width="1.4"/><text x="%d" y="26" text-anchor="middle" font-size="21" font-weight="700" letter-spacing="1.5" fill="%s" font-family="Carlito">%s</text></g>' % (x, y, w, T['neg'], T['neg'], w // 2, T['neg'], tx))
    # ровная линия справа
    ups = [(544, 262), (588, 250), (632, 238), (676, 226), (720, 208), (764, 198), (808, 178), (852, 160)]
    o.append('<polygon points="%s 852,300 544,300" fill="url(#pos%s)" opacity=".5"/>' % (' '.join('%d,%d' % q for q in ups), k))
    o.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>' % (' '.join('%d,%d' % q for q in ups), T['pos']))
    o.append('<circle cx="852" cy="160" r="8" fill="%s"/>' % T['pos'])
    for i, tx in enumerate(('Сигнал под твой счёт', 'Риск настроен заранее', 'Журнал ведётся сам')):
        y = 318 + i * 24 - (0 if i == 0 else 0)
    rows = ('Сигнал под твой счёт', 'Риск настроен заранее', 'Журнал сам')
    for i, tx in enumerate(rows):
        x = (540, 540, 540)[i]; y = 316 + i * 26
        o.append('<g transform="translate(%d,%d)"><circle cx="11" cy="-7" r="11" fill="%s" opacity=".22"/><path d="M5.5 -7l4 4 7-8" fill="none" stroke="%s" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><text x="32" y="0" font-size="22" font-weight="700" fill="%s" font-family="Carlito">%s</text></g>' % (x, y, T['pos'], T['pos'], T['ink'], tx))
    # стрелка между панелями
    o.append('<g filter="url(#sh%s)"><circle cx="470" cy="220" r="36" fill="url(#gold%s)"/><path d="M455 220h30m-11 -12l12 12l-12 12" fill="none" stroke="#2a1d05" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></g>' % (k, k))
    return ''.join(o)


SCENES = {'gold': scene_gold, 'macro': scene_macro, 'crypto': scene_crypto, 'index': scene_index, 'mountain': scene_mountain,
          'risk': scene_risk, 'emotion': scene_emotion, 'club2': scene_club2, 'news': scene_news, 'fun': scene_fun, 'club': scene_club}

KEYS = [
    ('gold', ('золот', 'xau', 'gold', 'слиток')),
    ('crypto', ('биткоин', 'bitcoin', 'btc', 'крипт', 'эфир', 'eth')),
    ('macro', ('фрс', 'fed', 'ставк', 'инфляц', 'cpi', 'nfp', 'доллар', 'dxy', 'пауэлл', 'рецесс', 'банк', 'ecb', 'нефт', 'оpec')),
    ('index', ('индекс', 'nasdaq', 'nas100', 's&p', 'us500', 'us30', 'dax', 'ger40', 'акци', 'рост рынка')),
    ('risk', ('риск', 'процент', 'счёт', 'счет', 'минус', 'убыт', 'стоп', 'лот', 'депозит', 'просадк', 'risk', 'мани', 'управление', 'размер позиции', 'sl')),
    ('mountain', ('дисциплин', 'терпен', 'цель', 'мотив', 'путь', 'привычк', 'план', 'психолог', 'эмоци', 'вершин', 'успех')),
    ('club', ('клуб', 'club', 'vip', 'кабинет', 'доступ', 'подписк')),
]
CAT_DEFAULT = {'news': 'news', 'smart': 'risk', 'humor': 'fun', 'motiv': 'mountain', 'thought': 'mountain', 'story': 'mountain', 'club': 'club', 'clubq': 'club', 'poll': 'index', 'trade': 'index'}


def _club_var(kind, card):
    # клубные посты чередуют два варианта (кабинет+отсчёт / коллаж) по чётности дня
    if kind == 'club':
        import datetime
        return 'club2' if datetime.date.today().toordinal() % 2 else 'club'
    return kind


def pick_kind(cat, card):
    txt = ' '.join(str(card.get(x) or '') for x in ('title', 'sub')) + ' ' + ' '.join(map(str, card.get('chips') or [])) + ' ' + str(card.get('art_hint') or '')
    t = txt.lower()
    if cat == 'humor': return 'fun'
    if card.get('art') in SCENES: return card['art']
    if cat in ('club', 'clubq') and any(w in t for w in ('эмоци', 'fomo', 'тильт', 'отыгр', 'азарт')): return 'emotion'   # 20.12.2026: клубные посты про эмоции получают свою сцену
    for kind, ws in KEYS:
        if any(w in t for w in ws):
            return _club_var(kind, card)
    return _club_var(CAT_DEFAULT.get(cat, 'news'), card)


def _chips_for(kind, card, rnd):
    ch = [str(c) for c in (card.get('chips') or [])]
    pool = {'gold': ['4 120', 'выше'], 'macro': ['4,5%', '5,25%', 'умер.'], 'crypto': ['+3,1%', 'рост'], 'index': ['+1,2%', 'держим'],
            'mountain': ['+10%', '70%'], 'risk': ['1 : 2', '≤ 1%', '−5%'], 'news': ['важно', 'сильное'], 'fun': ['«как всегда»']}.get(kind, ['—', '—', '—'])
    out = (ch + pool + ['—', '—', '—'])[:3] if kind not in ('gold', 'crypto', 'index', 'mountain', 'news', 'fun') else (pool + ['—', '—'])[:3]
    return out


def art_svg(cat, card, T, seed='x', w=940, h=440):
    rnd = random.Random(seed); k = format(rnd.randrange(16 ** 4), '04x'); kind = pick_kind(cat, card)
    body = SCENES[kind](T, k, rnd, _chips_for(kind, card, rnd))
    return ('<svg viewBox="0 0 %d %d" width="%d" height="%d" xmlns="http://www.w3.org/2000/svg">%s<clipPath id="cl%s"><rect width="%d" height="%d" rx="22"/></clipPath><g clip-path="url(#cl%s)">%s</g></svg>' % (W, H, w, h, _defs(T, k), k, W, H, k, body)), kind
