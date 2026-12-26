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


def lots_block(lots):
    """14.12.2026: лоты столбиком, каждый размер счёта на своей строке (раньше шли в одну строку и цифры сливались)."""
    rows = [f"   {DEP_LBL[d]:>4} → {float(lots.get(d, 0)):.2f}" for d in DEPS if d in (lots or {})]
    return "\nЛот по размеру счёта:\n" + "\n".join(rows) + "\n" if rows else ""


# ------------------------------------------------------------------ золото
def gold_near(ts, side, level, price, sl, tp, dist, lots, risk_pct=0.375, upd=False):
    """23.12.2026: прямо пишем, что делать: «Выставляем» или «Переставляем» (уровень изменился)."""
    kind = 'BUY' if side == 'buy' else 'SELL'
    return (f"{E_BELL} GOLD (120-H3) · ОРДЕР · {_dm(ts)} ({_tz()})\n\n"
            f"{E_WATCH} XAUUSD ({DIR_LONG if side == 'buy' else DIR_SHORT}) — {'Переставляем' if upd else 'Выставляем'} {kind} STOP {_p(level)}\n\n"
            f"Стоп: {_p(sl)}\n"
            f"{E_TARGET} Тейк 3R: {_p(tp)}\n"
            f"До уровня {float(dist):.0f} $ (цена {_p(price)})\n"
            f"Ордер ждёт срабатывания. Изменится уровень — пришлём новую карточку. На выходные снять.\n"
            f"{lots_block(lots)}"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита")


def gold_entry(pos, lots, risk_pct=0.375):
    long = pos['side'] == 'long'
    return (f"{E_BELL} GOLD (120-H3) · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} XAUUSD ({DIR_LONG if long else DIR_SHORT}) — сработал {'BUY' if long else 'SELL'} STOP\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl'])}\n"
            f"{E_TARGET} Тейк 3R: {_p(pos['tp'])}\n"
            f"{lots_block(lots)}"
            f"{E_NEWS} Риск: {risk_pct:g}% депозита")


def _r(v, n=0):
    t = f"{v:+.{n}f}"
    return t.replace('-', '−')


def gold_exit(c, risk_pct=0.375):
    tp = c.get('res') == 'TP'
    r = c.get('r', 0)
    long = c['side'] == 'long'
    d = DIR_LONG if long else DIR_SHORT
    head = f"{E_BELL} GOLD (120-H3) · {'ТЕЙК' if tp else 'СТОП'} · {_dm(c['t_exit'])} ({_tz()})"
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


def _orb_sides(d):
    """11.12.2026: только те ордера, которые советник реально ставит. 14.12.2026: каждый ордер блоком, поля на отдельных строках."""
    sd = d.get('sides') or {}
    out = ''
    if sd.get('buy', True):
        out += f"▲ BUY STOP {_p(d['hi'])} · стоп {_p(d['lo'])}\n     {E_TARGET} Тейк 4R ({_p(d['tp_buy'])})\n"
    else:
        out += f"▲ BUY STOP не ставим: цена уже у верхней границы {_p(d['hi'])}\n"
    out += "\n"
    if sd.get('sell', True):
        out += f"🔻 SELL STOP {_p(d['lo'])} · стоп {_p(d['hi'])}\n     {E_TARGET} Тейк 4R ({_p(d['tp_sell'])})\n"
    else:
        out += f"🔻 SELL STOP не ставим: цена уже у нижней границы {_p(d['lo'])}\n"
    return out


def orb_orders(sym, d):
    """Диапазон открытия готов — выставить ордера (для ручной торговли и справки по советнику)."""
    lots = d.get('lots') or {}
    if not lots:
        from pult_orb import orb_lots, DEPOSITS
        lots = {str(x): orb_lots(x, d['R']) for x in DEPOSITS}
    sd = d.get('sides') or {}
    b, s = sd.get('buy', True), sd.get('sell', True)
    what = 'Выставляем два ордера' if b and s else 'Выставляем один ордер' if b or s else 'Ордера не выставляем'
    two = 'Сработал один — второй сразу удаляем. ' if b and s else ''
    end = f"{E_NEWS} Один вход в день. {two}В {_hm(d['t_close'])} закрываем всё, что осталось." if b or s else ''
    return (f"{E_BELL} ORB · ОРДЕРА · {_dm(d['t_range_end'])} ({_tz()})\n\n"
            f"{E_WATCH} {sym} — {what}\n"
            f"Диапазон открытия: {_p(d['lo'])} – {_p(d['hi'])} (ширина {_p(d['R'])})\n\n"
            f"{_orb_sides(d)}"
            f"{lots_block(lots) if b or s else ''}\n"
            f"{end}").rstrip()


def orb_entry(sym, pos, second=True):
    """second: второй ордер был выставлен, его надо удалить (его цена = стоп этой позиции)."""
    long = pos['side'] == 'long'
    return (f"{E_BELL} ORB · ВХОД · {_dm(pos['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} {sym} ({DIR_LONG if long else DIR_SHORT}) — сработал {'BUY' if long else 'SELL'} STOP\n\n"
            f"Вход {_p(pos['entry'])}\n"
            f"Стоп: {_p(pos['sl'])}\n"
            f"{E_TARGET} Тейк 4R ({_p(pos['tp'])})\n"
            f"{('Удаляем второй ордер: ' + ('SELL' if long else 'BUY') + ' STOP ' + _p(pos['sl']) + chr(10)) if second else ''}"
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


# ------------------------------------------------------------------ SMT и WAVE (24.12.2026): только Funded
FUNDED_ONLY = 'Только Funded и личный депозит'      # выделяется жирным при отправке (notify._bold, web/lib/me.js boldFunded)
_SW = {'SMT': (4, 0.3, 1.5), 'WAVE': (3, 0.5, 2.5)}      # тейк R, риск Funded %, риск личного %


def _fo_lots(lots):
    return lots_block(lots).replace('→ 0.00', '→ не входим, счёт мал').replace('Лот по размеру счёта:', 'Лот по размеру счёта (Funded):')


def _fo_risk(f, p):
    return f"Риск: Funded {f:g}% · Личный {p:g}% депозита".replace('.', ',')


def _fo_res(r, f, p):
    return f"(Funded {_r(r * f, 2)}% · Личный {_r(r * p, 2)}% депозита)"


def smt_ready(a):
    return (f"{E_BELL} SMT · ГОТОВИМСЯ · {_dm(a['t'])} ({_tz()})\n\n"
            f"{E_WATCH} NAS100 ({DIR_LONG if a['side'] == 'long' else DIR_SHORT}) — возможен вход до {_hm(a['t_end'])}\n"
            f"❗️ {FUNDED_ONLY}\n\n"
            f"Пока не входим. Будет подтверждение — пришлём вход.")


def sw_entry(nm, sym, p):
    rr, rk, rp = _SW[nm]
    long = p['side'] == 'long'
    end = (f"Без переноса стопа. В {_hm(p['t_end'])} закрываем, если не вышли раньше." if nm == 'SMT'
           else "Без переноса стопа. Держим до 5 суток. Funded перед выходными закрываем, личный держим.")
    return (f"{E_BELL} {nm} · ВХОД · {_dm(p['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} {sym} ({DIR_LONG if long else DIR_SHORT}) — {'покупаем' if long else 'продаём'} по рынку\n"
            f"❗️ {FUNDED_ONLY}\n\n"
            f"Вход {_p(p['entry'])}\n"
            f"Стоп: {_p(p['sl'])}\n"
            f"{E_TARGET} Тейк {rr}R: {_p(p['tp'])}\n"
            f"{_fo_lots(p.get('lots'))}\n"
            f"{end}\n"
            f"{E_NEWS} {_fo_risk(rk, rp)}")


def sw_exit(nm, sym, c):
    _, rk, rp = _SW[nm]
    r = c.get('r', 0); res = c.get('res')
    how = {'TP': 'TP 🎯 по ', 'SL': 'SL по ', 'TIME': 'закрыто по времени по ', 'WEEK': 'закрыто перед выходными по '}.get(res, 'закрыто по ') + _p(c['exit'])
    title = {'TP': 'ТЕЙК', 'SL': 'СТОП'}.get(res, 'ИТОГ')
    emo = '🟢' if r > 0.05 else ('🔴' if r < -0.05 else '🟤')
    return (f"{E_BELL} {nm} · {title} · {_dm(c['t_exit'])} ({_tz()})\n\n"
            f"{emo} {sym} ({DIR_LONG if c['side'] == 'long' else DIR_SHORT}) — {how}\n"
            f"{'💸' if r < 0 else '💰'} Итог: {_r(r, 2)}R {_fo_res(r, rk, rp)}\n"
            f"❗️ {FUNDED_ONLY}"
            + ("\n\nЛичный депозит: держим дальше до стопа, тейка или 5 суток." if res == 'WEEK' else ''))


# ------------------------------------------------------------------ JPY (25.12.2026): USDJPY, только Funded
_JR, _JRP = 0.2, 1.5      # риск Funded и личного, %


def _jfri(ts):
    """Пятница: Funded закрывается в 21:00, личный в 22:55 (короткие дни у обоих 19:30)."""
    return ' Личный: в 22:55.' if _hm(ts) == '21:00' else ''


def _j(x):
    return f'{float(x):.3f}'


def _jl(lots):
    return _fo_lots(lots)


def jpy_orders(d):
    """План на день: два отложенных ордера. Формат строк BUY STOP / SELL STOP читает личный бот (notify._sig_from_text)."""
    return (f"{E_BELL} JPY · ОРДЕРА · {_dm(d['t_start'])} ({_tz()})\n\n"
            f"{E_WATCH} USDJPY — Выставляем два ордера\n"
            f"❗️ {FUNDED_ONLY}\n\n"
            f"▲ BUY STOP {_j(d['hi'])} · стоп {_j(d['sl_buy'])}\n"
            f"🔻 SELL STOP {_j(d['lo'])} · стоп {_j(d['sl_sell'])}\n"
            f"{_jl(d.get('lots'))}\n"
            f"Один вход в день. Сработал один — второй сразу удаляем.\n"
            f"Не сработали до {_hm(d['t_to'])} — удаляем оба.\n"
            f"Без тейка. В {_hm(d['t_close'])} закрываем, если не вышли по стопу.{_jfri(d['t_close'])}\n"
            f"{E_NEWS} {_fo_risk(_JR, _JRP)}")


def jpy_cancel(d):
    return (f"{E_BELL} JPY · ОТМЕНА · {_dm(d['t_to'])} ({_tz()})\n\n"
            f"{E_WATCH} USDJPY — входа не было, удаляем оба ордера\n"
            f"❗️ {FUNDED_ONLY}")


def jpy_entry(p, had_orders=True):
    """had_orders: участник уже выставил ордера; иначе (открытие за уровнем, перерыв связи) пишем вход по рынку."""
    long = p['side'] == 'long'
    act = f"сработал {'BUY' if long else 'SELL'} STOP" if had_orders else f"{'покупаем' if long else 'продаём'} по рынку"
    return (f"{E_BELL} JPY · ВХОД · {_dm(p['t'])} ({_tz()})\n\n"
            f"{E_ENTRY} USDJPY ({DIR_LONG if long else DIR_SHORT}) — {act}\n"
            f"❗️ {FUNDED_ONLY}\n\n"
            f"Вход {_j(p['entry'])}\n"
            f"Стоп: {_j(p['sl'])}\n"
            f"{_jl(p.get('lots'))}\n"
            f"{('Удаляем второй ордер: ' + ('SELL' if long else 'BUY') + ' STOP.' + chr(10)) if had_orders else ''}"
            f"Без тейка и переноса стопа. В {_hm(p['t_end'])} закрываем, если не вышли по стопу.{_jfri(p['t_end'])}\n"
            f"{E_NEWS} {_fo_risk(_JR, _JRP)}")


def jpy_exit(c):
    r = c.get('r', 0); sl = c.get('res') == 'SL'
    emo = '🟢' if r > 0.05 else ('🔴' if r < -0.05 else '🟤')
    return (f"{E_BELL} JPY · {'СТОП' if sl else 'ИТОГ'} · {_dm(c['t_exit'])} ({_tz()})\n\n"
            f"{emo} USDJPY ({DIR_LONG if c['side'] == 'long' else DIR_SHORT}) — {'SL по ' if sl else 'закрыто по времени по '}{_j(c['exit'])}\n"
            f"{'💸' if r < 0 else '💰'} Итог: {_r(r, 2)}R {_fo_res(r, _JR, _JRP)}\n"
            f"❗️ {FUNDED_ONLY}"
            + ("\n\nЛичный депозит: держим до 22:55." if not sl and _hm(c['t_exit']) == '21:00' else ''))


# ------------------------------------------------------------------ GOLD5 (модели M1..M5)
_GF_WHY = {1: 'H4 FVG · касание · лимитка', 2: 'H4 FVG · слом структуры M5', 3: 'H4 FVG · только шорт · слом M5',
           4: 'H1 FVG · инверсия M15 · Нью-Йорк', 5: 'H4 FVG · инверсия M5'}
_GF_CONF = {2: 'слом структуры M5', 3: 'слом структуры M5', 4: 'инверсия FVG на M15', 5: 'инверсия FVG на M5'}
_GF_WAIT = {2: 'слом структуры M5', 3: 'слом структуры M5', 4: 'инверсию FVG на M15', 5: 'инверсию FVG на M5'}
_GF_SC = (('Челлендж', 2.0), ('Funded', 1.0), ('Личный', 4.5))


def _gf_risk(base):
    return ' · '.join(f"{n} {base * k:g}%" for n, k in _GF_SC)


def _gf_head(x, what, ts, sub=None):
    """18.12.2026: модель(и) в скобках рядом с GOLD5: «GOLD5 (M3) · ВХОД · дата»; для FVG-статусов sub = 'FVG H1'."""
    ms = x.get('tags') or [x['tag']]
    mid = f" · {sub}" if sub else ''
    return f"{E_BELL} GOLD5 ({' · '.join(ms)}){mid} · {what} · {_dm(ts)} ({_tz()})"


def _gf_dir(x):
    return DIR_LONG if x['d'] == 1 else DIR_SHORT


def gf_order(x):
    """M1: выставлена лимитка на краю H4 FVG (до касания)."""
    return (f"{_gf_head(x, 'ЛИМИТКА', x['t_sig'])}\n\n"
            f"{E_WATCH} XAUUSD ({_gf_dir(x)}) — выставлен {'BUY' if x['d'] == 1 else 'SELL'} LIMIT на краю H4 FVG {_p(x['fvg'][0])} – {_p(x['fvg'][1])}\n\n"
            f"Вход {_p(x['entry'])}\n"
            f"Стоп: {_p(x['sl'])}\n"
            f"{E_TARGET} Тейк {x['tp_R']:g}R: {_p(x['tp'])}\n"
            f"Действует в лондонскую сессию, пока FVG не использован.\n"
            f"{E_NEWS} Риск: {_gf_risk(x['risk'])} депозита")


def gf_entry(x):
    kind = 'сработал LIMIT' if x['kind'] == 'limit' else f"подтверждение: {_GF_CONF[x['model']]}"
    be = f"\n{E_BE} Безубыток: стоп в {_p(x['entry'])} после +{x['be']:g}R" if x['be'] else ''
    return (f"{_gf_head(x, 'ВХОД', x['t_entry'])}\n\n"
            f"{E_ENTRY} XAUUSD ({_gf_dir(x)}) — {kind}\n\n"
            f"Вход {_p(x['entry'])}\n"
            f"Стоп: {_p(x['sl0'])}\n"
            f"{E_TARGET} Тейк {x['tp_R']:g}R: {_p(x['tp'])}{be}\n"
            f"Закрытие всего золота в 22:55 сервера, если не вышли раньше.\n"
            f"{E_NEWS} Риск: {_gf_risk(x['risk'])} депозита")


def gf_be(x):
    return (f"{_gf_head(x, 'БЕЗУБЫТОК', x['t_be'])}\n\n"
            f"{E_BE} XAUUSD ({_gf_dir(x)}) — цена прошла +{x['be']:g}R, стоп перенесён в {_p(x['entry'])}")


def gf_exit(x):
    r = x['res_R']; k = x['exit_kind']
    word = {'TP': 'ТЕЙК', 'SL': 'СТОП', 'BE': 'БЕЗУБЫТОК', 'TIME': 'ЗАКРЫТИЕ 22:55'}[k]
    ico = {'TP': '🟢', 'SL': '🔴', 'BE': E_BE, 'TIME': '🟡'}[k]
    tail = {'TP': 'TP 🎯', 'SL': 'SL', 'BE': 'стоп в безубытке', 'TIME': 'закрыто по времени'}[k]
    rk = x['risk']
    res = ' · '.join(f"{n} {_r(r * rk * m, 2)}%" for n, m in _GF_SC)
    return (f"{_gf_head(x, word, x['t_exit'])}\n\n{ico} XAUUSD ({_gf_dir(x)}) — {tail} по {_p(x['exit_px'])}\n"
            f"{'💰' if r > 0 else '💸' if r < 0 else '➖'} Итог: {_r(r, 1)}R ({res} депозита)")


def _gf_tf(tf):
    return 'H4' if tf == 14400 else 'H1'


def gf_fvg(z):
    """17.12.2026: короткий статус — появилась FVG, какие модели её ждут (z: tf, d, bot, top, t, tags)."""
    tf = _gf_tf(z['tf'])
    return (f"{_gf_head({'tags': z['tags']}, 'зона', z['t'], 'FVG ' + tf)}\n\n"
            f"{E_WATCH} XAUUSD ({DIR_LONG if z['d'] == 1 else DIR_SHORT}) — FVG {tf} {_p(z['bot'])} – {_p(z['top'])}\n"
            f"Ждём касания")


def gf_touch(z):
    """17.12.2026: короткий статус — касание FVG, чего именно ждём дальше (z: tf, d, bot, top, t, models)."""
    tf = _gf_tf(z['tf'])
    by = {}
    for tag, mod in z['models']:
        by.setdefault(_GF_WAIT.get(mod, 'подтверждение'), []).append(tag)
    tags = [t for ts_ in by.values() for t in ts_]
    lines = (f"Ждём {next(iter(by))}" if len(by) == 1 else
             '\n'.join(f"{' · '.join(t)} — ждём {c}" for c, t in by.items()))
    return (f"{_gf_head({'tags': tags}, 'касание', z['t'], 'FVG ' + tf)}\n\n"
            f"{E_WATCH} XAUUSD ({DIR_LONG if z['d'] == 1 else DIR_SHORT}) — цена коснулась FVG {tf} {_p(z['bot'])} – {_p(z['top'])}\n"
            f"{lines}")
