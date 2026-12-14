//+------------------------------------------------------------------+
//| CabinetSync_v1_10.mq5 — синхронизатор Кабинета Trading Pride           |
//| НЕ торгует. Раз в минуту отправляет баланс, эквити, открытые     |
//| позиции, отложенные ордера и закрытые сделки счёта (v1.10)       |
//| позиции счёта на сайт (кабинет → /api/cabinet?part=ea).          |
//| Установка: Сервис → Настройки → Советники → разрешить WebRequest |
//| для адреса сайта; повесить на любой график этого терминала.      |
//+------------------------------------------------------------------+
#property copyright "Trading Pride"
#property version   "1.10"

input string CabinetURL = "https://trading-pride-three.vercel.app/api/cabinet?part=ea"; // Адрес приёма
input string CabinetKey = "";        // Ключ (тот же, что в адресе кабинета /c/<ключ>)
input string Company    = "";        // Подпись компании (FTMO / The5ers / FundedNext), необязательно
input int    SendEverySec = 60;      // Как часто отправлять, сек
input int    HistoryDays  = 120;     // Сколько дней истории отправлять

datetime lastSend = 0;
string   lastErr  = "";

int OnInit()
{
   if(StringLen(CabinetKey) < 4) { Alert("CabinetSync: укажите Key (ключ кабинета)"); return INIT_PARAMETERS_INCORRECT; }
   EventSetTimer(MathMax(15, SendEverySec));
   SendNow();
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason) { EventKillTimer(); Comment(""); }
void OnTimer() { SendNow(); }
void OnTick()  {}

string JStr(string s)
{
   StringReplace(s, "\\", "\\\\");
   StringReplace(s, "\"", "\\\"");
   return "\"" + s + "\"";
}
string D(double v, int dg) { return DoubleToString(v, dg); }
// время сервера → UTC
long TimeTradeServerOffset() { return (long)(TimeTradeServer() - TimeGMT()); }

// Закрытые позиции: по сделкам IN/OUT одной позиции
string BuildTrades()
{
   datetime from = TimeCurrent() - (datetime)HistoryDays * 86400;
   if(!HistorySelect(from, TimeCurrent() + 86400)) return "[]";
   int n = HistoryDealsTotal();
   // собираем id позиций с выходом
   ulong posIds[]; ArrayResize(posIds, 0);
   for(int i = 0; i < n; i++)
   {
      ulong d = HistoryDealGetTicket(i);
      long en = HistoryDealGetInteger(d, DEAL_ENTRY);
      long tp = HistoryDealGetInteger(d, DEAL_TYPE);
      if(tp != DEAL_TYPE_BUY && tp != DEAL_TYPE_SELL) continue;
      if(en != DEAL_ENTRY_OUT && en != DEAL_ENTRY_OUT_BY && en != DEAL_ENTRY_INOUT) continue;
      ulong pid = (ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID);
      bool have = false;
      for(int k = 0; k < ArraySize(posIds); k++) if(posIds[k] == pid) { have = true; break; }
      if(!have) { int s = ArraySize(posIds); ArrayResize(posIds, s + 1); posIds[s] = pid; }
   }
   string out = "[";
   int cnt = 0;
   for(int p = 0; p < ArraySize(posIds); p++)
   {
      ulong pid = posIds[p];
      string sym = ""; string side = ""; double lot = 0, open = 0, close = 0, sl = 0, tpv = 0, profit = 0, comm = 0, swap = 0, outVol = 0;
      datetime to = 0, tc = 0; long magic = 0; string cmt = "";
      for(int i = 0; i < n; i++)
      {
         ulong d = HistoryDealGetTicket(i);
         if((ulong)HistoryDealGetInteger(d, DEAL_POSITION_ID) != pid) continue;
         long en = HistoryDealGetInteger(d, DEAL_ENTRY);
         long tp = HistoryDealGetInteger(d, DEAL_TYPE);
         double vol = HistoryDealGetDouble(d, DEAL_VOLUME);
         double pr  = HistoryDealGetDouble(d, DEAL_PRICE);
         datetime t = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
         profit += HistoryDealGetDouble(d, DEAL_PROFIT);
         comm   += HistoryDealGetDouble(d, DEAL_COMMISSION) + HistoryDealGetDouble(d, DEAL_FEE);
         swap   += HistoryDealGetDouble(d, DEAL_SWAP);
         if(en == DEAL_ENTRY_IN)
         {
            sym = HistoryDealGetString(d, DEAL_SYMBOL);
            side = (tp == DEAL_TYPE_BUY) ? "buy" : "sell";
            lot += vol; open = pr; if(to == 0 || t < to) to = t;
            magic = HistoryDealGetInteger(d, DEAL_MAGIC);
            cmt = HistoryDealGetString(d, DEAL_COMMENT);
            sl = HistoryDealGetDouble(d, DEAL_SL); tpv = HistoryDealGetDouble(d, DEAL_TP);
         }
         else
         {
            close = (outVol * close + vol * pr) / MathMax(outVol + vol, 1e-9); outVol += vol;
            if(t > tc) tc = t;
            if(sym == "") { sym = HistoryDealGetString(d, DEAL_SYMBOL); side = (tp == DEAL_TYPE_BUY) ? "sell" : "buy"; }
         }
      }
      // позиция ещё не закрыта целиком — пропускаем
      if(PositionSelectByTicket(pid)) continue;
      if(sym == "" || tc == 0) continue;
      int dg = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS); if(dg <= 0) dg = 5;
      if(cnt > 0) out += ",";
      out += "{\"pos\":" + JStr(IntegerToString((long)pid)) + ",\"sym\":" + JStr(sym) + ",\"side\":" + JStr(side)
           + ",\"lot\":" + D(lot, 2) + ",\"open\":" + D(open, dg) + ",\"close\":" + D(close, dg)
           + ",\"sl\":" + D(sl, dg) + ",\"tp\":" + D(tpv, dg)
           + ",\"to\":" + IntegerToString((long)to - TimeTradeServerOffset()) + ",\"tc\":" + IntegerToString((long)tc - TimeTradeServerOffset())
           + ",\"profit\":" + D(profit, 2) + ",\"comm\":" + D(comm, 2) + ",\"swap\":" + D(swap, 2)
           + ",\"magic\":" + IntegerToString(magic) + ",\"comment\":" + JStr(cmt) + "}";
      cnt++;
   }
   return out + "]";
}


string BuildOpen()
{
   string out = "[";
   int cnt = 0;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0 || !PositionSelectByTicket(tk)) continue;
      string sym = PositionGetString(POSITION_SYMBOL);
      int dg = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS); if(dg <= 0) dg = 5;
      long pt = PositionGetInteger(POSITION_TYPE);
      if(cnt > 0) out += ",";
      out += "{\"pos\":" + JStr(IntegerToString((long)PositionGetInteger(POSITION_IDENTIFIER))) + ",\"sym\":" + JStr(sym)
           + ",\"side\":" + JStr(pt == POSITION_TYPE_BUY ? "buy" : "sell")
           + ",\"lot\":" + D(PositionGetDouble(POSITION_VOLUME), 2) + ",\"open\":" + D(PositionGetDouble(POSITION_PRICE_OPEN), dg)
           + ",\"cur\":" + D(PositionGetDouble(POSITION_PRICE_CURRENT), dg)
           + ",\"sl\":" + D(PositionGetDouble(POSITION_SL), dg) + ",\"tp\":" + D(PositionGetDouble(POSITION_TP), dg)
           + ",\"to\":" + IntegerToString((long)PositionGetInteger(POSITION_TIME) - TimeTradeServerOffset())
           + ",\"profit\":" + D(PositionGetDouble(POSITION_PROFIT), 2) + ",\"swap\":" + D(PositionGetDouble(POSITION_SWAP), 2)
           + ",\"magic\":" + IntegerToString(PositionGetInteger(POSITION_MAGIC)) + ",\"comment\":" + JStr(PositionGetString(POSITION_COMMENT)) + "}";
      cnt++;
   }
   return out + "]";
}

string BuildOrders()
{
   string out = "[";
   int cnt = 0;
   for(int i = 0; i < OrdersTotal(); i++)
   {
      ulong tk = OrderGetTicket(i);
      if(tk == 0) continue;
      string sym = OrderGetString(ORDER_SYMBOL);
      int dg = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS); if(dg <= 0) dg = 5;
      long ot = OrderGetInteger(ORDER_TYPE);
      string kind = (ot == ORDER_TYPE_BUY_STOP) ? "buy stop" : (ot == ORDER_TYPE_SELL_STOP) ? "sell stop" : (ot == ORDER_TYPE_BUY_LIMIT) ? "buy limit" : (ot == ORDER_TYPE_SELL_LIMIT) ? "sell limit" : "other";
      if(cnt > 0) out += ",";
      out += "{\"pos\":" + JStr(IntegerToString((long)tk)) + ",\"sym\":" + JStr(sym) + ",\"kind\":" + JStr(kind)
           + ",\"lot\":" + D(OrderGetDouble(ORDER_VOLUME_CURRENT), 2) + ",\"price\":" + D(OrderGetDouble(ORDER_PRICE_OPEN), dg)
           + ",\"sl\":" + D(OrderGetDouble(ORDER_SL), dg) + ",\"tp\":" + D(OrderGetDouble(ORDER_TP), dg)
           + ",\"magic\":" + IntegerToString(OrderGetInteger(ORDER_MAGIC)) + "}";
      cnt++;
   }
   return out + "]";
}

void SendNow()
{
   string body = "{\"login\":" + JStr(IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)))
               + ",\"server\":" + JStr(AccountInfoString(ACCOUNT_SERVER))
               + ",\"company\":" + JStr(Company)
               + ",\"currency\":" + JStr(AccountInfoString(ACCOUNT_CURRENCY))
               + ",\"balance\":" + D(AccountInfoDouble(ACCOUNT_BALANCE), 2)
               + ",\"equity\":" + D(AccountInfoDouble(ACCOUNT_EQUITY), 2)
               + ",\"ver\":110"
               + ",\"open\":" + BuildOpen()
               + ",\"orders\":" + BuildOrders()
               + ",\"trades\":" + BuildTrades() + "}";
   char data[]; char res[]; string rh;
   StringToCharArray(body, data, 0, StringLen(body), CP_UTF8);
   string hdr = "Content-Type: application/json\r\nx-pult-key: " + CabinetKey + "\r\n";
   ResetLastError();
   int code = WebRequest("POST", CabinetURL, hdr, 15000, data, res, rh);
   if(code == 200)
   {
      lastSend = TimeLocal(); lastErr = "";
      Comment("Кабинет v1.10: синхронизировано " + TimeToString(lastSend, TIME_MINUTES) + " · счёт " + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)));
   }
   else
   {
      lastErr = "код " + IntegerToString(code) + ", ошибка " + IntegerToString(GetLastError());
      Comment("Кабинет: НЕ отправлено (" + lastErr + "). Добавьте адрес сайта в Сервис → Настройки → Советники → WebRequest.");
   }
}
