import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, setUnauthorizedHandler } from './api.js';

const AuthCtx = createContext(null);
const CatalogCtx = createContext(null);

export function AuthProvider({ children }) {
  const [me, setMe] = useState(undefined); // undefined = loading, null = signed out
  const [liveDemo, setLiveDemo] = useState(false);
  const refresh = useCallback(async () => {
    try { const d = await api.get('/api/auth/state'); setLiveDemo(!!d.live_demo); setMe(d.signed_in ? d : null); } catch { setMe(null); }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => { setUnauthorizedHandler(() => setMe(null)); }, []);

  const value = useMemo(() => ({
    me, refresh, liveDemo,
    can: (perm) => !!me?.permissions?.includes(perm),
    signIn: async (email, password) => { const d = await api.post('/api/auth/login', { email, password }); setMe(d); return d; },
    signUp: async (body) => { const d = await api.post('/api/auth/signup', body); setMe(d); return d; },
    demo: async (role) => { const d = await api.post('/api/auth/demo', { role }); setMe(d); return d; },
    signOut: async () => { try { await api.post('/api/auth/logout'); } finally { setMe(null); } },
    switchWorkspace: async (id) => { const d = await api.post('/api/auth/switch', { workspace_id: id }); setMe(d); return d; },
    setMe,
  }), [me, refresh, liveDemo]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}
export const useAuth = () => useContext(AuthCtx);

export function CatalogProvider({ children }) {
  const [cat, setCat] = useState(null);
  useEffect(() => { api.get('/api/catalog').then(setCat).catch(() => setCat(null)); }, []);
  return <CatalogCtx.Provider value={cat}>{children}</CatalogCtx.Provider>;
}
export const useCatalog = () => useContext(CatalogCtx);

export const ROLE_NAMES = { owner: 'Owner', engineer: 'Engineer', reviewer: 'Reviewer', viewer: 'Viewer' };
