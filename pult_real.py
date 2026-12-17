"""Реальные сделки ORB со счёта (feed/cabinet_ea.json). 17.12.2026: итог ORB в сообщениях и отчёте дня берётся из реальной сделки советника
(там свой вход, свой стоп и своя цена закрытия), а расчёт Пульта по свечам остаётся только когда реальной сделки нет."""
import json, os, urllib.request, datetime as _d, zoneinfo
import live_check as lc

_CACHE = {}
_CANON = {'US100': 'NAS100', 'NAS100': 'NAS100', 'USTEC': 'NAS100', 'DAX40': 'GER40', 'GER40': 'GER40'}
def _c(x):
    x = str(x).upper().split('.')[0]
    return _CANON.get(x)


_LOGINS = ('540345427', '27024234', '540359043', '27029563')   # сначала основной счёт челленджа


def _feed():
    if 'd' not in _CACHE:
        h = {'Accept': 'application/vnd.github.raw', 'User-Agent': 'pult'}
        tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
        if tok: h['Authorization'] = f'Bearer {tok}'
        _CACHE['d'] = json.load(urllib.request.urlopen(urllib.request.Request(lc.FEED_URL.format('cabinet_ea'), headers=h), timeout=20))
    return _CACHE['d']


def _kind(r):
    """Причина выхода по результату в R: стоп около −1R, тейк около +4R, иначе закрытие в конце сессии."""
    return 'SL' if r <= -0.85 else ('TP' if r >= 3.7 else 'Сессия')


def real_orb_trade(ystr, sym):
    """Закрытая реальная сделка ORB по инструменту за день ystr (YYYY-MM-DD, Europe/Riga) или None.
    Возвращает {'r', 'res', 'exit', 't_exit', 'side'}."""
    try:
        tz = zoneinfo.ZoneInfo('Europe/Riga')
        by = (_feed() or {}).get('byLogin') or {}
        for login in _LOGINS:
            for t in (by.get(login) or {}).get('trades') or []:
                if not (t.get('magic') == 26120501 or str(t.get('comment', '')).upper().startswith('ORB')): continue
                if _c(t.get('sym', '')) is None or _c(t.get('sym', '')) != _c(sym): continue
                if _d.datetime.fromtimestamp(int(t['tc']), tz).strftime('%Y-%m-%d') != ystr: continue
                risk = abs(float(t['open']) - float(t['sl']))
                if risk <= 0: continue
                sg = 1 if t['side'] == 'buy' else -1
                r = round(sg * (float(t['close']) - float(t['open'])) / risk, 2)
                return {'r': r, 'res': _kind(r), 'exit': float(t['close']), 't_exit': int(t['tc']), 'side': 'long' if sg > 0 else 'short'}
    except Exception as e:
        print('real orb failed:', e)
    return None


def apply_real(sym, closed):
    """Копия закрытой модельной сделки ORB, где результат, причина и цена выхода заменены реальными. Нет реальной сделки: возвращает как есть."""
    try:
        tz = zoneinfo.ZoneInfo('Europe/Riga')
        ystr = _d.datetime.fromtimestamp(int(closed['t_exit']), tz).strftime('%Y-%m-%d')
        rt = real_orb_trade(ystr, sym)
        if rt:
            return dict(closed, r=rt['r'], res=rt['res'], exit=rt['exit'], t_exit=rt['t_exit'])
    except Exception as e:
        print('apply_real failed:', e)
    return closed
