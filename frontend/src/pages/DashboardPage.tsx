import { useQuery } from "@tanstack/react-query";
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

export default function DashboardPage() {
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
    </div>
  );
}
