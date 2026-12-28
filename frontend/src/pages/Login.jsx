import { useEffect, useState } from 'react';
import { GoogleLogin } from '@react-oauth/google';
import { Navigate, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import DottedSurface from '../components/DottedSurface.jsx';
import { api } from '../api/client.js';
import { isFestive } from '../utils/festive.js';
import { toast } from '../utils/toast.js';

// Sign-in through Supply Forms' Google client (backend api/auth.py google_code), used once the server has it: Google sends the person back
// to /login?code=…&state=… after they allowed Gmail and Calendar, as Forms' own sign-in asks (offline + consent, so a lasting permission comes back).
const PENDING = 'scrm_google_signin';     // { state, dest } while they are at Google
let used = null;                          // a code works once; React's development mode runs effects twice

function toGoogle(client, dest) {
  const state = crypto.randomUUID();
  sessionStorage.setItem(PENDING, JSON.stringify({ state, dest }));
  window.location.assign(`https://accounts.google.com/o/oauth2/v2/auth?${new URLSearchParams({
    client_id: client.client_id, redirect_uri: `${window.location.origin}/login`, response_type: 'code', scope: client.scope, state,
    access_type: 'offline', prompt: 'consent' })}`);
}

export default function Login() {
  const { user, loginWithGoogle, loginWithCode } = useAuth();
  const [error, setError] = useState(null);
  const nav = useNavigate();
  // RequireAuth stashes where the user was headed; fall back to Home.
  const from = useLocation().state?.from || '/';
  const [dest, setDest] = useState(from);
  const [client, setClient] = useState(null);     // null = not known yet, {} = the plain Google button

  useEffect(() => {
    api.get('/api/auth/google/client', { silent: true }).then(setClient).catch(() => setClient({}));
    const q = new URLSearchParams(window.location.search);
    if (!q.has('state') || used === q.get('state')) return;
    used = q.get('state');
    const pending = JSON.parse(sessionStorage.getItem(PENDING) || 'null');
    sessionStorage.removeItem(PENDING);
    window.history.replaceState(window.history.state, '', '/login');
    if (!q.has('code') || pending?.state !== q.get('state')) { setError('Google sign-in was not finished. Please try again.'); return; }
    setDest(pending.dest);
    loginWithCode(q.get('code'))
      .then((r) => { if (r.google_missing) toast('Gmail was not allowed, so form mails can’t go out from your account. Sign in again and tick it.', 'error'); })
      .catch((e) => setError(e.data?.error || e.message));
  }, []);

  if (user) return <Navigate to={dest} replace />;

  async function handleSuccess(cred) {
    setError(null);
    try {
      await loginWithGoogle(cred.credential);
      nav(dest, { replace: true });
    } catch (e) {
      setError(e.data?.error || e.message);
    }
  }

  return (
    <div className="login-page">
      <div className="login-hero">
        <DottedSurface />
        <div className="lh-brand">
          <img src="/oh_full_logo.png" alt="Openhouse" />
        </div>
        <div>
          <h2>Supply CRM</h2>
          <p className="lh-sub">
            by Openhouse
          </p>
        </div>
        <div className="lh-sub">Supply · Internal portal</div>
      </div>

      <div className="login-panel">
        <div className="login-card">
          {/* Festive (Diwali) — see the "festive" block in styles.css. */}
          {isFestive() && <img className="lc-fireworks" src="/festive/fireworks.webp" alt="" aria-hidden="true" fetchpriority="low" decoding="async" />}
          <h1>{isFestive() ? 'Happy Diwali' : 'Welcome back'}</h1>
          <p className="login-hint">
            Sign in with your <strong>@openhouse.in</strong> Google account.
          </p>

          <div className="login-google">
            {client?.client_id ? <button type="button" className="btn btn-primary" onClick={() => toGoogle(client, dest)}>Sign in with Google</button> : client && <GoogleLogin
              onSuccess={handleSuccess}
              onError={() => setError('Google sign-in failed')}
              theme="filled_black"
              shape="pill"
              text="signin_with"
              useOneTap={false}
            />}
          </div>

          {error && <div className="login-error">{error}</div>}
        </div>
      </div>
    </div>
  );
}
