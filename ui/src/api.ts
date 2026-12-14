import type { Position, AccountInfo, AvailableTypes, HeatInfo, HealthInfo, Order, LedgerPeriod, LedgerResponse, LedgerFill } from './types';

// API host/port resolution, highest precedence first:
//   1. RUNTIME: window.__API_PORT__ / window.__API_HOST__ injected by the
//      trader_ui server's /config.js route (set via --api-port / --api-host).
//      This needs no rebuild.
//   2. BUILD-TIME: VITE_API_PORT baked into the bundle (legacy fallback).
//   3. Default: 2499 (the aitrader dashboard API default; see config.py).
//      Only hit in a bare `npm run dev` with no runtime /config.js injection.
//
// window.__API_BASE__ (also from /config.js) overrides all of the above with an
// explicit base. portd mode sets it to a same-origin PATH like "/aitrader-api"
// so the SPA reaches the API through Caddy (the allocated port is localhost-only
// and the public host is shared) instead of a host:port URL.
const API_PORT = window.__API_PORT__
  ?? (import.meta.env.VITE_API_PORT as string | undefined)
  ?? '2499';
const API_HOST = window.__API_HOST__ ?? window.location.hostname;
const API_BASE = window.__API_BASE__ ?? `http://${API_HOST}:${API_PORT}`;

export function getApiBase(): string {
  return API_BASE;
}

async function fetchJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { cache: 'no-cache' });
  if (!res.ok) {
    throw new Error(`API error: ${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

function parsePosition(raw: Record<string, unknown>): Position {
  return {
    symbol: String(raw.symbol ?? ''),
    qty: Number(raw.qty ?? 0),
    avg_entry_price: Number(raw.avg_entry_price ?? 0),
    current_price: Number(raw.current_price ?? 0),
    market_value: Number(raw.market_value ?? 0),
    unrealized_pl: Number(raw.unrealized_pl ?? 0),
    unrealized_plpc: Number(raw.unrealized_plpc ?? 0),
    pl_of_equity: 0,
    side: String(raw.side ?? 'long'),
    cost_basis: Number(raw.cost_basis ?? 0),
    asset_class: String(raw.asset_class ?? ''),
    instrument_id: raw.instrument_id != null ? Number(raw.instrument_id) : null,
    // FX reciprocal (null for everything else). Parsed defensively: an older
    // API build simply omits the key, and the row then renders as it always did.
    inverse: raw.inverse && typeof raw.inverse === 'object'
      ? {
          symbol: String((raw.inverse as Record<string, unknown>).symbol ?? ''),
          side: String((raw.inverse as Record<string, unknown>).side ?? ''),
          qty: Number((raw.inverse as Record<string, unknown>).qty ?? 0),
          price: Number((raw.inverse as Record<string, unknown>).price ?? 0),
        }
      : null,
    stop: Number(raw.stop ?? 0),
    has_broker_stop: Boolean(raw.has_broker_stop),
    trail: raw.trail != null ? Number(raw.trail) : null,
    limit_price: Number(raw.limit_price ?? 0),
    has_broker_limit: Boolean(raw.has_broker_limit),
    heat: Number(raw.heat ?? 0),
    to_stp: Number(raw.to_stp ?? 0),
    to_lim: Number(raw.to_lim ?? 0),
    sector: typeof raw.sector === 'string' && raw.sector ? raw.sector : null,
    industry: typeof raw.industry === 'string' && raw.industry ? raw.industry : null,
    expiry: String(raw.expiry ?? ''),
    open_now: typeof raw.open_now === 'boolean' ? raw.open_now : null,
  };
}

function parseOrder(raw: Record<string, unknown>): Order {
  return {
    id: String(raw.id ?? ''),
    symbol: String(raw.symbol ?? ''),
    side: String(raw.side ?? ''),
    type: String(raw.type ?? ''),
    qty: Number(raw.qty ?? 0),
    stop_price: Number(raw.stop_price ?? 0),
    limit_price: Number(raw.limit_price ?? 0),
    status: String(raw.status ?? ''),
  };
}

export interface StatusData {
  positions: Position[];
  orders: Order[];
  account: AccountInfo;
  heat: HeatInfo;
  health: HealthInfo;
  availableTypes: AvailableTypes;
  lastSync: string | null;
  version: string | null;
  dayPL: number;
}

export async function getStatus(): Promise<StatusData> {
  const raw = await fetchJson<Record<string, unknown>>('/status');

  // Positions: array or dict → array
  const rawPos = raw.positions ?? [];
  const posArr = Array.isArray(rawPos) ? rawPos : Object.values(rawPos);
  const positions = (posArr as Record<string, unknown>[]).map(parsePosition);

  // Orders: array or dict → array
  const rawOrd = raw.orders ?? [];
  const ordArr = Array.isArray(rawOrd) ? rawOrd : Object.values(rawOrd);
  const orders = (ordArr as Record<string, unknown>[]).map(parseOrder);

  // Account
  const acctRaw = (raw.account ?? {}) as Record<string, unknown>;
  const account: AccountInfo = {
    equity: Number(acctRaw.equity ?? 0),
    cash: Number(acctRaw.cash ?? 0),
    buying_power: Number(acctRaw.buying_power ?? 0),
    portfolio_value: Number(acctRaw.portfolio_value ?? 0),
  };
  for (const p of positions) {
    p.pl_of_equity = account.equity > 0 ? p.unrealized_pl / account.equity : 0;
  }

  // Available types
  const rawTypes = (raw.available_types ?? {}) as Record<string, unknown>;
  // A key present with null = the broker could not say (unknown); an absent
  // key = this broker has no such class (closed).
  const typeFlag = (k: string): boolean | null =>
    k in rawTypes && rawTypes[k] === null ? null : Boolean(rawTypes[k]);
  const availableTypes: AvailableTypes = {
    stock: typeFlag('stock'),
    crypto: typeFlag('crypto'),
    forex: typeFlag('forex'),
    futures: typeFlag('futures'),
  };

  // Heat: use /status heat if present, otherwise compute from positions
  const connected = Boolean(raw.connected);

  const heatRaw = (raw.heat ?? {}) as Record<string, unknown>;
  const heat: HeatInfo = {
    equity: account.equity,
    total_heat: Number(heatRaw.total_heat ?? 0),
    stock_heat: Number(heatRaw.stock_heat ?? 0),
    crypto_heat: Number(heatRaw.crypto_heat ?? 0),
    forex_heat: Number(heatRaw.forex_heat ?? 0),
    futures_heat: Number(heatRaw.futures_heat ?? 0),
    position_count: Number(heatRaw.position_count ?? positions.length),
    positions: positions.map(p => ({ symbol: p.symbol, heat: p.heat })),
  };

  const health: HealthInfo = {
    status: connected ? 'ok' : 'disconnected',
    connected,
    positions: positions.length,
  };

  const lastSync = typeof raw.last_sync === 'string' ? raw.last_sync : null;
  const version = typeof raw.version === 'string' ? raw.version : null;
  const dayPL = Number(raw.day_pl ?? 0);

  return { positions, orders, account, heat, health, availableTypes, lastSync, version, dayPL };
}

async function postAction(path: string, what: string): Promise<unknown> {
  const res = await fetch(`${API_BASE}${path}`, { method: 'POST' });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `${what} error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

// Close the whole position in one instrument at market; the broker cancels
// every working order on it first (or refuses, closing nothing).
export async function sellPosition(instrumentId: number): Promise<unknown> {
  return postAction(`/sell?instrument_id=${encodeURIComponent(String(instrumentId))}`, 'Sell');
}

// Cancel one working order by perm_id, on whichever connection placed it.
export async function cancelOrder(orderId: string): Promise<unknown> {
  return postAction(`/cancel/${encodeURIComponent(orderId)}`, 'Cancel');
}

export interface PortfolioHistory {
  equity: number[];
  profit_loss: number[];
  profit_loss_pct: number[];
  timestamp: (string | number)[];
  base_value: number;
  timeframe: string;
  source?: string;
}

export async function getPortfolioHistory(period: string, timeframe: string): Promise<PortfolioHistory> {
  return fetchJson<PortfolioHistory>(`/portfolio_history?period=${encodeURIComponent(period)}&timeframe=${encodeURIComponent(timeframe)}`);
}

export interface Bar {
  t: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export type BarsResponse = Record<string, Bar[]>;

// Benchmark (VTI) series for the relative-performance overlay. Sourced server-side
// from a broker-INDEPENDENT feed (Yahoo), keyed on the chart period — so every node
// shows the same benchmark regardless of broker. Same {symbol: Bar[]} shape as /bars.
export async function getBenchmark(symbol: string, period: string): Promise<BarsResponse> {
  const params = new URLSearchParams({ symbol, period });
  return fetchJson<BarsResponse>(`/benchmark?${params.toString()}`);
}

export interface SettingEntry {
  default: unknown;
  current: unknown;
}

export type SettingsData = Record<string, SettingEntry>;

export async function getSettings(): Promise<SettingsData> {
  return fetchJson<SettingsData>('/settings');
}

export async function putSettings(changes: Record<string, unknown>): Promise<SettingsData> {
  const res = await fetch(`${API_BASE}/settings`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `Settings error: ${res.status} ${res.statusText}`);
  }
  const data = await res.json();
  return (data.settings ?? data) as SettingsData;
}

export async function deleteSettings(keys: string[]): Promise<SettingsData> {
  const res = await fetch(`${API_BASE}/settings`, {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ keys }),
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `Settings delete error: ${res.status} ${res.statusText}`);
  }
  const data = await res.json();
  return (data.settings ?? data) as SettingsData;
}

// The ledger: every fill in the period, newest first, with the period's totals.
export async function getLedger(period: LedgerPeriod): Promise<LedgerResponse> {
  const raw = await fetchJson<Record<string, unknown>>(`/trades?period=${encodeURIComponent(period)}`);
  const arr = Array.isArray(raw.fills) ? raw.fills : [];
  const num = (v: unknown) => (v == null ? null : Number(v));
  return {
    period,
    count: Number(raw.count ?? arr.length),
    realized_pnl: Number(raw.realized_pnl ?? 0),
    commission: Number(raw.commission ?? 0),
    fills: (arr as Record<string, unknown>[]).map((f): LedgerFill => ({
      time: String(f.time ?? ''),
      side: String(f.side ?? ''),
      symbol: String(f.symbol ?? ''),
      qty: Number(f.qty ?? 0),
      price: Number(f.price ?? 0),
      total: num(f.total),
      currency: f.currency == null ? null : String(f.currency),
      reason: String(f.reason ?? ''),
      realized_pnl: num(f.realized_pnl),
      commission: num(f.commission),
      exec_id: String(f.exec_id ?? ''),
    })),
  };
}

export interface ControlTask {
  task: number;
  kind: string;
  state: string;
  text: string;
  position: number;
  stop: number | null;
  waiting: string | null;
  expires: string | null;
}

export interface ControlReport {
  report: number;
  at: string;
  task: number | null;
  what: string;
  text: string;
}

export interface ControlTasks {
  enabled: boolean;
  tasks: ControlTask[];
  reports: ControlReport[];
  error?: string;
}

// The control plane's open tasks and newest reports (GET /tasks). `enabled`
// is false in an instance that runs no control plane.
export async function getTasks(): Promise<ControlTasks> {
  const res = await fetch(`${API_BASE}/tasks`);
  if (!res.ok) {
    throw new Error(`Tasks error: ${res.status} ${res.statusText}`);
  }
  const raw = await res.json() as Record<string, unknown>;
  const tasks = Array.isArray(raw.tasks) ? raw.tasks as Record<string, unknown>[] : [];
  const reports = Array.isArray(raw.reports) ? raw.reports as Record<string, unknown>[] : [];
  return {
    enabled: Boolean(raw.enabled),
    error: raw.error ? String(raw.error) : undefined,
    tasks: tasks.map(t => ({
      task: Number(t.task ?? 0),
      kind: String(t.kind ?? ''),
      state: String(t.state ?? ''),
      text: String(t.text ?? ''),
      position: Number(t.position ?? 0),
      stop: t.stop == null ? null : Number(t.stop),
      waiting: t.waiting == null ? null : String(t.waiting),
      expires: t.expires == null ? null : String(t.expires),
    })),
    reports: reports.map(r => ({
      report: Number(r.report ?? 0),
      at: String(r.at ?? ''),
      task: r.task == null ? null : Number(r.task),
      what: String(r.what ?? ''),
      text: String(r.text ?? ''),
    })),
  };
}

export interface LogTail {
  path: string;
  size: number;
  mtime: number;
  returnedBytes: number;
  truncated: boolean;
  content: string;
}

export async function getLog(bytes?: number): Promise<LogTail> {
  const qs = bytes ? `?bytes=${bytes}` : '';
  const res = await fetch(`${API_BASE}/log${qs}`);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `Log error: ${res.status} ${res.statusText}`);
  }
  const raw = await res.json() as Record<string, unknown>;
  return {
    path: String(raw.path ?? ''),
    size: Number(raw.size ?? 0),
    mtime: Number(raw.mtime ?? 0),
    returnedBytes: Number(raw.returned_bytes ?? 0),
    truncated: Boolean(raw.truncated),
    content: String(raw.content ?? ''),
  };
}
