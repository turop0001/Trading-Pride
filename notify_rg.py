#!/usr/bin/env python3
"""Сообщения Telegram для золота (модуль GD) и RNG (ретест проторговки на индексах). Стиль — как у ордеров типа C:
короткий заголовок, строка статуса, цифры, лоты на 10k / 25k / 50k / 100k. Данные берутся из pult_rg.run()."""
import datetime as dt
from notify import (E_BELL, E_ENTRY, E_STOP, E_BE, E_WATCH, E_TARGET, E_NEWS, E_MONEY, E_PREP, DIR_LONG, DIR_SHORT, _tz)

DEPS = ('10000', '25000', '50000', '100000')
DEP_LBL = {'10000': '10k', '25000': '25k', '50000': '50k', '100000': '100k'}


def _srv_time(ts):
    """Время в поясе сообщений (UTC+2 зимой / UTC+3 летом по Риге)."""
    try:
        from zoneinfo import ZoneInfo
        d = dt.datetime.fromtimestamp(ts, ZoneInfo('Europe/Riga'))
    except Exception:
        d = dt.datetime.utcfromtimestamp(ts) + dt.timedelta(hours=3)
    return d


def _hm(ts):
    return _srv_time(ts).strftime('%H:%M')


def _dm(ts):
    return _srv_time(ts).strftime('%d.%m %H:%M')


def _p(x, nd=2):
    return f'{float(x):.{nd}f}'.rstrip('0').rstrip('.') if abs(float(x)) < 100 else f'{float(x):.2f}'


def lots_line(lots):
    return ' · '.join(f"{DEP_LBL[d]} {float(lots.get(d, 0)):.2f}" for d in DEPS if d in (lots or {}))


# ------------------------------------------------------------------ золото
def gold_near(ts, side, level, price, sl, tp, dist, lots, risk_pct=0.375):
    kind = 'BUY' if side == 'buy' else 'SELL'
    return (f"{E_BELL} ЗОЛОТО · цена у уровня · {_dm(ts)} ({_tz()})\n\n"
            f"{E_WATCH} XAUUSD — {kind} STOP {_p(level)} (до уровня {_p(dist)} $, цена {_p(price)})\n\n"
            f"Стоп: {_p(sl)}\n"
            f"{E_TARGET} Тейк 3R: {_p(tp)}\n"
            f"Лот: {lots_line(lots)}\n"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита. Ордера выставляет советник.")


def gold_entry(pos, lots, risk_pct=0.375):
    long = pos['side'] == 'long'
    return (f"{E_BELL} ЗОЛОТО · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} XAUUSD ({DIR_LONG if long else DIR_SHORT}) — сработал {'BUY' if long else 'SELL'} STOP\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl'])}\n"
            f"{E_TARGET} Тейк 3R: {_p(pos['tp'])}\n"
            f"Лот: {lots_line(lots)}\n"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита")


def _r(v, n=0):
    t = f"{v:+.{n}f}"
    return t.replace('-', '−')


def gold_exit(c, risk_pct=0.375):
    tp = c.get('res') == 'TP'
    r = c.get('r', 0)
    long = c['side'] == 'long'
    d = DIR_LONG if long else DIR_SHORT
    head = f"{E_BELL} ЗОЛОТО · {'ТЕЙК' if tp else 'СТОП'} · {_dm(c['t_exit'])} ({_tz()})"
    return (f"{head}\n\n{'🟢' if tp else '🔴'} XAUUSD ({d}) — {'TP 🎯' if tp else 'SL'} по {_p(c['exit'])}\n"
            f"{'💰' if tp else '💸'} Итог: {_r(r)}R ({_r(r * risk_pct, 2)}% депозита)")


# ------------------------------------------------------------------ RNG
def rng_zone(sym, z):
    return (f"{E_BELL} RNG · зона ретеста · {_dm(z['t_new'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} ({DIR_LONG}) — пробой проторговки вверх, ждём откат в зону {_p(z['bot'])} – {_p(z['top'])}\n\n"
            f"Вход после касания зоны: инверсия FVG и слом структуры на M5.\n"
            f"Зона действует до {_dm(z['t_end'])}.")


def rng_wait(sym, z, t=None):
    """Единственное промежуточное сообщение после пробоя: ретест ✔, слом ✔, FVG есть — ждём инверсию."""
    return (f"{E_BELL} RNG · ждём инверсию FVG · {_dm(t or z.get('t_fvg') or z['t_new'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} ({DIR_LONG}) — ретест ✔, слом структуры ✔, медвежья FVG M5 есть\n\n"
            f"Вход на следующей свече после закрытия M5 выше {_p(z.get('fvg'))}.\n"
            f"Отмена: закрытие ниже {_p(z['bot'])}.")


def rng_wait_mss(sym, z, t=None):
    """Зеркальное промежуточное сообщение: ретест ✔, инверсия FVG ✔ — ждём слом структуры."""
    ref = z.get('mss_ref')
    lvl = f"выше {_p(ref)}" if ref else "выше последнего локального хая"
    return (f"{E_BELL} RNG · ждём слом структуры · {_dm(t or z.get('t_inv') or z['t_new'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} ({DIR_LONG}) — ретест ✔, инверсия FVG ✔, ждём слом структуры на M5\n\n"
            f"Вход на следующей свече после закрытия M5 {lvl}.\n"
            f"Отмена: закрытие ниже {_p(z['bot'])}.")


def _rng_why(why):
    # 03.12.2026: причину «окно подтверждения 48 свечей прошло» в Telegram не пишем (решение владельца)
    why = str(why or '').strip()
    if 'окно подтверждения' in why: return ''
    return ': ' + (why or 'условия не выполнены')


def rng_cancel(sym, z):
    return (f"{E_BELL} RNG · зона снята · {_dm(z.get('t_done') or z['t_new'])} ({_tz()})\n\n"
            f"⚪ {sym} ({DIR_LONG}) — зона {_p(z['bot'])} – {_p(z['top'])} снята без входа" + _rng_why(z.get('why')))


def rng_entry(sym, pos, risk_pct=0.7875, funded_pct=0.590625):
    return (f"{E_BELL} RNG · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} {sym} ({DIR_LONG})\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl0'])}\n"
            f"{E_TARGET} Без тейка. Лесенка 2/2: на +2R стоп в БУ, дальше каждые +2R стоп на +2R выше. Выход через 18 часов.\n"
            f"{E_NEWS} Риск: Челлендж {risk_pct:.2f}% · Funded {funded_pct:.2f}% депозита")


def rng_ladder(sym, pos, new_sl, steps):
    k = (new_sl - pos['entry']) / pos['R']
    word = f"стоп перенесён на {_p(new_sl)}"
    title = 'стоп в БУ' if abs(k) < 1e-6 else f'стоп на +{k:g}R'
    lvl = pos['entry'] + pos['R'] * (2 * steps)
    return (f"{E_BELL} RNG · {title} · {_dm(pos.get('t_now', pos['t']))} ({_tz()})\n\n"
            f"🟢 {sym} ({DIR_LONG}) — цена +{2 * steps:g}R ({_p(lvl)}), {word}\n"
            f"🛡 {'Риск снят' if abs(k) < 1e-6 else 'Прибыль зафиксирована'}")


def rng_exit(sym, c, risk_pct=0.7875):
    res = c.get('res')
    r = c.get('r', 0)
    sl = res == 'SL'
    title = 'СТОП' if sl else 'ИТОГ'
    how = f"SL по {_p(c['exit'])}" if sl else {'БУ': 'закрыто в БУ', '18ч': 'закрыто через 18 часов'}.get(res, 'закрыто') + f" {_p(c['exit'])}" + ('' if res in ('БУ', '18ч') else ' TP 🎯')
    emo = '🔴' if (sl or r < -0.05) else '🟢'
    return (f"{E_BELL} RNG · {title} · {_dm(c['t_exit'])} ({_tz()})\n\n"
            f"{emo} {sym} ({DIR_LONG}) — {how}\n"
            f"{'💸' if r < 0 else '💰'} Итог: {_r(r)}R ({_r(r * risk_pct, 2)}% депозита)")

# ------------------------------------------------------------------ ORB (06.12.2026)
def _orb_title(sym):
    return 'NAS100' if sym == 'NAS100' else 'GER40'


def orb_orders(sym, d):
    """Диапазон открытия готов — выставить ордера (для ручной торговли и справки по советнику)."""
    lots = lots_line(d.get('lots') or {})
    if not lots:
        from pult_orb import orb_lots, DEPOSITS
        lots = lots_line({str(x): orb_lots(x, d['R']) for x in DEPOSITS})
    return (f"{E_BELL} ORB · ордера · {_dm(d['t_range_end'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} — диапазон открытия готов: {_p(d['lo'])} – {_p(d['hi'])} (ширина {_p(d['R'])})\n\n"
            f"BUY STOP {_p(d['hi'])} · стоп {_p(d['lo'])} · {E_TARGET} тейк 4R {_p(d['tp_buy'])}\n"
            f"SELL STOP {_p(d['lo'])} · стоп {_p(d['hi'])} · {E_TARGET} тейк 4R {_p(d['tp_sell'])}\n"
            f"Лот: {lots}\n"
            f"{E_NEWS} Один вход в день. Сработал один — второй ордер удалить. Ордера и позицию закрыть до {_hm(d['t_close'])}.")


def orb_entry(sym, pos):
    long = pos['side'] == 'long'
    return (f"{E_BELL} ORB · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} {sym} ({DIR_LONG if long else DIR_SHORT}) — сработал {'BUY' if long else 'SELL'} STOP\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl'])}\n"
            f"{E_TARGET} Тейк 4R: {_p(pos['tp'])}\n"
            f"{E_NEWS} Риск: 0,2% депозита. Без лесенки и БУ, закрыть в конце сессии.")


def orb_exit(sym, c, risk_pct=0.2):
    res = c.get('res')
    r = c.get('r', 0)
    long = c['side'] == 'long'
    d = DIR_LONG if long else DIR_SHORT
    how = {'TP': f"TP 🎯 по {_p(c['exit'])}", 'SL': f"SL по {_p(c['exit'])}"}.get(res, f"закрыто в конце сессии по {_p(c['exit'])}")
    title = {'TP': 'ТЕЙК', 'SL': 'СТОП'}.get(res, 'ИТОГ')
    emo = '🟢' if r > 0.05 else ('🔴' if r < -0.05 else '🟤')
    return (f"{E_BELL} ORB · {title} · {_dm(c['t_exit'])} ({_tz()})\n\n"
            f"{emo} {sym} ({d}) — {how}\n"
            f"{'💸' if r < 0 else '💰'} Итог: {_r(r, 2)}R ({_r(r * risk_pct, 2)}% депозита)")
