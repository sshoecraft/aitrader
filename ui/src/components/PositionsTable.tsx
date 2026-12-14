import { useState } from 'react';
import type { Position, AvailableTypes } from '../types';
import { formatPrice } from '../format';

const ASSET_CLASS_TO_TYPE: Record<string, keyof AvailableTypes> = {
  us_equity: 'stock',
  crypto: 'crypto',
  forex: 'forex',
  futures: 'futures',
};

export interface SellResult {
  order_id: string;
  state: string;
}

interface PositionsTableProps {
  positions: Position[];
  onSell: (position: Position) => Promise<SellResult | null>;
  availableTypes: AvailableTypes;
  totalHeat: number;
}

type SortKey = keyof Position;
type SortDir = 'asc' | 'desc';

const COLUMNS: { key: SortKey; label: string; cls: string }[] = [
  { key: 'symbol',           label: 'Symbol',  cls: 'col-symbol' },
  { key: 'qty',              label: 'Qty',     cls: 'col-qty' },
  { key: 'avg_entry_price',  label: 'Entry',   cls: 'col-number' },
  { key: 'current_price',    label: 'Last',    cls: 'col-number' },
  { key: 'stop',             label: 'Stop',    cls: 'col-number' },
  { key: 'limit_price',      label: 'Limit',   cls: 'col-number' },
  { key: 'market_value',     label: 'Mkt Val', cls: 'col-number' },
  { key: 'unrealized_pl',    label: 'P&L',     cls: 'col-number' },
  { key: 'pl_of_equity',     label: 'P&L % Eq', cls: 'col-number' },
  { key: 'heat',             label: 'Heat',    cls: 'col-number' },
  { key: 'to_stp',           label: '% Stop',  cls: 'col-number' },
  { key: 'to_lim',           label: '% Lim',   cls: 'col-number' },
];

function formatCurrency(value: number): string {
  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).format(value);
}
function formatPercent(value: number): string { return (value * 100).toFixed(2) + '%'; }
function formatSignedPct(value: number): string {
  return `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%`;
}
function formatSignedCurrency(value: number): string {
  return `${value >= 0 ? '+' : '−'}$${formatCurrency(Math.abs(value))}`;
}
function formatQty(qty: number): string {
  if (Number.isInteger(qty)) return qty.toString();
  return qty.toFixed(4);
}

function sortPositions(positions: Position[], key: SortKey, dir: SortDir): Position[] {
  return [...positions].sort((a, b) => {
    const av = a[key] ?? 0;
    const bv = b[key] ?? 0;
    let cmp: number;
    if (typeof av === 'string' && typeof bv === 'string') {
      cmp = av.localeCompare(bv);
    } else {
      cmp = (Number(av) || 0) - (Number(bv) || 0);
    }
    return dir === 'asc' ? cmp : -cmp;
  });
}

export default function PositionsTable({ positions, onSell, availableTypes, totalHeat }: PositionsTableProps) {
  const [confirmKey, setConfirmKey] = useState<string | null>(null);
  const [selling, setSelling] = useState<string | null>(null);
  const [closingKeys, setClosingKeys] = useState<Set<string>>(new Set());
  const [sortKey, setSortKey] = useState<SortKey>('unrealized_pl');
  const [sortDir, setSortDir] = useState<SortDir>('desc');
  function handleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir(sortDir === 'asc' ? 'desc' : 'asc');
    } else {
      setSortKey(key);
      setSortDir(key === 'symbol' ? 'asc' : 'desc');
    }
  }

  const sorted = sortPositions(positions, sortKey, sortDir);

  // A row is one instrument (two contract months of one root are two rows).
  function rowKey(pos: Position) {
    return `${pos.symbol}|${pos.expiry}|${pos.side}`;
  }

  async function handleSell(pos: Position) {
    const key = rowKey(pos);
    if (confirmKey !== key) {
      setConfirmKey(key);
      return;
    }
    setSelling(key);
    setConfirmKey(null);
    try {
      const result = await onSell(pos);
      if (result?.order_id) {
        setClosingKeys(prev => new Set(prev).add(key));
      }
    } finally {
      setSelling(null);
    }
  }

  const totalValue = positions.reduce((s, p) => s + p.market_value, 0);
  const totalPL    = positions.reduce((s, p) => s + p.unrealized_pl, 0);
  // Same basis as the rows (fraction of account equity), so the column sums
  // to this. Over cost it read −7.45%: P&L over $52.8k of contract notional
  // and share cost, in a $38.5k account.
  const totalPLPct = positions.reduce((s, p) => s + p.pl_of_equity, 0);

  return (
    <>
      <div className="section-head">
        <div className="section-head-title">
          <span className="section-marker">§</span>
          <h2>Positions</h2>
        </div>
        <div className="section-meta">
          {positions.length} OPEN · HEAT {(totalHeat * 100).toFixed(1)}%
        </div>
      </div>
      <div className="section-rule" />

      {positions.length === 0 ? (
        <div className="empty-state">no open positions</div>
      ) : (
        <div className="table-container">
          <table className="ledger">
            <thead>
              <tr>
                {COLUMNS.map(col => {
                  const active = sortKey === col.key;
                  return (
                    <th
                      key={col.key}
                      className={`${col.cls} sortable ${active ? 'active' : ''}`}
                      onClick={() => handleSort(col.key)}
                    >
                      {col.label}
                      {active && (
                        <span className="sort-arrow">{sortDir === 'asc' ? '▲' : '▼'}</span>
                      )}
                    </th>
                  );
                })}
                <th className="col-action">Action</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map(pos => {
                const plClass = pos.unrealized_pl >= 0 ? 'positive' : 'negative';
                const key = rowKey(pos);
                const isConfirming = confirmKey === key;
                const isSelling = selling === key;
                const isClosing = closingKeys.has(key);
                const typeKey = ASSET_CLASS_TO_TYPE[pos.asset_class] ?? 'stock';
                // A futures root's own session first: ES (the class flag) can
                // be open while a grain or livestock contract is shut.
                const tradable = pos.open_now ?? availableTypes[typeKey];
                const stopStr  = pos.has_broker_stop ? formatPrice(pos.stop) : `~${formatPrice(pos.stop)}`;
                const limitStr = pos.has_broker_limit ? formatPrice(pos.limit_price) : `~${formatPrice(pos.limit_price)}`;

                return (
                  <tr key={key}>
                    <td className="col-symbol">
                      {pos.symbol}
                      {pos.expiry && <span className="text-muted"> {pos.expiry.slice(0, 6)}</span>}
                      {/* FX: the broker's quote is often the reciprocal of the
                          pair as traded — a short USD/JPY arrives as a long
                          JPY/USD. Show both so the row reconciles with the
                          trader's own orders without contradicting the broker. */}
                      {pos.inverse && (
                        <div className="text-muted position-inverse">
                          ≡ {pos.inverse.side} {formatQty(pos.inverse.qty)} {pos.inverse.symbol} @ {formatPrice(pos.inverse.price)}
                        </div>
                      )}
                    </td>
                    <td className="col-qty mono">{formatQty(pos.qty)}</td>
                    <td className="mono">{formatPrice(pos.avg_entry_price)}</td>
                    <td className="mono">{formatPrice(pos.current_price)}</td>
                    <td className={`mono ${pos.has_broker_stop ? '' : 'text-muted'}`}>{stopStr}</td>
                    <td className={`mono ${pos.has_broker_limit ? '' : 'text-muted'}`}>{limitStr}</td>
                    <td className="mono">{formatCurrency(pos.market_value)}</td>
                    <td className={`mono ${plClass}`}>{formatSignedCurrency(pos.unrealized_pl)}</td>
                    <td className={`mono ${plClass}`}>{formatSignedPct(pos.pl_of_equity)}</td>
                    <td className="mono">{formatPercent(pos.heat)}</td>
                    <td className="mono">{formatPercent(pos.unrealized_pl < 0 ? pos.to_stp : 0)}</td>
                    <td className="mono">{formatPercent(pos.unrealized_pl >= 0 ? pos.to_lim : 0)}</td>
                    <td className="col-action">
                      {isSelling ? (
                        <span className="selling-text">Selling…</span>
                      ) : isClosing ? (
                        <span className="selling-text">Closing…</span>
                      ) : isConfirming ? (
                        <span className="confirm-group">
                          <button className="btn-confirm" onClick={() => handleSell(pos)}>Yes</button>
                          <button className="btn-cancel"  onClick={() => setConfirmKey(null)}>No</button>
                        </span>
                      ) : (
                        <button
                          className="btn-sell"
                          onClick={() => handleSell(pos)}
                          disabled={!tradable}
                          title={tradable ? 'Close the position (its working orders are cancelled first)'
                            : tradable === null ? 'Market state unknown' : 'Market closed'}
                        >
                          {tradable ? 'Sell' : tradable === null ? 'Unknown' : 'Closed'}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="totals-row">
                <td className="col-symbol">Totals · {positions.length}</td>
                <td colSpan={5} />
                <td className="mono">{formatCurrency(totalValue)}</td>
                <td className={`mono ${totalPL >= 0 ? 'positive' : 'negative'}`}>
                  {formatSignedCurrency(totalPL)}
                </td>
                <td className={`mono ${totalPLPct >= 0 ? 'positive' : 'negative'}`}>
                  {formatSignedPct(totalPLPct)}
                </td>
                <td className="mono">{formatPercent(totalHeat)}</td>
                <td />
                <td />
                <td className="col-action" />
              </tr>
            </tfoot>
          </table>
        </div>
      )}

    </>
  );
}
