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
            f"Стоп: {_p(sl)} (фикс {_p(abs(level - sl))} $)\n"
            f"{E_TARGET} Тейк 3R: {_p(tp)} ({_p(abs(tp - level))} $)\n"
            f"Лот: {lots_line(lots)} (не меньше 0.01)\n"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита. Ордера выставляет советник.")


def gold_entry(pos, lots, risk_pct=0.375):
    long = pos['side'] == 'long'
    return (f"{E_BELL} ЗОЛОТО · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} XAUUSD ({DIR_LONG if long else DIR_SHORT}) — сработал {'BUY' if long else 'SELL'} STOP\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl'])} (фикс {_p(abs(pos['entry'] - pos['sl']))} $)\n"
            f"{E_TARGET} Тейк 3R: {_p(pos['tp'])} ({_p(abs(pos['tp'] - pos['entry']))} $)\n"
            f"Лот: {lots_line(lots)} (не меньше 0.01)\n"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита")


def gold_exit(c, risk_pct=0.375):
    tp = c.get('res') == 'TP'
    emo = E_ENTRY if tp else E_STOP
    r = c.get('r', 0)
    long = c['side'] == 'long'
    return (f"{emo} XAUUSD ({DIR_LONG if long else DIR_SHORT}) — {'TP' if tp else 'SL'} {E_TARGET if tp else ''} по {_p(c['exit'])} ({_hm(c['t_exit'])} {_tz()})\n"
            f"{E_MONEY} Итог: {r:+.0f}R ({r * risk_pct:+.2f}% депозита)").replace('  ', ' ')


# ------------------------------------------------------------------ RNG
def rng_zone(sym, z):
    return (f"{E_BELL} RNG · зона ретеста · {_dm(z['t_new'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} ({DIR_LONG}) — пробой проторговки вверх, ждём откат в зону {_p(z['bot'])} – {_p(z['top'])}\n\n"
            f"Вход после касания зоны: инверсия FVG и слом структуры на M5.\n"
            f"Зона действует до {_dm(z['t_end'])}.")


def rng_entry(sym, pos, risk_pct=0.7875, funded_pct=0.590625):
    return (f"{E_BELL} RNG · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} {sym} ({DIR_LONG})\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl0'])}\n"
            f"{E_TARGET} Без тейка. Лесенка 2/2: на +2R стоп в БУ, дальше каждые +2R стоп на +2R выше. Выход через 18 часов.\n"
            f"Лот (челлендж, риск {risk_pct:g}%): {lots_line(pos.get('lots'))}\n"
            f"Лот (фандед, риск {funded_pct:g}%): {lots_line(pos.get('lots_funded'))}\n"
            f"{E_NEWS} Риск: 1R")


def rng_ladder(sym, pos, new_sl, steps):
    k = (new_sl - pos['entry']) / pos['R']
    word = 'в БУ' if abs(k) < 1e-6 else f"на +{k:g}R"
    return f"{E_TARGET} {sym} — лесенка: стоп {word} ({_p(new_sl)}), шаг {steps} ({_hm(pos.get('t_now', pos['t']))} {_tz()})"


def rng_exit(sym, c, risk_pct=0.7875):
    res = c.get('res')
    r = c.get('r', 0)
    emo = E_STOP if res == 'SL' else (E_BE if res in ('БУ', '18ч') and abs(r) < 0.05 else E_ENTRY if r > 0 else E_STOP)
    word = {'SL': 'SL', 'БУ': 'БУ', 'ЛЕСЕНКА': 'закрыта по стопу лесенки', '18ч': 'закрыта через 18 часов'}.get(res, str(res))
    return (f"{emo} {sym} ({DIR_LONG}) — {word} по {_p(c['exit'])} ({_hm(c['t_exit'])} {_tz()})\n"
            f"{E_MONEY} Итог: {r:+.2f}R ({r * risk_pct:+.2f}% депозита при риске {risk_pct:g}%)")
