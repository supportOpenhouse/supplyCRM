import { lazy, Suspense } from 'react';
import { Routes, Route, Navigate, useLocation, useParams } from 'react-router-dom';
import { canOpen, useAuth } from './contexts/AuthContext.jsx';
import TruckLoader from './components/TruckLoader.jsx';
import Layout from './components/Layout.jsx';
import Toaster from './components/Toaster.jsx';
import PageState from './components/PageState.jsx';
import Login from './pages/Login.jsx';
import { DIRECT_PAGES } from './direct/pages.js';
import { CP_PAGES, CP_PUBLIC_ID } from './cp/pages.js';
import { FORMS_PAGES } from './forms/pages.js';

const Home = lazy(() => import('./pages/Home.jsx'));
const Performance = lazy(() => import('./pages/Performance.jsx'));
const PriceChecks = lazy(() => import('./pages/PriceChecks.jsx'));
const Payouts = lazy(() => import('./pages/Payouts.jsx'));
const Analytics = lazy(() => import('./pages/Analytics.jsx'));
const Units = lazy(() => import('./pages/Units.jsx'));
const Leads = lazy(() => import('./pages/Leads.jsx'));
const Visits = lazy(() => import('./pages/Visits.jsx'));
const MatchReview = lazy(() => import('./pages/MatchReview.jsx'));
const Approvals = lazy(() => import('./pages/Approvals.jsx'));
const Partners = lazy(() => import('./pages/Partners.jsx'));
const PartnerPage = lazy(() => import('./pages/PartnerPage.jsx'));
const UnitPage = lazy(() => import('./pages/UnitPage.jsx'));
const Logs = lazy(() => import('./pages/Logs.jsx'));
const Users = lazy(() => import('./pages/Users.jsx'));
const Profile = lazy(() => import('./pages/Profile.jsx'));
const DirectSection = lazy(() => import('./direct/DirectSection.jsx'));
const CpSection = lazy(() => import('./cp/CpSection.jsx'));

function RequireAuth({ children, page }) {
  const { user, loading, error } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="loader-block loader-block-page"><TruckLoader /></div>;
  // Sign-in could not be checked (not refused): say so, keep the token, don't send them to the login page.
  if (!user && error) return <div className="loader-block loader-block-page"><PageState error={`Could not check your sign-in. ${error}`} /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (page && !canOpen(user, page)) return <Navigate to="/profile" replace />;
  return children;
}

// Direct's screens (copies in ./direct/pages), loaded only when one is opened: rows of ./direct/pages.js.
const DIRECT_SCREENS = DIRECT_PAGES.filter((p) => p.load).map((p) => ({ ...p, Page: lazy(p.load) }));

// Direct's CatchAll for a bare OH ID link: its Home with that ID in the search box.
function DirectOhId() {
  const { ohId } = useParams();
  return <Navigate to={/^OHL[A-Z]{1,2}D\d{4}[A-Z]*$/i.test(ohId) ? `/direct?q=${encodeURIComponent(ohId.toUpperCase())}` : '/direct'} replace />;
}

// CP's screens (copies in ./cp/pages), loaded only when one is opened: rows of ./cp/pages.js.
const CP_SCREENS = CP_PAGES.filter((p) => p.load).map((p) => ({ ...p, Page: lazy(p.load) }));

// Supply Forms' screens (ours, ./forms/pages), loaded only when one is opened: rows of ./forms/pages.js.
const FORMS_SCREENS = FORMS_PAGES.map((p) => ({ ...p, Page: lazy(p.load) }));
function ToUnit() {
  const { id } = useParams();
  return <Navigate to={id ? `/units/${encodeURIComponent(id)}` : '/units'} replace />;
}
// /forms = the first one they may open.
function FormsHome() {
  const { user } = useAuth();
  return <Navigate to={FORMS_PAGES.find((p) => canOpen(user, p.page))?.path || '/profile'} replace />;
}

// CP's PublicIdRoute: a bare public_id link opens that submission on Submissions.
function CpPublicId() {
  const { publicId } = useParams();
  return <Navigate to={CP_PUBLIC_ID.to(publicId)} replace />;
}

// Logs and Users cover every app, so the Direct, CP and Forms tabs have them too, under their own address (components/Layout.jsx SHARED).
const sharedPages = (tab) => [
  <Route key="logs" path={`${tab}/logs`} element={<RequireAuth page="logs"><Logs /></RequireAuth>} />,
  <Route key="users" path={`${tab}/users`} element={<RequireAuth page="users"><Users /></RequireAuth>} />,
];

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
            <Route path="/pipeline" element={<Navigate to="/units" replace />} />
            <Route path="/units" element={<RequireAuth page="units"><Units /></RequireAuth>} />
            <Route path="/leads" element={<RequireAuth page="leads"><Leads /></RequireAuth>} />
            <Route path="/units/:ref" element={<RequireAuth page="units"><UnitPage /></RequireAuth>} />
            <Route path="/visits" element={<RequireAuth page="visits"><Visits /></RequireAuth>} />
            <Route path="/price-checks" element={<RequireAuth page="price_checks"><PriceChecks /></RequireAuth>} />
            <Route path="/match-review" element={<RequireAuth page="match_review"><MatchReview /></RequireAuth>} />
            <Route path="/approvals" element={<RequireAuth page="approvals"><Approvals /></RequireAuth>} />
            <Route path="/payouts" element={<RequireAuth page="payouts"><Payouts /></RequireAuth>} />
            <Route path="/partners" element={<RequireAuth page="partners"><Partners /></RequireAuth>} />
            <Route path="/partners/:code" element={<RequireAuth page="partners"><PartnerPage /></RequireAuth>} />
            {sharedPages('')}
            {FORMS_SCREENS.map(({ path, page, Page }) => (
              <Route key={path} path={`${path}/:uid?`} element={<RequireAuth page={page}><Page /></RequireAuth>} />
            ))}
            {sharedPages('/forms')}
            {/* gone from Supply Forms: the Supply Tracker's Edit does their work (user, Dec 28). Old links still open the flat. */}
            {['admin', 'my-properties'].map((k) => <Route key={k} path={`/forms/${k}/:id?`} element={<ToUnit />} />)}
            <Route path="/forms/*" element={<FormsHome />} />
            {sharedPages('/cp')}{/* outside CpSection: CP's styles are for CP's screens */}
            <Route path="/team" element={<Navigate to="/users?view=teams" replace />} />
            <Route path="/profile" element={<Profile />} />
            <Route element={<DirectSection />}>
              {DIRECT_SCREENS.map(({ path, page, Page }) => (
                <Route key={path} path={path} element={<RequireAuth page={page}><Page /></RequireAuth>} />
              ))}
              {DIRECT_PAGES.filter((p) => p.to).map(({ path, to }) => <Route key={path} path={path} element={<Navigate to={to} replace />} />)}
              {sharedPages('/direct')}
              <Route path="/direct/:ohId" element={<DirectOhId />} />
              {/* Any deeper unknown path: Direct Home, as Direct's CatchAll did. */}
              <Route path="/direct/*" element={<Navigate to="/direct" replace />} />
            </Route>
            <Route element={<CpSection />}>
              {CP_SCREENS.map(({ path, page, Page }) => (
                <Route key={path} path={path} element={<RequireAuth page={page}><Page /></RequireAuth>} />
              ))}
              <Route path={CP_PUBLIC_ID.path} element={<RequireAuth page={CP_PUBLIC_ID.page}><CpPublicId /></RequireAuth>} />
              {/* /cp and any deeper unknown path: Submissions (CP's own catch-all went to its Home, not copied). */}
              <Route path="/cp/*" element={<Navigate to="/cp/submissions" replace />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/home" replace />} />
        </Routes>
      </Suspense>
    </>
  );
}
