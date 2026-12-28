// A note's text, with the markdown tables pasted into it (the Pricing Bot's, mostly) drawn as tables, in place between the text around
// them. The Tracker's own rule (supply-dashboard public/notes.js noteBodyHtml): a table is a "| a | b |" line followed by a
// "| --- | --- |" line, so a "|" used as a separator in an ordinary note stays text.
const isRow = (l) => /^\s*\|.*\|\s*$/.test(l);
const isRule = (l) => /^\s*\|(\s*:?-+:?\s*\|)+\s*$/.test(l);
const cells = (l) => l.trim().slice(1, -1).split('|').map((c) => c.trim());

// [{ text }, { head: [cell], rows: [[cell]] }, ...]
function blocks(text) {
  const lines = String(text).split(/\r?\n/);
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    const last = out[out.length - 1];
    if (isRow(lines[i]) && i + 1 < lines.length && isRule(lines[i + 1])) {
      const table = { head: cells(lines[i]), rows: [] };
      for (i += 2; i < lines.length && isRow(lines[i]); i++) table.rows.push(cells(lines[i]));
      i--;                                   // the loop's i++ moves on to the first line after the table
      out.push(table);
    } else if (last && last.text != null) last.text += `\n${lines[i]}`;
    else out.push({ text: lines[i] });
  }
  return out;
}

export default function NoteText({ text }) {
  return blocks(text).map((b, i) => (b.head ? (
    <div key={i} className="note-table-wrap">
      <table className="note-table">
        <thead><tr>{b.head.map((c, j) => <th key={j}>{c}</th>)}</tr></thead>
        <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  ) : <div key={i} className="note-para">{b.text}</div>));
}
