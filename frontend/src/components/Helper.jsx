import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Compass, Send, X } from 'lucide-react';
import { api } from '../api.js';

const STARTERS = ['What can my role do?', 'How do I test my own photos?', 'How do I start an evaluation?', 'Where do I share a report?'];

// Renders the assistant's reply: [label](/path) becomes an in-app link, **text** becomes bold, line breaks are kept.
function Answer({ text, onGo }) {
  return text.split(/(\[[^\]]+\]\(\/[^)\s]*\)|\*\*[^*]+\*\*)/g).map((p, i) => {
    const link = p.match(/^\[([^\]]+)\]\((\/[^)\s]*)\)$/);
    if (link) return <Link key={i} to={link[2]} onClick={onGo}>{link[1]}</Link>;
    const bold = p.match(/^\*\*([^*]+)\*\*$/);
    if (bold) return <strong key={i}>{bold[1]}</strong>;
    return <span key={i}>{p.replace(/^#+\s*/gm, '').replace(/^\s*[-*]\s+/gm, '• ')}</span>;
  });
}

export default function Helper() {
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState([]);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  const input = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [msgs, busy]);
  useEffect(() => { if (open) input.current?.focus(); }, [open]);
  const ask = async (text) => {
    const question = (text ?? q).trim();
    if (!question || busy) return;
    setQ(''); setBusy(true);
    setMsgs((m) => [...m, { who: 'me', text: question }]);
    try {
      const history = msgs.filter((m) => !m.error).slice(-10).map((m) => ({ role: m.who === 'me' ? 'user' : 'assistant', text: m.text.slice(0, 2000) }));
      const r = await api.post('/api/help', { question: question.slice(0, 500), page: loc.pathname, history });
      setMsgs((m) => [...m, { who: 'bot', text: r.answer }]);
    } catch (e) {
      setMsgs((m) => [...m, { who: 'bot', error: true, text: e.message || 'Something went wrong. Please try again.' }]);
    } finally { setBusy(false); }
  };
  return (
    <div className="helper no-print">
      {open && (
        <section className="helper-panel" role="dialog" aria-label="Find my way" onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
          <header className="helper-head">
            <span className="row-sm"><Compass size={18} /><strong>Find my way</strong></span>
            <button type="button" className="icon-btn" aria-label="Close" onClick={() => setOpen(false)}><X size={18} /></button>
          </header>
          <div className="helper-body" aria-live="polite">
            <p className="helper-msg bot">Ask where something is, how to do something, or what your role allows.</p>
            {msgs.length === 0 && (
              <div className="helper-starters">
                {STARTERS.map((s) => <button key={s} type="button" className="chip" onClick={() => ask(s)}>{s}</button>)}
              </div>
            )}
            {msgs.map((m, i) => <p key={i} className={`helper-msg ${m.who}${m.error ? ' error' : ''}`}>{m.who === 'bot' ? <Answer text={m.text} onGo={() => setOpen(false)} /> : m.text}</p>)}
            {busy && <p className="helper-msg bot muted">Thinking…</p>}
            <div ref={end} />
          </div>
          <form className="helper-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
            <input ref={input} className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask a question" maxLength={500} aria-label="Your question" />
            <button type="submit" className="btn btn-primary" disabled={busy || !q.trim()} aria-label="Send"><Send size={16} /></button>
          </form>
        </section>
      )}
      <button type="button" className="helper-fab" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? <X size={20} /> : <Compass size={20} />}<span>{open ? 'Close' : 'Find my way'}</span>
      </button>
    </div>
  );
}
