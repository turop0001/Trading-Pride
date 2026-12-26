#!/usr/bin/env python3
"""GOLD5 (модуль GF советника PultPortfolio v1.56/v1.61_GOLD5) в Пульте: пять золотых моделей M1..M5 на XAUUSD.
Это точный порт правил советника (FVG на H4/H1, касание, слом/инверсия на M5/M15, сессии, стоп, тейк, BE),
который по свечам фида MT5 пересчитывает всю историю окна и отдаёт сделки: ожидающие (лимитка M1), открытые, закрытые.

Время внутри модуля — «серверное» (как у FTMO): UTC+2 зимой, Наружу всё отдаётся в UTC.
Свечи на вход: списки [t_utc, o, h, l, c] (как в фиде): m5 обязательно, h1 и d1 — если есть (иначе строятся из M5).
Ограничения порта: исполнение по M5-свечам (внутри свечи при одновременном касании стопа и тейка считается стоп),
вход «по рынку» — по цене открытия следующей M5-свечи; спред не учитывается."""
import bisect

PROFILES = {'funded': 1.0, 'challenge': 2.0, 'personal': 4.5}   # масштаб риска: Funded ×1, Челлендж ×2, Личный ×4,5
BASE_RISK = {1: 0.40, 2: 0.30, 3: 0.75, 4: 0.50, 5: 0.35}       # % депозита при ×1
TP_OVER = {1: 4.0, 4: 3.0}                                      # Gf_TP1 / Gf_TP4
MAXSTOP = {1: 0.5, 5: 0.5}                                      # Gf_MaxStop15, ATR(D1)
CLOSE_SRV_MIN = 1375                                            # 22:55 сервера
TAG = {1: 'M1', 2: 'M2', 3: 'M3', 4: 'M4', 5: 'M5'}
NAMES = {1: 'H4 · касание · лимитка', 2: 'H4 · слом M5 · BE +1R', 3: 'H4 · только шорт · слом M5',
         4: 'H1 · инверсия M15 · Нью-Йорк', 5: 'H4 · инверсия M5 · BE +1R'}


# ---------------------------------------------------------------- время
def _dow(t):                      # 0 = воскресенье
    return (t // 86400 + 4) % 7


def _ymd(t):
    import datetime as dt
    d = dt.datetime.utcfromtimestamp(t)
    return d.year, d.month, d.day


def _mk(y, m, d, h):
    import calendar
    return calendar.timegm((y, m, d, h, 0, 0))


def _nth_sun(y, m, n):
    first = _dow(_mk(y, m, 1, 0))
    return 1 + (7 - first) % 7 + 7 * (n - 1)


def _last_sun(y, m):
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    t = _mk(ny, nm, 1, 0) - 86400
    _, _, d = _ymd(t)
    return d - _dow(t)


def us_dst(u):
    y = _ymd(u)[0]
    return _mk(y, 3, _nth_sun(y, 3, 2), 7) <= u < _mk(y, 11, _nth_sun(y, 11, 1), 6)


def eu_dst(u):
    y = _ymd(u)[0]
    return _mk(y, 3, _last_sun(y, 3), 1) <= u < _mk(y, 10, _last_sun(y, 10), 1)


def utc_of(srv):                  # как gfUtcOf
    u = srv - 7200
    if us_dst(u - 3600):
        u = srv - 10800
    return u


def srv_of(utc):                  # обратное
    return utc + (10800 if us_dst(utc) else 7200)


def ny_min(srv):
    u = utc_of(srv)
    l = u - (4 if us_dst(u) else 5) * 3600
    return (l % 86400) // 60


def ld_min(srv):
    u = utc_of(srv)
    l = u + (3600 if eu_dst(u) else 0)
    return (l % 86400) // 60


def srv_min(srv):
    return (srv % 86400) // 60


def in_sess(sess, srv):
    ny, ld = ny_min(srv), ld_min(srv)
    if sess == 1: return 480 <= ld < 660
    if sess == 2: return 420 <= ld < 960
    if sess == 3: return 570 <= ny < 630
    if sess == 4: return 480 <= ny < 720
    if sess == 5: return ld >= 480 and 120 <= ny < 720
    return ny < 990 or ny >= 1080


# ---------------------------------------------------------------- свечи
class Bars:
    """Свечи одного таймфрейма в серверном времени + ATR(14, Уайлдер) и ордерфлоу на закрытии каждой свечи."""
    def __init__(self, rows):
        rows = sorted(rows, key=lambda r: r[0])
        self.t = [r[0] for r in rows]; self.o = [r[1] for r in rows]
        self.h = [r[2] for r in rows]; self.l = [r[3] for r in rows]; self.c = [r[4] for r in rows]
        n = len(self.t)
        a = 0.0; self.atr = []
        for i in range(n):
            if i == 0:
                a = self.h[0] - self.l[0]
            else:
                tr = max(self.h[i] - self.l[i], abs(self.h[i] - self.c[i - 1]), abs(self.l[i] - self.c[i - 1]))
                a += (tr - a) / 14.0
            self.atr.append(a)
        # ордерфлоу: пробой последнего фрактала 2/2 закрытием
        self.of = []
        fh = fl = 0.0; hh = hl = False; s = 0
        for i in range(n):
            j = i - 2
            if j >= 2 and self.h[j] > max(self.h[j - 1], self.h[j - 2], self.h[j + 1], self.h[j + 2]):
                fh = self.h[j]; hh = True
            if j >= 2 and self.l[j] < min(self.l[j - 1], self.l[j - 2], self.l[j + 1], self.l[j + 2]):
                fl = self.l[j]; hl = True
            if hh and self.c[i] > fh: s = 1
            if hl and self.c[i] < fl: s = -1
            self.of.append(s)


def agg(m5, sec):
    """Свечи более крупного ТФ из M5 (серверное время, выравнивание от 00:00)."""
    out = []; cur = None
    for t, o, h, l, c in m5:
        b = t - t % sec
        if cur is None or cur[0] != b:
            if cur: out.append(cur)
            cur = [b, o, h, l, c]
        else:
            cur[2] = max(cur[2], h); cur[3] = min(cur[3], l); cur[4] = c
    if cur: out.append(cur)
    return out


def agg_rows(rows, sec):
    out = []; cur = None
    for t, o, h, l, c in rows:
        b = t - t % sec
        if cur is None or cur[0] != b:
            if cur: out.append(cur)
            cur = [b, o, h, l, c]
        else:
            cur[2] = max(cur[2], h); cur[3] = min(cur[3], l); cur[4] = c
    if cur: out.append(cur)
    return out


# ---------------------------------------------------------------- модели
PRESET = {  # tf, ltf, trig, stop, dir, size, sess, tp, be
    1: dict(tf=14400, ltf=300, trig=0, stop=0, dir=0, size=0.6, sess=2, tp=3.0, be=0.0),
    2: dict(tf=14400, ltf=300, trig=1, stop=0, dir=0, size=0.3, sess=5, tp=2.0, be=1.0),
    3: dict(tf=14400, ltf=300, trig=1, stop=0, dir=3, size=0.0, sess=2, tp=1.0, be=0.0),
    4: dict(tf=3600, ltf=900, trig=2, stop=1, dir=4, size=0.3, sess=4, tp=1.0, be=0.0),
    5: dict(tf=14400, ltf=300, trig=2, stop=0, dir=4, size=0.3, sess=5, tp=3.0, be=1.0),
}


def _preset(m):
    P = dict(PRESET[m])
    if m in TP_OVER: P['tp'] = TP_OVER[m]
    P['life'] = 30 if P['tf'] == 14400 else 48
    P['win'] = 12 if P['ltf'] == 900 else 24
    return P


def simulate(m5_utc, h1_utc=None, d1_utc=None, now_utc=None, models=(1, 2, 3, 4, 5)):
    """Пересчёт всех пяти моделей по свечам. Возвращает список сделок (dict), времена — UTC."""
    m5 = [[srv_of(r[0]), r[1], r[2], r[3], r[4]] for r in m5_utc]
    m5.sort(key=lambda r: r[0])
    if now_utc is not None:
        lim = srv_of(now_utc)
        m5 = [r for r in m5 if r[0] + 300 <= lim]
    return _simulate_srv(m5, [[srv_of(r[0]), *r[1:]] for r in h1_utc] if h1_utc else None,
                         [[srv_of(r[0]), *r[1:]] for r in d1_utc] if d1_utc else None, models)


def simulate_srv(m5, h1=None, d1=None, models=(1, 2, 3, 4, 5)):
    """То же, но свечи уже в серверном времени (для проверки на выгрузке из MT5)."""
    return _simulate_srv(sorted(m5, key=lambda r: r[0]), h1, d1, models)


def _simulate_srv(m5, h1, d1, models):
    del _EV[:]
    if len(m5) < 50:
        return []
    h1rows = h1 if h1 else agg(m5, 3600)
    # H1 из фида берём только до начала M5-истории не нужно: фид согласован по брокеру
    H = {3600: Bars(h1rows), 14400: Bars(agg_rows(h1rows, 14400))}
    D1 = Bars(d1 if d1 else agg(m5, 86400))
    M15 = agg(m5, 900)
    m15t = [r[0] for r in M15]
    m5t = [r[0] for r in m5]
    trades = []
    for m in models:
        trades += _run_model(m, m5, m5t, M15, m15t, H, D1)
    trades.sort(key=lambda x: (x['t_sig'], x['model']))
    return trades


def _atr_d1(D1, srv):
    day = srv - srv % 86400
    j = bisect.bisect_left(D1.t, day) - 1
    return D1.atr[j] if j >= 0 else 0.0


_EV = []                  # 17.12.2026: события FVG для уведомлений (появление зоны / касание), заполняется при simulate


def _run_model(m, m5, m5t, M15, m15t, H, D1):
    P = _preset(m)
    risk0 = BASE_RISK[m]
    maxstop = MAXSTOP.get(m, 0.0)
    HT = H[P['tf']]
    ltf_rows = m5 if P['ltf'] == 300 else M15
    ltf_t = m5t if P['ltf'] == 300 else m15t
    ltf_sec = P['ltf']
    fv = []                 # FVG-ы: dict
    out = []                # сделки
    pos = None              # открытая позиция
    last_h = None; last_l = None
    n = len(m5)

    def risk_ok(e, sl, atr):
        r = abs(e - sl)
        if maxstop > 0:
            aD = _atr_d1(D1, cur_t[0])
            if aD > 0 and r > maxstop * aD: return False
        return r >= 0.15 * atr and r >= 0.0004 * e and r <= 3.0 * atr

    def dir_ok(d, of):
        if P['dir'] == 2: return d == 1
        if P['dir'] == 3: return d == -1
        if P['dir'] == 4: return of == d
        return True

    cur_t = [0]

    def new_trade(f, d, e, sl, tp, t_sig, kind):
        return dict(model=m, tag=TAG[m], d=d, id='%d-%d-%d' % (m, f['tStart'], d), t_sig=t_sig, kind=kind,
                    entry=e, sl=sl, sl0=sl, tp=tp, R=abs(e - sl), risk=risk0, fvg=(f['bot'], f['top']),
                    tStart=f['tStart'], status='pending' if kind == 'limit' else 'open', t_entry=None,
                    t_be=None, t_exit=None, exit_px=None, exit_kind=None, res_R=None, be=P['be'], tp_R=P['tp'])

    for i in range(1, n + 1):
        T = m5t[i] if i < n else m5t[n - 1] + 300
        cur_t[0] = T
        px_open = m5[i][1] if i < n else m5[n - 1][4]
        # --- ScanHtf (новая свеча старшего ТФ)
        hb = T - T % P['tf']
        hprev = (m5t[i - 1] - m5t[i - 1] % P['tf'])
        if hb != hprev:
            j = bisect.bisect_left(HT.t, hb)       # свечи 0..j-1 закрыты
            if j >= 3:
                r0 = (HT.o[j - 3], HT.h[j - 3], HT.l[j - 3], HT.c[j - 3])
                r1 = (HT.o[j - 2], HT.h[j - 2], HT.l[j - 2], HT.c[j - 2])
                r2 = (HT.o[j - 1], HT.h[j - 1], HT.l[j - 1], HT.c[j - 1])
                tt2 = HT.t[j - 1]
                atr = HT.atr[j - 1]; of = HT.of[j - 1]
                if atr > 0:
                    for d in (1, -1):
                        if d == 1 and r2[2] > r0[1]:
                            bot, top, ext = r0[1], r2[2], min(r0[2], r1[2])
                        elif d == -1 and r2[1] < r0[2]:
                            bot, top, ext = r2[1], r0[2], max(r0[1], r1[1])
                        else:
                            continue
                        size = (top - bot) / atr
                        if size < P['size']: continue
                        if P['dir'] == 2 and d != 1: continue
                        if P['dir'] == 3 and d != -1: continue
                        if P['dir'] == 4 and of != d: continue
                        ts = tt2 + P['tf']
                        e = tt2 + (P['life'] + 1) * P['tf']
                        x = ts
                        while x < e:
                            if _dow(x) == 6: e += 2 * 86400
                            x += 86400
                        fv.append(dict(d=d, bot=bot, top=top, ext=ext, atr=atr, size=size, of=of, tStart=ts, tEnd=e,
                                       k0=0, st=0, ord=None))
                        if m != 1:
                            _EV.append(dict(kind='fvg', model=m, tag=TAG[m], d=d, tf=P['tf'], bot=bot, top=top, t=ts,
                                            zid='%d-%d-%d' % (P['tf'], ts, d)))
        # --- OnM5: касание по последней закрытой M5 свече
        b = m5[i - 1]
        for f in fv:
            if f['st'] != 0: continue
            if b[0] < f['tStart']: continue
            if b[0] >= f['tEnd']:
                f['st'] = 2; _del_ord(f, out); continue
            prox = f['top'] if f['d'] == 1 else f['bot']
            touch = (b[3] <= prox) if f['d'] == 1 else (b[2] >= prox)
            if not touch: continue
            if P['trig'] == 0:
                _del_ord(f, out); f['st'] = 2; continue
            f['st'] = 1; f['k0'] = b[0] - b[0] % ltf_sec
            _EV.append(dict(kind='touch', model=m, tag=TAG[m], d=f['d'], tf=P['tf'], bot=f['bot'], top=f['top'], t=b[0] + 300,
                            zid='%d-%d-%d' % (P['tf'], f['tStart'], f['d'])))
        # --- OnLtf: подтверждение на младшем ТФ (при новой свече младшего ТФ)
        lb = T - T % ltf_sec
        lprev = m5t[i - 1] - m5t[i - 1] % ltf_sec
        if P['trig'] != 0 and lb != lprev:
            for f in fv:
                if f['st'] != 1: continue
                a = bisect.bisect_left(ltf_t, f['k0'] - 10 * ltf_sec)
                z = bisect.bisect_left(ltf_t, T)       # бары со временем < T
                r = ltf_rows[a:z]
                if len(r) < 3: continue
                k = len(r) - 1
                if r[k][0] + ltf_sec > T: k -= 1
                k0 = -1
                for q in range(0, k + 1):
                    if r[q][0] == f['k0']: k0 = q; break
                if k0 < 0: f['st'] = 2; continue
                d = f['d']; dist = f['bot'] if d == 1 else f['top']
                ex = 1e18 if d == 1 else -1e18; dead = False; trig = -1
                for q in range(k0, k + 1):
                    ex = min(ex, r[q][3]) if d == 1 else max(ex, r[q][2])
                    if q > k0 + P['win']: dead = True; break
                    if (d == 1 and r[q][4] < dist) or (d == -1 and r[q][4] > dist): dead = True; break
                    if q == k0: continue
                    if q < k: continue
                    ok = False
                    if P['trig'] == 1:
                        ref = 0; has = False
                        for mm in range(q - 3, max(k0 - 7, 1), -1):
                            if mm + 2 > q - 1 or mm - 2 < 0: continue
                            if d == 1 and r[mm][2] > r[mm - 1][2] and r[mm][2] > r[mm - 2][2] and r[mm][2] > r[mm + 1][2] and r[mm][2] > r[mm + 2][2]:
                                ref = r[mm][2]; has = True; break
                            if d == -1 and r[mm][3] < r[mm - 1][3] and r[mm][3] < r[mm - 2][3] and r[mm][3] < r[mm + 1][3] and r[mm][3] < r[mm + 2][3]:
                                ref = r[mm][3]; has = True; break
                        if not has and q >= k0 + 2:
                            ref = r[k0][2] if d == 1 else r[k0][3]
                            for mm in range(k0, q):
                                ref = max(ref, r[mm][2]) if d == 1 else min(ref, r[mm][3])
                            has = True
                        if has: ok = r[q][4] > ref if d == 1 else r[q][4] < ref
                    elif P['trig'] == 2:
                        for mm in range(q - 1, max(k0 - 7, 2) - 1, -1):
                            if d == 1 and r[mm][2] < r[mm - 2][3]:
                                ok = r[q][4] > r[mm - 2][3]; break
                            if d == -1 and r[mm][3] > r[mm - 2][2]:
                                ok = r[q][4] < r[mm - 2][2]; break
                    if ok: trig = q
                if dead: f['st'] = 2; continue
                if trig < 0: continue
                f['st'] = 2
                sessT = r[trig][0] + ltf_sec - 300
                if not in_sess(P['sess'], sessT) or srv_min(sessT) >= CLOSE_SRV_MIN - 5: continue
                if pos is not None: continue
                if not dir_ok(d, f['of']): continue
                e = px_open
                sl = (f['bot'] - 0.1 * f['atr'] if d == 1 else f['top'] + 0.1 * f['atr']) if P['stop'] == 0 \
                    else (ex - 0.05 * f['atr'] if d == 1 else ex + 0.05 * f['atr'])
                if (e - sl) * d <= 0 or not risk_ok(e, sl, f['atr']): continue
                tp = e + d * P['tp'] * abs(e - sl)
                tr = new_trade(f, d, e, sl, tp, T, 'market')
                tr['t_entry'] = T; tr['fvg_ext'] = ex
                out.append(tr); pos = tr
        # --- ManageLimits (только M1)
        if P['trig'] == 0:
            for f in fv:
                if f['st'] != 0: continue
                want = pos is None and f['tStart'] <= T < f['tEnd'] and in_sess(P['sess'], T) and dir_ok(f['d'], f['of'])
                if not want:
                    _del_ord(f, out); continue
                if f['ord'] is not None: continue
                d = f['d']
                e = f['top'] if d == 1 else f['bot']
                sl = (f['bot'] - 0.1 * f['atr'] if d == 1 else f['top'] + 0.1 * f['atr']) if P['stop'] == 0 \
                    else (f['ext'] - 0.1 * f['atr'] if d == 1 else f['ext'] + 0.1 * f['atr'])
                if not risk_ok(e, sl, f['atr']): f['st'] = 2; continue
                tp = e + d * P['tp'] * abs(e - sl)
                if d == 1 and e >= px_open: continue
                if d == -1 and e <= px_open: continue
                tr = new_trade(f, d, e, sl, tp, T, 'limit')
                out.append(tr); f['ord'] = tr
        # --- Manage: закрытие по времени и «вчерашние» позиции
        close_all = srv_min(T) >= CLOSE_SRV_MIN
        if pos is not None:
            older = (pos['t_entry'] - pos['t_entry'] % 86400) != (T - T % 86400)
            if close_all or older:
                _close(pos, T, px_open, 'TIME'); pos = None
        if close_all:
            for f in fv: _del_ord(f, out)
        if i >= n:
            break
        # --- внутри свечи i: заполнение лимиток, стоп/тейк/BE
        bo, bh, bl, bc = m5[i][1], m5[i][2], m5[i][3], m5[i][4]
        if pos is None:
            for f in fv:
                tr = f['ord']
                if tr is None or tr['status'] != 'pending': continue
                d = tr['d']
                if (d == 1 and bl <= tr['entry']) or (d == -1 and bh >= tr['entry']):
                    tr['status'] = 'open'; tr['t_entry'] = T
                    pos = tr
                    for g in fv:
                        if g is not f: _del_ord(g, out)
                    break
        if pos is not None:
            d = pos['d']
            hit_sl = (bl <= pos['sl']) if d == 1 else (bh >= pos['sl'])
            hit_tp = (bh >= pos['tp']) if d == 1 else (bl <= pos['tp'])
            if hit_sl:
                _close(pos, T + 300, pos['sl'], 'BE' if pos['t_be'] else 'SL'); pos = None
            elif hit_tp:
                _close(pos, T + 300, pos['tp'], 'TP'); pos = None
            elif pos['be'] > 0 and not pos['t_be']:
                trg = pos['entry'] + d * pos['be'] * pos['R']
                if (d == 1 and bh >= trg) or (d == -1 and bl <= trg):
                    pos['t_be'] = T + 300; pos['sl'] = pos['entry']
    return [x for x in out if x['status'] != 'cancelled']


def _del_ord(f, out):
    tr = f.get('ord')
    if tr is not None and tr['status'] == 'pending':
        tr['status'] = 'cancelled'
    f['ord'] = None


def _close(tr, t, px, kind):
    tr['status'] = 'closed'; tr['t_exit'] = t; tr['exit_px'] = px; tr['exit_kind'] = kind
    tr['res_R'] = (px - tr['entry']) * tr['d'] / tr['R'] if tr['R'] else 0.0
    if kind == 'BE':
        tr['res_R'] = 0.0


def to_utc(trs):
    """Времена сделок -> UTC (для фида/сайта/Telegram)."""
    res = []
    for x in trs:
        y = dict(x)
        for k in ('t_sig', 't_entry', 't_be', 't_exit', 'tStart'):
            if y.get(k): y[k] = utc_of(y[k])
        res.append(y)
    return res


def run(feed, now_ts, keep_h=120):
    """Точка входа Пульта: feed['syms']['XAUUSD'] = {'M5','H1','D1'}. Возвращает состояние GOLD5 для карточек и уведомлений."""
    g = ((feed or {}).get('syms') or {}).get('XAUUSD') or {}
    m5, h1, d1 = g.get('M5') or [], g.get('H1') or [], g.get('D1') or []
    if len(m5) < 300 or len(h1) < 100:
        return dict(ok=False, why='мало свечей XAUUSD в фиде', trades=[])
    trs = to_utc(simulate(m5, h1, d1 if len(d1) >= 20 else None, now_ts))
    lim = now_ts - keep_h * 3600
    out = []
    for x in trs:
        if x['status'] in ('open', 'pending') or (x.get('t_exit') or x['t_sig']) >= lim:
            y = dict(x); y['fvg'] = list(y['fvg'])
            out.append(y)
    price = m5[-1][4]
    evs = [dict(e, t=utc_of(e['t'])) for e in _EV]
    return dict(ok=True, price=price, price_t=m5[-1][0] + 300, trades=out, events=evs,
                open=[x for x in out if x['status'] == 'open'], pending=[x for x in out if x['status'] == 'pending'],
                closed=[x for x in out if x['status'] == 'closed'][-30:])
