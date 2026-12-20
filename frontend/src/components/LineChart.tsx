import { formatDateTime } from "../lib/format";

export interface LinePoint { t: number; v: number | null }
export interface Marker { t: number; label: string; color: string }

interface Props { title: string; unit: string; points: LinePoint[]; markers?: Marker[]; color?: string; fromMs?: number; toMs?: number }

/** SVG chiziqli grafik: bo'sh (null) qiymatlarda chiziq uziladi; ekran o'qigichlar uchun matnli tavsif. */
export default function LineChart({ title, unit, points, markers = [], color = "#2563eb" }: Props) {
  const vals = points.filter((p) => p.v != null) as { t: number; v: number }[];
  if (vals.length < 2) return <div className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-1 text-sm font-semibold text-brand-900">{title}</h3><p className="text-sm text-slate-500">—</p></div>;
  const W = 640, H = 200, L = 44, B = 22, T = 10, R = 8;
  const t0 = vals[0].t, t1 = vals[vals.length - 1].t;
  const lo = Math.min(...vals.map((p) => p.v)), hi = Math.max(...vals.map((p) => p.v));
  const pad = (hi - lo) * 0.1 || 1;
  const y0 = lo - pad, y1 = hi + pad;
  const x = (t: number) => L + ((t - t0) / Math.max(t1 - t0, 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const segs: string[] = [];
  let cur: string[] = [];
  for (const p of points) {
    if (p.v == null) { if (cur.length > 1) segs.push(cur.join(" ")); cur = []; } else cur.push(`${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`);
  }
  if (cur.length > 1) segs.push(cur.join(" "));
  const fmt = (n: number) => (Math.abs(n) >= 100 ? n.toFixed(0) : n.toFixed(1));
  const summary = `${title}: ${fmt(vals[0].v)} → ${fmt(vals[vals.length - 1].v)} ${unit}, eng kam ${fmt(lo)}, eng ko'p ${fmt(hi)}`;
  return (
    <figure className="rounded-xl border border-slate-200 bg-white p-4">
      <figcaption className="mb-1 text-sm font-semibold text-brand-900">{title} <span className="font-normal text-slate-500">({unit})</span></figcaption>
      <svg role="img" aria-label={summary} viewBox={`0 0 ${W} ${H}`} className="h-52 w-full">
        {[0, 0.5, 1].map((f) => { const v = y0 + (y1 - y0) * f; return <g key={f}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#e2e8f0" /><text x={L - 4} y={y(v) + 3} fontSize={9} textAnchor="end" fill="#64748b">{fmt(v)}</text></g>; })}
        {segs.map((s, i) => <polyline key={i} points={s} fill="none" stroke={color} strokeWidth={1.8} />)}
        {markers.filter((m) => m.t >= t0 && m.t <= t1).map((m, i) => (
          <g key={i}><line x1={x(m.t)} x2={x(m.t)} y1={T} y2={H - B} stroke={m.color} strokeDasharray="3 3" /><circle cx={x(m.t)} cy={T + 3} r={4} fill={m.color}><title>{`${m.label} · ${formatDateTime(m.t)}`}</title></circle></g>))}
        <text x={L} y={H - 6} fontSize={9} fill="#64748b">{formatDateTime(t0)}</text>
        <text x={W - R} y={H - 6} fontSize={9} textAnchor="end" fill="#64748b">{formatDateTime(t1)}</text>
      </svg>
    </figure>
  );
}
