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
  band_id?: string | null;
  bar?: { version: string; side: 'YES' | 'NO'; p: Num; edge: Num } | null;   // detail.market_bar
  batch?: string | null;                 // detail.decided_at: the batch instant the run judged every quote at
}
export interface FlResolution { band_id: string; resolution_state: string | null; winning_token: string | null }
// SECONDARY AND TERTIARY PICKS (Hassan, 23 Dec: "alow freeze ledger to make secodnary and tertiary"). Cities that
// passed every check with an edge of at least 6c and took no ledger slot, in the order they qualified (batch,
// then edge, then city). A later batch can only come after, so a pick never changes rank. Read from the stored
// decisions; they draw on neither ledger's cash.
export const FIRST_EXTRA_TARGET = '2026-12-24';
export const EXTRA_EDGE_MIN = 0.06;
// From trade date 27 Dec the daily pick and these two use scripts/market_bar.py: a side at least 75% likely from
// today's market price, at 90c or less. From 31 Dec these two use scripts/freeze_ledger/agreement.py: YES, where our
// model and the market name the same temperature at 65c to 75c (the daily pick too, on 31 Dec alone). Python records which side cleared; the page never works it out again.
export const FIRST_BAR_TARGET = '2026-12-27';
/** The side a secondary or tertiary pick would take in this city, with its edge and order, or null. */
export function extraSide(d: FlDecision): { side: 'YES' | 'NO'; edge: number; p: number | null } | null {
  if (d.status === 'Unpriced' || d.target_date < FIRST_EXTRA_TARGET) return null;
  if (d.target_date >= FIRST_BAR_TARGET) return d.bar ? { side: d.bar.side, edge: req(d.bar.edge), p: req(d.bar.p) } : null;
  return d.side && req(d.edge) >= EXTRA_EDGE_MIN ? { side: d.side, edge: req(d.edge), p: null } : null;
}
export interface FlExtra {
  rank: 'secondary' | 'tertiary'; city: string; station: string | null; side: 'YES' | 'NO'; bucket: string | null;
  edge: number; cost: number; shares: number; profitIfWin: number; lossIfLose: number; qualifiedAt: string;
  chance: number | null;                 // P(win) from today's market price, from 27 Dec
  state: 'open' | 'won' | 'lost';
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
  extras: FlExtra[]; mainEntryId: string | null;
}
// THE NIGHT PICK (freeze-ledger-night-v1, Hassan 24 Dec): one YES a night, chosen between 20:00 and 22:00 UTC from
// every city locked by then. Its own record: it draws on neither ledger's cash.
export const NIGHT_POLICY = 'freeze-ledger-night-v1';
export interface FlNightRow {
  pick_id: string; target_date: string; city_key: string; station: string | null; bucket: string | null; side: 'YES';
  model_prob: Num; market_prob: Num; best_ask: Num; shares: Num; cost: Num; picked_at: string;
  state: 'open' | 'won' | 'lost'; pnl: Num; settled_at: string | null;
  detail: { compared?: number; candidates?: number } | null;
}
export interface FlNightPick {
  id: string; date: string; city: string; station: string | null; bucket: string | null; marketProb: number;
  ask: number; shares: number; cost: number; profitIfWin: number; pickedAt: string; compared: number | null;
  candidates: number | null; state: 'open' | 'won' | 'lost'; pnl: number | null;
}
export interface FlNight { picks: FlNightPick[]; won: number; lost: number; open: number; realized: number }
export function nightView(rows: FlNightRow[]): FlNight {
  const picks = rows.map((r): FlNightPick => ({
    id: r.pick_id, date: r.target_date, city: r.city_key, station: r.station, bucket: r.bucket,
    marketProb: req(r.market_prob), ask: req(r.best_ask), shares: req(r.shares), cost: req(r.cost),
    profitIfWin: cents(req(r.shares) - req(r.cost)), pickedAt: r.picked_at, compared: r.detail?.compared ?? null,
    candidates: r.detail?.candidates ?? null, state: r.state, pnl: n(r.pnl),
  })).sort((a, b) => b.date.localeCompare(a.date));
  const count = (s: FlNightPick['state']) => picks.filter(p => p.state === s).length;
  return { picks, won: count('won'), lost: count('lost'), open: count('open'),
    realized: cents(picks.reduce((s, p) => s + (p.pnl ?? 0), 0)) };
}

// REPLACEMENT PICKS (pick-replacement-v1, Hassan 28 Dec): one extra paper pick for an open pick that fell under a 20%
// live chance. Its own record: the fallen pick keeps its card and its result.
export const REPLACEMENT_POLICY = 'pick-replacement-v1';
export interface FlReplacementRow {
  pick_id: string; target_date: string; for_city: string; for_side: 'YES' | 'NO'; for_bucket: string | null;
  for_strategies: string[]; for_chance: Num; city_key: string; station: string | null; bucket: string | null;
  side: 'YES' | 'NO'; win_chance: Num; best_ask: Num; shares: Num; cost: Num; picked_at: string;
  state: 'open' | 'won' | 'lost'; pnl: Num;
}
export interface FlReplacement {
  id: string; date: string; city: string; station: string | null; bucket: string | null; side: 'YES' | 'NO';
  chance: number; ask: number; shares: number; cost: number; profitIfWin: number; pickedAt: string;
  state: 'open' | 'won' | 'lost'; pnl: number | null;
  lost: { city: string; side: 'YES' | 'NO'; bucket: string | null; chance: number; strategies: string[] };
}
export interface FlReplacements { picks: FlReplacement[]; won: number; lost: number; open: number; realized: number }
export function replacementView(rows: FlReplacementRow[]): FlReplacements {
  const picks = rows.map((r): FlReplacement => ({
    id: r.pick_id, date: r.target_date, city: r.city_key, station: r.station, bucket: r.bucket, side: r.side,
    chance: req(r.win_chance), ask: req(r.best_ask), shares: req(r.shares), cost: req(r.cost),
    profitIfWin: cents(req(r.shares) - req(r.cost)), pickedAt: r.picked_at, state: r.state, pnl: n(r.pnl),
    lost: { city: r.for_city, side: r.for_side, bucket: r.for_bucket, chance: req(r.for_chance), strategies: r.for_strategies },
  })).sort((a, b) => b.date.localeCompare(a.date) || b.pickedAt.localeCompare(a.pickedAt));
  const count = (s: FlReplacement['state']) => picks.filter(p => p.state === s).length;
  return { picks, won: count('won'), lost: count('lost'), open: count('open'),
    realized: cents(picks.reduce((s, p) => s + (p.pnl ?? 0), 0)) };
}

// SmartPicks (one-method-v1), the one daily method: its own list, YES or NO, beside the others.
export const ONE_METHOD_POLICY = 'one-method-v1';
export interface FlOneRow {
  pick_id: string; target_date: string; city_key: string; station: string | null; bucket: string | null; side: 'YES' | 'NO';
  tier: 'strong' | 'extra'; win_chance: Num; market_prob: Num; model_prob: Num; best_ask: Num; shares: Num; cost: Num; picked_at: string;
  state: 'open' | 'won' | 'lost'; pnl: Num; detail?: { double_confirmed?: boolean } | null;
}
export interface FlOnePick {
  id: string; date: string; city: string; station: string | null; bucket: string | null; side: 'YES' | 'NO';
  tier: 'strong' | 'extra'; chance: number; market: number; model: number; ask: number; shares: number; cost: number; profitIfWin: number;
  pickedAt: string; state: 'open' | 'won' | 'lost'; pnl: number | null;
  double: boolean;                       // a strong NO that also clears the market-price rule; a mark, not a list
}
export interface FlOneRecord { won: number; lost: number; open: number; realized: number }
export interface FlOne { picks: FlOnePick[]; strong: FlOneRecord; extra: FlOneRecord; double: FlOneRecord; learnedThrough: string | null }
export function oneMethodView(rows: FlOneRow[], learnedThrough: string | null): FlOne {
  // market and model are chances of the temperature; for a NO they are shown as the chance it does not happen
  const at = (r: FlOneRow, v: Num) => (r.side === 'YES' ? req(v) : 1 - req(v));
  const picks = rows.map((r): FlOnePick => ({
    id: r.pick_id, date: r.target_date, city: r.city_key, station: r.station, bucket: r.bucket, side: r.side, tier: r.tier,
    chance: req(r.win_chance), market: at(r, r.market_prob), model: at(r, r.model_prob), ask: req(r.best_ask),
    shares: req(r.shares), cost: req(r.cost), profitIfWin: cents(req(r.shares) - req(r.cost)),
    pickedAt: r.picked_at, state: r.state, pnl: n(r.pnl), double: r.detail?.double_confirmed === true,
  })).sort((a, b) => b.date.localeCompare(a.date) || Number(b.double) - Number(a.double) || b.tier.localeCompare(a.tier) || b.chance - a.chance || a.city.localeCompare(b.city));
  const record = (which: (p: FlOnePick) => boolean): FlOneRecord => {
    const of = picks.filter(which), count = (s: FlOnePick['state']) => of.filter(p => p.state === s).length;
    return { won: count('won'), lost: count('lost'), open: count('open'), realized: cents(of.reduce((s, p) => s + (p.pnl ?? 0), 0)) };
  };
  return { picks, strong: record(p => p.tier === 'strong'), extra: record(p => p.tier === 'extra'),
    double: record(p => p.double), learnedThrough };
}

export interface FlView {
  one?: FlOne | null;                    // null: the one daily method could not be read
  replacements?: FlReplacements | null;  // null: the replacement picks could not be read
  night?: FlNight | null;                // null: the night picks could not be read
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

type Quote = { token_id?: string; cost?: Num; shares?: Num; profit_if_win?: Num; loss_if_lose?: Num };

export function extraPicks(date: string, decisions: FlDecision[], entered: Set<string>,
  resolutions: FlResolution[], slotTwo = false): FlExtra[] {
  if (date < FIRST_EXTRA_TARGET) return [];
  const at = (d: FlDecision) => Date.parse(d.batch ?? d.decided_at);
  const found = decisions.flatMap(d => { const x = entered.has(d.city_key) ? null : extraSide(d); return x ? [{ d, x }] : []; });
  return found.sort((a, b) => at(a.d) - at(b.d) || (b.x.p ?? 0) - (a.x.p ?? 0) || b.x.edge - a.x.edge || a.d.city_key.localeCompare(b.d.city_key))
    // three picks at most with the main one: a qualified slot 2 entry is already the secondary
    .slice(0, slotTwo ? 1 : 2).map(({ d, x }, i): FlExtra => {
      const q = ((d.quotes ?? {}) as Record<string, Quote>)[x.side] ?? {};
      const r = resolutions.find(v => v.band_id === d.band_id);
      const settled = r?.resolution_state === 'confirmed' && r.winning_token && q.token_id;
      return {
        rank: i === 0 && !slotTwo ? 'secondary' : 'tertiary', city: d.city_key, station: d.station, side: x.side, chance: x.p,
        bucket: d.bucket, edge: x.edge, cost: req(q.cost), shares: req(q.shares),
        profitIfWin: req(q.profit_if_win), lossIfLose: req(q.loss_if_lose), qualifiedAt: d.batch ?? d.decided_at,
        state: settled ? (String(r!.winning_token) === String(q.token_id) ? 'won' : 'lost') : 'open',
      };
    });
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
  reports: FlReport[]; accuracy: FlAccuracy[]; capturedAt: string; policy?: FlPolicy; resolutions?: FlResolution[];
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
      extras: extraPicks(date, decisions, new Set(cards.map(c => c.city)), input.resolutions ?? [],
        cards.some(c => c.ledger === 'qualified' && c.slot === 2)),
      // the main pick: the qualified ledger's first slot, else the day's fallback pick
      mainEntryId: (cards.find(c => c.ledger === 'qualified' && c.slot === 1) ?? cards[0])?.entryId ?? null,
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
