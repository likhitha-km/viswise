import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import { prefersReducedMotion, supportsScrollTimeline } from '../hooks/motion.js';

export function RevealHeading({ as: Tag = 'h2', text, parts, delay = 0, className = '', underlineEm = false, ...rest }) {
  const ref = useRef(null);
  const segments = useMemo(() => parts || [{ text: String(text ?? '') }], [parts, text]);
  const label = segments.map((s) => (s.br ? ' ' : s.text)).join('').replace(/\s+/g, ' ').trim();
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    let frame = 0;
    const measure = () => {
      let line = -1; let top = null;
      el.querySelectorAll('.sw').forEach((w) => {
        if (top === null || Math.abs(w.offsetTop - top) > 4) { line += 1; top = w.offsetTop; }
        w.style.setProperty('--line', String(line));
      });
    };
    measure();
    const ro = new ResizeObserver(() => { cancelAnimationFrame(frame); frame = requestAnimationFrame(measure); });
    ro.observe(el);
    return () => { ro.disconnect(); cancelAnimationFrame(frame); };
  }, [label]);
  let key = 0;
  const content = [];
  for (const seg of segments) {
    if (seg.br) { content.push(<br key={`b${key++}`} />); continue; }
    const nodes = seg.text.split(/(\s+)/).map((w) => (!w ? null : /^\s+$/.test(w) ? ' '
      : <span className="sw" key={`w${key++}`} aria-hidden="true"><span>{w}</span></span>));
    if (seg.em) content.push(<em key={`e${key++}`}>{nodes}{underlineEm && <span className="accent-underline" aria-hidden="true" />}</em>);
    else content.push(...nodes);
  }
  return <Tag ref={ref} className={`split-heading ${className}`.trim()} data-reveal="split" aria-label={label} style={{ '--d': `${delay}ms` }} {...rest}>{content}</Tag>;
}

export function ChapterHead({ num, kicker, title, lede, id }) {
  return (
    <header className="chapter-head" id={id}>
      <span className="chapter-num" aria-hidden="true">{num}</span>
      <span className="chapter-kicker"><span className="chapter-rule" aria-hidden="true" />{kicker}</span>
      <RevealHeading as="h2" text={title} />
      {lede && <p className="chapter-lede" data-reveal="fade" style={{ '--d': '240ms' }}>{lede}</p>}
    </header>
  );
}

const WASH = { home: ['58vw', '-34vmax'], build: ['-22vmax', '18vh'], results: ['50vw', '28vh'], settings: ['-18vmax', '-30vmax'] };
export function SceneBackdrop({ scene = 'home' }) {
  const [x, y] = WASH[scene] || WASH.home;
  return (
    <div className="scene-backdrop" aria-hidden="true">
      <div className="scene-wash" style={{ '--wx': x, '--wy': y }} />
    </div>
  );
}

export function ReadingProgress() {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      el.style.display = max < 240 ? 'none' : '';
    });
    ro.observe(document.body);
    if (supportsScrollTimeline()) return () => ro.disconnect();
    let frame = 0;
    const onScroll = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const max = document.documentElement.scrollHeight - window.innerHeight;
        el.style.setProperty('--p', String(max > 0 ? window.scrollY / max : 0));
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => { ro.disconnect(); window.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, []);
  return <div className="reading-progress" ref={ref} aria-hidden="true"><span /></div>;
}

export function CursorTrail() {
  const ref = useRef(null);
  useEffect(() => {
    if (prefersReducedMotion() || !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return undefined;
    const canvas = ref.current;
    const ctx = canvas.getContext('2d');
    // A dotted line drawn along the pointer's real path. Dots sit at fixed distances along the path
    // (so they do not slide or shimmer), start right behind the pointer, fade towards the tail and
    // retract smoothly when the pointer stops.
    const SPACING = 11, GAP = 9, MAX_LEN = 200, LIFE = 520, R = 2.4;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    let hist = []; // page coordinates with cumulative distance: { x, y, t, d }
    let raf = 0; let ink = '19, 14, 48'; let halo = '249, 251, 242';
    const readColours = () => {
      const cs = getComputedStyle(document.documentElement);
      ink = cs.getPropertyValue('--trail').trim() || ink;
      halo = cs.getPropertyValue('--trail-halo').trim() || halo;
    };
    readColours();
    const themeWatch = new MutationObserver(readColours);
    themeWatch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    const size = () => {
      canvas.width = Math.round(innerWidth * dpr); canvas.height = Math.round(innerHeight * dpr);
      canvas.style.width = `${innerWidth}px`; canvas.style.height = `${innerHeight}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    size();
    const push = (cx, cy, t) => {
      const x = cx + scrollX; const y = cy + scrollY;
      const last = hist[hist.length - 1];
      if (last) {
        const step = Math.hypot(x - last.x, y - last.y);
        if (step < 0.5) { last.t = t; return; }
        if (step > 400) hist = []; // a jump, for example after leaving and re-entering the window
        else { hist.push({ x, y, t, d: last.d + step }); return; }
      }
      hist.push({ x, y, t, d: 0 });
    };
    const draw = () => {
      raf = 0;
      const now = performance.now();
      while (hist.length > 1 && now - hist[1].t > LIFE) hist.shift();
      const head = hist[hist.length - 1];
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      if (!head || hist.length < 2) { hist = head ? [head] : []; return; }
      // also limit the visible length behind the pointer
      const minD = head.d - MAX_LEN;
      while (hist.length > 2 && hist[1].d < minD) hist.shift();
      const ox = scrollX; const oy = scrollY;
      // first dot position: the largest multiple of SPACING at least GAP behind the head
      let dd = Math.floor((head.d - GAP) / SPACING) * SPACING;
      let j = hist.length - 1;
      const tail = hist[0];
      while (dd > tail.d && dd >= head.d - MAX_LEN) {
        while (j > 0 && hist[j - 1].d > dd) j--;
        const p = hist[j - 1] || tail; const q = hist[j];
        const span = q.d - p.d || 1;
        const k = (dd - p.d) / span;
        const x = p.x + (q.x - p.x) * k - ox; const y = p.y + (q.y - p.y) * k - oy;
        const t = p.t + (q.t - p.t) * k;
        const along = (head.d - dd) / MAX_LEN; // 0 at the pointer, 1 at the far end
        const age = Math.min(1, (now - t) / LIFE);
        const f = Math.max(0, (1 - along) * (1 - age * age));
        if (f > 0.02) {
          const r = 0.8 + R * f;
          ctx.beginPath(); ctx.arc(x, y, r + 1.4, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${halo}, ${0.55 * f})`; ctx.fill();
          ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${ink}, ${0.75 * f})`; ctx.fill();
        }
        dd -= SPACING;
      }
      raf = requestAnimationFrame(draw);
    };
    const kick = () => { if (!raf) raf = requestAnimationFrame(draw); };
    const onMove = (e) => {
      if (e.pointerType && e.pointerType !== 'mouse' && e.pointerType !== 'pen') return;
      const evs = e.getCoalescedEvents?.() || [];
      if (evs.length) evs.forEach((c) => push(c.clientX, c.clientY, performance.now()));
      else push(e.clientX, e.clientY, performance.now());
      kick();
    };
    const clear = () => { hist = []; ctx.clearRect(0, 0, innerWidth, innerHeight); };
    const onOut = (e) => { if (!e.relatedTarget) clear(); };
    const onScroll = () => kick();
    window.addEventListener('pointermove', onMove, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });
    document.addEventListener('mouseout', onOut);
    window.addEventListener('blur', clear);
    window.addEventListener('resize', size);
    return () => {
      window.removeEventListener('pointermove', onMove); window.removeEventListener('scroll', onScroll);
      document.removeEventListener('mouseout', onOut); window.removeEventListener('blur', clear); window.removeEventListener('resize', size);
      themeWatch.disconnect(); cancelAnimationFrame(raf);
    };
  }, []);
  return <canvas className="cursor-trail" ref={ref} aria-hidden="true" />;
}

export function FitWordmark({ text }) {
  const box = useRef(null);
  const span = useRef(null);
  useEffect(() => {
    const fit = () => {
      if (!box.current || !span.current) return;
      span.current.style.fontSize = '100px';
      const perPx = span.current.scrollWidth / 100;
      span.current.style.fontSize = `${Math.floor((box.current.clientWidth / perPx) * 0.99)}px`;
    };
    fit();
    let w = 0;
    const ro = new ResizeObserver(([e]) => { if (Math.abs(e.contentRect.width - w) > 1) { w = e.contentRect.width; fit(); } });
    ro.observe(box.current);
    document.fonts?.ready?.then(fit);
    return () => ro.disconnect();
  }, [text]);
  return <div ref={box} aria-hidden="true"><span ref={span} className="wordmark" style={{ display: 'inline-block' }}>{text}</span></div>;
}
