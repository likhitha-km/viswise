import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../hooks/motion.js';

export default function ThemeToggle({ className = '' }) {
  const [, setTheme, effective] = useTheme();
  const dark = effective === 'dark';
  const label = dark ? 'Switch to light theme' : 'Switch to dark theme';
  return (
    <button type="button" className={`btn btn-ghost btn-icon theme-toggle ${className}`} onClick={() => setTheme(dark ? 'light' : 'dark')} aria-label={label} title={label}>
      {dark ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  );
}
