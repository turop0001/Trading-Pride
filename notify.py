#!/usr/bin/env python3
"""Общий облачный модуль отправки + форматирование сообщений Пульта.
Используется live_check.py и report-задачами (через
python3 -c "from sys import path; path.insert(0,'/home/claude/ts/full'); from notify import ...").
Ничего не требует локального компьютера пользователя.

Формат сообщений — по образцу, который пользователь прислал 26.09.2026 (структура + эмодзи).
"""
import json, os, urllib.request, urllib.parse
import datetime as _dt
try:
    from zoneinfo import ZoneInfo as _ZI
except Exception:
    _ZI = None


def _tz():
    """29.10.2026 (решение владельца): в сообщениях вместо «Рига» — пояс UTC+2 (зима) / UTC+3 (лето)."""
    try:
        h = int(_dt.datetime.now(_ZI('Europe/Riga')).utcoffset().total_seconds() // 3600)
    except Exception:
        h = 3
    return f'UTC+{h}'


# ПЕРЕНОС НА GITHUB ACTIONS (29.09.2026): токен и chat_id теперь берутся из переменных
# окружения (GitHub Secrets: TG_BOT_TOKEN, TG_CHAT_ID, необязательно TG_THREAD_ID) —
# так секреты не лежат в репозитории открытым текстом. CFG_PATH оставлен как запасной
# путь (для локального запуска вне GitHub Actions, если такой файл всё же есть рядом).
CFG_PATH = os.environ.get('TG_CONFIG_PATH', 'tg_config.json')

# --- emoji-конвенция (выбор пользователя: "Текст + смайлы-маркеры статуса") ---
E_ENTRY = '\U0001F7E2'    # 🟢 вход / подтверждено / вынос в сторону сделки
E_SKIP  = '⚪'        # ⚪ скип (в стиле присланного образца)
E_STOP  = '\U0001F534'    # 🔴 стоп/отмена (используется отдельно, не для рутинного скипа)
E_BE    = '\U0001F7E4'    # 🟤 закрыта в БУ / в 22:00 (коричневый; зелёный только TP)
E_WATCH = '\U0001F7E1'    # 🟡 наблюдаем / внутри бокса, вынос ещё не подтверждён
E_NEWS  = '⚠️'  # ⚠️ новости / риск
E_BELL  = '\U0001F6CE️'  # 🛎️ заголовок отчёта/сигнала
E_CHART = '\U0001F4CA'    # 📊 отчёт/обновление
E_CLOCK = '\U0001F570️'  # 🕰️ окно закрыто (мантийные часы, с VS16)
E_DOT   = '\U0001F538'    # 🔸 пункт
E_EYES  = '\U0001F440'    # 👀 наблюдаем (секция)
E_TARGET = '\U0001F3AF'   # 🎯 цель/тейк
E_MONEY = '\U0001F4B0'    # 💰 итог по деньгам
E_NEXT  = '⏰'        # ⏰ следующее окно
E_OPEN  = '\U0001F7E2'    # 🟢 окно открыто
E_CLOSED = '\U0001F6D1'   # 🛑 окно закрыто
E_PREP  = '⚠️'   # ⚠️ ГОТОВИМСЯ — вынос/выкуп уже идёт, это НЕ то же самое, что жёлтое "наблюдаем"
                     # (испр. 28.09.2026 по просьбе пользователя: разные значки для разных стадий)

DIR_LONG = '▲ LONG'    # ▲ LONG (подтверждённое направление — уже был вынос своей стороны)
DIR_SHORT = '\U0001F53B SHORT'  # 🔻 SHORT
# ИСПРАВЛЕНО 28.09.2026 (повторно): LONG-маркер сменён с 🔺 на чёрный треугольник ▲ по
# прямой просьбе пользователя, во всех отчётах/обновлениях/сигналах — SHORT остаётся 🔻.
# ИСПРАВЛЕНО 29.09.2026: слово "bias" убрано из всех текстов Telegram, DIR_BIAS_* удалены.


def fmt_line(status, symbol, direction, note):
    """status: 'skip' | 'entry' | 'watch' | 'prep'. Одна строка по инструменту.
    ИСПРАВЛЕНО 28.09.2026: note — короткое слово статуса ("НАБЛЮДАЕМ"/"СКИП"/"ГОТОВИМСЯ",
    с необязательной краткой пометкой в скобках у ГОТОВИМСЯ), а не полное предложение —
    подробности (bias/причина) переехали в direction, тоже в короткой форме."""
    emo = {'skip': E_SKIP, 'entry': E_ENTRY, 'watch': E_WATCH, 'prep': E_PREP}.get(status, E_WATCH)
    if 'ЗАКРЫТА - SL' in str(note):
        emo = E_STOP  # 🔴 стоп; ⚪ только для СКИП
    elif 'ЗАКРЫТА - БУ' in str(note) or 'ЗАКРЫТА - 22:00' in str(note):
        emo = E_BE    # 🟤 коричневый; зелёный — только TP
    # 14.12.2026: две строки — инструмент отдельно, статус под ним, чтобы цифры в статусе не сливались с названием
    return f"{emo} {symbol} ({direction})\n     {note}"


# ИСПРАВЛЕНО 28.09.2026 (по образцу пользователя, отчёт 10:04 переделан): отчёт ОТКРЫТИЯ
# окна (10:00 Тип A / 16:30 Тип C) — это отдельный, короткий формат: только per-инструмент
# статус (bias уже определён ДО выноса — long/short/скип по сравнению с вчерашним боксом)
# и ссылка на следующее окно. БЕЗ "итог дня" и БЕЗ блока новостей — их здесь никогда не было
# по методологии (см. трейдинг/система-и-анализ.md), они по ошибке добавлялись в старый
# промпт report-задачи. "Итог дня" появляется только в build_daily_summary (после закрытия
# ОБОИХ окон, вечером). Новости даём отдельной строкой только если сам пользователь просит.
import re as _re

def _compact(lines):
    """15.12.2026: строки «НАБЛЮДАЕМ» и «СКИП» по нескольким инструментам сводим в одну строку через « | »:
    «🟡 НАБЛЮДАЕМ: AUDUSD | NAS100 | US30».
    17.12.2026: любые другие одинаковые статусы (например «ВЫНОС») тоже в одну запись через « | »:
    18.12.2026: «ВЫНОС» теперь тоже в одну строку со статусом впереди, без слова внизу:
    «⚠️ ВЫНОС: UK100 (▲ LONG) | NAS100 (🔻 SHORT) | US30 (🔻 SHORT)». Статусы с разными цифрами (вход, закрыта) остаются подробными."""
    keep, groups, order, other, slots = [], {}, [], {}, {}
    for l in lines:
        m = _re.match(r'^(\S+) (\S+) \((.*?)\)\n\s+(.+?)\s*$', str(l), _re.S)
        if not m:
            keep.append(l); continue
        emo, sym, d, note = m.groups()
        if note in ('НАБЛЮДАЕМ', 'СКИП', 'ВЫНОС', 'ВЫНОС — ждём инверсию FVG'):
            k = (emo, note)
            if k not in groups:
                groups[k] = []; order.append(k)
            groups[k].append(sym if d.strip() in ('—', '-', '') else f"{sym} ({d})")
            continue
        k = (emo, note)
        if k not in other:
            other[k] = []; slots[k] = len(keep); keep.append(None)
        other[k].append((l, sym if d.strip() in ('—', '-', '') else f"{sym} ({d})"))
    for k, it in other.items():
        keep[slots[k]] = it[0][0] if len(it) == 1 else f"{k[0]} " + " | ".join(x[1] for x in it) + f"\n     {k[1]}"
    out = [f"{emo} {note}: " + " | ".join(items) for (emo, note) in order for items in [groups[(emo, note)]]]
    return keep, out


def build_window_open(date, window_label, window_range, lines, next_label=None, next_time=None):
    head = f"{E_BELL} Отчёт· {date} · Окно {window_label} ({window_range} {_tz()}) открыто {E_OPEN}\n\n"
    keep, comp = _compact(lines)
    body = "\n\n".join(keep) + (("\n\n" if keep else "") + "\n".join(comp) if comp else "")
    tail = ""
    if next_label and next_time:
        tail = f"\n\n{E_NEXT} Следующее окно — тип {next_label} (NY), старт {next_time}."
    return head + body + tail


def build_window_closed(date, window_label, window_range, lines, next_label=None, next_time=None,
                         trades=0, pct=0.0, end_time=None):
    """Отчёт закрытия окна без сделок (или с ними — lines уже готовые строки по инструментам)."""
    head = f"{E_BELL} Отчёт · {date} · Окно {window_label} ({window_range} {_tz()}) закрыто {E_CLOSED}\n\n"
    sign = '+' if pct > 0 else ('-' if pct < 0 else '')
    head += f"{E_CHART} Итог окна {window_label}: {trades} сделок, {sign}{abs(pct):.1f}% депозита\n\n"
    if end_time:
        head += f"{E_CLOCK} Окно {window_label} закрыто в {end_time}.\n"
    if trades == 0:
        head += f"{E_DOT} Сделок по типу {window_label} сегодня не было"
        lines = []   # 01.12.2026: без списка инструментов — короче
    elif lines:
        head += f"{E_DOT} Сделки:\n\n"
    body = "\n".join(lines)
    tail = ""
    if next_label and next_time:
        tail = f"\n\n{E_NEXT} Следующее окно — (тип {next_label}), старт ({next_time})."
    return head + body + tail


def build_update(date, window_label, time_str, changed_lines, unchanged_lines=None):
    """changed_lines — строки инструментов, у которых статус ИЗМЕНИЛСЯ с прошлой проверки
    (это и есть сама суть "Обновления"). unchanged_lines — остальные, группой "Без изменений:"
    (испр. 28.09.2026: раньше заголовок группы был "Наблюдаем", хотя туда попадали и скип-строки —
    неточно; по образцу пользователя правильный заголовок именно "Без изменений:")."""
    head = f"{E_CHART} Обновление · окно {window_label} · {date} ({time_str} {_tz()})\n\n"
    ck, cc = _compact(changed_lines)
    body = "\n\n".join(ck) + (("\n\n" if ck else "") + "\n".join(cc) if cc else "")
    tail = ""
    if unchanged_lines:
        uk, uc = _compact(unchanged_lines)
        tail = "\n\n— Без изменений —\n\n" + "\n".join(uc) + (("\n\n" if uc and uk else "") + "\n\n".join(uk) if uk else "")
    return head + body + tail


def build_signal(date, window_label, time_str, symbol, direction, entry, stop, target_2r, risk_pct, note='есть order flow', rr=2, trail=False, be_at=None, lstep=1, llag=1):
    risk = "Риск: 1R"
    if trail:
        ls, lg = float(lstep), float(llag)
        first = f"на +{ls:g}R стоп в БУ" if abs(ls - lg) < 1e-9 else f"на +{ls:g}R стоп на +{ls - lg:g}R"
        rule = f"Лесенка {ls:g}/{lg:g}: {first}, дальше каждые +{ls:g}R стоп подтягивается (пришлю уведомление)"
        return (f"{E_BELL} СИГНАЛ · тип {window_label} · {date} ({time_str} {_tz()})\n\n"
                f"{E_ENTRY} {symbol} ({direction}):\n\n"
                f"{'Вход по лимитке' if window_label == 'C' else 'Вход'} {entry} · {time_str}\n"
                f"Стоп: {stop}\n"
                f"{E_TARGET} Без тейка. {rule}: первый шаг {be_at}. Выход в 22:00.\n"
                f"{E_NEWS} {risk}")
    return (f"{E_BELL} СИГНАЛ · тип {window_label} · {date} ({time_str} {_tz()})\n\n"
            f"{E_ENTRY} {symbol} ({direction}):\n\n"
            f"Вход {entry} · {time_str}\n"
            f"Стоп: {stop}\n"
            f"{E_TARGET} Цель {float(rr):g}R: {target_2r}\n"
            f"{E_NEWS} {risk}")


def build_order(date, window_label, time_str, symbol, direction, side, entry, stop, lstep=1, llag=1, until='18:30', update=False):
    """30.10.2026 (решение владельца): для Типа C ДО входа — «Выставляем SELL/BUY STOP ордер» + цифры; «ВХОД» только когда лимитка сработала."""
    kind = 'BUY' if side == 'long' else 'SELL'
    ls, lg = float(lstep), float(llag)
    first = f"на +{ls:g}R стоп в БУ" if abs(ls - lg) < 1e-9 else f"на +{ls:g}R стоп на +{ls - lg:g}R"
    verb = 'Обновляем' if update else 'Выставляем'
    return (f"{E_BELL} ОРДЕР · тип {window_label} · {date} ({time_str} {_tz()})\n\n"
            f"{E_PREP} {symbol} ({direction}) — {verb} {kind} STOP ордер\n\n"
            f"Цена: {entry}\n"
            f"Стоп: {stop}\n"
            f"{E_TARGET} Без тейка. Лесенка {ls:g}/{lg:g}: {first}. Выход в 22:00.\n"
            f"Ордер действует до {until}.\n"
            f"{E_NEWS} Риск: 1R")


def build_order_cancel(date, window_label, time_str, symbol, direction, side, entry, reason):
    """30.10.2026: отмена ордера — без красного кружка (красный только для SL)."""
    kind = 'BUY' if side == 'long' else 'SELL'
    why = str(reason or '').strip()
    why = 'правила больше не проходят' if why in ('', 'СКИП') else why
    return (f"{E_BELL} ОТМЕНА ОРДЕРА · тип {window_label} · {date} ({time_str} {_tz()})\n\n"
            f"{E_SKIP} {symbol} ({direction}) — Отменяем {kind} STOP ордер {entry}\n\n"
            f"Причина: {why}")


def build_tp_hit(symbol, direction, target_price, time_str, pct):
    return (f"{E_ENTRY} {symbol} ({direction}) — TP {E_TARGET} +2R по {target_price} ({time_str} {_tz()})\n"
            f"{E_MONEY} Итог: {pct:+.1f}% депозита")


MODEL_ICON = {}   # 15.12.2026: иконки моделей убраны — у всех заголовков один и тот же значок, смысловые смайлы только у результата сделки
E_HEAD = '\U0001F539'   # 🔹 заголовок модели (одинаковый у всех)
_NM = {'GOLD': 'GOLD (120-H3)'}   # 17.12.2026: старое золото в отчётах называется GOLD (120-H3)


def daily_title_models(sections):
    """Подпись к заголовку отчёта дня по фактически вошедшим моделям: «Тип A · RNG · GOLD»."""
    return ' · '.join((_NM.get(l, l) if l in ('RNG', 'GOLD', 'GOLD5', 'ORB', 'SMT', 'WAVE', 'JPY') else f'Тип {l}') for l, _ls, _w in sections)


def _one_line(l):
    """«🔴 AUDUSD (▲ LONG)\n     ЗАКРЫТА - SL в 12:30 · −1.0R» -> «🔴 AUDUSD · LONG · ЗАКРЫТА - SL в 12:30 · −1.0R» (одна строка на сделку)."""
    m = _re.match(r'^(\S+) (\S+) \((.*?)\)\n\s+(.*)$', str(l), _re.S)
    if not m: return l
    e, sym, d, note = m.groups()
    d = d.replace('▲ ', '').replace('\U0001F53B ', '').strip()
    note = note.replace('ЗАКРЫТА - ', '').replace('ЗАКРЫТА ', '')
    return f"{e} {sym} · {d} · {note}"


# 26.12.2026: праздники для отчёта дня (полностью закрытые и короткие дни; те же даты, что в web/lib/holiday.js)
_CLOSED = {'25.12': 'Рождество', '01.01': 'Новый год', '26.03.2027': 'Страстная пятница', '24.12.2027': 'Рождество'}
_SHORT = {'24.12.2026': 'канун Рождества', '31.12': 'канун Нового года'}


def _no_trades(date):
    """Отчёт дня без единой сделки: одна строка с причиной вместо списка «сделок не было»."""
    key = lambda t: t.get(date) or t.get(str(date)[:5])
    if key(_CLOSED): return f"Сделок не было, рынок закрыт: {key(_CLOSED)}."
    if key(_SHORT): return f"Сделок не было. Короткий день: {key(_SHORT)}."
    return "Сделок не было: условий для входа по системе не появилось."


def build_daily_summary(date, sections, total_pct, extra=None):
    """26.12.2026: только модели со сделками, остальные одной строкой «Без сделок: …»; если сделок не было совсем, одна строка с причиной.
    Тип C не показывается. sections: список (window_label, [строки], [наблюдаем])."""
    head = f"{E_CHART} Отчёт дня · {date}"
    out, idle, traded_main = [head, ""], [], False
    for label, lines, watch in sections:
        if label == 'C': continue
        nm = _NM.get(label, label) if label in ('RNG', 'GOLD', 'GOLD5', 'ORB', 'SMT', 'WAVE', 'JPY') else f'Тип {label}'
        tr = [l for l in lines if 'СКИП' not in l.upper() and 'нет данных' not in l]
        if not tr:
            idle.append(nm); continue
        out.append(f"{E_HEAD} {nm}")
        out.extend(_one_line(l) for l in tr)
        if label not in ('ORB', 'GOLD5', 'SMT', 'WAVE', 'JPY') and any('\U0001F7E1' not in str(l) for l in tr): traded_main = True   # открытая сделка (🟡) ещё не результат
        out.append("")
    if len(out) == 2:
        return head + "\n\n" + _no_trades(date)
    if idle: out += ["Без сделок: " + ", ".join(idle), ""]
    res = []
    if round(total_pct, 1) != 0:
        res.append(f"• Тип A / RNG / GOLD (120-H3): {'+' if total_pct > 0 else '−'}{abs(total_pct):.1f}R")
    elif traded_main:
        res.append("• Тип A / RNG / GOLD (120-H3): 0,0R")
    res += [f"• {x}" for x in (extra or [])]
    if res: out += [f"{E_TARGET} Итог дня"] + res
    return "\n".join(out).rstrip()

# --- Недельный отчёт (утверждён пользователем 06.10.2026): пятница 22:00 Рига, риск 1% на сделку, отдельно Тип A и C ---
import re as _re

SW_RISK = {'S': 0.3, 'W': 0.5, 'J': 0.2}
# 30.12.2026: риск на сделку по типам счетов, % депозита (как RISK в web/lib/me.js; для GOLD5 — множитель к базовому риску модели)
KIND_RISK = {
    'challenge': {'A': 1.5, 'C': 0.75, 'R': 0.7875, 'G': 0.375, 'O': 0.2, 'F': 2},
    'funded': {'A': 1.575, 'C': 0.7875, 'R': 0.590625, 'G': 0.375, 'O': 0.2, 'F': 1, 'S': 0.3, 'W': 0.5, 'J': 0.2},
    'personal': {'A': 7.875, 'C': 7.875, 'R': 2.95312, 'G': 1.875, 'F': 4.5, 'S': 1.5, 'W': 2.5, 'J': 1.5},
}
KIND_HEAD = {'challenge': '🏁 Челлендж', 'funded': '💎 Live · Funded', 'personal': '🏦 Личный депозит'}
_EXTRA_NM = {'C': 'Тип C', 'S': 'SMT', 'W': 'WAVE', 'J': 'JPY'}


def kind_blocks(items, d0, d1, cut_ts, weekly=False, own=False):
    """Итог периода по типам счетов: {тип: текст}. На челлендже участников тип C не считаем; own=True (владелец торгует советником) — считаем.
    SMT, WAVE и JPY только на Funded и личном. Риск у каждого типа свой."""
    out = {}
    for kind, rk in KIND_RISK.items():
        n = tp = sl = 0; pc = 0.0; ex = {}
        for it in items:
            t = it.get('type')
            if t not in rk or (t == 'C' and kind == 'challenge' and not own): continue
            if not (str(d0) <= rep_date(it, weekly) <= str(d1)) or not _rg_closed_by(it, cut_ts): continue
            p = _weekly_parse(it)
            if not p: continue
            v = p[1] * rk[t] / {'O': 0.2, **SW_RISK}.get(t, 1)
            n += 1; tp += p[0] == 'TP'; sl += p[0] == 'SL'; pc += v
            if t in _EXTRA_NM:
                e = ex.setdefault(t, [0, 0.0]); e[0] += 1; e[1] += v
        be = n - tp - sl
        s = f"{KIND_HEAD[kind]}: " + (f"{_fmt2(pc)}% депозита\n{n} {'сделка' if n % 10 == 1 and n % 100 != 11 else 'сделки' if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else 'сделок'} · {E_ENTRY} {tp} · {E_STOP} {sl}" + (f" · {E_BE} {be}" if be else '') + f" · WR {round(tp / n * 100)}%" if n else 'сделок не было')
        if ex: s += '\nВ том числе: ' + ' · '.join(f"{_EXTRA_NM[t]} {_fmt2(ex[t][1])}% ({ex[t][0]})" for t in 'CSWJ' if t in ex)
        out[kind] = s
    return out


def _fmt2(x):
    return ('+' if x > 0.004 else '\u2212' if x < -0.004 else '') + f"{abs(x):.2f}"


def _weekly_parse(item):
    """Закрытая сделка из state/history.json → (out, r) или None. out: TP / SL / BE; r — результат в R (1R = 1% депозита)."""
    if item.get('type') in SW_RISK:             # 30.12.2026: SMT, WAVE, JPY: r в R, в отчёте % депозита с риском Funded
        v = float(item.get('r') or 0) * SW_RISK[item['type']]
        return ('TP' if v > 0.01 else 'SL' if v < -0.01 else 'BE'), v
    if item.get('type') in ('R', 'G'):          # RNG / GOLD из журнала ветки rg: r уже в R
        v = float(item.get('r') or 0)
        return ('TP' if v > 0.05 else 'SL' if v < -0.05 else 'BE'), v
    if item.get('type') == 'F':                 # GOLD5 (12.2026): r в R, % депозита = R × базовый риск модели M1..M5
        _br = {1: 0.40, 2: 0.30, 3: 0.75, 4: 0.50, 5: 0.35}
        try: _m = int(str(item.get('model') or '')[-1])
        except Exception: _m = 5
        v = float(item.get('r') or 0) * _br.get(_m, 0.35)
        return ('TP' if v > 0.01 else 'SL' if v < -0.01 else 'BE'), v
    if item.get('type') == 'O':                 # ORB (06.12.2026): r в R, риск 0,2% → в отчёте % депозита
        v = float(item.get('r') or 0) * 0.2
        return ('TP' if v > 0.01 else 'SL' if v < -0.01 else 'BE'), v
    res = str(item.get('result') or '')
    if 'ВХОД' not in res and 'ЗАКРЫТА' not in res: return None
    m = _re.search(r'([+\u2212\-]\d+(?:[.,]\d+)?)\s*R', res)
    val = float(m.group(1).replace('\u2212', '-').replace(',', '.')) if m else None
    if 'TP' in res: return 'TP', (val if val is not None else 2.0)
    if 'SL' in res: return 'SL', -1.0
    if 'БУ' in res: return 'BE', 0.0
    if '22:00' in res and val is not None:
        return ('TP' if val > 0 else 'SL' if val < 0 else 'BE'), val
    return None



def _rg_closed_by(it, cut_ts):
    """RNG/GOLD: в отчёт идут только сделки, закрытые к моменту отсечки (пятница 22:00 Рига)."""
    return not (it.get('type') in ('R', 'G', 'F', 'O', 'S', 'W', 'J') and it.get('t_exit') and int(it['t_exit']) > cut_ts)


def rep_date(it, weekly=False):
    """30.12.2026: к какому дню отчёта относится сделка. RNG, GOLD, GOLD5, ORB — по дню закрытия (раньше по дню входа: сделка,
    закрытая на следующей неделе или в следующем месяце, не попадала ни в один отчёт). В недельном закрытые в пятницу после 22:00 — в понедельник."""
    d = it.get('date') or ''
    if it.get('type') not in ('R', 'G', 'F', 'O', 'S', 'W', 'J') or not it.get('t_exit'):
        return d
    import zoneinfo, datetime as __dt
    x = __dt.datetime.fromtimestamp(int(it['t_exit']), zoneinfo.ZoneInfo('Europe/Riga'))
    if weekly and x.weekday() == 4 and int(it['t_exit']) > _cut_ts(x.date()):
        x += __dt.timedelta(days=3)
    return str(x.date())


def _cut_ts(d, hour=22, minute=0):
    import zoneinfo, datetime as __dt
    return int(__dt.datetime(d.year, d.month, d.day, hour, minute, tzinfo=zoneinfo.ZoneInfo('Europe/Riga')).timestamp())

_TYPE_NM = {'A': 'Тип A', 'C': 'Тип C', 'R': 'RNG', 'G': 'GOLD', 'F': 'GOLD5', 'O': 'ORB'}


def _fmt_r(x):
    return ('+' if x > 0 else '\u2212' if x < 0 else '') + f"{abs(x):.1f}"


def build_weekly(mon, fri, items):
    """mon/fri — datetime.date (понедельник и пятница недели); items — записи state/history.json."""
    rows = {'A': [], 'R': [], 'G': [], 'F': [], 'O': []}  # 01.12.2026: Тип C убран из отчётов
    for it in sorted(items, key=lambda x: (rep_date(x, True), x.get('symbol') or '')):
        d = rep_date(it, True)
        if not (str(mon) <= d <= str(fri)): continue
        t = it.get('type')
        if t not in rows: continue
        if not _rg_closed_by(it, _cut_ts(fri)): continue
        p = _weekly_parse(it)
        if not p: continue
        rows[t].append((d, it.get('symbol') if t != 'F' else f"{it.get('symbol')}, {it.get('model') or 'GOLD5'}", it.get('side'), p[0], p[1]))
    out = [f"{E_CHART} Недельный отчёт · {mon.strftime('%d.%m')} \u2013 {fri.strftime('%d.%m.%Y')}",
           f"(пятница, 22:00 {_tz()} · риск 1% на сделку)", ""]
    tot_n = tot_tp = tot_sl = tot_be = 0
    tot_r = 0.0
    for t in ('A', 'R', 'G', 'F', 'O'):
        r = rows[t]
        nm = _TYPE_NM[t]
        out.append(f"{nm}:")
        if not r:
            out.append("Сделок не было")
            out.append(f"{E_TARGET} {nm}: 0.0R · 0.0% депозита")
            out.append("")
            continue
        for d, sym, side, o, x in ([] if t == 'O' else r):   # ORB — только общие цифры, без списка по инструментам
            emo = E_ENTRY if o == 'TP' else E_STOP if o == 'SL' else E_BE
            dirr = DIR_LONG if side == 'long' else DIR_SHORT
            word = 'TP' if o == 'TP' else 'SL' if o == 'SL' else '\u0411\u0423'
            out.append(f"{emo} {d[8:10]}.{d[5:7]} {sym} ({dirr}) \u2014 {word} {_fmt_r(x)}%")
        n = len(r); tp = sum(1 for x in r if x[3] == 'TP'); sl = sum(1 for x in r if x[3] == 'SL'); be = n - tp - sl
        rr = sum(x[4] for x in r)
        if t != 'O': out.append("")
        out.append(f"\u0421\u0434\u0435\u043b\u043e\u043a {n} \u00b7 {E_ENTRY} TP {tp} \u00b7 {E_STOP} SL {sl}" + (f" \u00b7 {E_BE} \u0411\u0423 {be}" if be else "") + f" \u00b7 WR {round(tp / n * 100)}%")
        out.append(f"{E_TARGET} {nm}: {_fmt_r(rr)}{'%' if t in ('O', 'F') else 'R'} \u00b7 {_fmt_r(rr)}% \u0434\u0435\u043f\u043e\u0437\u0438\u0442\u0430")
        out.append("")
        tot_n += n; tot_tp += tp; tot_sl += sl; tot_be += be; tot_r += rr
    wr = round(tot_tp / tot_n * 100) if tot_n else 0
    out.append(f"{E_CHART} \u0418\u0442\u043e\u0433\u043e \u0437\u0430 \u043d\u0435\u0434\u0435\u043b\u044e: {tot_n} \u0441\u0434\u0435\u043b\u043e\u043a \u00b7 {E_ENTRY} TP {tot_tp} \u00b7 {E_STOP} SL {tot_sl}" + (f" \u00b7 {E_BE} \u0411\u0423 {tot_be}" if tot_be else "") + f" \u00b7 WR {wr}%")
    out.append(f"{E_TARGET} \u0418\u0442\u043e\u0433 \u043d\u0435\u0434\u0435\u043b\u0438: {_fmt_r(tot_r)}R \u00b7 {_fmt_r(tot_r)}% \u0434\u0435\u043f\u043e\u0437\u0438\u0442\u0430")
    return "\n".join(out)



def _sig_from_text(text):
    """Структура входа/ордера из текста сигнала для личного бота (лоты по счетам). None, если это не вход."""
    import re
    head = text.split('\n', 1)[0]
    sys_ = model = None
    m = re.search(r'СИГНАЛ · тип ([AC])\b', head)
    if m: sys_ = m.group(1)
    elif 'GOLD (120-H3) · ОРДЕР' in head or 'GOLD (120-H3) · цена у уровня' in head:
        # 23.12.2026: у уровня стоит отложенный ордер, личный бот считает к нему лоты по счетам
        mo = re.search(r'(BUY|SELL) STOP (-?[\d.]+)', text); mz = re.search(r'Стоп:? (-?[\d.]+)', text)
        if not (mo and mz): return None
        return {'sys': 'GOLD', 'model': None, 'sym': 'XAUUSD', 'side': mo.group(1).lower(), 'entry': float(mo.group(2)), 'sl': float(mz.group(1)), 'order': True}
    elif any(k in head for k in ('ЗОЛОТО · ВХОД','ЗОЛОТО · цена у уровня','GOLD (120-H3) · ВХОД','GOLD (120-H3) · цена у уровня')): sys_ = 'GOLD'
    elif 'RNG · ВХОД' in head: sys_ = 'RNG'
    elif 'ORB · ВХОД' in head: sys_ = 'ORB'
    elif 'SMT · ВХОД' in head: sys_ = 'SMT'      # 24.12.2026: только Funded
    elif 'WAVE · ВХОД' in head: sys_ = 'WAVE'
    elif 'JPY · ВХОД' in head: sys_ = 'JPY'      # 25.12.2026: только Funded
    elif 'ORB · ОРДЕРА' in head or 'ORB · ордера' in head or 'JPY · ОРДЕРА' in head:
        # 14.12.2026: ордера ORB — личный бот тоже получает лоты по счетам (до срабатывания), расчёт по ширине диапазона
        mb = re.search(r'BUY STOP (-?[\d.]+) · стоп (-?[\d.]+)', text); ms2 = re.search(r'SELL STOP (-?[\d.]+) · стоп (-?[\d.]+)', text)
        my2 = re.search(r'\b([A-Z]{2,7}\d{0,3}) — (?:Выставляем|диапазон)', text)
        if not (my2 and (mb or ms2)): return None
        e_, s_ = (mb.groups() if mb else ms2.groups())
        return {'sys': 'JPY' if 'JPY · ' in head else 'ORB', 'model': None, 'sym': my2.group(1), 'side': 'buy' if mb else 'sell', 'entry': float(e_), 'sl': float(s_), 'order': True}
    else:
        m = re.search(r'GOLD5 (?:· )?\(?(M\d)\)? · (ВХОД|ЛИМИТКА)', head)   # 23.12.2026: модель в скобках «GOLD5 (M4)» (с 18.12 лоты к входам GOLD5 не считались)
        if m: sys_, model = 'GOLD5', m.group(1)
    if not sys_ or 'Вход' not in text: return None
    me = re.search(r'Вход (?:по лимитке )?(-?[\d.]+)', text); ms = re.search(r'Стоп: (-?[\d.]+)', text)
    my = re.search(r'\b([A-Z]{2,7}\d{0,3}) \(', text.split('\n', 1)[-1])   # без заголовка («GOLD (120-H3)» не символ)
    if not (me and ms and my): return None
    low = text.upper()
    side = 'sell' if ('SHORT' in low or 'SELL' in low.split('СТОП')[0]) else 'buy'
    if 'LONG' in low and 'SHORT' not in low: side = 'buy'
    return {'sys': sys_, 'model': model, 'sym': my.group(1), 'side': side, 'entry': float(me.group(1)), 'sl': float(ms.group(1))}


BLOCKS_HEAD = '\n\n📊 По типам счетов\nРиск каждого типа, без учёта защиты (снижения риска в просадке)\n\n'


def _mirror(text, photo_path=None, blocks=None, own=None):
    """Личная копия сообщения в Telegram владельца через Vercel (/api/me/push). Нужен секрет PULT_KEY; без него или без привязки бота — тихо ничего."""
    key = os.environ.get('PULT_KEY', '').strip()
    if not key:
        return False
    try:
        import base64
        kind = 'report' if any(w in text for w in ('Недельный отчёт', 'Месячный отчёт', 'Отчёт дня', 'Итоги недели', 'Итоги месяца')) else 'signal'
        body = {'text': text, 'kind': kind}
        if blocks:      # 30.12.2026: итог по типам счетов: сайт добавляет только те типы, которые есть у человека
            body.update(blocks=blocks, own=own or blocks, blocksHead=BLOCKS_HEAD)
        try:
            sg = None if photo_path else _sig_from_text(text)
            if sg:
                try:
                    import pult_ctx_sig as _cs; sg = _cs.enrich(sg)   # режим рынка, новости, фильтр ORB для Funded
                except Exception as e: print('сигнал без дополнений:', str(e)[:80])
                body['sig'] = sg
        except Exception:
            pass
        if photo_path:
            body['photo'] = base64.b64encode(open(photo_path, 'rb').read()).decode()
        site = os.environ.get('PULT_SITE', 'https://trading-pride-three.vercel.app')
        last = None
        for att in (1, 2, 3):   # 16.12.2026: три попытки с паузой (лимит GitHub на стороне сайта бывает временным), ответ сервера в лог
            try:
                req = urllib.request.Request(site + '/api/me/push', json.dumps(body).encode(), {'Content-Type': 'application/json', 'x-pult-key': key})
                last = json.load(urllib.request.urlopen(req, timeout=30))
                print('личный бот: ответ сервера', json.dumps(last, ensure_ascii=False)[:160])   # 16.12.2026: всегда пишем ответ (skipped/err/fan) для диагностики
                if last.get('ok') and not last.get('skipped') and not last.get('err'): return True
                if last.get('skipped') == 'muted': return True   # уведомления этого типа выключены в кабинете — не ошибка
                import time as _t; _t.sleep(6)
            except Exception as e:
                print('личный бот: попытка', att, 'не удалась:', str(e)[:80])
                import time as _t; _t.sleep(6)
        return False
    except Exception as e:
        print('личный бот: не отправлено:', str(e)[:80])
        return False


# 23.12.2026: id закрытого канала «Trading Pride | Сигналы» (не секрет: писать туда может только бот-админ). Секрет TG_BASIC_CHAT_ID его переопределяет, «0» выключает копию.
BASIC_CHAT = '-1005701388550'


def _basic_copy(tok, text='', photo=None):
    """13.12.2026: тариф «Базовый» — те же сообщения дублируются в закрытый канал «Сигналы»
    (TG_BASIC_CHAT_ID, id вида -100...). Текст группы не содержит лотов/счетов (только R и % депозита),
    персональные лоты идут отдельно через _mirror (личный бот). id берётся из TG_BASIC_CHAT_ID или BASIC_CHAT; тестовые сообщения не копируются.
    Ошибки канала не влияют на основную отправку."""
    chat = os.environ.get('TG_BASIC_CHAT_ID', '').strip() or BASIC_CHAT
    if chat == '0' or not chat or not tok or 'ТЕСТ' in str(text)[:40].upper():
        return False
    try:
        if photo:
            import uuid
            b = uuid.uuid4().hex
            body = b''
            for k, v in {'chat_id': chat, 'caption': text[:1024]}.items():
                body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8')
            body += (f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="report.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n').encode() + open(photo, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
            req = urllib.request.Request(f'https://api.telegram.org/bot{tok}/sendPhoto', body,
                                         {'Content-Type': f'multipart/form-data; boundary={b}'})
            ok = json.load(urllib.request.urlopen(req, timeout=40)).get('ok', False)
        else:
            data = urllib.parse.urlencode(_bold({'chat_id': chat, 'text': text})).encode()
            ok = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage', data, timeout=20)).get('ok', False)
        print('basic_channel_sent:', ok)
        return ok
    except Exception as e:
        print('канал Базовый: не отправлено:', str(e).replace(tok, '***')[:120])
        return False


def _mirror_bg(text, photo_path=None, blocks=None, own=None):
    """16.12.2026: личная копия уходит в фоне и после группы, чтобы повторы не задерживали сообщение в группу."""
    import threading
    t = threading.Thread(target=_mirror, args=(text, photo_path, blocks, own), daemon=False)
    t.start()


def _bold(params, key='text'):
    """24.12.2026: пометка «Только Funded и личный депозит» жирным; остальные сообщения уходят как раньше, без разметки."""
    k = 'Только Funded и личный депозит'
    if k in str(params.get(key) or ''):
        import html
        params[key] = html.escape(params[key], quote=False).replace(k, f'<b>{k}</b>')
        params['parse_mode'] = 'HTML'
    return params


def send_groups_html(text: str) -> bool:
    """24.12.2026: сообщение с разметкой только в группу и канал «Сигналы», без личной копии (праздники: в личный бот их шлёт сайт)."""
    tok, chat, th = os.environ.get('TG_BOT_TOKEN', ''), os.environ.get('TG_CHAT_ID', ''), os.environ.get('TG_THREAD_ID') or None
    if not tok or not chat:
        return False
    basic = os.environ.get('TG_BASIC_CHAT_ID', '').strip() or BASIC_CHAT
    ok = False
    for i, (c, t) in enumerate([(chat, th), (basic, None)]):
        if not c or c == '0':
            continue
        p = {'chat_id': c, 'text': text, 'parse_mode': 'HTML', 'disable_web_page_preview': 'true'}
        if t:
            p['message_thread_id'] = t
        try:
            r = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage', urllib.parse.urlencode(p).encode(), timeout=20)).get('ok', False)
            print('праздники:', 'группа' if i == 0 else 'канал', r)
            ok = ok or r
        except Exception as e:
            print('праздники: не отправлено:', str(e).replace(tok, '***')[:120])
    return ok


def send_telegram(text: str, blocks=None, own=None) -> bool:
    """blocks / own: итог по типам счетов для участников / для владельца. В группу уходят челлендж и Funded, в личный бот только свои типы."""
    _mirror_bg(text, None, blocks, own)
    if blocks:
        # 30.12.2026 (решение владельца): личный депозит в группу и канал «Сигналы» пока не показываем, только в личном боте тем, у кого он есть
        text += BLOCKS_HEAD + '\n\n'.join(v for k, v in blocks.items() if k != 'personal')
    tok = os.environ.get('TG_BOT_TOKEN', '')
    chat = os.environ.get('TG_CHAT_ID', '')
    thread_id = os.environ.get('TG_THREAD_ID') or None
    if not tok or not chat:
        # запасной путь — локальный tg_config.json (не в GitHub Actions)
        if os.path.exists(CFG_PATH):
            cfg = json.load(open(CFG_PATH))
            tok, chat = cfg.get('bot_token', ''), str(cfg.get('chat_id', ''))
            thread_id = cfg.get('message_thread_id')
    if not tok or not chat:
        print('НЕТ TG_BOT_TOKEN/TG_CHAT_ID (ни в env, ни в tg_config.json) — телеграм не отправлен')
        return False
    params = {'chat_id': chat, 'text': text}
    if thread_id:
        params['message_thread_id'] = thread_id
    data = urllib.parse.urlencode(_bold(params)).encode()
    try:
        r = urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage', data, timeout=20)
        ok = json.load(r).get('ok', False)
        print('telegram_sent:', ok)
        _basic_copy(tok, text=text)
        return ok
    except Exception as e:
        print('ошибка telegram:', str(e).replace(tok, '***'))
        return False


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        print('notify.py OK, tg_config.json существует:', os.path.exists(CFG_PATH))
    else:
        print('Использование: from notify import send_telegram, fmt_line, build_window_open, '
              'build_window_closed, build_update, build_signal, build_tp_hit, build_daily_summary')


def send_telegram_photo(path: str, caption: str) -> bool:
    """Картинка + подпись одним сообщением (sendPhoto, подпись ≤ 1024). Те же TG_* настройки."""
    _mirror_bg(caption, path)
    import uuid
    tok = os.environ.get('TG_BOT_TOKEN', '')
    chat = os.environ.get('TG_CHAT_ID', '')
    thread_id = os.environ.get('TG_THREAD_ID') or None
    if not tok or not chat:
        if os.path.exists(CFG_PATH):
            cfg = json.load(open(CFG_PATH))
            tok, chat = cfg.get('bot_token', ''), str(cfg.get('chat_id', ''))
            thread_id = cfg.get('message_thread_id')
    if not tok or not chat:
        print('НЕТ TG_BOT_TOKEN/TG_CHAT_ID — фото не отправлено')
        return False
    fields = {'chat_id': chat, 'caption': caption[:1024]}
    if thread_id:
        fields['message_thread_id'] = str(thread_id)
    b = uuid.uuid4().hex
    body = b''
    for k, v in fields.items():
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8')
    body += (f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="report.png"\r\n'
             f'Content-Type: image/png\r\n\r\n').encode() + open(path, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{tok}/sendPhoto', body,
                                 {'Content-Type': f'multipart/form-data; boundary={b}'})
    try:
        ok = json.load(urllib.request.urlopen(req, timeout=40)).get('ok', False)
        print('telegram_photo_sent:', ok)
        _basic_copy(tok, text=caption, photo=path)
        return ok
    except Exception as e:
        print('ошибка telegram photo:', str(e).replace(tok, '***'))
        return False


_MONTHS_RU = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']


def build_monthly(year, month, items):
    """Итоги месяца (1-го числа за прошлый месяц). Формат — как недельный, плюс итоги по неделям."""
    import datetime as _dt
    p0 = f"{year:04d}-{month:02d}-"
    rows = {'A': [], 'R': [], 'G': [], 'F': [], 'O': []}  # 01.12.2026: Тип C убран из отчётов; 30.12.2026: GOLD5 и в тексте (на картинке уже был)
    for it in sorted(items, key=lambda x: (rep_date(x), x.get('symbol') or '')):
        d = rep_date(it)
        if not d.startswith(p0) or it.get('type') not in rows: continue
        import calendar as _cal
        if not _rg_closed_by(it, _cut_ts(_dt.date(year, month, _cal.monthrange(year, month)[1]), 23, 59)): continue
        p = _weekly_parse(it)
        if p: rows[it['type']].append((d, p[0], p[1]))
    out = [f"{E_CHART} Итоги месяца · {_MONTHS_RU[month - 1]} {year}", "(риск 1% на сделку)", ""]
    tot_n = tot_tp = tot_sl = tot_be = 0
    tot_r = 0.0
    for t in ('A', 'R', 'G', 'F', 'O'):
        r = rows[t]
        nm = _TYPE_NM[t]
        if not r:
            out += [f"{nm}: сделок не было", f"{E_TARGET} {nm}: 0.0R · 0.0% депозита", ""]
            continue
        n = len(r); tp = sum(1 for x in r if x[1] == 'TP'); sl = sum(1 for x in r if x[1] == 'SL'); be = n - tp - sl
        rr = sum(x[2] for x in r)
        out.append(f"{nm}: сделок {n} · {E_ENTRY} TP {tp} · {E_STOP} SL {sl}" + (f" · {E_BE} БУ {be}" if be else "") + f" · WR {round(tp / n * 100)}%")
        out += [f"{E_TARGET} {nm}: {(_fmt_r(rr) + '% депозита') if t in ('O', 'F') else (_fmt_r(rr) + 'R · ' + _fmt_r(rr) + '% депозита')}", ""]
        tot_n += n; tot_tp += tp; tot_sl += sl; tot_be += be; tot_r += rr
    wk = {}
    for t in rows:
        for d, o, x in rows[t]:
            dd = _dt.date.fromisoformat(d); mon = dd - _dt.timedelta(days=dd.weekday())
            wk[mon] = wk.get(mon, 0.0) + x
    if wk:
        out.append("По неделям:")
        for i, mon in enumerate(sorted(wk), 1):
            out.append(f"Нед {i} (с {max(mon, _dt.date(year, month, 1)).strftime('%d.%m')}): {_fmt_r(wk[mon])}%")
        out.append("")
    wr = round(tot_tp / tot_n * 100) if tot_n else 0
    out.append(f"{E_CHART} Итого за месяц: {tot_n} сделок · {E_ENTRY} TP {tot_tp} · {E_STOP} SL {tot_sl}" + (f" · {E_BE} БУ {tot_be}" if tot_be else "") + f" · WR {wr}%")
    out.append(f"{E_TARGET} Итог месяца: {_fmt_r(tot_r)}R · {_fmt_r(tot_r)}% депозита")
    return "\n".join(out)
