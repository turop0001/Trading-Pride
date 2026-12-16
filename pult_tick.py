#!/usr/bin/env python3
"""Единый «тик» Пульта. ПЕРЕНЕСЕНО НА GITHUB ACTIONS 29.09.2026 (не зависит от Claude/сессии/
аккаунта) — запускается по cron каждые 5 минут в торговые окна (см. .github/workflows/tick.yml).
  10:00 — отчёт открытия окна A (build_window_open), далее каждые 5 мин проверка по полным правилам
          (pult_rules.analyze) — «Обновление» в Telegram только при изменении статуса, сигнал ВХОД;
  13:00 — отчёт закрытия окна A; 16:30 — открытие окна C; 18:30 — закрытие C; 19:00 — итог дня.
  Каждый тик обновляет данные Пульта (файлы state/pult_docs/*.json — читает Vercel-дашборд,
  раньше шло в db claude.ai-артефакта, теперь дашборд независим от Claude):
  строка «проверено в HH:MM — без изменений / изменилось: …» и карточки инструментов.
Состояние (state/pult_state.json) коммитится обратно в репозиторий в конце workflow — так оно
переживает между запусками, хотя каждый запуск GitHub Actions стартует с чистого контейнера.
Печатает в конце: NEXT_MIN: <минут до следующего тика> и ARTIFACT_DOCS: <список файлов>.
"""
import re
import sys, os, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_check as lc
from notify import (send_telegram, fmt_line, build_window_open, build_window_closed,
                    build_update, build_signal, build_daily_summary, build_weekly, build_order, build_order_cancel, daily_title_models)

EVENTS = [(600, 'openA'), (780, 'closeA'), (990, 'openC'), (1110, 'closeC'), (1140, 'summary'), (1320, 'final')]
ALL_A = ['XAUUSD', 'EURUSD', 'GBPUSD', 'US500', 'NAS100', 'US30', 'GER40', 'AUDUSD', 'USDJPY', 'UK100', 'EURGBP']


def mins(t): return t.hour * 60 + t.minute


# 18.10.2026 (решение владельца): уведомления (Telegram, push) — только Тип C; Тип A считается и рисуется как раньше (карточки, state, аналитика), но не шлётся.
NOTIFY_WIN = ('A',)   # 01.12.2026: Тип C из Telegram и отчётов убран по просьбе пользователя (было ('A', 'C'))


def push(title, body, tag=None, sticky=False):
    """Push на телефон/компьютер (webpush_send.py); тихо ничего не делает, если ключа или подписок нет."""
    try:
        import webpush_send
        webpush_send.notify(title, body, tag, sticky)
    except Exception as e:
        print('push failed:', str(e)[:100])


def next_wake(riga, flags=None):
    m = mins(riga); wd = riga.weekday(); flags = flags or {}
    if wd < 5 and 600 <= m < 780:
        return max(1, 780 - m) if flags.get('allskipA') else 5
    k = lc.c_k(riga.date())
    if wd < 5 and 990 + k <= m < 1110 + k:
        return max(1, 1110 + k - m) if flags.get('allskipC') else 5
    if wd < 5:
        for em, nm in EVENTS:
            if nm in ('openC', 'closeC'): em += k
            if em > m: return max(1, em - m)
    # следующий будний день 10:00
    d = riga.date() + dt.timedelta(days=1)
    while d.weekday() >= 5: d += dt.timedelta(days=1)
    target = dt.datetime.combine(d, dt.time(10, 0))
    return max(1, int((target - riga.replace(second=0, microsecond=0)).total_seconds() // 60))


GER_PLACEHOLDER = {'sym': 'GER40', 'window': 'A', 'line_status': 'skip', 'direction': '—',
                   'note': 'Тип A по GER40 не торгуется (отключён с 06.11). GER40 торгуется Типом C в окне C (с 16:30 UTC+2) и по ORB: ордера выставляются после диапазона открытия, вход и итог приходят отдельными сообщениями', 'status_key': 'nodata',
                   'reasons': [], 'tg_note': 'СКИП'}


def syms_of(w):
    return syms(w)


def syms(w):
    return lc.WINDOW_SYMBOLS[w] + (['GER40'] if w == 'A' and 'GER40' not in lc.WINDOW_SYMBOLS[w] else [])


def ger40_result(state, today):
    """GER40 берётся из TradingView (ger40_tv.py пишет GER40_A_tv) — свежесть не старше 20 минут."""
    g = state.get('GER40_A_tv')
    if g and g.get('date') == today and dt.datetime.utcnow().timestamp() - g.get('fetched_utc', 0) <= 20 * 60:
        r = dict(g)
        g.pop('new_signal', None)   # сигнал отдаём один раз, повторные тики без нового фетча его не дублируют
        return r
    prev = state.get('GER40_A', {})
    if prev.get('date') == today and prev.get('source') == 'tv':
        return dict(prev)   # браузер временно недоступен — держим последний известный статус
    r = dict(GER_PLACEHOLDER); r['date'] = today
    return r


# ДОБАВЛЕНО 28.09.2026 (вечер): нарратив тренда H1(7д)/D1(14д) считается один раз в день на
# символ (не на каждый 5-минутный тик — незачем дёргать yfinance лишний раз) и кэшируется в
# state; используется в обоих окнах A/C для одного и того же символа.
def _trend_cached(state, sym, today):
    key = f'{sym}_trend'
    c = state.get(key, {})
    if c.get('date') == today and c.get('narr'):
        return c['narr']
    narr = lc.trend_narrative(lc.TICKERS.get(sym))
    state[key] = {'date': today, 'narr': narr}
    return narr


def analyze_window(state, window, today):
    res = {}
    for sym in lc.WINDOW_SYMBOLS[window]:
        key = f'{sym}_{window}'
        prev = state.get(key, {})
        if prev.get('date') != today: prev = {}
        try:
            r = lc.check_instrument(sym, lc.ticker_for(sym, window), window, prev)
        except Exception as e:
            r = {'sym': sym, 'error': str(e)}
        # временный сбой источника (stale) не считается изменением: держим последний настоящий статус
        if r.get('status_key') == 'stale' and prev and prev.get('status_key') != 'stale' and prev.get('line_status'):
            r = dict(prev)
        if r.get('error'):
            r = dict(prev) if prev else {'sym': sym, 'window': window, 'line_status': 'skip', 'direction': '—',
                                         'note': 'СКИП (нет данных у источника)', 'status_key': 'nodata'}
        r['date'] = today
        # 29.09.2026: скриншоты M5 и H1 в карточку — один раз, когда сделка закрылась (TP/SL)
        if prev.get('shots'):
            r['shots'] = prev['shots']
        elif r.get('signal') and any(x in (r.get('note') or '') for x in ('→ TP', '→ SL', '→ БУ')):
            try:   # 11.10.2026: запись для вкладки «Аналитика сделок» (последние 10 по A и C)
                import analytics_gen as _ag
                _ag.add_closed(sym, window, r, lc.riga_now()[1], today)
            except Exception as e:
                print('analytics failed:', sym, e)
            try:
                import shots as _sh
                sh = _sh.make_shots(sym, window, r, lc.riga_now()[1], today)
                if sh:
                    r['shots'] = sh
                    _hist_add(None, {'id': f"{today}_{sym}_{window}", 'date': today, 'symbol': sym, 'type': window,
                                     'result': r.get('note'), 'autopsy': r.get('autopsy'), 'sl_why': r.get('sl_why'), 'shots': sh})
            except Exception as e:
                print('shots failed:', sym, e)
        narr = _trend_cached(state, sym, today)
        if narr:
            r['trend_h1'] = narr.get('h1')
            r['trend_d1'] = narr.get('d1')
            # разбор стопа: добавляем «H1/D1 против входа», если тренд стал известен только сейчас
            try:
                if r.get('autopsy') and 'против входа' not in r['autopsy'] and r.get('signal'):
                    sd_ = 1 if r['signal'].get('side') == 'long' else -1
                    bad = [nm for k, nm in (('trend_h1', 'H1'), ('trend_d1', 'D1'))
                           if (sd_ == 1 and 'шорт' in str((r.get(k) or {}).get('tr', '')).lower())
                           or (sd_ == -1 and 'лонг' in str((r.get(k) or {}).get('tr', '')).lower())]
                    if bad:
                        r['autopsy'] += '; ' + ' и '.join(bad) + ' против входа'
                        _hist_add(None, {'id': f"{today}_{sym}_{window}", 'autopsy': r['autopsy']})
            except Exception as e:
                print('autopsy trend failed:', e)
        res[sym] = r
    # 29.09.2026: GER40 теперь считается по свечам MT5 (DE40 Tickmill); заглушка — только если их нет
    if window == 'A' and (res.get('GER40') or {}).get('status_key') in (None, 'nodata'):
        res['GER40'] = ger40_result(state, today)
    return res


# 28.09.2026 (по просьбе пользователя): в Telegram — только короткое слово статуса
# (tg_note), причины остаются в note/reasons только для карточек Пульта. closed=True
# (окно уже закрылось) сворачивает оставшиеся НАБЛЮДАЕМ/ВЫНОС без сделки в СКИП —
# "окно закрылось, входов не было = скип", как и попросил пользователь.
def _tg(r, closed=False):
    ls, note = r.get('line_status'), r.get('tg_note') or r.get('note', '')
    # 29.09.2026: в Telegram-группу подписчиков идут ТОЛЬКО статусы, без причин в скобках
    # (все причины видны в карточках Пульта). Смена одной лишь причины уведомления не даёт.
    note = re.sub(r'\s*\(.*\)\s*$', '', str(note or '')).strip()
    if closed and ls in ('watch', 'prep') and not r.get('signal'):
        return 'skip', 'СКИП'
    pd_ = r.get('pend') or {}
    if ls == 'prep' and pd_.get('entry') is not None and note.startswith('ВЫНОС'):
        # 30.10.2026: пока лимитка не сработала — в чате «выставить», а не «вход»
        note = f"ВЫНОС — выставляем {'BUY' if pd_.get('side') == 'long' else 'SELL'} STOP ордер {pd_['entry']}"
    sg = r.get('signal') or {}
    if sg.get('time'):
        if note.startswith('ЗАКРЫТА'):
            if r.get('exit_time') and not note.endswith('22:00'): note += f" в {r['exit_time']}"
        elif note == 'ВХОД':
            note += f" в {sg['time']}"
    return ls, note


def _hide_ger(window, s, ls):
    """03.12.2026: GER40 вне правил Типа A — строка «GER40 — СКИП» в Telegram не нужна (карточка на сайте остаётся)."""
    return window == 'A' and s == 'GER40' and ls == 'skip'


def lines_for(window, res, with_ger=True, closed=False):
    out = []
    for s in syms(window):
        r = res.get(s) or (GER_PLACEHOLDER if (s == 'GER40' and with_ger) else None)
        if r:
            ls, note = _tg(r, closed)
            if _hide_ger(window, s, ls): continue
            out.append(fmt_line(ls, s, r['direction'], note))
    return out


def result_of(res):
    n, pct = 0, 0.0
    for r in res.values():
        if r.get('signal'):
            n += 1
            rr = float((r.get('signal') or {}).get('rr') or 2)
            if (r.get('signal') or {}).get('trail') and r.get('exit_r') is not None and ('→ TP' in r.get('note', '') or '→ БУ' in r.get('note', '') or '→ SL' in r.get('note', '') or 'закрыта в 22:00' in r.get('note', '')): pct += float(r['exit_r'])
            elif 'TP' in r.get('note', ''): pct += rr
            elif 'SL' in r.get('note', ''): pct -= 1.0
            elif r.get('exit_r') is not None and 'закрыта в 22:00' in r.get('note', ''): pct += float(r['exit_r'])
    return n, pct


def _hist_add(state_dir_file, item):
    """ДОБАВЛЕНО 29.09.2026: архив карточек со статусом «Вход» для вкладки «История» (state/history.json)."""
    import json, os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state', 'history.json')
    try:
        items = json.load(open(path, encoding='utf-8'))
    except Exception:
        items = []
    i = next((k for k, x in enumerate(items) if x.get('id') == item['id']), None)
    if i is None: items.append(item)
    else: items[i] = {**items[i], **{k: v for k, v in item.items() if v is not None}}
    json.dump(items, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


EMO_TP, EMO_SL = '\U0001F7E2', '\U0001F534'


def trail_notify(r, s, win, tgf, pushf, prev=None):
    """23.10.2026: Тип C без TP — на каждом шаге стопа (БУ на +1R, +1R, +2R …) шлём в Telegram и push «переноси стоп на …».
    r['trail_sent'] — сколько шагов уже озвучено (чтобы не дублировать); работает только пока сделка В СДЕЛКЕ."""
    sg = r.get('signal') or {}
    if not sg.get('trail'): return 0
    sent = int(r.get('trail_sent') if r.get('trail_sent') is not None else ((prev or {}).get('trail_sent') or 0))
    mv = r.get('trail_moves') or []
    n = 0
    for i, m in enumerate(mv):
        if i < sent or m.get('mkt'): continue
        lv = int(round(float(m.get('lvl', 0)))); st = m.get('stop')
        rc = int(round(float(m.get('reach', lv + 1))))
        where = 'на вход (БУ)' if lv <= 0 else f'на +{lv}R'
        try:
            tgf(win, f"\u26A0\uFE0F {s} ({r.get('direction')}) — цена прошла +{rc}R. Переноси стоп {where}: {st}.")
            pushf(win, f"{s} · стоп {where}", f"Переноси стоп на {st}", tag=f'{s}_{win}_tr{lv}', sticky=True)
            n += 1
        except Exception as e:
            print('trail notify failed:', e)
    r['trail_sent'] = max(sent, len(mv))
    return n


def final_check(state, today, dstr, off, tg, did, final=True):
    """22:00 Рига: сделки, которые на момент закрытия окна/отчёта дня были «В СДЕЛКЕ», проверяем
    один раз до конца дня. Если TP/SL уже случился — обновляем карточку, историю, скриншоты и
    шлём одно короткое сообщение с итогом сделки и обновлённым итогом дня."""
    upd = []
    chg = []
    for w in ('A', 'C'):
        for s in syms_of(w):
            r = state.get(f'{s}_{w}', {})
            if r.get('date') != today or not r.get('signal') or not str(r.get('note', '')).startswith('В СДЕЛКЕ'):
                continue
            sig = r['signal']
            try:
                d = lc.fetch(lc.ticker_for(s, w), sig.get('src', 'Yahoo'))
            except Exception as e:
                print('final fetch failed:', s, e); continue
            if d is None: continue
            long_ = sig.get('side') == 'long' or sig['tp'] > sig['entry']
            import pult_rules as _pr
            import pandas as _pd
            sd_ = 1 if long_ else -1
            tr = _pr._track({}, _pr._completed(d, dt.datetime.utcnow(), 5), sig, sd_, r.get('direction', ''), str)
            nt = str(tr.get('note', ''))
            if sig.get('trail'):
                for k_ in ('stop_now', 'peak_r', 'trail_moves', 'be_armed'):
                    if tr.get(k_) is not None: r[k_] = tr[k_]
                if nt.startswith('В СДЕЛКЕ'):
                    try:
                        if w in NOTIFY_WIN and trail_notify(r, s, w, lambda w_, x: tg(x), lambda w_, *a_, **k_: push(*a_, **k_)): did.append('trail')
                    except Exception as e:
                        print('trail sweep failed:', e)
                    state[f'{s}_{w}'] = r
            if nt.startswith('В СДЕЛКЕ'): continue
            out = 'TP' if '→ TP' in nt else ('SL' if '→ SL' in nt else ('BE' if '→ БУ' in nt else 'T22'))
            if out == 'T22' and not final: continue
            r['note'] = nt
            r['tg_note'] = tr.get('tg_note') or ('ЗАКРЫТА - ' + out)
            if tr.get('exit_r') is not None: r['exit_r'] = tr['exit_r']
            if out == 'SL':
                r['autopsy'] = tr.get('autopsy') or _pr.autopsy(sig, sd_, d, r)
            for k_ in ('why', 'sl_why', 'prob'):
                if tr.get(k_) is not None: r[k_] = tr[k_]
            r['line_status'] = 'skip' if out == 'SL' else 'entry'
            r['status_key'] = r['note']
            try:   # 11.10.2026: финал дня — запись аналитики перезаписывается полным днём
                import analytics_gen as _ag
                _ag.add_closed(s, w, r, off, today, force=True)
            except Exception as e:
                print('final analytics failed:', s, e)
            try:
                import shots as _sh
                sh = _sh.make_shots(s, w, r, off, today)
                if sh: r['shots'] = sh
            except Exception as e:
                print('final shots failed:', s, e)
            try:
                _hist_add(None, {'id': f"{today}_{s}_{w}", 'result': r['note'], 'autopsy': r.get('autopsy'), 'sl_why': r.get('sl_why'), **({'shots': r['shots']} if r.get('shots') else {})})
            except Exception as e:
                print('final history failed:', e)
            state[f'{s}_{w}'] = r
            tm = tr.get('exit_time') or '22:00'
            r['exit_time'] = tm
            chg.append(1)
            if w not in NOTIFY_WIN: continue   # Тип A: карточки/state обновлены, уведомление не шлём
            rr_ = float(sig.get('rr') or 2)
            if out == 'T22':
                xr = float(r.get('exit_r') or 0)
                upd.append(f"\U0001F7E4 {s} ({r['direction']}) — закрыта в 22:00 "
                           f"({xr:+.1f}% депозита)")
            elif out == 'BE':
                upd.append(f"\U0001F7E4 {s} ({r['direction']}) — ЗАКРЫТА - БУ в {tm} (0% депозита)")
            else:
                if sig.get('trail') and r.get('exit_r') is not None: rr_ = float(r['exit_r'])
                upd.append(f"{EMO_TP if out == 'TP' else EMO_SL} {s} ({r['direction']}) — ЗАКРЫТА - {out} в {tm} "
                           f"({('+%.1f%%' % rr_) if out == 'TP' else '-1.0%'} депозита)")
    if upd:
        total = 0.0
        for w in NOTIFY_WIN:
            res = {s: state.get(f'{s}_{w}', {}) for s in syms_of(w) if state.get(f'{s}_{w}', {}).get('date') == today}
            total += result_of(res)[1]
        sign = '+' if total > 0 else ('-' if total < 0 else '')
        head = ("\U0001F4CA Итог сделок после отчёта дня · " + dstr + " (22:00 UTC+3)") if final else \
               ("\U0001F514 Обновление по сделкам · " + dstr + " (UTC+3)")
        for u_ in upd: push('Сделка закрыта', u_[:140])
        tg(head + "\n\n" + "\n".join(upd)
           + (f"\n\n\U0001F3AF Итог дня: {sign}{abs(total):.1f}% депозита" if round(total, 1) != 0 else "\n\n\U0001F3AF Итог дня: безубыток (0,0% депозита)"))
        ds = state.get('_daily_summary') or {}
        ds['total_pct'] = total; state['_daily_summary'] = ds
        did.append('final')
    return bool(upd) or bool(chg)


def _fix_uk100_20261021(state):
    """21.10.2026 (разовая правка, идемпотентная): UK100 Тип A за 21.10 ошибочно вошёл по неполным свечам (вынос 5.07 ATR),
    по свечам MT5 — СКИП (1.76 ATR < 1.93). Работающий цикл держит старое состояние в памяти и затирал исправление в ветке state,
    поэтому правим локальные файлы цикла: карточка, история, аналитика, скрины. Безопасно: любая ошибка игнорируется."""
    try:
        root = os.path.dirname(os.path.abspath(__file__)); sd = os.path.join(root, 'state')
        u = state.get('UK100_A') or {}
        if u.get('date') == '2026-10-21' and (u.get('signal') or {}).get('time') == '11:05':
            state['UK100_A'] = json.load(open(os.path.join(sd, '_fix_UK100_A_skip.json'), encoding='utf-8'))
        hp = os.path.join(sd, 'history.json')
        if os.path.exists(hp):
            h = json.load(open(hp, encoding='utf-8'))
            h2 = [x for x in h if x.get('id') != '2026-10-21_UK100_A']
            if len(h2) != len(h): json.dump(h2, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        ap = os.path.join(sd, 'analytics.json')
        if os.path.exists(ap):
            raw = open(ap, encoding='utf-8').read(); a = json.loads(raw)
            if any(r.get('id') == 'A_UK100_2026-10-21' for r in a.get('A', [])):
                g = json.load(open(os.path.join(sd, '_fix_A_GBPUSD_0908.json'), encoding='utf-8'))
                lst = [r for r in a['A'] if r.get('id') != 'A_UK100_2026-10-21']
                if not any(r.get('id') == g['id'] for r in lst): lst = [g] + lst
                a['A'] = lst[-10:]
                open(ap, 'w', encoding='utf-8').write(json.dumps(a, ensure_ascii=False, separators=(',', ':')) if '\n' not in raw.strip() else json.dumps(a, ensure_ascii=False, indent=1))
        for fn in ('2026-10-21_UK100_A_m5.png', '2026-10-21_UK100_A_h1.png'):
            p = os.path.join(sd, 'shots', fn)
            if os.path.exists(p): os.remove(p)
    except Exception as e:
        print('fix_uk100 failed:', e)


def _fix_c_20261021(state):
    """21.10.2026 (разовая правка, идемпотентная): EURUSD C (16:50) и UK100 C (17:00) задним числом превратились из СКИП (правило №8, встречный
    H1 FVG внутри цели 1:3) во ВХОД, когда цена дошла до цели и прошила FVG (инверсия/прошивка считалась по всей истории, а не до момента
    сигнала). Теперь _counter_fvg учитывает прошивку только до сигнала; здесь возвращаем карточки в СКИП, убираем сделки из истории и
    аналитики (+3R ×2 были ложными), удаляем скрины. Любая ошибка игнорируется."""
    try:
        root = os.path.dirname(os.path.abspath(__file__)); sd = os.path.join(root, 'state')
        bad = {'EURUSD_C': '16:50', 'UK100_C': '17:00'}
        sk = None
        for k, tm in bad.items():
            u = state.get(k) or {}
            if u.get('date') == '2026-10-21' and (u.get('signal') or {}).get('time') == tm:
                if sk is None: sk = json.load(open(os.path.join(sd, '_fix_C_skip.json'), encoding='utf-8'))
                state[k] = sk[k]
                try:
                    pdp = os.path.join(sd, 'pult_docs', f'pult__{k}.json')
                    if os.path.isdir(os.path.dirname(pdp)): json.dump(sk[k], open(pdp, 'w', encoding='utf-8'), ensure_ascii=False)
                except Exception as e:
                    print('fix_c doc failed:', e)
        ids = ('2026-10-21_EURUSD_C', '2026-10-21_UK100_C')
        hp = os.path.join(sd, 'history.json')
        if os.path.exists(hp):
            h = json.load(open(hp, encoding='utf-8'))
            h2 = [x for x in h if x.get('id') not in ids]
            if len(h2) != len(h): json.dump(h2, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        ap = os.path.join(sd, 'analytics.json')
        if os.path.exists(ap):
            raw = open(ap, encoding='utf-8').read(); a = json.loads(raw)
            aids = ('C_EURUSD_2026-10-21', 'C_UK100_2026-10-21')
            if any(r.get('id') in aids for r in a.get('C', [])):
                fill = json.load(open(os.path.join(sd, '_fix_C_fill.json'), encoding='utf-8'))
                lst = [r for r in a['C'] if r.get('id') not in aids]
                for g in reversed(fill):
                    if not any(r.get('id') == g['id'] for r in lst): lst = [g] + lst
                a['C'] = lst[-10:]
                open(ap, 'w', encoding='utf-8').write(json.dumps(a, ensure_ascii=False, separators=(',', ':')) if '\n' not in raw.strip() else json.dumps(a, ensure_ascii=False, indent=1))
        for sym in ('EURUSD', 'UK100'):
            for suf in ('m5', 'h1'):
                p = os.path.join(sd, 'shots', f'2026-10-21_{sym}_C_{suf}.png')
                if os.path.exists(p): os.remove(p)
    except Exception as e:
        print('fix_c failed:', e)


def _fix_gbpusd_c_20261023(state):
    """23.10.2026 (разовая правка, идемпотентная): GBPUSD C (вход 16:50 по 1.33692) был ложным — из фида MT5 выпали свечи 14:25-15:50
    (потеря связи), в боксе Лондона не оказалось свечи 15:00 с лоем 1.3365, и Пульт увидел вынос бокса 1.33717, которого не было.
    Сбрасываем карточку (следующий тик пересчитает её по полным данным), убираем сделку из истории, аналитики и скрины."""
    try:
        u = state.get('GBPUSD_C') or {}
        sg = u.get('signal') or {}
        if u.get('date') != '2026-10-23' or sg.get('entry') != 1.33692: return
        root = os.path.dirname(os.path.abspath(__file__)); sd = os.path.join(root, 'state')
        state['GBPUSD_C'] = {}
        pdp = os.path.join(sd, 'pult_docs', 'pult__GBPUSD_C.json')
        try:
            if os.path.exists(pdp): os.remove(pdp)
        except Exception as e:
            print('fix_gbp doc failed:', e)
        hp = os.path.join(sd, 'history.json')
        if os.path.exists(hp):
            h = json.load(open(hp, encoding='utf-8'))
            h2 = [x for x in h if x.get('id') != '2026-10-23_GBPUSD_C']
            if len(h2) != len(h): json.dump(h2, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        ap = os.path.join(sd, 'analytics.json')
        if os.path.exists(ap):
            raw = open(ap, encoding='utf-8').read(); a = json.loads(raw)
            lst = [r for r in a.get('C', []) if r.get('id') != 'C_GBPUSD_2026-10-23']
            if len(lst) != len(a.get('C', [])):
                a['C'] = lst
                open(ap, 'w', encoding='utf-8').write(json.dumps(a, ensure_ascii=False, separators=(',', ':')) if '\n' not in raw.strip() else json.dumps(a, ensure_ascii=False, indent=1))
        for suf in ('m5', 'h1'):
            pp = os.path.join(sd, 'shots', f'2026-10-23_GBPUSD_C_{suf}.png')
            if os.path.exists(pp): os.remove(pp)
    except Exception as e:
        print('fix_gbp failed:', e)


def _fix_c_gap_20261023(state):
    """23.10.2026 (разовая, идемпотентная): US500 и GER40 C — ложные входы из-за дыры в данных (стоп по полным данным < 0.25 ATR -> СКИП).
    Сбрасываем карточки (пересчёт по полным данным), убираем из истории/аналитики/скринов. EURGBP C — по факту БУ 0R (карточка и MT5 верны),
    а в истории/аналитике стояло TP +3R — исправляем на БУ 0R."""
    try:
        root = os.path.dirname(os.path.abspath(__file__)); sd = os.path.join(root, 'state')
        D = '2026-10-23'
        drop = []
        for sym, ent in (('US500', 7614.0), ('GER40', 25070.4)):
            u = state.get(sym + '_C') or {}
            if u.get('date') == D and (u.get('signal') or {}).get('entry') == ent and 'TP' in str(u.get('note') or ''):
                state[sym + '_C'] = {}
                drop.append(sym)
                try:
                    pdp = os.path.join(sd, 'pult_docs', f'pult__{sym}_C.json')
                    if os.path.exists(pdp): os.remove(pdp)
                except Exception as e:
                    print('fix_gap doc failed:', e)
                for suf in ('m5', 'h1'):
                    pp = os.path.join(sd, 'shots', f'{D}_{sym}_C_{suf}.png')
                    if os.path.exists(pp): os.remove(pp)
        hp = os.path.join(sd, 'history.json')
        if os.path.exists(hp):
            h = json.load(open(hp, encoding='utf-8')); ch = False; out = []
            for x in h:
                if x.get('id') in [f'{D}_{s}_C' for s in ('US500', 'GER40')] and drop:
                    ch = True; continue
                if x.get('id') == f'{D}_EURGBP_C' and 'TP' in str(x.get('result') or ''):
                    x['result'] = 'ВХОД → БУ 0R (стоп в безубытке после 50% пути)'; ch = True
                out.append(x)
            if ch: json.dump(out, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        ap = os.path.join(sd, 'analytics.json')
        if os.path.exists(ap):
            raw = open(ap, encoding='utf-8').read(); a = json.loads(raw); ch = False; lst = []
            for r in a.get('C', []):
                if r.get('id') in [f'C_{s}_{D}' for s in ('US500', 'GER40')] and drop:
                    ch = True; continue
                if r.get('id') == f'C_EURGBP_{D}' and r.get('res') == 'TP':
                    r['res'] = 'BE'; r['R'] = 0.0; r['xt'] = '16:45'; ch = True
                lst.append(r)
            if ch:
                a['C'] = lst
                open(ap, 'w', encoding='utf-8').write(json.dumps(a, ensure_ascii=False, separators=(',', ':')) if '\n' not in raw.strip() else json.dumps(a, ensure_ascii=False, indent=1))
    except Exception as e:
        print('fix_c_gap failed:', e)


def _migrate_v115():
    """03.11.2026 (разовая, идемпотентная): история сделок и аналитика сентября–октября — по отчёту советника v1_15 (MT5).
    Прежние записи сохранены в state/history_prezhnie_pravila.json и state/analytics_prezhnie_pravila.json (пометка «прежние правила»).
    Работающий цикл держит свои копии файлов, поэтому подмена идёт здесь, на его стороне. Записи после 31.10.2026 не трогаем."""
    try:
        sd = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state')
        hp, ap = os.path.join(sd, 'history.json'), os.path.join(sd, 'analytics.json')
        hn, an = os.path.join(sd, '_hist_v115.json'), os.path.join(sd, '_an_v115.json')
        if os.path.exists(hp) and os.path.exists(hn):
            h = json.load(open(hp, encoding='utf-8'))
            if any(x.get('date', '') <= '2026-10-31' and x.get('src') != 'EA v1_15' for x in h):
                base = [x for x in json.load(open(hn, encoding='utf-8')) if x.get('date', '') <= '2026-10-31']
                tail = [x for x in h if x.get('date', '') > '2026-10-31']
                json.dump(base + tail, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        if os.path.exists(ap) and os.path.exists(an):
            a = json.load(open(ap, encoding='utf-8'))
            if a.get('rules') != 'v1_15b':
                n = json.load(open(an, encoding='utf-8'))
                late = {k: [r for r in (a.get(k) or []) if str(r.get('day', '')) > '2026-10-31'] for k in ('A', 'C')}
                for k in ('A', 'C'): n[k] = (n.get(k) or []) + late[k]
                json.dump(n, open(ap, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    except Exception as e:
        print('migrate v1_15 failed:', e)


def _fix_xau_20261027(state):
    """27.10.2026 (разовая правка, идемпотентная): мост MT5 был offline 11:14–13:11, вход A по золоту (LONG 3994.910, SL 3987.943,
    11:15 по Риге) не попал в Пульт, карточка стала СКИП. Вход добавлен вручную по индикатору, закрыт по TP +2R (4008.844).
    Telegram/push не шлём. Любая ошибка игнорируется."""
    try:
        if lc.riga_now()[0].strftime('%Y-%m-%d') != '2026-10-27': return
        a = state.get('XAUUSD_A')
        if not a or a.get('line_status') == 'entry': return
        e, s_ = 3994.910, 3987.943; tp = round(e + 2 * (e - s_), 3); N = 'ВХОД → TP 🎯 +2R'
        sig = {'date': '2026-10-27', 'window': 'A', 'time': '11:15', 'entry': e, 'stop': s_, 'tp': tp, 'side': 'long', 'rr': 2, 'src': 'ручн.'}
        a.update(signal=sig, line_status='entry', note=N, status_key=N, tg_note='ЗАКРЫТА - TP', reasons=[], ckf=[])
        a.setdefault('why', []).append('Вход добавлен вручную по индикатору (мост MT5 был offline 11:14–13:11); закрыта по TP +2R.')
        sd = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state')
        pdp = os.path.join(sd, 'pult_docs', 'pult__XAUUSD_A.json')
        if os.path.exists(pdp):
            d = json.load(open(pdp, encoding='utf-8')); d.update(status='entry', note=N, signal=sig, reasons=[])
            json.dump(d, open(pdp, 'w', encoding='utf-8'), ensure_ascii=False)
        _hist_add(None, {'id': '2026-10-27_XAUUSD_A', 'date': '2026-10-27', 'symbol': 'XAUUSD', 'type': 'A', 'side': 'long',
                         'entry': e, 'stop': s_, 'target': tp, 'result': N})
    except Exception as e:
        print('fix_xau failed:', e)


def _fix_a_20261022(state):
    """22.10.2026 (разовая правка, идемпотентная): компьютер был выключен до 13:26 по Риге — MT5 офлайн, окно A (10:00–13:00) не считалось,
    карточек за 22.10 не было. По полным свечам брокера (ExportM5_range, сервер = Рига) окно A пересчитано движком Пульта:
    US30 — вход LONG 11:30 по 52524, SL в 11:55 (−1R), остальные 10 инструментов — СКИП. Здесь заливаем карточки, историю и аналитику.
    Telegram/push не шлём. Любая ошибка игнорируется."""
    try:
        root = os.path.dirname(os.path.abspath(__file__)); sd = os.path.join(root, 'state')
        fp = os.path.join(sd, '_fix_A_0922.json')
        if not os.path.exists(fp): return
        if lc.riga_now()[0].strftime('%Y-%m-%d') != '2026-10-22': return
        if (state.get('US30_A') or {}).get('date') == '2026-10-22': return
        fill = json.load(open(fp, encoding='utf-8'))
        for s_, r_ in fill.items():
            state[f'{s_}_A'] = r_
            try:
                pdp = os.path.join(sd, 'pult_docs', f'pult__{s_}_A.json')
                if os.path.isdir(os.path.dirname(pdp)):
                    json.dump({'date': '2026-10-22', 'sym': s_, 'window': 'A', 'status': r_.get('line_status'), 'direction': r_.get('direction'),
                               'note': r_.get('note'), 'reasons': r_.get('reasons', []), 'price': r_.get('price'), 'boxH': r_.get('boxH'),
                               'boxL': r_.get('boxL'), 'prevH': r_.get('prevH'), 'prevL': r_.get('prevL'), 'signal': r_.get('signal'),
                               'trendH1': r_.get('trend_h1'), 'trendD1': r_.get('trend_d1'), 'checked': '13:00'},
                              open(pdp, 'w', encoding='utf-8'), ensure_ascii=False)
            except Exception as e:
                print('fix_a doc failed:', e)
        u = fill.get('US30') or {}; sg = u.get('signal') or {}
        if sg:
            _hist_add(None, {'id': '2026-10-22_US30_A', 'date': '2026-10-22', 'symbol': 'US30', 'type': 'A', 'side': sg.get('side'),
                             'entry': sg.get('entry'), 'stop': sg.get('stop'), 'target': sg.get('tp'), 'result': u.get('note'), 'autopsy': u.get('autopsy')})
            try:
                import analytics_gen as _ag
                for rec in json.load(open(os.path.join(sd, '_fix_A_an.json'), encoding='utf-8')):
                    if not _ag.has('A', 'US30', '2026-10-22'): _ag.upsert(rec)
            except Exception as e:
                print('fix_a analytics failed:', e)
    except Exception as e:
        print('fix_a failed:', e)


def _fix_us500_be_20261022(state, tg):
    """22.10.2026 (разовая правка, идемпотентная): US500 Тип C — по факту на счёте БУ 0R (порог БУ пройден и цена вернулась на вход внутри
    входной свечи 16:35, закрыта в 16:39:50), а карточка/история/аналитика записали TP +3R. Исправляем историю, аналитику, карточку и шлём
    одно сообщение-исправление в Telegram. Условие: запись истории всё ещё «TP». Любая ошибка игнорируется."""
    try:
        root = os.path.dirname(os.path.abspath(__file__)); hp = os.path.join(root, 'state', 'history.json')
        items = json.load(open(hp, encoding='utf-8'))
        it = next((x for x in items if x.get('id') == '2026-10-22_US500_C'), None)
        if not it or 'TP' not in str(it.get('result', '')): return
        _hist_add(None, {'id': '2026-10-22_US500_C', 'result': 'ВХОД → БУ 0R (стоп в безубытке после 50% пути)',
                         'autopsy': 'порог БУ пройден внутри входной свечи (16:36), цена вернулась на вход и закрыла сделку в 16:39 по БУ; после этого цена дошла до цели'})
        try:
            import analytics_gen as _ag
            j = _ag.load(_ag.PATH)
            rec = next((x for x in j['C'] if x['id'] == 'C_US500_2026-10-22'), None)
            if rec:
                rec = dict(rec); rec.update(res='BE', R=0.0, xt='16:39'); _ag.upsert(rec)
        except Exception as e:
            print('fix_us500 analytics failed:', e)
        r = state.get('US500_C') or {}
        if (r.get('signal') or {}).get('date') == '2026-10-22':
            r['note'] = 'ВХОД → БУ 0R (стоп в безубытке после 50% пути)'; r['status_key'] = r['note']; r['tg_note'] = 'ЗАКРЫТА - БУ'; r['exit_time'] = '16:39'
            state['US500_C'] = r
        try:
            pdp = os.path.join(root, 'state', 'pult_docs', 'pult__US500_C.json')
            if os.path.exists(pdp):
                dj = json.load(open(pdp, encoding='utf-8'))
                if dj.get('date') == '2026-10-22':
                    dj['note'] = 'ВХОД → БУ 0R (стоп в безубытке после 50% пути)'; json.dump(dj, open(pdp, 'w', encoding='utf-8'), ensure_ascii=False)
        except Exception as e:
            print('fix_us500 doc failed:', e)
        try:
            tg("\u270F\uFE0F Исправление за 22.10: US500 (\U0001F53B SHORT, тип C) закрыта по БУ 0R в 16:39, а не TP — порог БУ был пройден внутри свечи входа, "
               "цена вернулась на вход, и стоп сработал на счёте. Итог окна C за 22.10: 0 TP, 5 SL, 1 БУ, −5R.")
        except Exception as e:
            print('fix_us500 tg failed:', e)
    except Exception as e:
        print('fix_us500 failed:', e)


def _risk_pct_for(win, sym=None):
    """07.11.2026: профиль риска по итогам MT5-тестов. ЧЕЛЛЕНДЖ (советник v1_21, по умолчанию): A 2% (USDJPY ×1,5), C 1%.
    ФАНДЕД (советник v1_19f, переменная окружения PULT_RISK_PROFILE=funded): A 1,5% (USDJPY ×1,5), C 0,7%.
    После 3 SL подряд по общей серии A+C (БУ серию не меняет, плюс сбрасывает) — ×0,5 до первой сделки в плюс. Серия — из state/history.json."""
    if os.environ.get('PULT_RISK_PROFILE', 'challenge').lower() == 'funded':
        base = 1.5 if win == 'A' else 0.7
    else:
        base = 2.0 if win == 'A' else 1.0
    if win == 'A' and sym == 'USDJPY': base *= 1.5
    try:
        hp = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state', 'history.json')
        h = sorted(json.load(open(hp, encoding='utf-8')), key=lambda x: x.get('date', ''))
        st = 0
        for x in h:
            r = x.get('result') or ''
            if 'ВХОД →' not in r: continue
            if 'SL' in r: st += 1
            elif 'TP' in r: st = 0
        return round(base * (0.5 if st >= 3 else 1.0), 3)
    except Exception:
        return base



_REAL_EA = {}
def _real_orb(ystr, sym):
    """15.12.2026: реальный результат ORB в R по сделке советника (feed/cabinet_ea.json), а не расчёт Пульта по свечам: Пульт и советник закрывают
    сессию по разной цене. R = направление * (закрытие - вход) / |вход - стоп|. None — реальной сделки нет (останется расчёт Пульта)."""
    import json, os, urllib.request, datetime as _d, zoneinfo
    canon = {'US100': 'NAS100', 'NAS100': 'NAS100', 'USTEC': 'NAS100', 'DAX40': 'GER40', 'GER40': 'GER40'}
    try:
        if 'd' not in _REAL_EA:
            h = {'Accept': 'application/vnd.github.raw', 'User-Agent': 'pult'}
            tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
            if tok: h['Authorization'] = f'Bearer {tok}'
            _REAL_EA['d'] = json.load(urllib.request.urlopen(urllib.request.Request(lc.FEED_URL.format('cabinet_ea'), headers=h), timeout=20))
        tz = zoneinfo.ZoneInfo('Europe/Riga')
        by = (_REAL_EA['d'] or {}).get('byLogin') or {}
        for login in ('540345427', '27024234', '540359043', '27029563'):   # сначала основной счёт челленджа
            for t in (by.get(login) or {}).get('trades') or []:
                if not (t.get('magic') == 26120501 or str(t.get('comment', '')).upper().startswith('ORB')): continue
                if canon.get(str(t.get('sym', '')).upper()) != canon.get(str(sym).upper()): continue
                if _d.datetime.fromtimestamp(int(t['tc']), tz).strftime('%Y-%m-%d') != ystr: continue
                risk = abs(float(t['open']) - float(t['sl']))
                if risk <= 0: continue
                sg = 1 if t['side'] == 'buy' else -1
                return round(sg * (float(t['close']) - float(t['open'])) / risk, 2)
    except Exception as e:
        print('real orb failed:', e)
    return None

def _day_report(state, yday, tg, did):
    """11.12.2026: единый отчёт дня за прошедший день (шлётся в 00:00 UTC+2/UTC+3, когда закрыты все системы, включая ORB NAS100 в 23:00).
    Тип A, Тип C, RNG, GOLD, ORB — всегда; GOLD5 — только если были сделки (модель M1–M5 в скобках)."""
    ystr = yday.strftime('%Y-%m-%d'); ydstr = yday.strftime('%d.%m.%Y')
    sections, total = [], 0.0
    had = False
    for w in ('A',):   # 15.12.2026: Тип C убран из отчётов
        res = {s: state.get(f'{s}_{w}', {}) for s in syms_of(w) if state.get(f'{s}_{w}', {}).get('date') == ystr}
        if not res:
            sections.append((w, [], [])); continue
        had = True
        n, pct = result_of(res); total += pct
        main_l = lines_for(w, res, closed=True)
        for s_, r_ in res.items():
            if r_.get('signal'):
                _n, _p = result_of({s_: r_})
                _tag = ' \u00b7 ' + ('+' if _p > 0 else ('\u2212' if _p < 0 else '')) + format(abs(_p), '.1f') + 'R' if (_p != 0 or '\u0411\u0423' in str(r_.get('note', ''))) else ''
                main_l = [(l + _tag) if (f' {s_} (' in l and '\u0421\u041a\u0418\u041f' not in l.upper()) else l for l in main_l]
        sections.append((w, main_l, []))
    _rg_sum = 0.0; _ext = {}
    try:
        import pult_rg_tick as _rgt
        _rg = _rgt.pull() or {}
        _sd = lambda x: '\u043b\u043e\u043d\u0433' if x.get('side') in ('long', 'buy') else '\u0448\u043e\u0440\u0442'
        _em = lambda r, eps: '\U0001F7E2' if r > eps else ('\U0001F534' if r < -eps else '\U0001F7E4')
        _sg = lambda r: '+' if r > 0 else ('\u2212' if r < 0 else '')
        for _typ, _nm in (('R', 'RNG'), ('G', 'GOLD'), ('F', 'GOLD5'), ('O', 'ORB')):
            _ls = []; _sub = 0.0; _k = 0
            for _x in _rg.get('hist') or []:
                if _x.get('type') == _typ and _x.get('date_exit') == ystr:
                    _r = float(_x.get('r') or 0)
                    if _typ == 'O':
                        _rr_ = _real_orb(ystr, _x.get('symbol'))
                        if _rr_ is not None: _r = _rr_
                    _k += 1; _sub += _r; had = True
                    _res = str(_x.get('res') or '')
                    if _typ == 'F':
                        _res = {'TP': '\u0442\u0435\u0439\u043a', 'SL': '\u0441\u0442\u043e\u043f', 'BE': '\u0431\u0435\u0437\u0443\u0431\u044b\u0442\u043e\u043a', 'TIME': '\u0437\u0430\u043a\u0440\u044b\u0442\u0438\u0435 22:55'}.get(_res, _res)
                        _who = f"{_x.get('symbol')} \u00b7 {_sd(_x)} \u00b7 {_x.get('model')}"
                    else:
                        _who = f"{_x.get('symbol')} \u00b7 {_sd(_x)}"
                    _tail = f" (+{abs(_r) * 0.2:.2f}% \u0434\u0435\u043f\u043e\u0437\u0438\u0442\u0430)".replace('+', _sg(_r) or '') if _typ == 'O' else ''
                    _res = '\u0437\u0430\u043a\u0440\u044b\u0442\u043e \u0432 \u043a\u043e\u043d\u0446\u0435 \u0441\u0435\u0441\u0441\u0438\u0438' if (_typ == 'O' and _res == '\u0421\u0435\u0441\u0441\u0438\u044f') else _res
                    _ls.append(f"{_em(_r, 0.05)} {_who} \u00b7 {_res} \u00b7 {_sg(_r)}{abs(_r):.2f}R" if _typ in ('O', 'F') else f"{_em(_r, 0.05)} {_who} \u00b7 {_res} \u00b7 {_sg(_r)}{abs(_r):.1f}R")
                    if _typ in ('O', 'F'): _ext[_nm] = _ext.get(_nm, 0.0) + _r
            if _typ in ('R', 'G'):
                _rg_sum += _sub
            if _typ == 'G':
                _p = (_rg.get('gold') or {}).get('pos')
                if _p: _ls.append('\U0001F7E1 XAUUSD \u00b7 \u0432 \u0441\u0434\u0435\u043b\u043a\u0435')
            elif _typ == 'R':
                for _sy, _rr in (_rg.get('rng') or {}).items():
                    if (_rr or {}).get('pos'): _ls.append(f'\U0001F7E1 {_sy} \u2014 \u0432 \u0441\u0434\u0435\u043b\u043a\u0435')
            if _typ == 'F' and not _ls:
                continue          # GOLD5 \u2014 \u0442\u043e\u043b\u044c\u043a\u043e \u0435\u0441\u043b\u0438 \u0431\u044b\u043b\u0438 \u0441\u0434\u0435\u043b\u043a\u0438
            sections.append((_nm, _ls, []))
    except Exception as e:
        print('rg summary failed:', e)
    total += _rg_sum
    if not had:
        return
    _xt = []
    _sgn = lambda v: '+' if v > 0 else ('\u2212' if v < 0 else '')
    if 'ORB' in _ext: _xt.append("ORB: " + _sgn(_ext['ORB']) + format(abs(_ext['ORB']), '.2f') + "R (" + _sgn(_ext['ORB']) + format(abs(_ext['ORB']) * 0.2, '.2f') + "% \u0434\u0435\u043f\u043e\u0437\u0438\u0442\u0430)")
    if 'GOLD5' in _ext: _xt.append("GOLD5: " + _sgn(_ext['GOLD5']) + format(abs(_ext['GOLD5']), '.1f') + "R")
    tg(build_daily_summary(ydstr, sections, total, _xt))
    did.append('summary')
    try:
        for w in ('A', 'C'):
            for s_ in syms_of(w):
                c = state.get(f'{s_}_{w}', {})
                if c.get('date') == ystr and c.get('signal'):
                    _hist_add(None, {'id': f"{ystr}_{s_}_{w}", 'result': c.get('note'), 'autopsy': c.get('autopsy')})
    except Exception as e:
        print('history result failed:', e)
    state['_daily_summary'] = {'date': ydstr, 'sections': [[w, l, wl] for w, l, wl in sections], 'total_pct': total}


def main(send=True):
    riga, off = lc.riga_now()
    today = riga.strftime('%Y-%m-%d'); dstr = riga.strftime('%d.%m.%Y'); t = riga.strftime('%H:%M')
    m = mins(riga); wd = riga.weekday()
    state = lc.load_state()
    _fix_uk100_20261021(state)
    _fix_c_20261021(state)
    _fix_a_20261022(state)
    _fix_xau_20261027(state)
    _migrate_v115()
    _fix_gbpusd_c_20261023(state)
    _fix_c_gap_20261023(state)
    flags = state.get('_flags', {})
    if flags.get('date') != today: flags = {'date': today}
    tg = (lambda x: send_telegram(x)) if send else (lambda x: print('[no-send]'))
    tgw = lambda w_, x: tg(x) if w_ in NOTIFY_WIN else print('[Тип', w_, 'без уведомления]')
    _fix_us500_be_20261022(state, tg)
    pushw = lambda w_, *a_, **k_: push(*a_, **k_) if w_ in NOTIFY_WIN else None
    window = lc.window_now(riga) if wd < 5 else None
    did = []

    # 20.10.2026 (решение владельца): MT5 выключен (нет свежих свечей советника) -> никаких сигналов, карточек и сообщений
    # в Telegram/push до его включения; окно открывается отчётом, когда свечи появятся. Yahoo как запасной путь отключён (live_check.MT5_ONLY).
    if wd < 5 and 600 <= m < 1320 and lc.MT5_ONLY:
        import time as _tm
        st_ = state.get('_mt5') or {}
        if not lc.mt5_online():
            _ts = lc.mt5_feed_ts()
            _hm = lambda e: (dt.datetime.utcfromtimestamp(e) + dt.timedelta(hours=off)).strftime('%H:%M')
            if st_.get('online') is False and st_.get('date') == today:
                nm = dict(st_); nm['checked'] = t
            else:   # начало простоя: отсчёт от последней отправки советника, а не от момента обнаружения
                since_ts = _ts or _tm.time()
                nm = {'online': False, 'since': _hm(since_ts), 'since_ts': since_ts, 'date': today, 'checked': t,
                      'gaps': [g for g in (st_.get('gaps') or []) if g.get('date') == today]}
            # пуш: при начале простоя и не чаще раза в 30 минут (в Telegram — не шлём, решение владельца)
            if _tm.time() - (st_.get('push_at') or 0) >= 1800 or st_.get('online') is not False:
                push('MT5 не отвечает', f"с {nm['since']} — анализ приостановлен, карточки не обновляются", tag='mt5_status')
                nm['push_at'] = _tm.time()
            else:
                nm['push_at'] = st_.get('push_at')
            if st_.get('online') is not False or st_.get('date') != today:
                _lg = state.get('_log', [])
                _lg.append({'date': today, 'time': t, 'window': window or '—', 'text': f"MT5 не отвечает с {nm['since']} — анализ приостановлен", 'lines': []})
                state['_log'] = _lg[-60:]
            state['_mt5'] = nm
            lc.save_state(state)
            print('MT5 OFFLINE - ждём включения советника, сигналов нет'); print('NEXT_MIN: 1')
            return
        if st_.get('online') is False and st_.get('since_ts'):
            # MT5 вернулся: фиксируем простой, пересчитываем карточки по истории MT5 БЕЗ уведомлений о пропущенном
            _gm = max(1, int((_tm.time() - st_['since_ts']) // 60))
            _gap = {'date': today, 'from': st_.get('since'), 'to': t, 'min': _gm}
            _gaps = [g for g in (st_.get('gaps') or []) if g.get('date') == today] + [_gap]
            state['_mt5'] = {'online': True, 'since': t, 'date': today, 'gaps': _gaps, 'silent_pending': True,
                             'gap_txt': f"MT5 не было {_gm} мин ({_gap['from']}–{t})"}
            push('MT5 снова на связи', f"простой {_gm} мин ({_gap['from']}–{t}), карточки пересчитаны", tag='mt5_status')
            _lg = state.get('_log', [])
            _lg.append({'date': today, 'time': t, 'window': window or '—', 'text': f"MT5 снова на связи: простой {_gm} мин ({_gap['from']}–{t}), карточки пересчитаны", 'lines': []})
            state['_log'] = _lg[-60:]
        elif (st_.get('online') is False) or (st_.get('date') != today):
            state['_mt5'] = {'online': True, 'since': st_.get('since') or t, 'date': today, 'gaps': [g for g in (st_.get('gaps') or []) if g.get('date') == today]}
    _tgw_open = lambda w_, x: send_telegram(x) if (send and w_ in NOTIFY_WIN) else None   # отчёт открытия окна уходит и после простоя
    _silent = bool((state.get('_mt5') or {}).get('silent_pending'))
    _gap_txt = (state.get('_mt5') or {}).get('gap_txt', '')
    if _silent:
        # возврат MT5: уведомления за время простоя не шлём, события помечаем на карточках как «пропущено»
        tg = lambda x: print('[тихо: возобновление MT5]')
        pushw = lambda w_, *a_, **k_: None
        state['_mt5'].pop('silent_pending', None)

    def check_and_update(win, first):
        res = analyze_window(state, win, today)
        changed, unchanged, syms, sigs, orders = [], [], [], [], []
        for s, r in res.items():
            p = state.get(f'{s}_{win}', {})
            if p.get('date') != today: p = {}
            ls, tgnote = _tg(r)
            r_dir, p_dir = r.get('direction'), p.get('direction')
            # 23.10.2026: ранний статус «ВЫНОС» по первой M5 — только на карточке сайта; в Telegram/push «ВЫНОС» уходит на закрытии M10
            # 26.10.2026: ранний «ВЫНОС» по первой закрытой M5 теперь идёт и в Telegram/push (решение владельца)
            line = fmt_line(ls, s, r['direction'], tgnote)
            p_ls, p_tgnote = _tg(p)
            # 03.12.2026: FVG выноса может на время выпасть из окна 4 свечей — возврат «ВЫНОС — ждём инверсию FVG» → «ВЫНОС» нового сообщения не даёт
            if win == 'A' and str(p_tgnote).startswith('ВЫНОС — ждём инверсию') and tgnote == 'ВЫНОС' and r_dir == p_dir:
                tgnote = p_tgnote; line = fmt_line(ls, s, r['direction'], tgnote)
            if (ls, r_dir, tgnote) != (p_ls, p_dir, p_tgnote):
                # 26.10.2026: снятие границы бокса («ВЫНОС») должно быть в чате ВСЕГДА: если вход пришёл в той же проверке, что и вынос
                # (M10 закрылась за боксом, а следующая свеча уже открылась за уровнем отката 20%), сначала строка «ВЫНОС», затем «ВХОД»
                if str(tgnote).startswith('ВХОД') and str(p_tgnote) != 'ВЫНОС' and not str(p_tgnote).startswith('ВЫНОС — ждём инверсию') and not str(p_tgnote).startswith(('ВХОД', 'В СДЕЛКЕ', 'ЗАКРЫТА')):
                    changed.append(fmt_line('prep', s, r['direction'], 'ВЫНОС'))
                if not _hide_ger(win, s, ls):
                    changed.append(line); syms.append(s)
                if not first and tgnote and not tgnote.startswith('НАБЛЮДАЕМ'):
                    pushw(win, f"{s} · тип {win} — {tgnote}", str(r.get('direction') or ''), tag=f'{s}_{win}')
            else:
                if not _hide_ger(win, s, ls): unchanged.append(line)
            if win == 'C':
                # 30.10.2026: ордер Типа C — отдельным сообщением ДО входа (выставить / обновить / снять)
                _pn, _po = r.get('pend') or {}, p.get('pend') or {}
                if _pn.get('entry') is not None and (_pn.get('entry'), _pn.get('stop')) != (_po.get('entry'), _po.get('stop')):
                    orders.append(('set', r, _pn, bool(_po.get('entry') is not None)))
                elif _po.get('entry') is not None and _pn.get('entry') is None and ls != 'entry' and not str(tgnote).startswith(('ВХОД', 'В СДЕЛКЕ', 'ЗАКРЫТА')):
                    _cr = str(tgnote)
                    if (r.get('reasons') or []) and _cr.startswith('СКИП'): _cr = _cr + ' — ' + str(r['reasons'][0])
                    r['order_cancel'] = _cr
                    orders.append(('cancel', r, _po, _cr))
            if _silent and p and (ls, r_dir, tgnote) != (p_ls, p_dir, p_tgnote) and str(tgnote).startswith(('ВХОД', 'В СДЕЛКЕ', 'ВЫНОС', 'ЗАКРЫТА', 'СКИП')):
                r['mt5_missed'] = 'пропущено, ' + _gap_txt.replace('MT5 не было', 'MT5 не работал').replace(' мин (', ' мин (')
            elif p.get('mt5_missed') and p.get('date') == today:
                r['mt5_missed'] = p['mt5_missed']
            if r.pop('new_signal', False) and not _silent: sigs.append(r)
            # 08.10.2026: цена дошла до уровня БУ (по формирующейся свече MT5) — один раз шлём «переноси стоп»
            if (r.get('signal') or {}).get('trail'):
                if str(r.get('note', '')).startswith('В СДЕЛКЕ'):
                    if trail_notify(r, s, win, tgw, pushw, p): did.append('trail')
                else: r['trail_sent'] = p.get('trail_sent')
            elif (r.get('be_armed') or r.get('be_armed_entry')) and not p.get('be_armed') and not p.get('be_alert_at') and str(r.get('note', '')).startswith('В СДЕЛКЕ') and (r.get('signal') or {}).get('be_at'):
                sg_ = r['signal']
                try:
                    tgw(win, f"\u26A0\uFE0F {s} ({r['direction']}) — цена прошла {round(100 * (sg_['be_at'] - sg_['entry']) / (sg_['tp'] - sg_['entry'])) if sg_.get('tp') != sg_.get('entry') else 80}% пути к цели (БУ {sg_['be_at']}). Переноси стоп на вход {sg_['entry']}.")
                    pushw(win, f"{s} · цена дошла до БУ", f"Переноси стоп на вход {sg_['entry']}", tag=f'{s}_{win}_be', sticky=True)
                    did.append('be_alert'); r['be_alert_at'] = t
                except Exception as e:
                    print('be alert failed:', e)
            elif p.get('be_alert_at') and (r.get('be_armed') or r.get('be_armed_entry')):
                r['be_alert_at'] = p['be_alert_at']
            state[f'{s}_{win}'] = r
        if first:
            _k = lc.c_k(riga.date())
            _h = lambda x: '%02d:%02d' % divmod(x, 60)
            nxt = ('C', _h(990 + _k)) if (win == 'A' and lc.C_ENABLED and 'C' in NOTIFY_WIN) else (None, None)
            txt = build_window_open(dstr, win, '10:00–13:00' if win == 'A' else _h(990 + _k) + '–' + _h(1110 + _k), lines_for(win, res), *nxt)
            if win == 'C': txt = txt + "\n\n⏰ Следующее — отчёт дня, 19:00."
            (_tgw_open if _silent else tgw)(win, txt); did.append('open' + win); text = 'отчёт открытия окна отправлен'
        else:
            text = ('изменилось: ' + ', '.join(syms)) if syms else 'без изменений'
            if changed:
                tgw(win, build_update(dstr, win, t, changed, unchanged)); did.append('update')
        for kind_, r_, pe_, x_ in orders:
            try:
                _k2 = lc.c_k(riga.date()); _until = '%02d:%02d' % divmod(1110 + _k2, 60)
                if kind_ == 'set':
                    tgw(win, build_order(dstr, win, t, r_['sym'], r_['direction'], pe_.get('side'), pe_['entry'], pe_['stop'], until=_until, update=x_))
                else:
                    tgw(win, build_order_cancel(dstr, win, t, r_['sym'], r_['direction'], pe_.get('side'), pe_['entry'], x_))
                did.append('order_' + kind_)
            except Exception as e:
                print('order msg failed:', e)
        for r in sigs:
            sg = r['signal']
            try:
                _hist_add(None, {'id': f"{today}_{r['sym']}_{win}", 'date': today, 'symbol': r['sym'], 'type': win,
                                 'side': sg.get('side'), 'entry': sg.get('entry'), 'stop': sg.get('stop'), 'target': sg.get('tp'),
                                 'result': f"сигнал Пульта в {sg.get('time')}"})
            except Exception as e:
                print('history add failed:', e)
            tgw(win, build_signal(dstr, win, sg['time'], r['sym'], r['direction'], sg['entry'], sg['stop'], sg['tp'], _risk_pct_for(win, r['sym']),
                            note='по правилам Пульта — проверь график', rr=sg.get('rr') or 2, trail=bool(sg.get('trail')), be_at=sg.get('be_at'), lstep=sg.get('lstep') or 1, llag=sg.get('llag') or 1)); did.append('signal')
        return text, syms, changed

    text, syms, changed_lines = None, [], []
    if window and not flags.get('allskip' + window):
        first = not flags.get('open' + window)
        text, syms, changed_lines = check_and_update(window, first)
        flags['open' + window] = True
        # все инструменты окна — СКИП (без временных сбоев данных) → проверки до закрытия окна не нужны
        cur = [state.get(f'{s}_{window}', {}) for s in syms_of(window)]
        if cur and all(c.get('line_status') == 'skip' and c.get('status_key') not in ('stale', 'nodata') and not c.get('signal') and not c.get('hold') and c.get('note') != 'СКИП (нет данных у источника)' for c in cur):
            flags['allskip' + window] = True
            text = (text + '; ' if text and text != 'без изменений' else '') + 'все инструменты — СКИП, ждём закрытия окна'
    if wd < 5:
        _k = lc.c_k(riga.date()); _h = lambda x: '%02d:%02d' % divmod(x, 60)
        _cr = _h(990 + _k) + '–' + _h(1110 + _k)
        for w, close_m, rng, nxt in (('A', 780, '10:00–13:00', ('C', _h(990 + _k)) if (lc.C_ENABLED and 'C' in NOTIFY_WIN) else (None, None)), ('C', 1110 + _k, _cr, (None, None))):
            if m >= close_m and flags.get('open' + w) and not flags.get('close' + w):
                # окно закрыто: НАБЛЮДАЕМ/ВЫНОС без сделки → СКИП (в state, чтобы карточки на сайте не висели)
                for s_ in syms_of(w):
                    c_ = state.get(f'{s_}_{w}', {})
                    if c_.get('date') == today and not c_.get('signal') and c_.get('line_status') in ('watch', 'prep'):
                        c_['line_status'] = 'skip'; c_['note'] = f'СКИП (вход не случился до {rng[-5:]})'
                        c_['tg_note'] = 'СКИП'; c_['ckf'] = []
                res = {s: state.get(f'{s}_{w}', {}) for s in syms_of(w) if state.get(f'{s}_{w}', {}).get('date') == today}
                n, pct = result_of(res)
                # 01.12.2026: в отчёте закрытия окна — только инструменты со сделками (полный список был в обновлениях)
                lines = lines_for(w, {k: v for k, v in res.items() if v.get('signal')}, with_ger=False, closed=True) if res else []
                txt = build_window_closed(dstr, w, rng, lines, nxt[0], nxt[1], trades=n, pct=pct, end_time=rng[-5:])
                if w == 'C': txt += "\n\n⏰ Следующее — отчёт дня, 19:00."
                if n and pct == 0: txt += "\n(результат сделки не закрыт на момент отчёта)"
                tgw(w, txt); flags['close' + w] = True; did.append('close' + w)
                text = text or f'окно {w} закрыто, отчёт отправлен'

    # 11.12.2026 (решение владельца): единый отчёт дня в 00:00 (UTC+2/UTC+3) за прошедший день: Тип A, Тип C, RNG, GOLD, ORB и GOLD5 (если были сделки)
    _yd = (riga - dt.timedelta(days=1)).date()
    if m < 180 and _yd.weekday() < 5 and state.get('_day_report') != _yd.isoformat():
        try:
            _day_report(state, _yd, tg, did)
            text = text or 'отчёт дня отправлен'
        except Exception as e_:
            print('day report failed:', e_)
        state['_day_report'] = _yd.isoformat()

    # ДОБАВЛЕНО 29.09.2026: сделки, оставшиеся открытыми после закрытия своего окна (A → в окне C),
    # проверяем каждые 5 минут, чтобы SL/TP появлялся в карточке и Telegram сразу, а не в 22:00.
    if wd < 5 and 600 <= m < 1320:
        try:
            if final_check(state, today, dstr, off, tg, did, final=False):
                text = text or 'закрыта сделка окна A — карточка обновлена'
        except Exception as e:
            print('sweep failed:', e)

    if wd < 5 and m >= 1320 and not flags.get('final') and (flags.get('openA') or flags.get('openC')):
        flags['final'] = True
        if final_check(state, today, dstr, off, tg, did):
            text = text or 'итог сделок после отчёта дня отправлен'

    # ДОБАВЛЕНО 06.10.2026 (утверждено пользователем): недельный отчёт в Telegram — пятница 22:00 Рига, после итога сделок дня.
    # TP/SL, WR, итог в R и в % депозита (риск 1% на сделку), отдельно Тип A и Тип C. Данные — state/history.json.
    try:
        # 10.10.2026: запас на случай пропуска GitHub-расписания в 22:00 (09.10 за час не было ни одного запуска): недельный отчёт
        # догоняется в сб/вс и в пн до 12:00 Рига, если за прошедшую неделю он ещё не отправлен
        _wk_due = (wd == 4 and m >= 1320) or wd in (5, 6) or (wd == 0 and m < 720)
        if _wk_due:
            mon_ = riga.date() - dt.timedelta(days=(wd if wd != 0 else 7))
            fri_ = mon_ + dt.timedelta(days=4)
            if (state.get('_weekly') or {}).get('week') != str(mon_):
                hp = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state', 'history.json')
                try: items_ = json.load(open(hp, encoding='utf-8'))
                except Exception: items_ = []
                try:
                    import report_image as _ri0
                    items_ = _ri0.all_items(items_)   # 30.11.2026: + закрытые сделки RNG/GOLD
                except Exception as _e0:
                    print('rg items skipped:', _e0)
                if send:   # 08.10.2026: картинка + текст ОДНИМ сообщением (при сбое картинки — обычный текст, как раньше)
                    import report_image as _ri
                    _wtxt = build_weekly(mon_, fri_, items_)   # 10.10.2026: в подписи только заголовок (две строки), остальное — на картинке; при сбое картинки уйдёт полный текст
                    _ri.send_report(_wtxt, _ri.week_data(mon_, fri_, items_), 'weekly', caption='\n'.join(_wtxt.split('\n')[:2]))
                else:
                    print('[no-send]')
                state['_weekly'] = {'week': str(mon_), 'sent': t}
                did.append('weekly'); text = text or 'недельный отчёт отправлен'
    except Exception as e:
        print('weekly report failed:', e)

    # ДОБАВЛЕНО 08.10.2026: итоги месяца — 1-го числа (с 10:00 Рига; если 1-е выпало на выходной — в первый будний запуск до 3-го).
    # Картинка + текст одним сообщением; флаг state['_monthly']. В выходные 1-го числа отправляет monthly.yml.
    try:
        if m >= 600:
            import report_image as _ri
            hp = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state', 'history.json')
            try: items_m = json.load(open(hp, encoding='utf-8'))
            except Exception: items_m = []
            try: items_m = _ri.all_items(items_m)
            except Exception as _e1: print('rg items skipped:', _e1)
            if _ri.maybe_send_monthly(state, riga, items_m, send=send):
                did.append('monthly'); text = text or 'итоги месяца отправлены'
    except Exception as e:
        print('monthly report failed:', e)

    try:
        import news as _news; _news.refresh(state, today)
    except Exception as e:
        print('news hook failed:', e)
    state['_flags'] = flags
    if text:
        log = state.get('_log', [])
        if log and log[-1].get('date') != today: log = []
        if text == 'без изменений' and log and log[-1].get('text') == 'без изменений' and log[-1].get('window') == (window or '—'):
            log[-1]['time'] = t        # 30.11.2026: тики «без изменений» не вытесняют отчёт открытия окна и другие события из журнала
        else:
            log.append({'date': today, 'time': t, 'window': window or '—', 'text': text, 'lines': changed_lines})
        state['_log'] = log[-80:]
    lc.save_state(state)
    docs = []
    if window or did:
        docs = lc.build_artifact_payload(state, riga, window or ('C' if m >= 990 + lc.c_k(riga.date()) else 'A'), syms, text or 'без изменений')
    print('DONE:', t, did, text)
    print('ARTIFACT_DOCS:', json.dumps([f"{x['collection']}__{x['doc_id']}.json" for x in docs]))
    print('NEXT_MIN:', next_wake(riga, flags))


if __name__ == '__main__':
    # 29.09.2026: если минутный цикл (pult_loop.py) жив — 5-минутный запуск ничего не делает
    try:
        import time as _t
        if '--force' not in sys.argv and _t.time() - int(open('state/loop_heartbeat.txt').read()) < 180:
            print('loop alive — skip'); sys.exit(0)
    except (OSError, ValueError):
        pass
    main(send='--no-send' not in sys.argv)
