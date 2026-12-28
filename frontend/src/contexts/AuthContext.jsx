import { createContext, useContext, useEffect, useState } from 'react';
import { api, setAuthToken, setViewAs, viewingAs } from '../api/client.js';
import DottedSurface from '../components/DottedSurface.jsx';
import { isFestive } from '../utils/festive.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');             // /me failed without refusing the token (a 5xx, no network)
  const [transition, setTransition] = useState(null); // null | 'in' (sign-in) | 'out' (sign-out)
  const [tname, setTname] = useState('');             // name shown in the curtain greeting

  // Play the full-screen "grow" curtain. 1900ms must outlast the CSS animation
  // (~1.7s) in styles.css (.welcome-curtain).
  function runCurtain(kind, name) {
    setTname(name || '');
    setTransition(kind);
    setTimeout(() => setTransition(null), 1900);
  }

  // Sign in: start the curtain first, then flip the user ~once it has covered
  // the screen, so the gradient grows out of the real hero (no pop) and the
  // login -> dashboard route swap stays hidden behind the orange.
  function signIn(u) {
    setError('');
    runCurtain('in', u?.name);
    setTimeout(() => setUser(u), 650);
  }

  useEffect(() => {
    // `npm run dev` only: sign in via the backend's local bypass (DEV_LOGIN_EMAIL), also when a stored
    // token is refused (e.g. one from another backend). Production builds strip this; the endpoint 404s unless configured.
    function devLogin() {
      return api.post('/api/auth/dev-login', {}, { silent: true })
        .then((r) => { localStorage.setItem('scrm_token', r.token); setAuthToken(r.token); setUser(r.user); })
        .catch(() => {});
    }
    const token = localStorage.getItem('scrm_token');
    if (!token) {
      if (import.meta.env.DEV) { devLogin().finally(() => setLoading(false)); return; }
      setLoading(false); return;
    }
    setAuthToken(token);
    api.get('/api/auth/me', { silent: true })
      .then((r) => setUser(r.user))
      .catch((e) => {
        // Only a refused token (401) ends the session. A 5xx or a network failure (one database down, a deploy)
        // keeps it, so the next load signs in with it again; until then RequireAuth shows the error.
        if (e.status === 403 && viewingAs()) { setViewAs(''); return; }   // that person is gone, or you are no longer a super admin
        if (e.status !== 401) { setError(e.message); return; }
        localStorage.removeItem('scrm_token');
        setAuthToken(null);
        if (import.meta.env.DEV) return devLogin();
      })
      .finally(() => setLoading(false));
  }, []);

  // Rights can change while a tab stays open (a new role, a page switched on): read them again whenever you come back to the tab.
  useEffect(() => {
    function reread() {
      if (localStorage.getItem('scrm_token')) api.get('/api/auth/me', { silent: true }).then((r) => setUser((u) => u && r.user)).catch(() => {});
    }
    window.addEventListener('focus', reread);
    return () => window.removeEventListener('focus', reread);
  }, []);

  // Session killed server-side (any 401 while signed in) — drop auth immediately
  // so RequireAuth redirects to /login. No "Goodbye" curtain: this isn't a
  // deliberate sign-out, and the client's toast needs to stay readable.
  useEffect(() => {
    function onExpired() {
      localStorage.removeItem('scrm_token');
      setAuthToken(null);
      setUser(null);
    }
    window.addEventListener('auth:expired', onExpired);
    return () => window.removeEventListener('auth:expired', onExpired);
  }, []);

  async function login(path, body) {
    const r = await api.post(path, body);
    localStorage.setItem('scrm_token', r.token);
    setAuthToken(r.token);
    signIn(r.user);
    return r;
  }
  const loginWithGoogle = (idToken) => login('/api/auth/google', { id_token: idToken });
  const loginWithCode = (code) => login('/api/auth/google/code', { code });     // through Supply Forms' Google client (pages/Login.jsx)

  function logout() {
    runCurtain('out', user?.name);
    // Cover the dashboard first, then clear auth (which redirects to /login
    // behind the orange) so "Goodbye" plays over the dashboard, not the login.
    setTimeout(() => {
      localStorage.removeItem('scrm_token');
      setAuthToken(null);
      setUser(null);
    }, 650);
  }

  return (
    <AuthContext.Provider value={{ user, loading, error, loginWithGoogle, loginWithCode, logout }}>
      {children}
      {transition && (
        <div className={`welcome-curtain ${transition}`} aria-hidden="true">
          {/* The orange gradient that grows to fill the screen. */}
          <div className="wc-grad">
            {/* Full hero, kept intact (same content/layout as the login screen). */}
            <div className="login-hero wc-hero">
              <DottedSurface />
              <div className="lh-brand">
                <img src="/oh_full_logo.png" alt="Openhouse" />
              </div>
              <div>
                <h2>Supply CRM</h2>
                <p className="lh-sub">by Openhouse</p>
              </div>
              <div className="lh-sub">Supply · Internal portal</div>
            </div>
            <div className="wc-greeting">
              <span className="wc-hi">{transition === 'out' ? 'Goodbye :(' : (isFestive() ? 'Happy Diwali,' : 'Welcome back,')}</span>
              <span className="wc-name">{tname ? tname.split(' ')[0] : ''}</span>
            </div>
          </div>
          {/* Sign-out only: slides in from the right after "Goodbye" fades,
              rebuilding the login layout (orange hero left + white form right). */}
          <div className="wc-white" />
        </div>
      )}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

// What a person may open (`user.pages`) and change (`user.access`: page → 'read' | 'full') comes from the server, admins included
// (backend/services/access.py). Keys use '_' ('price_checks').
export const canOpen = (user, page) => user.pages.includes(page);
// Why they may not change anything on the page: the text to show, '' = they may. The level that counts is the page the action's API
// belongs to (require_page), not the page it is shown on: a flat's edits are 'units' wherever its popup opens.
// `?.`: between this frontend's deploy and the backend's there is no `access` yet, and read_only then says it all, as before.
export const lookOnly = (user, page) => (user.viewing_as || user.access?.[page] !== 'full' ? user.read_only : '');
