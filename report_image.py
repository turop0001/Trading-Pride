#!/usr/bin/env python3
"""Картинка недельного / месячного отчёта для Telegram (дизайн утверждён 08.10.2026) +
отправка «картинка + текст одним сообщением» (sendPhoto, подпись ≤ 1024 символов).

Рендер: HTML-шаблон report_assets/template.html → скриншот headless-браузером (Chrome есть на
GitHub-раннере ubuntu-latest; шрифт Carlito и логотип лежат в report_assets/, чтобы вид не зависел
от системы). Любая ошибка рендера/отправки фото → запасной вариант: обычное текстовое сообщение.
Источник данных тот же, что у текстового отчёта: state/history.json (notify._weekly_parse).
"""
import os, re, json, glob, shutil, subprocess, tempfile, datetime as dt, urllib.request, urllib.parse
import notify

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'report_assets')
WD = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']


def _cutoff_ts(d1, hour=22, minute=0):
    """Граница учёта: d1 (для недели — пятница) в 22:00 по Риге. Что не закрыто к этому моменту — не считаем."""
    import zoneinfo
    d = dt.date.fromisoformat(d1)
    return int(dt.datetime(d.year, d.month, d.day, hour, minute, tzinfo=zoneinfo.ZoneInfo('Europe/Riga')).timestamp())


def rg_items():
    """Закрытые сделки RNG/GOLD из ветки rg (state/rg_state.json, ключ hist); при недоступности ветки — локальный файл."""
    st = {}
    try:
        import pult_rg_tick as T
        st = T.pull() or {}
    except Exception as e:
        print('report_image: ветка rg недоступна:', str(e)[:100])
    if not st.get('hist'):
        try:
            st = json.load(open(os.path.join(HERE, 'state', 'rg_state.json'), encoding='utf-8'))
        except Exception:
            st = {}
    return [dict(x) for x in (st.get('hist') or [])]


def all_items(items):
    """history.json (A/C) + журнал RNG/GOLD."""
    return list(items) + rg_items()


KEYS = 'ACRGFOSWJNX'      # N — NOISE (личный), X — сделки вне систем


def _trades(items, d0, d1, cut=None, weekly=False, extra=False):
    """{'YYYY-MM-DD': {'A': [(out, r)], 'C': [...]}} за период d0..d1 (включительно, строки дат)."""
    res = {}
    for it in sorted(items, key=lambda x: (notify.rep_date(x, weekly), x.get('symbol') or '')):
        d = notify.rep_date(it, weekly)
        t = it.get('type')
        if not (d0 <= d <= d1) or t not in (('A', 'C', 'R', 'G', 'F', 'O', 'S', 'W', 'J') if extra else ('A', 'R', 'G', 'F', 'O')):  # 01.12.2026: Тип C убран из общих отчётов; extra — для владельца, Funded и личного
            continue
        if t in ('R', 'G', 'F', 'O', 'S', 'W', 'J') and it.get('t_exit') and int(it['t_exit']) > (cut or _cutoff_ts(d1)):
            continue                      # только закрытые к пятнице 22:00 (Рига) — открытые не считаем
        p = notify._weekly_parse(it)
        if not p:
            continue
        res.setdefault(d, {k: [] for k in KEYS})[t].append((p[0], p[1]))
    return res


def _stat(lst):
    n = len(lst); tp = sum(1 for o, _ in lst if o == 'TP'); sl = sum(1 for o, _ in lst if o == 'SL')
    return {'n': n, 'tp': tp, 'sl': sl, 'be': n - tp - sl, 'r': round(sum(r for _, r in lst), 2),
            'wr': round(tp / n * 100) if n else 0}


def _row(l, s, days, tr):
    L = {k: [x for d in days for x in tr.get(d, {}).get(k, [])] for k in KEYS}
    out = {'l': l, 's': s, 'tot': round(sum(r for k in KEYS for _, r in L[k]), 2)}
    for k in KEYS:
        out[k] = [list(x) for x in L[k]]
    return out


def _finish(data, tr):
    al = {k: [x for d in tr.values() for x in d.get(k, [])] for k in KEYS}
    for k in KEYS:
        data[k] = _stat(al[k])
    data['total'] = _stat([x for k in KEYS for x in al[k]])
    return data


def week_data(mon, fri, items, extra=False):
    tr = _trades(items, str(mon), str(fri), weekly=True, extra=extra)
    rows = []
    for i in range(5):
        d = mon + dt.timedelta(days=i)
        rows.append(_row(WD[i], d.strftime('%d.%m'), [str(d)], tr))
    data = {'small': 'WEEKLY REPORT', 'h1': 'Итоги недели', 'sec': 'По дням', 'col': 'Итог дня',
            'per': 'НЕДЕЛЯ', 'agg': False, 'rows': rows,
            'dates': f"{mon.strftime('%d.%m')} – {fri.strftime('%d.%m.%Y')}"}
    return _finish(data, tr)


def month_data(year, month, items):
    first = dt.date(year, month, 1)
    last = (dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1))
    tr = _trades(items, str(first), str(last), _cutoff_ts(str(last), 23, 59))
    rows, d, k = [], first, 1
    while d <= last:
        wk_end = min(d + dt.timedelta(days=6 - d.weekday()), last)
        days = [str(d + dt.timedelta(days=i)) for i in range((wk_end - d).days + 1)]
        if d.weekday() < 5:
            fe = min(wk_end, d + dt.timedelta(days=4 - d.weekday()))   # конец подписи — последний будний день
            lab = f"{d.strftime('%d')}\u2013{fe.strftime('%d.%m')}" if d != fe else d.strftime('%d.%m')
            rows.append(_row(f'Нед {k}', lab, days, tr)); k += 1
        d = wk_end + dt.timedelta(days=1)
    data = {'small': 'MONTHLY REPORT', 'h1': 'Итоги месяца', 'sec': 'По неделям', 'col': 'Итог недели',
            'per': 'МЕСЯЦ', 'agg': True, 'rows': rows, 'dates': f'{MONTHS[month - 1]} {year}'}
    return _finish(data, tr)


# ---------------- рендер ----------------
def _browser():
    cands = [os.environ.get('REPORT_BROWSER', '')] + [shutil.which(x) or '' for x in
             ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome')]
    cands += sorted(glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome'))
    cands += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def render(data, out_png, tpl_name='template.html'):
    """Сохраняет PNG 1080×1350. True/False."""
    br = _browser()
    if not br:
        print('report_image: браузер не найден'); return False
    tpl = open(os.path.join(ASSETS, tpl_name), encoding='utf-8').read()
    tpl = tpl.replace('{{ASSETS}}', 'file://' + ASSETS).replace('/*DATA*/null', json.dumps(data, ensure_ascii=False))
    tmp = tempfile.mkdtemp(prefix='rep_')
    try:
        html = os.path.join(tmp, 'r.html')
        open(html, 'w', encoding='utf-8').write(tpl)
        cmd = [br, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
               '--force-device-scale-factor=1', '--window-size=1080,1700', '--virtual-time-budget=3000',
               '--allow-file-access-from-files', f'--user-data-dir={tmp}/prof', f'--screenshot={out_png}',
               'file://' + html]
        subprocess.run(cmd, capture_output=True, timeout=90)
        if not (os.path.exists(out_png) and os.path.getsize(out_png) > 20000):
            print('report_image: скриншот не получен'); return False
        from PIL import Image   # окно берём с запасом по высоте и обрезаем ровно до 1080×1350
        im = Image.open(out_png).convert('RGB')
        c = Image.new('RGB', (1080, 1350), (6, 8, 12)); c.paste(im.crop((0, 0, 1080, 1350)), (0, 0)); c.save(out_png)
        return True
    except Exception as e:
        print('report_image: ошибка рендера:', e); return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------- отправка ----------------
def fit_caption(text, limit=1000):
    """Подпись к фото ≤ лимита: если длинная — убираем построчный список сделок, оставляя итоги."""
    if len(text) <= limit:
        return text
    lines = [l for l in text.split('\n') if not re.match(r'^\S+ \d\d\.\d\d \S+ \(', l)]
    t = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines))
    return t if len(t) <= limit else t[:limit - 1].rstrip() + '…'


def weekly_caption(data):
    """20.12.2026: недельная подпись — две строки, всё остальное на картинке."""
    T = data['total']; r = T['r']
    sg = '+' if r > 0.04 else '\u2212' if r < -0.04 else ''
    rs = str(round(abs(r))) if abs(abs(r) - round(abs(r))) < 0.05 else f"{abs(r):.1f}"
    return f"\U0001F4CA Итоги недели \u00b7 {data['dates']}\n{T['n']} сделок \u00b7 WR {T['wr']}% \u00b7 итог {sg}{rs}% депозита"


def send_report(text, data, name='report', caption=None, blocks=None):
    """Картинка + текст ОДНИМ сообщением. При любой неудаче — обычный текст (как раньше)."""
    if name == 'weekly':   # 20.12.2026: недельный отчёт только в личный бот «TP | Кабинет», ни в группу, ни в канал «Сигналы»
        try:
            png = os.path.join(tempfile.gettempdir(), f'{name}.png')
            if render(data, png) and notify._mirror(caption or text, png):
                return True
        except Exception as e:
            print('report_image: личное фото не ушло:', e)
        return notify._mirror(text)
    try:
        png = os.path.join(tempfile.gettempdir(), f'{name}.png')
        if render(data, png) and notify.send_telegram_photo(png, fit_caption(caption or text)):
            if name == 'monthly' and caption:     # 30.11.2026: картинка + отдельное письменное сообщение с полным отчётом
                notify.send_telegram(text, *(blocks or (None, None)))
            return True
    except Exception as e:
        print('report_image: фото не ушло:', e)
    return notify.send_telegram(text, *(blocks or (None, None)))


if __name__ == '__main__':   # python report_image.py week|month out.png  (тест рендера из state/history.json)
    import sys
    items = json.load(open(os.path.join(HERE, 'state', 'history.json'), encoding='utf-8'))
    if sys.argv[1] == 'week':
        d = dt.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else dt.date.today()
        mon = d - dt.timedelta(days=d.weekday()); data = week_data(mon, mon + dt.timedelta(days=4), items)
    else:
        y, m = (int(x) for x in sys.argv[3].split('-')); data = month_data(y, m, items)
    print(render(data, sys.argv[2]))


def maybe_send_monthly(state, riga, items, send=True, force=False):
    """Итоги месяца — 1-го числа (за прошлый месяц), картинка + текст одним сообщением.
    Срабатывает с 10:00 Рига 1-го числа (если 1-е выпало на выходной — в первый запуск с 1 по 3 число).
    Флаг state['_monthly'] защищает от повторной отправки. Возвращает True, если отправлено."""
    prev = riga.replace(day=1) - dt.timedelta(days=1)
    key = prev.strftime('%Y-%m')
    if not force:
        if riga.day > 3 or riga.hour * 60 + riga.minute < 600:
            return False
        if (state.get('_monthly') or {}).get('month') == key:
            return False
    text = notify.build_monthly(prev.year, prev.month, items)
    a_ = (items, prev.replace(day=1).strftime('%Y-%m-%d'), prev.strftime('%Y-%m-%d'), _cutoff_ts(prev.strftime('%Y-%m-%d'), 23, 59))
    blocks = (notify.kind_blocks(*a_), notify.kind_blocks(*a_, own=True))
    if send:
        send_report(text, month_data(prev.year, prev.month, items), name='monthly', caption='\n'.join(text.split('\n')[:2]), blocks=blocks)
    else:
        print('[no-send]', text, blocks)
    state['_monthly'] = {'month': key, 'sent': riga.strftime('%Y-%m-%d %H:%M')}
    return True


# ---------------- персональный недельный отчёт участника (20.12.2026) ----------------
_CO_NM = {'ftmo': 'FTMO', 'the5ers': 'The5ers', 'fundednext': 'FundedNext', 'blueguardian': 'Blue Guardian', 'fundingpips': 'FundingPips',
          'e8': 'E8', 'equityedge': 'Equity Edge', 'spiceprop': 'SpiceProp', 'topstep': 'Topstep', 'cft': 'CFT'}


def _names(accounts):
    """Подписи счетов: 'FTMO 10k'; если у человека несколько счетов одной компании, добавляется номер: 'FTMO 10k №1', 'FTMO 25k №2'."""
    base = [((a.get('broker') or 'Личный') if a['co'] == 'personal' else _CO_NM.get(a['co'], str(a['co']).title())) for a in accounts]
    cnt = {}
    for b in base:
        cnt[b] = cnt.get(b, 0) + 1
    seen = {}; out = []
    for a, b in zip(accounts, base):
        seen[b] = seen.get(b, 0) + 1
        out.append((b, f"{b} {_kfmt(a['size'])}" + (f" \u2116{seen[b]}" if cnt[b] > 1 else '')))
    return out


def _logo(co):
    """Логотип компании из web/public/logos как data-URI ('' если нет)."""
    import base64
    d = os.path.join(os.path.dirname(os.path.abspath(ASSETS)), 'web', 'public', 'logos')
    for ext, mt in (('png', 'image/png'), ('jpg', 'image/jpeg'), ('svg', 'image/svg+xml')):
        f = os.path.join(d, f"{co}.{ext}")
        if os.path.exists(f):
            return f"data:{mt};base64," + base64.b64encode(open(f, 'rb').read()).decode()
    return ''


def _kfmt(v):
    v = float(v or 0)
    return (f"{v / 1000:g}k" if v >= 1000 else f"{v:g}")


def personal_data(m, mon, fri, sig=None):
    """m — запись из /api/me/weekly: {uid, accounts:[{co,kind,phase,size,sb,broker,trades:[{d,n}]}]}. Всё в % от депозита счёта(ов)."""
    accs = []
    for a, (nm, full) in zip(m['accounts'], _names(m['accounts'])):
        tr = a['trades']; n = len(tr); tp = sum(1 for t in tr if t['n'] > 0); sl = sum(1 for t in tr if t['n'] < 0)
        kind = f"этап {2 if a.get('phase') == 2 else 1}" if a['kind'] == 'challenge' else ''   # тип счёта виден по цвету и блоку выше
        accs.append({'name': full, 'sub': kind, 'logo': _logo(a['co']), 'ab': nm[:2].upper(), 'n': n, 'tp': tp, 'sl': sl,
                     'wr': round(tp / n * 100) if n else 0, 'pct': round(sum(t['n'] for t in tr) / a['sb'] * 100, 2), 'sb': a['sb']})
    GN = {'challenge': 'Челленджи', 'funded': 'Funded', 'personal': 'Личный деп'}; GC = {'challenge': 'A', 'funded': 'G', 'personal': 'R'}
    groups = []
    for k in ('challenge', 'funded', 'personal'):
        ac = [a for a in m['accounts'] if a['kind'] == k]
        if not ac:
            continue
        tr = [t for a in ac for t in a['trades']]; n = len(tr); tp = sum(1 for t in tr if t['n'] > 0); sb = sum(a['sb'] for a in ac) or 1
        groups.append({'k': GC[k], 'name': GN[k], 'cnt': len(ac), 'n': n, 'tp': tp, 'sl': sum(1 for t in tr if t['n'] < 0),
                       'wr': round(tp / n * 100) if n else 0, 'pct': round(sum(t['n'] for t in tr) / sb * 100, 2)})
    order = {'challenge': 0, 'funded': 1, 'personal': 2}
    for a, src in zip(accs, m['accounts']):
        a['g'] = GC.get(src['kind'], 'A'); a['o'] = order.get(src['kind'], 3)
    accs.sort(key=lambda x: (x['o'], -x['n']))
    sbt = sum(a['sb'] for a in m['accounts']) or 1
    rows = []
    for i in range(5):
        d = mon + dt.timedelta(days=i); k = str(d)
        tr = [t for a in m['accounts'] for t in a['trades'] if t['d'] == k]
        rows.append({'l': WD[i], 's': d.strftime('%d.%m'), 'sg': (sig or {}).get(k, 0), 'n': len(tr), 'tp': sum(1 for t in tr if t['n'] > 0),
                     'sl': sum(1 for t in tr if t['n'] < 0), 'pct': round(sum(t['n'] for t in tr) / sbt * 100, 2)})
    n = sum(r['n'] for r in rows); tp = sum(r['tp'] for r in rows)
    tot = {'sg': sum(r['sg'] for r in rows), 'n': n, 'tp': tp, 'sl': sum(r['sl'] for r in rows), 'wr': round(tp / n * 100) if n else 0,
           'pct': round(sum(sum(t['n'] for t in a['trades']) for a in m['accounts']) / sbt * 100, 2)}
    return {'rows': rows, 'accs': accs, 'groups': groups, 'total': tot, 'dates': f"{mon.strftime('%d.%m')} \u2013 {fri.strftime('%d.%m.%Y')}"}


def check_personal(data):
    """Внутренняя сверка отчёта участника: итог, дни, типы счетов и счета должны давать одни и те же числа. Возвращает текст ошибки или ''."""
    T = data['total']
    if T['n'] != sum(r['n'] for r in data['rows']):
        return f"сделки: итог {T['n']} != по дням {sum(r['n'] for r in data['rows'])}"
    if T['n'] != sum(a['n'] for a in data['accs']):
        return f"сделки: итог {T['n']} != по счетам {sum(a['n'] for a in data['accs'])}"
    if T['n'] != sum(g['n'] for g in data['groups']):
        return f"сделки: итог {T['n']} != по типам {sum(g['n'] for g in data['groups'])}"
    sbt = sum(a['sb'] for a in data['accs']) or 1
    byacc = sum(a['pct'] * a['sb'] for a in data['accs']) / sbt
    if abs(byacc - T['pct']) > 0.06:
        return f"процент: итог {T['pct']} != по счетам {byacc:.2f}"
    if abs(sum(r['pct'] for r in data['rows']) - T['pct']) > 0.15:
        return f"процент: итог {T['pct']} != по дням {sum(r['pct'] for r in data['rows']):.2f}"
    return ''


def personal_caption(data, only=None):
    """only — буква типа ('A'/'G'/'R'): строки по счетам только этого типа (для картинок владельца)."""
    def f(x):
        sg = '+' if x > 0.04 else '\u2212' if x < -0.04 else ''
        return sg + (str(round(abs(x))) if abs(abs(x) - round(abs(x))) < 0.05 else f"{abs(x):.1f}") + '%'
    T = data['total']; G = data.get('groups') or []
    out = f"\U0001F4CA Твои итоги недели \u00b7 {data['dates']}\n"
    out += f"Общий итог: {T['n']} сделок \u00b7 WR {T['wr']}% \u00b7 {f(T['pct'])} депозита"
    if len(G) > 1:
        out += '\n' + ' \u00b7 '.join(f"{g['name']} {f(g['pct'])}" if g['n'] else f"{g['name']} без сделок" for g in G)
    for g in G:
        if only and g['k'] != only:
            continue
        ac = [a for a in data.get('accs', []) if a.get('g') == g['k']]
        if ac:
            out += f"\n{g['name']}: " + ' \u00b7 '.join(f"{a['name']} {f(a['pct'])}" if a['n'] else f"{a['name']} без сделок" for a in ac)
    return out


_SYS_T = [('GOLD5', 'F'), ('GOLD', 'G'), ('RNG', 'R'), ('ORB', 'O'), ('A', 'A'), ('C', 'C'), ('SMT', 'S'), ('WAVE', 'W'), ('JPY', 'J'), ('NOISE', 'N')]
_KIND_NM = {'challenge': 'Челленджи', 'funded': 'Funded', 'personal': 'Личный деп'}


def _sys_type(s):
    s = str(s or '')
    for k, t in _SYS_T:
        if s == k or (k == 'GOLD5' and s.startswith('GOLD5')):
            return t
    return None


def owner_kind_data(m, kind, mon, fri):
    """Полный отчёт (по системам) только по счетам одного типа владельца. % от суммарного депозита этих счетов."""
    accs = [a for a in m['accounts'] if a['kind'] == kind]
    sbt = sum(a['sb'] for a in accs) or 1
    tr = {}
    for a in accs:
        for t in a['trades']:
            ty = _sys_type(t.get('s')) or 'X'   # сделки вне систем (ручные, прочие) идут в строку «Прочее»: итог сходится с реальным результатом счёта
            pc = t['n'] / sbt * 100
            tr.setdefault(t['d'], {k: [] for k in KEYS})[ty].append(('TP' if pc > 0.005 else 'SL' if pc < -0.005 else 'BE', round(pc, 2)))
    oacc = []
    allnm = dict((id(a), x) for a, x in zip(m['accounts'], _names(m['accounts'])))
    for a in accs:
        nm, full = allnm[id(a)]
        tt = list(a['trades'])
        oacc.append({'name': full, 'logo': _logo(a['co']), 'ab': nm[:2].upper(), 'n': len(tt),
                     'usd': round(sum(t['n'] for t in tt), 2), 'bal': a.get('bal'), 'cur': a.get('cur') or 'USD',
                     'pct': round(sum(t['n'] for t in tt) / (a['sb'] or 1) * 100, 2)})
    rows = []
    for i in range(5):
        d = mon + dt.timedelta(days=i)
        rows.append(_row(WD[i], d.strftime('%d.%m'), [str(d)], tr))
    data = {'compact': True, 'accs': oacc, 'small': 'WEEKLY REPORT', 'h1': 'Итоги недели', 'sec': 'По дням', 'col': 'Итог дня', 'per': 'НЕДЕЛЯ', 'agg': False, 'rows': rows,
            'dates': f"{mon.strftime('%d.%m')} \u2013 {fri.strftime('%d.%m.%Y')}",
            'scope': f"{_KIND_NM.get(kind, kind)} \u00b7 {len(accs)} {'счёт' if len(accs) == 1 else 'счёта' if len(accs) < 5 else 'счетов'}"}
    return _finish(data, tr)


def owner_caption(pdata, kind):
    return personal_caption(pdata, {'challenge': 'A', 'funded': 'G', 'personal': 'R'}.get(kind))


def send_personal_weekly(mon, fri, items=None, dry=False, only_owner=False):
    """Участникам с привязанным ботом: их неделя по счетам из кабинета (без систем и инструментов), с числом сигналов за день.
    Владельцу: полный отчёт по системам отдельной картинкой на каждый тип своих счетов (челленджи / Funded / личный деп), тип указан вверху.
    Возвращает число картинок, ушедших владельцу."""
    import urllib.request, base64
    key = os.environ.get('PULT_KEY', '').strip(); site = os.environ.get('PULT_SITE', 'https://trading-pride-three.vercel.app')
    if not key:
        print('personal weekly: нет PULT_KEY'); return 0
    cut = notify._cut_ts(fri)
    sig, sigx = {}, {}      # сигналы за день: челлендж и Funded / личный (там ещё C, SMT, WAVE, JPY)
    try:
        for out_, ex_ in ((sig, False), (sigx, True)):
            for d, v in _trades(items or [], str(mon), str(fri), cut, weekly=True, extra=ex_).items():
                out_[d] = sum(len(x) for x in v.values())
    except Exception as e:
        print('personal weekly: сигналы не посчитаны', str(e)[:80])
    req = urllib.request.Request(f"{site}/api/me/weekly?from={mon}&to={fri}&cut={cut * 1000}&since={notify._cut_ts(fri - dt.timedelta(days=7)) * 1000}", headers={'x-pult-key': key})
    res = json.load(urllib.request.urlopen(req, timeout=40))

    def push(uid, png, cap):
        if dry:
            print('weekly dry:', uid, cap.replace('\n', ' | ')); return True
        body = json.dumps({'uid': uid, 'photo': base64.b64encode(open(png, 'rb').read()).decode(), 'caption': cap}).encode()
        r = json.load(urllib.request.urlopen(urllib.request.Request(site + '/api/me/sendphoto', body, {'Content-Type': 'application/json', 'x-pult-key': key}), timeout=40))
        print('weekly', uid, r); return bool(r.get('ok'))

    own = 0
    for m in res.get('members', []):
        if only_owner and m['uid'] != 'owner':
            continue
        try:
            png = os.path.join(tempfile.gettempdir(), f"pw_{m['uid']}.png")
            if m['uid'] == 'owner':
                for kind in ('challenge', 'funded', 'personal'):
                    if not any(a['kind'] == kind for a in m['accounts']):
                        continue
                    data = owner_kind_data(m, kind, mon, fri)
                    pd = personal_data(m, mon, fri, sigx)
                    gk = {'challenge': 'A', 'funded': 'G', 'personal': 'R'}[kind]
                    g = next((x for x in pd['groups'] if x['k'] == gk), None)
                    if not g or g['n'] != data['total']['n'] or abs(g['pct'] - data['total']['r']) > 0.1 or any(abs(o['pct'] - {x['name']: x['pct'] for x in pd['accs']}.get(o['name'], 1e9)) > 0.011 for o in data['accs']):
                        print('weekly: цифры картинки и подписи не сходятся, не отправляю', kind, g and (g['n'], g['pct']), data['total']['n'], data['total']['r'])
                        continue
                    if data['total']['n'] and render(data, png) and push('owner', png, owner_caption(pd, kind)):
                        own += 1
                continue
            data = personal_data(m, mon, fri, sigx if any(a['kind'] in ('funded', 'personal') for a in m['accounts']) else sig)
            if not data['total']['n']:
                continue
            err = check_personal(data)
            if err:
                print('weekly: отчёт участника не сходится, не отправляю', m['uid'], err); continue
            if render(data, png, 'template_personal.html'):
                push(m['uid'], png, personal_caption(data))
        except Exception as e:
            print('personal weekly: сбой', m.get('uid'), str(e)[:100])
    return own
