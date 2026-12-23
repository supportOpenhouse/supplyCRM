import { lazy, Suspense } from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { canOpen, useAuth } from './contexts/AuthContext.jsx';
import TruckLoader from './components/TruckLoader.jsx';
import Layout from './components/Layout.jsx';
import Toaster from './components/Toaster.jsx';
import Login from './pages/Login.jsx';

const Home = lazy(() => import('./pages/Home.jsx'));
const Performance = lazy(() => import('./pages/Performance.jsx'));
const PriceChecks = lazy(() => import('./pages/PriceChecks.jsx'));
const Payouts = lazy(() => import('./pages/Payouts.jsx'));
const Analytics = lazy(() => import('./pages/Analytics.jsx'));
const Pipeline = lazy(() => import('./pages/Pipeline.jsx'));
const Units = lazy(() => import('./pages/Units.jsx'));
const Visits = lazy(() => import('./pages/Visits.jsx'));
const MatchReview = lazy(() => import('./pages/MatchReview.jsx'));
const Approvals = lazy(() => import('./pages/Approvals.jsx'));
const Partners = lazy(() => import('./pages/Partners.jsx'));
const PartnerPage = lazy(() => import('./pages/PartnerPage.jsx'));
const UnitPage = lazy(() => import('./pages/UnitPage.jsx'));
const Logs = lazy(() => import('./pages/Logs.jsx'));
const Team = lazy(() => import('./pages/Team.jsx'));
const Profile = lazy(() => import('./pages/Profile.jsx'));

function RequireAuth({ children, page }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="loader-block loader-block-page"><TruckLoader /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (page && !canOpen(user, page)) return <Navigate to="/profile" replace />;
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
            <Route path="/home" element={<RequireAuth page="home"><Home /></RequireAuth>} />
            <Route path="/performance" element={<RequireAuth page="performance"><Performance /></RequireAuth>} />
            <Route path="/analytics" element={<RequireAuth page="analytics"><Analytics /></RequireAuth>} />
            <Route path="/pipeline" element={<RequireAuth page="pipeline"><Pipeline /></RequireAuth>} />
            <Route path="/units" element={<RequireAuth page="units"><Units /></RequireAuth>} />
            <Route path="/units/:ref" element={<RequireAuth page="units"><UnitPage /></RequireAuth>} />
            <Route path="/visits" element={<RequireAuth page="visits"><Visits /></RequireAuth>} />
            <Route path="/price-checks" element={<RequireAuth page="price_checks"><PriceChecks /></RequireAuth>} />
            <Route path="/match-review" element={<RequireAuth page="match_review"><MatchReview /></RequireAuth>} />
            <Route path="/approvals" element={<RequireAuth page="approvals"><Approvals /></RequireAuth>} />
            <Route path="/payouts" element={<RequireAuth page="payouts"><Payouts /></RequireAuth>} />
            <Route path="/partners" element={<RequireAuth page="partners"><Partners /></RequireAuth>} />
            <Route path="/partners/:code" element={<RequireAuth page="partners"><PartnerPage /></RequireAuth>} />
            <Route path="/logs" element={<RequireAuth page="logs"><Logs /></RequireAuth>} />
            <Route path="/team" element={<RequireAuth page="team"><Team /></RequireAuth>} />
            <Route path="/profile" element={<Profile />} />
          </Route>
          <Route path="*" element={<Navigate to="/home" replace />} />
        </Routes>
      </Suspense>
    </>
  );
}
