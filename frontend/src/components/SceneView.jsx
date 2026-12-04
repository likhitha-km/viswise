import { useState } from 'react';
import { createPortal } from 'react-dom';
import { Eye, EyeOff, Maximize2 } from 'lucide-react';

const TONE = { danger: '#ff6a55', ok: '#ffe228', info: '#ffffff', muted: 'rgba(255,255,255,.7)' };

// Floor metres to image pixels. Angled views carry a projective map; straight-down views a plain scale.
export function toPx(frame, x, y) {
  const h = frame.H;
  if (h) { const d = h[6] * x + h[7] * y + h[8]; return [(h[0] * x + h[1] * y + h[2]) / d, (h[3] * x + h[4] * y + h[5]) / d]; }
  return [frame.ox + x * frame.ppm, frame.oy + y * frame.ppm];
}

function Shapes({ evidence, frame, tags }) {
  const P = (x, y) => toPx(frame, x, y);
  const anchors = Object.fromEntries((tags || []).map((t) => [t.id, t.anchor]));
  const out = [];
  const label = (x, y, text, tone, key) => {
    const w = text.length * 11.5 + 18;
    out.push(
      <g key={`l${key}`} transform={`translate(${x}, ${y})`}>
        <rect x={-w / 2} y={-30} width={w} height={26} rx={13} fill={TONE[tone] || TONE.ok} />
        <text x={0} y={-12} textAnchor="middle" className="ev-label" style={{ fontSize: 17 }}>{text}</text>
      </g>,
    );
  };
  (evidence || []).forEach((e, i) => {
    const col = TONE[e.tone] || TONE.ok;
    if (e.type === 'highlight') {
      e.ids.forEach((id) => {
        const a = anchors[id];
        if (!a) return;
        out.push(<circle key={`h${i}${id}`} cx={a[0]} cy={a[1]} r={24} className="ev-halo" />);
        out.push(<circle key={`c${i}${id}`} cx={a[0]} cy={a[1]} r={24} className="ev-highlight" style={{ stroke: col }} />);
      });
    } else if (e.type === 'rect' && frame.H) {
      const [a, b, c, d] = e.bounds;
      const pts = [[a, b], [c, b], [c, d], [a, d]].map((p) => P(p[0], p[1]));
      out.push(<polygon key={`r${i}`} points={pts.map((p) => p.join(',')).join(' ')} className="ev-fill" style={{ stroke: col, fill: e.tone === 'danger' ? 'rgba(255,106,85,.22)' : 'rgba(255,226,40,.16)' }} />);
      if (e.label) label((pts[0][0] + pts[1][0]) / 2, Math.min(pts[0][1], pts[1][1]), e.label, e.tone, i);
    } else if (e.type === 'rect') {
      const [x0, y0] = P(e.bounds[0], e.bounds[1]); const [x1, y1] = P(e.bounds[2], e.bounds[3]);
      out.push(<rect key={`r${i}`} x={x0} y={y0} width={x1 - x0} height={y1 - y0} rx={6} className="ev-fill" style={{ stroke: col, fill: e.tone === 'danger' ? 'rgba(255,106,85,.22)' : 'rgba(255,226,40,.16)' }} />);
      if (e.label) label((x0 + x1) / 2, y0, e.label, e.tone, i);
    } else if (e.type === 'circle') {
      const [cx, cy] = P(e.x, e.y);
      const rx = (P(e.x + e.r, e.y)[0] - P(e.x - e.r, e.y)[0]) / 2;
      const ry = (P(e.x, e.y + e.r)[1] - P(e.x, e.y - e.r)[1]) / 2;
      out.push(<ellipse key={`ci${i}`} cx={cx} cy={cy} rx={rx} ry={ry} className="ev-fill" style={{ stroke: col, fill: e.tone === 'danger' ? 'rgba(255,106,85,.2)' : 'rgba(255,226,40,.14)' }} />);
      if (e.label) label(cx, cy - ry, e.label, e.tone, i);
    } else if (e.type === 'line') {
      const [x0, y0] = P(e.a[0], e.a[1]); const [x1, y1] = P(e.b[0], e.b[1]);
      out.push(<line key={`ln${i}`} x1={x0} y1={y0} x2={x1} y2={y1} className="ev-line" style={{ stroke: col, strokeDasharray: e.tone === 'muted' ? '10 8' : undefined }} />);
      if (e.label) label((x0 + x1) / 2, (y0 + y1) / 2, e.label, e.tone, i);
    } else if (e.type === 'path' && e.points?.length > 1) {
      const d = e.points.map((p, k) => { const [x, y] = P(p[0], p[1]); return `${k ? 'L' : 'M'}${x},${y}`; }).join(' ');
      out.push(<path key={`ph${i}`} d={d} className="ev-halo" />);
      out.push(<path key={`p${i}`} d={d} className="ev-path" style={{ stroke: col }} />);
      const last = P(...e.points[e.points.length - 1]);
      if (e.label) label(last[0], last[1], e.label, e.tone, i);
    } else if (e.type === 'polygon' && e.points?.length > 2) {
      const pts = e.points.map((p) => P(p[0], p[1]).join(',')).join(' ');
      out.push(<polygon key={`pg${i}`} points={pts} className="ev-fill" style={{ stroke: col, fill: 'rgba(255,106,85,.16)' }} />);
    }
  });
  return out;
}

export default function SceneView({ src, frame, evidence, tags, alt = 'Scene', showToggle = true, defaultOn = false, zoom = true, width }) {
  const [on, setOn] = useState(defaultOn);
  const [big, setBig] = useState(false);
  const hasEv = !!(evidence?.length && frame);
  const body = (inBig) => (
    <div className={`scene ${zoom && !inBig ? 'zoomable' : ''}`} onClick={zoom ? () => setBig(!inBig) : undefined}>
      <img src={width && !inBig ? `${src}?w=${width}` : src} alt={alt} loading="lazy" width={frame?.width} height={frame?.height} />
      {hasEv && on && (
        <svg className="overlay-svg" viewBox={`0 0 ${frame.width} ${frame.height}`} preserveAspectRatio="none" aria-hidden="true">
          <Shapes evidence={evidence} frame={frame} tags={tags} />
        </svg>
      )}
      {!inBig && (showToggle || zoom) && (
        <div className="scene-toolbar" onClick={(e) => e.stopPropagation()}>
          {hasEv && showToggle && (
            <button type="button" className="btn btn-sm" onClick={() => setOn(!on)} aria-pressed={on}>
              {on ? <EyeOff size={15} /> : <Eye size={15} />}{on ? 'Hide evidence' : 'Show evidence'}
            </button>
          )}
          {zoom && <button type="button" className="btn btn-sm btn-icon" onClick={() => setBig(true)} aria-label="Enlarge image"><Maximize2 size={15} /></button>}
        </div>
      )}
    </div>
  );
  return (
    <>
      {body(false)}
      {big && createPortal(
        <div className="overlay zoom-overlay" onClick={() => setBig(false)} role="dialog" aria-label="Enlarged image" onKeyDown={(e) => e.key === 'Escape' && setBig(false)} tabIndex={-1}>
          {body(true)}
        </div>, document.body)}
    </>
  );
}
