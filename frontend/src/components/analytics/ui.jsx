// Small presentational pieces shared by the analytics views. Plain CSS (styles.css "analytics").

const nf = new Intl.NumberFormat('en-IN');
export const fmtN = (v) => (v == null ? '—' : nf.format(v));
export const fmtH = (v) => (v == null ? '—' : v.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 }));
export const fmtP = (v) => (v == null ? '—' : `${Number(v).toFixed(1)}%`);
export const fmtL = (v) => (v == null ? '—' : `₹${Math.round(v / 1e5)}L`);
export const fmtSigned = (v) => (v == null ? '—' : `${v > 0 ? '+' : ''}${fmtH(v)}`);

export function Kpi({ label, value, sub }) {
  return (
    <div className="stat-tile an-kpi">
      <span className="st-lbl">{label}</span>
      <span className="st-num">{value}</span>
      {sub && <span className="an-kpi-sub">{sub}</span>}
    </div>
  );
}

export function Section({ id, title, lede, children, note }) {
  return (
    <section className="card-block an-section" id={id}>
      <h3>{title}</h3>
      {lede && <p className="an-lede">{lede}</p>}
      {children}
      {note && <p className="an-note">{note}</p>}
    </section>
  );
}

// cols: [{ key, label, fmt?, cell?(value,row) → {className?, style?} }]
// First column is the row label. `totalKey` row is pinned + bold, labelled ALL.
export function Table({ rows, cols, rowKey, totalKey, empty = 'No data for this selection.' }) {
  if (!rows?.length) return <div className="empty-state">{empty}</div>;
  return (
    <div className="an-table-wrap">
      <table className="data-table an-table">
        <thead>
          <tr>{cols.map((c, i) => <th key={c.key} className={i ? 'num' : ''}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr key={rowKey ? r[rowKey] : ri} className={totalKey && r[rowKey] === totalKey ? 'an-total' : ''}>
              {cols.map((c, i) => {
                const v = r[c.key];
                const extra = c.cell ? c.cell(v, r) || {} : {};
                return (
                  <td key={c.key} className={`${i ? 'num' : ''} ${extra.className || ''}`} style={extra.style}>
                    {!i && totalKey && r[rowKey] === totalKey ? 'ALL' : c.fmt ? c.fmt(v) : (v ?? '—')}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Horizontal bars. items: [{ label, value, text?, title? }]; series colour via `tone` (0 brand, 1 ink).
export function Bars({ items, max, tone = 0 }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value || 0));
  return (
    <div className="an-bars">
      {items.map((it) => (
        <div className="an-bar-row" key={it.label} title={it.title}>
          <span className="an-bar-lbl">{it.label}</span>
          <span className="an-bar-track">
            <span className={`an-bar-fill tone-${it.tone ?? tone}`} style={{ width: `${Math.max(0.5, ((it.value || 0) / top) * 100)}%` }} />
          </span>
          <span className="an-bar-val">{it.text ?? fmtN(it.value)}</span>
        </div>
      ))}
    </div>
  );
}

// Minimal SVG line chart. series: [{ name, tone, points: [{ x: label, y }] }] sharing one x domain.
export function LineChart({ xs, series, height = 220, fmtY = fmtH, yLabel }) {
  const W = 720, m = { t: 12, r: 16, b: 28, l: 44 };
  const ys = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v != null);
  const yMax = Math.max(1, ...ys) * 1.1;
  const x = (i) => m.l + (xs.length < 2 ? 0 : (i * (W - m.l - m.r)) / (xs.length - 1));
  const y = (v) => height - m.b - (v / yMax) * (height - m.t - m.b);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax);
  const every = Math.max(1, Math.ceil(xs.length / 8));
  return (
    <svg className="an-line" viewBox={`0 0 ${W} ${height}`} role="img" aria-label={yLabel}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={m.l} x2={W - m.r} y1={y(t)} y2={y(t)} className="an-grid" />
          <text x={m.l - 6} y={y(t)} dy="0.35em" textAnchor="end" className="an-axis">{fmtY(t)}</text>
        </g>
      ))}
      {xs.map((lbl, i) => (i % every === 0 ? <text key={lbl} x={x(i)} y={height - 8} textAnchor="middle" className="an-axis">{lbl}</text> : null))}
      {series.map((s) => {
        const pts = s.points.map((p, i) => [i, p]).filter(([, p]) => p.y != null);
        return (
          <g key={s.name} className={`tone-${s.tone}`}>
            <polyline fill="none" strokeWidth="2" points={pts.map(([i, p]) => `${x(i)},${y(p.y)}`).join(' ')} />
            {pts.map(([i, p]) => (
              <circle key={i} cx={x(i)} cy={y(p.y)} r="3.5"><title>{`${s.name} · ${xs[i]}: ${fmtY(p.y)}${p.n != null ? ` (${p.n})` : ''}`}</title></circle>
            ))}
          </g>
        );
      })}
    </svg>
  );
}

export function Legend({ items }) {
  return (
    <div className="an-legend">
      {items.map((i) => <span key={i.name}><i className={`an-swatch tone-${i.tone}`} />{i.name}</span>)}
    </div>
  );
}

// Heat-map cell style for a percentage (stage distribution).
export const heat = (v) => (v ? { style: { background: `color-mix(in srgb, var(--brand) ${Math.min(70, v * 1.4)}%, transparent)`, color: v > 30 ? '#fff' : undefined } } : null);
export const tone = (v) => (v == null ? null : { className: v > 0 ? 'an-bad' : v < 0 ? 'an-good' : '' });
