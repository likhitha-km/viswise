import { Link } from 'react-router-dom';
import { useAuth } from '../auth.jsx';

export default function NotFound() {
  const { me } = useAuth();
  return (
    <div className="not-found" data-reveal>
      <div className="code">404</div>
      <h1 className="serif">This page is not on the floor plan</h1>
      <p className="text-2">The link may be old, or the item was removed.</p>
      <div className="row" style={{ justifyContent: 'center' }}>
        <Link to="/" className="btn btn-primary">{me ? 'Go home' : 'Go to the start'}</Link>
        {me && <Link to="/tests" className="btn">See tests</Link>}
      </div>
    </div>
  );
}
