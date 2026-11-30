#!/usr/bin/env python3
"""Образцы сообщений золота и RNG — только в ТЕСТОВЫЙ чат (TG_TEST_CHAT_ID). Рабочий канал не трогает.
Запуск: workflow rg-preview.yml (вручную). Цифры — примерные, на сообщении пометка ТЕСТ."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import notify_rg as N
import pult_rg as R
from notify import send_telegram

# по решению владельца образцы идут туда же, где сообщения типов A и C (TG_CHAT_ID/TG_THREAD_ID); TG_TEST_CHAT_ID — если нужен другой чат
chat = os.environ.get('TG_TEST_CHAT_ID', '').strip()
if chat:
    os.environ['TG_CHAT_ID'] = chat
    os.environ.pop('TG_THREAD_ID', None)
t = int(time.time())
gl = {'10000': 0.01, '25000': 0.04, '50000': 0.09, '100000': 0.18}
pos = dict(side='short', entry=3426.49, sl=3446.49, tp=3366.49, t=t)
rp = dict(side='long', entry=7250.5, sl=7230.0, sl0=7230.0, R=20.5, t=t, steps=0)
rp['lots'] = {str(d): R.rng_lots(d, rp['entry'], rp['sl0']) for d in R.DEPOSITS}
rp['lots_funded'] = {str(d): R.rng_lots(d, rp['entry'], rp['sl0'], R.RNG['RISK_PCT_FUNDED']) for d in R.DEPOSITS}
msgs = [
    N.gold_near(t, 'sell', 3426.49, 3440.1, 3446.49, 3366.49, 13.6, gl),
    N.gold_entry(pos, gl),
    N.gold_exit(dict(pos, res='TP', exit=3366.49, t_exit=t + 9000, r=3.0)),
    N.gold_exit(dict(pos, res='SL', exit=3446.49, t_exit=t + 900, r=-1.0)),
    N.rng_zone('US500', dict(top=7245.68, bot=7238.38, t_new=t, t_end=t + 48 * 3600)),
    N.rng_entry('US500', rp),
    N.rng_ladder('US500', dict(rp, t_now=t + 7200), rp['entry'], 1),
    N.rng_ladder('US500', dict(rp, t_now=t + 14400), rp['entry'] + 2 * rp['R'], 2),
    N.rng_exit('US500', dict(res='ЛЕСЕНКА', exit=7291.5, t_exit=t + 20000, r=2.0)),
    N.rng_exit('US500', dict(res='SL', exit=7230.0, t_exit=t + 900, r=-1.0)),
]
for m in msgs:
    send_telegram('ТЕСТ (образец)\n\n' + m); time.sleep(1.2)
print('отправлено образцов:', len(msgs))
