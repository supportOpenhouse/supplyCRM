import React, { lazy, Suspense } from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { GoogleOAuthProvider } from '@react-oauth/google';
import { EMBEDDED } from './api/client.js';
import App from './App.jsx';
import { AuthProvider } from './contexts/AuthContext.jsx';
import { ThemeProvider } from './contexts/ThemeContext.jsx';
import './styles.css';

const PriceCheckEmbed = lazy(() => import('./pages/PriceCheckEmbed.jsx'));
const clientId = import.meta.env.VITE_GOOGLE_OAUTH_CLIENT_ID || '';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {EMBEDDED ? <BrowserRouter><Suspense fallback={null}><PriceCheckEmbed /></Suspense></BrowserRouter> : (
      <GoogleOAuthProvider clientId={clientId}>
        <BrowserRouter>
          <ThemeProvider>
            <AuthProvider>
              <App />
            </AuthProvider>
          </ThemeProvider>
        </BrowserRouter>
      </GoogleOAuthProvider>
    )}
  </React.StrictMode>
);
