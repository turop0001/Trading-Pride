#!/usr/bin/env python3
"""Пульт: модуль ORB (пробой диапазона открытия) — 06.12.2026.

Точная копия правил модуля ORB советника PultPortfolio v1.55 (набор S17_03, тейк 1:4):
  NAS100: диапазон первых 30 минут после открытия США (9:30 Нью-Йорк), сессия до 16:00 Нью-Йорк;
  GER40:  диапазон первых 60 минут после открытия Германии (9:00 Берлин), сессия до 17:30 Берлин.
  После диапазона: BUY STOP на хае и SELL STOP на лое, стоп с противоположной стороны (1R = ширина диапазона),
  тейк 4R, один вход на инструмент в день, ордера и позиция живут до конца сессии (закрытие по рынку),
  без лесенки и БУ. Риск 0,2% от текущего баланса (лот: риск / ширина диапазона, 1 $ за пункт на лот).
Данные — свечи M5 фида MT5 (время UTC, [t, o, h, l, c]). run(feed, now_ts) возвращает состояние для карточек и событий."""
import datetime as dt
import math
from zoneinfo import ZoneInfo

ORB = dict(RISK_PCT=0.2, RISK_PCT_FUNDED=0.2, M=4.0)
# 11.12.2026: как в советнике — ордер ставится, только если цена в момент выставления дальше границы не меньше минимальной дистанции брокера
# (SYMBOL_TRADE_STOPS_LEVEL). Точное значение для FTMO не проверено; 3 пункта — рабочее допущение (11.12 GER40: 1 пункт от лоя → sell stop не выставлен).
STOPS_LVL = 3.0
SYMS = {
    'NAS100': dict(tz='America/New_York', open=(9, 30), K=30, close=(16, 0), label='NAS100'),
    'GER40': dict(tz='Europe/Berlin', open=(9, 0), K=60, close=(17, 30), label='GER40'),
}
DEPOSITS = (10000, 25000, 50000, 100000)
LOOKBACK_DAYS = 3


def _day_bounds(day, cfg):
    """UTC-секунды (open, range_end, close) для локальной даты day (datetime.date)."""
    tz = ZoneInfo(cfg['tz'])
    o = dt.datetime(day.year, day.month, day.day, cfg['open'][0], cfg['open'][1], tzinfo=tz)
    c = dt.datetime(day.year, day.month, day.day, cfg['close'][0], cfg['close'][1], tzinfo=tz)
    to = int(o.timestamp())
    return to, to + cfg['K'] * 60, int(c.timestamp())


def orb_lots(deposit, width, risk_pct=None, vmin=0.01, step=0.01):
    rp = ORB['RISK_PCT'] if risk_pct is None else risk_pct
    risk = deposit * rp / 100.0
    if width <= 0:
        return 0.0
    return round(max(math.floor(risk / width / step + 1e-9) * step, 0.0), 2)


def _day(sym, cfg, m5, t_m5, day, now_ts):
    to, tr, tc = _day_bounds(day, cfg)
    if day.weekday() >= 5:
        return None
    import bisect
    i0 = bisect.bisect_left(t_m5, to)
    i1 = bisect.bisect_left(t_m5, tr)
    i2 = bisect.bisect_left(t_m5, tc)
    out = dict(sym=sym, day=day.isoformat(), t_open=to, t_range_end=tr, t_close=tc, state='wait_open')
    if now_ts < to:
        return out
    rng = [b for b in m5[i0:i1] if b[0] < tr]
    n_need = cfg['K'] // 5 - 1
    if len(rng) < n_need:
        out['state'] = 'no_data' if now_ts >= tr else 'range'
        return out
    hi, lo = max(b[2] for b in rng), min(b[3] for b in rng)
    R = hi - lo
    out.update(hi=hi, lo=lo, R=R, tp_buy=hi + ORB['M'] * R, tp_sell=lo - ORB['M'] * R)
    if now_ts < tr:
        out['state'] = 'range'
        return out
    if R <= 0:
        out['state'] = 'no_data'
        return out
    out['state'] = 'orders'
    pos = None
    ok_b = ok_s = True
    if i1 < len(m5) and m5[i1][0] == tr:      # цена в момент выставления ≈ открытие первой свечи после диапазона
        o0 = m5[i1][1]
        ok_b, ok_s = (hi - o0) >= STOPS_LVL, (o0 - lo) >= STOPS_LVL
    out['sides'] = {'buy': ok_b, 'sell': ok_s}
    for b in m5[i1:i2]:
        t, o, h, l, c = b
        if t > now_ts + 300:
            break
        if pos is None and 'closed' not in out:
            fb, fs = ok_b and h >= hi, ok_s and l <= lo
            if fb and fs:
                fb = abs(hi - o) <= abs(o - lo)
                fs = not fb
            if fb or fs:
                side = 'long' if fb else 'short'
                e = hi if fb else lo
                sl = lo if fb else hi
                tp = e + ORB['M'] * R if fb else e - ORB['M'] * R
                pos = dict(side=side, entry=e, sl=sl, tp=tp, t=t, R=R)
        if pos is not None and t >= pos['t']:
            if pos['side'] == 'long':
                hit_sl, hit_tp = l <= pos['sl'], h >= pos['tp']
            else:
                hit_sl, hit_tp = h >= pos['sl'], l <= pos['tp']
            if hit_sl:
                out['closed'] = dict(pos, res='SL', exit=pos['sl'], t_exit=t, r=-1.0); pos = None
            elif hit_tp:
                out['closed'] = dict(pos, res='TP', exit=pos['tp'], t_exit=t, r=ORB['M']); pos = None
    price = m5[min(i2, len(m5)) - 1][4] if i2 > i0 and now_ts >= tc else None
    # 15.12.2026: советник закрывает позицию за 5 минут до конца сессии (15:55 Нью-Йорк / 17:25 Берлин) — берём открытие бара tc-300, а не закрытие последней свечи
    _b5 = [b for b in m5[i0:i2] if b[0] == tc - 300]
    if _b5 and now_ts >= tc: price = _b5[0][1]
    last = [b for b in m5 if b[0] <= now_ts + 300][-1:]
    cur = last[0][4] if last else None
    if pos is not None:
        if now_ts >= tc:      # конец сессии: закрытие по рынку
            sgn = 1 if pos['side'] == 'long' else -1
            ex = price if price is not None else cur
            out['closed'] = dict(pos, res='Сессия', exit=ex, t_exit=tc, r=round(sgn * (ex - pos['entry']) / R, 2)); pos = None
            out['state'] = 'done'
        else:
            sgn = 1 if pos['side'] == 'long' else -1
            out['state'] = 'pos'
            out['pos'] = dict(pos, r_now=round(sgn * (cur - pos['entry']) / R, 2) if cur else None)
    elif 'closed' in out:
        out['state'] = 'done'
    elif now_ts >= tc:
        out['state'] = 'expired'
    if out['state'] == 'orders':
        out['dist_hi'] = round(hi - cur, 2) if cur else None
        out['dist_lo'] = round(cur - lo, 2) if cur else None
    out['price'] = cur
    if 'closed' in out or out.get('pos'):
        p = out.get('closed') or out['pos']
        out['lots'] = {str(d): orb_lots(d, R) for d in DEPOSITS}
    return out


def orb_symbol(sym, m5, now_ts):
    cfg = SYMS[sym]
    if len(m5) < 40:
        return {'ok': False, 'why': 'мало свечей'}
    t_m5 = [b[0] for b in m5]
    tz = ZoneInfo(cfg['tz'])
    today = dt.datetime.fromtimestamp(now_ts, tz).date()
    days, hist = [], []
    for k in range(LOOKBACK_DAYS, -1, -1):
        d = today - dt.timedelta(days=k)
        r = _day(sym, cfg, m5, t_m5, d, now_ts)
        if r:
            days.append(r)
    cur = days[-1] if days else None
    closed = [x['closed'] for x in days if 'closed' in x]
    return {'ok': True, 'upd': now_ts, 'today': cur, 'closed': closed[-5:], 'days': days[-4:]}


def run(feed, now_ts):
    syms = (feed or {}).get('syms') or {}
    res = {}
    for s in SYMS:
        g = syms.get(s) or {}
        try:
            res[s] = orb_symbol(s, g.get('M5') or [], now_ts)
        except Exception as e:
            res[s] = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    return res
