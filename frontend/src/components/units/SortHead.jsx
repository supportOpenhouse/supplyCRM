// Sortable header row + strict column widths. cols: [sort key | null, label, width px | null, right-aligned, first direction]
export default function SortHead({ cols, sort, fallback, onSort }) {
  const [key, dir] = (sort || fallback).split(':');
  const click = (k, first = 'asc') => onSort(`${k}:${key === k ? (dir === 'desc' ? 'asc' : 'desc') : first}`);
  return (
    <>
      <colgroup>{cols.map(([, label, w]) => <col key={label} style={w ? { width: w } : undefined} />)}</colgroup>
      <thead>
        <tr>
          {cols.map(([k, label, , right, first]) => (
            <th key={label} className={`inv-th ${right ? 'inv-th-right' : ''} ${k ? 'inv-th-sortable' : ''} ${k === key ? 'inv-th-active' : ''}`}
              aria-sort={k === key ? (dir === 'desc' ? 'descending' : 'ascending') : undefined} onClick={k ? () => click(k, first) : undefined}>
              {label}{k && <span className={`inv-th-arrow ${k === key ? 'inv-th-arrow-active' : ''}`}> {k !== key ? '↕' : dir === 'desc' ? '▼' : '▲'}</span>}
            </th>
          ))}
        </tr>
      </thead>
    </>
  );
}
