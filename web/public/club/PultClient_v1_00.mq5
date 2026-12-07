//+------------------------------------------------------------------+
//| PultClient v1.00 (07.12.2026)                                    |
//| Мост MT5 -> Trading Pride Club. НЕ ТОРГУЕТ, пароли не использует.|
//| Раз в минуту отправляет баланс, эквити и число позиций,          |
//| при закрытии сделки отправляет её на сервер.                     |
//| Ключ моста выдаёт бот. Ключ привязан к одному счёту.             |
//+------------------------------------------------------------------+
#property copyright "Trading Pride"
#property version   "1.00"
#property description "Отправляет баланс, эквити и закрытые сделки на сервер Trading Pride Club. Не торгует."

input string ServerUrl   = "https://CHANGE-ME.vercel.app/api/bridge"; // адрес сервера (из бота)
input string BridgeKey   = "";      // ключ моста из бота (показывается один раз)
input int    SnapshotSec = 60;      // как часто слать баланс и эквити, секунд
input int    DealsDays   = 30;      // при первом запуске отправить закрытые сделки за N дней
input bool   Verbose     = false;   // подробный журнал

#define PCL_VER "1.00"
#define PCL_BATCH 40

string   g_gv        = "";
datetime g_lastDeal  = 0;     // время последней отправленной закрытой сделки (серверное)
datetime g_lastSnap  = 0;
bool     g_dirty     = false; // в истории появилась новая сделка
datetime g_dirtyAt   = 0;
int      g_fail      = 0;
datetime g_backoff   = 0;
bool     g_urlWarned = false;
string   g_status    = "запуск";

//---------------------------------------------------------------- вспомогательные
string JEsc(const string s)
{
   string r = s;
   StringReplace(r, "\\", "\\\\");
   StringReplace(r, "\"", "\\\"");
   StringReplace(r, "\r", " ");
   StringReplace(r, "\n", " ");
   StringReplace(r, "\t", " ");
   return r;
}
string N2(const double v) { return DoubleToString(v, 2); }
int ServerOffsetSec()
{
   return (int)(MathRound((double)(TimeTradeServer() - TimeGMT()) / 900.0) * 900.0);
}

//---------------------------------------------------------------- отправка
bool Post(const string body, string &reply, int &code)
{
   char data[], res[];
   string rh;
   int n = StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8);
   if(n > 0) ArrayResize(data, n - 1);   // убрать завершающий ноль
   ResetLastError();
   code = WebRequest("POST", ServerUrl, "Content-Type: application/json\r\n", 8000, data, res, rh);
   if(code == -1)
   {
      int e = GetLastError();
      reply = "";
      if(e == 4014)
      {
         if(!g_urlWarned)
         {
            Print("PultClient: адрес сервера не разрешён. Меню Сервис > Настройки > Советники > «Разрешить WebRequest для следующих URL» и добавь: ", ServerUrl);
            g_urlWarned = true;
         }
      }
      else if(g_fail % 10 == 0)
         Print("PultClient: нет связи с сервером, ошибка ", e);
      return false;
   }
   reply = CharArrayToString(res, 0, WHOLE_ARRAY, CP_UTF8);
   return (code >= 200 && code < 300 && StringFind(reply, "\"ok\":true") >= 0);
}

void Fail(const int code)
{
   g_fail++;
   int wait = 10;
   for(int i = 1; i < g_fail && wait < 300; i++) wait *= 2;
   if(wait > 300) wait = 300;
   if(code == 401 || code == 403) { wait = 600; Print("PultClient: сервер не принял ключ (код ", code, "). Проверь BridgeKey в боте."); }
   g_backoff = TimeLocal() + wait;
   g_status = "нет связи, повтор через " + IntegerToString(wait) + " с";
}

string Head(const string type)
{
   string j = "{\"key\":\"" + JEsc(BridgeKey) + "\",\"type\":\"" + type + "\",\"v\":\"" + PCL_VER + "\"";
   j += ",\"login\":" + IntegerToString((long)AccountInfoInteger(ACCOUNT_LOGIN));
   j += ",\"server\":\"" + JEsc(AccountInfoString(ACCOUNT_SERVER)) + "\"";
   j += ",\"srv_off\":" + IntegerToString(ServerOffsetSec());
   j += ",\"t\":" + IntegerToString((long)TimeGMT());
   return j;
}

//---------------------------------------------------------------- баланс
void SendSnapshot()
{
   string j = Head("snapshot");
   j += ",\"currency\":\"" + JEsc(AccountInfoString(ACCOUNT_CURRENCY)) + "\"";
   j += ",\"balance\":" + N2(AccountInfoDouble(ACCOUNT_BALANCE));
   j += ",\"equity\":" + N2(AccountInfoDouble(ACCOUNT_EQUITY));
   j += ",\"margin_free\":" + N2(AccountInfoDouble(ACCOUNT_MARGIN_FREE));
   j += ",\"leverage\":" + IntegerToString((long)AccountInfoInteger(ACCOUNT_LEVERAGE));
   j += ",\"positions\":" + IntegerToString(PositionsTotal());
   j += ",\"orders\":" + IntegerToString(OrdersTotal());
   j += "}";
   string reply; int code;
   if(Post(j, reply, code))
   {
      g_fail = 0; g_backoff = 0;
      g_status = "связь есть, " + TimeToString(TimeLocal(), TIME_MINUTES);
      if(Verbose) Print("PultClient: баланс отправлен ", N2(AccountInfoDouble(ACCOUNT_BALANCE)));
   }
   else Fail(code);
   g_lastSnap = TimeLocal();
}

//---------------------------------------------------------------- сделки
string DealJson(const ulong t)
{
   if(!HistoryDealSelect(t)) return "";
   ulong    pid   = (ulong)HistoryDealGetInteger(t, DEAL_POSITION_ID);
   long     ty    = HistoryDealGetInteger(t, DEAL_TYPE);
   datetime tc    = (datetime)HistoryDealGetInteger(t, DEAL_TIME);
   string   sym   = HistoryDealGetString(t, DEAL_SYMBOL);
   double   vol   = HistoryDealGetDouble(t, DEAL_VOLUME);
   double   pcl   = HistoryDealGetDouble(t, DEAL_PRICE);
   double   prof  = HistoryDealGetDouble(t, DEAL_PROFIT);
   double   comm  = HistoryDealGetDouble(t, DEAL_COMMISSION);
   double   swp   = HistoryDealGetDouble(t, DEAL_SWAP);
   long     magic = HistoryDealGetInteger(t, DEAL_MAGIC);
   string   cmt   = HistoryDealGetString(t, DEAL_COMMENT);
   double   sl    = HistoryDealGetDouble(t, DEAL_SL);
   double   tp    = HistoryDealGetDouble(t, DEAL_TP);
   // направление позиции противоположно направлению закрывающей сделки
   string side = (ty == DEAL_TYPE_SELL) ? "buy" : "sell";
   double   pop = 0.0;
   datetime to  = 0;
   double   c_in = 0.0, c_sw = 0.0, c_comm = 0.0;
   if(HistorySelectByPosition(pid))
   {
      int n = HistoryDealsTotal();
      for(int i = 0; i < n; i++)
      {
         ulong d = HistoryDealGetTicket(i);
         if(d == 0) continue;
         if(HistoryDealGetInteger(d, DEAL_ENTRY) == DEAL_ENTRY_IN)
         {
            pop = HistoryDealGetDouble(d, DEAL_PRICE);
            to  = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
            if(sl == 0.0) sl = HistoryDealGetDouble(d, DEAL_SL);
            if(tp == 0.0) tp = HistoryDealGetDouble(d, DEAL_TP);
            if(cmt == "") cmt = HistoryDealGetString(d, DEAL_COMMENT);
            c_comm += HistoryDealGetDouble(d, DEAL_COMMISSION);   // комиссия за вход
            break;
         }
      }
   }
   comm += c_comm;
   string j = "{\"ticket\":" + IntegerToString((long)t);
   j += ",\"position_id\":" + IntegerToString((long)pid);
   j += ",\"symbol\":\"" + JEsc(sym) + "\"";
   j += ",\"side\":\"" + side + "\"";
   j += ",\"volume\":" + DoubleToString(vol, 2);
   j += ",\"price_open\":" + DoubleToString(pop, 5);
   j += ",\"price_close\":" + DoubleToString(pcl, 5);
   j += ",\"sl\":" + DoubleToString(sl, 5);
   j += ",\"tp\":" + DoubleToString(tp, 5);
   j += ",\"time_open\":" + IntegerToString((long)to);
   j += ",\"time_close\":" + IntegerToString((long)tc);
   j += ",\"profit\":" + N2(prof);
   j += ",\"commission\":" + N2(comm);
   j += ",\"swap\":" + N2(swp);
   j += ",\"magic\":" + IntegerToString(magic);
   j += ",\"comment\":\"" + JEsc(cmt) + "\"}";
   return j;
}

void SendDeals()
{
   datetime from = (g_lastDeal > 0) ? g_lastDeal - 1 : TimeCurrent() - (datetime)DealsDays * 86400;
   if(!HistorySelect(from, TimeCurrent() + 3600)) return;
   int total = HistoryDealsTotal();
   ulong tk[];
   int n = 0;
   for(int i = 0; i < total; i++)
   {
      ulong t = HistoryDealGetTicket(i);
      if(t == 0) continue;
      long en = HistoryDealGetInteger(t, DEAL_ENTRY);
      if(en != DEAL_ENTRY_OUT && en != DEAL_ENTRY_OUT_BY && en != DEAL_ENTRY_INOUT) continue;
      long ty = HistoryDealGetInteger(t, DEAL_TYPE);
      if(ty != DEAL_TYPE_BUY && ty != DEAL_TYPE_SELL) continue;
      ArrayResize(tk, n + 1);
      tk[n++] = t;
   }
   if(n == 0) return;
   int pos = 0;
   while(pos < n)
   {
      int cnt = MathMin(PCL_BATCH, n - pos);
      string arr = "";
      datetime mx = g_lastDeal;
      int added = 0;
      for(int k = 0; k < cnt; k++)
      {
         ulong t = tk[pos + k];
         string dj = DealJson(t);
         if(dj == "") continue;
         datetime tt = (datetime)HistoryDealGetInteger(t, DEAL_TIME);
         if(tt > mx) mx = tt;
         if(added > 0) arr += ",";
         arr += dj;
         added++;
      }
      pos += cnt;
      if(added == 0) continue;
      string j = Head("deals") + ",\"deals\":[" + arr + "]}";
      string reply; int code;
      if(!Post(j, reply, code)) { Fail(code); return; }
      g_fail = 0; g_backoff = 0;
      if(mx > g_lastDeal)
      {
         g_lastDeal = mx;
         GlobalVariableSet(g_gv, (double)g_lastDeal);
      }
      if(Verbose) Print("PultClient: отправлено сделок ", added);
   }
}

//---------------------------------------------------------------- события
int OnInit()
{
   if(StringLen(BridgeKey) < 16)
   {
      Print("PultClient: впиши ключ моста из бота в параметр BridgeKey.");
      return INIT_PARAMETERS_INCORRECT;
   }
   if(StringFind(ServerUrl, "CHANGE-ME") >= 0 || StringFind(ServerUrl, "https://") != 0)
   {
      Print("PultClient: впиши адрес сервера из бота в параметр ServerUrl.");
      return INIT_PARAMETERS_INCORRECT;
   }
   g_gv = "PCL_LASTDEAL_" + IntegerToString((long)AccountInfoInteger(ACCOUNT_LOGIN));
   if(GlobalVariableCheck(g_gv)) g_lastDeal = (datetime)(long)GlobalVariableGet(g_gv);
   EventSetTimer(5);
   g_dirty = true;
   g_dirtyAt = TimeLocal();
   Print("PultClient v", PCL_VER, " запущен. Счёт ", (long)AccountInfoInteger(ACCOUNT_LOGIN), ", сервер ", AccountInfoString(ACCOUNT_SERVER), ". Торговые команды не отправляются.");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   Comment("");
}

void OnTradeTransaction(const MqlTradeTransaction &tr, const MqlTradeRequest &rq, const MqlTradeResult &rs)
{
   if(tr.type == TRADE_TRANSACTION_DEAL_ADD)
   {
      g_dirty = true;
      g_dirtyAt = TimeLocal();
   }
}

void OnTimer()
{
   datetime now = TimeLocal();
   if(now < g_backoff) return;
   bool snapDue = (g_lastSnap == 0 || now - g_lastSnap >= SnapshotSec);
   if(snapDue) SendSnapshot();
   if(now < g_backoff) { Comment("PultClient: ", g_status); return; }
   if(g_dirty && now - g_dirtyAt >= 2)
   {
      g_dirty = false;
      SendDeals();
   }
   else if(snapDue)
   {
      SendDeals();   // страховка: подберёт сделки, пропущенные событием
   }
   Comment("PultClient v", PCL_VER, ": ", g_status);
}
