#!/usr/bin/env python3
"""Тик золота (GD) и RNG для Пульта. Не зависит от окон A/C: считает по фиду MT5 (feed/hist.json + live.json),
сравнивает с прошлым состоянием, шлёт события в Telegram и кладёт состояние в отдельную ветку `rg`
(state/rg_state.json) — её читает сайт через /api/rg. Основной цикл Пульта и ветка `state` не затрагиваются.

Запуск:  python pult_rg_tick.py             один тик
         python pult_rg_tick.py --loop 1700 один тик в минуту в течение 1700 секунд
         python pult_rg_tick.py --no-send   без Telegram
         python pult_rg_tick.py --feed hist.json --now 1796019380 --no-push   проверка на готовом файле
Уведомления по умолчанию: золото — «выставляем ордер» (до уровня не дальше 40 $; одна карточка на уровень), вход, TP/SL;
RNG — новая зона, вход, шаг лесенки, закрытие. Первый запуск события не шлёт; после простоя > 20 минут входы и статусы не шлём, результаты закрытых за это время сделок шлём."""
import os, sys, json, time, subprocess, datetime as dt

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import pult_rg as R
import notify_rg as N
import pult_orb as ORBM

BR = 'rg'
ST_DIR = os.path.join(ROOT, 'state')
ST_FILE = os.path.join(ST_DIR, 'rg_state.json')
WT = os.path.join(ROOT, '_rg')
NEAR_USD = 40.0
GAP_SILENT_S = 20 * 60
EXIT_MIN_S = 36 * 3600            # 30.12.2026: результат сделки шлём, если она закрылась не раньше 36 часов назад (считаем от выхода, а не от входа)
KEEP_SEEN = 300


def sh(*a, cwd=ROOT):
    return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True)


def pull():
    """Подтянуть прошлое состояние из ветки rg. Не прочиталось с трёх попыток — исключение, тик пропускаем.
    30.12.2026: раньше при сбое чтения возвращалось пустое состояние, и журнал сделок с памятью отправленного обнулялись (18.12 и 23.12)."""
    err = ''
    for i in range(3):
        r = sh('git', 'fetch', '-q', '--depth=1', 'origin', BR)
        if r.returncode == 0:
            p = sh('git', 'show', 'FETCH_HEAD:state/rg_state.json')
            try:
                st = json.loads(p.stdout)
                if st.get('upd') or st.get('checked'):
                    return st
                err = 'пустое состояние'
            except Exception as e:
                err = 'состояние не разобрано: ' + str(e)[:60]
        else:
            err = 'git fetch: ' + (r.stderr or '')[-80:]
        time.sleep(3)
    raise RuntimeError('ветка rg не прочитана, ' + err)


def _seed():
    """Сделки, восстановленные после обнулений журнала, и список дублей (rg_hist_seed.json)."""
    try:
        d = json.load(open(os.path.join(ROOT, 'rg_hist_seed.json'), encoding='utf-8'))
        return d.get('items') or [], set(d.get('drop') or [])
    except Exception:
        return [], set()


def push(state):
    os.makedirs(ST_DIR, exist_ok=True)
    json.dump(state, open(ST_FILE, 'w', encoding='utf-8'), ensure_ascii=False)
    if not os.path.isdir(os.path.join(WT, '.git')):
        os.makedirs(WT, exist_ok=True)
        sh('git', 'init', '-q', cwd=WT)
        sh('git', 'remote', 'add', 'origin', sh('git', 'remote', 'get-url', 'origin').stdout.strip(), cwd=WT)
        for h in [x for x in sh('git', 'config', '--get-all', 'http.https://github.com/.extraheader').stdout.split('\n') if x.strip()]:
            sh('git', 'config', '--add', 'http.https://github.com/.extraheader', h, cwd=WT)
        sh('git', 'config', 'user.name', 'pult-bot', cwd=WT)
        sh('git', 'config', 'user.email', 'pult-bot@users.noreply.github.com', cwd=WT)
    os.makedirs(os.path.join(WT, 'state'), exist_ok=True)
    json.dump(state, open(os.path.join(WT, 'state', 'rg_state.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    v = os.path.join(ROOT, 'web', 'vercel.json')      # сборка сайта для этой ветки отключена, как для state и feed
    if os.path.exists(v):
        os.makedirs(os.path.join(WT, 'web'), exist_ok=True)
        open(os.path.join(WT, 'web', 'vercel.json'), 'w').write(open(v).read())
    sh('git', 'add', '-A', cwd=WT)
    tree = sh('git', 'write-tree', cwd=WT).stdout.strip()
    c = sh('git', 'commit-tree', tree, '-m', 'rg ' + dt.datetime.utcnow().strftime('%d.%m %H:%M UTC'), cwd=WT).stdout.strip()
    for _ in range(3):
        if sh('git', 'push', '-q', '-f', 'origin', f'{c}:refs/heads/{BR}', cwd=WT).returncode == 0:
            return True
        time.sleep(3)
    return False


def _near_key(side, p, now):
    """23.12.2026: одна карточка на уровень. Неделя в ключе: в пятницу вечером ордера снимаются, в понедельник карточка придёт заново."""
    y, w, _ = dt.datetime.utcfromtimestamp(int(now) + 2 * 3600).isocalendar()
    return f"G:near:{side}:{float(p):.2f}:{y}w{w:02d}"


def _near_old(seen, side, now):
    """Карточки, отправленные до 23.12.2026 (ключ по свече H3): тот же ордер второй раз не шлём."""
    for k in seen:
        a = k.split(':')
        if len(a) == 4 and a[1] == 'near' and a[2].isdigit() and a[3] == side and int(now) - int(a[2]) < 6 * 3600:
            return True
    return False


def events(res, prev_seen, silent, gord=None, since=None):
    """Список (ключ, текст). Ключи уже отправленных событий хранятся в seen — повторов нет.
    since: время последнего удачного расчёта. После простоя входы и статусы не шлём (поздно), а результаты сделок, закрытых за это время, шлём."""
    ev = []; xt = {}               # xt: ключ результата → время выхода
    # 02.01.2027: MT5 может молчать несколько дней (праздники, Mac выключен): окно результатов растягиваем на весь простой, но не больше 7 суток
    _n0 = int(res.get('upd') or time.time())
    EXIT_S = max(EXIT_MIN_S, min(7 * 86400, _n0 - since)) if since else EXIT_MIN_S
    g = res.get('gold') or {}
    if g.get('ok'):
        lots = g.get('lots') or {}
        o = g.get('orders') or {}
        lv = g.get('levels') or {}
        for side in ('buy', 'sell'):
            od = o.get(side)
            if not od:
                continue
            dist = lv.get('dist_hi' if side == 'buy' else 'dist_lo')
            if dist is not None and 0 <= dist <= NEAR_USD:
                was = (gord or {}).get(side)
                if gord is None and _near_old(prev_seen, side, res['upd']):
                    continue
                key = _near_key(side, od['p'], res['upd'])
                upd = bool(was) and abs(was['p'] - od['p']) >= 0.005 and was['w'] == key.rsplit(':', 1)[1]
                ev.append((key, N.gold_near(res['upd'], side, od['p'], g['price'], od['sl'], od['tp'], dist, lots, upd=upd)))
        for c in g.get('closed') or []:
            ev.append((f"G:entry:{c['t']}", N.gold_entry(c, lots)))
            xt[f"G:exit:{c['t']}:{c['t_exit']}"] = c['t_exit']
            ev.append((f"G:exit:{c['t']}:{c['t_exit']}", N.gold_exit(c)))
        if g.get('pos'):
            ev.append((f"G:entry:{g['pos']['t']}", N.gold_entry(g['pos'], lots)))
    for sym, r in (res.get('rng') or {}).items():
        if not r.get('ok'):
            continue
        _now = int(res.get('upd') or time.time())
        for z in r.get('zones') or []:
            if z['t_new'] < _now - 86400:      # зона из начала окна данных (артефакт) — не шлём
                continue
            ev.append((f"R:zone:{sym}:{z['t_new']}", N.rng_zone(sym, z)))
            # только ① (зона) и последний этап — ждём инверсию FVG; дальше вход как обычно
            if z.get('state') == 1 and z.get('mss') and z.get('fvg') is not None and not z.get('inv'):
                ev.append((f"R:wait:{sym}:{z['t_new']}", N.rng_wait(sym, z)))
            # 02.12.2026: зеркальный случай — инверсия FVG уже есть, слома структуры ещё нет → «ждём слом» (люди готовятся к входу)
            if z.get('state') == 1 and z.get('inv') and not z.get('mss'):
                ev.append((f"R:waitm:{sym}:{z['t_new']}", N.rng_wait_mss(sym, z)))
        for z in r.get('zones_done') or []:
            if not z.get('entered') and z.get('why') and z.get('state') == 1 and z['t_new'] >= _now - 86400:
                ev.append((f"R:cancel:{sym}:{z['t_new']}", N.rng_cancel(sym, z)))
        for c in r.get('closed') or []:
            lots = {str(d): R.rng_lots(d, c['entry'], c['sl0']) for d in R.DEPOSITS}
            lf = {str(d): R.rng_lots(d, c['entry'], c['sl0'], R.RNG['RISK_PCT_FUNDED']) for d in R.DEPOSITS}
            ev.append((f"R:entry:{sym}:{c['t']}", N.rng_entry(sym, dict(c, lots=lots, lots_funded=lf))))
            xt[f"R:exit:{sym}:{c['t']}:{c['t_exit']}"] = c['t_exit']
            ev.append((f"R:exit:{sym}:{c['t']}:{c['t_exit']}", N.rng_exit(sym, c)))
        p = r.get('pos')
        if p:
            ev.append((f"R:entry:{sym}:{p['t']}", N.rng_entry(sym, p)))
            for k in range(1, int(p.get('steps') or 0) + 1):
                ev.append((f"R:lad:{sym}:{p['t']}:{k}", N.rng_ladder(sym, dict(p, t_now=res['upd']), p['entry'] + (2 * k - 2) * p['R'], k)))
    for sym, o in (res.get('orb') or {}).items():
        if not o.get('ok'):
            continue
        d = o.get('today') or {}
        if d.get('state') in ('orders', 'pos', 'done', 'expired') and d.get('hi') is not None:
            if d['state'] != 'done' or 'closed' in d:
                ev.append((f"O:ord:{sym}:{d['day']}", N.orb_orders(sym, d)))
        p = d.get('pos') or d.get('closed')
        if p:
            ev.append((f"O:entry:{sym}:{d['day']}", N.orb_entry(sym, p, (d.get('sides') or {}).get('sell' if p['side'] == 'long' else 'buy', True))))
        done_ = {d['day']: d['closed']} if d.get('closed') else {}
        for c in o.get('closed') or []:      # сделка закрылась, а день уже сменился (простой расчёта): результат всё равно шлём
            if c['t_exit'] > int(res.get('upd') or time.time()) - EXIT_S:
                done_.setdefault(_riga_date(c['t']), c)
        for dk_, c in done_.items():
            import pult_real as _PR
            xt[f"O:exit:{sym}:{dk_}"] = c['t_exit']
            ev.append((f"O:exit:{sym}:{dk_}", N.orb_exit(sym, _PR.apply_real(sym, c))))
    # 24.12.2026: SMT (NAS100) и WAVE (золото) — только Funded
    sw = res.get('sw') or {}
    _nw = int(res.get('upd') or time.time())
    sm = sw.get('smt') or {}
    if sm.get('ok'):
        d = sm.get('today') or {}
        if d.get('arm') and d.get('state') == 'armed' and _nw < d['arm']['t_end']:
            ev.append((f"S:arm:{d['day']}", N.smt_ready(d['arm'])))
        for d in sm.get('days') or []:
            p = d.get('pos') or d.get('closed')
            if p and p['t'] > _nw - 86400:
                ev.append((f"S:entry:{d['day']}", N.sw_entry('SMT', 'NAS100', p)))
            if d.get('closed') and d['closed']['t_exit'] > _nw - EXIT_S:
                xt[f"S:exit:{d['day']}"] = d['closed']['t_exit']
                ev.append((f"S:exit:{d['day']}", N.sw_exit('SMT', 'NAS100', d['closed'])))
    wv = sw.get('wave') or {}
    if wv.get('ok'):
        for p in (wv.get('closed') or []) + ([wv['pos']] if wv.get('pos') else []):
            if p['t'] > _nw - 7 * 86400:
                ev.append((f"W:entry:{p['t']}", N.sw_entry('WAVE', 'XAUUSD', p)))
            if p.get('res') and p['t_exit'] > _nw - EXIT_S:
                xt[f"W:exit:{p['t']}"] = p['t_exit']
                ev.append((f"W:exit:{p['t']}", N.sw_exit('WAVE', 'XAUUSD', p)))
    # 25.12.2026: JPY (USDJPY) — только Funded; ордера шлём, пока цена внутри вчерашнего дня
    jd = (res.get('jd') or {}).get('today') or {}
    if (res.get('jd') or {}).get('ok') and jd.get('hi') is not None:
        dk = jd['day']; p = jd.get('pos') or jd.get('closed')
        if jd['state'] == 'orders':
            ev.append((f"J:ord:{dk}", N.jpy_orders(jd)))
        if jd['state'] == 'expired' and _nw < jd['t_to'] + 3600 and f"J:ord:{dk}" in prev_seen:
            ev.append((f"J:off:{dk}", N.jpy_cancel(jd)))
        if p:
            ev.append((f"J:entry:{dk}", N.jpy_entry(p, f"J:ord:{dk}" in prev_seen)))
        jx = {dk: jd['closed']} if jd.get('closed') else {}
        for c in (res.get('jd') or {}).get('closed') or []:
            if c['t_exit'] > _nw - EXIT_S and c['t'] >= 1798416000:
                jx.setdefault(_riga_date(c['t']), c)
        for dk_, c in jx.items():
            xt[f"J:exit:{dk_}"] = c['t_exit']
            ev.append((f"J:exit:{dk_}", N.jpy_exit(c)))
    gf = res.get('gf') or {}
    _now2 = int(res.get('upd') or time.time())
    for x in gf.get('trades') or []:
        i = x['id']
        if x['t_sig'] >= _now2 - 36 * 3600:          # вход и лимитка: старое (артефакт окна данных) не шлём
            if x['kind'] == 'limit' and x['status'] in ('pending', 'open', 'closed'):
                ev.append((f"F:ord:{i}", N.gf_order(x)))
            if x.get('t_entry'):
                ev.append((f"F:entry:{i}", N.gf_entry(x)))
        if x.get('t_be') and x['exit_kind'] != 'BE' and x['t_be'] >= _now2 - EXIT_S:
            ev.append((f"F:be:{i}", N.gf_be(x)))
        if x['status'] == 'closed' and x['t_exit'] >= _now2 - EXIT_S:      # 30.12.2026: возраст результата считаем от выхода (сделка через праздники терялась)
            xt[f"F:exit:{i}"] = x['t_exit']
            ev.append((f"F:exit:{i}", N.gf_exit(x)))
    # 17.12.2026: короткие статусы GOLD5 (FVG появилась / касание) — участникам без Пульта; группируем модели одной зоны в одно сообщение
    zf = {}; zt = {}
    for e in gf.get('events') or []:
        if e['t'] < _now2 - 2 * 3600:
            continue
        # 18.12.2026: вне сессии модели статусы FVG/касание не шлём (новых входов уже не будет)
        import pult_gf as _GF
        if not _GF.in_sess(_GF.PRESET[e['model']]['sess'], _GF.srv_of(e['t'])):   # e['t'] реальный UTC, in_sess ждёт серверное время
            continue
        if e['kind'] == 'fvg':
            z = zf.setdefault(e['zid'], dict(tf=e['tf'], d=e['d'], bot=e['bot'], top=e['top'], t=e['t'], tags=[]))
            z['tags'].append(e['tag'])
        else:
            z = zt.setdefault((e['zid'], e['t']), dict(tf=e['tf'], d=e['d'], bot=e['bot'], top=e['top'], t=e['t'], models=[]))
            z['models'].append((e['tag'], e['model']))
    for zid, z in zf.items():
        ev.append((f"F:fvg:{zid}", N.gf_fvg(z)))
    for (zid, tt), z in zt.items():
        ev.append((f"F:touch:{zid}:{tt}", N.gf_touch(z)))
    out = []
    for key, txt in ev:
        if key in prev_seen:
            continue
        out.append((key, txt, silent and not (since and xt.get(key, 0) >= since)))
    return out


def _riga_date(ts):
    import zoneinfo
    return dt.datetime.fromtimestamp(int(ts), zoneinfo.ZoneInfo('Europe/Riga')).strftime('%Y-%m-%d')


def _hist(old, res):
    """Журнал закрытых сделок GOLD и RNG для отчётов/статистики (30.11.2026): без дублей по ключу, хранится всё."""
    items, drop = _seed()
    fixed = {x['k']: x for x in items}
    h = [dict(fixed.get(x.get('k'), x)) for x in (old or []) if x.get('k') not in drop]
    have = {x.get('k') for x in h} | drop
    h += [dict(x) for k, x in fixed.items() if k not in have]
    have |= set(fixed)
    def add(k, typ, sym, c):
        if k in have: return
        have.add(k)
        h.append(dict(k=k, type=typ, symbol=sym, side=c.get('side') or ('long' if typ == 'R' else ''), t=int(c['t']), t_exit=int(c['t_exit']),
                      date=_riga_date(c['t']), date_exit=_riga_date(c['t_exit']), res=str(c.get('res') or ''), r=round(float(c.get('r') or 0), 2),
                      entry=c.get('entry'), sl=c.get('sl0', c.get('sl')), tp=c.get('tp'), exit=c.get('exit')))
    g = res.get('gold') or {}
    for c in (g.get('closed') or []):
        add(f"G:{c['t']}:{c['t_exit']}", 'G', 'XAUUSD', c)
    for sym, r in (res.get('rng') or {}).items():
        for c in (r.get('closed') or []):
            add(f"R:{sym}:{c['t']}:{c['t_exit']}", 'R', sym, c)
    for sym, o in (res.get('orb') or {}).items():
        for c in (o.get('closed') or []):
            add(f"O:{sym}:{c['t']}:{c['t_exit']}", 'O', sym, c)
    for typ, sym, m in (('S', 'NAS100', 'smt'), ('W', 'XAUUSD', 'wave')):
        for c in (((res.get('sw') or {}).get(m) or {}).get('closed') or []):
            if c['t'] >= 1798070400:               # с 24.12.2026: до запуска модулей сделок в журнале нет
                add(f"{typ}:{c['t']}", typ, sym, c)
    for c in ((res.get('jd') or {}).get('closed') or []):
        if c['t'] >= 1798416000:                   # с 28.12.2026
            add(f"J:{c['t']}", 'J', 'USDJPY', c)
    for c in ((res.get('gf') or {}).get('trades') or []):
        if c['status'] == 'closed' and f"F:{c['id']}" not in have:
            have.add(f"F:{c['id']}")
            h.append(dict(k=f"F:{c['id']}", type='F', symbol='XAUUSD', model=c['tag'], side='long' if c['d'] == 1 else 'short',
                          t=int(c['t_entry']), t_exit=int(c['t_exit']), date=_riga_date(c['t_entry']), date_exit=_riga_date(c['t_exit']),
                          res=str(c['exit_kind']), r=round(float(c['res_R'] or 0), 2), entry=c['entry'], sl=c['sl0'], tp=c['tp'], exit=c['exit_px']))
    h.sort(key=lambda x: x['t_exit'])
    return h


_HOL = {}   # отправлено этим запуском: защита от повтора, если состояние не записалось


def _holiday(old, send):
    """24.12.2026: праздники и короткие дни → группа и канал «Сигналы». Что и когда слать, решает сайт (/api/holiday), здесь отправка и память."""
    done = dict(old or {}); done.update(_HOL)
    now = int(time.time())
    try:
        import urllib.request
        site = os.environ.get('PULT_SITE', 'https://trading-pride-three.vercel.app')
        items = json.load(urllib.request.urlopen(site + '/api/holiday', timeout=10)).get('items') or []
        for it in items:
            if it['k'] in done or not send:
                continue
            from notify import send_groups_html
            if send_groups_html(it['text']):
                done[it['k']] = _HOL[it['k']] = now
    except Exception as e:
        print('праздники: пропуск:', str(e)[:100])
    return {k: v for k, v in done.items() if v > now - 30 * 86400}


def tick(send=True, feed=None, now=None, do_push=True, prev=None):
    if feed is None:
        import live_check as lc
        feed = lc._feed()
        online = lc.mt5_online()
        now = int(lc.mt5_feed_ts() or time.time())
    else:
        online = True
        now = int(now or feed.get('upd') or time.time())
    prev = prev if prev is not None else pull()
    st = dict(prev or {})
    st['checked'] = int(time.time())
    if do_push:
        st['hol'] = _holiday(prev.get('hol'), send)
    if not feed or not online:
        st['mt5'] = {'online': False, 'since': (prev.get('mt5') or {}).get('since') or int(time.time())}
        if do_push:
            push(st)
        print('RG: MT5 не отвечает, расчёт пропущен')
        return st
    res = R.run(feed, now, (prev.get('sw') or {}).get('mem'))
    seen = list(prev.get('seen') or [])
    first = 'seen' not in prev
    gap = (not first) and (int(time.time()) - int((prev.get('mt5') or {}).get('ok_at') or prev.get('upd') or 0) > GAP_SILENT_S)
    silent = first or gap
    gord = prev.get('gord')          # какие ордера GOLD уже объявлены: сторона -> уровень и неделя
    g_ = res.get('gold') or {}
    last_ok = int((prev.get('mt5') or {}).get('ok_at') or prev.get('upd') or 0)
    # окно результатов после простоя держим 2 часа: история свечей из MT5 может прийти позже первого расчёта
    gw = {'since': max(last_ok - 900, now - 7 * 86400), 'until': now + 7200} if gap and last_ok else prev.get('gap') or {}
    if now > int(gw.get('until') or 0):
        gw = {}
    st['gap'] = gw
    evs = events(res, set(seen), silent, gord, None if first else gw.get('since'))
    if gord is None:                 # первый тик после обновления: ордера, о которых уже писали старым форматом
        gord = {}
        for side in ('buy', 'sell'):
            od = (g_.get('orders') or {}).get(side)
            if od and _near_old(seen, side, now):
                k = _near_key(side, od['p'], now)
                seen.append(k)
                gord[side] = {'p': od['p'], 'w': k.rsplit(':', 1)[1]}
    if g_.get('pos'):
        gord = {}                    # ордер сработал: следующий уровень — снова «Выставляем»
    sent = 0
    for key, txt, sil in evs:
        if not sil and send:
            if N_send(txt):
                sent += 1
            else:
                continue          # не доставлено — попробуем в следующий тик
        seen.append(key)
        if key.startswith('G:near:'):
            _a = key.split(':')
            gord[_a[2]] = {'p': float(_a[3]), 'w': _a[4]}
    st['gord'] = gord
    st['hist'] = _hist(prev.get('hist'), res)
    st.update(dict(upd=now, gold=res['gold'], rng=res['rng'], orb=res.get('orb'), gf=res.get('gf'), sw=res.get('sw'), jd=res.get('jd'), seen=[k for k in seen[:-KEEP_SEEN] if k.startswith('G:near:')][-12:] + seen[-KEEP_SEEN:],
                   mt5={'online': True, 'ok_at': int(time.time())}))
    print(f"RG: upd={now} events={len(evs)} sent={sent} silent={silent}")
    if do_push:
        push(st)
    return st


def _self_update():
    """30.12.2026: цикл идёт несколько часов, поэтому раз в 10 минут берём новую версию кода из main (только в GitHub Actions)."""
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        return False
    if sh('git', 'fetch', '-q', '--depth=1', 'origin', 'main').returncode:
        return False
    if not [x for x in sh('git', 'diff', '--name-only', 'HEAD', 'FETCH_HEAD').stdout.split('\n') if x.endswith('.py') and '/' not in x]:
        return False
    return sh('git', 'reset', '-q', '--hard', 'FETCH_HEAD').returncode == 0


def N_send(txt):
    from notify import send_telegram
    return send_telegram(txt)


if __name__ == '__main__':
    a = sys.argv
    send = '--no-send' not in a
    do_push = '--no-push' not in a
    if '--feed' in a:
        feed = json.load(open(a[a.index('--feed') + 1]))
        now = int(a[a.index('--now') + 1]) if '--now' in a else None
        prev = json.load(open(a[a.index('--prev') + 1])) if '--prev' in a else {}
        st = tick(send, feed, now, do_push, prev)
        if '--out' in a:
            json.dump(st, open(a[a.index('--out') + 1], 'w', encoding='utf-8'), ensure_ascii=False)
        sys.exit(0)
    loop = int(a[a.index('--loop') + 1]) if '--loop' in a else 0
    t0 = time.time(); upd_at = t0; shots_at = 0; shots_p = None
    while True:
        # 23.12.2026: скрины закрытых сделок для журнала раз в 15 минут отдельным процессом (раньше только раз в час)
        if loop and do_push and time.time() - shots_at >= 900 and (shots_p is None or shots_p.poll() is not None):
            shots_at = time.time()
            try: shots_p = subprocess.Popen([sys.executable, os.path.join(ROOT, 'trade_shots.py')], cwd=ROOT)
            except Exception as e: print('скрины не запущены:', str(e)[:80])
        try:
            tick(send, do_push=do_push)
        except Exception as e:
            print('RG tick error:', str(e)[:200])
        if not loop or time.time() - t0 >= loop:
            break
        if do_push and time.time() - upd_at >= 600:
            upd_at = time.time()
            left = int(loop - (time.time() - t0))
            if left > 120 and _self_update():
                print('RG: новая версия кода, перезапуск, осталось', left, 'с', flush=True)
                a[a.index('--loop') + 1] = str(left)
                os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)] + a[1:])
        time.sleep(max(5, 60 - (time.time() - t0) % 60))
