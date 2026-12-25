#!/usr/bin/env python3
"""Пульт: движки RNG (ретест проторговки на индексах) и золота (пробой хая/лоя H3) — 30.11.2026.

Точная копия правил модулей RG и GD советника PultPortfolio v1.51/v1.52 (set S17_01 для FTMO):
  RNG: RG_RangeBars 8, RG_RangeMaxATR 1.8, RG_BreakBodyATR 0.4, RG_ZoneHalfATR 0.2, RG_ZoneLifeHours 48,
       RG_WindowBars 48, RG_BufATR 0.5, RG_MinRiskATR 0.4, RG_MaxRiskATR 8.0, RG_HoldHours 18,
       RG_LadStep 2.0, RG_LadLag 2.0, RG_TriggerMode 1 (инверсия M5 FVG + слом структуры), EMA100 H1,
       RG_BlockHours21_00 (UTC 21..00 не входим), только LONG, риск 0.7875% (челлендж) / 0.5906% (funded).
  GOLD: уровни = хай/лой последних 120 закрытых баров H3, BUY/SELL STOP на уровне, SL 20$, TP 60$,
        ордера живут до следующего H3-бара (пересчёт на каждом новом баре), в пятницу с 19:00 серверного времени
        новых ордеров нет, при открытой позиции ордеров нет; риск 0.375% (лот от SL 20$, 100 унций на лот).
Данные — свечи советника MT5 из фида (время UTC, [t, o, h, l, c]); модуль ничего не отправляет сам:
run(feed, now_ts) возвращает словарь состояния для карточек и событий.
Движок — ПОВТОР по истории (без сохранённого состояния), поэтому после простоя MT5 или перезапуска цикла
состояние восстанавливается само.
"""
import bisect
import datetime as dt
import math

# ---------------------------------------------------------------- параметры
RNG = dict(RANGE_BARS=8, RANGE_MAX_ATR=1.8, BREAK_BODY_ATR=0.4, ZONE_HALF_ATR=0.2, ZONE_LIFE_H=48,
           WINDOW_BARS=48, BUF_ATR=0.5, MIN_RISK_ATR=0.4, MAX_RISK_ATR=8.0, HOLD_H=18, LAD_STEP=2.0, LAD_LAG=2.0,
           EMA_H1=100, MAX_ZONES=8, NB=140, RISK_PCT=0.7875, RISK_PCT_FUNDED=0.590625)
RNG_SYMS = ('US500', 'US30', 'NAS100')
GOLD = dict(N=120, SL=20.0, TP=60.0, EXPIRE_H=18, FRIDAY_HR=21, RISK_PCT=0.375, MAX_LOT=20.0, MAX_RISK_MULT=1.6,
            CONTRACT=100.0)
DEPOSITS = (10000, 25000, 50000, 100000)


# ---------------------------------------------------------------- время
def _nth_sunday(y, m, nth):
    d = dt.date(y, m, 1)
    first = d + dt.timedelta(days=(6 - d.weekday()) % 7)
    return first + dt.timedelta(days=7 * (nth - 1))


def us_dst(ts):
    d = dt.datetime.utcfromtimestamp(ts).date()
    return _nth_sunday(d.year, 3, 2) <= d < _nth_sunday(d.year, 11, 1)


def srv_off(ts):
    """Смещение серверного времени брокера (FTMO) от UTC, секунд: GMT+2, летом по правилам США GMT+3."""
    return 7200 + (3600 if us_dst(ts) else 0)


def utc_hour(ts):
    return dt.datetime.utcfromtimestamp(ts).hour


def hm(ts, off):
    return (dt.datetime.utcfromtimestamp(ts) + dt.timedelta(seconds=off)).strftime('%H:%M')


# ================================================================ ЗОЛОТО
def _h3(h1):
    """H1 (UTC) -> H3 по границам серверного времени (0,3,6,... ч). Возвращает список [t0_utc, o, h, l, c, n]."""
    out, cur = [], None
    for t, o, h, l, c in h1:
        b = ((t + srv_off(t)) // 10800) * 10800 - srv_off(t)
        if cur is None or cur[0] != b:
            cur = [b, o, h, l, c, 1]
            out.append(cur)
        else:
            cur[2] = max(cur[2], h)
            cur[3] = min(cur[3], l)
            cur[4] = c
            cur[5] += 1
    return out


def gold_lots(deposit, risk_pct=None):
    """Лот золота как в советнике: риск от баланса, потеря на лот = SL * 100 унций; шаг 0.01; минимум 0.01."""
    rp = GOLD['RISK_PCT'] if risk_pct is None else risk_pct
    risk = deposit * rp / 100.0
    loss_lot = GOLD['SL'] * GOLD['CONTRACT']
    lot = math.floor(risk / loss_lot / 0.01 + 1e-9) * 0.01
    if lot < 0.01:
        if 0.01 * loss_lot > risk * GOLD['MAX_RISK_MULT']:
            return 0.0
        lot = 0.01
    return round(min(lot, GOLD['MAX_LOT']), 2)


def gold_run(feed, now_ts, lookback_h=96):
    syms = (feed or {}).get('syms') or {}
    g = syms.get('XAUUSD') or {}
    h1, m5 = g.get('H1') or [], g.get('M5') or []
    if len(h1) < 3 * GOLD['N'] + 6 or len(m5) < 10:
        return {'ok': False, 'why': 'мало свечей XAUUSD в фиде'}
    b3 = _h3(h1)
    starts = [b[0] for b in b3]
    t_m5 = [b[0] for b in m5]
    N = GOLD['N']
    SL, TP = GOLD['SL'], GOLD['TP']
    sdt = lambda ts: dt.datetime.utcfromtimestamp(ts + srv_off(ts))
    pos, closed = None, []
    ords = {}          # side -> (цена, срок жизни); как в советнике: пересчёт только на открытии H3-бара
    first_idx = bisect.bisect_left(starts, now_ts - lookback_h * 3600)
    first_idx = max(first_idx, N + 1)
    EXP = GOLD['EXPIRE_H'] * 3600
    for bi in range(first_idx, len(b3)):
        tb = b3[bi][0]
        if tb > now_ts:
            break
        tb_end = tb + 10800
        prev = b3[bi - N:bi]
        if len(prev) < N:
            continue
        hi, lo = max(p[2] for p in prev), min(p[3] for p in prev)
        i0 = bisect.bisect_left(t_m5, tb)
        i1 = bisect.bisect_left(t_m5, tb_end)
        sd = sdt(tb)
        fri_block = sd.weekday() == 4 and sd.hour >= GOLD['FRIDAY_HR'] - 2
        ask0 = m5[i0][1] if i0 < len(m5) and t_m5[i0] < tb_end else None
        if pos is not None or fri_block:
            ords = {}                      # есть позиция или пятница: DelOrders()
        else:
            for side, lv, okf in (('buy', hi, ask0 is None or hi >= ask0), ('sell', lo, ask0 is None or lo <= ask0)):
                cur = ords.get(side)
                if cur and abs(cur[0] - lv) < 0.005 and cur[1] > tb:
                    continue               # тот же уровень и ордер ещё жив
                ords.pop(side, None)
                if okf:
                    ords[side] = (lv, tb + EXP)
        for i in range(i0, min(i1, len(m5))):
            t, o, h, l, c = m5[i]
            if t > now_ts + 300:
                break
            if pos is None and ords:
                fb = 'buy' in ords and h >= ords['buy'][0] and t < ords['buy'][1]
                fs = 'sell' in ords and l <= ords['sell'][0] and t < ords['sell'][1]
                if fb and fs:   # обе в одной свече: сначала ближайшая к открытию
                    fb, fs = (abs(ords['buy'][0] - o) <= abs(o - ords['sell'][0])), (abs(ords['buy'][0] - o) > abs(o - ords['sell'][0]))
                if fb:
                    p0 = ords['buy'][0]
                    pos = dict(side='long', entry=p0, sl=p0 - SL, tp=p0 + TP, t=t, lv_hi=hi, lv_lo=lo); ords.pop('buy', None)
                elif fs:
                    p0 = ords['sell'][0]
                    pos = dict(side='short', entry=p0, sl=p0 + SL, tp=p0 - TP, t=t, lv_hi=hi, lv_lo=lo); ords.pop('sell', None)
                # противоположный ордер остаётся до следующего бара (как в советнике, без OCO)
            if pos is not None and t >= pos['t']:   # сопровождение с этой же свечи (SL раньше TP)
                if pos['side'] == 'long':
                    if l <= pos['sl']:
                        closed.append(dict(pos, res='SL', exit=pos['sl'], t_exit=t, r=-1.0)); pos = None
                    elif h >= pos['tp']:
                        closed.append(dict(pos, res='TP', exit=pos['tp'], t_exit=t, r=TP / SL)); pos = None
                else:
                    if h >= pos['sl']:
                        closed.append(dict(pos, res='SL', exit=pos['sl'], t_exit=t, r=-1.0)); pos = None
                    elif l <= pos['tp']:
                        closed.append(dict(pos, res='TP', exit=pos['tp'], t_exit=t, r=TP / SL)); pos = None
    # текущее состояние ордеров: по последнему H3-бару
    last = b3[-1] if b3 else None
    now_srv = sdt(now_ts)
    res = {'ok': True, 'upd': now_ts, 'price': m5[-1][4], 'price_t': m5[-1][0]}
    cur_i = max(i for i in range(len(b3)) if b3[i][0] <= now_ts)
    prev = b3[cur_i - N:cur_i]
    hi, lo = max(p[2] for p in prev), min(p[3] for p in prev)
    price = m5[-1][4]
    fri_block = now_srv.weekday() == 4 and now_srv.hour >= GOLD['FRIDAY_HR'] - 2
    res['levels'] = {'hi': hi, 'lo': lo, 'bar_t': b3[cur_i][0], 'next_t': b3[cur_i][0] + 10800,
                     'dist_hi': round(hi - price, 2), 'dist_lo': round(price - lo, 2)}
    res['friday_block'] = fri_block
    res['orders'] = None
    if pos is None and not fri_block:
        res['orders'] = {'buy': {'p': hi, 'sl': hi - SL, 'tp': hi + TP} if hi > price else None,
                         'sell': {'p': lo, 'sl': lo + SL, 'tp': lo - TP} if lo < price else None}
    res['pos'] = None
    if pos is not None:
        sgn = 1 if pos['side'] == 'long' else -1
        res['pos'] = dict(pos, r_now=round(sgn * (price - pos['entry']) / SL, 2))
    res['closed'] = [dict(c) for c in closed if c['t_exit'] >= now_ts - lookback_h * 3600]
    res['lots'] = {str(d): gold_lots(d) for d in DEPOSITS}
    return res


# ================================================================ RNG
def _ema_series(closes, n):
    a = 2.0 / (n + 1)
    e, out = closes[0], []
    for c in closes:
        e = a * c + (1 - a) * e
        out.append(e)
    return out


def _avg_range(bars, end, n):
    """средний (high-low) n баров, заканчивая баром с индексом end включительно"""
    if end - n + 1 < 0:
        return 0.0
    return sum(b[2] - b[3] for b in bars[end - n + 1:end + 1]) / n


def rng_lots(deposit, entry, stop, risk_pct=None, point_value=1.0, vmin=0.01, step=0.01):
    """Ориентир лота: риск от депозита / (стоп в пунктах * стоимость пункта лота). У FTMO индексы: 1$ за пункт на 1 лот."""
    rp = RNG['RISK_PCT'] if risk_pct is None else risk_pct
    risk = deposit * rp / 100.0
    r = abs(entry - stop) * point_value
    if r <= 0:
        return 0.0
    lot = math.floor(risk / r / step + 1e-9) * step
    return round(max(lot, 0.0), 2)


def rng_symbol(sym, h1, m5, now_ts, replay_h=110):
    P = RNG
    if len(h1) < P['EMA_H1'] + 20 or len(m5) < P['NB'] + 20:
        return {'ok': False, 'why': 'мало свечей'}
    ema = _ema_series([b[4] for b in h1], P['EMA_H1'])
    h1t = [b[0] for b in h1]
    start = max(P['NB'] + 1, bisect.bisect_left([b[0] for b in m5], now_ts - replay_h * 3600))
    zones, pos, closed, events = [], None, [], []
    prev_hour = None
    for idx in range(start, len(m5)):
        T = m5[idx][0]
        if T > now_ts + 300:
            break
        # ---- сопровождение позиции по закрытой свече idx-1
        if pos is not None and idx - 1 >= pos['i']:
            _t, _o, _h, _l, _c = m5[idx - 1]
            R = pos['R']
            if _l <= pos['sl']:
                closed.append(dict(pos, res='SL' if pos['sl'] < pos['entry'] - 1e-9 else ('БУ' if abs(pos['sl'] - pos['entry']) < 1e-9 else 'ЛЕСЕНКА'),
                                   exit=pos['sl'], t_exit=_t, r=round((pos['sl'] - pos['entry']) / R, 2))); pos = None
            else:
                fav = (_h - pos['entry']) / R
                kk = math.floor(fav / P['LAD_STEP'] + 1e-9) * P['LAD_STEP']
                if kk >= P['LAD_STEP']:
                    ns = pos['entry'] + (kk - P['LAD_LAG']) * R
                    if ns > pos['sl']:
                        pos['sl'] = ns; pos['steps'] = pos.get('steps', 0) + 1
        if pos is not None and T - pos['t'] >= P['HOLD_H'] * 3600:
            closed.append(dict(pos, res='18ч', exit=m5[idx][1], t_exit=T, r=round((m5[idx][1] - pos['entry']) / pos['R'], 2))); pos = None
        # ---- новая H1: ищем проторговку
        hour = T // 3600
        if prev_hour is None or hour != prev_hour:
            prev_hour = hour
            j = bisect.bisect_left(h1t, hour * 3600) - 1     # последний закрытый H1
            if j >= P['RANGE_BARS'] + 14:
                atrh = _avg_range(h1, j, 14)
                rb = h1[j - P['RANGE_BARS']:j]                # shift 2..9
                rh, rl = max(b[2] for b in rb), min(b[3] for b in rb)
                cc, oo = h1[j][4], h1[j][1]
                if atrh > 0 and rh - rl <= P['RANGE_MAX_ATR'] * atrh and cc > rh and cc - oo >= P['BREAK_BODY_ATR'] * atrh and cc > ema[j]:
                    top, bot = rh + P['ZONE_HALF_ATR'] * atrh, rh - P['ZONE_HALF_ATR'] * atrh
                    dup = any(z['on'] and abs(z['top'] - top) < 0.1 * atrh for z in zones)
                    if not dup and sum(1 for z in zones if z['on']) < P['MAX_ZONES']:
                        zones.append(dict(on=True, top=top, bot=bot, t_new=T, t_bar=T, t_end=T + P['ZONE_LIFE_H'] * 3600,
                                          state=0, t_k=None, a_k=0.0, ext=0.0, mss=False, inv=False, h1_t=h1[j][0], atrh=atrh))
        # ---- обработка зон по последним закрытым M5 (idx-1 — последняя закрытая)
        q_abs = idx - 1
        if not any(z['on'] for z in zones):
            continue
        win = m5[q_abs - P['NB'] + 1:q_abs + 1]
        hi = [b[2] for b in win]; lo = [b[3] for b in win]; cl = [b[4] for b in win]; tm = [b[0] for b in win]
        q = len(win) - 1
        for z in zones:
            if not z['on']:
                continue
            if T >= z['t_end']:
                z['on'] = False; z['why'] = 'зона истекла (48 ч)'; continue
            if tm[q] < z['t_bar']:
                continue
            top, bot = z['top'], z['bot']
            if z['state'] == 0:
                if cl[q] < bot:
                    z['on'] = False; z['why'] = 'закрытие ниже зоны'; continue
                if lo[q] <= top:
                    z['state'] = 1; z['t_k'] = tm[q]
                    z['a_k'] = _avg_range(m5, q_abs, 14)
                    z['ext'] = lo[q]
                    if z['a_k'] <= 0:
                        z['on'] = False
                continue
            kk = -1
            for jx in range(q, -1, -1):
                if tm[jx] == z['t_k']:
                    kk = jx; break
            if kk < 0 or q - kk > P['WINDOW_BARS']:
                z['on'] = False; z['why'] = 'окно подтверждения 48 свечей прошло'; continue
            if q == kk:
                continue
            if lo[q] < z['ext']:
                z['ext'] = lo[q]
            if cl[q] < bot:
                z['on'] = False; z['why'] = 'закрытие ниже зоны'; continue
            a = z['a_k']
            if not z['mss']:
                found, ref = False, 0.0
                wmin = max(kk - 30, 2)
                for w in range(q - 3, wmin, -1):
                    if w - 2 < 0 or w + 2 > q:
                        continue
                    if hi[w] > hi[w - 2] and hi[w] > hi[w - 1] and hi[w] > hi[w + 1] and hi[w] > hi[w + 2]:
                        ref, found = hi[w], True; break
                if found and cl[q] > ref:
                    z['mss'] = True; z['mss_ref'] = ref; z['t_mss'] = tm[q]
            if not z['inv'] and not z.get('fvg'):
                # 01.12.2026: этап ④ — медвежья FVG M5 после касания (для уведомлений, на вход не влияет)
                if q >= 2 and q > kk and hi[q] < lo[q - 2] - 0.05 * a:
                    z['fvg'] = lo[q - 2]; z['t_fvg'] = tm[q]
            if not z['inv']:
                for jj in range(max(q - 5, kk - 4), q):
                    if jj < 2:
                        continue
                    if hi[jj] < lo[jj - 2] - 0.05 * a and cl[q] > lo[jj - 2]:
                        z['inv'] = True; z['t_inv'] = tm[q]; z['fvg'] = z.get('fvg') or lo[jj - 2]; break
            if not (z['inv'] and z['mss']):
                continue
            hu = utc_hour(T)
            if hu >= 21 or hu == 0:
                z['on'] = False; z['why'] = 'вход запрещён 21–00 UTC'; continue
            if pos is not None:
                z['on'] = False; z['why'] = 'по инструменту уже есть позиция'; continue
            ask = m5[idx][1]
            stop = min(z['bot'], z['ext']) - P['BUF_ATR'] * a
            R = ask - stop
            if R < P['MIN_RISK_ATR'] * a or R > P['MAX_RISK_ATR'] * a:
                z['on'] = False; z['why'] = 'стоп вне 0,4–8 ATR'; continue
            pos = dict(side='long', entry=ask, sl=stop, sl0=stop, R=R, t=T, i=idx, zone_top=z['top'], zone_bot=z['bot'], a=a, steps=0)
            z['on'] = False; z['entered'] = True
    # живая свеча: стоп/лесенка по формирующемуся бару
    price = m5[-1][4]
    if pos is not None and len(m5) - 1 >= pos['i']:
        _t, _o, _h, _l, _c = m5[-1]
        if _l <= pos['sl'] and _t > pos['t']:
            closed.append(dict(pos, res='SL' if pos['sl'] < pos['entry'] - 1e-9 else 'ЛЕСЕНКА', exit=pos['sl'], t_exit=_t, r=round((pos['sl'] - pos['entry']) / pos['R'], 2))); pos = None
    out = {'ok': True, 'price': price, 'price_t': m5[-1][0], 'upd': now_ts}
    out['zones'] = [dict(top=z['top'], bot=z['bot'], t_new=z['t_new'], t_end=z['t_end'], state=z['state'], inv=z['inv'], mss=z['mss'], t_k=z['t_k'],
                         mss_ref=z.get('mss_ref'), t_mss=z.get('t_mss'), fvg=z.get('fvg'), t_fvg=z.get('t_fvg'), t_inv=z.get('t_inv'))
                    for z in zones if z['on']]
    out['zones_done'] = [dict(top=z['top'], bot=z['bot'], t_new=z['t_new'], why=z.get('why', 'вход' if z.get('entered') else ''), entered=bool(z.get('entered')), state=z['state'])
                         for z in zones if not z['on']][-4:]
    # кандидат проторговки: последние 8 закрытых H1 — то, что должно быть пробито закрытием следующей H1
    try:
        j = bisect.bisect_left(h1t, (now_ts // 3600) * 3600) - 1
        atrh = _avg_range(h1, j, 14)
        rb = h1[j - P['RANGE_BARS'] + 1:j + 1]
        rh, rl = max(b[2] for b in rb), min(b[3] for b in rb)
        w = (rh - rl) / atrh if atrh > 0 else 0
        out['range'] = dict(hi=rh, lo=rl, atr=atrh, width_atr=round(w, 2), ok=bool(atrh > 0 and w <= P['RANGE_MAX_ATR']),
                            ema=ema[j], above_ema=bool(h1[j][4] > ema[j]), need_body=round(P['BREAK_BODY_ATR'] * atrh, 2),
                            t0=rb[0][0], t1=rb[-1][0] + 3600, close=h1[j][4])
    except Exception:
        out['range'] = None
    out['pos'] = None
    if pos is not None:
        out['pos'] = dict(pos, r_now=round((price - pos['entry']) / pos['R'], 2), hold_until=pos['t'] + RNG['HOLD_H'] * 3600,
                          lots={str(d): rng_lots(d, pos['entry'], pos['sl0']) for d in DEPOSITS},
                          lots_funded={str(d): rng_lots(d, pos['entry'], pos['sl0'], RNG['RISK_PCT_FUNDED']) for d in DEPOSITS})
    out['closed'] = closed[-5:]
    return out


def rng_run(feed, now_ts, funded=False):
    res = {}
    syms = (feed or {}).get('syms') or {}
    for s in RNG_SYMS:
        g = syms.get(s) or {}
        try:
            res[s] = rng_symbol(s, g.get('H1') or [], g.get('M5') or [], now_ts)
        except Exception as e:     # один инструмент не должен ронять остальные
            res[s] = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    return res


def run(feed, now_ts, sw_mem=None):
    """Состояние RNG и золота для карточек Пульта и уведомлений."""
    try:
        gold = gold_run(feed, now_ts)
    except Exception as e:
        gold = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    try:
        import pult_orb
        orb = pult_orb.run(feed, now_ts)
    except Exception as e:
        orb = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    try:
        import pult_gf
        gf = pult_gf.run(feed, now_ts)
    except Exception as e:
        gf = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80], 'trades': []}
    try:
        import pult_sw
        sw = pult_sw.run(feed, now_ts, sw_mem)
    except Exception as e:
        sw = {'smt': {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}, 'wave': {'ok': False}, 'mem': sw_mem}
    try:
        import pult_jd
        jd = pult_jd.run(feed, now_ts)          # 25.12.2026: USDJPY, только Funded
    except Exception as e:
        jd = {'ok': False, 'why': 'ошибка расчёта: ' + str(e)[:80]}
    return {'jd': jd, 'sw': sw, 'gold': gold, 'rng': rng_run(feed, now_ts), 'orb': orb, 'gf': gf, 'upd': now_ts}


if __name__ == '__main__':
    import json, sys
    feed = json.load(open(sys.argv[1]))
    now = feed.get('upd') or 0
    out = run(feed, now)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:6000])
