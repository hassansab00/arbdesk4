// FreezeLedger (freeze-ledger-v2 from 20 Dec; v1's record stays readable): the page's projection of the private paper ledger. Pure, so the route test
// can check it. Every figure on a card is a stored figure: cost with fees, shares, payout if it wins, loss if
// it does not. The one derived figure, the conservative expectation, is shares x p_conservative - cost, using
// the probability frozen on the decision (fl-cal-v1, a candidate whose promotion is blocked). Nothing here
// substitutes a midpoint, a later quote or 1 minus YES.
export const FREEZE_LEDGER_POLICY = 'freeze-ledger-v2';
// Newest first. v1 (fl-cal-v1, the city's hit rate at any price) made its last decision on 20 Dec; its
// open entries still settle. v2 (fl-cal-v2) counts only earlier calls the market priced alike.
export const FREEZE_LEDGER_POLICIES = ['freeze-ledger-v2', 'freeze-ledger-v1'] as const;
export type FlPolicy = typeof FREEZE_LEDGER_POLICIES[number];
export function policyParam(params: URLSearchParams): FlPolicy | { error: string } {
  const asked = params.get('policy') ?? FREEZE_LEDGER_POLICY;
  return (FREEZE_LEDGER_POLICIES as readonly string[]).includes(asked) ? asked as FlPolicy
    : { error: `policy must be one of ${FREEZE_LEDGER_POLICIES.join(', ')}.` };
}
export const FREEZE_LEDGER_STATUSES = ['Qualified', 'Fallback', 'Unpriced', 'Blocked'] as const;
export type FlStatus = typeof FREEZE_LEDGER_STATUSES[number];
type Num = number | string | null | undefined;

export interface FlDecision {
  decision_id: string; city_key: string; target_date: string; station: string | null; freeze_at: string;
  decided_at: string; status: FlStatus; reason: string; model: string | null; bucket: string | null;
  side: 'YES' | 'NO' | null; edge: Num; edge_yes: Num; edge_no: Num; calibration_version: string | null;
  calibration_promoted: boolean | null; observation_note: string | null;
  selection?: Record<string, unknown> | null; calibration?: Record<string, unknown> | null;
  quotes?: Record<string, unknown> | null;
}
export interface FlBookRow {
  entry_id: string; ledger: 'qualified' | 'fallback'; city_key: string; target_date: string; slot: number;
  side: 'YES' | 'NO'; bucket: string | null; station: string | null; model: string | null; reason: string;
  p_conservative: Num; stake: Num; shares: Num; cost: Num; fee: Num; cost_per_share: Num; payout_if_win: Num;
  profit_if_win: Num; loss_if_lose: Num; edge: Num; entered_at: string; freeze_at: string;
  payout_per_share: Num; pnl: Num; settled_at: string | null; state: 'open' | 'won' | 'lost';
  calibration_version: string | null; calibration_promoted: boolean | null;
}
export interface FlBalance { ledger: string; bankroll_start: Num; realized_pnl: Num; open_cost: Num; available: Num;
  entries: number; won: number; lost: number; open: number }
export interface FlReport { kind: string; report_date: string; trade_date: string; built_at: string; payload_sha256: string }
export interface FlAccuracy { win: string; split: string; n: number; hits: number; [k: string]: unknown }

export interface FlCard {
  entryId: string; ledger: 'qualified' | 'fallback'; city: string; station: string | null; slot: number;
  side: 'YES' | 'NO'; bucket: string | null; model: string | null; reason: string; state: 'open' | 'won' | 'lost';
  stake: number; shares: number; cost: number; fee: number; costPerShare: number; pConservative: number | null;
  edge: number; profitIfWin: number; lossIfLose: number; conservativeExpectation: number | null;
  pnl: number | null; enteredAt: string; freezeAt: string; settledAt: string | null; calibration: string;
}
export interface FlDay {
  date: string; cards: FlCard[]; decisions: FlDecision[]; counts: Record<FlStatus, number>;
  spent: number; potentialProfit: number; potentialLoss: number; realized: number; open: number; recorded: boolean;
}
export interface FlView {
  policy: string; from: string; to: string; days: FlDay[]; balances: FlBalance[]; reports: FlReport[];
  accuracy: FlAccuracy[]; promoted: boolean; capturedAt: string; truncated?: boolean;
}

const n = (v: Num): number | null => {
  if (v === null || v === undefined || v === '') return null;
  const x = typeof v === 'number' ? v : Number(v);
  return Number.isFinite(x) ? x : null;
};
const req = (v: Num): number => n(v) ?? 0;
const cents = (v: number) => Math.round(v * 100) / 100;

export function card(row: FlBookRow): FlCard {
  const shares = req(row.shares), cost = req(row.cost), p = n(row.p_conservative);
  return {
    entryId: row.entry_id, ledger: row.ledger, city: row.city_key, station: row.station, slot: row.slot,
    side: row.side, bucket: row.bucket, model: row.model, reason: row.reason, state: row.state,
    stake: req(row.stake), shares, cost, fee: req(row.fee), costPerShare: req(row.cost_per_share), pConservative: p,
    edge: req(row.edge), profitIfWin: req(row.profit_if_win), lossIfLose: req(row.loss_if_lose),
    conservativeExpectation: p === null ? null : cents(shares * p - cost), pnl: n(row.pnl),
    enteredAt: row.entered_at, freezeAt: row.freeze_at, settledAt: row.settled_at,
    calibration: `${row.calibration_version ?? 'unknown'}${row.calibration_promoted ? '' : ' (candidate, not promoted)'}`,
  };
}

/** Every trade date from `from` to `to`, newest first, including dates with no rows at all. */
export function dateRange(from: string, to: string): string[] {
  const out: string[] = [];
  for (let t = Date.parse(to + 'T00:00:00Z'); t >= Date.parse(from + 'T00:00:00Z'); t -= 86400000)
    out.push(new Date(t).toISOString().slice(0, 10));
  return out;
}

export function projectFreezeLedger(input: {
  from: string; to: string; decisions: FlDecision[]; book: FlBookRow[]; balances: FlBalance[];
  reports: FlReport[]; accuracy: FlAccuracy[]; capturedAt: string; policy?: FlPolicy;
}): FlView {
  const days = dateRange(input.from, input.to).map((date): FlDay => {
    const decisions = input.decisions.filter(d => d.target_date === date)
      .sort((a, b) => (FREEZE_LEDGER_STATUSES.indexOf(a.status) - FREEZE_LEDGER_STATUSES.indexOf(b.status)) || a.city_key.localeCompare(b.city_key));
    const cards = input.book.filter(e => e.target_date === date).map(card)
      .sort((a, b) => a.ledger.localeCompare(b.ledger) * -1 || a.slot - b.slot);
    const counts = Object.fromEntries(FREEZE_LEDGER_STATUSES.map(s => [s, decisions.filter(d => d.status === s).length])) as Record<FlStatus, number>;
    const open = cards.filter(c => c.state === 'open');
    return {
      date, cards, decisions, counts,
      spent: cents(cards.reduce((s, c) => s + c.cost, 0)),
      potentialProfit: cents(open.reduce((s, c) => s + c.profitIfWin, 0)),
      potentialLoss: cents(open.reduce((s, c) => s + c.lossIfLose, 0)),
      realized: cents(cards.reduce((s, c) => s + (c.pnl ?? 0), 0)),
      open: open.length, recorded: decisions.length > 0,
    };
  });
  return {
    policy: input.policy ?? FREEZE_LEDGER_POLICY, from: input.from, to: input.to, days,
    balances: input.balances, reports: input.reports, accuracy: input.accuracy,
    promoted: input.book.some(e => e.calibration_promoted === true) || input.decisions.some(d => d.calibration_promoted === true),
    capturedAt: input.capturedAt,
  };
}

const ISO = /^\d{4}-\d{2}-\d{2}$/;
/** The trade-date window a request asks for: `days` (1-60, default 14) ending at `to` (default tomorrow, UTC). */
export function window(params: URLSearchParams, now: Date): { from: string; to: string } | { error: string } {
  const daysText = params.get('days'), toText = params.get('to');
  const days = daysText === null ? 14 : Number(daysText);
  if (!Number.isInteger(days) || days < 1 || days > 60) return { error: 'days must be a whole number from 1 to 60.' };
  const tomorrow = new Date(now.getTime() + 86400000).toISOString().slice(0, 10);
  const to = toText ?? tomorrow;
  if (!ISO.test(to) || Number.isNaN(Date.parse(to + 'T00:00:00Z'))) return { error: 'to must be a date (YYYY-MM-DD).' };
  const from = new Date(Date.parse(to + 'T00:00:00Z') - (days - 1) * 86400000).toISOString().slice(0, 10);
  return { from, to };
}
