import { useEffect, useState } from 'react';
import { getLedger } from '../api';
import type { LedgerPeriod, LedgerResponse } from '../types';

interface LedgerTableProps {
  // Changes whenever the dashboard refreshes, so the ledger reloads with it.
  reloadKey: number;
}

const PERIODS: { key: LedgerPeriod; label: string }[] = [
  { key: '1D', label: 'Today' },
  { key: '1W', label: '1W' },
  { key: '1M', label: '1M' },
  { key: '3M', label: '3M' },
  { key: 'YTD', label: 'YTD' },
  { key: 'ALL', label: 'All' },
];

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-US', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  });
}
function formatQty(qty: number): string {
  return Number.isInteger(qty) ? qty.toString() : qty.toFixed(4);
}
function formatMoney(v: number): string {
  return new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v);
}
// A total in another currency names it: 895,293.00 JPY is not dollars.
function formatTotal(total: number | null, currency: string | null): string {
  if (total == null) return '';
  return currency && currency !== 'USD' ? `${formatMoney(total)} ${currency}` : formatMoney(total);
}
function formatSigned(v: number): string {
  return `${v >= 0 ? '+' : '−'}$${formatMoney(Math.abs(v))}`;
}

export default function LedgerTable({ reloadKey }: LedgerTableProps) {
  const [period, setPeriod] = useState<LedgerPeriod>('1D');
  const [data, setData] = useState<LedgerResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getLedger(period)
      .then(d => { if (!cancelled) { setData(d); setError(null); } })
      .catch(err => { if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load the ledger'); });
    return () => { cancelled = true; };
  }, [period, reloadKey]);

  const fills = data?.fills ?? [];

  return (
    <section className="panel">
      <div className="section-head">
        <div className="section-head-title">
          <span className="section-marker">§</span>
          <h2>Ledger</h2>
        </div>
        <div className="section-meta">
          {PERIODS.map(p => (
            <button
              key={p.key}
              className={`tool-btn${p.key === period ? ' primary' : ''}`}
              onClick={() => setPeriod(p.key)}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
      <div className="section-rule" />

      {error ? (
        <div className="empty-state">{error}</div>
      ) : fills.length === 0 ? (
        <div className="empty-state">no trades in this period</div>
      ) : (
        <div className="table-container">
          <table className="ledger">
            <thead>
              <tr>
                <th className="col-time">Time</th>
                <th className="col-qty">Side</th>
                <th className="col-symbol">Symbol</th>
                <th className="col-qty">Qty</th>
                <th className="col-number">Price</th>
                <th className="col-number">Total</th>
                <th className="col-number">P&amp;L</th>
                <th className="col-reason">Reason</th>
              </tr>
            </thead>
            <tbody>
              {fills.map(f => (
                <tr key={f.exec_id}>
                  <td className="col-time">{formatTime(f.time)}</td>
                  <td className={`col-qty mono ${f.side === 'buy' ? 'positive' : 'negative'}`}>{f.side.toUpperCase()}</td>
                  <td className="col-symbol">{f.symbol}</td>
                  <td className="col-qty mono">{formatQty(f.qty)}</td>
                  <td className="mono">{formatMoney(f.price)}</td>
                  <td className="mono">{formatTotal(f.total, f.currency)}</td>
                  <td className={`mono ${f.realized_pnl == null ? '' : f.realized_pnl >= 0 ? 'positive' : 'negative'}`}>
                    {f.realized_pnl == null ? '' : formatSigned(f.realized_pnl)}
                  </td>
                  <td className="col-reason">{f.reason}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="totals-row">
                <td className="col-symbol" colSpan={3}>Totals · {fills.length} fills</td>
                <td colSpan={3} />
                <td className={`mono ${(data?.realized_pnl ?? 0) >= 0 ? 'positive' : 'negative'}`}>
                  {formatSigned(data?.realized_pnl ?? 0)}
                </td>
                <td className="col-reason text-muted">commissions ${formatMoney(data?.commission ?? 0)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  );
}
