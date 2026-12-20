import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, api, downloadFile } from "../api/client";
import RouteMap from "../components/RouteMap";
import { QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { daysBetween, formatDate, formatDateTime, formatDuration, formatTime, todayStr } from "../lib/format";
import { positionAt, timeline } from "../lib/playback";
import type { Page, RouteData, Trip, Vehicle } from "../lib/types";

const SPEEDS = [10, 30, 100, 300];

function Card({ label, value, id }: { label: string; value: string; id: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3" data-testid={`sum-${id}`}>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-lg font-semibold text-brand-900">{value}</div>
    </div>
  );
}

export default function RoutesPage() {
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const vehicleId = sp.get("vehicle") ?? "";
  const [from, setFrom] = useState(sp.get("from") ?? todayStr());
  const [to, setTo] = useState(sp.get("to") ?? sp.get("from") ?? todayStr());
  const [applied, setApplied] = useState({ vehicleId, from, to });
  const [tripId, setTripId] = useState<string | null>(sp.get("trip"));
  const [vehicle, setVehicle] = useState(vehicleId);

  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const rangeError = from > to ? t("route.range_order") : daysBetween(from, to) > 7 ? t("route.max_range") : null;

  const q = useQuery({
    queryKey: ["route", applied],
    enabled: !!applied.vehicleId,
    queryFn: () => api<RouteData>(`/vehicles/${applied.vehicleId}/route?date_from=${applied.from}&date_to=${applied.to}`),
  });
  const data = q.data;

  const show = () => {
    if (!vehicle || rangeError) return;
    setApplied({ vehicleId: vehicle, from, to });
    setTripId(null);
    setSp({ vehicle, from, to });
  };

  // --- animatsiya ---
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(100);
  const [elapsed, setElapsed] = useState(0);
  const points = data?.points ?? [];
  const tl = useMemo(() => timeline(points), [points]);
  const pos = useMemo(() => (elapsed > 0 || playing ? positionAt(points, tl.at, elapsed) : null), [points, tl, elapsed, playing]);
  const total = useRef(0);
  total.current = tl.total;
  useEffect(() => { setPlaying(false); setElapsed(0); }, [data]);
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      setElapsed((e) => {
        const n = e + 0.1 * speed;
        if (n >= total.current) { setPlaying(false); return total.current; }
        return n;
      });
    }, 100);
    return () => clearInterval(id);
  }, [playing, speed]);

  const trip = data?.trips.find((x) => x.id === tripId) ?? null;
  const highlight = trip ? { from: new Date(trip.started_at).getTime(), to: new Date(trip.ended_at).getTime() } : null;

  const doExport = async (fmt: "csv" | "gpx") => {
    try {
      await downloadFile(`/vehicles/${applied.vehicleId}/route/export?format=${fmt}&date_from=${applied.from}&date_to=${applied.to}`, `route.${fmt}`);
    } catch (e) {
      toast(e instanceof ApiError ? `${t("route.export_failed")}: ${e.message}` : t("route.export_failed"), "err");
    }
  };

  const s = data?.summary;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold text-brand-900">{t("route.title")}</h1>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">{t("route.vehicle")}
          <select className={`${inputCls} w-56`} value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
            <option value="">{t("route.pick_vehicle")}</option>
            {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}{v.name ? ` — ${v.name}` : ""}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium">{t("route.from")}<input type="date" className={`${inputCls} w-44`} value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="text-sm font-medium">{t("route.to")}<input type="date" className={`${inputCls} w-44`} value={to} min={from} onChange={(e) => setTo(e.target.value)} /></label>
        <button className={btnPrimary} disabled={!vehicle || !!rangeError} onClick={show}>{t("route.show")}</button>
        {data && data.total_points > 0 && (
          <>
            <button className={btnGhost} onClick={() => doExport("csv")}>{t("route.export_csv")}</button>
            <button className={btnGhost} onClick={() => doExport("gpx")}>{t("route.export_gpx")}</button>
          </>
        )}
      </div>
      {rangeError && <p role="alert" className="text-sm text-red-600">{rangeError}</p>}

      {!applied.vehicleId ? null : (
        <QueryState isLoading={q.isLoading} isError={q.isError} empty={data?.total_points === 0} refetch={q.refetch}>
          {data && s && (
            <>
              {data.simplified && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
                {t("route.simplified").replace("{shown}", String(data.points.length)).replace("{total}", String(data.total_points))}</p>}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
                <Card id="distance" label={t("route.summary.distance")} value={`${s.distance_km.toFixed(1)} ${t("unit.km")}`} />
                <Card id="trips" label={t("route.summary.trips")} value={String(s.trips_count)} />
                <Card id="moving" label={t("route.summary.moving")} value={formatDuration(s.moving_s)} />
                <Card id="stopped" label={t("route.summary.stopped")} value={formatDuration(s.stopped_s)} />
                <Card id="stops" label={t("route.summary.stops")} value={String(s.stops_count)} />
                <Card id="max" label={t("route.summary.max_speed")} value={s.max_speed_kmh != null ? `${Math.round(s.max_speed_kmh)} ${t("unit.kmh")}` : "—"} />
                <Card id="avg" label={t("route.summary.avg_speed")} value={s.avg_speed_kmh != null ? `${Math.round(s.avg_speed_kmh)} ${t("unit.kmh")}` : "—"} />
              </div>
              <div className="flex flex-col gap-4 lg:flex-row">
                <div className="flex flex-col gap-2 lg:flex-1">
                  <div className="h-[420px] overflow-hidden rounded-xl border border-slate-200">
                    <RouteMap points={data.points} stops={data.stops} highlight={highlight} marker={pos ? { lat: pos.lat, lon: pos.lon } : null} />
                  </div>
                  <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-3 text-sm" aria-label="animatsiya">
                    <button className={btnPrimary} onClick={() => { if (elapsed >= tl.total) setElapsed(0); setPlaying((p) => !p); }}>
                      {playing ? t("route.pause") : t("route.play")}
                    </button>
                    <button className={btnGhost} onClick={() => { setPlaying(false); setElapsed(0); }}>{t("route.restart")}</button>
                    <label className="flex items-center gap-1">{t("route.speed")}
                      <select className={`${inputCls} !mt-0 w-24`} value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label={t("route.speed")}>
                        {SPEEDS.map((x) => <option key={x} value={x}>x{x}</option>)}
                      </select>
                    </label>
                    <input type="range" min={0} max={Math.max(1, Math.round(tl.total))} value={Math.round(Math.min(elapsed, tl.total))}
                      onChange={(e) => { setPlaying(false); setElapsed(Number(e.target.value)); }} className="min-w-40 flex-1" aria-label={t("route.playing_at")} />
                    <span data-testid="playback-time" className="w-40 text-right font-mono">{pos ? formatDateTime(new Date(pos.time)) : "—"}</span>
                  </div>
                  <p className="text-xs text-slate-500">{t("route.skip_note")}. {t("trips.day_note")}.</p>
                </div>
                <aside className="flex flex-col gap-3 lg:w-96">
                  <section className="rounded-xl border border-slate-200 bg-white p-3">
                    <h2 className="mb-2 font-semibold text-brand-900">{t("route.trips")}</h2>
                    {data.trips.length === 0 && <p className="text-sm text-slate-500">{t("common.empty")}</p>}
                    <ul className="space-y-1">
                      {data.trips.length > 0 && (
                        <li><button className={`w-full rounded-lg px-2 py-1 text-left text-sm ${tripId === null ? "bg-brand-50" : "hover:bg-slate-100"}`} onClick={() => setTripId(null)}>{t("route.all_trips")}</button></li>
                      )}
                      {data.trips.map((x: Trip) => (
                        <li key={x.id}>
                          <button className={`w-full rounded-lg px-2 py-1 text-left text-sm ${tripId === x.id ? "bg-brand-50" : "hover:bg-slate-100"}`} onClick={() => setTripId(x.id)} aria-pressed={tripId === x.id}>
                            <span className="font-medium">{formatDate(x.started_at)} {formatTime(x.started_at)}–{formatTime(x.ended_at)}</span>
                            <span className="block text-xs text-slate-600">
                              {x.distance_km.toFixed(1)} {t("unit.km")} · {formatDuration(x.duration_s)}
                              {x.in_progress && ` · ${t("route.in_progress")}`}{x.incomplete && ` · ${t("route.incomplete")}`}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </section>
                  <section className="rounded-xl border border-slate-200 bg-white p-3">
                    <h2 className="mb-2 font-semibold text-brand-900">{t("route.stops")}</h2>
                    {data.stops.length === 0 && <p className="text-sm text-slate-500">{t("common.empty")}</p>}
                    <ul className="space-y-1 text-sm">
                      {data.stops.map((x) => (
                        <li key={x.id}>
                          <span className="font-medium">{formatTime(x.arrived_at)}–{x.departed_at ? formatTime(x.departed_at) : t("route.stop.ongoing")}</span>
                          <span className="block text-xs text-slate-600">
                            {formatDuration(x.duration_s)}{x.ignition_on === true && ` · ${t("route.stop.engine_on")}`}{x.ignition_on === false && ` · ${t("route.stop.engine_off")}`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                </aside>
              </div>
            </>
          )}
        </QueryState>
      )}
    </div>
  );
}
