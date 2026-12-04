import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

const MQ = '(prefers-reduced-motion: reduce)';
export const prefersReducedMotion = () => typeof window !== 'undefined' && !!window.matchMedia?.(MQ).matches;
export const supportsScrollTimeline = () => typeof CSS !== 'undefined' && !!CSS.supports?.('animation-timeline: scroll()');

export function useRevealObserver() {
  useEffect(() => {
    const root = document.documentElement;
    if (prefersReducedMotion() || !('IntersectionObserver' in window)) { root.classList.remove('motion-ready'); return undefined; }
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); }
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.06 });
    const SEL = '[data-reveal], [data-reveal-stagger], .chapter-head';
    const taken = new WeakSet();
    const take = (el) => {
      if (taken.has(el) || el.classList.contains('is-in')) return;
      taken.add(el);
      if (el.hasAttribute('data-reveal-stagger')) [...el.children].forEach((c, i) => c.style.setProperty('--i', String(i)));
      io.observe(el);
    };
    const scan = (n) => { if (n.nodeType !== 1) return; if (n.matches?.(SEL)) take(n); n.querySelectorAll?.(SEL).forEach(take); };
    scan(document.body);
    root.classList.add('motion-ready');
    const mo = new MutationObserver((muts) => {
      for (const m of muts) {
        m.addedNodes.forEach(scan);
        if (m.target.nodeType === 1 && m.target.hasAttribute?.('data-reveal-stagger')) {
          [...m.target.children].forEach((c, i) => c.style.setProperty('--i', String(i)));
          if (m.target.classList.contains('is-in')) [...m.target.children].forEach((c) => { c.style.animation = 'none'; });
        }
      }
    });
    mo.observe(document.body, { childList: true, subtree: true });
    return () => { io.disconnect(); mo.disconnect(); };
  }, []);
}

export function useCountUp(target, start, duration = 700) {
  const [value, setValue] = useState(() => (prefersReducedMotion() ? target : 0));
  const done = useRef(false);
  useEffect(() => {
    if (target == null) return undefined;
    if (prefersReducedMotion() || done.current) { setValue(target); return undefined; }
    if (!start) { setValue(0); return undefined; }
    let raf = 0; const t0 = performance.now();
    const tick = (t) => {
      const k = Math.min(1, (t - t0) / duration);
      setValue(Math.round(target * (1 - (1 - k) ** 3)));
      if (k < 1) raf = requestAnimationFrame(tick); else done.current = true;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, start, duration]);
  return value;
}

export function useInView(ref, { rootMargin = '0px 0px -10% 0px' } = {}) {
  const [inView, setInView] = useState(() => prefersReducedMotion() || typeof IntersectionObserver === 'undefined');
  useEffect(() => {
    if (inView || !ref.current) return undefined;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setInView(true); io.disconnect(); } }, { rootMargin });
    io.observe(ref.current);
    return () => io.disconnect();
  }); // runs after every render so it attaches as soon as the element exists
  return inView;
}

export function useActiveChapter(ids) {
  const [active, setActive] = useState(ids[0] || null);
  const key = ids.join('|');
  useEffect(() => {
    const visible = new Map();
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) visible.set(e.target.id, e.isIntersecting);
      const cur = ids.filter((id) => visible.get(id));
      if (cur.length) setActive(cur[cur.length - 1]);
    }, { rootMargin: '-14% 0px -84% 0px', threshold: 0 });
    ids.forEach((id) => { const el = document.getElementById(id); if (el) io.observe(el); });
    let frame = 0;
    const onScroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) setActive(ids[ids.length - 1]);
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => { io.disconnect(); window.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return active;
}

export function useAnimatedClose(onClose, ms = 190) {
  const [closing, setClosing] = useState(false);
  const latest = useRef(onClose); latest.current = onClose;
  const close = useCallback(() => {
    if (prefersReducedMotion()) { latest.current?.(); return; }
    setClosing(true);
    setTimeout(() => latest.current?.(), ms);
  }, [ms]);
  return [closing, close];
}

// Theme: light by default; dark or "match my device" only when chosen. One shared value keeps
// every switch on the page in step, and other tabs follow through the storage event.
const THEME_KEY = 'vs-theme';
const themeListeners = new Set();
const readThemePref = () => { try { const p = localStorage.getItem(THEME_KEY); return p === 'dark' || p === 'system' ? p : 'light'; } catch { return 'light'; } };
const darkMQ = () => (typeof window !== 'undefined' ? window.matchMedia?.('(prefers-color-scheme: dark)') : null);
const resolveTheme = (p) => (p === 'system' ? (darkMQ()?.matches ? 'dark' : 'light') : p);
let themePref = typeof window !== 'undefined' ? readThemePref() : 'light';
function applyTheme(fade) {
  const root = document.documentElement;
  if (fade && !prefersReducedMotion()) {
    root.classList.add('theme-fade');
    clearTimeout(applyTheme.t);
    applyTheme.t = setTimeout(() => root.classList.remove('theme-fade'), 420);
  }
  root.dataset.theme = resolveTheme(themePref);
  themeListeners.forEach((l) => l());
}
if (typeof window !== 'undefined') {
  darkMQ()?.addEventListener?.('change', () => { if (themePref === 'system') applyTheme(true); });
  window.addEventListener('storage', (e) => { if (e.key === THEME_KEY) { themePref = readThemePref(); applyTheme(true); } });
}
export function setThemePref(p) {
  themePref = p === 'dark' || p === 'system' ? p : 'light';
  try { localStorage.setItem(THEME_KEY, themePref); } catch { /* ignore */ }
  applyTheme(true);
}
export function useTheme() {
  const [, rerender] = useReducer((x) => x + 1, 0);
  useEffect(() => { themeListeners.add(rerender); return () => { themeListeners.delete(rerender); }; }, []);
  return [themePref, setThemePref, resolveTheme(themePref)];
}
