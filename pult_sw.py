#!/usr/bin/env python3
"""Пульт: модули SMT (NAS100 против US30) и WAVE (золото, третья волна H4) — 24.12.2026.

Точная копия правил модулей советника PultPortfolio_v1_61_GOLD5_SMT_WAVE (набор Funded_GOLD5_SMT_WAVE_v1.61_C0.5):
  SMT:  одна сделка в день, сигнал на закрытой M5 с 16:30 до 19:00 сервера, тейк 4R, риск 0,30%, закрытие 22:55 (пятница 21:00);
  WAVE: сигнал на закрытой H4, вход на открытии следующей H4, тейк 3R, риск 0,50%, держим до 5 суток, на выходные не оставляем.
Только счета Funded (Челлендж — нет, личный — после тестов). В короткие и закрытые дни США SMT не торгует.
Данные — свечи фида MT5 (время UTC, [t, o, h, l, c]); время сервера = Нью-Йорк + 7 ч. run(feed, now_ts, mem) → состояние и события."""
import datetime as dt
import math

from pult_gf import srv_of, utc_of

SMT = dict(RISK_PCT=0.30, RR=4.0, OPEN=990, LAST=1140, CLOSE=1375, FRI=1260, WAIT=18, MIN=0.8, MAX=8.0, BUF=0.1, EMA=200)
WAVE = dict(RISK_PCT=0.50, RR=3.0, ZIG=1.5, RMIN=0.38, RMAX=0.79, PAD=0.2, MIN=0.3, MAX=6.0, MA=50, HOLD=7200, FRI=1260)
# EMA200 на H4 сходится дольше, чем глубина фида (40 дней): опорное значение посчитано по полной истории, дальше ведётся в памяти состояния
EMA_ANCHOR = {'t': 1797624000, 'v': 27156.4}
DEPOSITS = (10000, 25000, 50000, 100000)


def lots(deposit, dist, risk_pct, pv, step=0.01):
    """Как в советнике: меньше минимального лота — берём 0,01, пока риск не больше 1,6 нормы, иначе вход пропускаем (0)."""
    if dist <= 0:
        return 0.0
    money, per = deposit * risk_pct / 100.0, dist * pv
    v = math.floor(money / per / step + 1e-9) * step
    if v < step:
        v = step if step * per <= money * 1.6 else 0.0
    return round(v, 2)


def hol(day):
    """0 — обычный день, 1 — короткий, 2 — биржа США закрыта. day — datetime.date (как HOL::Kind в советнике)."""
    y, m, d, w = day.year, day.month, day.day, day.isoweekday()
    if (m, d) in ((12, 25), (1, 1)) or (w == 1 and (m, d) in ((12, 26), (1, 2))) or (w == 5 and (m, d) == (12, 24)):
        return 2
    if w == 5 and m in (3, 4):
        a, b, c = y % 19, y // 100, y % 100
        h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
        l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
        k = (a + 11 * h + 22 * l) // 451
        easter = dt.date(y, (h + l - 7 * k + 114) // 31, (h + l - 7 * k + 114) % 31 + 1)
        if day == easter - dt.timedelta(days=2):
            return 2
    if m == 12 and d in (24, 31):
        return 1
    if w == 1 and ((m in (1, 2) and 15 <= d <= 21) or (m == 5 and d >= 25) or (m == 9 and d <= 7)):
        return 1
    if m == 11 and ((w == 4 and 22 <= d <= 28) or (w == 5 and 23 <= d <= 29)):
        return 1
    if m == 7 and (d in (3, 4) or (w == 1 and d == 5)):
        return 1
    if m == 6 and (d == 19 or (w == 1 and d == 20) or (w == 5 and d == 18)):
        return 1
    return 0


def _date(srv):
    return dt.datetime.utcfromtimestamp(srv).date()


def _min(srv):
    return srv % 86400 // 60


def _h4(h1):
    """H1 (UTC) → H4 по времени сервера: [srv_open, o, h, l, c]."""
    out = []
    for t, o, h, l, c in (b[:5] for b in h1):
        k = srv_of(t) // 14400 * 14400
        if out and out[-1][0] == k:
            q = out[-1]; q[2] = max(q[2], h); q[3] = min(q[3], l); q[4] = c
        else:
            out.append([k, o, h, l, c])
    return out



# ------------------------------------------------------------------ SMT
def _ema_line(h4, now_srv, mem):
    """EMA200 закрытых H4: {srv_open: (close, ema)} и новая опора для памяти."""
    k = 2.0 / (SMT['EMA'] + 1)
    bars = [b for b in h4 if b[0] + 14400 <= now_srv]
    anc = None
    for a in (mem or {}, EMA_ANCHOR):
        if a.get('v') and any(b[0] == a['t'] for b in bars):
            anc = a; break
    out = {}
    if anc:
        e = anc['v']
        for b in bars:
            if b[0] > anc['t']:
                e = e * (1 - k) + b[4] * k
            if b[0] >= anc['t']:
                out[b[0]] = (b[4], e)
    else:                                     # опора ушла из окна (долгий простой): нормированная EMA по тому, что есть
        num = den = 0.0
        for b in bars:
            num = num * (1 - k) + b[4]; den = den * (1 - k) + 1
            out[b[0]] = (b[4], num / den)
    keys = sorted(out)
    nm = None
    if keys:
        kk = keys[max(0, len(keys) - 60)]     # опора 60 свечей назад: переживёт простой до месяца
        nm = {'t': kk, 'v': out[kk][1]}
    return out, nm


def _smt_day(x, y, day, prev, ema, now_srv):
    """Один торговый день. x, y — M5 NAS100 и US30 со временем сервера. Возвращает словарь состояния."""
    d0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
    p0 = int(dt.datetime(prev.year, prev.month, prev.day, tzinfo=dt.timezone.utc).timestamp())
    out = dict(day=day.isoformat(), state='wait')
    if hol(day) > 0:
        out['state'] = 'holiday'; return out

    def rng(z, a, b):
        q = [c for c in z if a <= c[0] < b]
        return (max(c[2] for c in q), min(c[3] for c in q)) if len(q) >= 20 else None
    zones = ((p0 + 3600, p0 + 1375 * 60), (d0 + 3600, d0 + 600 * 60), (d0 + 600 * 60, d0 + 990 * 60))
    if now_srv < d0 + 990 * 60:
        return out
    LX, LY = [rng(x, *z) for z in zones], [rng(y, *z) for z in zones]
    if None in LX or None in LY:
        out['state'] = 'no_data'; return out
    i0 = next((i for i, b in enumerate(x) if b[0] >= d0 + 990 * 60), None)
    if i0 is None or i0 < 20:
        return out
    ym = {b[0]: b for b in y}
    atr = w = 0.0
    arm = {1: -1, -1: -1}
    xh = yh = -1e18; xl = yl = 1e18
    has_y = False
    pos = None
    for i in range(1, len(x)):
        t = max(x[i][2], x[i - 1][4]) - min(x[i][3], x[i - 1][4])
        atr = atr * 13 / 14 + t; w = w * 13 / 14 + 1
        if i < i0:
            continue
        b = x[i]
        if _date(b[0]) != day:
            break
        cl = SMT['FRI'] if day.isoweekday() == 5 else SMT['CLOSE']
        if pos is not None:                                   # сопровождение: стоп проверяется первым
            s = 1 if pos['side'] == 'long' else -1
            if _min(b[0]) >= cl:
                ex, res = b[1], 'TIME'
            elif (b[3] <= pos['sl'] if s > 0 else b[2] >= pos['sl']):
                ex, res = pos['sl'], 'SL'
            elif (b[2] >= pos['tp'] if s > 0 else b[3] <= pos['tp']):
                ex, res = pos['tp'], 'TP'
            else:
                continue
            out['closed'] = dict(pos, res=res, exit=ex, t_exit=utc_of(b[0]), r=round(s * (ex - pos['entry']) / pos['R'], 2))
            out['state'] = 'done'; return out
        if _min(b[0]) >= SMT['LAST']:
            break
        if b[0] + 300 > now_srv:                              # свеча ещё не закрыта
            break
        A = atr / w
        xh, xl = max(xh, b[2]), min(xl, b[3])
        yb = ym.get(b[0])
        if yb:
            yh, yl = max(yh, yb[2]), min(yl, yb[3]); has_y = True
        if not has_y:
            continue
        e4 = [v for k, v in ema.items() if k + 14400 <= b[0] + 300]
        tr4 = 0 if not e4 else (1 if e4[-1][0] > e4[-1][1] else -1 if e4[-1][0] < e4[-1][1] else 0)
        for d in (1, -1):
            if arm[d] < 0:
                for k in range(3):
                    if (yl < LY[k][1] and not xl < LX[k][1]) if d > 0 else (yh > LY[k][0] and not xh > LX[k][0]):
                        arm[d] = i
                        if d == tr4 and 'arm' not in out:
                            out['arm'] = dict(side='long' if d > 0 else 'short', t=utc_of(b[0]) + 300,
                                              t_end=min(utc_of(b[0]) + 300 * (SMT['WAIT'] + 1), utc_of(d0 + SMT['LAST'] * 60)))
                        break
            if arm[d] < 0 or i < arm[d] + 1 or i - arm[d] > SMT['WAIT'] or pos is not None:
                continue
            j0 = max(i0 - 6, arm[d] - 6)
            e = j0
            for j in range(j0 + 1, i + 1):
                if (x[j][3] < x[e][3]) if d > 0 else (x[j][2] > x[e][2]):
                    e = j
            lv = max(x[j][2] for j in range(e - 6, e)) if d > 0 else min(x[j][3] for j in range(e - 6, e))
            if not (b[4] > lv if d > 0 else b[4] < lv) or d != tr4:
                continue
            nx = x[i + 1] if i + 1 < len(x) else None
            p = nx[1] if nx else b[4]
            sl = (x[e][3] if d > 0 else x[e][2]) - d * SMT['BUF'] * A
            R = abs(p - sl)
            if R <= SMT['MIN'] * A or R >= SMT['MAX'] * A:
                arm[d] = -1; continue
            pos = dict(side='long' if d > 0 else 'short', entry=round(p, 2), sl=round(sl, 2), R=R, t=utc_of(b[0]) + 300,
                       tp=round(p + d * SMT['RR'] * R, 2), t_end=utc_of(d0 + cl * 60))
            pos['lots'] = {str(q): lots(q, R, SMT['RISK_PCT'], 1.0) for q in DEPOSITS}
            break
    if pos is not None:
        s = 1 if pos['side'] == 'long' else -1
        out['state'] = 'pos'
        out['pos'] = dict(pos, r_now=round(s * (x[-1][4] - pos['entry']) / pos['R'], 2))
    elif now_srv >= d0 + SMT['LAST'] * 60 + 300:
        out['state'] = 'none'
    else:
        out['state'] = 'armed' if out.get('arm') and now_srv < srv_of(out['arm']['t_end']) else 'window'
    return out


def smt_run(feed, now_ts, mem=None):
    g = (feed or {}).get('syms') or {}
    nq, dj = g.get('NAS100') or {}, g.get('US30') or {}
    if len(nq.get('M5') or []) < 300 or len(dj.get('M5') or []) < 300 or len(nq.get('H1') or []) < 300:
        return {'ok': False, 'why': 'мало свечей'}, mem
    now_srv = srv_of(now_ts)
    x = [[srv_of(b[0])] + list(b[1:5]) for b in nq['M5']]
    y = [[srv_of(b[0])] + list(b[1:5]) for b in dj['M5']]
    ema, nmem = _ema_line(_h4(nq['H1']), now_srv, mem)
    cnt = {}
    for b in x:
        cnt[_date(b[0])] = cnt.get(_date(b[0]), 0) + 1
    days = sorted(k for k, n in cnt.items() if k.isoweekday() < 6)
    full = [k for k in days if cnt[k] > 60]
    res = []
    for d in days[-6:]:
        pr = [k for k in full if k < d]
        if pr:
            res.append(_smt_day(x, y, d, pr[-1], ema, now_srv))
    today = res[-1] if res and res[-1]['day'] == _date(now_srv).isoformat() else None
    return {'ok': True, 'upd': now_ts, 'today': today, 'closed': [r['closed'] for r in res if 'closed' in r], 'days': res[-4:]}, nmem


# ------------------------------------------------------------------ WAVE
def _weekend(srv):
    d = _date(srv); w = d.isoweekday()
    if w == 5 or (w == 4 and hol(d + dt.timedelta(days=1)) == 2):
        return _min(srv) >= (1170 if hol(d) > 0 else WAVE['FRI'])
    return False


def wave_signals(h4, d1, now_srv):
    """Сигналы на закрытых H4: список dict(t — открытие следующей H4 (сервер), d, sl, atr, w1, w2)."""
    r = [b for b in h4 if b[0] + 14400 <= now_srv]
    if len(r) < 60:
        return []
    days = [(_date(srv_of(b[0]) if b[0] % 86400 else b[0]), b[4]) for b in d1]
    days = [q for q in days if q[0].isoweekday() < 6]
    out = []; pv = [0.0] * 4; cnt = 0; dr = 1; ei = 0; ex = r[0][2]; atr = r[0][2] - r[0][3]
    for i in range(1, len(r)):
        t = max(r[i][2], r[i - 1][4]) - min(r[i][3], r[i - 1][4])
        atr += (t - atr) / min(i + 1, 14)
        turn = False
        if dr > 0:
            if r[i][2] > ex: ex, ei = r[i][2], i
            else: turn = ex - r[i][4] > WAVE['ZIG'] * atr
        else:
            if r[i][3] < ex: ex, ei = r[i][3], i
            else: turn = r[i][4] - ex > WAVE['ZIG'] * atr
        if not turn:
            continue
        pv = pv[1:] + [ex]; cnt += 1; d = -dr; dr = d
        q = ei
        for j in range(ei, i + 1):
            if (r[j][2] > r[q][2]) if dr > 0 else (r[j][3] < r[q][3]):
                q = j
        ei = q; ex = r[q][2] if dr > 0 else r[q][3]
        if cnt < 6:
            continue
        w1, w2 = (pv[2] - pv[1]) * d, (pv[2] - pv[3]) * d
        if w1 <= 0 or not WAVE['RMIN'] * w1 <= w2 <= WAVE['RMAX'] * w1 or (pv[2] - pv[0]) * d <= 0:
            continue
        dd = [c for k, c in days if k < _date(r[i][0])][-WAVE['MA']:]
        if len(dd) < WAVE['MA'] or (r[i][4] - sum(dd) / len(dd)) * d <= 0:
            continue
        out.append(dict(t=r[i][0] + 14400, d=d, sl=pv[3] - d * WAVE['PAD'] * atr, atr=atr))
    return out


def wave_run(feed, now_ts):
    g = ((feed or {}).get('syms') or {}).get('XAUUSD') or {}
    h1, m5, d1 = g.get('H1') or [], g.get('M5') or [], g.get('D1') or []
    if len(h1) < 300 or len(m5) < 100 or len(d1) < 51:
        return {'ok': False, 'why': 'мало свечей'}
    now_srv = srv_of(now_ts)
    sig = wave_signals(_h4(h1), d1, now_srv)
    walk = [[srv_of(b[0])] + list(b[1:5]) for b in [q for q in h1 if q[0] + 3600 <= m5[0][0]] + m5]
    by = {q['t'] - 14400: q for q in sig}
    pos = None; closed = []; last = None
    for b in walk:
        t, o, h, l, c = b
        if pos is not None:
            s = 1 if pos['side'] == 'long' else -1
            wk = (t // 86400 + 3) // 7 != (pos['srv'] // 86400 + 3) // 7
            if t - pos['srv'] >= WAVE['HOLD'] * 60 or wk or _weekend(t):
                ex, res = o, 'TIME' if t - pos['srv'] >= WAVE['HOLD'] * 60 else 'WEEK'
            elif (l <= pos['sl'] if s > 0 else h >= pos['sl']):
                ex, res = pos['sl'], 'SL'
            elif (h >= pos['tp'] if s > 0 else l <= pos['tp']):
                ex, res = pos['tp'], 'TP'
            else:
                ex = None
            if ex is not None:
                closed.append(dict(pos, res=res, exit=round(ex, 2), t_exit=utc_of(t), r=round(s * (ex - pos['entry']) / pos['R'], 2)))
                pos = None
        prev, last = last, t // 14400 * 14400
        if prev == last:
            continue
        q = by.get(prev) if prev is not None else None        # сигнал дала предыдущая закрытая H4 (через выходные — последняя пятничная)
        if q and pos is None and not _weekend(t):
            R = (o - q['sl']) * q['d']
            if WAVE['MIN'] * q['atr'] < R <= WAVE['MAX'] * q['atr']:
                pos = dict(side='long' if q['d'] > 0 else 'short', entry=round(o, 2), sl=round(q['sl'], 2), R=R, t=utc_of(t), srv=t,
                           tp=round(o + q['d'] * WAVE['RR'] * R, 2))
                pos['lots'] = {str(z): lots(z, R, WAVE['RISK_PCT'], 100.0) for z in DEPOSITS}
    out = {'ok': True, 'upd': now_ts, 'closed': closed[-5:], 'pos': None}
    if pos is not None:
        s = 1 if pos['side'] == 'long' else -1
        out['pos'] = dict(pos, r_now=round(s * (m5[-1][4] - pos['entry']) / pos['R'], 2))
    return out


def run(feed, now_ts, mem=None):
    """mem — память прошлого состояния (опора EMA). Ошибка одного модуля не роняет другой."""
    try:
        smt, mem = smt_run(feed, now_ts, mem)
    except Exception as e:
        smt = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    try:
        wave = wave_run(feed, now_ts)
    except Exception as e:
        wave = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    return {'smt': smt, 'wave': wave, 'mem': mem}
