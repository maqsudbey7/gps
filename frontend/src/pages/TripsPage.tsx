import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Pagination, QueryState, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { daysBetween, formatDateTime, formatDuration, todayStr } from "../lib/format";
import type { Page, Trip, TripRules, Vehicle } from "../lib/types";

const RULE_KEYS = ["moving_speed_kmh", "min_stop_seconds", "min_trip_distance_m", "min_trip_duration_s", "max_gap_seconds", "pause_min_seconds"];

function Rules({ canEdit }: { canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["trip-rules"], queryFn: () => api<TripRules>("/trips/rules"), enabled: open });
  const [vals, setVals] = useState<Record<string, string>>({});
  useEffect(() => { if (q.data) setVals(Object.fromEntries(Object.entries(q.data.rules).map(([k, v]) => [k, String(v)]))); }, [q.data]);
  const errors: Record<string, string> = {};
  if (q.data) {
    for (const k of RULE_KEYS) {
      const [lo, hi] = q.data.limits[k];
      const n = Number(vals[k]);
      if (vals[k] === "" || vals[k] === undefined || Number.isNaN(n) || n < lo || n > hi) errors[k] = t("trips.rules.range").replace("{lo}", String(lo)).replace("{hi}", String(hi));
    }
  }
  const save = useMutation({
    mutationFn: () => api("/trips/rules", { method: "PUT", body: JSON.stringify(Object.fromEntries(RULE_KEYS.map((k) => [k, Number(vals[k])]))) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["trip-rules"] }); qc.invalidateQueries({ queryKey: ["trips"] }); toast(t("trips.rules.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3">
      <button className="font-semibold text-brand-900" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{t("trips.rules")} {open ? "▾" : "▸"}</button>
      {open && (
        <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
          <p className="mt-2 text-xs text-slate-500">{t("trips.rules.hint")}</p>
          <form className="mt-3 grid gap-3 md:grid-cols-3" noValidate onSubmit={(e) => { e.preventDefault(); if (Object.keys(errors).length === 0) save.mutate(); }}>
            {RULE_KEYS.map((k) => (
              <Field key={k} label={t(`trips.rules.${k}`)} error={errors[k]}>
                <input inputMode="decimal" className={inputCls} disabled={!canEdit} value={vals[k] ?? ""} onChange={(e) => setVals((v) => ({ ...v, [k]: e.target.value }))} />
              </Field>
            ))}
            {canEdit && <div className="md:col-span-3"><button className={btnPrimary} disabled={save.isPending || Object.keys(errors).length > 0}>{t("common.save")}</button></div>}
          </form>
        </QueryState>
      )}
    </section>
  );
}

export default function TripsPage() {
  const { can } = useAuth();
  const [vehicle, setVehicle] = useState("");
  const [from, setFrom] = useState(todayStr());
  const [to, setTo] = useState(todayStr());
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const maxDays = vehicle ? 31 : 3;
  const rangeError = from > to ? t("route.range_order") : daysBetween(from, to) > maxDays ? `${maxDays} ${t("trips.max_days")}` : null;
  const list = useQuery({
    queryKey: ["trips", { vehicle, from, to, page }],
    enabled: !rangeError,
    queryFn: () => {
      const p = new URLSearchParams({ date_from: from, date_to: to, page: String(page), page_size: String(pageSize) });
      if (vehicle) p.set("vehicle_id", vehicle);
      return api<Page<Trip>>(`/trips?${p}`);
    },
  });
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold text-brand-900">{t("trips.title")}</h1>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">{t("route.vehicle")}
          <select className={`${inputCls} w-56`} value={vehicle} onChange={(e) => { setVehicle(e.target.value); setPage(1); }}>
            <option value="">{t("common.all")}</option>
            {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium">{t("route.from")}<input type="date" className={`${inputCls} w-44`} value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} /></label>
        <label className="text-sm font-medium">{t("route.to")}<input type="date" className={`${inputCls} w-44`} value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} /></label>
      </div>
      <p className="text-xs text-slate-500">{t("trips.fleet_hint")}. {t("trips.day_note")}.</p>
      {rangeError && <p role="alert" className="text-sm text-red-600">{rangeError}</p>}
      {!rangeError && (
        <QueryState isLoading={list.isLoading} isError={list.isError} empty={list.data?.items.length === 0} refetch={list.refetch}>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-slate-500"><tr>
                {["trips.vehicle", "trips.start", "trips.end", "trips.distance", "trips.duration", "trips.max_speed", "trips.avg_speed", "trips.stops", "trips.driver", "common.actions"]
                  .map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}
              </tr></thead>
              <tbody>
                {list.data?.items.map((x) => (
                  <tr key={x.id} className="border-t border-slate-100">
                    <td className="px-3 py-2 font-medium">{x.vehicle_plate}</td>
                    <td className="px-3 py-2">{formatDateTime(x.started_at)}</td>
                    <td className="px-3 py-2">{formatDateTime(x.ended_at)}{x.in_progress && <span className="ml-1 rounded-full bg-green-100 px-2 text-xs text-green-700">{t("route.in_progress")}</span>}</td>
                    <td className="px-3 py-2">{x.distance_km.toFixed(1)} {t("unit.km")}</td>
                    <td className="px-3 py-2">{formatDuration(x.duration_s)}</td>
                    <td className="px-3 py-2">{x.max_speed_kmh != null ? Math.round(x.max_speed_kmh) : "—"}</td>
                    <td className="px-3 py-2">{x.avg_speed_kmh != null ? Math.round(x.avg_speed_kmh) : "—"}</td>
                    <td className="px-3 py-2">{x.stops_count}</td>
                    <td className="px-3 py-2">{x.driver_name ?? "—"}</td>
                    <td className="px-3 py-2"><Link className="text-brand-600 hover:underline" to={`/routes?vehicle=${x.vehicle_id}&from=${x.day}&to=${x.day}&trip=${x.id}`}>{t("trips.open")}</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage} />
        </QueryState>
      )}
      <Rules canEdit={can("settings.write")} />
    </div>
  );
}
