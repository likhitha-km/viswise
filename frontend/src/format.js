export const pct = (v, d = 0) => (v == null || Number.isNaN(v) ? '–' : `${(v * 100).toFixed(d)}%`);
export const money = (v) => (v == null ? '–' : v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);
export const num = (v) => (v == null ? '–' : Number(v).toLocaleString());
export const secs = (ms) => (ms == null ? '–' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

// Times from the server are UTC; one saved without a zone marker is read as UTC too, never as local time.
export const toDate = (ts) => new Date(typeof ts === 'string' && /T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(ts) ? `${ts}Z` : ts);

export function when(ts) {
  if (!ts) return '';
  const d = toDate(ts);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 45) return 'just now';
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`;
  if (diff < 86400 * 7) return `${Math.round(diff / 86400)} d ago`;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}
export const dateTime = (ts) => (ts ? toDate(ts).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');

export const VIEW = { camera: 'Overhead camera', angled: 'Angled camera', plan: 'Safety plan', photo: 'Site photo' };
export const COND = { clear: 'Clear', low_light: 'Low light', glare: 'Glare', noise: 'Sensor noise', blur: 'Motion blur', haze: 'Haze', dirty_lens: 'Dirty lens', compression: 'Compressed video', as_taken: 'As taken' };
export const BAND = { easy: 'Easy', medium: 'Medium', hard: 'Hard', expert: 'Expert', photo: 'Site photo' };
export const SEV = { critical: 'Critical', high: 'High', medium: 'Medium' };
export const TWIN = { threshold: 'Threshold twin', condition: 'Condition twin', depiction: 'Depiction twin', base: 'Has a twin' };
export const VERDICT = { ready: 'Ready', oversight: 'With oversight', not_ready: 'Not ready', untested: 'Not enough evidence' };
export const SUITE_STATUS = { queued: 'Waiting', generating: 'Building', checking: 'Checking', ready: 'Ready', failed: 'Stopped' };
export const isPhotoTest = (s) => s?.config?.kind === 'photos';
export const EVAL_STATUS = { queued: 'Waiting', running: 'Running', paused: 'Paused', completed: 'Finished', cancelled: 'Stopped', failed: 'Interrupted' };

export function statusTone(s) {
  return { ready: 'ok', completed: 'ok', running: 'warn', generating: 'warn', checking: 'warn', queued: '', paused: 'warn', failed: 'danger', cancelled: '' }[s] || '';
}

const list = (xs) => {
  if (!xs || !xs.length) return 'none';
  if (xs.length === 1) return xs[0];
  return `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`;
};

/** Plain-language rendering of an answer value for a given answer type. */
export function answerText(type, value, rules) {
  if (value == null) return 'No answer';
  const v = value && typeof value === 'object' && 'value' in value && !Array.isArray(value) ? value.value : value;
  switch (type) {
    case 'boolean': return v === true ? 'Yes' : v === false ? 'No' : String(v);
    case 'integer': return String(v);
    case 'number': return typeof v === 'number' ? `${v.toFixed(1)} m` : String(v);
    case 'id': return String(v);
    case 'id_set': return Array.isArray(v) ? (v.length ? list(v) : 'None') : String(v);
    case 'rule_code': return rules?.[v]?.name ? `${rules[v].name}` : String(v);
    case 'verdict_ids': {
      const ids = value?.ids || (typeof value === 'object' ? value.ids : null);
      if (v === true) return `Yes${ids?.length ? `: ${list(ids)}` : ''}`;
      if (v === false) return 'No';
      return String(v);
    }
    case 'violation_set': {
      if (!Array.isArray(v)) return String(v);
      if (!v.length) return 'No violations';
      return v.map((p) => `${rules?.[p[0]]?.name || p[0]} (${p[1]})`).join('; ');
    }
    default: return typeof v === 'object' ? JSON.stringify(v) : String(v);
  }
}

export function initials(name) {
  return (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((s) => s[0].toUpperCase()).join('');
}

export function heatColor(v) {
  if (v == null) return { background: 'var(--surface-2)', color: 'var(--text-3)' };
  if (v >= 0.85) return { background: 'var(--ok)', color: '#fff' };
  if (v >= 0.7) return { background: 'var(--ok-soft)', color: 'var(--ok)' };
  if (v >= 0.5) return { background: 'var(--yellow-soft)', color: '#130e30' };
  if (v >= 0.3) return { background: 'var(--danger-soft)', color: 'var(--danger)' };
  return { background: 'var(--danger)', color: '#fff' };
}
