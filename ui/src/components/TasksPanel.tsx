import { useEffect, useState } from 'react';
import { getTasks } from '../api';
import type { ControlTasks } from '../api';

const POLL_MS = 5000;

// What the control plane holds for the trader: every open task in the words
// the trader was answered with, and what the control plane has done lately.
// Shown only in an instance that runs a control plane.
export default function TasksPanel() {
  const [data, setData] = useState<ControlTasks | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function tick() {
      try {
        const next = await getTasks();
        if (!cancelled) setData(next);
      } catch (err) {
        if (!cancelled) {
          setData(prev => ({
            enabled: prev?.enabled ?? false,
            tasks: prev?.tasks ?? [],
            reports: prev?.reports ?? [],
            error: err instanceof Error ? err.message : 'tasks unavailable',
          }));
        }
      }
    }

    tick();
    const id = setInterval(tick, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  if (!data || !data.enabled) return null;

  return (
    <section className="panel">
      <div className="section-head">
        <div className="section-head-title">
          <span className="section-marker">§</span>
          <h2>Control Tasks</h2>
        </div>
        <div className="section-meta">{data.tasks.length} OPEN</div>
      </div>
      <div className="section-rule" />

      {data.error && <div className="empty-state">{data.error}</div>}

      {data.tasks.length === 0 ? (
        !data.error && <div className="empty-state">no open tasks</div>
      ) : (
        <div className="table-container">
          <table className="ledger">
            <thead>
              <tr>
                <th className="col-qty">Task</th>
                <th className="col-qty">State</th>
                <th className="col-symbol">What the trader wrote</th>
                <th className="col-qty">Position</th>
                <th className="col-number">Stop</th>
              </tr>
            </thead>
            <tbody>
              {data.tasks.map(t => (
                <tr key={t.task}>
                  <td className="col-qty mono">{t.task}</td>
                  <td className="col-qty mono">{t.state}</td>
                  <td className="col-symbol" title={t.waiting ?? ''}>
                    {t.text}
                    {t.waiting ? <div className="mono">{t.waiting}</div> : null}
                  </td>
                  <td className="col-qty mono">{t.position !== 0 ? t.position : ''}</td>
                  <td className="mono">{t.stop ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data.reports.length > 0 && (
        <div className="log-peek">
          <pre>{data.reports.map(r => `[${r.at}] ${r.what.padEnd(15)} ${r.text}`).join('\n')}</pre>
        </div>
      )}
    </section>
  );
}
