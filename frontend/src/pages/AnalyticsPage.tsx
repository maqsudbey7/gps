import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import BarChart from "../components/BarChart";
import { QueryState, btnPrimary, inputCls } from "../components/ui";
import { t } from "../i18n";
import { addDays, daysBetween, formatDateTime, hours, todayStr } from "../lib/format";
import type { Overview, Page, Vehicle } from "../lib/types";

const num = (v: number | null | undefined, d = 1) => (v == null ? "—" : v.toFixed(d));

function Kpi({ id, label, value }: { id: string; label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3" data-testid={`kpi-${id}`}>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-semibold text-brand-900">{value}</div>
    </div>
  );
}

function Th({ keys }: { keys: string[] }) {
  return <thead className="bg-slate-50 text-slate-500"><tr>{keys.map((k) => <th key={k} className="px-3 py-2 font-medium">{t(k)}</th>)}</tr></thead>;
}

export default function AnalyticsPage() {
  const today = todayStr();
  const [from, setFrom] = useState(addDays(today, -6));
  const [to, setTo] = useState(today);
  const [vehicle, setVehicle] = useState("");
  const [applied, setApplied] = useState({ from: addDays(today, -6), to: today, vehicle: "" });
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const err = from > to ? t("route.range_order") : daysBetween(from, to) > 31 ? t("an.range_max") : null;
  const q = useQuery({
    queryKey: ["analytics", applied],
    queryFn: () => {
      const p = new URLSearchParams({ date_from: applied.from, date_to: applied.to });
      if (applied.vehicle) p.set("vehicle_id", applied.vehicle);
      return api<Overview>(`/analytics/overview?${p}`);
    },
  });
  const o = q.data;
  const tt = o?.totals;
  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold text-brand-900">{t("an.title")}</h1>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">{t("route.from")}<input type="date" className={`${inputCls} w-44`} value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="text-sm font-medium">{t("route.to")}<input type="date" className={`${inputCls} w-44`} value={to} min={from} max={today} onChange={(e) => setTo(e.target.value)} /></label>
        <label className="text-sm font-medium">{t("rp.vehicle")}
          <select className={`${inputCls} w-48`} value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
            <option value="">{t("rp.vehicle_all")}</option>
            {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}</option>)}
          </select>
        </label>
        <button className={btnPrimary} disabled={!!err} onClick={() => setApplied({ from, to, vehicle })}>{t("an.apply")}</button>
      </div>
      {err && <p role="alert" className="text-sm text-red-600">{err}</p>}

      <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
        {o && tt && (
          <>
            {tt.trips === 0 && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">{t("an.no_data")}</p>}
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
              <Kpi id="distance" label={t("an.kpi.distance")} value={`${num(tt.distance_km)} ${t("unit.km")}`} />
              <Kpi id="trips" label={t("an.kpi.trips")} value={String(tt.trips)} />
              <Kpi id="moving" label={t("an.kpi.moving")} value={`${hours(tt.moving_s)} ${t("unit.h")}`} />
              <Kpi id="idle" label={t("an.kpi.idle")} value={`${hours(tt.idle_s)} ${t("unit.h")}`} />
              <Kpi id="moving_pct" label={t("an.kpi.moving_pct")} value={tt.moving_pct == null ? "—" : `${tt.moving_pct.toFixed(0)}%`} />
              <Kpi id="max" label={t("an.kpi.max_speed")} value={tt.max_speed == null ? "—" : `${Math.round(tt.max_speed)} ${t("unit.kmh")}`} />
              <Kpi id="avg" label={t("an.kpi.avg_speed")} value={tt.avg_speed == null ? "—" : `${Math.round(tt.avg_speed)} ${t("unit.kmh")}`} />
              <Kpi id="speeding" label={t("an.kpi.speeding")} value={String(tt.speeding)} />
              <Kpi id="active" label={t("an.kpi.active")} value={`${tt.active_vehicles} / ${tt.vehicles}`} />
            </div>
            <p className="text-xs text-slate-500">{o.speeding_note}</p>

            <div className="grid gap-4 lg:grid-cols-2">
              <BarChart title={t("an.chart.days")} unit={t("unit.km")} data={o.days.map((d) => ({ label: d.date.slice(8) + "." + d.date.slice(5, 7), value: Math.round(d.distance_km * 10) / 10 }))} />
              <BarChart title={t("an.chart.vehicles")} unit={t("unit.km")} horizontal
                data={o.vehicles.filter((v) => v.distance_km > 0).slice(0, 10).map((v) => ({ label: v.plate_number, value: Math.round(v.distance_km * 10) / 10 }))} />
            </div>

            <section className="space-y-2"><h2 className="font-semibold text-brand-900">{t("an.vehicles")}</h2>
              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm" aria-label={t("an.vehicles")}>
                <Th keys={["an.col.vehicle", "an.col.distance", "an.col.trips", "an.col.moving", "an.col.work", "an.col.moving_pct", "an.col.active_days", "an.col.max", "an.col.speeding"]} />
                <tbody>{o.vehicles.map((v) => (
                  <tr key={v.vehicle_id} className="border-t border-slate-100">
                    <td className="px-3 py-2 font-medium">{v.plate_number}</td><td className="px-3 py-2">{num(v.distance_km)}</td><td className="px-3 py-2">{v.trips}</td>
                    <td className="px-3 py-2">{hours(v.moving_s)}</td><td className="px-3 py-2">{hours(v.work_s)}</td>
                    <td className="px-3 py-2">{v.moving_pct == null ? "—" : `${v.moving_pct.toFixed(0)}%`}</td>
                    <td className="px-3 py-2">{v.active_days} ({v.active_days_pct.toFixed(0)}%)</td>
                    <td className="px-3 py-2">{v.max_speed == null ? "—" : Math.round(v.max_speed)}</td><td className="px-3 py-2">{v.speeding}</td>
                  </tr>))}</tbody></table></div></section>

            <div className="grid gap-4 lg:grid-cols-2">
              <section className="space-y-2"><h2 className="font-semibold text-brand-900">{t("an.drivers")}</h2>
                <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm" aria-label={t("an.drivers")}>
                  <Th keys={["an.col.driver", "an.col.distance", "an.col.trips", "an.col.moving", "an.col.speeding"]} />
                  <tbody>{o.drivers.length === 0 && <tr><td colSpan={5} className="px-3 py-3 text-slate-500">{t("an.no_data")}</td></tr>}
                    {o.drivers.map((d) => <tr key={d.driver_id ?? "none"} className="border-t border-slate-100"><td className="px-3 py-2 font-medium">{d.name}</td>
                      <td className="px-3 py-2">{num(d.distance_km)}</td><td className="px-3 py-2">{d.trips}</td><td className="px-3 py-2">{hours(d.moving_s)}</td><td className="px-3 py-2">{d.speeding}</td></tr>)}</tbody></table></div></section>
              <section className="space-y-2"><h2 className="font-semibold text-brand-900">{t("an.geofences")}</h2>
                <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm" aria-label={t("an.geofences")}>
                  <Th keys={["an.col.geofence", "an.col.visits", "an.col.inside"]} />
                  <tbody>{o.geofences.length === 0 && <tr><td colSpan={3} className="px-3 py-3 text-slate-500">{t("an.no_data")}</td></tr>}
                    {o.geofences.map((g) => <tr key={g.geofence_id} className="border-t border-slate-100"><td className="px-3 py-2 font-medium">{g.name}</td><td className="px-3 py-2">{g.visits}</td><td className="px-3 py-2">{hours(g.inside_s)}</td></tr>)}</tbody></table></div></section>
            </div>

            <section className="space-y-2"><h2 className="font-semibold text-brand-900">{t("an.attention")}</h2>
              {o.devices_attention.length === 0 ? <p className="text-sm text-slate-500">{t("an.all_ok")}</p> : (
                <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm" aria-label={t("an.attention")}>
                  <Th keys={["an.col.imei", "an.col.vehicle", "an.col.status", "an.col.last_seen"]} />
                  <tbody>{o.devices_attention.map((d) => <tr key={d.imei} className="border-t border-slate-100"><td className="px-3 py-2 font-mono">{d.imei}</td><td className="px-3 py-2">{d.plate_number ?? "—"}</td>
                    <td className="px-3 py-2">{t(`conn.${d.status}`)}</td><td className="px-3 py-2">{d.last_seen_at ? formatDateTime(d.last_seen_at) : t("an.never")}</td></tr>)}</tbody></table></div>)}
            </section>

            <section className="rounded-xl border border-dashed border-slate-300 p-3 text-sm text-slate-600"><b>{t("an.fuel")}:</b> {t("an.fuel_note")}</section>
          </>
        )}
      </QueryState>
    </div>
  );
}
