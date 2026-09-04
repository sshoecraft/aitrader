import { useState, useEffect, useCallback } from 'react';
import { getSettings, putSettings, deleteSettings } from '../api';
import type { SettingsData, SettingEntry } from '../api';

interface SettingsPanelProps {
  open: boolean;
  onClose: () => void;
}

function deepEqual(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

function formatLabel(key: string): string {
  const last = key.split('.').pop() || key;
  return last.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function formatSectionTitle(prefix: string): string {
  // Preserve symbol-like names (e.g. SHIB/USD) verbatim
  if (/^[A-Z0-9]+\/[A-Z0-9]+$/.test(prefix)) return prefix;
  return prefix.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

type ValueType = 'boolean' | 'number' | 'string' | 'array' | 'unknown';

function getValueType(entry: SettingEntry): ValueType {
  const sample = entry.default !== null ? entry.default : entry.current;
  if (sample === null || sample === undefined) return 'unknown';
  if (typeof sample === 'boolean') return 'boolean';
  if (typeof sample === 'number') return 'number';
  if (Array.isArray(sample)) return 'array';
  return 'string';
}

// For settings with default=null and current=null, we have no type hint.
// Try JSON first (handles numbers, bools, arrays, "null"), fall back to string.
function coerceUnknown(v: string): unknown {
  if (v === '') return null;
  const trimmed = v.trim();
  try {
    return JSON.parse(trimmed);
  } catch {
    return v;
  }
}

function isOverridden(draftCurrent: unknown, defaultVal: unknown): boolean {
  return draftCurrent !== null && !deepEqual(draftCurrent, defaultVal);
}

// Unflatten dot-path keys to nested object for PUT
function unflatten(flat: Record<string, unknown>): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(flat)) {
    const parts = key.split('.');
    let obj = result;
    for (let i = 0; i < parts.length - 1; i++) {
      if (!(parts[i] in obj) || typeof obj[parts[i]] !== 'object' || obj[parts[i]] === null) {
        obj[parts[i]] = {};
      }
      obj = obj[parts[i]] as Record<string, unknown>;
    }
    obj[parts[parts.length - 1]] = value;
  }
  return result;
}

// Recursively group keys by dot segments to arbitrary depth so deeply
// nested namespaces (e.g. exits.crypto.per_symbol.SHIB/USD.*) render as
// nested sections instead of collapsing into duplicate-looking labels.
interface Tree {
  leafKeys: string[];
  subSections: Record<string, Tree>;
}

function buildTree(keys: string[], prefix: string): Tree {
  const tree: Tree = { leafKeys: [], subSections: {} };
  const groups: Record<string, string[]> = {};
  for (const key of keys) {
    const rest = prefix ? key.substring(prefix.length + 1) : key;
    const dotIdx = rest.indexOf('.');
    if (dotIdx === -1) {
      tree.leafKeys.push(key);
    } else {
      const sub = rest.substring(0, dotIdx);
      if (!groups[sub]) groups[sub] = [];
      groups[sub].push(key);
    }
  }
  for (const sub of Object.keys(groups)) {
    const subPrefix = prefix ? `${prefix}.${sub}` : sub;
    tree.subSections[sub] = buildTree(groups[sub], subPrefix);
  }
  return tree;
}

function countKeys(tree: Tree): number {
  let n = tree.leafKeys.length;
  for (const sub of Object.values(tree.subSections)) n += countKeys(sub);
  return n;
}

function NumberInput({
  value,
  placeholder,
  onCommit,
}: {
  value: unknown;
  placeholder: string;
  onCommit: (v: number | null) => void;
}) {
  const externalStr =
    value !== null && value !== undefined ? String(value) : '';
  const [buf, setBuf] = useState<string>(externalStr);
  const [focused, setFocused] = useState(false);

  // When the external value changes (load, reset, save) and the field is
  // not being edited, sync the buffer.
  useEffect(() => {
    if (!focused) setBuf(externalStr);
  }, [externalStr, focused]);

  return (
    <input
      className="settings-input settings-input-number"
      type="text"
      inputMode="decimal"
      value={buf}
      placeholder={placeholder}
      onFocus={() => setFocused(true)}
      onBlur={() => {
        setFocused(false);
        if (buf === '' || buf === '-' || buf === '.' || buf === '-.') {
          onCommit(null);
          setBuf('');
          return;
        }
        const n = Number(buf);
        if (Number.isNaN(n)) {
          setBuf(externalStr);
        } else {
          onCommit(n);
          setBuf(String(n));
        }
      }}
      onChange={e => {
        const v = e.target.value;
        // Accept any partial-decimal input (incl. "", "-", "0.", ".5", "1e-")
        if (!/^-?(\d+\.?\d*|\.\d*)?(e-?\d*)?$/i.test(v)) return;
        setBuf(v);
        if (v === '' || v === '-' || v === '.' || v === '-.') {
          onCommit(null);
          return;
        }
        const n = Number(v);
        if (!Number.isNaN(n)) onCommit(n);
      }}
    />
  );
}

function ResetIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="1 4 1 10 7 10" />
      <path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10" />
    </svg>
  );
}

function SettingRow({
  settingKey,
  entry,
  draftValue,
  onChange,
  onReset,
}: {
  settingKey: string;
  entry: SettingEntry;
  draftValue: unknown;
  onChange: (key: string, value: unknown) => void;
  onReset: (key: string) => void;
}) {
  const overridden = isOverridden(draftValue, entry.default);
  const type = getValueType(entry);
  const effective = draftValue !== null ? draftValue : entry.default;
  const rowClass = `settings-row ${overridden ? 'settings-row-active' : 'settings-row-muted'}`;

  function renderInput() {
    switch (type) {
      case 'boolean':
        return (
          <label className="settings-toggle">
            <input
              type="checkbox"
              checked={Boolean(effective)}
              onChange={e => onChange(settingKey, e.target.checked)}
            />
            <span className="settings-toggle-slider" />
          </label>
        );
      case 'number':
        return (
          <NumberInput
            value={draftValue}
            placeholder={entry.default !== null ? String(entry.default) : ''}
            onCommit={v => onChange(settingKey, v)}
          />
        );
      case 'array':
        return (
          <input
            className="settings-input"
            type="text"
            value={Array.isArray(draftValue) ? (draftValue as unknown[]).join(', ') : ''}
            placeholder={Array.isArray(entry.default) ? (entry.default as unknown[]).join(', ') : ''}
            onChange={e => {
              const v = e.target.value;
              if (v.trim() === '') {
                onChange(settingKey, null);
              } else {
                onChange(settingKey, v.split(',').map(s => s.trim()).filter(Boolean));
              }
            }}
          />
        );
      default: {
        // type is 'string' or 'unknown' (default+current both null).
        // Render as text; for 'unknown' coerce numeric/bool/array via JSON
        // so e.g. risk.max_combined_daily_loss_pct is stored as a number.
        const displayValue =
          draftValue === null || draftValue === undefined
            ? ''
            : typeof draftValue === 'string'
              ? draftValue
              : JSON.stringify(draftValue);
        return (
          <input
            className="settings-input"
            type="text"
            value={displayValue}
            placeholder={entry.default !== null ? String(entry.default) : ''}
            onChange={e => {
              const v = e.target.value;
              if (type === 'unknown') {
                onChange(settingKey, coerceUnknown(v));
              } else {
                onChange(settingKey, v === '' ? null : v);
              }
            }}
          />
        );
      }
    }
  }

  const defaultLabel = entry.default !== null ? JSON.stringify(entry.default) : 'none';

  return (
    <div className={rowClass}>
      <span className="settings-label">{formatLabel(settingKey)}</span>
      <div className="settings-row-controls">
        {renderInput()}
        <button
          className={`settings-reset-btn ${overridden ? 'settings-reset-visible' : ''}`}
          onClick={() => onReset(settingKey)}
          title={`Reset to default: ${defaultLabel}`}
          tabIndex={overridden ? 0 : -1}
        >
          <ResetIcon />
        </button>
      </div>
    </div>
  );
}

function Section({
  title,
  children,
  defaultOpen,
  count,
}: {
  title: string;
  children: React.ReactNode;
  defaultOpen: boolean;
  count: number;
}) {
  const [expanded, setExpanded] = useState(defaultOpen);
  return (
    <div className="settings-section">
      <button className="settings-section-header" onClick={() => setExpanded(!expanded)}>
        <span className={`settings-chevron ${expanded ? 'expanded' : ''}`}>&#9656;</span>
        <span className="settings-section-title">{formatSectionTitle(title)}</span>
        <span className="settings-section-count">{count}</span>
      </button>
      {expanded && <div className="settings-section-body">{children}</div>}
    </div>
  );
}



export default function SettingsPanel({ open, onClose }: SettingsPanelProps) {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await getSettings();
      setSettings(data);
      const d: Record<string, unknown> = {};
      for (const [key, entry] of Object.entries(data)) {
        d[key] = entry.current;
      }
      setDraft(d);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings');
    }
  }, []);

  useEffect(() => {
    if (open) {
      load();
      setSaved(false);
    }
  }, [open, load]);

  if (!open) return null;

  if (!settings) {
    return (
      <div className="settings-backdrop" onClick={onClose}>
        <div className="settings-modal" onClick={e => e.stopPropagation()}>
          <div className="settings-header">
            <span className="settings-title">Settings</span>
            <button className="settings-close" onClick={onClose}>&times;</button>
          </div>
          <div className="settings-body">
            <div className="settings-loading">{error || 'Loading...'}</div>
          </div>
        </div>
      </div>
    );
  }

  const dirty = Object.keys(settings).some(key => !deepEqual(draft[key], settings[key].current));

  function handleChange(key: string, value: unknown) {
    setDraft(prev => ({ ...prev, [key]: value }));
    setSaved(false);
  }

  function handleReset(key: string) {
    setDraft(prev => ({ ...prev, [key]: null }));
    setSaved(false);
  }

  async function handleSave() {
    if (!settings) return;
    setSaving(true);
    setError(null);
    try {
      const updates: Record<string, unknown> = {};
      const deletes: string[] = [];
      for (const key of Object.keys(settings)) {
        if (!deepEqual(draft[key], settings[key].current)) {
          if (draft[key] === null) {
            deletes.push(key);
          } else {
            updates[key] = draft[key];
          }
        }
      }
      if (deletes.length) {
        await deleteSettings(deletes);
      }
      if (Object.keys(updates).length) {
        await putSettings(unflatten(updates));
      }
      await load();
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  }

  function handleCancel() {
    if (settings) {
      const d: Record<string, unknown> = {};
      for (const [key, entry] of Object.entries(settings)) {
        d[key] = entry.current;
      }
      setDraft(d);
    }
    setSaved(false);
    onClose();
  }

  const tree = buildTree(Object.keys(settings), '');

  function renderRows(keys: string[]) {
    return keys.map(key => (
      <SettingRow
        key={key}
        settingKey={key}
        entry={settings![key]}
        draftValue={draft[key]}
        onChange={handleChange}
        onReset={handleReset}
      />
    ));
  }

  function renderTree(t: Tree): React.ReactNode {
    return (
      <>
        {renderRows(t.leafKeys)}
        {Object.keys(t.subSections).map(sub => (
          <Section key={sub} title={sub} defaultOpen={false} count={countKeys(t.subSections[sub])}>
            {renderTree(t.subSections[sub])}
          </Section>
        ))}
      </>
    );
  }

  return (
    <div className="settings-backdrop" onClick={handleCancel}>
      <div className="settings-modal" onClick={e => e.stopPropagation()}>
        <div className="settings-header">
          <span className="settings-title">Settings</span>
          <button className="settings-close" onClick={handleCancel}>&times;</button>
        </div>
        <div className="settings-body">
          {tree.leafKeys.length > 0 && (
            <Section title="General" defaultOpen={false} count={tree.leafKeys.length}>
              {renderRows(tree.leafKeys)}
            </Section>
          )}
          {Object.keys(tree.subSections).map(prefix => (
            <Section
              key={prefix}
              title={prefix}
              defaultOpen={false}
              count={countKeys(tree.subSections[prefix])}
            >
              {renderTree(tree.subSections[prefix])}
            </Section>
          ))}
        </div>
        <div className="settings-footer">
          {error && <span className="settings-error-msg">{error}</span>}
          {saved && <span className="settings-saved-msg">Saved</span>}
          <div className="settings-footer-buttons">
            <button className="settings-btn settings-btn-cancel" onClick={handleCancel}>Cancel</button>
            <button
              className="settings-btn settings-btn-save"
              onClick={handleSave}
              disabled={!dirty || saving}
            >
              {saving ? 'Saving...' : 'Save'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
