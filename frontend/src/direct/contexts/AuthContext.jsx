// Adapter, not a copy: Direct's useAuth() for the copied screens, on top of this app's sign-in.
// `user` is Direct's own user (/api/direct/auth/me: id, email, name, role, cities, society, micro_market).
// The token is the app's own (one client core, ../../api/client.js): nothing to hand over here.
import { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../api/client.js';
import { useAuth as useAppAuth } from '../../contexts/AuthContext.jsx';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const { logout } = useAppAuth();
  const [state, setState] = useState({ user: null, loading: true, error: '' });

  useEffect(() => {
    api.get('/api/auth/me')
      .then((r) => setState({ user: r.user, loading: false, error: '' }))
      .catch((e) => setState({ user: null, loading: false, error: e.message }));
  }, []);

  return <AuthContext.Provider value={{ ...state, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
