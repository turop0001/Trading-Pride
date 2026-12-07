// Режим защиты счёта по данным моста. Режимы: normal | reduced | paused | day_stop | stopped.
// Логика повторяет советник: пауза A/C/RNG при просадке от старта на pause_pct (возврат при pause_pct - resume_pct),
// риск x dd_mult при просадке от пика на dd_thresh_pct, дневной и общий стоп по счёту целиком. ORB и золото паузой не затрагиваются.
function evaluate(acc, st, snap, srvOffSec) {
  const g = acc.guard || {};
  const init = Number(acc.initial_balance);
  const bal = Number(snap.balance), eq = Number(snap.equity);
  const nowSrv = new Date(Date.now() + (srvOffSec || 0) * 1000).toISOString().slice(0, 10);
  const prev = st || {};
  let peak = Math.max(Number(prev.peak_balance || init), bal);
  let dayStart = prev.day_start_balance != null ? Number(prev.day_start_balance) : bal;
  let dayKey = prev.day_start_ts ? new Date(new Date(prev.day_start_ts).getTime() + (srvOffSec || 0) * 1000).toISOString().slice(0, 10) : null;
  if (dayKey !== nowSrv) { dayStart = bal; }
  const low = Math.min(bal, eq);
  const belowStart = Math.max(0, (init - low) / init * 100);
  const dd = Math.max(0, (peak - bal) / peak * 100);
  const dayLoss = Math.max(0, (dayStart - eq) / init * 100);
  const wasPaused = prev.mode === 'paused';
  let mode = 'normal', mult = 1.0, reason = null;
  if (g.dd_thresh_pct != null && dd >= g.dd_thresh_pct) { mode = 'reduced'; mult = Number(g.dd_mult || 0.5); reason = `просадка от пика ${dd.toFixed(1)}%`; }
  if (g.pause_pct != null) {
    const resumeAt = g.pause_pct - (g.resume_pct || 0);
    if (belowStart >= g.pause_pct || (wasPaused && belowStart > resumeAt)) { mode = 'paused'; reason = `ниже старта на ${belowStart.toFixed(1)}%`; }
  }
  if (g.day_stop_pct != null && dayLoss >= g.day_stop_pct) { mode = 'day_stop'; reason = `дневной убыток ${dayLoss.toFixed(1)}%`; }
  if (prev.mode === 'day_stop' && dayKey === nowSrv && g.day_stop_pct != null && mode !== 'stopped') { mode = 'day_stop'; mult = 1.0; reason = reason || 'дневной стоп действует до конца дня'; }
  if (g.total_stop_pct != null && belowStart >= g.total_stop_pct) { mode = 'stopped'; reason = `ниже старта на ${belowStart.toFixed(1)}%`; }
  if (prev.mode === 'stopped' && mode !== 'stopped' && belowStart >= (g.total_stop_pct || 100) - 0.3) mode = 'stopped';
  return {
    peak_balance: peak, day_start_balance: dayStart,
    day_start_ts: dayKey !== nowSrv ? new Date().toISOString() : prev.day_start_ts,
    mode, risk_mult: mult, below_start_pct: Number(belowStart.toFixed(2)), drawdown_pct: Number(dd.toFixed(2)), day_loss_pct: Number(dayLoss.toFixed(2)),
    reason, updated_at: new Date().toISOString(),
  };
}

const MODE_TEXT = {
  normal: '🟢 Обычный режим, риск 100%.',
  reduced: '🟡 Риск понижен: новые входы по половинному риску.',
  paused: '🟠 Пауза: новые A, C и RNG не открывать. ORB и золото работают.',
  day_stop: '🔴 Дневной стоп: на сегодня новых входов нет.',
  stopped: '⛔ Общий стоп: новые входы не открывать, счёт под защитой.',
};
const NOTE = { normal: 'возобновление', reduced: 'понижение риска', paused: 'пауза', day_stop: 'дневной стоп', stopped: 'общий стоп' };

module.exports = { evaluate, MODE_TEXT, NOTE };
