import { useMemo, useState } from "react";
import LiveMap from "../components/LiveMap";
import { t } from "../i18n";
import { formatDateTime } from "../lib/format";
import { type LiveStatus, type LiveVehicle, STATUS_COLOR, ago } from "../lib/live";
import { useLiveFeed } from "../lib/useLiveFeed";
import { inputCls } from "../components/ui";

const FILTERS: (LiveStatus | "all")[] = ["all", "online", "stale", "offline"];

function Dot({ s }: { s: LiveStatus }) {
  return <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: STATUS_COLOR[s] }} aria-hidden />;
}

const statusLabel = (s: LiveStatus) => t(`conn.${s}`);

function Detail({ v, now, onClose }: { v: LiveVehicle; now: number; onClose: () => void }) {
  const row = (k: string, val: string) => (
    <div className="flex justify-between gap-3 py-1"><dt className="text-slate-500">{t(k)}</dt><dd className="text-right font-medium">{val}</dd></div>
  );
  const ign = v.ignition === null ? t("live.ign.unknown") : v.ignition ? t("live.ign.on") : t("live.ign.off");
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm" aria-label={v.plate_number} data-testid="live-detail">
      <div className="mb-2 flex items-start justify-between">
        <div>
          <div className="text-lg font-semibold text-brand-900">{v.plate_number}</div>
          <div className="text-slate-500">{[v.name, v.brand, v.model].filter(Boolean).join(" · ")}</div>
        </div>
        <button onClick={onClose} aria-label={t("live.detail.close")} className="text-slate-500 hover:text-slate-800">✕</button>
      </div>
      <dl className="divide-y divide-slate-100">
        {row("live.detail.status", `${statusLabel(v.status)}${v.status === "online" ? ` · ${v.moving ? t("live.moving") : t("live.stopped")}` : ""}`)}
        {row("live.detail.driver", v.driver_name ?? "—")}
        {row("live.detail.speed", v.speed_kmh != null && v.status === "online" ? `${Math.round(v.speed_kmh)} km/soat` : "—")}
        {row("live.detail.heading", v.heading != null ? `${Math.round(v.heading)}°` : "—")}
        {row("live.detail.ignition", ign)}
        {row("live.detail.coords", v.lat != null && v.lon != null ? `${v.lat.toFixed(5)}, ${v.lon.toFixed(5)}` : t("live.no_position"))}
        {row("live.detail.sats", v.satellites != null ? String(v.satellites) : "—")}
        {row("live.detail.gps_time", v.gps_time ? formatDateTime(v.gps_time) : "—")}
        {row("live.detail.last_data", ago(v.seen_at, now))}
      </dl>
      {v.status === "stale" && <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-amber-800">{t("live.stale_hint")}</p>}
      {!v.has_device && <p className="mt-2 rounded-lg bg-slate-100 px-3 py-2 text-slate-600">{t("live.no_device")}</p>}
    </section>
  );
}

export default function LivePage() {
  const { vehicles, conn, now } = useLiveFeed();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<LiveStatus | "all">("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [follow, setFollow] = useState<Set<string>>(new Set());

  const counts = useMemo(() => {
    const c = { all: vehicles.length, online: 0, stale: 0, offline: 0 };
    vehicles.forEach((v) => { c[v.status] += 1; });
    return c;
  }, [vehicles]);

  const shown = useMemo(() => {
    const ql = q.trim().toLowerCase();
    return vehicles.filter((v) => (filter === "all" || v.status === filter) &&
      (!ql || [v.plate_number, v.name, v.driver_name].some((x) => x?.toLowerCase().includes(ql))));
  }, [vehicles, q, filter]);

  const sel = vehicles.find((v) => v.vehicle_id === selected) ?? null;
  const toggleFollow = (id: string) => setFollow((f) => { const n = new Set(f); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const connCls = conn === "live" ? "bg-green-100 text-green-700" : conn === "error" ? "bg-red-100 text-red-700" : "bg-amber-100 text-amber-700";

  return (
    <div className="flex h-[calc(100vh-7rem)] min-h-[480px] flex-col gap-3 lg:flex-row">
      <aside className="flex w-full flex-col gap-3 lg:w-80 lg:shrink-0">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold text-brand-900">{t("live.title")}</h1>
          <span role="status" className={`rounded-full px-2 py-0.5 text-xs ${connCls}`}>{t(`live.conn.${conn}`)}</span>
        </div>
        <input aria-label={t("common.search")} placeholder={t("live.search")} className={`${inputCls} !mt-0`} value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="flex flex-wrap gap-2" role="group" aria-label={t("common.status")}>
          {FILTERS.map((f) => (
            <button key={f} onClick={() => setFilter(f)} aria-pressed={filter === f}
              className={`rounded-full border px-3 py-1 text-xs ${filter === f ? "border-brand-600 bg-brand-50 text-brand-900" : "border-slate-300 hover:bg-slate-100"}`}>
              {f === "all" ? t("common.all") : statusLabel(f)} ({counts[f]})
            </button>
          ))}
        </div>
        <p className="text-xs text-slate-500">{t("live.follow_hint")}</p>
        <ul className="min-h-0 flex-1 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200 bg-white" aria-label={t("live.count")}>
          {conn !== "connecting" && vehicles.length === 0 && <li className="p-4 text-sm text-slate-500">{t("live.no_vehicles")}</li>}
          {vehicles.length > 0 && shown.length === 0 && <li className="p-4 text-sm text-slate-500">{t("live.list_empty")}</li>}
          {shown.map((v) => (
            <li key={v.vehicle_id} className={`flex items-center gap-2 px-3 py-2 ${v.vehicle_id === selected ? "bg-brand-50" : ""}`}>
              <input type="checkbox" aria-label={`${t("live.follow")}: ${v.plate_number}`} checked={follow.has(v.vehicle_id)} disabled={v.lat == null}
                onChange={() => toggleFollow(v.vehicle_id)} />
              <button className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => setSelected(v.vehicle_id)}>
                <Dot s={v.status} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{v.plate_number}</span>
                  <span className="block truncate text-xs text-slate-500">{v.driver_name ?? v.name ?? "—"}</span>
                </span>
                <span className="text-xs text-slate-600">{v.status === "online" && v.speed_kmh != null ? `${Math.round(v.speed_kmh)} km/s` : statusLabel(v.status)}</span>
              </button>
            </li>
          ))}
        </ul>
        {sel && <Detail v={sel} now={now} onClose={() => setSelected(null)} />}
      </aside>
      <div className="min-h-[320px] flex-1 overflow-hidden rounded-xl border border-slate-200">
        <LiveMap vehicles={vehicles} selectedId={selected} followIds={follow} onSelect={setSelected} />
      </div>
    </div>
  );
}
