// Adapter, not a copy: CP's useAuth() for the copied screens, on top of this app's sign-in (as ../../direct/contexts/AuthContext.jsx).
// `user` is CP's own staff user (/api/cp/me: CP's login payload, read from the live CP row on every request); `bootstrapping` is
// CP's name for "still asking". Sign-out is ours (`logout`). A 401 signs out through the shared client (our rule); anything else
// (403 = no CP staff row, a 5xx) leaves `user` null with the error, for PageState.
// What CP's AuthContext did that its screens rely on, done here when the CP user is read:
//  - setUser(): CP's auth.js keeps the user for getUser() (People, Schedule visit, Reassign RM and Unit details read it);
//  - when that user is not the one kept from before (another person signed in on this browser), clearSession() (their remembered
//    filters) and detailStore.clear() (their cached submission details) first: CP did both on its own sign-out, which ours
//    doesn't know about.
import { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../api/client.js';
import { clearSession, getUser, setUser } from '../auth.js';
import { detailStore } from '../components/submissions/submissionDetailStore.js';
import { useAuth as useAppAuth } from '../../contexts/AuthContext.jsx';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const { logout } = useAppAuth();
  const [state, setState] = useState({ user: null, bootstrapping: true, error: '' });

  useEffect(() => {
    api.me()
      .then(({ user }) => {
        if (getUser()?.id !== user.id) { detailStore.clear(); clearSession(); }
        setUser(user);
        setState({ user, bootstrapping: false, error: '' });
      })
      .catch((e) => setState({ user: null, bootstrapping: false, error: e.message }));
  }, []);

  return <AuthContext.Provider value={{ ...state, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within <AuthProvider>');
  return ctx;
}
