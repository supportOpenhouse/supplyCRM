import { lazy, Suspense } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { useAuth } from './contexts/AuthContext.jsx';
import TruckLoader from './components/TruckLoader.jsx';
import Layout from './components/Layout.jsx';
import Toaster from './components/Toaster.jsx';
import Login from './pages/Login.jsx';

const Analytics = lazy(() => import('./pages/Analytics.jsx'));
const Profile = lazy(() => import('./pages/Profile.jsx'));

const LEADERSHIP = ['manager']; // admin always passes

function RequireAuth({ children, roles }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="loader-block loader-block-page"><TruckLoader /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  // Admin always passes; otherwise the role must be in `roles`.
  if (roles && !roles.includes(user.role) && user.role !== 'admin') return <Navigate to="/profile" replace />;
  return children;
}

export default function App() {
  return (
    <>
      <Toaster />
      <Suspense fallback={<div className="loader-block loader-block-page"><TruckLoader /></div>}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<RequireAuth><Layout /></RequireAuth>}>
            <Route path="/analytics" element={<RequireAuth roles={LEADERSHIP}><Analytics /></RequireAuth>} />
            <Route path="/profile" element={<Profile />} />
          </Route>
          <Route path="*" element={<Navigate to="/analytics" replace />} />
        </Routes>
      </Suspense>
    </>
  );
}
