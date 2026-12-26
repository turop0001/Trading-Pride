// Справочник компаний (сверено 07.12.2026, см. company_rules.json в проекте). daily/max в % от начального капитала.
// ask: true — число зависит от выбора при покупке, бот спросит у участника.
const FIRMS = {
  ftmo: { name: 'FTMO', kind: 'prop', programs: {
    '2step_p1': { name: '2-Step, фаза 1 (Challenge)', daily: 5, max: 10, type: 'static' },
    '2step_p2': { name: '2-Step, фаза 2 (Verification)', daily: 5, max: 10, type: 'static' },
    '2step_funded': { name: '2-Step, FTMO Account (funded)', daily: 5, max: 10, type: 'static' },
    '1step': { name: '1-Step Challenge', daily: 3, max: 10, type: 'eod_trailing' } } },
  the5ers: { name: 'The5ers', kind: 'prop', warn: true, programs: {
    high_stakes: { name: 'High Stakes (2 шага)', daily: 5, max: 10, type: 'static' },
    hyper_growth: { name: 'Hyper Growth (1 шаг)', daily: 3, max: 6, type: 'static' },
    pro_growth: { name: 'Pro Growth (1 шаг)', daily: 3, max: 6, type: 'static' },
    bootcamp: { name: 'Bootcamp', ask: true, max: 5, type: 'static' } } },
  fundingpips: { name: 'Funding Pips', kind: 'prop', warn: true, programs: {
    '1step_flex': { name: '1 Step Flex', ask: true, max: 12, type: 'static' },
    '2step_std': { name: '2 Step Standard', ask: true, max: 10, type: 'static' },
    '2step_pro': { name: '2 Step Pro', daily: 3, max: 6, type: 'static' },
    '2step_flex': { name: '2 Step Flex', daily: 4, max: 12, type: 'static' },
    zero: { name: 'Zero', daily: 3, max: 5, type: 'trailing' } } },
  fundednext: { name: 'FundedNext', kind: 'prop', warn: true, programs: {
    stellar_1: { name: 'Stellar 1-Step', daily: 3, max: 6, type: 'static' },
    stellar_2: { name: 'Stellar 2-Step', daily: 5, max: 10, type: 'static' },
    stellar_lite: { name: 'Stellar Lite', daily: 4, max: 8, type: 'static' },
    stellar_instant: { name: 'Stellar Instant', ask: true, max: 6, type: 'trailing' } } },
  other_prop: { name: 'Другая проп-компания', kind: 'prop', programs: { custom: { name: 'Свои лимиты', ask: true, askMax: true, type: 'static' } } },
  tickmill: { name: 'Tickmill (личный)', kind: 'personal', programs: {} },
  fxpro: { name: 'FxPro (личный)', kind: 'personal', programs: {} },
};

// Пороги защиты. Для FTMO 10%/5% дают ровно 3 / 8.5 / 5 / 2 / 3 (набор ORB11). Для лимитов 6% и меньше пороги предварительные.
function buildGuard(kind, daily, max) {
  const r2 = (x) => Math.round(x * 100) / 100;
  if (kind === 'personal') return { day_stop_pct: null, total_stop_pct: null, pause_pct: null, resume_pct: null, dd_thresh_pct: 4, dd_mult: 0.7, preliminary: false };
  return {
    day_stop_pct: daily ? r2(0.6 * daily) : null,
    total_stop_pct: r2(0.85 * max),
    pause_pct: r2(0.5 * max),
    resume_pct: r2(0.2 * max),
    dd_thresh_pct: r2(0.3 * max),
    dd_mult: 0.5,
    preliminary: !(max >= 10),
  };
}

const MAGIC = { 770083: 'A', 770082: 'C', 770077: 'C', 771001: 'RNG', 26112602: 'GOLD', 26120501: 'ORB', 26122330: 'SMT', 26122320: 'WAVE', 26122501: 'JPY', 26122311: 'NOISE' };
const moduleOf = (magic) => MAGIC[Number(magic)] || (Number(magic) === 0 ? 'manual' : 'other');

module.exports = { FIRMS, buildGuard, moduleOf };
