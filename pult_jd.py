#!/usr/bin/env python3
"""Пульт: модуль JPY (USDJPY) — 25.12.2026.

Точная копия правил модуля JPY советника TP_Funded_v3 (сет Funded_рабочий_v3), только счета Funded:
  план на день строится по вчерашней свече D1, вход от её хая или лоя 01:05–15:00 сервера, один вход в день,
  стоп на середине, без тейка, риск 0,20%, закрытие 22:55 (пятница 21:00, короткий день 19:30).
Данные — свечи фида MT5 (время UTC, [t, o, h, l, c]); касание проверяем по M5 (в советнике по M1). run(feed, now_ts) → состояние."""
import datetime as dt

from pult_gf import srv_of, utc_of
from pult_sw import hol, lots, _date, _min, DEPOSITS

JPY = dict(SYM='USDJPY', RISK_PCT=0.20, BODY=0.5, STOP=0.5, FROM=65, TO=900, CLOSE=1375, FRI=1260, SHORT=1170)


def _close_min(day):
    c = JPY['SHORT'] if hol(day) > 0 else JPY['CLOSE']
    return min(c, JPY['FRI']) if day.isoweekday() == 5 else c


def _lots(R, px):
    return {str(d): lots(d, R, JPY['RISK_PCT'], 100000.0 / px) for d in DEPOSITS}


def _days(h1):
    """H1 → дни сервера: {date: [o, h, l, c, число часов]}."""
    out = {}
    for t, o, h, l, c in (b[:5] for b in h1):
        k = _date(srv_of(t))
        q = out.get(k)
        if q is None:
            out[k] = [o, h, l, c, 1]
        else:
            q[1] = max(q[1], h); q[2] = min(q[2], l); q[3] = c; q[4] += 1
    return out


def plan(days, day):
    """Уровни на день day или None. Вчера = последний полный торговый день (как Plan() в советнике)."""
    if day.isoweekday() > 5 or hol(day) == 2:
        return None
    for k in sorted((k for k in days if k < day and k.isoweekday() < 6), reverse=True):
        o, h, l, c, n = days[k]
        if n < 6:
            continue
        w = h - l
        if w <= 0 or abs(c - o) >= JPY['BODY'] * w:
            return None
        return dict(hi=round(h, 3), lo=round(l, 3), sl_buy=round(h - JPY['STOP'] * w, 3), sl_sell=round(l + JPY['STOP'] * w, 3))
    return None


def _day(m5, days, day, now_srv):
    d0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
    p = plan(days, day); cl = _close_min(day)
    out = dict(day=day.isoformat(), state='none' if p is None else 'wait')
    if p is None:
        return out
    out.update(p, t_start=utc_of(d0 + JPY['FROM'] * 60), t_to=utc_of(d0 + min(JPY['TO'], cl) * 60), t_close=utc_of(d0 + cl * 60),
               R=round((p['hi'] - p['lo']) * JPY['STOP'], 3))
    out['lots'] = _lots(out['R'], p['hi'])
    if now_srv < d0 + JPY['FROM'] * 60:
        return out
    out['state'] = 'orders'; pos = None; first = True; seen = False
    for b in m5:
        if b[0] < d0 + JPY['FROM'] * 60 or b[0] >= d0 + 86400 or b[0] > now_srv:
            continue
        t, o, h, l, c = b[:5]; mi = _min(t); seen = True
        out['price'] = c
        if pos is not None:                                   # сопровождение: только стоп и время
            s = 1 if pos['side'] == 'long' else -1
            if mi >= cl:
                ex, res = o, 'TIME'
            elif (l <= pos['sl'] if s > 0 else h >= pos['sl']):
                ex, res = pos['sl'], 'SL'
            else:
                continue
            out['closed'] = dict(pos, res=res, exit=round(ex, 3), t_exit=utc_of(t), r=round(s * (ex - pos['entry']) / pos['R'], 2))
            out['state'] = 'done'; return out
        if mi >= min(JPY['TO'], cl):
            out['state'] = 'expired'; return out
        up, dn = h >= p['hi'], l <= p['lo']
        if up and dn:                                         # обе границы в одной свече: первой была ближайшая к открытию
            up = p['hi'] - o <= o - p['lo']; dn = not up
        if not up and not dn:
            first = False; continue
        s = 1 if up else -1
        e = max(o, p['hi']) if up else min(o, p['lo'])
        sl = p['sl_buy'] if up else p['sl_sell']
        R = (e - sl) * s
        pos = dict(side='long' if up else 'short', entry=round(e, 3), sl=sl, R=R, t=utc_of(t), t_end=out['t_close'],
                   market=first and (o >= p['hi'] or o <= p['lo']), lots=_lots(R, e))
    if pos is not None:
        s = 1 if pos['side'] == 'long' else -1
        out['state'] = 'pos'
        out['pos'] = dict(pos, r_now=round(s * (out['price'] - pos['entry']) / pos['R'], 2))
    elif not seen:
        out['state'] = 'wait'                                 # торги ещё не начались
    elif now_srv >= d0 + min(JPY['TO'], cl) * 60:
        out['state'] = 'expired'
    return out


def run(feed, now_ts):
    try:
        g = ((feed or {}).get('syms') or {}).get(JPY['SYM']) or {}
        if len(g.get('M5') or []) < 100 or len(g.get('H1') or []) < 100:
            return {'ok': False, 'why': 'мало свечей'}
        now_srv = srv_of(now_ts); days = _days(g['H1'])
        m5 = [[srv_of(b[0])] + list(b[1:5]) for b in g['M5']]
        first = _date(m5[0][0])
        res = [_day(m5, days, d, now_srv) for d in sorted(k for k in days if k > first and k.isoweekday() < 6)[-8:]]
        cur = _date(now_srv)
        today = next((r for r in res if r['day'] == cur.isoformat()), None) or _day(m5, days, cur, now_srv)
        return {'ok': True, 'upd': now_ts, 'today': today, 'closed': [r['closed'] for r in res if 'closed' in r][-5:], 'days': res[-4:]}
    except Exception as e:
        return {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
