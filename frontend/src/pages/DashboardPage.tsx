import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { formatDateTime } from "../lib/format";
import { STATUS_COLOR, type LiveVehicle } from "../lib/live";
import { todayStr } from "../lib/format";
import type { FuelSummary, Notif, Page } from "../lib/types";
import { api } from "../api/client";
import { t } from "../i18n";
import Icon, { type IconName } from "../components/Icon";

export interface Dashboard {
  vehicles_total: number; vehicles_moving: number; vehicles_stopped: number; vehicles_offline: number;
  devices_total: number; devices_online: number; devices_stale: number; devices_offline: number; devices_unattached: number;
  distance_today_km: number | null; trips_today: number | null; speed_violations_today: number | null; new_alerts: number | null;
}

const ICONS: Record<string, [IconName, string]> = {"vehicles_total": ["vehicles", "bg-brand-50 text-brand-600"], "vehicles_moving": ["speed", "bg-green-50 text-green-600"], "vehicles_stopped": ["clock", "bg-amber-50 text-amber-600"], "vehicles_offline": ["close", "bg-slate-100 text-slate-500"], "devices_stale": ["satellite", "bg-amber-50 text-amber-600"], "devices_unattached": ["devices", "bg-slate-100 text-slate-500"], "distance_today_km": ["routes", "bg-brand-50 text-brand-600"], "trips_today": ["trips", "bg-brand-50 text-brand-600"], "speed_violations_today": ["speed", "bg-red-50 text-red-600"], "new_alerts": ["bell", "bg-red-50 text-red-600"]};

const CARDS: { key: keyof Dashboard; label: string }[] = [
  { key: "vehicles_total", label: "dash.vehicles_total" },
  { key: "vehicles_moving", label: "dash.vehicles_moving" },
  { key: "vehicles_stopped", label: "dash.vehicles_stopped" },
  { key: "vehicles_offline", label: "dash.vehicles_offline" },
  { key: "devices_stale", label: "dash.devices_stale" },
  { key: "devices_unattached", label: "dash.devices_unattached" },
  { key: "distance_today_km", label: "dash.distance_today_km" },
  { key: "trips_today", label: "dash.trips_today" },
  { key: "speed_violations_today", label: "dash.speed_violations_today" },
  { key: "new_alerts", label: "dash.new_alerts" },
];

function FleetNow() {
  const q = useQuery({ queryKey: ["dash-fleet"], queryFn: () => api<{ vehicles: LiveVehicle[] }>("/live/vehicles"), refetchInterval: 15_000 });
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold text-brand-900">{t("dash.fleet")}</h2><Link to="/live" className="text-xs text-brand-600 hover:underline">{t("dash.open_live")} →</Link></div>
      <ul className="divide-y divide-slate-100">
        {q.data?.vehicles.slice(0, 8).map((v) => (
          <li key={v.vehicle_id} className="flex items-center gap-3 py-2 text-sm">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: STATUS_COLOR[v.status] }} aria-hidden />
            <span className="flex-1"><span className="block font-medium">{v.plate_number}</span><span className="block text-xs text-slate-500">{v.driver_name ?? v.name ?? "—"}</span></span>
            <span className="text-xs text-slate-600">{v.status === "online" && v.speed_kmh != null ? `${Math.round(v.speed_kmh)} ${t("unit.kmh")}` : t(`conn.${v.status}`)}</span>
          </li>))}
        {q.data && q.data.vehicles.length === 0 && <li className="py-3 text-sm text-slate-500">{t("dash.empty")}</li>}
      </ul>
    </section>
  );
}

function RecentAlerts() {
  const q = useQuery({ queryKey: ["dash-alerts"], queryFn: () => api<Page<Notif>>("/notifications?page_size=6"), refetchInterval: 30_000 });
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold text-brand-900">{t("dash.alerts")}</h2><Link to="/notifications" className="text-xs text-brand-600 hover:underline">{t("dash.all_alerts")} →</Link></div>
      <ul className="divide-y divide-slate-100">
        {q.data?.items.map((n) => (
          <li key={n.id} className="py-2 text-sm"><div className={n.read_at ? "text-slate-600" : "font-medium text-slate-900"}>{n.title}</div><div className="text-xs text-slate-500">{formatDateTime(n.event_at)}</div></li>))}
        {q.data && q.data.items.length === 0 && <li className="py-3 text-sm text-slate-500">{t("dash.alerts_none")}</li>}
      </ul>
    </section>
  );
}

function FuelToday() {
  const day = todayStr();
  const q = useQuery({ queryKey: ["dash-fuel", day], queryFn: () => api<FuelSummary>(`/fuel/summary?date_from=${day}&date_to=${day}`), refetchInterval: 60_000 });
  const d = q.data;
  const tile = (label: string, v: string) => <div className="rounded-xl bg-brand-50 p-3"><div className="text-xs text-slate-500">{label}</div><div className="mt-1 text-lg font-semibold text-brand-900">{v}</div></div>;
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between"><h2 className="flex items-center gap-2 font-semibold text-brand-900"><Icon name="fuel" size={16} />{t("dash.fuel_today")}</h2><Link to="/fuel" className="text-xs text-brand-600 hover:underline">{t("an.fuel.open")} →</Link></div>
      {d?.available ? (
        <div className="grid grid-cols-2 gap-2">
          {tile(t("fuel.kpi.consumed"), `${d.totals.consumed_l.toFixed(1)} l`)}{tile(t("fuel.kpi.l100"), d.totals.l_per_100km == null ? "—" : d.totals.l_per_100km.toFixed(1))}
          {tile(t("fuel.kpi.refueled"), `${d.totals.refueled_l.toFixed(1)} l`)}{tile(t("fuel.kpi.drained"), `${d.totals.drained_l.toFixed(1)} l`)}
        </div>
      ) : <p className="text-sm text-slate-500">{t("dash.fuel_none")}</p>}
    </section>
  );
}

export default function DashboardPage() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/dashboard"), refetchInterval: 30_000 });

  if (q.isError) {
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-6">
        <p className="text-red-700">{t("dash.error")}</p>
        <button onClick={() => q.refetch()} className="mt-3 rounded-lg bg-red-600 px-3 py-1 text-white">{t("dash.retry")}</button>
      </div>
    );
  }
  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold text-brand-900">{t("dash.title")}</h1>
      {q.data && q.data.vehicles_total === 0 && <p className="mb-4 text-slate-500">{t("dash.empty")}</p>}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {CARDS.map(({ key, label }) => {
          const v = q.data?.[key];
          return (
            <div key={key} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition-shadow hover:shadow-md" data-testid={`card-${key}`}>
              <div className="flex items-center justify-between text-sm text-slate-500"><span>{t(label)}</span>
                <span className={`grid h-9 w-9 place-items-center rounded-xl ${ICONS[key][1]}`}><Icon name={ICONS[key][0]} /></span></div>
              {q.isLoading ? (
                <div className="mt-2 h-8 w-16 animate-pulse rounded bg-slate-200" data-testid="skeleton" />
              ) : v === null ? (
                <div className="mt-2 text-2xl text-slate-400" title={t("dash.not_available")}>—</div>
              ) : (
                <div className="mt-2 text-3xl font-semibold text-brand-900">{v as number}</div>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {can("live.read") && <FleetNow />}
        {can("notifications.read") && <RecentAlerts />}
        {can("fuel.read") && <FuelToday />}
      </div>
    </div>
  );
}
