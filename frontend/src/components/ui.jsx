import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from 'lucide-react';
import { useAnimatedClose } from '../hooks/motion.js';

export function Button({ variant = '', size = '', icon: Icon, iconRight: IconRight, loading, children, className = '', ...rest }) {
  const cls = ['btn', variant && `btn-${variant}`, size && `btn-${size}`, !children && 'btn-icon', className].filter(Boolean).join(' ');
  return (
    <button type="button" className={cls} disabled={loading || rest.disabled} {...rest}>
      {loading ? <Loader2 size={16} className="spin" aria-hidden="true" /> : Icon && <Icon size={size === 'sm' ? 15 : 17} strokeWidth={2.1} aria-hidden="true" />}
      {children}
      {IconRight && !loading && <IconRight size={16} strokeWidth={2.1} className="arrow" aria-hidden="true" />}
    </button>
  );
}

export function Card({ title, icon: Icon, actions, children, className = '', pad = true, accent, ...rest }) {
  return (
    <section className={`card ${accent ? `card-accent ${accent === true ? '' : accent}` : ''} ${className}`} {...rest}>
      {title && (
        <header className="card-head">
          <h3>{Icon && <span className="card-icon"><Icon size={16} strokeWidth={2.2} /></span>}{title}</h3>
          {actions && <div className="row-sm">{actions}</div>}
        </header>
      )}
      {pad ? <div className="card-body">{children}</div> : children}
    </section>
  );
}

export function Badge({ tone = '', children, dot, className = '', ...rest }) {
  return <span className={`badge ${tone} ${className}`} {...rest}>{dot && <span className="dot" />}{children}</span>;
}

export function Alert({ tone = '', title, children, icon, action }) {
  const Icon = icon || { warn: AlertTriangle, danger: XCircle, ok: CheckCircle2 }[tone] || Info;
  return (
    <div className={`alert ${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
      <Icon size={18} strokeWidth={2.2} aria-hidden="true" />
      <div className="grow">{title && <div className="alert-title">{title}</div>}<div>{children}</div></div>
      {action}
    </div>
  );
}

export function Skeleton({ h = 18, w = '100%', r, style }) {
  return <div className="skeleton" style={{ height: h, width: w, borderRadius: r, ...style }} aria-hidden="true" />;
}

export function SkeletonCards({ n = 3, h = 140 }) {
  return <div className="grid grid-3">{Array.from({ length: n }, (_, i) => <Skeleton key={i} h={h} r={24} />)}</div>;
}

export function Empty({ art = 'empty-data', title, children, action }) {
  return (
    <div className="empty" data-reveal>
      {art && <div className="art"><img src={`/img/art/${art}.svg`} alt="" loading="lazy" /></div>}
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  if (error?.status === 404) return <Empty art="empty-review" title="We could not find that">It may have been removed, or you may not have access to it.</Empty>;
  return (
    <Alert tone="danger" title="This did not load" action={onRetry && <Button size="sm" onClick={() => onRetry()}>Try again</Button>}>
      {error?.message || 'Something went wrong.'}
    </Alert>
  );
}

export function Spinner({ size = 18, label = 'Loading' }) {
  return <Loader2 size={size} className="spin" aria-label={label} />;
}

export function PageLoading() {
  return (
    <div className="stack-lg" aria-busy="true">
      <Skeleton h={44} w="40%" r={14} />
      <Skeleton h={18} w="60%" />
      <SkeletonCards />
      <Skeleton h={280} r={24} />
    </div>
  );
}

/* ---------- overlay plumbing ---------- */
function useEscape(handler, active = true) {
  useEffect(() => {
    if (!active) return undefined;
    const fn = (e) => { if (e.key === 'Escape') handler(); };
    window.addEventListener('keydown', fn);
    return () => window.removeEventListener('keydown', fn);
  }, [handler, active]);
}

function useFocusTrap(ref, active = true) {
  useEffect(() => {
    if (!active || !ref.current) return undefined;
    const prev = document.activeElement;
    const el = ref.current;
    const sel = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    const first = el.querySelector('[autofocus]') || el.querySelector(sel);
    (first || el).focus({ preventScroll: true });
    const onKey = (e) => {
      if (e.key !== 'Tab') return;
      const items = [...el.querySelectorAll(sel)].filter((x) => x.offsetParent !== null);
      if (!items.length) return;
      const a = items[0]; const z = items[items.length - 1];
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
      else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
    };
    el.addEventListener('keydown', onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { el.removeEventListener('keydown', onKey); document.body.style.overflow = prevOverflow; prev?.focus?.({ preventScroll: true }); };
  }, [ref, active]);
}

export function Modal({ open, onClose, title, children, footer, wide, labelledBy }) {
  if (!open) return null;
  return <ModalInner onClose={onClose} title={title} footer={footer} wide={wide} labelledBy={labelledBy}>{children}</ModalInner>;
}

function ModalInner({ onClose, title, children, footer, wide }) {
  const [closing, close] = useAnimatedClose(onClose);
  const ref = useRef(null);
  useEscape(close);
  useFocusTrap(ref);
  return createPortal(
    <div className={`overlay ${closing ? 'is-closing' : ''}`} onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : undefined} ref={ref} tabIndex={-1}>
        <div className="modal-head">
          <h2>{title}</h2>
          <Button variant="ghost" size="sm" icon={X} onClick={close} aria-label="Close" />
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>, document.body);
}

export function Drawer({ open, onClose, title, subtitle, children, actions }) {
  if (!open) return null;
  return <DrawerInner onClose={onClose} title={title} subtitle={subtitle} actions={actions}>{children}</DrawerInner>;
}

function DrawerInner({ onClose, title, subtitle, children, actions }) {
  const [closing, close] = useAnimatedClose(onClose);
  const ref = useRef(null);
  useEscape(close);
  useFocusTrap(ref);
  return createPortal(
    <div className={`overlay drawer-overlay ${closing ? 'is-closing' : ''}`} onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : 'Details'} ref={ref} tabIndex={-1}>
        <div className="drawer-head">
          <div className="grow">
            {subtitle && <div className="eyebrow" style={{ marginBottom: 6 }}>{subtitle}</div>}
            <h2 style={{ fontSize: 24 }}>{title}</h2>
          </div>
          <div className="row-sm">{actions}<Button variant="ghost" size="sm" icon={X} onClick={close} aria-label="Close" /></div>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>, document.body);
}

export function Confirm({ open, title, children, confirmLabel = 'Confirm', tone = 'dark', onConfirm, onClose, busy }) {
  return (
    <Modal open={open} onClose={onClose} title={title}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant={tone} loading={busy} onClick={onConfirm}>{confirmLabel}</Button></>}>
      <div className="text-2">{children}</div>
    </Modal>
  );
}

export function Dropdown({ trigger, children, align = 'right', label }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);
  return (
    <div style={{ position: 'relative' }} ref={ref}>
      {trigger({ open, toggle: () => setOpen((o) => !o), 'aria-expanded': open, 'aria-haspopup': 'menu', 'aria-label': label })}
      {open && <div className="menu" role="menu" style={align === 'left' ? { left: 0, right: 'auto', transformOrigin: 'top left' } : undefined} onClick={(e) => { if (e.target.closest('.menu-item')) setOpen(false); }}>{children}</div>}
    </div>
  );
}

export function Tabs({ tabs, value, onChange, className = '' }) {
  const ref = useRef(null);
  const [ind, setInd] = useState(null);
  const [animated, setAnimated] = useState(false);
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return undefined;
    const measure = () => {
      const el = box.querySelector('.tab.active');
      setInd(el ? { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight } : null);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box);
    const t = requestAnimationFrame(() => setAnimated(true));
    return () => { ro.disconnect(); cancelAnimationFrame(t); };
  }, [value, tabs.length, tabs.map((t) => t.count).join(',')]); // eslint-disable-line react-hooks/exhaustive-deps
  const onKey = (e) => {
    const i = tabs.findIndex((t) => t.key === value);
    if (e.key === 'ArrowRight') { e.preventDefault(); onChange(tabs[(i + 1) % tabs.length].key); }
    if (e.key === 'ArrowLeft') { e.preventDefault(); onChange(tabs[(i - 1 + tabs.length) % tabs.length].key); }
  };
  return (
    <div className={`tabs ${ind ? 'has-indicator' : ''} ${animated ? 'is-animated' : ''} ${className}`} role="tablist" ref={ref} onKeyDown={onKey}>
      {ind && <span className="tab-indicator" aria-hidden="true" style={{ width: ind.w, height: ind.h, transform: `translate3d(${ind.x}px, ${ind.y}px, 0)` }} />}
      {tabs.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={value === t.key} tabIndex={value === t.key ? 0 : -1}
          className={`tab ${value === t.key ? 'active' : ''}`} onClick={() => onChange(t.key)}>
          {t.icon && <t.icon size={15} strokeWidth={2.2} aria-hidden="true" />}{t.label}{t.count != null && t.count !== 0 && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Seg({ options, value, onChange, label }) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} className={value === o.value ? 'on' : ''} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Switch({ checked, onChange, label, disabled, id }) {
  return (
    <label className="switch" title={label}>
      <input type="checkbox" id={id} checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} aria-label={label} />
      <span className="track" /><span className="knob" />
    </label>
  );
}

export function Field({ label, hint, error, children, htmlFor }) {
  return (
    <div className="field">
      {label && <label htmlFor={htmlFor}>{label}</label>}
      {children}
      {error ? <div className="error-text" role="alert">{error}</div> : hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function Metric({ label, value, sub, icon: Icon, tone }) {
  return (
    <div className="metric" style={tone ? { background: `var(--${tone}-soft)` } : undefined}>
      <div className="metric-label">{Icon && <Icon size={15} strokeWidth={2.2} style={{ marginTop: 2, flex: 'none' }} />}{label}</div>
      <div className="metric-value">{value}</div>
      {sub && <div className="metric-sub">{sub}</div>}
    </div>
  );
}

export function Progress({ value, tone, label }) {
  const v = Math.max(0, Math.min(1, value || 0));
  return <div className={`progress ${tone || ''}`} role="progressbar" aria-valuenow={Math.round(v * 100)} aria-valuemin={0} aria-valuemax={100} aria-label={label}><span style={{ width: `${v * 100}%` }} /></div>;
}

export function Pager({ total, offset, limit, onChange }) {
  if (total <= limit) return null;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.ceil(total / limit);
  return (
    <div className="pager">
      <span>Showing {offset + 1} to {Math.min(total, offset + limit)} of {total}</span>
      <div className="row-sm">
        <Button size="sm" disabled={page <= 1} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</Button>
        <span className="small">Page {page} of {pages}</span>
        <Button size="sm" disabled={page >= pages} onClick={() => onChange(offset + limit)}>Next</Button>
      </div>
    </div>
  );
}

/* ---------- toasts ---------- */
const ToastCtx = createContext(null);
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((message, tone = 'info') => {
    const id = Math.random().toString(36).slice(2);
    setItems((xs) => [...xs.slice(-3), { id, message, tone }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === 'error' ? 6500 : 3500);
  }, []);
  const api = useCallback((m) => push(m, 'info'), [push]);
  api.ok = (m) => push(m, 'ok');
  api.error = (e) => push(typeof e === 'string' ? e : e?.message || 'Something went wrong.', 'error');
  return (
    <ToastCtx.Provider value={api}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.tone === 'error' ? 'error' : ''}`}>
            {t.tone === 'error' ? <XCircle size={18} /> : t.tone === 'ok' ? <CheckCircle2 size={18} color="#ffe228" /> : <Info size={18} />}
            <span className="grow">{t.message}</span>
            <button type="button" aria-label="Dismiss" onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))}><X size={15} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(null);
  const run = useCallback(async (key, fn, okMessage) => {
    setBusy(key);
    try { const r = await fn(); if (okMessage) toast.ok(typeof okMessage === 'function' ? okMessage(r) : okMessage); return r; }
    catch (e) { toast.error(e); return undefined; }
    finally { setBusy(null); }
  }, [toast]);
  return [busy, run];
}

export function CopyField({ value, label = 'Link' }) {
  const toast = useToast();
  return (
    <div className="row-sm" style={{ flexWrap: 'nowrap' }}>
      <input className="input mono" readOnly value={value} aria-label={label} onFocus={(e) => e.target.select()} style={{ fontSize: 13 }} />
      <Button onClick={async () => { try { await navigator.clipboard.writeText(value); toast.ok('Copied.'); } catch { toast.error('Copy did not work. Select the text and copy it.'); } }}>Copy</Button>
    </div>
  );
}
