#!/usr/bin/env python3
"""Полный механический разбор инструмента по правилам Пульта для ЖИВЫХ проверок.

v76 (28.09.2026, ПЕРВЫЙ в истории проекта прямой бэктест 2024-2026 самой функции
analyze() — не упрощённой копии scan.py/nyscan3.py — по всем инструментам, шаг
проверки 30 мин, см. «трейдинг/решение-фильтры-v76.md»):
  - Убраны фильтры: аномальная свеча в боксе, инверсия своего H1 FVG, встречный
    H1 FVG внутри бокса, встречный H4 FVG с реакцией, вынос сформировал встречный
    H1 FVG.
  - РЕАЛЬНЫЙ итог по факту (2024-2026, без GER40 — для него нет истории для
    бэктеста): Тип A 719 сделок / 59,1% / +556R, Тип C 130 сделок / 60,8% / +107R.
    Старые цифры 890/68,9%/+949R и 384/65,6%/+372R были НЕВЕРНЫ — их считал
    scan.py/nyscan3.py, упрощённая копия правил, которая (помимо отсутствия
    фильтров 2-5,8) требует только 1 сильную свечу выкупа вместо 2-х и не
    проверяет инверсию встречного m5 FVG — то есть она мягче боевого кода
    по двум дополнительным пунктам, не только по фильтрам FVG.
  - СТОП = хай/лоу ТОЛЬКО последней подтверждающей свечи выноса (v75), для обоих типов.
  - Для Типа A нет блокирующего фильтра встречного H1 FVG до цели; для Типа C он тоже
    отключён (не менялось).

v77 (28.09.2026, перенос Типа C на nyscan3-логику по решению пользователя, честно
проверено ПРИЧИННЫМ тик-харнессом — не ретроспективой — 2024-2026, все инструменты):
  - Тип A НЕ МЕНЯЛСЯ: проверено 9 альтернативных вариантов входа/выкупа/стопа (перенос
    scan.py-формулы, стабилизация экстремума, 2-я сильная свеча вместо 1-й, разные
    откаты/буферы стопа) — ни один не дал лучше 719/+556R/DD-7R ни по доходу, ни по
    просадке, текущая логика — локальный оптимум. Осталась без изменений.
  - Тип C ЗАМЕНЁН: bias теперь РЕАКТИВНЫЙ (пробой закрытием верх/низ сегодняшнего
    лондонского бокса В САМОМ ОКНЕ ВХОДА задаёт направление напрямую, при пробое ОБЕИХ
    сторон побеждает более поздний по времени пробой) — а не сравнение с лондонским
    боксом ВЧЕРАШНЕГО дня, как было и как остаётся для Типа A. Выкуп теперь через
    engulf-проверку (закрытие свечи пробивает open последней встречной свечи перед
    экстремумом, ищем среди 4 свечей назад от экстремума) вместо инверсии встречного m5
    FVG; сильных свечей нужно ≥2 (не изменилось), стоп по-прежнему за хаем/лоем ТОЛЬКО
    последней свечи выноса (v75, без изменений), блокирующий фильтр встречного H1 FVG
    до цели 1:2 — снят (его и раньше не было для Типа C). ЧЕСТНЫЙ ИТОГ по факту
    (2024-2026, причинный тик-тест): n=501, WR 58,5%, +378R, просадка -7R, серия SL 7 —
    против 130/60,8%/+107R/DD-5R/серия5 на старой логике. Просадка/серия SL немного
    выросли, но доход почти утроился — компромисс одобрен пользователем.

Что проверяется (всё, что можно посчитать по OHLC без визуального графика):
  1. bias: Тип A — сегодняшний бокс vs вчерашний (LONG/SHORT/скип-внутри/скип-обхват);
     Тип C — реактивный, задаётся пробоем в самом окне входа (см. v77 выше).
  2. Тип A: противоположная сторона бокса снята (тенью или телом) первой → скип на весь день;
     Тип C: при пробое обеих сторон бокса направление задаёт более поздний пробой
     (без скипа — это и есть суть реактивного bias, см. v77).
  3. вынос нужной стороны — ТЕНЬЮ или телом (хай/лой свечи за границей бокса; не закрытием за границей). Решение о выносе принимается по
     ЗАКРЫТОЙ 5m свече: пока свеча не закрылась, статус НАБЛЮДАЕМ (исправлено 22.10.2026: здесь было «закрытием», что не соответствует правилам).
  4. выкуп: Тип A — возврат в бокс/откат ≥30%, сильные свечи (тело ≥60%), встречный m5
     FVG в выносных свечах инвертирован телом, нет выкупа за 24 бара (2ч) → скип; Тип C —
     engulf-свеча пробивает закрытием open встречной свечи перед экстремумом (см. v77),
     сильных свечей ≥2.
  5. вход: открытие свечи после ПЕРВОЙ сильной свечи выкупа, когда сильных ≥2;
     стоп за хаем/лоем последней подтверждающей свечи выноса − 0.05·ATR; цель 2R.
  6. после входа — отслеживание TP/SL по барам.
НЕ проверяется механически (остаётся визуальной частью отчётов 10:00/16:30): реальная
ликвидность слева/цель уже собрана, компрессия ликвидности, тренд 5 дней, CHoCH, гэпы, новости.
"""
import datetime as dt
import re
import numpy as np
import pandas as pd

BOX = {'A': (180, 600), 'C': (660, 990)}      # минуты Риги: Азия 03:00-10:00, Лондон 11:00-16:25 включая свечу 16:25 (с 26.10.2026; правый край 16:30)
WIN = {'A': (600, 780), 'C': (990, 1110)}     # окна входа 10:00-13:00 (с 16.10.2026, было до 14:00), 16:30-18:30

# 06.11.2026 (советник v1_19, C_D1Filter): тип C торгуется только по D1-тренду — знак (закрытие вчера − среднее N последних закрытий D1,
# включая вчерашнее) должен совпасть с направлением сделки. Закрытия D1 кладёт live_check (фид MT5), сегодняшний бар не входит.
D1F = {'GER40': 50, 'US500': 10, 'UK100': 10}
D1C = {}


def d1_trend(sym, n):
    s = D1C.get(sym)
    if s is None or len(s) < n: return None
    dv = float(s.iloc[-1]) - float(s.iloc[-n:].mean())
    return 1 if dv > 0 else (-1 if dv < 0 else 0)
def c_shift(day):
    """Сдвиг окна Типа C в минутах (0 или −60): NY открывается в 9:30 по Нью-Йорку; в обычные недели это 16:30 по Риге."""
    from zoneinfo import ZoneInfo
    t = dt.datetime.combine(day, dt.time(12))
    ny = int(t.replace(tzinfo=ZoneInfo('America/New_York')).utcoffset().total_seconds() // 60)
    rg = int(t.replace(tzinfo=ZoneInfo('Europe/Riga')).utcoffset().total_seconds() // 60)
    return (570 - ny + rg) - 990


def c_win(day):
    """(бокс, окно входа) Типа C в минутах Риги на дату: обычно (660, 985), (990, 1110); в недели расхождения DST на час раньше."""
    k = c_shift(day)
    return (BOX['C'][0], BOX['C'][1] + k), (WIN['C'][0] + k, WIN['C'][1] + k)

DEC = {'XAUUSD': 2, 'EURUSD': 5, 'GBPUSD': 5, 'US500': 1, 'NAS100': 1, 'US30': 0, 'GER40': 1, 'AUDUSD': 5, 'USDJPY': 3, 'UK100': 1, 'EURGBP': 5}


def prev_trading_date(d):
    p = d - dt.timedelta(days=1)
    while p.weekday() >= 5:
        p -= dt.timedelta(days=1)
    return p


def _completed(df, now_utc, minutes):
    """Оставляем только ЗАКРЫТЫЕ бары (последний бар yfinance часто ещё формируется)."""
    # 30.09.2026: запас 40 с после закрытия бара — на границе (тик в :01) источник (MT5-мост) ещё отдаёт
    # незавершённый бар: в 10:05 цена 4195,03 «закрылась» выше бокса (СКИП), в 10:06 итоговое закрытие 4193,90.
    end = df.index + pd.Timedelta(minutes=minutes)
    return df[end <= pd.Timestamp(now_utc, tz='UTC') - pd.Timedelta(seconds=40)]


def _resample(d, rule, offset=None):
    kw = {'offset': offset} if offset else {}
    r = d[['Open', 'High', 'Low', 'Close']].resample(rule, label='left', closed='left', **kw).agg(
        {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'}).dropna()
    return r


def _fvgs(F, min_size):
    H, L, C, T = F['High'].values, F['Low'].values, F['Close'].values, F.index
    out = []
    for k in range(1, len(F) - 1):
        if H[k - 1] < L[k + 1] and (L[k + 1] - H[k - 1]) >= min_size:
            out.append(dict(k=k, t=T[k], lo=float(H[k - 1]), hi=float(L[k + 1]), dir=1))
        if L[k - 1] > H[k + 1] and (L[k - 1] - H[k + 1]) >= min_size:
            out.append(dict(k=k, t=T[k], lo=float(H[k + 1]), hi=float(L[k - 1]), dir=-1))
    for f in out:
        f['inv_t'] = None; f['touch_t'] = None; f['reject'] = False; f['pierce_t'] = None
        for j in range(f['k'] + 2, len(F)):
            if f['dir'] == 1:
                if f['pierce_t'] is None and L[j] < f['lo']: f['pierce_t'] = T[j]
                if f['touch_t'] is None and L[j] <= f['hi']: f['touch_t'] = T[j]
                if C[j] < f['lo']: f['inv_t'] = T[j]; break
                if f['touch_t'] is not None and C[j] > f['hi']: f['reject'] = True
            else:
                if f['pierce_t'] is None and H[j] > f['hi']: f['pierce_t'] = T[j]
                if f['touch_t'] is None and H[j] >= f['lo']: f['touch_t'] = T[j]
                if C[j] > f['hi']: f['inv_t'] = T[j]; break
                if f['touch_t'] is not None and C[j] < f['lo']: f['reject'] = True
    return out


def fvg_ctx(sd, d, now_utc, off, extreme, price, box_a, box_b, sweep_t0, fmtp, tp=None, days=10, typ='A'):
    """ИНФО-пометки по FVG H1/H4 (окно `days` суток, только неинвертированные). Вход НЕ блокируют.
    Возвращает список dict(n=номер пункта чек-листа, on=bool, t=текст)."""
    out = []
    try:
        offh = '1h' if off == 3 else '2h'
        H1 = _completed(_resample(d, '1h'), now_utc, 60)
        H4 = _completed(_resample(d, '4h', offh), now_utc, 240)
        if len(H1) < 20 or len(H4) < 6:
            return out
        atr1 = float((H1['High'] - H1['Low']).iloc[-14:].mean())
        atr4 = float((H4['High'] - H4['Low']).iloc[-14:].mean())
        F1 = _fvgs(H1.iloc[-days * 24:], 0.15 * atr1)
        F4 = _fvgs(H4.iloc[-days * 6:], 0.15 * atr4)
        rng = lambda f: f'{fmtp(f["lo"])}–{fmtp(f["hi"])}'
        A_ = (lambda n, on, t: out.append(dict(n=n, on=bool(on), t=t)))
        # батут по направлению: неинвертированный FVG в нашу сторону, экстремум выноса внутри/рядом
        if extreme is not None:
            b = []
            for nm, F, at in (('H1', F1, atr1), ('H4', F4, atr4)):
                for f in F:
                    if f['dir'] == sd and f['inv_t'] is None and f['lo'] - 0.2 * at <= extreme <= f['hi'] + 0.2 * at:
                        b.append(f'{nm} {rng(f)}')
                        break
            A_(0, b, ('справка: батут ' + ', '.join(b)) if b else 'справка: батута под выносом нет')
        # встречные на пути
        _pre = []
        for nm, F, n_ in (('H1', F1, 21), ('H4', F4, 21)):
            cand = [f for f in F if f['dir'] == -sd and f['inv_t'] is None and ((f['lo'] > price) if sd == 1 else (f['hi'] < price))]
            if cand:
                f = min(cand, key=lambda z: z['lo']) if sd == 1 else max(cand, key=lambda z: z['hi'])
                lvl = f['lo'] if sd == 1 else f['hi']
                pre = ''
                if tp is not None:
                    pre = ', до цели 2R' if ((lvl < tp) if sd == 1 else (lvl > tp)) else ', за целью 2R'
                _pre.append(pre)
                A_(n_, True, f'встречный {nm} {rng(f)}{pre}')
        # УСИЛИТЕЛЬ (тест Dukascopy 2024–26: Тип A 71% против 53%, Тип C 74% против 51%): встречный FVG есть, но ЗА целью 2R, между входом и целью — нет
        if tp is not None:
            _far = bool(_pre) and all(x == ', за целью 2R' for x in _pre)
            A_(24, _far, 'встречный FVG за целью 2R, до цели чисто (усилитель)' if _far else 'встречного FVG за целью 2R (при чистом пути) нет')
        # H4 встречный с реакцией (касание + отскок)
        r4 = [f for f in F4 if f['dir'] == -sd and f['inv_t'] is None and f['reject']]
        if r4:
            A_(15, True, f'H4 встречный с реакцией {rng(r4[-1])}')
        # встречный H1, образованный внутри бокса (Азия / Лондон)
        if box_a is not None:
            ia = [f for f in F1 if f['dir'] == -sd and f['inv_t'] is None and box_a <= f['t'] < box_b]
            A_(18, ia, ('встречный H1 внутри бокса ' + rng(ia[-1])) if ia else 'встречного H1 внутри бокса нет')
        # встречный H1, образованный выносом
        if sweep_t0 is not None:
            t0 = sweep_t0.floor('1h') - pd.Timedelta(hours=1)
            sw = [f for f in F1 if f['dir'] == -sd and f['inv_t'] is None and f['t'] >= t0]
            A_(14, sw, ('вынос образовал встречный H1 ' + rng(sw[-1])) if sw else 'вынос встречного H1 не образовал')
    except Exception:
        pass
    if typ == 'C':
        mp = {15: 11, 24: 12}
        out = [dict(x, n=mp.get(x['n'], 0)) for x in out]
    return out


def _strong(o, h, l, c, sd):
    rng = h - l
    return (c - o) * sd > 0 and rng > 0 and abs(c - o) / rng >= 0.6


def _box(d, date, a, b):
    m = d[(d['rdate'] == date) & (d['rmin'] >= a) & (d['rmin'] < b)]
    return m


def _analyze_C(sym, d, now_utc, off, prev):
    dec = DEC.get(sym, 5)
    fmtp = lambda x: f"{x:.{dec}f}"
    window = 'C'
    if len(d) < 50:
        return dict(error='no_data')
    loc = d.index + pd.Timedelta(hours=off)
    d['rdate'] = [x.date() for x in loc]
    d['rmin'] = [x.hour * 60 + x.minute for x in loc]
    today = (now_utc + dt.timedelta(hours=off)).date()
    ba, bb = BOX[window]
    wa, wb = WIN[window]

    box = _box(d, today, ba, bb)
    if len(box) < 10:
        return dict(error='no_box')
    boxH, boxL = float(box['High'].max()), float(box['Low'].min())
    price = float(d['Close'].iloc[-1])
    res = dict(sym=sym, window=window, price=round(price, dec), boxH=round(boxH, dec), boxL=round(boxL, dec),
               reasons=[], checked_at=(now_utc + dt.timedelta(hours=off)).strftime('%H:%M'), ck=[1], ckf=[])
    # ck/ckf — номера пунктов чек-листа Типа C (нумерация вкладки «Чек-лист»)

    if prev.get('signal') and prev['signal'].get('date') == str(today) and prev['signal'].get('window') == window:
        sd0 = 1 if prev['signal']['side'] == 'long' else -1
        dirc0 = '▲ LONG' if sd0 == 1 else '🔻 SHORT'
        return _track(res, d, prev['signal'], sd0, dirc0, fmtp)

    rng5 = (d['High'] - d['Low'])
    atr5 = float(rng5.iloc[-14:].mean())

    Dtoday = d[d['rdate'] == today].sort_index()
    if len(Dtoday) < 5:
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ')
    AO, AH, AL, AC = Dtoday['Open'].values, Dtoday['High'].values, Dtoday['Low'].values, Dtoday['Close'].values
    Arm = Dtoday['rmin'].values
    win_idx = [i for i in range(len(Dtoday)) if wa <= Arm[i] < wb]
    if not win_idx:
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ')

    up = [i for i in win_idx if AC[i] > boxH]
    dn = [i for i in win_idx if AC[i] < boxL]
    if not up and not dn:
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ')
    if up and dn:
        if up[-1] > dn[-1]:
            ext, sd = up[-1], -1
        else:
            ext, sd = dn[-1], 1
    elif up:
        ext, sd = up[-1], -1
    else:
        ext, sd = dn[-1], 1
    bias = 'long' if sd == 1 else 'short'
    dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
    _n1 = D1F.get(sym)
    if _n1 and not (prev.get('signal') and prev['signal'].get('date') == str(today)):
        _tr = d1_trend(sym, _n1)
        if _tr is not None and _tr * sd <= 0:
            res['ckf'] = [1]
            _why(res, f'против D1-тренда (SMA D{_n1}: вынос против средней) (закрытие вчера {"ниже" if sd == 1 else "выше"} средней)')
            return _out(res, 'skip', dirc, f'СКИП (против D1-тренда, SMA D{_n1})')
    res['ck'] = [1, 2] + ([3] if (up and dn) else [])

    extreme = float(AL[ext] if sd == 1 else AH[ext])
    res['extreme'] = round(extreme, dec)
    sweep_t = (Dtoday.index[ext] + pd.Timedelta(hours=off)).strftime('%H:%M')
    _bs = pd.Timestamp(dt.datetime.combine(today, dt.time(0, 0)) + dt.timedelta(minutes=ba) - dt.timedelta(hours=off), tz='UTC')
    _be = _bs + dt.timedelta(minutes=bb - ba)
    _sw = Dtoday.index[(dn if sd == 1 else up)[0]]
    res['fx'] = fvg_ctx(sd, d, now_utc, off, extreme, price, _bs, _be, _sw, fmtp, typ='C')

    # opp: до 1 свечи ПРОТИВ направления сделки, ищем от ext назад (вкл.) на 4 свечи —
    # может залезать за начало окна входа (в конец лондонского бокса), как в nyscan3.
    opp = []
    for j in range(ext, max(ext - 4, 0) - 1, -1):
        if (AC[j] - AO[j]) * sd < 0:
            opp.append(j)
    opp = opp[:1]  # nopp=1

    sig = None
    if opp:
        try:
            _mo = max(AO[j] for j in opp) if sd == 1 else min(AO[j] for j in opp)
            if any(i > ext and (AC[i] - _mo) * sd > 0 and (AC[i] - AO[i]) * sd > 0 for i in win_idx):
                res['ck'] = sorted(set(res['ck'] + [4]))
            if len([j for j in range(ext + 1, len(AO)) if _strong(AO[j], AH[j], AL[j], AC[j], sd)]) >= 2:
                res['ck'] = sorted(set(res['ck'] + [5]))
        except Exception:
            pass
        for i in win_idx:
            if i <= ext:
                continue
            eng = (AC[i] - (max(AO[j] for j in opp) if sd == 1 else min(AO[j] for j in opp))) * sd > 0
            if not eng:
                continue
            if (AC[i] - AO[i]) * sd <= 0:
                continue
            st = [j for j in range(ext + 1, i + 1) if _strong(AO[j], AH[j], AL[j], AC[j], sd)]
            if len(st) < 2:
                continue
            je = st[0] + 1
            if je >= len(Dtoday) or je <= ext:
                continue
            entry = float(AO[je])
            stop = extreme - sd * 0.05 * atr5
            R = abs(entry - stop)
            if R <= 0:
                continue
            tp = entry + sd * 2 * R
            sig = dict(date=str(today), window=window,
                       time=(Dtoday.index[je] + pd.Timedelta(hours=off)).strftime('%H:%M'),
                       t_utc=str(Dtoday.index[je]), entry=round(entry, dec), stop=round(stop, dec),
                       tp=round(tp, dec), side=bias)
            res['ck'] = sorted(set(res['ck'] + [4, 5, 6, 7, 8]))
            sig['ck'] = list(res['ck'])
            res['fx'] = fvg_ctx(sd, d, now_utc, off, extreme, price, _bs, _be, _sw, fmtp, tp=tp, typ='C')
            sig['fx'] = res['fx']
            break

    if sig:
        res['signal'] = sig
        res['new_signal'] = True
        return _out(res, 'entry', dirc, f'ВХОД ({sig["time"]}, {fmtp(sig["entry"])})')
    way = 'вниз' if sd == -1 else 'вверх'
    n_st = len([j for j in range(ext + 1, len(AO)) if _strong(AO[j], AH[j], AL[j], AC[j], sd)])
    if not opp:
        return _out(res, 'prep', dirc, f'ВЫНОС (в {sweep_t}, ждём откат и сильную свечу {way})')
    if n_st == 0:
        return _out(res, 'prep', dirc, f'ВЫНОС (в {sweep_t}, ждём две сильные свечи {way})')
    if n_st == 1:
        return _out(res, 'prep', dirc, f'ВЫНОС (в {sweep_t}, ждём вторую сильную свечу {way})')
    return _out(res, 'prep', dirc, f'ВЫНОС (в {sweep_t}, ждём свечу-поглощение {way})')


_AMP_NAMES = {'A': {13: 'батут (H1 FVG)', 14: 'ликвидность на пути', 15: 'по тренду'}, 'C': {11: 'батут (H1 FVG)', 12: 'тренд не против'}}


def finalize_why(res):
    """«Все причины» по итогу (02.10.2026): скип — только причина скипа; в сделке — основание входа;
    TP — коротко; SL — разбор стопа (структура против, нет усилителей, ликвидность за стопом, затяжной боковик)."""
    if not isinstance(res, dict) or res.get('error'): return res
    sig = res.get('signal') or {}
    st, note, why = res.get('line_status'), str(res.get('note') or ''), list(res.get('why') or [])
    if not sig:
        if st == 'skip':
            sk = [w for w in why if w.startswith('Скип')]
            if sk: res['why'] = sk
        return res
    if sig.get('ver') == 2:
        inn = f'вход {sig.get("time", "")} по {sig.get("entry", "")}, стоп {sig.get("stop", "")}, лесенка {sig.get("lstep", 1):g}/{sig.get("llag", 1):g} без TP'
        xt = res.get('exit_time') or ''
        if '→ TP' in note: res['why'] = [f'Закрыта по лесенке в плюсе{(" в " + xt) if xt else ""}: {inn}. {note.split("→")[-1].strip()}.']
        elif '→ SL' in note: res['why'] = [f'Стоп{(" в " + xt) if xt else ""}: {inn}.' + (' Ход сделки: ' + str(res['autopsy']).rstrip('.') + '.' if res.get('autopsy') else '')]
        elif '→ БУ' in note: res['why'] = [f'Закрыта в безубыток: {inn}.']
        elif 'закрыта в 22:00' in note: res['why'] = [f'Закрыта по времени в 22:00 ({note.split("(")[-1].rstrip(")")}): {inn}.']
        else: res['why'] = [f'В сделке: {inn}.']
        return res
    win = sig.get('window') or 'A'
    names = _AMP_NAMES.get(win, _AMP_NAMES['A'])
    pl = [names[n] for n in (sig.get('plus') or []) if n in names]
    wr = sig.get('worse') or []
    side = 'LONG' if sig.get('side') in ('long', 'LONG') else 'SHORT'
    rec, conf = sig.get('struct'), sig.get('sconf')
    cf = f', {conf}' if conf else ''
    if rec == side: stx = f'структура {rec}{cf}: по тренду'
    elif rec and rec != '50/50': stx = f'структура {rec}{cf}: вход против структуры'
    else: stx = 'структура без преимущества'
    amp = ('усилители: ' + ', '.join(pl)) if pl else 'усилителей не было'
    if wr: amp += '; ухудшитель №' + _nums(wr)
    inn = f'вход {sig.get("time", "")} по {sig.get("entry", "")}, вероятность {sig.get("prob", "—")}; {amp}; {stx}'
    xt = res.get('exit_time') or ''
    if '→ TP' in note:
        res['why'] = [f'Цель {sig.get("rr", 2):g}R достигнута{(" в " + xt) if xt else ""}: {inn}.']
        res.pop('sl_why', None)
    elif '→ SL' in note:
        miss = []
        if rec and rec not in (side, '50/50'): miss.append(f'вход против структуры (рекомендация {rec}{cf})')
        if not pl: miss.append('усилителей не было')
        if wr: miss.append('был ухудшитель №' + _nums(wr) + ' (ликвидность у стороны выноса)')
        if sig.get('prob') in ('низкая', 'средняя'): miss.append(f'вероятность была {sig.get("prob")}')
        lx = sig.get('liqx')
        if lx: miss.append(f'неснятая ликвидность {lx["name"]} {lx["p"]} всего в {lx["dR"]:.1f}R за стопом — цена пошла её снимать')
        if (sig.get('swn') or 0) > 20: miss.append(f'затяжной боковик после выноса: {sig["swn"]} свечей до триггера')
        txt = f'Стоп{(" в " + xt) if xt else ""} (вход {sig.get("time", "")} по {sig.get("entry", "")}). Причины: ' + ('; '.join(miss) if miss else 'все условия были выполнены — стоп в рамках статистики') + '.'
        if res.get('autopsy'): txt += ' Ход сделки: ' + str(res['autopsy']).rstrip('.') + '.'
        res['why'] = [txt]; res.pop('sl_why', None)
    elif '→ БУ' in note:
        res['why'] = [f'Закрыта в безубыток после достижения уровня БУ: {inn}.']
        res.pop('sl_why', None)
    elif 'закрыта в 22:00' in note:
        res['why'] = [f'Закрыта по времени в 22:00 ({note.split("(")[-1].rstrip(")")}): {inn}.']
        res.pop('sl_why', None)
    else:
        res['why'] = [f'В сделке: {inn}.']
    return res



LEGACY_A = False   # True — старая логика Типа A (v77, 2R); с 01.10.2026 по умолчанию S1


def analyze(sym, d, window, now_utc, off, prev=None, h1=None):
    """d — 5m OHLC (UTC index) за ~10 дней. prev — прошлое состояние инструмента (для сигнала/TP/SL).
    h1 — часовые бары (UTC, ~40 суток) для цепочки H1 (Тип A, S1). Возвращает dict со статусом в формате Пульта."""
    prev = prev or {}
    if window == 'C':
        return finalize_why(_analyze_C_instant(sym, d, now_utc, off, prev, h1))
    if window == 'A' and not LEGACY_A:
        return finalize_why(_analyze_A_s2(sym, d, now_utc, off, prev, h1))
    dec = DEC.get(sym, 5)
    fmtp = lambda x: f"{x:.{dec}f}"
    d = _completed(d, now_utc, 5).copy()
    if len(d) < 50:
        return dict(error='no_data')
    loc = d.index + pd.Timedelta(hours=off)
    d['rdate'] = [x.date() for x in loc]
    d['rmin'] = [x.hour * 60 + x.minute for x in loc]
    today = (now_utc + dt.timedelta(hours=off)).date()
    ba, bb = BOX[window]
    wa, wb = WIN[window]

    box = _box(d, today, ba, bb)
    pbox = _box(d, prev_trading_date(today), ba, bb)
    if len(box) < 10:
        return dict(error='no_box')
    boxH, boxL = float(box['High'].max()), float(box['Low'].min())
    price = float(d['Close'].iloc[-1])
    res = dict(sym=sym, window=window, price=round(price, dec), boxH=round(boxH, dec), boxL=round(boxL, dec),
               reasons=[], checked_at=(now_utc + dt.timedelta(hours=off)).strftime('%H:%M'), ck=[1], ckf=[])
    # ck/ckf — номера пунктов чек-листа Типа A (нумерация вкладки «Чек-лист»: обязательные → скип-условия → усилители → ½ риска)

    # 1. bias
    bias = None
    if len(pbox) >= 10:
        pH, pL = float(pbox['High'].max()), float(pbox['Low'].min())
        res['prevH'], res['prevL'] = round(pH, dec), round(pL, dec)
        if boxH > pH and boxL < pL: bias = 'skip_envelope'
        elif boxH <= pH and boxL >= pL: bias = 'skip_inside'
        elif boxH > pH: bias = 'long'
        elif boxL < pL: bias = 'short'
    res['bias'] = bias
    if bias == 'skip_envelope':
        res['ckf'] = [2]
        return _out(res, 'skip', '—', 'СКИП (бокс шире вчерашнего с обеих сторон)')
    if bias == 'skip_inside':
        res['ckf'] = [2]
        return _out(res, 'skip', '—', 'СКИП (внутренний день)')
    if bias is None:
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ (нет данных за вчера)')
    sd = 1 if bias == 'long' else -1
    res['ck'] = [1, 2, 4]
    dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
    dirb = dirc  # ИСПРАВЛЕНО 29.09.2026: слово "bias" убрано из текста везде
    side_word = 'лонговый' if sd == 1 else 'шортовый'
    opp_word = 'шортовый' if sd == 1 else 'лонговый'

    # если сигнал уже был — ведём сделку (TP/SL), правила входа больше не пересчитываем
    if prev.get('signal') and prev['signal'].get('date') == str(today) and prev['signal'].get('window') == window:
        return _track(res, d, prev['signal'], sd, dirc, fmtp)

    # ATR
    rng5 = (d['High'] - d['Low'])
    atr5 = float(rng5.iloc[-14:].mean())
    offset_h = '1h' if off == 3 else '2h'
    H1 = _completed(_resample(d, '1h'), now_utc, 60)
    H4 = _completed(_resample(d, '4h', offset_h), now_utc, 240)
    atr1 = float((H1['High'] - H1['Low']).iloc[-14:].mean()) if len(H1) >= 14 else atr5 * 3
    atr4 = float((H4['High'] - H4['Low']).iloc[-14:].mean()) if len(H4) >= 14 else atr1 * 2
    f1 = _fvgs(H1.iloc[-5 * 24:], 0.15 * atr1)   # 5 суток назад, как в боевом коде v73
    f4 = _fvgs(H4, 0.15 * atr4)
    box_start_utc = pd.Timestamp(dt.datetime.combine(today, dt.time(ba // 60, ba % 60)) - dt.timedelta(hours=off), tz='UTC')
    win_start_utc = pd.Timestamp(dt.datetime.combine(today, dt.time(wa // 60, wa % 60)) - dt.timedelta(hours=off), tz='UTC')
    day_ago = pd.Timestamp(now_utc, tz='UTC') - pd.Timedelta(hours=24)

    skips = []

    # окно
    W = d[(d['rdate'] == today) & (d['rmin'] >= wa) & (d['rmin'] < wb)]
    O, Hh, Ll, C = W['Open'].values, W['High'].values, W['Low'].values, W['Close'].values
    up = [i for i in range(len(W)) if C[i] > boxH]
    dn = [i for i in range(len(W)) if C[i] < boxL]
    need, other = (dn, up) if sd == 1 else (up, dn)
    # 2. противоположная сторона снята первой
    if other and (not need or other[0] < need[0]):
        skips.append('противоположная сторона бокса снята первой')
    else:
        # вынос ТЕНЬЮ противоположной стороны раньше нашего выноса — тоже снятие (тест 2024–26: WR 17–21% vs 40–44%)
        _ow = [i for i in range(len(W)) if (Hh[i] > boxH if sd == 1 else Ll[i] < boxL)]
        if _ow and (not need or _ow[0] < need[0]):
            skips.append('противоположная сторона бокса снята тенью первой')

    _bs = pd.Timestamp(dt.datetime.combine(today, dt.time(0, 0)) + dt.timedelta(minutes=ba) - dt.timedelta(hours=off), tz='UTC')
    _be = _bs + dt.timedelta(minutes=bb - ba)
    _ex = float(Ll[need[-1]] if sd == 1 else Hh[need[-1]]) if need else None
    _sw = W.index[need[0]] if need else None
    res['fx'] = fvg_ctx(sd, d, now_utc, off, _ex, price, _bs, _be, _sw, fmtp)
    if skips:
        res['ckf'] = [5]
        short = [re.sub(r'\s*\([^)]*\d[^)]*\)', '', x) for x in skips[:2]]
        return _out(res, 'skip', dirb, f'СКИП ({"; ".join(short)})', skips)
    res['ck'] = [1, 2, 4, 5]
    if not need:
        return _out(res, 'watch', dirb, 'НАБЛЮДАЕМ')
    res['ck'] = [1, 2, 3, 4, 5]

    # 3. вынос подтверждён закрытием
    ext = need[-1]
    # v75 (28.09.2026): стоп = хай/лоу ТОЛЬКО последней подтверждающей свечи (ext),
    # а не истинный экстремум всего сегмента выноса (было в v73/v74) — решение
    # принято по бэктесту 2024-2026, см. «трейдинг/решение-стоп-v75.md».
    extreme = float(Ll[ext] if sd == 1 else Hh[ext])
    res['extreme'] = round(extreme, dec)
    sweep_t = (W.index[need[0]] + pd.Timedelta(hours=off)).strftime('%H:%M')

    # 4. выкуп
    after = list(range(ext + 1, len(W)))
    if len(after) > 24:
        st_all = [j for j in after[:24] if _strong(O[j], Hh[j], Ll[j], C[j], sd)]
        if len(st_all) < 2:
            res['ckf'] = [9]
            return _out(res, 'skip', dirb, 'СКИП (выкуп не сформировался за 2 часа)')
    st = [j for j in after if _strong(O[j], Hh[j], Ll[j], C[j], sd)]
    edge = boxL if sd == 1 else boxH
    back = any(((C[j] >= edge) if sd == 1 else (C[j] <= edge)) or
               abs(C[j] - extreme) >= 0.3 * abs(edge - extreme) for j in after)
    if back: res['ck'] = sorted(set(res['ck'] + [6]))
    if len(st) >= 2: res['ck'] = sorted(set(res['ck'] + [8]))

    # m5 встречный FVG в выносных свечах (последние 5 до ext) должен быть инвертирован телом
    lo5 = max(0, need[0] - 4)
    m5_block = None
    for k in range(lo5 + 1, ext + 1):
        if k + 1 >= len(W): break
        if sd == 1 and Ll[k - 1] > Hh[k + 1]:
            zlo, zhi = Hh[k + 1], Ll[k - 1]
            if not any(C[j] > zhi for j in range(k + 2, len(W))): m5_block = (zlo, zhi)
        if sd == -1 and Hh[k - 1] < Ll[k + 1]:
            zlo, zhi = Hh[k - 1], Ll[k + 1]
            if not any(C[j] < zlo for j in range(k + 2, len(W))): m5_block = (zlo, zhi)

    if not st:
        return _out(res, 'prep', dirc, f'ВЫНОС ({"лоя" if sd == 1 else "хая"} в {sweep_t}, ждём выкуп)')
    if len(st) < 2 or not back:
        return _out(res, 'prep', dirc, 'ВЫНОС (выкуп 1 сильная свеча, ждём вторую)')
    if m5_block:
        return _out(res, 'prep', dirc, 'ВЫНОС (ждём инверсию встречного m5 FVG)')
    res['ck'] = sorted(set(res['ck'] + [10]))

    # 5. вход
    je = st[0] + 1
    if je >= len(W):
        return _out(res, 'prep', dirc, 'ВЫНОС (выкуп подтверждён, ждём свечу входа)')
    entry = float(O[je])
    stop = extreme - sd * 0.05 * atr5
    R = abs(entry - stop)
    if R <= 0:
        return _out(res, 'skip', dirb, 'СКИП (некорректный стоп)')
    tp = entry + sd * 2 * R
    # блок цели 1:2 (встречный H1 FVG без реакции) — v75: только для Типа C.
    # Для Типа A снят по бэктесту 2024-2026 (без него n=890, R=+949, DD=-5R против
    # n=285, R=+297, DD=-5R с ним — см. «трейдинг/решение-стоп-v75.md»).
    if window == 'C':
        react = any(f['dir'] == sd and f['inv_t'] is None and extreme <= f['hi'] and extreme >= f['lo'] - atr1 * 0.2 for f in f1)
        if not react:
            for f in f1:
                if f['dir'] == -sd and f['inv_t'] is None:
                    if sd == 1 and f['lo'] > entry and f['lo'] < tp and (f['lo'] - entry) < 1.9 * R:
                        return _out(res, 'skip', dirb, f'СКИП (встречный H1 FVG до цели 1:2, {fmtp(f["lo"])})')
                    if sd == -1 and f['hi'] < entry and f['hi'] > tp and (entry - f['hi']) < 1.9 * R:
                        return _out(res, 'skip', dirb, f'СКИП (встречный H1 FVG до цели 1:2, {fmtp(f["hi"])})')
    res['ck'] = sorted(set(res['ck'] + [7]))
    sig = dict(date=str(today), window=window, time=(W.index[je] + pd.Timedelta(hours=off)).strftime('%H:%M'),
               t_utc=str(W.index[je]), entry=round(entry, dec), stop=round(stop, dec), tp=round(tp, dec), side=bias,
               ck=list(res['ck']))
    res['fx'] = fvg_ctx(sd, d, now_utc, off, extreme, price, _bs, _be, _sw, fmtp, tp=tp)
    sig['fx'] = res['fx']
    res['signal'] = sig
    res['new_signal'] = True
    return _out(res, 'entry', dirc, f'ВХОД ({sig["time"]}, {fmtp(entry)})')


def _h1_fvgs(h1c):
    atr1 = float((h1c['High'] - h1c['Low']).iloc[-14:].mean())
    return _fvgs(h1c.iloc[-240:], 0.15 * atr1), atr1


def _cft(cf, off):
    try:
        return (pd.Timestamp(cf['t']) + pd.Timedelta(hours=off)).strftime('%d.%m %H:%M')
    except Exception:
        return '?'


def _cfv(cf, sd, entry, tp, off, dec):
    """Встречный H1 FVG на пути к цели — для карточки скипа (09.10.2026): границы, время H1-свечи, вход и цель."""
    try:
        t = (pd.Timestamp(cf['t']) + pd.Timedelta(hours=off)).strftime('%d.%m %H:%M')
    except Exception:
        t = ''
    return dict(lo=round(float(cf['lo']), dec), hi=round(float(cf['hi']), dec), t=t, entry=round(float(entry), dec),
                tp=round(float(tp), dec), side='long' if sd == 1 else 'short')


def _counter_fvg(F1, sd, entry, tp, t_known=None):
    """Встречный H1 FVG внутри пути entry → tp. Не считается: инвертированный (закрытие H1 за ним) и уже ПРОШИТЫЙ фитилём насквозь
    (16.10.2026: XAUUSD C — FVG 4161.03–4163.54 прошит лоем Лондона 4154.96, но закрытия под ним не было — скип был ошибочным).
    21.10.2026 (причина: EURUSD/UK100 C — скип правила №8 пропал задним числом, когда цена дошла до цели и прошила FVG): инверсия и
    прошивка учитываются только если произошли ДО момента решения t_known (H1-свеча закрыта к этому времени); прошивка после сигнала
    скип не отменяет. t_known=None — по всей имеющейся истории (старое поведение, только для диагностики)."""
    def _known(ts):
        if ts is None: return False
        if t_known is None: return True
        return pd.Timestamp(ts) + pd.Timedelta(hours=1) <= pd.Timestamp(t_known)
    for f in F1:
        # 23.10.2026: FVG, сформированный ПОСЛЕ момента решения (третья свеча H1 закрылась позже t_known), сигнал не блокирует
        if t_known is not None and f.get('t') is not None and pd.Timestamp(f['t']) + pd.Timedelta(hours=2) > pd.Timestamp(t_known): continue
        if f['dir'] != -sd or _known(f['inv_t']) or _known(f.get('pierce_t')): continue
        if sd == 1 and f['hi'] > entry and f['lo'] <= tp: return f
        if sd == -1 and f['lo'] < entry and f['hi'] >= tp: return f
    return None


def _hdr(res, d, h1, now_utc, off, today, price, boxH, boxL, fm, end_m):
    """Структура Swing/Sub, ликвидность, позиция цены относительно бокса (общее для типов A и C)."""
    import pult_ctx as X
    ctx = X.build(d, h1, now_utc, off, today, price, _completed, lambda x: _resample(x, '1h'))
    liq = X.liquidity(ctx['h1c'], d, today, off, price)
    sw, sb = ctx['swing'], ctx['sub']
    _dd = ctx.get('dir') or {}
    _ds, _db = _dd.get('swing'), _dd.get('sub')
    _swt = '◆ боковик' if (_ds is not None and _ds['v'] == 'SIDE') else f"{X._arrow(sw['tr'])} {sw['txt']}" + (f" ({sw['brk']})" if sw.get('brk') else '')
    _sbt = '◆ боковик' if (_db is not None and _db['v'] == 'SIDE') else f"{X._arrow(sb['tr'])} {sb['txt']}"
    res['struct'] = dict(swing=_swt, sub=_sbt, rec=ctx['rec'], conf=ctx['conf'], score=ctx['score'],
                         line=X.struct_line(ctx, price, liq, fm))
    try:
        _t3 = X.struct3(((_ds or {}).get('A') or {}).get('lab', []), ((_ds or {}).get('A') or {}).get('pv'))
        res['struct']['s3'] = _t3[0]; res['struct']['s3side'] = _t3[1]; res['struct']['s3n'] = _t3[2]
    except Exception:
        pass
    res['pos'] = X.box_pos(d, today, price, boxH, boxL, end_m)
    return ctx, liq


def _nums(nn):
    return ', '.join(str(n) for n in sorted(set(nn)))


def _why(res, txt, nn=None):
    res.setdefault('why', []).append(txt + (f' (№{_nums(nn)})' if nn else ''))


def _amps_A(res, ctx, liq, sd, boxH, boxL, win_start_utc):
    """Усилители/ухудшитель Типа A: 11 батут, 12 ликвидность на пути (≤30% длины Азии), 13 по тренду; 14 ухудшитель."""
    rngA = max(boxH - boxL, 1e-12)
    F1, _atr1 = _h1_fvgs(ctx['h1c'])
    plus, worse, notes = [], [], []
    for f in F1:
        if f['dir'] != sd or f['inv_t'] is not None or f['t'] >= win_start_utc: continue
        if f['touch_t'] is not None and f['touch_t'] < win_start_utc: continue
        if sd == 1 and f['hi'] <= boxL and boxL - f['hi'] <= 0.5 * rngA: plus.append(13); notes.append(f'батут: нетронутый H1 FVG под лоем Азии ({f["lo"]:.5g}–{f["hi"]:.5g})'); break
        if sd == -1 and f['lo'] >= boxH and f['lo'] - boxH <= 0.5 * rngA: plus.append(13); notes.append(f'батут: нетронутый H1 FVG над хаем Азии ({f["lo"]:.5g}–{f["hi"]:.5g})'); break
    if sd == 1:
        path = [x for x in liq if x['kind'] == 'hi' and 0 < x['p'] - boxH <= 0.3 * rngA]
        sidew = [x for x in liq if x['kind'] == 'lo' and 0 < boxL - x['p'] <= 0.3 * rngA]
    else:
        path = [x for x in liq if x['kind'] == 'lo' and 0 < boxL - x['p'] <= 0.3 * rngA]
        sidew = [x for x in liq if x['kind'] == 'hi' and 0 < x['p'] - boxH <= 0.3 * rngA]
    if path: plus.append(14); notes.append(f'ликвидность на пути в пределах 30% Азии: {path[0]["name"]} {path[0]["p"]:.5g}')
    if ctx['rec'] == ('LONG' if sd == 1 else 'SHORT'): plus.append(15); notes.append('сторона по тренду (структура Swing)')
    # 15.10.2026 ухудшитель №17: H1 FVG ПРОТИВ сделки внутри Азии или в пределах 30% её хая/лоя, не пробитый и УЖЕ тестированный ценой до окна входа
    #   (для шорта — бычий FVG, для лонга — медвежий): цена показала желание идти в его сторону, вход идёт против этого движения
    _day0 = win_start_utc - pd.Timedelta(hours=10)      # начало торгового дня (00:00 по Риге): FVG и тест — внутри ЭТОГО дня, не вчерашние
    for f in F1:
        if f['dir'] != -sd or f['inv_t'] is not None or f['t'] >= win_start_utc or f['t'] < _day0: continue
        if f['touch_t'] is None or f['touch_t'] >= win_start_utc: continue
        if f.get('pierce_t') is not None and f['pierce_t'] < win_start_utc: continue      # уже прошит фитилём насквозь — не валиден
        if (f['hi'] - f['lo']) < 0.35 * _atr1: continue                                    # короткие FVG (<0,35 ATR H1) не в счёт
        if f['hi'] >= boxL - 0.3 * rngA and f['lo'] <= boxH + 0.3 * rngA:
            worse.append(17); notes.append(f'ухудшитель: тестированный встречный H1 FVG у Азии ({f["lo"]:.5g}–{f["hi"]:.5g}) — цена уже отталкивалась от него')
            break
    if sidew: worse.append(16); notes.append(f'ухудшитель: несобранная ликвидность у стороны выноса в пределах 30% Азии: {sidew[0]["name"]} {sidew[0]["p"]:.5g}')
    return plus, worse, notes, F1


def _prob_set(res, plus, worse, typ='A'):
    import pult_ctx as X
    res['plus'] = list(plus); res['worse'] = list(worse)
    if typ == 'A': res['prob'] = X.prob_word(len(plus), len(worse))
    else: res['prob'] = 'высокая' if len(plus) >= 2 else 'средняя' if len(plus) == 1 else 'низкая'


def _m5_gaps(d, off, today, nowm, start_min=180, end_min=780, jump=15):
    """29.10.2026: пропуски M5-свечей инструмента за сегодня в [start_min, min(сейчас, end_min)) по ригийскому времени.
    Пропуск = между соседними закрытыми барами больше jump минут, либо нет баров с начала Азии, либо нет свежих баров до «сейчас».
    Возвращает [(от_мин, до_мин), ...]; пусто — данные сплошные."""
    stop = min(nowm, end_min)
    loc = d.index + pd.Timedelta(hours=off)
    ms = [x.hour * 60 + x.minute for x, y in zip(loc, loc) if x.date() == today and start_min <= x.hour * 60 + x.minute < stop]
    if not ms:
        return [(start_min, stop)] if stop - start_min > jump else []
    out = []
    if ms[0] - start_min > jump - 5: out.append((start_min, ms[0]))
    for a, b in zip(ms, ms[1:]):
        if b - a > jump: out.append((a + 5, b))
    if stop - (ms[-1] + 5) > jump: out.append((ms[-1] + 5, stop))
    return out


def _gaps_txt(gaps):
    h = lambda x: '%02d:%02d' % divmod(int(x), 60)
    return ', '.join(f'{h(a)}–{h(b)}' for a, b in gaps[:3])


A_LATE_MIN = 15   # сигнал A старше N минут к моменту проверки — вход упущен (как в советнике: вход не позже 90 с после открытия свечи); replay аналитики ставит большое значение


def _analyze_A_s2(sym, d, now_utc, off, prev, h1):
    """Тип A v2.03 (28.10.2026) = правила советника PultTraderAC_v1_06 (модуль pult_a2). Чек-лист A v2.03: 1 Азия 03:00–10:00; 2 вынос границы Азии 10:00–13:00;
    3 вынос к сигналу 2,4–3,0 ATR (если вынос хоть раз ушёл за 3,0 ATR до 13:00 — день пропущен окончательно); 4 инверсия ближайшего к экстремуму M5 FVG выноса; 5 стоп 0,25–3,5 ATR (экстремум±0,5 ATR); 6 FB (хай/лой 2 прошлых дней дальше 3 ATR); 7 FAa (нет инвертированного H1 FVG в Азии); 8 вход до 13:00.
    Выход: лесенка 2/2 без TP (+2R стоп в БУ, +4R в +2R …), 22:00 Рига."""
    import pult_a2 as A2
    dec = DEC.get(sym, 5)
    fmtp = lambda x: f"{x:.{dec}f}"
    dall = d[d.index <= pd.Timestamp(now_utc, tz='UTC')]
    d = _completed(d, now_utc, 5).copy()
    if len(d) < 50:
        return dict(error='no_data')
    nl = now_utc + dt.timedelta(hours=off)
    today = nl.date(); nowm = nl.hour * 60 + nl.minute
    loc = d.index + pd.Timedelta(hours=off)
    d['rdate'] = [x.date() for x in loc]
    d['rmin'] = [x.hour * 60 + x.minute for x in loc]
    box = _box(d, today, 180, 600)
    if len(box) < 10:
        return dict(error='no_box')
    boxH, boxL = float(box['High'].max()), float(box['Low'].min())
    price = float(d['Close'].iloc[-1])
    res = dict(sym=sym, window='A', price=round(price, dec), boxH=round(boxH, dec), boxL=round(boxL, dec),
               reasons=[], checked_at=nl.strftime('%H:%M'), ck=[1], ckf=[], why=[], ckv=4, plus=[], worse=[], prob='—')
    try:
        ctx, liq = _hdr(res, d, h1, now_utc, off, today, price, boxH, boxL, fmtp, 600)
    except Exception as e:
        print('hdr A failed', sym, e)
    if prev.get('signal') and prev['signal'].get('date') == str(today) and prev['signal'].get('window') == 'A':
        sg = prev['signal']
        sd = 1 if sg.get('side') == 'long' else -1
        dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
        res['why'] = list(sg.get('why') or [])
        return _close_why(_track(res, d, sg, sd, dirc, fmtp, live=dall))
    # 29.10.2026 (идея владельца): после скипа (или закрытия окна 13:00) карточка A замораживается — вынос/ATR/причины больше не пересчитываются
    # (GBPUSD 29.10: к концу окна ATR сжался, вынос «вырос» до 2,68 ATR, хотя в момент инверсии был 1,71)
    if prev.get('a_frozen') and prev.get('window') == 'A' and prev.get('date', str(today)) == str(today):
        return dict(prev)
    # 29.10.2026 (решение владельца): если у инструмента были пропуски M5-свечей (MT5 не был подключён / фид не доехал) — ничего не считаем:
    # ни скипа, ни выноса, ни сигнала; пишем только «график не был доступен» и промежуток. Статус вернётся сам, когда свечи долетят.
    # Только для живого режима (повтор аналитики по истории не трогаем).
    try:
        live_mode = (dt.datetime.utcnow() - now_utc.replace(tzinfo=None)).total_seconds() < 3 * 3600
    except Exception:
        live_mode = False
    if live_mode and 600 <= nowm < 1320:
        gaps = _m5_gaps(d, off, today, nowm)
        if gaps:
            txt = _gaps_txt(gaps)
            res['gaps'] = [[a, b] for a, b in gaps]
            _why(res, f'График не был доступен {txt} — вынос, скип и сигнал не считаем, пока свечи не восстановятся')
            return _out(res, 'watch', '—', f'НАБЛЮДАЕМ — график не был доступен {txt}')
    live_open = None
    if len(dall) > len(d):
        fo = dall[dall.index > d.index[-1]]
        if len(fo): live_open = (fo.index[0], float(fo['Open'].iloc[0]))
    r = A2.scan(d, today, off, nowm, _fvgs, live_open=live_open)
    if r['st'] == 'nodata':
        _why(res, 'Азия ещё не сформирована')
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ (Азия формируется)')
    res['boxH'], res['boxL'] = round(r['boxH'], dec), round(r['boxL'], dec)
    res['ck'] = list(r.get('ck') or [1])
    sd = r.get('sd') or 0
    dirc = '—' if not sd else ('▲ LONG' if sd == 1 else '🔻 SHORT')
    if sd:
        res['extreme'] = round(r['ext'], dec)
        _why(res, f'Вынос {"лоя" if sd == 1 else "хая"} Азии в {r["sweep_time"]}, к сигналу {r["sw"]:.2f} ATR', [2, 3])
    if r['st'] == 'watch':
        _why(res, 'Ждём вынос границы Азии (10:00–13:00)')
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ' if nowm >= 600 else 'НАБЛЮДАЕМ (ждём 10:00)')
    if r['st'] == 'skip':
        res['ckf'] = list(r.get('ckf') or []); res['reasons'] = [r['why']]
        _why(res, 'Скип: ' + r['why'], res['ckf'])
        res['a_frozen'] = True
        return _out(res, 'skip', dirc, f'СКИП ({r.get("short") or r["why"]})')
    if r['st'] == 'prep':
        sw_ = r.get('sw'); inb = sw_ is not None and A2.MINSW <= sw_ < A2.MAXSW
        if inb:
            sub = f'FVG уже пробит в {r["fvg_brk"]}, ждём новый' if r.get('fvg_brk') else 'ждём закрытие M5 за FVG' if r.get('fvg_now') else 'нет FVG M5 — ждём появления'
        elif sw_ is not None and sw_ >= A2.MAXSW:
            sub = f'вынос {sw_:.2f} ATR больше {A2.MAXSW:g}'.replace('.', ',', 1) if False else f'вынос больше {A2.MAXSW:g} ATR'
        else:
            sub = 'недостаточный вынос — ждём коридор'
        # 03.12.2026: в Telegram перед входом отдельный этап «ждём инверсию FVG» (есть M5 FVG выноса в коридоре) — время подготовиться
        _tgA = 'ВЫНОС — ждём инверсию FVG' if (inb and r.get('fvg_now') and not r.get('fvg_brk')) else None
        return _out(res, 'prep', dirc, f'ВЫНОС ({"лоя" if sd == 1 else "хая"} Азии в {r["sweep_time"]}): {sub}', tg=_tgA)
    if r['st'] == 'wait_entry':
        return _out(res, 'prep', dirc, 'ВЫНОС (инверсия FVG есть, ждём свечу входа)')
    # entry
    t_in = r['t_in']
    try:
        late = (pd.Timestamp(now_utc, tz='UTC') - t_in).total_seconds() > A_LATE_MIN * 60
    except Exception:
        late = False
    if late:
        t = f'сигнал был в {(t_in + pd.Timedelta(hours=off)).strftime("%H:%M")} — вход упущен'
        res['ckf'] = [8]; res['reasons'] = [t]; _why(res, 'Скип: ' + t, [8]); res['a_frozen'] = True
        return _out(res, 'skip', dirc, f'СКИП ({t})')
    entry, stop, R = r['entry'], r['stop'], r['R']
    end_utc = pd.Timestamp(dt.datetime.combine(today, dt.time(22, 0)) - dt.timedelta(hours=off), tz='UTC')
    sig = dict(date=str(today), window='A', time=(t_in + pd.Timedelta(hours=off)).strftime('%H:%M'), t_utc=str(t_in),
               entry=round(entry, dec), stop=round(stop, dec), tp=round(entry + sd * 4 * R, dec), side='long' if sd == 1 else 'short',
               be_at=round(entry + sd * A2.LAD_STEP * R, dec), rr=4.0, trail=1, lstep=A2.LAD_STEP, llag=A2.LAD_LAG, ver=2,
               end_utc=str(end_utc), ck=list(res['ck']), plus=[], worse=[], prob='—', sw=round(r['sw'], 2))
    res['signal'] = sig; res['new_signal'] = True
    _why(res, f'ВХОД {sig["time"]}: вынос {r["sw"]:.2f} ATR, инверсия M5 FVG, стоп {fmtp(stop)} (экстремум ± 0,5 ATR), лесенка 2/2 без TP; выполнены пункты ' + _nums(res['ck']))
    sig['why'] = list(res.get('why') or [])
    return _out(res, 'entry', dirc, f'ВХОД ({sig["time"]}, {fmtp(entry)})')


def _analyze_A_s1(sym, d, now_utc, off, prev, h1):
    """Тип A (S1, правка 01.10.2026): без цепочки H1, цель 2R, встречный H1 FVG внутри 1:2 = СКИП,
    усилители (батут, ликвидность на пути ≤30% Азии, по тренду) и ухудшитель (ликвидность у стороны выноса).
    Нумерация пунктов — вкладка «Чек-лист» Типа A: основные 1–9 (№3 — противоположная сторона бокса Азии не снята раньше нужного выноса; №5 — вынос ≥0,5 ATR M5, с 07.10.2026; №6 — V-разворот ≤7 значимых свечей), условия входа 10–12, усилители 13–15, ухудшители 16 и 17."""
    import pult_s1 as S1
    dec = DEC.get(sym, 5)
    fmtp = lambda x: f"{x:.{dec}f}"
    d = _completed(d, now_utc, 5).copy()
    if len(d) < 50:
        return dict(error='no_data')
    loc = d.index + pd.Timedelta(hours=off)
    d['rdate'] = [x.date() for x in loc]
    d['rmin'] = [x.hour * 60 + x.minute for x in loc]
    today = (now_utc + dt.timedelta(hours=off)).date()
    nowm = (now_utc + dt.timedelta(hours=off)).hour * 60 + (now_utc + dt.timedelta(hours=off)).minute
    ba, bb = BOX['A']
    box = _box(d, today, ba, bb)
    pbox = _box(d, prev_trading_date(today), ba, bb)
    if len(box) < 10:
        return dict(error='no_box')
    boxH, boxL = float(box['High'].max()), float(box['Low'].min())
    price = float(d['Close'].iloc[-1])
    res = dict(sym=sym, window='A', price=round(price, dec), boxH=round(boxH, dec), boxL=round(boxL, dec),
               reasons=[], checked_at=(now_utc + dt.timedelta(hours=off)).strftime('%H:%M'), ck=[1], ckf=[], why=[], ckv=3)
    ctx, liq = _hdr(res, d, h1, now_utc, off, today, price, boxH, boxL, fmtp, bb)
    bias = None
    if len(pbox) >= 10:
        pH, pL = float(pbox['High'].max()), float(pbox['Low'].min())
        res['prevH'], res['prevL'] = round(pH, dec), round(pL, dec)
        if boxH > pH and boxL < pL: bias = 'skip_envelope'
        elif boxH <= pH and boxL >= pL: bias = 'skip_inside'
        elif boxH > pH: bias = 'long'
        elif boxL < pL: bias = 'short'
    res['bias'] = bias
    if bias in ('skip_envelope', 'skip_inside'):
        res['ckf'] = [2]
        t = 'бокс Азии шире вчерашнего с обеих сторон' if bias == 'skip_envelope' else 'Азия внутри вчерашней (внутренний день)'
        res['reasons'] = [t]; _why(res, 'Скип: ' + t, [2])
        return _out(res, 'skip', '—', 'СКИП (' + ('бокс шире вчерашнего с обеих сторон' if bias == 'skip_envelope' else 'внутренний день') + ')')
    if bias is None:
        _why(res, 'Нет данных за вчера')
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ (нет данных за вчера)')
    sd = 1 if bias == 'long' else -1
    res['ck'] = [1, 2]
    dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
    _why(res, ('Азия выше вчерашней по хаю — только лонг' if sd == 1 else 'Азия ниже вчерашней по лою — только шорт'), [2])
    win_start = pd.Timestamp(dt.datetime.combine(today, dt.time(10, 0)) - dt.timedelta(hours=off), tz='UTC')
    plus, worse, notes, F1 = _amps_A(res, ctx, liq, sd, boxH, boxL, win_start)
    _prob_set(res, plus, worse)
    for n_t in notes: _why(res, n_t)
    res['ck'] = sorted(set(res['ck'] + plus))

    # сделка уже есть — только ведём (TP 2R / SL / закрытие в 22:00)
    if prev.get('signal') and prev['signal'].get('date') == str(today) and prev['signal'].get('window') == 'A':
        _sg = prev['signal']
        _v = _sg.get('ckv') or 1
        if _v < 3:   # сигнал записан старой нумерацией: v1 (до 06.10, 1–14), v2 (06.10, 1–15) → v3 (с 07.10, 1–16)
            _mv = lambda nn: [(lambda x: x + 1 if x >= 5 else x)(n + 1 if (_v < 2 and n >= 3) else n) for n in (nn or [])]
            _sg['ck'] = _mv(_sg.get('ck')); _sg['plus'] = _mv(_sg.get('plus')); _sg['worse'] = _mv(_sg.get('worse')); _sg['ckv'] = 3
        _pw = prev['signal'].get('why')
        if not _pw:
            _pw = [f'Вынос {"лоя" if sd == 1 else "хая"} Азии, V-разворот, M5 FVG и триггер выполнены — вход в {prev["signal"].get("time", "")} (пункты ' + _nums(prev['signal'].get('ck') or []) + ')']
        res['why'] = list(_pw) + [w for w in (res.get('why') or []) if w not in _pw]
        r_ = _track(res, d, prev['signal'], sd, dirc, fmtp)
        return _close_why(r_)

    # №3 (06.10.2026, обязательный): противоположная сторона бокса Азии (хай для лонга, лой для шорта) не снята раньше нужного выноса —
    # ни тенью, ни телом, в окне 10:00–14:00. Если снята первой — СКИП дня по инструменту (тест 5 лет: 161 сделка отсеяна, WR 40%).
    _wi = np.flatnonzero((d['rdate'].values == today) & (d['rmin'].values >= 600) & (d['rmin'].values < 780))
    _need = _oth = None
    for _g in _wi:
        _hn = (d['Low'].values[_g] < boxL) if sd == 1 else (d['High'].values[_g] > boxH)
        _ho = (d['High'].values[_g] > boxH) if sd == 1 else (d['Low'].values[_g] < boxL)
        if _hn and _need is None: _need = _g
        if _ho and _oth is None: _oth = _g
        if _need is not None or _oth is not None: break
    if _oth is not None and (_need is None or _oth < _need):
        _t_oth = (d.index[_oth] + pd.Timedelta(hours=off)).strftime('%H:%M')
        t = f'противоположная сторона бокса Азии ({"хай" if sd == 1 else "лой"}) снята раньше нужного выноса в {_t_oth}'
        res['ckf'] = [3]; res['reasons'] = [t]; _why(res, 'Скип: ' + t, [3])
        return _out(res, 'skip', dirc, f'СКИП (противоположная сторона Азии снята первой в {_t_oth})')
    res['ck'] = sorted(set(res['ck'] + [3]))
    r = S1.analyze_day(d, today, off, sd, h1)
    if r['start'] is None:
        if nowm >= 780:
            res['ckf'] = [10]; res['reasons'] = ['вынос не случился до 13:00']; _why(res, 'Скип: вынос не случился до 13:00', [10])
            return _out(res, 'skip', dirc, 'СКИП (вынос не случился до 13:00)')
        return _out(res, 'watch', dirc, 'НАБЛЮДАЕМ')
    sweep_t = (d.index[r['start']] + pd.Timedelta(hours=off)).strftime('%H:%M')
    res['ck'] = sorted(set(res['ck'] + [4]))
    _why(res, f'Вынос {"лоя" if sd == 1 else "хая"} Азии в {sweep_t}', [4])
    c = r['cand']
    if c is None:
        res['extreme'] = round(sd * (r['last_ext_f'] if r.get('last_ext_f') is not None else 0), dec)
        _sa = r.get('last_sw_atr')
        if _sa is not None and _sa >= S1.MAXSIG:   # 26.10.2026: вынос только растёт — любой будущий сигнал будет ≥ MAXSIG, значит скип дня сразу (результаты те же, статус раньше)
            t = f'вынос {_sa:.2f} ATR — больше {S1.MAXSIG:g} ATR'
            res['ckf'] = [5]; res['reasons'] = [t]; _why(res, 'Скип: ' + t, [5])
            return _out(res, 'skip', dirc, f'СКИП (вынос {_sa:.2f} ATR > {S1.MAXSIG:g} ATR)')
        if _sa is not None:
            if _sa >= S1.MINSIG:
                res['ck'] = sorted(set(res['ck'] + [5])); _why(res, f'Вынос {_sa:.2f} ATR — не меньше {S1.MINSIG:g} ATR (и меньше {S1.MAXSIG:g})', [5])
            else:
                _why(res, f'Вынос пока {_sa:.2f} ATR — меньше {S1.MINSIG:g} ATR: к моменту сигнала нужен вынос ≥{S1.MINSIG:g} ATR, иначе скип дня', [5])
        if nowm >= 780:
            res['ckf'] = [10]; res['reasons'] = ['вход не случился до 13:00']; _why(res, 'Скип: условия входа не выполнены до 13:00', [10])
            return _out(res, 'skip', dirc, 'СКИП (вход не случился до 13:00)')
        return _out(res, 'prep', dirc, f'ВЫНОС ({"лоя" if sd == 1 else "хая"} в {sweep_t}, ждём вход)')
    g = c['g']
    ext = sd * c['ext_f']
    res['extreme'] = round(ext, dec)
    if c.get('small'):   # 16.10.2026, п.5: сигнал сложился при выносе < MINSIG ATR — скип дня по инструменту
        res['ckf'] = [5]; res['ck'] = sorted(set(res['ck'] + [6, 7, 8]))
        t = f'вынос {c.get("sw_atr", 0):.2f} ATR к моменту сигнала — меньше {S1.MINSIG:g} ATR'
        res['reasons'] = [t]; _why(res, 'Скип: ' + t, [5])
        return _out(res, 'skip', dirc, f'СКИП (вынос {c.get("sw_atr", 0):.2f} ATR < {S1.MINSIG:g} ATR)')
    if c.get('big'):     # 25.10.2026, п.5: вынос к моменту сигнала ≥ MAXSIG ATR — скип дня по инструменту
        res['ckf'] = [5]; res['ck'] = sorted(set(res['ck'] + [6, 7, 8]))
        t = f'вынос {c.get("sw_atr", 0):.2f} ATR к моменту сигнала — больше {S1.MAXSIG:g} ATR'
        res['reasons'] = [t]; _why(res, 'Скип: ' + t, [5])
        return _out(res, 'skip', dirc, f'СКИП (вынос {c.get("sw_atr", 0):.2f} ATR > {S1.MAXSIG:g} ATR)')
    res['ck'] = sorted(set(res['ck'] + [5, 6, 7, 8]))
    _why(res, f'Вынос {c.get("sw_atr", 0):.2f} ATR ({S1.MINSIG:g}–{S1.MAXSIG:g}), V-разворот: {c.get("nbars", 0)} значимых свечей (≤{S1.VBARS}), M5 FVG перекрыт, триггер входа (≥3 сильных или откат ≥30%)', [5, 6, 7, 8])
    if g + 1 >= len(d):
        # предварительная проверка №11 по текущей цене (вход будет по открытию следующей свечи): не ждём лишнюю минуту
        e0 = float(d['Close'].iloc[-1]); s0 = ext - sd * S1.BUF * c['atr']; R0 = (e0 - s0) * sd
        if R0 > 0:
            cf0 = _counter_fvg(F1, sd, e0, e0 + sd * S1.RR * R0, d.index[-1] + pd.Timedelta(minutes=5))
            if cf0 is not None:
                res['ckf'] = [11]; res['ck'] = sorted(set(res['ck'] + [9, 10, 12]))   # пройдены все, кроме №11
                t = f'встречный H1 FVG {fmtp(cf0["lo"])}–{fmtp(cf0["hi"])} (H1 свеча {_cft(cf0, off)} Рига) внутри цели 1:2 (по текущей цене {fmtp(e0)})'
                res['reasons'] = [t]; _why(res, 'Скип: ' + t, [11]); res['cfv'] = _cfv(cf0, sd, e0, e0 + sd * S1.RR * R0, off, dec)
                return _out(res, 'skip', dirc, 'СКИП (встречный H1 FVG внутри цели 1:2)')
        return _out(res, 'prep', dirc, 'ВЫНОС (условия входа выполнены, ждём свечу входа)')
    entry = float(d['Open'].iloc[g + 1])
    stop = ext - sd * S1.BUF * c['atr']
    R = abs(entry - stop)
    if (entry - stop) * sd <= 0 or R <= 0:
        return _out(res, 'skip', dirc, 'СКИП (некорректный стоп)')
    tp = entry + sd * S1.RR * R
    cf = _counter_fvg(F1, sd, entry, tp, d.index[g + 1])
    if cf is not None:
        res['ckf'] = [11]; res['ck'] = sorted(set(res['ck'] + [9, 10, 12]))
        t = f'встречный H1 FVG {fmtp(cf["lo"])}–{fmtp(cf["hi"])} (H1 свеча {_cft(cf, off)} Рига) внутри цели 1:2'
        res['reasons'] = [t]; _why(res, 'Скип: ' + t, [11]); res['cfv'] = _cfv(cf, sd, entry, tp, off, dec)
        return _out(res, 'skip', dirc, 'СКИП (встречный H1 FVG внутри цели 1:2)')
    t_in = d.index[g + 1]
    end_utc = pd.Timestamp(dt.datetime.combine(today, dt.time(S1.END_M // 60, S1.END_M % 60)) - dt.timedelta(hours=off), tz='UTC')
    res['ck'] = sorted(set(res['ck'] + [9, 10, 11, 12]))
    liqx = None   # 02.10.2026: ближайшая неснятая ликвидность стороны выноса ЗА стопом (для разбора SL)
    try:
        cl = [x for x in liq if x['kind'] == ('lo' if sd == 1 else 'hi') and (x['p'] - stop) * sd < 0]
        if cl:
            x_ = max(cl, key=lambda z: z['p']) if sd == 1 else min(cl, key=lambda z: z['p'])
            dR = abs(x_['p'] - stop) / R
            if dR <= 1.5: liqx = dict(name=x_['name'], p=round(x_['p'], dec), dR=round(dR, 2))
    except Exception:
        liqx = None
    swn = int(g - r['start'] + 1)   # свечей от начала выноса до триггера
    sig = dict(date=str(today), window='A', time=(t_in + pd.Timedelta(hours=off)).strftime('%H:%M'),
               t_utc=str(t_in), entry=round(entry, dec), stop=round(stop, dec), tp=round(tp, dec), side=bias,
               be_at=round(entry + S1.BEF * (tp - entry), dec), rr=S1.RR, end_utc=str(end_utc), ck=list(res['ck']), plus=list(plus), worse=list(worse), prob=res['prob'],
               strong=int(c['strong']), struct=res['struct']['rec'], sconf=res['struct'].get('conf'), sscore=res['struct'].get('score'),
               liqx=liqx, swn=swn, ckv=3)
    res['signal'] = sig
    res['new_signal'] = True
    _why(res, f'ВХОД: вероятность закрытия цели {res["prob"]}; выполнены пункты ' + _nums(res['ck']))
    sig['why'] = list(res.get('why') or [])
    return _out(res, 'entry', dirc, f'ВХОД ({sig["time"]}, {fmtp(entry)})')


def _close_why(res):
    """Причины и анализ ошибок при закрытии сделки (TP / SL / БУ / 22:00): что учтено, что нет."""
    sig = res.get('signal') or {}
    tg = res.get('tg_note') or ''
    if not tg.startswith('ЗАКРЫТА') or not sig or sig.get('ver') == 2: return res
    ck, pl, wr = sig.get('ck') or [], sig.get('plus') or [], sig.get('worse') or []
    base = f'вероятность была {sig.get("prob", "—")}; выполнено: ' + _nums(ck)
    if wr: base += '; ухудшитель №' + _nums(wr)
    res.setdefault('why', []).append(f'{tg.replace("ЗАКРЫТА - ", "Итог ")}: {base}')
    if 'SL' in tg:
        miss = []
        amps_all = [13, 14, 15] if sig.get('window') == 'A' else [11, 12]
        no_amp = [n for n in amps_all if n not in pl]
        if wr: miss.append(f'не избежали ухудшителя №{_nums(wr)}')
        if no_amp: miss.append(f'не было усилителей №{_nums(no_amp)}')
        rec = sig.get('struct')
        side = 'LONG' if sig.get('side') in ('long', 'LONG') else 'SHORT'
        if rec and rec not in (side, '50/50'): miss.append(f'структура рекомендовала {rec} — вход был против')
        res['sl_why'] = ('Разбор SL: ' + ('; '.join(miss) if miss else 'все пункты и усилители были выполнены — стоп в рамках статистики (WR ~78%)') + '.')
        if res.get('autopsy'): res['sl_why'] += ' ' + res['autopsy']
    return res


def _analyze_C_instant(sym, d, now_utc, off, prev, h1):
    """21.10.2026: решения Типа C — по закрытым M5 (без мигания), КРОМЕ момента входа: если вынос уже есть (по закрытым барам),
    а формирующаяся свеча НЕ обновила экстремум выноса и уже дошла до уровня отката 50% — это необратимый факт (уровень считается от
    закрытого экстремума), поэтому вход фиксируем сразу, не дожидаясь закрытия свечи (раньше сигнал опаздывал до 5 минут).
    Если формирующаяся свеча обновила экстремум — ждём её закрытия, как и прежде."""
    res = _analyze_C2(sym, d, now_utc, off, prev, h1)
    try:
        if res.get('error') or res.get('signal') or (prev or {}).get('signal'): return res
        if res.get('line_status') != 'prep' or res.get('extreme') is None: return res
        dall = d[d.index <= pd.Timestamp(now_utc, tz='UTC')]
        done = _completed(d, now_utc, 5)
        if not len(dall) or not len(done) or dall.index[-1] <= done.index[-1]: return res
        # 23.10.2026: формирующаяся свеча M10 = уже закрытая половина (M5) + текущая M5
        g10 = dall.index[-1].floor(f'{C_TF}min')
        fb = dall[dall.index >= g10]; ext_ = float(res['extreme'])
        fbH = float(fb['High'].max()); fbL = float(fb['Low'].min())
        short = 'SHORT' in str(res.get('direction') or '')
        # уровень отката 20% от закрытого экстремума (бокс — по закрытым барам); без предрасчёта pend (он не учитывает открытие свечи выше уровня)
        if short:
            lvl_ = ext_ - C_LVL * (ext_ - float(res['boxH']))
            ok = (ext_ - float(res['boxH'])) > 0 and fbH <= ext_ and fbL <= lvl_
        else:
            lvl_ = ext_ + C_LVL * (float(res['boxL']) - ext_)
            ok = (float(res['boxL']) - ext_) > 0 and fbL >= ext_ and fbH >= lvl_
        if not ok: return res
        now2 = (dall.index[-1] + pd.Timedelta(minutes=5, seconds=41)).tz_convert('UTC').tz_localize(None).to_pydatetime()
        r2 = _analyze_C2(sym, d, now2, off, prev, h1, form=True)
        if r2.get('error') or not r2.get('signal'): return res   # мгновенно — только ВХОД (он залипает через prev); скипы ждут закрытия свечи, чтобы не мигали
        r2['checked_at'] = res.get('checked_at'); r2['price'] = res.get('price')
        return r2
    except Exception as ex:
        print('instant C failed', sym, ex)
        return res


# 24.10.2026: издержки Типа C в единицах цены = минимальный спред + комиссия $6/лот (индексы без комиссии). Стоп меньше издержек — СКИП (k=1)
C_COST = {'XAUUSD': 0.22, 'EURUSD': 0.00013, 'GBPUSD': 0.00014, 'AUDUSD': 0.00014, 'EURGBP': 0.000135, 'US500': 0.4, 'GER40': 0.8, 'UK100': 1.0}
C_MAXSTOP = 0.7   # 24.10.2026: стоп не шире 0,7 ATR(M10) (было 1,0 с 23.10) — иначе СКИП; с 26.10.2026 нижний порог 0,25 ATR убран (остался спред+комиссия)
C_TRAIL = True   # 23.10.2026: Тип C без TP — БУ на +1R, дальше стоп ступеньками по 1R (на +2R стоп +1R, на +3R стоп +2R …), выход 22:00
C_BUYSP = {'US500': 0.5, 'GER40': 1.3, 'UK100': 1.5}   # 30.10.2026: типичный спред на покупку (ask = bid + спред): советник не ставит BUY STOP, если ask уже на/выше уровня (19.10 GER40 17:00); для продаж сравнение по bid
C_LVL = 0.5   # 28.10.2026: уровень входа C = 50% длины выноса (C v1.11, было 20%)
C_COSTK = 3.0   # 28.10.2026: стоп не меньше 3× (спред+комиссия) (C v1.11)
C_TPREF = 4.0   # 28.10.2026: TP нет (лесенка 1/1); 4R — только для проверки встречного H1 FVG
C_BLOCK = (1020, 30)   # 08.11.2026: слот без входов C 17:00–17:29 Рига (= 10:00–10:29 Нью-Йорк, выход данных США); сдвигается вместе с окном C (как советник C_BlockFrom/C_BlockLen). MT5: ΣR 47,7→62,2, DD 12,0→8,4R
C_TF = 10   # 23.10.2026: Тип C — вынос, экстремум и пороги считаются по свечам M10 (вход по касанию и сопровождение — по M5)


def _c10_frame(d5, box, today, wa, form):
    """M10-свечи для Типа C: бокс Лондона (из M5 бокса) + свечи дня с окна выноса. Последняя свеча берётся только закрытой
    (обе M5), а при form=True — и формирующаяся (для мгновенного входа по касанию)."""
    k5 = C_TF // 5
    def agg(g):
        if not len(g): return pd.DataFrame(columns=['Open', 'High', 'Low', 'Close', 'rdate', 'rmin'])
        key = (g['rmin'] // C_TF).values
        us = list(dict.fromkeys(key)); rows = []; ix = []
        for j, u in enumerate(us):
            x = g[key == u]
            if j == len(us) - 1 and len(x) < k5 and not form: continue
            rows.append((float(x['Open'].iloc[0]), float(x['High'].max()), float(x['Low'].min()), float(x['Close'].iloc[-1]), today, int(u) * C_TF))
            ix.append(x.index[0].floor(f'{C_TF}min'))
        return pd.DataFrame(rows, index=pd.DatetimeIndex(ix), columns=['Open', 'High', 'Low', 'Close', 'rdate', 'rmin'])
    day = d5[(d5['rdate'] == today) & (d5['rmin'] >= wa) & (d5['rmin'] < 1320)]
    box10 = agg(box)
    return pd.concat([box10, agg(day)]), box10


def _analyze_C2_core(sym, d, now_utc, off, prev, h1, form=False):
    """Тип C (новые правила 01.10.2026). Бокс Лондона 11:00–16:25, вход 16:30–18:30. Вынос — только ЗАКРЫТИЕМ M10-свечи
    телом за границей бокса (тень не считается, с 26.10.2026): вниз → лонг, вверх → шорт (вчерашний Лондон не важен). ≤4 свечей выноса (доджи не считаются), широкий M5 FVG
    (≥2× средней свечи Лондона) в 3 свечах перед экстремумом — СКИП; вход ВСЕГДА на откате 20% длины выноса
    (с 08.10.2026; поглощение свечи выноса отменено), с 26.10.2026 вход только по цене ВНЕ границ бокса (откат внутри бокса не берём,
    ждём следующий откат от нового экстремума), стоп за экстремумом +0,1R любого размера (не меньше спреда+комиссии, не больше 0,7 ATR),
    цель 3R, БУ на 50% пути, встречный H1 FVG внутри 1:3 — СКИП.
    Нумерация: основные 1–6, скипы 7–10, усилители 11–12."""
    dec = DEC.get(sym, 5)
    fmtp = lambda x: f"{x:.{dec}f}"
    # 08.10.2026: вынос и вход ловим ВНУТРИ свечи — кроме закрытых баров берём ещё формирующийся (его High/Low уже пришли из MT5)
    dall = d[d.index <= pd.Timestamp(now_utc, tz='UTC')].copy()
    d = _completed(d, now_utc, 5).copy()
    if len(d) < 50:
        return dict(error='no_data')
    loc = d.index + pd.Timedelta(hours=off)
    d['rdate'] = [x.date() for x in loc]
    d['rmin'] = [x.hour * 60 + x.minute for x in loc]
    today = (now_utc + dt.timedelta(hours=off)).date()
    nl = now_utc + dt.timedelta(hours=off)
    nowm = nl.hour * 60 + nl.minute
    (ba, bb), (wa, wb) = c_win(today)    # 26.10.2026: сдвиг окна C на −1 ч, когда США на летнем, а Рига на зимнем времени
    box = _box(d, today, ba, bb)
    if len(box) < 10:
        return dict(error='no_box')
    boxH, boxL = float(box['High'].max()), float(box['Low'].min())
    price = float(d['Close'].iloc[-1])
    res = dict(sym=sym, window='C', price=round(price, dec), boxH=round(boxH, dec), boxL=round(boxL, dec),
               reasons=[], checked_at=nl.strftime('%H:%M'), ck=[1, 2], ckf=[], why=[])
    # 23.10.2026: защита от дыры в данных. Бокс Лондона всегда = 65 M5-свечей (11:00–16:20). Если после его закрытия
    # не хватает >=2 свечей (потеря связи MT5/фида), границы бокса неверны -> сигнал не даём (ложный вход GBPUSD 23.10).
    _need = (bb - ba) // 5
    _miss = _need - len(box)
    if nowm >= bb and _miss >= 2 and not (prev.get('signal') and prev['signal'].get('date') == str(today)):
        res['data_gap'] = _miss
        _why(res, f'В боксе Лондона не хватает {_miss} из {_need} свечей M5 — границы неточные')
        return _out(res, 'skip', '—', f'СКИП (нет данных: не хватает {_miss} свечей бокса)')
    # 23.10.2026 (усиление): дыры ПОСЛЕ бокса (16:25 → сейчас, в т.ч. до конца окна) тоже искажают ATR(M10) и вход.
    # Считаем пропуски только ВНУТРИ диапазона (между первой и последней пришедшей свечой), чтобы задержка свежей свечи не мешала.
    if nowm > bb and not (prev.get('signal') and prev['signal'].get('date') == str(today)):
        _post = sorted(int(x) for x, dd in zip(d['rmin'], d['rdate']) if dd == today and bb <= x < min(nowm, wb + 5))
        if len(_post) >= 2:
            _gm = (_post[-1] - _post[0]) // 5 + 1 - len(_post)
            if _gm >= 3:
                res['data_gap'] = _gm
                _why(res, f'После бокса пропущено {_gm} свечей M5 — данные неполные')
                return _out(res, 'skip', '—', f'СКИП (нет данных: пропущено {_gm} свечей M5)')
    ctx, liq = _hdr(res, d, h1, now_utc, off, today, price, boxH, boxL, fmtp, bb)
    if nowm < bb and not (prev.get('signal') and prev['signal'].get('date') == str(today)):
        res['ck'] = [1]
        _why(res, 'Бокс Лондона ещё формируется (до 16:25)')
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ (бокс Лондона формируется)')
    if prev.get('signal') and prev['signal'].get('date') == str(today) and prev['signal'].get('window') == 'C':
        sg = prev['signal']
        sd = 1 if sg.get('side') == 'long' else -1
        dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
        if sg.get('sv') != 2:
            # 02.10.2026: сигналы, выданные до исправления структуры Swing (ложный «слом вверх»), пересчитываем по
            # структуре НА МОМЕНТ ВХОДА: сторона против структуры → по структуре даёт усилитель №12, меняется вероятность
            try:
                import pult_ctx as _X
                cut = pd.Timestamp(sg['t_utc']) + pd.Timedelta(minutes=5)
                cut_n = cut.tz_convert('UTC').tz_localize(None).to_pydatetime() if cut.tzinfo else cut.to_pydatetime()
                c0 = _X.build(d[d.index < cut], h1, cut_n, off, today, float(sg['entry']), _completed, lambda x: _resample(x, '1h'))
                pl = [x for x in (sg.get('plus') or []) if x != 12]
                if c0['rec'] == ('LONG' if sd == 1 else 'SHORT'): pl.append(12)
                sg['plus'] = sorted(pl); sg['struct'] = c0['rec']; sg['sconf'] = c0['conf']; sg['sscore'] = c0['score']
                sg['prob'] = 'высокая' if len(pl) >= 2 else 'средняя' if len(pl) == 1 else 'низкая'
                if 12 in pl: sg['ck'] = sorted(set((sg.get('ck') or []) + [12]))
                else: sg['ck'] = [x for x in (sg.get('ck') or []) if x != 12]
                sg['sv'] = 2
            except Exception as e:
                print('struct fix failed', sym, e)
        _prob_set(res, sg.get('plus') or [], [], 'C')
        return _close_why(_track(res, d, sg, sd, dirc, fmtp, live=dall))
    # 21.10.2026: вынос, откат 50%, вход и скипы считаем ТОЛЬКО по закрытым M5 (как индикатор v37.1+; вход внутри незакрытой
    # свечи давал ложные входы и мигание СКИП→ВЫНОС→ВХОД). Формирующаяся свеча нужна только для цены и для слежения за стопом/целью.
    if len(dall) > len(d):
        res['price'] = round(float(dall['Close'].iloc[-1]), dec)
    # 23.10.2026: дальше — M10 (d5 остаётся M5 для поиска свечи касания и сопровождения)
    d5 = d
    d, box = _c10_frame(d5, box, today, wa, form)
    day = d[d['rdate'] == today]
    win = day[(day['rmin'] >= wa) & (day['rmin'] < 1320)]
    idx = {t: i for i, t in enumerate(d.index)}
    # направление — по первому выносу границы бокса (тело или тень)
    sd = None; g0 = None
    for t, r in win.iterrows():
        dn = r['Close'] < boxL; up = r['Close'] > boxH   # 26.10.2026: вынос = закрытие M10 телом за границей бокса (тень не в счёт)
        if dn or up:
            if dn and up: sd = 1 if r['Close'] < r['Open'] else -1
            else: sd = 1 if dn else -1
            g0 = idx[t]; break
    if sd is None:
        # 23.10.2026: M10 решает вынос только на закрытии обеих M5 — но карточка не должна «молчать» до 10 минут:
        # если уже закрытая M5 окна вышла за границу бокса, показываем ВЫНОС (только статус; экстремум/скипы/вход — по закрытой M10)
        try:
            w5 = d5[(d5['rdate'] == today) & (d5['rmin'] >= wa) & (d5['rmin'] < wb)]
            for t5, r5 in w5.iterrows():
                dn5 = r5['Close'] < boxL; up5 = r5['Close'] > boxH   # 26.10.2026: вынос только закрытием телом за границей бокса
                if dn5 or up5:
                    s5 = (1 if r5['Close'] < r5['Open'] else -1) if (dn5 and up5) else (1 if dn5 else -1)
                    dirc5 = '▲ LONG' if s5 == 1 else '🔻 SHORT'
                    res['early_sweep'] = True
                    res['ck'] = sorted(set(res['ck'] + [3]))
                    _why(res, f'Граница бокса снята в {(t5 + pd.Timedelta(hours=off)).strftime("%H:%M")} (M5), решение по закрытой M10', [3])
                    return _out(res, 'prep', dirc5, f'ВЫНОС ({"лоя" if s5 == 1 else "хая"} бокса, ждём закрытия M10)')
        except Exception as e:
            print('early sweep failed', sym, e)
        _why(res, 'Бокс Лондона 11:00–16:25 сформирован; выноса границы пока нет', [2])
        if nowm >= wb:
            res['ckf'] = [3]; res['reasons'] = ['вынос не случился до 18:30']; _why(res, 'Скип: вынос не случился до 18:30', [3])
            return _out(res, 'skip', '—', 'СКИП (вынос не случился до 18:30)')
        return _out(res, 'watch', '—', 'НАБЛЮДАЕМ')
    dirc = '▲ LONG' if sd == 1 else '🔻 SHORT'
    # 01.12.2026: D1-фильтр Типа C (как в советнике C_D1Filter и в индикаторе): знак (закрытие вчера − среднее N закрытий D1) должен совпасть с направлением; проверяется ДО ширины стопа
    _n1 = D1F.get(sym)
    if _n1 and not ((prev or {}).get('signal') and (prev['signal'] or {}).get('date') == str(today)):
        _tr = d1_trend(sym, _n1)
        if _tr is not None and _tr * sd <= 0:
            res['ckf'] = [1]
            _why(res, f'Скип: против D1-тренда (SMA D{_n1}: вынос против средней) (закрытие вчера {"ниже" if sd == 1 else "выше"} средней)', [1])
            return _out(res, 'skip', dirc, f'СКИП (против D1-тренда, SMA D{_n1})')
    O0, H0, L0, C0 = [d[c].values.astype(float) for c in ('Open', 'High', 'Low', 'Close')]
    if sd == 1: O, H, L, C = O0, H0, L0, C0; lowB = boxL
    else: O, H, L, C = -O0, -L0, -H0, -C0; lowB = -boxH
    n = len(d)
    # усилители C: 10 батут (H1 FVG, от которого пошёл выкуп), 11 тренд / боковик
    F1, atr1 = _h1_fvgs(ctx['h1c'])
    plus = []
    if ctx['rec'] == ('LONG' if sd == 1 else 'SHORT'): plus.append(12)
    ext = L[g0]; ge = g0
    res['ck'] = sorted(set(res['ck'] + [3]))
    _t0 = (d.index[g0] + pd.Timedelta(hours=off)); _t1 = _t0 + pd.Timedelta(minutes=10)
    _why(res, f'Вынос {"лоя" if sd == 1 else "хая"} лондонского бокса: закрытие M10 в {_t1.strftime("%H:%M")} (свеча {_t0.strftime("%H:%M")}–{_t1.strftime("%H:%M")}) → {"лонг" if sd == 1 else "шорт"}', [3])
    lim = min(n, idx.get(win.index[-1], n - 1) + 1) if len(win) else n
    def _nsw(a_, b_):
        k = 0
        for q in range(a_, b_ + 1):
            rg = H[q] - L[q]
            if not (rg > 0 and abs(C[q] - O[q]) <= 0.25 * rg): k += 1
        return k
    entry_g = None; mode = 'pb20'
    _inside_rej = False
    for g in range(g0, n):
        if d['rdate'].iloc[g] != today: continue
        if L[g] < ext:
            # 30.10.2026: пессимистично, как тики советника: если в этой же M5, где достигнут уровень входа, (или позже в M10) обновлён экстремум —
            # ордер уже сработал, вход состоялся (дальше трекинг выбьет по стопу); если экстремум обновился в M5 ДО касания — ордер снят, как раньше
            _pess = False; _lg0 = lowB - ext
            if g > ge and _lg0 > 0:
                _lv0 = ext + C_LVL * _lg0
                if H[g] >= _lv0:
                    _tb0 = d.index[g]; _s50 = d5[(d5.index >= _tb0) & (d5.index < _tb0 + pd.Timedelta(minutes=C_TF))]
                    _sh0 = (_s50['High'].values if sd == 1 else -_s50['Low'].values).astype(float)
                    _sl0 = (_s50['Low'].values if sd == 1 else -_s50['High'].values).astype(float)
                    _jt = next((j for j in range(len(_sh0)) if _sh0[j] >= _lv0), None)
                    _jn = next((j for j in range(len(_sl0)) if _sl0[j] < ext), None)
                    _pess = _jt is not None and (_jn is None or _jn >= _jt)
                    # 03.11.2026: касание уровня и новый экстремум в ОДНОЙ M5 — порядок неизвестен; считаем, что первым наступает то, что ближе к открытию M5
                    # (UK100 02.11: открытие 10763.6, до нового хая 1.0, до уровня 3.35 — советник по тикам снял ордер, входа не было)
                    if _jt is not None and _jn is not None and _jn == _jt and len(_s50) > _jt:
                        _o1 = float(_s50['Open'].values[_jt]) * (1 if sd == 1 else -1)
                        _pess = (_lv0 - _o1) <= (_o1 - ext)
                    # ордер вообще не ставился (к закрытию предыдущей M10 ask уже на/выше уровня) — «вход» невозможен, экстремум просто обновляется
                    _so0 = (_s50['Open'].values if sd == 1 else -_s50['Open'].values).astype(float)
                    if _pess and len(_so0) > 0 and float(_so0[0]) + (C_BUYSP.get(sym, 0.0) if sd == 1 else 0.0) >= _lv0: _pess = False
            if not _pess:
                ext = L[g]; ge = g; continue
        if g == g0: continue
        leg = lowB - ext
        if leg <= 0: continue
        lvl = ext + C_LVL * leg
        if g <= ge: continue
        # 08.10.2026: вход ВСЕГДА на откате 20% длины выноса (вход по поглощению свечи выноса отменён)
        ok = H[g] >= lvl; mode = 'pb20'
        if ok:
            # 26.10.2026: вход только по цене ВНЕ границ бокса Лондона. Цена входа = max(уровень 20%, открытие M5 касания),
            # как ниже при расчёте сигнала; если она внутри бокса — откат пропускаем и ждём следующий (экстремум может обновиться)
            _tb = d.index[g]; _s5 = d5[(d5.index >= _tb) & (d5.index < _tb + pd.Timedelta(minutes=C_TF))]
            _so = _s5['Open'].values.astype(float) * sd; _sh = (_s5['High'].values if sd == 1 else -_s5['Low'].values).astype(float)
            _fi = next((j for j in range(len(_sh)) if _sh[j] >= lvl), None)
            _e = max(lvl, float(O[g])) if _fi is None else max(lvl, float(_so[_fi]))
            if _e > lowB:
                # 28.10.2026: касание 50% по цене ВНУТРИ бокса — скип (раньше ждали следующий откат; на истории вход после этого редок: ~4% без нового экстремума)
                ok = False; _inside_rej = True; break
        if ok:
            entry_g = g; break
    # свечи выноса: от g0 до экстремума, доджи (тело ≤25% диапазона) не считаем
    nsw = 0
    for g in range(g0, ge + 1):
        rg = H[g] - L[g]
        if not (rg > 0 and abs(C[g] - O[g]) <= 0.25 * rg): nsw += 1
    res['extreme'] = round(sd * ext, dec)
    if nsw > 4:
        res['ckf'] = [4]; res['reasons'] = [f'свечей выноса {nsw} (>4)']; _why(res, f'Скип: свечей выноса {nsw}, допустимо ≤4', [4])
        return _out(res, 'skip', dirc, 'СКИП (вынос длиннее 4 свечей)')
    res['ck'] = sorted(set(res['ck'] + [4]))
    _why(res, f'Свечей выноса {nsw} (≤4)', [4])
    # широкий M10 FVG в 3 свечах перед экстремумом (контр-ножка выноса)
    bx = box.iloc[-20:]
    avgR = float((bx['High'] - bx['Low']).mean()) if len(bx) else 0.0
    wide = None
    for k in (ge - 1, ge):
        a, c_ = k - 2, k
        if a >= 0 and c_ < n and L[a] > H[c_] and (L[a] - H[c_]) >= 2 * avgR and avgR > 0:
            wide = (float(L[a] - H[c_]), a, c_); break
    if wide:
        res['ckf'] = [7]; t = f'широкий M10 FVG ({wide[0]:.{dec}f} ≥ 2× средней свечи Лондона) перед экстремумом'
        res['reasons'] = [t]; _why(res, 'Скип: ' + t, [7])
        return _out(res, 'skip', dirc, 'СКИП (широкий M10 FVG перед экстремумом)')
    if _inside_rej and entry_g is None:
        t = 'откат 50% достигнут, но вход был бы внутри бокса Лондона (вход только вне бокса) — день пропущен'
        res['ckf'] = [5]; res['reasons'] = [t]; _why(res, 'Скип: ' + t, [5])
        return _out(res, 'skip', dirc, 'СКИП (вход внутри бокса)')
    leg = lowB - ext
    if entry_g is None or leg <= 0:
        if nowm >= wb:
            _w = 'откат 50%'
            res['ckf'] = [5]; res['reasons'] = [f'{_w} не случилось до 18:30']; _why(res, f'Скип: {_w} не случилось до 18:30', [5])
            return _out(res, 'skip', dirc, f'СКИП ({_w} не случилось до 18:30)')
        _prob_set_C(res, F1, atr1, sd, ext, plus)
        _wide_hold = None
        # 08.10.2026: расчётный отложенный ордер для советника MT5 (stop-ордер на уровне 50%); не выдаём, если сделка заведомо будет скипнута
        try:
            if leg > 0 and nowm < wb:
                e_ = ext + C_LVL * leg; s_ = ext - 0.1 * (e_ - ext); R_ = e_ - s_; t_ = e_ + C_TPREF * R_
                atr_ = float((d['High'] - d['Low']).iloc[-15:-1].mean())
                _mn = C_COSTK * C_COST.get(sym, 0.0); _mx = C_MAXSTOP * atr_
                _cfp = _counter_fvg(F1, sd, sd * e_, sd * t_, d.index[-1] + pd.Timedelta(minutes=5))
                # порядок как в советнике: стоп шире → стоп меньше спреда+комиссии → встречный H1 FVG; все сработавшие собираются
                if R_ > _mx:
                    _wide_hold = _wide_hold or []; _wide_hold.append((9, f'стоп {R_:.{dec}f} больше {C_MAXSTOP:g} ATR(M10) = {_mx:.{dec}f} — слишком широкий ({R_ / atr_:.2f} ATR)', f'СКИП (стоп слишком широкий: {R_ / atr_:.2f} ATR)'))
                if R_ < _mn:
                    _wide_hold = _wide_hold or []; _wide_hold.append((9, f'стоп {R_:.{dec}f} меньше {_mn:.{dec}f} (3 × спред+комиссия) — не окупится; если вынос вырастет, пересчитаем', 'СКИП (стоп меньше спреда+комиссии)'))
                if _cfp is not None:
                    _wide_hold = _wide_hold or []; _wide_hold.append((8, 'встречный H1 FVG на пути 4R', 'СКИП (встречный H1 FVG на пути 4R)'))
                # 03.11.2026: как советник на закрытии M10 — если первая M5 новой M10 уже открылась за уровнем отката (ask = bid + спред), ордер не ставится, день пропущен
                _gapnow = False
                try:
                    _tl = d.index[-1]
                    if _tl.minute % C_TF == 0 and not (prev or {}).get('pend') and not (prev or {}).get('signal'):
                        _o_ = sd * float(d['Open'].iloc[-1]) + (C_BUYSP.get(sym, 0.0) if sd == 1 else 0.0)
                        if _o_ >= e_:
                            _gapnow = True
                            _wide_hold = _wide_hold or []; _wide_hold.append((5, 'к закрытию M10 цена уже за уровнем отката 50% — ордер не ставится, вход упущен', 'СКИП (цена уже за уровнем отката)'))
                except Exception: pass
                for _n, _tx, _st in (_wide_hold or []): _why(res, 'Ордер пока не выставляется: ' + _tx)
                _kC = wa - WIN['C'][0]; _inslot = C_BLOCK[1] > 0 and C_BLOCK[0] + _kC <= nowm < C_BLOCK[0] + C_BLOCK[1] + _kC
                if _inslot: _why(res, 'Ордер не ставится: слот без входов C %02d:%02d–%02d:%02d' % (*divmod(C_BLOCK[0] + _kC, 60), *divmod(C_BLOCK[0] + C_BLOCK[1] + _kC, 60)))
                if not _inslot and not _gapnow and C_COSTK * C_COST.get(sym, 0.0) <= R_ <= C_MAXSTOP * atr_ and _counter_fvg(F1, sd, sd * e_, sd * t_, d.index[-1] + pd.Timedelta(minutes=5)) is None:
                    res['pend'] = dict(side='long' if sd == 1 else 'short', entry=round(sd * e_, dec), stop=round(sd * s_, dec),
                                       tp=round(sd * t_, dec), be_at=round(sd * (e_ + (1.0 if C_TRAIL else 1.5) * R_), dec), ext=round(sd * ext, dec), trail=int(C_TRAIL))
        except Exception as e:
            print('pend failed', sym, e)
        if _wide_hold:
            # 30.10.2026: как советник и индикатор — расчётный ордер не проходит фильтры → СКИП (первая причина в статусе, все — в «Все причины»);
            # не окончательно: на каждой M10 пересчитывается, если фильтры пройдены, карточка вернётся в ВЫНОС. В Telegram — СКИП.
            res['hold'] = True; res['ckf'] = sorted({n for n, _t, _s in _wide_hold}); res['reasons'] = [t_ for _n, t_, _s in _wide_hold]
            return _out(res, 'skip', dirc, _wide_hold[0][2])
        return _out(res, 'prep', dirc, f'ВЫНОС ({"лоя" if sd == 1 else "хая"} бокса, ждём откат 50%)')
    if (d['rmin'].iloc[entry_g]) >= wb:
        res['ckf'] = [5]; res['reasons'] = ['откат 50% после 18:30']; _why(res, 'Скип: откат ≥50% позже 18:30', [5])
        return _out(res, 'skip', dirc, 'СКИП (вход позже 18:30)')
    lvl = ext + C_LVL * leg
    # 23.10.2026: вход по касанию 50% — свеча M5 внутри свечи M10, где уровень достигнут; цена входа = max(уровень, открытие этой M5)
    t_bar = d.index[entry_g]
    sub5 = d5[(d5.index >= t_bar) & (d5.index < t_bar + pd.Timedelta(minutes=C_TF))]
    so = sub5['Open'].values.astype(float) * sd
    sh = (sub5['High'].values if sd == 1 else -sub5['Low'].values).astype(float)
    fi = next((j for j in range(len(sh)) if sh[j] >= lvl), None)
    if fi is None: entry = max(lvl, float(O[entry_g])); t_fill = t_bar
    else: entry = max(lvl, float(so[fi])); t_fill = sub5.index[fi]
    # 08.11.2026: слот без входов C — касание 50% в 17:00–17:29 Риги (10:00–10:29 Нью-Йорк): день пропущен (как советник C_BlockFrom/C_BlockLen)
    _kC = wa - WIN['C'][0]; _tfm = (t_fill + pd.Timedelta(hours=off)); _tfm = _tfm.hour * 60 + _tfm.minute
    if C_BLOCK[1] > 0 and C_BLOCK[0] + _kC <= _tfm < C_BLOCK[0] + C_BLOCK[1] + _kC:
        _bt = '%02d:%02d–%02d:%02d' % (*divmod(C_BLOCK[0] + _kC, 60), *divmod(C_BLOCK[0] + C_BLOCK[1] + _kC, 60))
        res['ckf'] = [5]; res['reasons'] = [f'касание 50% в слоте без входов {_bt}']; _why(res, f'Скип: касание 50% в слоте без входов {_bt} (выход данных США)', [5])
        return _out(res, 'skip', dirc, f'СКИП (слот без входов {_bt})')
    # 30.10.2026: как в советнике — если к закрытию M10 (открытие первой M5 следующей M10) цена уже за уровнем отката, stop-ордер не ставится
    # (мгновенный вход по рынку выключен) и день пропущен; раньше Пульт/индикатор брали такой вход по открытию M5 (гэп через уровень)
    _bsp = C_BUYSP.get(sym, 0.0) if sd == 1 else 0.0   # 30.10.2026: покупка — по ask (bid + спред), продажа — по bid
    _gap0 = (len(so) > 0 and float(so[0]) + _bsp >= lvl) if fi is not None else (float(O[entry_g]) + _bsp >= lvl)
    if _gap0:
        t = 'к закрытию M10 цена уже за уровнем отката 50% — ордер не ставится, вход упущен'
        # 30.10.2026: советник сначала проверяет стоп/спред/встречный FVG по расчётному уровню и только потом — касание: главной причиной ставим их
        _stw = lvl - (ext - 0.1 * (lvl - ext)); _atw = float((d['High'] - d['Low']).iloc[max(0, entry_g - 14):entry_g].mean())
        _pg = []
        if _atw > 0 and _stw > C_MAXSTOP * _atw:
            _pg.append((9, f'стоп {_stw:.{dec}f} больше {C_MAXSTOP:g} ATR(M10) = {C_MAXSTOP * _atw:.{dec}f} — слишком широкий ({_stw / _atw:.2f} ATR)', f'СКИП (стоп слишком широкий: {_stw / _atw:.2f} ATR)'))
        if _stw < C_COSTK * C_COST.get(sym, 0.0):
            _pg.append((9, f'стоп {_stw:.{dec}f} меньше {C_COSTK:g}× спреда+комиссии ({C_COSTK * C_COST.get(sym, 0.0):.{dec}f}) — не окупится', 'СКИП (стоп меньше спреда+комиссии)'))
        if _counter_fvg(F1, sd, sd * lvl, sd * (lvl + C_TPREF * _stw), t_bar + pd.Timedelta(minutes=C_TF)) is not None:
            _pg.append((8, 'встречный H1 FVG на пути 4R', 'СКИП (встречный H1 FVG на пути 4R)'))
        if _pg:
            res['ckf'] = sorted({n for n, _t, _s in _pg}); res['reasons'] = [t_ for _n, t_, _s in _pg] + [t]
            for n_, t_, _s in _pg: _why(res, 'Скип: ' + t_, [n_])
            _why(res, 'Скип: ' + t, [5])
            return _out(res, 'skip', dirc, _pg[0][2])
        res['ckf'] = [5]; res['reasons'] = [t]; _why(res, 'Скип: ' + t, [5])
        return _out(res, 'skip', dirc, 'СКИП (цена уже за уровнем отката)')
    stop_f = ext - 0.1 * (lvl - ext)
    R = entry - stop_f
    tp_f = entry + C_TPREF * R
    atr_m = float((d['High'] - d['Low']).iloc[max(0, entry_g - 14):entry_g].mean())
    # 28.10.2026: все сработавшие причины скипа собираются вместе (карточка «Все причины» показывает каждую)
    _sk = []   # (пункт, текст, статус)
    if R < C_COSTK * C_COST.get(sym, 0.0):
        _sk.append((9, f'стоп {R:.{dec}f} меньше {C_COSTK:g}× спреда+комиссии ({C_COSTK * C_COST.get(sym, 0.0):.{dec}f}) — не окупится', 'СКИП (стоп меньше спреда+комиссии)'))
    # 26.10.2026: нижний порог 0,25 ATR(M10) убран (микростоп в день с узким выносом брал TP у владельца); остаётся порог спред+комиссия выше
    if R > C_MAXSTOP * atr_m:
        _sk.append((9, f'стоп {R:.{dec}f} больше 0,7 ATR(M10) — слишком широкий', 'СКИП (стоп слишком широкий)'))
    be_f = entry + (1.0 * R if C_TRAIL else 0.5 * (tp_f - entry))
    entry_r, stop_r, tp_r, be_r = sd * entry, sd * stop_f, sd * tp_f, sd * be_f
    _prob_set_C(res, F1, atr1, sd, ext, plus)
    plus = res['plus']
    cf = _counter_fvg(F1, sd, entry_r, tp_r, t_bar + pd.Timedelta(minutes=C_TF))
    res['ck'] = sorted(set(res['ck'] + [5]))
    _why(res, 'Откат ≥50% длины выноса достигнут', [5])
    if cf is not None:
        _sk.append((8, f'встречный H1 FVG {fmtp(cf["lo"])}–{fmtp(cf["hi"])} (H1 свеча {_cft(cf, off)} Рига) внутри 4R', 'СКИП (встречный H1 FVG на пути 4R)'))
    if _sk:
        res['ckf'] = sorted({n for n, _t, _s in _sk}); res['reasons'] = [t_ for _n, t_, _s in _sk]
        for n_, t_, _s in _sk: _why(res, 'Скип: ' + t_, [n_])
        if cf is not None: res['cfv'] = _cfv(cf, sd, entry_r, tp_r, off, dec)
        return _out(res, 'skip', dirc, _sk[0][2])
    t_in = t_fill      # M5-свеча касания (трекинг — со следующей свечи M5)
    end_utc = pd.Timestamp(dt.datetime.combine(today, dt.time(22, 0)) - dt.timedelta(hours=off), tz='UTC')
    res['ck'] = sorted(set(res['ck'] + [6, 7, 8, 9, 10] + plus))
    sig = dict(date=str(today), window='C', time=(t_in + pd.Timedelta(hours=off, minutes=0)).strftime('%H:%M'), t_utc=str(t_in),
               entry=round(entry_r, dec), stop=round(stop_r, dec), tp=round(tp_r, dec), be_at=round(be_r, dec),
               side='long' if sd == 1 else 'short', rr=C_TPREF, trail=int(C_TRAIL), lstep=1.0, llag=1.0, ver=2, end_utc=str(end_utc), ck=list(res['ck']), plus=list(plus), worse=[], ext=round(sd * ext, dec),
               prob=res['prob'], struct=res['struct']['rec'], sconf=res['struct'].get('conf'), sscore=res['struct'].get('score'), sv=2)
    res['signal'] = sig; res['new_signal'] = True
    _why(res, f'ВХОД: вероятность закрытия цели {res["prob"]}; выполнены пункты ' + _nums(res['ck']))
    return _out(res, 'entry', dirc, f'ВХОД ({sig["time"]}, {fmtp(entry_r)})')



_CSHIFT_TXT = (('16:20', '15:20'), ('16:25', '15:25'), ('16:30', '15:30'), ('18:30', '17:30'))


def _shift_txt(x):
    if isinstance(x, str):
        for a_, b_ in _CSHIFT_TXT: x = x.replace(a_, b_)
        return x
    if isinstance(x, list): return [_shift_txt(i) for i in x]
    if isinstance(x, tuple): return tuple(_shift_txt(i) for i in x)
    if isinstance(x, dict): return {k: _shift_txt(v) for k, v in x.items()}
    return x


def _analyze_C2(sym, d, now_utc, off, prev, h1, form=False):
    """Обёртка 26.10.2026: окно C живёт по открытию Нью-Йорка (9:30 NY = 16:30 по Риге). В недели, когда США уже на летнем времени,
    а Рига ещё на зимнем (последнее воскресенье октября — первое воскресенье ноября; второе воскресенье марта — последнее воскресенье марта),
    NY открывается в 15:30 по Риге: бокс 11:00–15:25, вынос и вход 15:30–17:30. Тексты в ответе сдвигаются вместе с окном."""
    r = _analyze_C2_core(sym, d, now_utc, off, prev, h1, form)
    try:
        if c_shift((now_utc + dt.timedelta(hours=off)).date()) != 0 and isinstance(r, dict):
            r = _shift_txt(r)
    except Exception:
        pass
    return r

def _prob_set_C(res, F1, atr1, sd, ext, plus):
    plus = list(plus)
    tol = 0.2 * atr1
    ext_r = sd * ext
    for f in F1:
        if f['dir'] == sd and f['inv_t'] is None and f['lo'] - tol <= ext_r <= f['hi'] + tol:
            plus.append(11); _why(res, f'батут: H1 FVG {f["lo"]:.5g}–{f["hi"]:.5g}, от него пошёл выкуп', [11]); break
    if 12 in plus: _why(res, 'по тренду (структура Swing H1 совпадает со стороной входа)', [12])
    res['ck'] = sorted(set(res['ck'] + plus))
    _prob_set(res, plus, [], 'C')


def autopsy(sig, sd, d, res=None):
    """Короткий разбор закрытого по SL сигнала (≤3 фразы): как шла сделка, что было после стопа,
    что из рамки было против входа. Только по цифрам; визуальные пункты чек-листа не считаем."""
    try:
        R = abs(sig['entry'] - sig['stop'])
        if R <= 0: return ''
        t0 = pd.Timestamp(sig['t_utc'])
        aft = d[d.index > t0]
        sl_t = None
        for ts, r in aft.iterrows():
            if (r['Low'] <= sig['stop']) if sd == 1 else (r['High'] >= sig['stop']): sl_t = ts; break
        if sl_t is None: return ''
        pre = aft[aft.index < sl_t]
        mfe = 0.0
        if len(pre):
            mfe = ((pre['High'].max() - sig['entry']) if sd == 1 else (sig['entry'] - pre['Low'].min())) / R
        held = int((sl_t - t0).total_seconds() // 60) + 5
        hh = f'{held // 60} ч {held % 60} мин' if held >= 60 else f'{held} мин'
        p1 = ('сразу пошла против входа' if mfe < 0.15 else f'шла в плюс до +{mfe:.1f}R') + f', стоп через {hh}'
        post = aft[aft.index > sl_t]
        if len(post) < 6:
            p2 = 'после стопа данных пока мало'
        else:
            hit = None
            for ts, r in post.iterrows():
                if (r['High'] >= sig['tp']) if sd == 1 else (r['Low'] <= sig['tp']): hit = ts; break
            if hit is not None:
                tt = hit.tz_convert('Europe/Riga').strftime('%H:%M') if hit.tzinfo else str(hit)[11:16]
                p2 = f'после стопа цель {float(sig.get("rr") or 2):g}R достигнута в {tt} — стоп выбило'
            else:
                ex = ((sig['entry'] - post['Low'].min()) if sd == 1 else (post['High'].max() - sig['entry'])) / R
                p2 = 'после стопа цель не достигнута' + (f', цена ушла дальше против на {ex:.1f}R' if ex > 1.2 else '')
        bad = []
        for k, nm in (('trend_h1', 'H1'), ('trend_d1', 'D1')):
            tr = str((res or {}).get(k, {}).get('tr', '')).lower()
            if tr and ((sd == 1 and 'шорт' in tr) or (sd == -1 and 'лонг' in tr)):
                bad.append(nm)
        p3 = (' и '.join(bad) + ' против входа') if bad else ''
        return '; '.join(x for x in (p1, p2, p3) if x)
    except Exception:
        return ''


def _bepct(sig):
    try:
        return int(round(100 * (sig['be_at'] - sig['entry']) / (sig['tp'] - sig['entry'])))
    except Exception:
        return 70


def _fr(x):
    return f'{x:+.1f}'.replace('.', ',')


def _track_trail(res, d, sig, sd, dirc, fmtp, live=None):
    """23.10.2026: Тип C без TP. БУ на +1R, затем стоп ступеньками: достигнуто +kR (по закрытой M5) → стоп на (k−1)R.
    Стоп двигается только вверх (для шорта — вниз) и только по ЗАКРЫТЫМ M5; формирующаяся свеча лишь проверяется на касание текущего стопа.
    Честный выход: если новый стоп не ниже закрытия свечи (лонг), сделка закрывается по рынку на закрытии.
    Любая сделка, закрытая в плюс, — TP с R (например «TP +2,3R»); около нуля — БУ; ниже — SL."""
    res['signal'] = sig
    if sig.get('ck'): res['ck'] = list(sig['ck']); res['ckf'] = []
    if sig.get('fx'): res['fx'] = sig['fx']
    e = float(sig['entry']); R = abs(e - float(sig['stop'])) or 1e-12
    LS = float(sig.get('lstep') or 1.0); LG = float(sig.get('llag') or 1.0)
    t0 = pd.Timestamp(sig['t_utc'])
    end_utc = pd.Timestamp(sig['end_utc']) if sig.get('end_utc') else None
    closed = d[d.index > t0]
    if end_utc is not None: closed = closed[closed.index < end_utc]
    lv = None
    if live is not None and len(live):
        lv = live[live.index > (closed.index[-1] if len(closed) else t0)]
        if end_utc is not None: lv = lv[lv.index < end_utc]
        if not len(lv): lv = None
    lvl = lambda p: (p - e) * sd / R            # цена -> в R от входа
    px = lambda k: e + sd * k * R                # R -> цена
    stop = float(sig['stop']); best = 0.0; moves = []; out = None; xt = None; xr = None
    tl = lambda ix: ix.tz_convert('Europe/Riga').strftime('%H:%M') if ix.tzinfo else None
    def hit(r, st): return (r['Low'] <= st) if sd == 1 else (r['High'] >= st)
    # 30.10.2026 (тип C): свеча входа. Порядок тиков внутри M5 неизвестен — считаем худший: если максимум против нас пробил стоп → SL сразу;
    # лесенку двигаем по максимуму в нашу сторону, но по НОВОМУ стопу минимум этой свечи не проверяем (он мог быть до входа)
    if sig.get('window') == 'C' and t0 in d.index:
        r0 = d.loc[t0]
        if hit(r0, stop):
            out = True; xt = tl(t0); xr = lvl(stop)
        else:
            best = max(best, lvl(r0['High'] if sd == 1 else r0['Low']))
            k0 = int(best // LS + 1e-9) * LS
            if k0 >= LS:
                ns0 = px(k0 - LG)
                if (ns0 > stop) if sd == 1 else (ns0 < stop):
                    stop = ns0; moves.append(dict(t=tl(t0), lvl=k0 - LG, reach=k0, stop=round(ns0, 8)))
    for ix, r in (closed.iterrows() if out is None else []):
        if hit(r, stop):
            out = True; xt = tl(ix); xr = lvl(stop); break
        hh = lvl(r['High'] if sd == 1 else r['Low']); best = max(best, hh)
        k = int(best // LS + 1e-9) * LS
        if k >= LS:
            ns = px(k - LG)
            if (ns > stop) if sd == 1 else (ns < stop):
                cl = float(r['Close'])
                if (cl <= ns) if sd == 1 else (cl >= ns):      # новый стоп не ниже закрытия — выходим по рынку
                    out = True; xt = tl(ix); xr = lvl(cl); moves.append(dict(t=xt, lvl=k - LG, reach=k, stop=round(cl, 8), mkt=1)); break
                stop = ns; moves.append(dict(t=xt or tl(ix), lvl=k - LG, reach=k, stop=round(ns, 8)))
                # 03.11.2026: порядок в M5 — «ближе к открытию свечи происходит первым» (как в Пульте при касании/экстремуме): подтянутый стоп бьётся против хода только если
                # выгодный экстремум свечи ближе к её открытию, чем невыгодный; иначе невыгодный был раньше подтяжки (US500 08.10: советник остался в сделке, Пульт закрыл по БУ)
                _fav = ((r['High'] - r['Open']) if sd == 1 else (r['Open'] - r['Low'])); _adv = ((r['Open'] - r['Low']) if sd == 1 else (r['High'] - r['Open']))
                if sig.get('window') == 'C' and hit(r, stop) and _fav < _adv:
                    out = True; xt = tl(ix); xr = lvl(stop); break
    if out is None and lv is not None:
        for ix, r in lv.iterrows():
            if hit(r, stop): out = True; xt = tl(ix); xr = lvl(stop); break
            best = max(best, lvl(r['High'] if sd == 1 else r['Low']))
    res['stop_now'] = round(stop, 8); res['peak_r'] = round(best, 2); res['trail_moves'] = moves
    res['be_armed'] = bool(stop != float(sig['stop']))
    if out is None and end_utc is not None and len(d) and d.index[-1] + pd.Timedelta(minutes=5) >= end_utc:
        c = closed['Close'] if len(closed) else None
        xr = lvl(float(c.iloc[-1])) if c is not None and len(c) else 0.0
        res['exit_time'] = '22:00'; res['exit_r'] = round(xr, 2)
        if xr > 0.05:
            return _out(res, 'entry', dirc, f'ВХОД → TP 🎯 {_fr(xr)}R (закрыта в 22:00)', tg='ЗАКРЫТА - TP')
        return _out(res, 'entry', dirc, f'ВХОД → закрыта в 22:00 ({_fr(xr)}R)', tg='ЗАКРЫТА - 22:00')
    if out:
        res['exit_time'] = xt; res['exit_r'] = round(xr, 2)
        if xr > 0.05:
            return _out(res, 'entry', dirc, f'ВХОД → TP 🎯 {_fr(xr)}R', tg='ЗАКРЫТА - TP')
        if xr > -0.05:
            return _out(res, 'entry', dirc, 'ВХОД → БУ 0R (стоп в безубытке)', tg='ЗАКРЫТА - БУ')
        res['exit_r'] = -1.0
        res['autopsy'] = autopsy(sig, sd, d, res)
        return _out(res, 'skip', dirc, 'ВХОД → SL −1R', tg='ЗАКРЫТА - SL')
    return _out(res, 'entry', dirc, 'В СДЕЛКЕ')


def _track(res, d, sig, sd, dirc, fmtp, live=None):
    """Ведём сделку по барам. Цель = sig['rr'] R (по умолчанию 2), у S1 — 3R и закрытие по времени в 22:00 Рига
    (sig['end_utc'] — момент закрытия; бары с этого времени уже не учитываются)."""
    res['signal'] = sig
    if sig.get('ck'): res['ck'] = list(sig['ck']); res['ckf'] = []
    if sig.get('fx'): res['fx'] = sig['fx']
    rr = float(sig.get('rr') or 2)
    rtxt = f'{rr:g}R'
    if sig.get('trail'): return _track_trail(res, d, sig, sd, dirc, fmtp, live)
    after = d[d.index > pd.Timestamp(sig['t_utc'])]
    end_utc = pd.Timestamp(sig['end_utc']) if sig.get('end_utc') else None
    if end_utc is not None: after = after[after.index < end_utc]
    # 08.10.2026: вместе с закрытыми барами учитываем формирующийся — стоп/цель/БУ фиксируются в момент касания (как у брокера),
    # иначе цена на карточке уходит за стоп (−2,6R), а статус «В СДЕЛКЕ» висит до закрытия свечи
    if live is not None and len(live):
        lv = live[live.index > (after.index[-1] if len(after) else pd.Timestamp(sig['t_utc']))]
        if end_utc is not None: lv = lv[lv.index < end_utc]
        if len(lv): after = pd.concat([after, lv])
    out = None; xt = None; armed = False; be = sig.get('be_at')
    # 22.10.2026: БУ на входной свече (только живая сделка, вход по ОТКРЫТИЮ свечи). Историческая M5-свеча не говорит, что было раньше (low или high),
    # но Пульт опрашивает рынок каждые 5–20 с: при первом опросе, где порог БУ уже пройден, запоминаем «базу» (high шорта / low лонга свечи на тот момент).
    # Если позже в этой же свече high/low стал ХУЖЕ базы и достиг входа — цена вернулась на вход ПОСЛЕ взвода → БУ 0R (как у брокера).
    # res['be_armed_entry'] — для уведомления «переноси стоп на вход». Старые дни/повторные прогоны (нет be_track, прошло >12 мин) не меняются.
    entry_be = False; eb_arm = False; eb_time = None; mid_arm = False
    try:
        _tT = pd.Timestamp(sig['t_utc']); _eb = None
        if _tT in d.index: _eb = d.loc[_tT]
        elif live is not None and len(live) and _tT in live.index: _eb = live.loc[_tT]
        if be and _eb is not None:
            _R = abs(sig['entry'] - sig['stop']) or 1e-12
            if abs(float(_eb['Open']) - sig['entry']) > 0.02 * _R:
                # 23.10.2026: вход ВНУТРИ свечи (касание уровня 20% снизу/сверху): до касания цена по другую сторону от входа, значит порог БУ
                # пройден уже после входа — оповещение «переноси стоп» идёт сразу, стоп на входе действует со следующей свечи
                eb_arm = bool((float(_eb['High']) >= be) if sd == 1 else (float(_eb['Low']) <= be))
                res['be_armed_entry'] = eb_arm; mid_arm = eb_arm
            if abs(float(_eb['Open']) - sig['entry']) <= 0.02 * _R:
                eb_arm = bool((float(_eb['High']) >= be) if sd == 1 else (float(_eb['Low']) <= be))
                res['be_armed_entry'] = eb_arm
                if eb_arm:
                    ret = float(_eb['Low']) if sd == 1 else float(_eb['High'])       # экстремум «возврата» к входу
                    bt = sig.get('be_track')
                    fresh = (pd.Timestamp.now(tz='UTC') - _tT) <= pd.Timedelta(minutes=12)
                    if bt is None and fresh:
                        sig['be_track'] = {'bar': str(_tT), 'base': ret}
                    elif bt is not None and bt.get('bar') == str(_tT):
                        worse = (ret < bt['base']) if sd == 1 else (ret > bt['base'])
                        touched = (ret <= sig['entry']) if sd == 1 else (ret >= sig['entry'])
                        if worse and touched:
                            entry_be = True; eb_time = _tT.tz_convert('Europe/Riga').strftime('%H:%M') if _tT.tzinfo else None
                        elif not worse:
                            pass
                        if worse and not touched:
                            sig['be_track']['base'] = ret
    except Exception as _e:
        print('be_armed_entry failed:', _e)
    armed0 = bool(mid_arm or (eb_arm and sig.get('be_track') and sig['be_track'].get('bar') == str(pd.Timestamp(sig['t_utc']))))
    if entry_be:
        out = 'BE'; xt = eb_time; after = after.iloc[0:0]
    elif armed0:
        armed = True        # стоп на входе уже со следующей свечи
    for _, r in after.iterrows():
        stp = sig['entry'] if armed else sig['stop']
        tt_ = _.tz_convert('Europe/Riga').strftime('%H:%M') if _.tzinfo else None
        if (r['Low'] <= stp) if sd == 1 else (r['High'] >= stp): out = 'BE' if armed else 'SL'; xt = tt_; break
        if (r['High'] >= sig['tp']) if sd == 1 else (r['Low'] <= sig['tp']): out = 'TP'; xt = tt_; break
        if be and not armed and ((r['High'] >= be) if sd == 1 else (r['Low'] <= be)): armed = True
    # 23.10.2026: если БУ был пройден уже на свече входа, итог TP/SL не объявляем, пока эта свеча не закрылась целиком и фид не доехал
    # (+90 с): иначе TP на свече входа (EURGBP 23.10: «TP» в 16:45, через 2 минуты поправка на БУ, цена вернулась на вход после БУ)
    if out in ('TP', 'SL') and eb_arm:
        try:
            if pd.Timestamp.now(tz='UTC') < pd.Timestamp(sig['t_utc']) + pd.Timedelta(minutes=5, seconds=90): out = None; xt = None
        except Exception as _e:
            print('entry hold failed:', _e)
    if be: res['be_armed'] = bool(armed)
    if out is None and end_utc is not None and len(d) and d.index[-1] + pd.Timedelta(minutes=5) >= end_utc:
        # 22:00: ни цель, ни стоп — закрываем по рынку (последняя свеча до 22:00)
        px = float(after['Close'].iloc[-1]) if len(after) else float(sig['entry'])
        R = abs(sig['entry'] - sig['stop']) or 1e-12
        rres = (px - sig['entry']) * sd / R
        res['exit_time'] = '22:00'; res['exit_r'] = round(rres, 2)
        sg = f'{rres:+.1f}'.replace('.', ',')
        return _out(res, 'entry', dirc, f'ВХОД → закрыта в 22:00 ({sg}R)', tg='ЗАКРЫТА - 22:00')
    if out:
        res['exit_time'] = xt
    if out == 'TP':
        return _out(res, 'entry', dirc, f'ВХОД → TP 🎯 +{rtxt}', tg='ЗАКРЫТА - TP')
    if out == 'BE':
        return _out(res, 'entry', dirc, f'ВХОД → БУ 0R (стоп в безубытке после {_bepct(sig)}% пути)', tg='ЗАКРЫТА - БУ')
    if out == 'SL':
        res['autopsy'] = autopsy(sig, sd, d, res)
        return _out(res, 'skip', dirc, 'ВХОД → SL −1R', tg='ЗАКРЫТА - SL')
    return _out(res, 'entry', dirc, 'В СДЕЛКЕ')


# 28.09.2026 (по просьбе пользователя): уведомления/отчёты в Telegram должны показывать
# ТОЛЬКО короткое канонiческое слово статуса (СКИП / НАБЛЮДАЕМ / ВЫНОС / ВХОД /
# ЗАКРЫТА - TP / ЗАКРЫТА - SL) — без причин (они остаются только в `note`/`reasons` для
# карточек Пульта). tg_note по умолчанию берётся по статусу; явный tg= в _out()
# переопределяет его (нужно только для TP/SL, см. _track выше) — "В СДЕЛКЕ" НЕ входит
# в этот словарь: это статус ТОЛЬКО для ручной кнопки "ВОШЁЛ" в Пульте, в Telegram не шлётся.
_TG_DEFAULT = {'skip': 'СКИП', 'watch': 'НАБЛЮДАЕМ', 'prep': 'ВЫНОС', 'entry': 'ВХОД'}


def _out(res, status, direction, note, reasons=None, tg=None):
    res['line_status'] = status
    res['direction'] = direction
    res['note'] = note
    res['status_key'] = note
    res['tg_note'] = tg or _TG_DEFAULT.get(status, note)
    if reasons: res['reasons'] = reasons
    res['stale'] = False
    return res
