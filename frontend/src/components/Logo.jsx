import { Link } from 'react-router-dom';

// The Viswise logo. Each image has a light and a dark version; the theme decides which one shows.
export function Mark({ size = 30, className = 'mark' }) {
  return (
    <span className={`brand-img ${className}`} style={{ width: size, height: size }} aria-hidden="true">
      <img src="/brand/mark.png" alt="" className="for-light" width={size} height={size} />
      <img src="/brand/mark-dark.png" alt="" className="for-dark" width={size} height={size} />
    </span>
  );
}

export default function Logo({ to = '/', height = 34, word = true }) {
  return (
    <Link to={to} className="logo" style={{ '--logo-h': `${height}px` }} aria-label="Viswise home">
      {word ? (
        <span className="brand-img full" aria-hidden="true">
          <img src="/brand/logo.png" alt="" className="for-light" />
          <img src="/brand/logo-dark.png" alt="" className="for-dark" />
        </span>
      ) : null}
      <Mark size={height} className={`mark ${word ? 'compact-only' : ''}`} />
    </Link>
  );
}
