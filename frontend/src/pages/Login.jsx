import { useState } from 'react';
import { GoogleLogin } from '@react-oauth/google';
import { Navigate, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import DottedSurface from '../components/DottedSurface.jsx';
import { isFestive } from '../utils/festive.js';

export default function Login() {
  const { user, loginWithGoogle } = useAuth();
  const [error, setError] = useState(null);
  const nav = useNavigate();
  // RequireAuth stashes where the user was headed; fall back to Home.
  const dest = useLocation().state?.from || '/';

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
            <GoogleLogin
              onSuccess={handleSuccess}
              onError={() => setError('Google sign-in failed')}
              theme="filled_black"
              shape="pill"
              text="signin_with"
              useOneTap={false}
            />
          </div>

          {error && <div className="login-error">{error}</div>}
        </div>
      </div>
    </div>
  );
}
