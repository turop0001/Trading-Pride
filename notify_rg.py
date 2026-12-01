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
    return (f"{E_BELL} RNG · ① пробой · {_dm(z['t_new'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} ({DIR_LONG}) — пробой проторговки H1 вверх\n"
            f"Зона ретеста {_p(z['bot'])} – {_p(z['top'])}, действует до {_dm(z['t_end'])}\n\n"
            f"Дальше: ② ретест (касание зоны) → ③ слом структуры M5 → ④ медвежья FVG M5 → ⑤ инверсия FVG → вход на следующей свече.")


def _rng_steps(z):
    ok = lambda f: '✔' if f else '…'
    return (f"① пробой ✔ · ② ретест {ok(z.get('state') == 1)} · ③ слом {ok(z.get('mss'))} · "
            f"④ FVG {ok(z.get('fvg') is not None)} · ⑤ инверсия {ok(z.get('inv'))}")


def rng_stage(sym, z, stage):
    """01.12.2026: этапы RNG после пробоя (②–⑤) отдельными сообщениями."""
    if stage == 'touch':
        head, t = '② ретест', z.get('t_k')
        what = f"цена вернулась в зону {_p(z['bot'])} – {_p(z['top'])}. На подтверждение 4 часа (до {_hm((z.get('t_k') or 0) + 48 * 300)})"
    elif stage == 'mss':
        head, t = '③ слом структуры', z.get('t_mss')
        what = f"закрытие M5 выше локального хая {_p(z.get('mss_ref'))}"
    elif stage == 'fvg':
        head, t = '④ медвежья FVG M5', z.get('t_fvg')
        what = f"на откате появился разрыв вниз. ⑤ = закрытие M5 выше {_p(z.get('fvg'))}"
    else:
        head, t = '⑤ инверсия FVG', z.get('t_inv')
        what = f"закрытие M5 выше FVG {_p(z.get('fvg'))}"
    nxt = 'вход на следующей свече' if (z.get('mss') and z.get('inv')) else 'ждём ' + ('③ слом' if not z.get('mss') else ('④ FVG' if z.get('fvg') is None else '⑤ инверсию'))
    return (f"{E_WATCH} RNG · {sym} · {head} ✔ ({_hm(t or z['t_new'])} {_tz()})\n"
            f"{what}\n{_rng_steps(z)}\n→ {nxt}. Отмена: закрытие ниже {_p(z['bot'])}")


def rng_cancel(sym, z):
    return f"{E_WATCH} RNG · {sym} · зона {_p(z['bot'])} – {_p(z['top'])} снята без входа: {z.get('why') or 'условия не выполнены'}"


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
    how = f"SL по {_p(c['exit'])}" if sl else {'БУ': 'закрыто в БУ', 'ЛЕСЕНКА': 'закрыто по стопу', '18ч': 'закрыто через 18 часов'}.get(res, str(res)) + f" {_p(c['exit'])}"
    emo = '🔴' if (sl or r < -0.05) else '🟢'
    return (f"{E_BELL} RNG · {title} · {_dm(c['t_exit'])} ({_tz()})\n\n"
            f"{emo} {sym} ({DIR_LONG}) — {how}\n"
            f"{'💸' if r < 0 else '💰'} Итог: {_r(r)}R ({_r(r * risk_pct, 2)}% депозита)")