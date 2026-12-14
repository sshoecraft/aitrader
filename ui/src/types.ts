export interface Position {
  symbol: string;
  instrument_id: number | null;
  qty: number;
  avg_entry_price: number;
  current_price: number;
  market_value: number;
  unrealized_pl: number;
  unrealized_plpc: number;
  // Unrealized P&L as a fraction of account equity, so the rows add up to the
  // totals row. Return on a futures position's own "cost" is return on its
  // full notional, which is not money the account put up.
  pl_of_equity: number;
  side: string;
  cost_basis: number;
  asset_class: string;
  stop: number;
  has_broker_stop: boolean;
  trail: number | null;
  limit_price: number;
  has_broker_limit: boolean;
  heat: number;
  to_stp: number;
  to_lim: number;
  sector: string | null;
  industry: string | null;
  expiry: string;
  // FX only: the SAME position expressed in the reciprocal pair. IBKR reports a
  // short USD/JPY as a long JPY/USD; both are true, and the agent trades and
  // journals in the other one. Null for every non-FX position.
  inverse: PositionInverse | null;
  // Futures only: is THIS root inside its own exchange session. Null when
  // unknown or not futures — the Sell button then reads the class flag.
  open_now: boolean | null;
}

export interface PositionInverse {
  symbol: string;
  side: string;
  qty: number;
  price: number;
}

export interface AccountInfo {
  equity: number;
  cash: number;
  buying_power: number;
  settled_cash?: number;
  unsettled_cash?: number;
  portfolio_value: number;
  [key: string]: unknown;
}

export interface HeatPosition {
  symbol: string;
  heat: number;
  [key: string]: unknown;
}

export interface HeatInfo {
  equity: number;
  total_heat: number;
  stock_heat: number;
  crypto_heat: number;
  forex_heat: number;
  futures_heat: number;
  position_count: number;
  positions: HeatPosition[];
}

export interface HealthInfo {
  status: string;
  connected: boolean;
  positions: number;
}

// null = the broker could not say this minute (IBKR futures has no rule
// fallback). Rendered as Unknown, never as Open.
export interface AvailableTypes {
  stock: boolean | null;
  crypto: boolean | null;
  forex: boolean | null;
  futures: boolean | null;
}

export interface Order {
  id: string;
  symbol: string;
  side: string;
  type: string;
  qty: number;
  stop_price: number;
  limit_price: number;
  status: string;
}

export type LedgerPeriod = '1D' | '1W' | '1M' | '3M' | 'YTD' | 'ALL';

export interface LedgerFill {
  time: string;            // ISO-8601 UTC on the wire
  side: string;            // buy | sell
  symbol: string;
  qty: number;
  price: number;
  total: number | null;    // qty x price x currency per quoted point; null until the broker knows a future's price magnifier
  currency: string | null; // the total's currency (JPY for USD.JPY), never converted
  reason: string;          // the trader's reason, or what happened: stopped out, take profit, manual sell ...
  realized_pnl: number | null;   // set on a fill that closed or reduced a position
  commission: number | null;
  exec_id: string;
}

export interface LedgerResponse {
  period: LedgerPeriod;
  count: number;
  realized_pnl: number;
  commission: number;
  fills: LedgerFill[];
}

export interface JournalEntry {
  id: number;
  time: string;            // ISO-8601 UTC on the wire
  kind: string;            // free-form: buy/sell (trader) or cycle/exit/note/plan… (aitrader)
  symbol: string | null;
  text: string;            // one-liner OR multi-paragraph prose
  tags?: string | null;
  meta?: Record<string, unknown> | null;
}

export interface AnalysisIndicators {
  rsi: { value: number | null; signal: string } | null;
  macd: {
    value: number | null;
    signal_line: number | null;
    histogram: number | null;
    signal: string;
  } | null;
  sma_20: number | null;
  sma_50: number | null;
  atr: number | null;
  adx: number | null;
  volume_ratio: number | null;
  [key: string]: unknown;
}

export interface AnalysisOrderPrices {
  entry: number;
  stop_loss: number;
  stop_loss_pct: number;
  take_profit: number;
  take_profit_pct: number;
  [key: string]: unknown;
}

export interface AnalysisReview {
  approved: boolean;
  confidence: number;
  reasoning: string;
  risk_assessment: string;
  [key: string]: unknown;
}

export interface AnalysisResult {
  symbol: string;
  price: number;
  timestamp: string;
  indicators: AnalysisIndicators;
  score: number;
  signals: string[];
  bearish_signals: string[];
  warnings: string[];
  trend: string;
  trend_blocked: boolean;
  wyckoff_phase: string;
  gap_pct: number;
  avg_volume: number;
  order_prices: AnalysisOrderPrices | null;
  review: AnalysisReview | null;
  [key: string]: unknown;
}
