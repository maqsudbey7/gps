/** Server (services/fuel.py) bilan bir xil qoida: kalibrovka diapazonidan tashqarida (±2%) litr yo'q; ekstrapolyatsiya qilinmaydi. */
export type CalRow = [number, number];

export function toLiters(raw: number | null | undefined, table: CalRow[]): number | null {
  if (raw == null || table.length < 2) return null;
  const t = [...table].sort((a, b) => a[0] - b[0]);
  const lo = t[0][0], hi = t[t.length - 1][0];
  const tol = (hi - lo) * 0.02;
  if (raw < lo - tol || raw > hi + tol) return null;
  const r = Math.min(Math.max(raw, lo), hi);
  for (let i = 0; i < t.length - 1; i++) {
    const [r0, l0] = t[i], [r1, l1] = t[i + 1];
    if (r >= r0 && r <= r1) return l0 + ((l1 - l0) * (r - r0)) / (r1 - r0);
  }
  return null;
}

/** Kalibrovka satrlarini tekshiradi; xato kaliti i18n kaliti sifatida qaytadi (yoki null). */
export function validateCal(rows: { raw: string; l: string }[], capacity: number | null): string | null {
  if (rows.length === 0) return null;
  if (rows.length < 2) return "fuel.cal.min_points";
  const pairs: CalRow[] = [];
  for (const r of rows) {
    const a = Number(r.raw), b = Number(r.l);
    if (r.raw.trim() === "" || r.l.trim() === "" || Number.isNaN(a) || Number.isNaN(b)) return "fuel.cal.nan";
    if (b < 0) return "fuel.cal.neg";
    pairs.push([a, b]);
  }
  pairs.sort((x, y) => x[0] - y[0]);
  if (new Set(pairs.map((p) => p[0])).size !== pairs.length) return "fuel.cal.dup";
  const ls = pairs.map((p) => p[1]);
  const inc = ls.every((v, i) => i === 0 || v >= ls[i - 1]), dec = ls.every((v, i) => i === 0 || v <= ls[i - 1]);
  if (!(inc || dec) || new Set(ls).size < 2) return "fuel.cal.mono";
  if (capacity && Math.max(...ls) > capacity * 1.05) return "fuel.cal.over";
  return null;
}
