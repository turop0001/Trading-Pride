#!/usr/bin/env python3
"""Повторная отправка недельного отчёта за последнюю завершённую неделю: картинка + подпись из двух строк.
Состояние (_weekly) не трогает. Запуск: workflow «Resend weekly report» (вручную)."""
import sys, os, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_check as lc
import notify, report_image as ri

riga, _ = lc.riga_now()
d = riga.date()
mon = d - dt.timedelta(days=d.weekday()) if d.weekday() >= 4 else d - dt.timedelta(days=d.weekday() + 7)
fri = mon + dt.timedelta(days=4)
items = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state', 'history.json'), encoding='utf-8'))
items = ri.all_items(items)
text = notify.build_weekly(mon, fri, items)
_w = os.environ.get('WEEKLY_DRY', '0').strip().lower()
dry = _w == '1'
only_owner = _w == 'owner'   # в поле dry вписать owner: отправить только владельцу, участникам не слать
n = ri.send_personal_weekly(mon, fri, items, dry=dry, only_owner=only_owner)
print('отправлено владельцу по типам счетов:', n)
if not n and not dry:
    ri.send_report(text, ri.week_data(mon, fri, items), 'weekly', caption=ri.weekly_caption(ri.week_data(mon, fri, items)))
