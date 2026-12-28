import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api/client.js';
import { IconClose, IconPlus, IconSearch } from '../components/icons.jsx';
import PageState from '../components/PageState.jsx';
import ReadOnly from '../components/ReadOnly.jsx';
import SearchableMultiSelect from '../components/SearchableMultiSelect.jsx';
import SlideTabs from '../components/SlideTabs.jsx';
import SlideText, { slideOnHover } from '../components/SlideText.jsx';
import Teams, { teamOptions } from '../components/Teams.jsx';
import SortHead from '../components/units/SortHead.jsx';
import { useFilters } from '../components/units/Toolbar.jsx';
import { useAuth } from '../contexts/AuthContext.jsx';
import { STAGE_DOT_COLOR as DOT } from '../utils/format.js';
import { useModalExit } from '../utils/useModalExit.js';

// Forms' own `users` table, and what each person may open in Supply CRM (backend/services/users.py; levels: services/access.py).
const ROLE = { admin: ['Admin', DOT.token_to_ama], top_manager: ['Top manager', DOT.pipeline], manager: ['Manager', DOT.follow_up], rm: ['RM', DOT.qualified] };
const BOX = { ...ROLE, inactive: ['Inactive', DOT.cancelled_post_token] };
const LEVELS = [['', 'Hidden'], ['read', 'Read'], ['full', 'Full']];
const BLANK = {
  name: '', email: '', phone: '', role: 'rm', is_super: false, is_active: true, allowed_forms: [], can_assign: false, can_visit: false,
  managers: [], team: [], access: null, no_row: [],
};
const OWN = "You can't change this for yourself.";

const boxOf = (p) => (p.is_active ? p.role : 'inactive');
const nameOf = (p) => p.name || p.email;
// A manager as shown on the people in their team. Their saved team outlives the job, so say when it no longer counts.
const leadName = (p) => nameOf(p) + (p.can_lead ? '' : p.is_active ? ' (not a manager now)' : ' (inactive)');
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
// Lists compare as sets, the access map by its entries.
const plain = (v) => JSON.stringify(Array.isArray(v) ? [...v].sort() : v && typeof v === 'object' ? Object.entries(v).sort() : v);
const same = (a, b) => plain(a) === plain(b);

function accessText(p) {
  if (p.role === 'admin') return 'Everything';
  const given = Object.values(p.levels);
  const full = given.filter((v) => v === 'full').length;
  return given.length ? `${p.access ? plural(given.length, 'page') : 'Default'}, ${full ? `${full} full` : 'read only'}` : 'None';
}

const Pill = ({ on, children, ...rest }) => <button type="button" aria-pressed={on} className={on ? 'pill pill-on' : 'pill'} {...rest}>{children}</button>;
const Pills = ({ label, children }) => <div className="bhk-pills" role="group" aria-label={label}>{children}</div>;
const Note = ({ warn, children }) => <p className={`us-note ${warn ? 'un-warn' : 'muted'}`}>{children}</p>;

// One person, or a new one (BLANK). `p` stays as it was when the popup opened: a save sends what changed since, next to what was shown.
function Editor({ p, data, onClose: rawClose, onSaved, onReload }) {
  const { onClose, backdropClass } = useModalExit(rawClose);
  const { user } = useAuth();
  const box = useRef(null);
  const [was] = useState(() => ({
    name: (p.name || '').trim(), phone: p.phone || '', role: p.role, is_super: p.is_super, is_active: p.is_active, allowed_forms: p.allowed_forms,
    can_assign: p.can_assign, can_visit: p.can_visit, managers: p.managers, team: p.team,
  }));
  const [f, setF] = useState({ ...was, email: p.email, access: null });      // access: null = not touched here
  const [busy, setBusy] = useState(false);
  const [clash, setClash] = useState('');
  useEffect(() => { if (!box.current.contains(document.activeElement)) box.current.focus({ preventScroll: true }); }, []);
  // Nothing typed is lost by accident: with a picker's list open, Escape or a press outside closes only the list. And the popup closes
  // when the press starts beside it (mousedown, not click), so selecting text past its edge leaves it open.
  const listOpen = () => document.querySelector('.sms-menu');
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'Escape' || !listOpen()) return;
      e.stopPropagation();
      document.dispatchEvent(new MouseEvent('mousedown'));
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, []);

  const isNew = !p.id;
  const self = p.email.toLowerCase() === user.email.toLowerCase();
  const admin = f.role === 'admin';
  const managed = f.role === 'rm' || f.role === 'manager';
  const put = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const text = (k) => ({ value: f[k], onChange: (e) => put(k, e.target.value) });
  const flip = (k) => ({ on: f[k], onClick: () => put(k, !f[k]) });
  // What they have as things are; never set = the defaults of the role picked. Supply Forms: not saved = Full, '' = Hidden (access.granted).
  const stands = { forms: 'full', ...(p.access || p.defaults[f.role]) };
  const access = f.access || stands;
  const give = (key, level) => { const { [key]: _, ...rest } = access; put('access', level || key === 'forms' ? { ...rest, [key]: level } : rest); };

  const next = { ...f, access, name: f.name.trim(), phone: f.phone.trim(), is_super: admin && f.is_super };     // Forms: a super user is an admin
  const changed = Object.keys(was).filter((k) => !same(next[k], was[k]) && (k !== 'managers' || managed) && (k !== 'team' || f.role !== 'rm'));
  if (!admin && !same(access, stands)) changed.push('access');
  const pick = (from, keys) => Object.fromEntries(keys.map((k) => [k, from[k]]));

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setClash('');
    try {
      onSaved(isNew
        ? await api.post('/api/users', { email: f.email.trim(), ...pick(next, changed) }, { toast: 'User added' })
        : await api.patch(`/api/users/${p.id}`, { changes: pick(next, changed), seen: pick(p, changed) }));
      onClose();
    } catch (err) {     // the client has already shown it; a clash also stays here, with the way out
      if (err.status === 409) setClash(err.message);
      setBusy(false);
    }
  }

  const all = f.allowed_forms.includes('*');
  const listed = (k) => data.forms.some((x) => x.key === k);
  const closed = f.allowed_forms.filter((k) => k !== '*' && !listed(k));
  const leads = data.people.filter((x) => x.id !== p.id && (x.can_lead || p.managers.includes(x.id))).map((x) => ({ value: x.id, label: leadName(x) }));
  const noRow = data.settings.filter((s) => p.no_row.includes(s.key));
  const title = isNew ? 'Add user' : nameOf(p);
  return createPortal(
    <div className={backdropClass} onMouseDown={(e) => { if (e.target === e.currentTarget && !listOpen()) onClose(); }}>
      <form ref={box} tabIndex={-1} className="modal us-modal" role="dialog" aria-modal="true" aria-label={title} autoComplete="off" onSubmit={save}
        onKeyDown={(e) => { if (e.key === 'Enter' && e.target.matches('.sms-input')) e.preventDefault(); }}>
        <div className="modal-head-row">
          <div>
            <h3>{title}</h3>
            {!isNew && <div className="muted">{p.email}</div>}
          </div>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close"><IconClose /></button>
        </div>
        <ReadOnly page="users">
          <div className="us-cols">
            <section>
              <h4 className="edit-sec-h">Person</h4>
              {isNew && <label>Email<input type="text" inputMode="email" autoFocus required placeholder="name@openhouse.in" {...text('email')} /></label>}
              <div className="form-grid">
                <label>Name<input type="text" required {...text('name')} /></label>
                <label>Phone<input type="tel" {...text('phone')} /></label>
              </div>
              {!isNew && next.name !== was.name && <Note warn>Flats are matched by name, here and in the old Tracker. Flats already under the old name will stay there.</Note>}
              <div className="filter-block">
                <label>Role</label>
                <Pills label="Role">{Object.entries(ROLE).map(([k, [l]]) => <Pill key={k} on={f.role === k} disabled={self} onClick={() => put('role', k)}>{l}</Pill>)}</Pills>
                {self && <Note>{OWN}</Note>}
                {p.role !== 'rm' && f.role === 'rm' && p.team.length > 0 && <Note warn>Their team of {p.team.length} stays saved but stops counting here.</Note>}
              </div>
              {!isNew && (
                <div className="filter-block">
                  <label>Status</label>
                  <Pills label="Status">
                    <Pill on={f.is_active} disabled={self} onClick={() => put('is_active', true)}>Active</Pill>
                    <Pill on={!f.is_active} disabled={self} onClick={() => put('is_active', false)}>Inactive</Pill>
                  </Pills>
                  {self && <Note>{OWN}</Note>}
                  {p.is_active && !f.is_active && <Note warn>They will lose Supply CRM and Forms.</Note>}
                </div>
              )}
              {managed && (
                <div className="filter-block">
                  <label>Managers</label>
                  <SearchableMultiSelect options={leads} value={f.managers} onChange={(v) => put('managers', v)} placeholder="Select managers…" disabled={!data.can_save} />
                </div>
              )}
              {f.role !== 'rm' && (
                <div className="filter-block">
                  <label>Team</label>
                  <SearchableMultiSelect options={teamOptions(data.people, p)} value={f.team} onChange={(v) => put('team', v)} placeholder="Select people…" disabled={!data.can_save} />
                </div>
              )}
            </section>
            <section className="us-access">
              <h4 className="edit-sec-h">Supply CRM access</h4>
              {admin ? (
                <>
                  <strong>Everything, full</strong>
                  {noRow.map((s) => <Note key={s.key}>No {s.label} account: can look, not change.</Note>)}
                </>
              ) : (
                <>
                  {!p.access && <Note>Default access{f.role === 'rm' && ': Full on the dashboards they are an RM of'}.{data.can_save && ' Saving a change here sets it for this person.'}</Note>}
                  {data.settings.map((s) => (
                    <div key={s.key} className="stat-row us-setting">
                      <span className="sr-lbl">{s.label}</span>
                      <Pills label={s.label}>
                        {LEVELS.filter(([v]) => v !== 'full' || s.max === 'full').map(([v, l]) => <Pill key={l} on={(access[s.key] || '') === v} onClick={() => give(s.key, v)}>{l}</Pill>)}
                      </Pills>
                      {access[s.key] && noRow.includes(s) && <Note>No {s.label} account yet, so nothing shows until one is added there.</Note>}
                    </div>
                  ))}
                </>
              )}
            </section>
            <section>
              <h4 className="edit-sec-h">Forms</h4>
              {(admin || access.forms) && (
                <div className="filter-block">
                  <label>Forms they can fill</label>
                  <Pills label="Forms they can fill"><Pill on={all} onClick={() => put('allowed_forms', all ? f.allowed_forms.filter((k) => k !== '*') : [...f.allowed_forms, '*'])}>All forms</Pill></Pills>
                  {!all && (
                    <>
                      <SearchableMultiSelect options={data.forms.map((x) => ({ value: x.key, label: x.label }))} value={f.allowed_forms.filter(listed)}
                        onChange={(v) => put('allowed_forms', [...closed, ...v])} placeholder="Pick forms…" disabled={!data.can_save} />
                      {closed.length > 0 && <Note>+ {plural(closed.length, 'closed form')}</Note>}
                    </>
                  )}
                </div>
              )}
              <div className="filter-block">
                <label>Rights</label>
                <Pills label="Rights">
                  <Pill {...flip('can_assign')}>BD (can assign)</Pill>
                  <Pill {...flip('can_visit')}>Field (can visit)</Pill>
                  <Pill {...flip('is_super')} on={next.is_super} disabled={self || !admin}>Super user</Pill>
                </Pills>
                <Note>{self ? OWN : 'A super user can change people here and in Forms. Admins only.'}</Note>
              </div>
            </section>
          </div>
        </ReadOnly>
        {data.can_save && (
          <div className="us-foot">
            {clash && <div className="modal-error" role="alert">{clash} <button type="button" className="btn-link" onClick={onReload}>Reload</button></div>}
            <div className="modal-actions">
              <button type="submit" className="btn-primary" disabled={busy || (!isNew && !changed.length)}>{isNew ? 'Add user' : 'Save'}</button>
              <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
            </div>
          </div>
        )}
      </form>
    </div>, document.body);
}

const COLS = [['name', 'Name', null], [null, 'Phone', 130], ['role', 'Role', 200], [null, 'Managers', 270], [null, 'Access', 160], ['active', 'Active', 100]];
const RANK = { role: (p) => Object.keys(ROLE).indexOf(p.role), active: (p) => (p.is_active ? 0 : 1) };
const byName = (a, b) => nameOf(a).localeCompare(nameOf(b));

export default function Users() {
  const [params, set] = useFilters();
  const teams = params.get('view') === 'teams';
  const applied = params.get('q') || '';
  const [q, setQ] = useState(applied);
  useEffect(() => { setQ(applied); }, [applied]);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);      // the person in the popup, BLANK = a new one
  const opener = useRef(null);                 // gets the focus back when the popup closes
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById('topbar-slot')); }, []);

  const load = () => api.get('/api/users').then((d) => { setData(d); setError(''); return d; }, (e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (!data) return <PageState error={error} label="Loading people" />;

  const show = (p) => { opener.current = document.activeElement; setOpen(p); };
  const close = () => { setOpen(null); opener.current.focus(); };
  const saved = (p) => { setData((d) => ({ ...d, people: [...d.people.filter((x) => x.id !== p.id), p] })); load(); };
  // After a clash: the same person again, as they are now
  const reopen = (id) => { setOpen(null); load().then((d) => setOpen(d?.people.find((x) => x.id === id) || null)); };

  const byId = new Map(data.people.map((p) => [p.id, p]));
  const needle = applied.toLowerCase();
  const found = data.people.filter((p) => [p.name, p.email, p.phone, ...p.managers.map((id) => byId.get(id).name)].join('\n').toLowerCase().includes(needle));
  const picked = (params.get('role') || '').split('|').filter(Boolean);
  const [key, dir] = (params.get('sort') || 'name:asc').split(':');
  const people = found.filter((p) => (picked.length ? picked.includes(boxOf(p)) : p.is_active))
    .sort((a, b) => (dir === 'desc' ? -1 : 1) * (RANK[key] ? RANK[key](a) - RANK[key](b) : byName(a, b)) || byName(a, b));
  // The counts follow the search and ignore the picked boxes, as on the other pages.
  const pill = (k, label, n, on, onClick, color) => (
    <button key={k} type="button" aria-pressed={on} className={on ? 'count-pill count-pill-active' : 'count-pill'} onClick={onClick} {...slideOnHover}>
      <div className="num" style={{ color }}>{n}</div><SlideText passive className="lbl">{label.toUpperCase()}</SlideText>
    </button>
  );
  return (
    <>
      {slot && createPortal(
        <>
          <SlideTabs className="view-toggle">
            <button type="button" className={teams ? '' : 'on'} onClick={() => set({ view: '' })}>People</button>
            <button type="button" className={teams ? 'on' : ''} onClick={() => set({ view: 'teams' })}>Teams</button>
          </SlideTabs>
          {data.can_save && <button type="button" className="btn-primary" onClick={() => show({ ...BLANK, defaults: data.defaults })}><IconPlus size={16} /> Add user</button>}
        </>, slot)}
      {error && <div className="banner">{error}</div>}
      <p className="muted us-lead">{teams ? "A manager sees their team's flats here and in the Tracker, and gets the copies of their mails and WhatsApps."
        : "This is Forms' own user list. Role and Active also apply in Forms, the Tracker and Transaction Management."}</p>
      <div className="toolbar">
        <form className="search-form" onSubmit={(e) => { e.preventDefault(); set({ q: q.trim() }); }}>
          <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search people" placeholder="Search name, email, phone, manager" />
          <button type="submit" className="btn-primary"><IconSearch size={16} /> Search</button>
          {applied && <button type="button" className="btn-ghost" onClick={() => set({ q: '' })}>Clear</button>}
        </form>
      </div>
      {teams ? <Teams people={data.people} needle={needle} onSaved={saved} onReload={load} /> : (<>
      <div className="stage-counts un-boxes">
        <div className="stage-pills">
          {pill('all', 'All', found.filter((p) => p.is_active).length, !picked.length, () => set({ role: '' }))}
          {Object.entries(BOX).map(([k, [label, color]]) => pill(k, label, found.filter((p) => boxOf(p) === k).length, picked.includes(k),
            () => set({ role: (picked.includes(k) ? picked.filter((x) => x !== k) : [...picked, k]).join('|') }), color))}
        </div>
      </div>
      <div className="filtered-header"><span className="muted">Showing {people.length} {people.length === 1 ? 'person' : 'people'}</span></div>
      {!people.length ? <div className="card-block"><div className="empty-state">No people match these filters.</div></div> : (
        <div className="inv-table-wrap">
          <table className="inv-table un-table">
            <SortHead cols={COLS} sort={params.get('sort')} fallback="name:asc" onSort={(sort) => set({ sort })} />
            <tbody>
              {people.map((p) => {
                const team = p.role !== 'rm' && p.team.length > 0 && `Team of ${p.team.length}`;
                const managers = p.managers.map((id) => leadName(byId.get(id))).join(', ');
                return (
                  <tr key={p.id} className={p.is_active ? 'inv-row' : 'inv-row usr-inactive'} tabIndex={0} onClick={() => show(p)} onKeyDown={(e) => { if (e.key === 'Enter') show(p); }}>
                    <td><SlideText className="inv-td-society">{nameOf(p)}</SlideText><SlideText className="un-sub">{p.email}</SlideText></td>
                    <td>{p.phone || '—'}</td>
                    <td><SlideText><span className="stage-dot" style={{ background: ROLE[p.role][1] }} />{ROLE[p.role][0]}{p.is_super && <span className="city-chip us-super">Super user</span>}</SlideText></td>
                    <td><SlideText>{managers || team || '—'}</SlideText>{managers && team && <SlideText className="un-sub">{team}</SlideText>}</td>
                    <td><SlideText>{accessText(p)}</SlideText></td>
                    <td>{p.is_active ? 'Active' : 'Inactive'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      </>)}
      {open && <Editor p={open} data={data} onClose={close} onSaved={saved} onReload={() => reopen(open.id)} />}
    </>
  );
}
