import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
// Direct's My Profile, shown on our own profile page (../pages/Profile.jsx, its card = `children`) (user, 28 Dec): their Direct details,
// team and coverage map. Not a copy any more.
import { api } from './api/client.js';
import TruckLoader from './components/TruckLoader.jsx';
import { CITIES, foldCities } from './utils/format.js';
import SlideTabs from './components/SlideTabs.jsx';

const ALL_ASSIGNED = '__assigned__';
const ALL_DATA = '__all__';

// Lazy — MapLibre is heavy and only needed when a coverage map is shown.
const ScopeMap = lazy(() => import('./components/ScopeMap.jsx'));

const SCOPE_LIMIT = 5;

function ScopeList({ label, items }) {
  const [expanded, setExpanded] = useState(false);
  const list = items || [];
  const overflow = list.length - SCOPE_LIMIT;
  const shown = expanded ? list : list.slice(0, SCOPE_LIMIT);
  return (
    <div className="pf-scope">
      <label>{label}</label>
      {list.length === 0 ? (
        <div className="muted">—</div>
      ) : (
        <ul className="pf-scope-list">
          {shown.map((x) => <li key={x}>{x}</li>)}
          {!expanded && overflow > 0 && (
            <li><button type="button" className="pf-more" onClick={() => setExpanded(true)} title={`Show ${overflow} more`}>… ({overflow} more)</button></li>
          )}
          {expanded && overflow > 0 && (
            <li><button type="button" className="pf-more" onClick={() => setExpanded(false)}>show less</button></li>
          )}
        </ul>
      )}
    </div>
  );
}

const Columns = ({ left, right }) => (
  <div className="profile-page">
    <div className="profile-grid2">
      <div className="profile-col">{left}</div>
      <div className="profile-col">{right}</div>
    </div>
  </div>
);

export default function DirectProfile({ children }) {
  const [isAdminViewer, setIsAdminViewer] = useState(false);

  const [me, setMe] = useState(null);          // own profile — always the LEFT side
  const [error, setError] = useState(null);

  // Admin "view as" — only feeds the coverage MAP, never the left side.
  const [people, setPeople] = useState([]);
  const [viewId, setViewId] = useState(ALL_ASSIGNED);  // default the map to "View all assigned"
  const [heatmap, setHeatmap] = useState(false);       // map: dots vs heat map
  const [mapProfile, setMapProfile] = useState(null);

  useEffect(() => {
    let alive = true;
    api.get('/api/auth/me')
      // An admin with no row in Direct has no id: nothing of their own to read there, but still every team and the map.
      .then(({ user }) => (user.id == null ? [user, user] : api.get('/api/users/profile').then((own) => [user, own])))
      .then(([user, own]) => { if (alive) { setIsAdminViewer(user.role === 'admin'); setMe(own); } })
      .catch((e) => { if (alive) setError(e.data?.error || e.message); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!isAdminViewer) return;
    api.get('/api/users').then((r) => setPeople((r.items || []).filter((u) => u.role !== 'admin'))).catch(() => setPeople([]));
  }, [isAdminViewer]);

  useEffect(() => {
    if (!isAdminViewer || !viewId || viewId === ALL_ASSIGNED || viewId === ALL_DATA) { setMapProfile(null); return undefined; }
    let alive = true;
    setMapProfile(null); // clear old user's data immediately → show loading while fetching
    api.get(`/api/users/profile?user_id=${viewId}`)
      .then((r) => { if (alive) setMapProfile(r); })
      .catch(() => { if (alive) setMapProfile(null); });
    return () => { alive = false; };
  }, [isAdminViewer, viewId]);

  // Union of all RMs' assigned scope — for "View all assigned".
  const assignedScope = useMemo(() => {
    const rms = people.filter((u) => u.role === 'rm');
    const uniq = (a) => [...new Set(a)];
    return {
      cities: foldCities(uniq(rms.flatMap((u) => u.cities || []))),
      society: uniq(rms.flatMap((u) => u.society || [])),
      micro_market: uniq(rms.flatMap((u) => u.micro_market || [])),
    };
  }, [people]);

  // Admin view: every manager with the RMs reporting to them (grouped by the
  // RM's `manager` id), plus any RMs not under a manager.
  const managerTeams = useMemo(() => {
    const byName = (a, b) => (a.name || a.email).localeCompare(b.name || b.email);
    const managers = people.filter((u) => u.role === 'manager').sort(byName);
    const rms = people.filter((u) => u.role === 'rm');
    const groups = managers.map((mgr) => ({ manager: mgr, team: rms.filter((r) => (r.manager_ids || []).includes(mgr.id)).sort(byName) }));
    const unassigned = rms.filter((r) => !(r.manager_ids || []).some((id) => managers.some((m) => m.id === id))).sort(byName);
    return { groups, unassigned };
  }, [people]);

  if (!me) return <Columns left={<>{children}{error ? <div className="modal-error">{error}</div> : <div className="loader-block"><TruckLoader /></div>}</>} />;

  const p = me;                       // left side = own profile (unchanged by "view as")
  const { role } = p;
  const cityList = foldCities(p.cities);
  const showTeam = role === 'manager';   // admins get the grouped managers card instead
  const showScope = role === 'manager' || role === 'rm';

  // What the coverage map shows: { cities, society, plotAll, label }.
  let mapScope = null;
  if (!isAdminViewer) {
    if (role === 'manager' || role === 'rm') mapScope = { cities: cityList, society: p.society || [], micro_market: p.micro_market || [], label: '' };
  } else if (viewId === ALL_DATA) {
    mapScope = { cities: CITIES, society: [], micro_market: [], plotAll: true, label: 'All data' };
  } else if (viewId === ALL_ASSIGNED) {
    mapScope = { cities: assignedScope.cities, society: assignedScope.society, micro_market: assignedScope.micro_market, label: 'All assigned (RMs)' };
  } else if (mapProfile && (mapProfile.role === 'manager' || mapProfile.role === 'rm')) {
    mapScope = { cities: foldCities(mapProfile.cities), society: mapProfile.society || [], micro_market: mapProfile.micro_market || [], label: mapProfile.name || mapProfile.email };
  }
  const showMap = !!mapScope;

  const detailsCard = (
    <div className="card-block">
      <h3>Direct Inventory</h3>
      <div className="pf-grid">
        <div className="pf-field"><label>Phone</label><div>{p.phone || '—'}</div></div>
        <div className="pf-field"><label>Role</label><div style={{ textTransform: 'capitalize' }}>{role}</div></div>
        {(role === 'manager' || role === 'rm') && (
          <div className="pf-field"><label>My Managers</label>
            <div>{p.managers?.length ? p.managers.map((m) => m.name || m.email).join(', ') : <span className="muted">—</span>}</div>
          </div>
        )}
      </div>

      {showScope && (
        <div className="pf-scope-row">
          {(role === 'manager' || role === 'rm') && <ScopeList label="My City" items={cityList} />}
          {role === 'rm' && <ScopeList label="My Micro-market" items={p.micro_market} />}
          {role === 'rm' && <ScopeList label="My Society" items={p.society} />}
        </div>
      )}
    </div>
  );

  const teamCard = showTeam && (
    <div className="card-block">
      <h3>My Team <span className="muted">{p.team?.length || 0}</span></h3>
      {(!p.team || p.team.length === 0)
        ? <p className="muted">No one reports to you yet.</p>
        : (
          <table className="data-table">
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th></tr></thead>
            <tbody>
              {p.team.map((m) => (
                <tr key={m.id}>
                  <td>{m.name || '—'}</td>
                  <td>{m.email}</td>
                  <td style={{ textTransform: 'capitalize' }}>{m.role}</td>
                  <td>{m.is_active ? 'Active' : <span className="muted">Inactive</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </div>
  );

  // Admin: all managers and their teams (RMs), plus any unassigned RMs.
  const teamRows = (members) => (
    <table className="data-table">
      <thead><tr><th>Name</th><th>Email</th><th>Status</th></tr></thead>
      <tbody>
        {members.map((m) => (
          <tr key={m.id}>
            <td>{m.name || '—'}</td>
            <td>{m.email}</td>
            <td>{m.is_active ? 'Active' : <span className="muted">Inactive</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
  const adminTeamsCard = isAdminViewer && (
    <div className="card-block">
      <h3>Managers &amp; teams <span className="muted">{managerTeams.groups.length}</span></h3>
      {managerTeams.groups.length === 0 ? (
        <p className="muted">No managers yet.</p>
      ) : managerTeams.groups.map(({ manager, team }) => (
        <div key={manager.id} className="pf-team-group">
          <div className="pf-team-head">
            <strong>{manager.name || manager.email}</strong>
            <span className="role-chip">manager</span>
            <span className="muted">{team.length} RM{team.length === 1 ? '' : 's'}</span>
          </div>
          {team.length === 0 ? <p className="muted pf-team-empty">No RMs assigned.</p> : teamRows(team)}
        </div>
      ))}
      {managerTeams.unassigned.length > 0 && (
        <div className="pf-team-group">
          <div className="pf-team-head"><strong>Unassigned RMs</strong><span className="muted">{managerTeams.unassigned.length}</span></div>
          {teamRows(managerTeams.unassigned)}
        </div>
      )}
    </div>
  );

  const adminBar = isAdminViewer && (
    <div className="card-block pov-bar">
      <label>View Map</label>
      <select value={viewId} onChange={(e) => setViewId(e.target.value)} className="role-select">
        <option value="">— select a user —</option>
        <option value={ALL_ASSIGNED}>View all assigned</option>
        <option value={ALL_DATA}>View all data</option>
        {people.map((u) => <option key={u.id} value={u.id}>{u.name || u.email} · {u.role}</option>)}
      </select>
    </div>
  );

  const mapCard = showMap ? (
    <div className="card-block scope-card">
      <div className="scope-map-head">
        <h3>Coverage map
          {isAdminViewer && mapScope.label && <span className="muted"> — {mapScope.label}</span>}
          <span className="muted"> · approximate</span>
        </h3>
        <SlideTabs className="view-toggle scope-map-toggle">
          <button className={!heatmap ? 'on' : ''} onClick={() => setHeatmap(false)}>Dots</button>
          <button className={heatmap ? 'on' : ''} onClick={() => setHeatmap(true)}>Heat map</button>
        </SlideTabs>
      </div>
      <Suspense fallback={<div className="scope-map-skeleton">Loading map…</div>}>
        <ScopeMap cities={mapScope.cities} society={mapScope.society} micro_market={mapScope.micro_market || []} plotAll={!!mapScope.plotAll} heatmap={heatmap} />
      </Suspense>
    </div>
  ) : isAdminViewer && (
    // Admin with nothing selected — keep the map's place with a skeletal box.
    <div className="card-block scope-card">
      <h3>Coverage map</h3>
      <div className="scope-map-skeleton">
        {viewId ? 'Loading…' : 'Select a user or view option above to show the coverage map.'}
      </div>
    </div>
  );

  return <Columns left={<>{children}{detailsCard}{teamCard}{adminTeamsCard}</>} right={<>{adminBar}{mapCard}</>} />;
}
