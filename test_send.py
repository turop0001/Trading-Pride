#!/usr/bin/env python3
"""Разовый тест: образцы Telegram-сообщений (Тип A, RNG, GOLD) без лотов и без $ — уровни, R и % риска.
Не трогает production pult_tick.py."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from notify import send_telegram

msgs = [
"🧪 ТЕСТ (образец)\n\n🅰️ ТИП A · ВХОД\n🟢 EURUSD · ▲ LONG\n\n📍 Вход  1.08950\n🛑 Стоп  1.08790\n🎯 Тейк  нет · лесенка: на +2R стоп в БУ, дальше каждые +2R подтяжка\n\n⚠️ Риск 1R",
"🧪 ТЕСТ (образец)\n\n📏 RNG · ВХОД\n🟢 US500 · ▲ LONG\n\n📍 Вход  7250.50\n🛑 Стоп  7230.00\n🎯 Тейк  нет · лесенка 2/2: на +2R стоп в БУ, дальше каждые +2R\n\n⚠️ Риск 1R",
"🧪 ТЕСТ (образец)\n\n🥇 GOLD · ОРДЕРА НА H3\n🟢 BUY STOP   4148.71\n🔴 SELL STOP  3426.81\n\n🛑 Стоп 20 · 🎯 Тейк 60 (цена золота)\n📐 +3R / −1R\n\n⚠️ Риск 1R · второй ордер отменяется при срабатывании первого",
]
for m in msgs:
    print('SENT:', send_telegram(m))
