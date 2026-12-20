import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { FuelLevels, Geofence, Page } from "../lib/types";
import { ROAD_FACTOR, fenceCenter, haversineKm } from "../lib/geo";
import LiveMap from "../components/LiveMap";
import { t } from "../i18n";
import Icon, { type IconName } from "../components/Icon";
import { formatDateTime, todayStr } from "../lib/format";
import { type LiveStatus, type LiveVehicle, STATUS_COLOR, ago, trailColor } from "../lib/live";
import { useLiveFeed } from "../lib/useLiveFeed";
import { inputCls } from "../components/ui";

const FILTERS: (LiveStatus | "all")[] = ["all", "online", "stale", "offline"];

function Dot({ s }: { s: LiveStatus }) {
  return <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: STATUS_COLOR[s] }} aria-hidden />;
}

const statusLabel = (s: LiveStatus) => t(`conn.${s}`);

function FuelCard({ vehicleId, pos }: { vehicleId: string; pos: [number, number] | null }) {
  const { can } = useAuth();
  const [dest, setDest] = useState("");
  const fences = useQuery({ queryKey: ["geofences", "dest"], enabled: can("fuel.read") && can("geofences.read"), queryFn: () => api<Page<Geofence>>("/geofences?page_size=100") });
  const day = todayStr();
  const q = useQuery({ queryKey: ["fuel-live", vehicleId, day], enabled: can("fuel.read"), refetchInterval: 30_000,
    queryFn: () => api<FuelLevels>(`/fuel/vehicles/${vehicleId}/levels?date_from=${day}&date_to=${day}&max_points=50`) });
  const d = q.data;
  if (!can("fuel.read") || !d || !d.configured) return null;
  const last = [...d.points].reverse().find((p) => (d.calibrated ? p.liters : p.raw) != null);
  const s = d.summary;
  const l100 = s?.l_per_100km ?? null;
  const cap = (l: number | null | undefined, unit = "l") => (l == null ? "—" : `${l.toFixed(1)} ${unit}`);
  return (
    <div className="mt-3 rounded-xl bg-brand-50 p-3" data-testid="live-fuel">
      <div className="mb-1 flex items-center gap-2 font-semibold text-brand-900"><Icon name="fuel" size={16} />{t("fuel.title")}</div>
      {!d.calibrated ? <p className="text-xs text-amber-800">{t("fuel.raw_mode")}</p> : (
        <dl className="divide-y divide-brand-100">
          <div className="flex justify-between py-1"><dt className="text-slate-600">{t("live.fuel.level")}</dt><dd className="font-semibold">{cap(last?.liters)}</dd></div>
          <div className="flex justify-between py-1"><dt className="text-slate-600">{t("live.fuel.today")}</dt><dd className="font-semibold">{cap(s?.consumed_l)}{s ? ` / ${cap(s.distance_km, "km")}` : ""}</dd></div>
          <div className="flex justify-between py-1"><dt className="text-slate-600">{t("fuel.kpi.l100")}</dt><dd className="font-semibold">{l100 == null ? "—" : `${l100.toFixed(1)} l`}</dd></div>
          {l100 != null && [50, 100].map((km) => (
            <div key={km} className="flex justify-between py-1"><dt className="text-slate-600">{km} km {t("live.fuel.for")}</dt><dd className="font-semibold">≈ {(l100 * km / 100).toFixed(1)} l</dd></div>))}
        </dl>)}
      {d.calibrated && l100 != null && fences.data && fences.data.items.length > 0 && (() => {
        const g = fences.data.items.find((x) => x.id === dest);
        const c = g ? fenceCenter(g) : null;
        const km = c && pos ? haversineKm(pos, c) * ROAD_FACTOR : null;
        return (
          <div className="mt-2 border-t border-brand-100 pt-2" data-testid="fuel-dest">
            <label className="block text-xs font-medium text-slate-600">{t("live.fuel.dest")}
              <select className={inputCls} value={dest} onChange={(e) => setDest(e.target.value)}>
                <option value="">{t("live.fuel.dest_pick")}</option>{fences.data.items.filter((x) => x.active).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select></label>
            {km != null && <p className="mt-1 font-semibold">{km.toFixed(1)} km → ≈ {(l100 * km / 100).toFixed(1)} l</p>}
            {g && <p className="text-xs text-slate-500">{t("live.fuel.dest_note")}</p>}
          </div>);
      })()}
      {d.calibrated && l100 != null && <p className="mt-1 text-xs text-slate-500">{t("live.fuel.estimate")}</p>}
      {d.calibrated && l100 == null && <p className="mt-1 text-xs text-slate-500">{t("live.fuel.need_distance")}</p>}
    </div>
  );
}

function Detail({ v, now, onClose }: { v: LiveVehicle; now: number; onClose: () => void }) {
  const row = (k: string, val: string, icon: IconName) => (
    <div className="flex items-center justify-between gap-3 py-1.5"><dt className="flex items-center gap-2 text-slate-500"><Icon name={icon} size={15} className="text-slate-400" />{t(k)}</dt><dd className="text-right font-medium text-slate-800">{val}</dd></div>
  );
  const ign = v.ignition === null ? t("live.ign.unknown") : v.ignition ? t("live.ign.on") : t("live.ign.off");
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-sm" aria-label={v.plate_number} data-testid="live-detail">
      <div className="mb-2 flex items-start justify-between">
        <div>
          <div className="flex items-center gap-2 text-lg font-semibold text-brand-900"><span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-50 text-brand-600"><Icon name="vehicles" size={18} /></span>{v.plate_number}</div>
          <div className="text-slate-500">{[v.name, v.brand, v.model].filter(Boolean).join(" · ")}</div>
        </div>
        <button onClick={onClose} aria-label={t("live.detail.close")} className="rounded-md p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800"><Icon name="close" size={16} /></button>
      </div>
      <dl className="divide-y divide-slate-100">
        {row("live.detail.status", `${statusLabel(v.status)}${v.status === "online" ? ` · ${v.moving ? t("live.moving") : t("live.stopped")}` : ""}`, "live")}
        {row("live.detail.driver", v.driver_name ?? "—", "user")}
        {row("live.detail.speed", v.speed_kmh != null && v.status === "online" ? `${Math.round(v.speed_kmh)} ${t("unit.kmh")}` : "—", "speed")}
        {row("live.detail.heading", v.heading != null ? `${Math.round(v.heading)}°` : "—", "compass")}
        {row("live.detail.ignition", ign, "key")}
        {row("live.detail.coords", v.lat != null && v.lon != null ? `${v.lat.toFixed(5)}, ${v.lon.toFixed(5)}` : t("live.no_position"), "pin")}
        {row("live.detail.sats", v.satellites != null ? String(v.satellites) : "—", "satellite")}
        {row("live.detail.gps_time", v.gps_time ? formatDateTime(v.gps_time) : "—", "clock")}
        {row("live.detail.last_data", ago(v.seen_at, now), "clock")}
      </dl>
      {v.has_device && <FuelCard vehicleId={v.vehicle_id} pos={v.lat != null && v.lon != null ? [v.lat, v.lon] : null} />}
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
  const [trailKm, setTrailKm] = useState(5);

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
            <li key={v.vehicle_id} className={`flex items-center gap-2 px-3 py-2.5 transition-colors hover:bg-slate-50 ${v.vehicle_id === selected ? "bg-brand-50 ring-1 ring-inset ring-brand-100" : ""}`}>
              <input type="checkbox" aria-label={`${t("live.follow")}: ${v.plate_number}`} checked={follow.has(v.vehicle_id)} disabled={v.lat == null}
                onChange={() => toggleFollow(v.vehicle_id)} />
              <button className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => setSelected(v.vehicle_id)}>
                <Dot s={v.status} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 truncate text-sm font-medium"><span aria-hidden className="inline-block h-1 w-4 rounded-full" style={{ background: trailColor(v.vehicle_id) }} />{v.plate_number}</span>
                  <span className="block truncate text-xs text-slate-500">{v.driver_name ?? v.name ?? "—"}</span>
                </span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${v.status === "online" ? "bg-green-50 text-green-700" : "bg-slate-100 text-slate-600"}`}>{v.status === "online" && v.speed_kmh != null ? `${Math.round(v.speed_kmh)} ${t("unit.kmh")}` : statusLabel(v.status)}</span>
              </button>
            </li>
          ))}
        </ul>
        {sel && <Detail v={sel} now={now} onClose={() => setSelected(null)} />}
      </aside>
      <div className="relative min-h-[320px] flex-1 overflow-hidden rounded-xl border border-slate-200">
        <label className="absolute right-3 top-3 z-[500] flex items-center gap-2 rounded-lg bg-white/95 px-3 py-1.5 text-xs font-medium text-slate-700 shadow">
          <Icon name="routes" size={14} />{t("live.trail_km")}
          <select className="rounded border border-slate-300 bg-white px-1 py-0.5" value={trailKm} onChange={(e) => setTrailKm(Number(e.target.value))}>
            {[1, 3, 5, 10, 25].map((k) => <option key={k} value={k}>{k} {t("unit.km")}</option>)}
          </select>
        </label>
        <LiveMap vehicles={vehicles} selectedId={selected} followIds={follow} onSelect={setSelected} trailKm={trailKm} />
      </div>
    </div>
  );
}
