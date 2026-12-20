import { t } from "../i18n";

export interface Bar { label: string; value: number }

interface Props {
  title: string;
  data: Bar[];
  unit: string;
  horizontal?: boolean;
  color?: string;
}

/** Oddiy SVG ustunli diagramma: ekran o'qigichlar uchun matnli tavsif (aria-label), har ustunda <title> (sichqoncha ustida qiymat). */
export default function BarChart({ title, data, unit, horizontal = false, color = "#2563eb" }: Props) {
  const max = Math.max(...data.map((d) => d.value), 0);
  const fmt = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
  const summary = `${title}: ${data.map((d) => `${d.label} ${fmt(d.value)} ${unit}`).join(", ")}`;
  if (data.length === 0 || max === 0) {
    return <div className="rounded-xl border border-slate-200 bg-white p-4"><h3 className="mb-2 text-sm font-semibold text-brand-900">{title}</h3><p className="text-sm text-slate-500">{t("an.no_data")}</p></div>;
  }
  return (
    <figure className="rounded-xl border border-slate-200 bg-white p-4">
      <figcaption className="mb-2 text-sm font-semibold text-brand-900">{title} <span className="font-normal text-slate-500">({unit})</span></figcaption>
      {horizontal ? (
        <ul role="img" aria-label={summary} className="space-y-1.5">
          {data.map((d) => (
            <li key={d.label} className="flex items-center gap-2 text-xs">
              <span className="w-24 shrink-0 truncate" title={d.label}>{d.label}</span>
              <div className="h-4 flex-1 rounded bg-slate-100"><div className="h-4 rounded" style={{ width: `${(d.value / max) * 100}%`, background: color }} title={`${d.label}: ${fmt(d.value)} ${unit}`} /></div>
              <span className="w-14 text-right font-medium">{fmt(d.value)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <svg role="img" aria-label={summary} viewBox={`0 0 ${Math.max(data.length * 26, 260)} 130`} className="h-40 w-full" preserveAspectRatio="none">
          {data.map((d, i) => {
            const h = (d.value / max) * 90;
            const x = i * 26 + 4;
            return (
              <g key={d.label + i}>
                <rect x={x} y={105 - h} width={18} height={h} rx={2} fill={color}><title>{`${d.label}: ${fmt(d.value)} ${unit}`}</title></rect>
                {data.length <= 16 && <text x={x + 9} y={101 - h} fontSize={7} textAnchor="middle" fill="#334155">{d.value > 0 ? fmt(d.value) : ""}</text>}
                {(data.length <= 16 || i % Math.ceil(data.length / 12) === 0) && <text x={x + 9} y={120} fontSize={7} textAnchor="middle" fill="#64748b">{d.label}</text>}
              </g>
            );
          })}
        </svg>
      )}
    </figure>
  );
}
