import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import LineChart from "../components/LineChart";
import { Field, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { daysBetween, formatDateTime, todayStr } from "../lib/format";
import { type CalRow, toLiters, validateCal } from "../lib/fuel";
import type { FuelLevels, FuelSensorCfg, FuelSummary, Page, Vehicle } from "../lib/types";

type Tab = "levels" | "sensor";
interface Detected { key: string; last: number; min: number; max: number; count: number }

function Kpi({ id, label, value }: { id: string; label: string; value: string }) {
  return <div className="rounded-xl border border-slate-200 bg-white p-3" data-testid={`fuel-${id}`}><div className="text-xs text-slate-500">{label}</div><div className="mt-1 text-lg font-semibold text-brand-900">{value}</div></div>;
}

const l1 = (v: number | null | undefined, unit = "l") => (v == null ? "—" : `${v.toFixed(1)} ${unit}`);

function Levels({ vehicleId, from, to, onSetup, canWrite }: { vehicleId: string; from: string; to: string; onSetup: () => void; canWrite: boolean }) {
  const q = useQuery({ queryKey: ["fuel-levels", vehicleId, from, to], queryFn: () => api<FuelLevels>(`/fuel/vehicles/${vehicleId}/levels?date_from=${from}&date_to=${to}`) });
  const d = q.data;
  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
      {d && !d.configured && (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-slate-600">
          <p>{t("fuel.not_configured")}</p>
          {canWrite && <button className={`${btnPrimary} mt-3`} onClick={onSetup}>{t("fuel.go_setup")}</button>}
        </div>
      )}
      {d && d.configured && (
        <div className="space-y-4">
          {d.overuse && (
            <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800" data-testid="fuel-overuse">
              <div className="font-semibold">{t("fuel.over.title").replace("{pct}", d.overuse.over_pct.toFixed(0))}</div>
              <p className="mt-1">{t("fuel.over.body").replace("{km}", d.overuse.distance_km.toFixed(0)).replace("{used}", d.overuse.consumed_l.toFixed(0)).replace("{exp}", d.overuse.expected_l.toFixed(0)).replace("{extra}", d.overuse.extra_l.toFixed(0))}</p>
              <p className="mt-1 text-xs">{t("fuel.over.hint")}</p>
            </div>)}
          {!d.calibrated && <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">{t("fuel.raw_mode")}</p>}
          {d.summary && (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
              <Kpi id="start" label={t("fuel.kpi.start")} value={l1(d.summary.start_l)} />
              <Kpi id="end" label={t("fuel.kpi.end")} value={l1(d.summary.end_l)} />
              <Kpi id="refueled" label={t("fuel.kpi.refueled")} value={l1(d.summary.refueled_l)} />
              <Kpi id="drained" label={t("fuel.kpi.drained")} value={l1(d.summary.drained_l)} />
              <Kpi id="consumed" label={t("fuel.kpi.consumed")} value={l1(d.summary.consumed_l)} />
              <Kpi id="distance" label={t("fuel.kpi.distance")} value={l1(d.summary.distance_km, "km")} />
              <Kpi id="l100" label={t("fuel.kpi.l100")} value={d.summary.l_per_100km == null ? "—" : d.summary.l_per_100km.toFixed(1)} />
            </div>
          )}
          <LineChart title={d.calibrated ? t("fuel.chart.liters") : t("fuel.chart.raw")} unit={d.calibrated ? "l" : "xom"} color={d.calibrated ? "#2563eb" : "#64748b"}
            points={d.points.map((p) => ({ t: new Date(p.t).getTime(), v: d.calibrated ? p.liters : p.raw }))}
            markers={d.events.map((e) => ({ t: new Date(e.start).getTime(), color: e.kind === "refuel" ? "#16a34a" : "#dc2626", label: `${t(`fuel.ev.${e.kind}`)} ${e.liters} l` }))} />
          <section className="space-y-2"><h2 className="font-semibold text-brand-900">{t("fuel.events")}</h2>
            {d.events.length === 0 ? <p className="text-sm text-slate-500">{d.calibrated ? t("fuel.no_events") : "—"}</p> : (
              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm" aria-label={t("fuel.events")}>
                <thead className="bg-slate-50 text-slate-500"><tr>{["fuel.col.kind", "fuel.col.start", "fuel.col.end", "fuel.col.liters", "fuel.col.before", "fuel.col.after"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}</tr></thead>
                <tbody>{d.events.map((e) => (
                  <tr key={e.start} className="border-t border-slate-100"><td className={`px-3 py-2 font-medium ${e.kind === "drain" ? "text-red-600" : "text-green-700"}`}>{t(`fuel.ev.${e.kind}`)}</td>
                    <td className="px-3 py-2">{formatDateTime(e.start)}</td><td className="px-3 py-2">{formatDateTime(e.end)}</td><td className="px-3 py-2">{e.liters}</td><td className="px-3 py-2">{e.before}</td><td className="px-3 py-2">{e.after}</td></tr>))}</tbody></table></div>)}
            {d.events.some((e) => e.kind === "drain") && <p className="text-sm text-red-700">{t("fuel.drain_warn")}</p>}
          </section>
          {d.calibrated && <p className="text-xs text-slate-500">{t("fuel.formula")}</p>}
        </div>
      )}
    </QueryState>
  );
}

function Step({ n, title, hint, done, children }: { n: number; title: string; hint?: string; done?: boolean; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-start gap-3">
        <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-semibold ${done ? "bg-green-100 text-green-700" : "bg-brand-50 text-brand-600"}`}>{done ? "✓" : n}</span>
        <div><h2 className="font-semibold text-brand-900">{title}</h2>{hint && <p className="mt-0.5 text-sm text-slate-500">{hint}</p>}</div>
      </div>
      {children}
    </section>
  );
}

function SensorForm({ vehicleId }: { vehicleId: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useAuth();
  const canWrite = can("fuel.write");
  const q = useQuery({ queryKey: ["fuel-sensor", vehicleId], queryFn: () => api<{ configured: boolean; sensor: FuelSensorCfg | null; detected_sources: Detected[] }>(`/fuel/vehicles/${vehicleId}/sensor`) });
  const [source, setSource] = useState("");
  const [cap, setCap] = useState("");
  const [smooth, setSmooth] = useState("5");
  const [refuel, setRefuel] = useState("8");
  const [drain, setDrain] = useState("10");
  const [rows, setRows] = useState<{ raw: string; l: string }[]>([]);
  const [norm, setNorm] = useState("");
  const [overPct, setOverPct] = useState("30");
  const [empty, setEmpty] = useState("");
  const [full, setFull] = useState("");

  useEffect(() => {
    const s = q.data?.sensor;
    if (!q.data) return;
    setSource(s?.source ?? "");
    setCap(s?.tank_capacity_l != null ? String(s.tank_capacity_l) : "");
    setNorm(s?.norm_l_per_100km != null ? String(s.norm_l_per_100km) : ""); setOverPct(String(s?.overuse_pct ?? 30));
    setSmooth(String(s?.smoothing ?? 5)); setRefuel(String(s?.refuel_min_l ?? 8)); setDrain(String(s?.drain_min_l ?? 10));
    const cal = s?.calibration ?? [];
    setRows(cal.map(([r, l]) => ({ raw: String(r), l: String(l) })));
    if (cal.length === 2 && cal[0][1] === 0) { setEmpty(String(cal[0][0])); setFull(String(cal[1][0])); }
  }, [q.data]);

  const capN = cap.trim() === "" ? null : Number(cap);
  const errs: Record<string, string> = {};
  if (!/^io_\d{1,5}$/.test(source)) errs.source = t("fuel.source_invalid");
  if (capN !== null && (Number.isNaN(capN) || capN <= 0)) errs.cap = ">0";
  if (norm.trim() !== "" && (Number.isNaN(Number(norm)) || Number(norm) <= 0 || Number(norm) > 500)) errs.norm = ">0";
  if (Number.isNaN(Number(overPct)) || Number(overPct) < 5 || Number(overPct) > 300) errs.over = "5–300";
  const calErr = validateCal(rows, capN);
  const table: CalRow[] = calErr || rows.length < 2 ? [] : rows.map((r) => [Number(r.raw), Number(r.l)]);
  const det = q.data?.detected_sources.find((x) => x.key === source);
  const liters = det ? toLiters(det.last, table) : null;
  const pct = liters != null && capN ? Math.max(0, Math.min(100, (liters / capN) * 100)) : null;

  const save = useMutation({
    mutationFn: () => api(`/fuel/vehicles/${vehicleId}/sensor`, { method: "PUT", body: JSON.stringify({ source, tank_capacity_l: capN, calibration: rows.map((r) => [Number(r.raw), Number(r.l)]),
      smoothing: Number(smooth), refuel_min_l: Number(refuel), drain_min_l: Number(drain),
      norm_l_per_100km: norm.trim() === "" ? null : Number(norm), overuse_pct: Number(overPct) }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["fuel-sensor", vehicleId] }); qc.invalidateQueries({ queryKey: ["fuel-levels"] }); toast(t("fuel.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const del = useMutation({
    mutationFn: () => api(`/fuel/vehicles/${vehicleId}/sensor`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["fuel-sensor", vehicleId] }); qc.invalidateQueries({ queryKey: ["fuel-levels"] }); toast(t("common.saved")); },
  });
  const setRow = (i: number, k: "raw" | "l", v: string) => setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  // "Bo'sh" va "to'la" qiymatlari to'ldirilgach jadval o'zi tuziladi
  const quickOk = capN != null && capN > 0 && empty.trim() !== "" && full.trim() !== "" && !Number.isNaN(Number(empty)) && !Number.isNaN(Number(full)) && Number(empty) !== Number(full);
  const buildTable = () => setRows([{ raw: empty.trim(), l: "0" }, { raw: full.trim(), l: String(capN) }]);
  const hasErr = Object.keys(errs).length > 0 || !!calErr;
  const sourceDone = !errs.source && source !== "";
  const calibrated = table.length >= 2;

  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
      <form noValidate className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (!hasErr) save.mutate(); }}>
        <div className={`flex items-center gap-2 rounded-xl px-4 py-2 text-sm ${q.data?.configured && calibrated ? "bg-green-50 text-green-800" : "bg-amber-50 text-amber-800"}`}>
          <span className="font-semibold">{q.data?.configured && calibrated ? t("fuel.wiz.ready") : t("fuel.wiz.todo")}</span>
          <span className="text-xs opacity-80">{t("fuel.wiz.intro")}</span>
        </div>

        <Step n={1} title={t("fuel.wiz.s1")} hint={t("fuel.wiz.s1h")} done={sourceDone}>
          {q.data?.detected_sources.length ? (
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">{q.data.detected_sources.map((s) => (
              <button type="button" key={s.key} disabled={!canWrite} onClick={() => setSource(s.key)} aria-pressed={source === s.key}
                className={`rounded-xl border p-3 text-left transition-colors ${source === s.key ? "border-brand-600 bg-brand-50 ring-2 ring-brand-100" : "border-slate-200 hover:border-brand-500 hover:bg-slate-50"}`}>
                <div className="flex items-center justify-between"><b className="font-mono text-sm">{s.key}</b>{source === s.key && <span className="text-brand-600">✓</span>}</div>
                <div className="mt-1 text-lg font-semibold text-slate-800">{s.last}</div>
                <div className="text-xs text-slate-500">{t("fuel.wiz.range")}: {s.min} – {s.max}</div>
              </button>))}</div>
          ) : <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-600">{t("fuel.wiz.none")}</p>}
          <details className="mt-3 text-sm"><summary className="cursor-pointer text-brand-600">{t("fuel.wiz.manual")}</summary>
            <div className="mt-2 max-w-xs"><Field label={t("fuel.sensor.source")} error={errs.source}><input className={inputCls} disabled={!canWrite} placeholder="io_9" value={source} onChange={(e) => setSource(e.target.value.trim())} /></Field></div></details>
        </Step>

        <Step n={2} title={t("fuel.wiz.s2")} hint={t("fuel.wiz.s2h")} done={capN != null && !errs.cap}>
          <div className="flex max-w-xs items-center gap-2">
            <input inputMode="decimal" aria-label={t("fuel.sensor.capacity")} className={inputCls} disabled={!canWrite} placeholder="200" value={cap} onChange={(e) => setCap(e.target.value)} />
            <span className="mt-1 text-slate-500">l</span>
          </div>
          {errs.cap && <span role="alert" className="text-xs text-red-600">{errs.cap}</span>}
        </Step>

        <Step n={3} title={t("fuel.wiz.s3")} hint={t("fuel.wiz.s3h")} done={calibrated}>
          <div className="grid gap-3 md:grid-cols-2">
            {([["empty", empty, setEmpty, "fuel.wiz.empty", "fuel.wiz.empty_h"], ["full", full, setFull, "fuel.wiz.full", "fuel.wiz.full_h"]] as const).map(([k, v, set, label, hint]) => (
              <div key={k} className="rounded-xl bg-slate-50 p-3">
                <div className="font-medium text-slate-800">{t(label)}</div>
                <p className="text-xs text-slate-500">{t(hint)}</p>
                <div className="mt-2 flex items-center gap-2">
                  <input inputMode="decimal" aria-label={t(label)} className={`${inputCls} !mt-0`} disabled={!canWrite} placeholder={t("fuel.cal.raw")} value={v} onChange={(e) => set(e.target.value)} />
                  {det && canWrite && <button type="button" className={`${btnGhost} whitespace-nowrap`} onClick={() => set(String(det.last))}>{t("fuel.wiz.take")} ({det.last})</button>}
                </div>
              </div>))}
          </div>
          {canWrite && <button type="button" className={`${btnPrimary} mt-3`} disabled={!quickOk} onClick={buildTable}>{t("fuel.wiz.build")}</button>}
          {!capN && <p className="mt-2 text-xs text-amber-700">{t("fuel.wiz.need_cap")}</p>}
          {calErr && <p role="alert" className="mt-2 text-sm text-red-600">{t(calErr)}</p>}

          {det && calibrated && (
            <div className="mt-4 rounded-xl border border-brand-100 bg-brand-50 p-4" data-testid="fuel-preview">
              <div className="text-sm text-slate-600">{t("fuel.wiz.now")} <span className="font-mono">({source} = {det.last})</span></div>
              {liters != null ? (<>
                <div className="mt-1 text-2xl font-bold text-brand-900">{liters.toFixed(1)} l{pct != null && <span className="ml-2 text-base font-medium text-slate-500">{pct.toFixed(0)}%</span>}</div>
                {pct != null && <div className="mt-2 h-3 overflow-hidden rounded-full bg-white"><div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${pct}%` }} /></div>}
                <p className="mt-2 text-xs text-slate-500">{t("fuel.wiz.check")}</p>
              </>) : <p className="mt-1 text-sm text-amber-700">{t("fuel.cal.out_of_range")}</p>}
            </div>)}

          <details className="mt-4 text-sm"><summary className="cursor-pointer text-brand-600">{t("fuel.wiz.table")}</summary>
            <p className="mt-2 text-xs text-slate-500">{t("fuel.cal.hint")}</p>
            <table className="mt-2 w-full max-w-md text-sm" aria-label={t("fuel.cal.title")}>
              <thead className="text-left text-slate-500"><tr><th className="py-1 font-medium">{t("fuel.cal.raw")}</th><th className="py-1 font-medium">{t("fuel.cal.liters")}</th><th /></tr></thead>
              <tbody>{rows.map((r, i) => (
                <tr key={i}>
                  <td className="pr-2"><input aria-label={`${t("fuel.cal.raw")} ${i + 1}`} inputMode="decimal" className={inputCls} disabled={!canWrite} value={r.raw} onChange={(e) => setRow(i, "raw", e.target.value)} /></td>
                  <td className="pr-2"><input aria-label={`${t("fuel.cal.liters")} ${i + 1}`} inputMode="decimal" className={inputCls} disabled={!canWrite} value={r.l} onChange={(e) => setRow(i, "l", e.target.value)} /></td>
                  <td>{canWrite && <button type="button" className={btnGhost} aria-label={`${t("fuel.cal.remove")} ${i + 1}`} onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>✕</button>}</td>
                </tr>))}</tbody>
            </table>
            {canWrite && <button type="button" className={`${btnGhost} mt-2`} onClick={() => setRows((r) => [...r, { raw: "", l: "" }])}>{t("fuel.cal.add")}</button>}
          </details>
        </Step>

        <Step n={4} title={t("fuel.wiz.s4")} hint={t("fuel.wiz.s4h")} done={norm.trim() !== "" && !errs.norm}>
          <div className="grid max-w-xl gap-3 md:grid-cols-2">
            <Field label={t("fuel.wiz.norm")} error={errs.norm}><input inputMode="decimal" className={inputCls} disabled={!canWrite} placeholder="25" value={norm} onChange={(e) => setNorm(e.target.value)} /></Field>
            <Field label={t("fuel.wiz.over")} error={errs.over}><input inputMode="decimal" className={inputCls} disabled={!canWrite} value={overPct} onChange={(e) => setOverPct(e.target.value)} /></Field>
          </div>
          <p className="mt-2 text-xs text-slate-500">{t("fuel.wiz.norm_ex")}</p>
        </Step>

        <details className="rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-sm"><summary className="cursor-pointer font-medium text-slate-700">{t("fuel.wiz.adv")}</summary>
          <p className="mt-1 text-xs text-slate-500">{t("fuel.wiz.adv_h")}</p>
          <div className="mt-2 grid gap-3 md:grid-cols-3">
            <Field label={t("fuel.sensor.smoothing")}><input inputMode="numeric" className={inputCls} disabled={!canWrite} value={smooth} onChange={(e) => setSmooth(e.target.value)} /></Field>
            <Field label={t("fuel.sensor.refuel_min")}><input inputMode="decimal" className={inputCls} disabled={!canWrite} value={refuel} onChange={(e) => setRefuel(e.target.value)} /></Field>
            <Field label={t("fuel.sensor.drain_min")}><input inputMode="decimal" className={inputCls} disabled={!canWrite} value={drain} onChange={(e) => setDrain(e.target.value)} /></Field>
          </div>
        </details>

        {canWrite && (
          <div className="sticky bottom-3 flex gap-2 rounded-2xl border border-slate-200 bg-white/95 p-3 shadow-lg backdrop-blur">
            <button className={btnPrimary} disabled={hasErr || save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</button>
            {q.data?.configured && <button type="button" className={btnGhost} onClick={() => confirm(t("fuel.delete_confirm")) && del.mutate()}>{t("fuel.delete")}</button>}
          </div>
        )}
      </form>
    </QueryState>
  );
}

function FleetSummary({ from, to, onPick }: { from: string; to: string; onPick: (id: string) => void }) {
  const q = useQuery({ queryKey: ["fuel-fleet", from, to], queryFn: () => api<FuelSummary>(`/fuel/summary?date_from=${from}&date_to=${to}`) });
  const d = q.data;
  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
      {d && (
        <section className="space-y-3">
          <h2 className="font-semibold text-brand-900">{t("fuel.fleet.title")}</h2>
          {d.available ? (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Kpi id="f-consumed" label={t("fuel.kpi.consumed")} value={l1(d.totals.consumed_l)} />
                <Kpi id="f-refueled" label={t("fuel.kpi.refueled")} value={l1(d.totals.refueled_l)} />
                <Kpi id="f-drained" label={t("fuel.kpi.drained")} value={l1(d.totals.drained_l)} />
                <Kpi id="f-l100" label={t("fuel.kpi.l100")} value={d.totals.l_per_100km == null ? "—" : d.totals.l_per_100km.toFixed(1)} />
              </div>
              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white"><table className="w-full text-left text-sm">
                <thead><tr>{["fuel.fleet.vehicle", "fuel.kpi.start", "fuel.kpi.end", "fuel.kpi.refueled", "fuel.kpi.drained", "fuel.kpi.consumed", "fuel.kpi.distance", "fuel.kpi.l100"].map((h) => <th key={h}>{t(h)}</th>)}</tr></thead>
                <tbody>{d.vehicles.map((r) => (
                  <tr key={r.vehicle_id} className="cursor-pointer border-t border-slate-100" onClick={() => onPick(r.vehicle_id)}>
                    <td className="px-3 py-2 font-medium text-brand-600">{r.plate_number}</td><td className="px-3 py-2">{l1(r.start_l)}</td><td className="px-3 py-2">{l1(r.end_l)}</td>
                    <td className="px-3 py-2">{l1(r.refueled_l)}</td><td className="px-3 py-2">{l1(r.drained_l)}</td><td className="px-3 py-2">{l1(r.consumed_l)}</td>
                    <td className="px-3 py-2">{l1(r.distance_km, "km")}</td><td className="px-3 py-2">{r.l_per_100km == null ? "—" : r.l_per_100km.toFixed(1)}</td></tr>))}</tbody></table></div>
              <p className="text-xs text-slate-500">{t("fuel.fleet.pick_hint")}</p>
            </>
          ) : <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-slate-600">{t("fuel.fleet.none")}</p>}
          {d.uncalibrated.length > 0 && <p className="text-sm text-amber-800">{t("fuel.fleet.uncal")}: {d.uncalibrated.join(", ")}</p>}
        </section>)}
    </QueryState>
  );
}

function FuelHelp() {
  return (
    <details className="rounded-2xl border border-brand-100 bg-brand-50/60 p-4 text-sm">
      <summary className="cursor-pointer font-semibold text-brand-900">{t("fuel.help.title")}</summary>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {[1, 2, 3, 4].map((n) => (
          <div key={n} className="rounded-xl bg-white p-3"><div className="font-medium text-slate-800">{t(`fuel.help.h${n}`)}</div><p className="mt-1 text-slate-600">{t(`fuel.help.p${n}`)}</p></div>))}
      </div>
      <p className="mt-3 text-xs text-slate-500">{t("fuel.help.note")}</p>
    </details>
  );
}

export default function FuelPage() {
  const { can } = useAuth();
  const today = todayStr();
  const [vehicle, setVehicle] = useState("");
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [tab, setTab] = useState<Tab>("levels");
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const err = from > to ? t("route.range_order") : daysBetween(from, to) > 31 ? t("fuel.range_max") : null;
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold text-brand-900">{t("fuel.title")}</h1>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium">{t("fuel.vehicle")}
          <select className={`${inputCls} w-56`} value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
            <option value="">{t("fuel.pick")}</option>{vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}</option>)}
          </select></label>
        <label className="text-sm font-medium">{t("route.from")}<input type="date" className={`${inputCls} w-44`} value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="text-sm font-medium">{t("route.to")}<input type="date" className={`${inputCls} w-44`} value={to} min={from} max={today} onChange={(e) => setTo(e.target.value)} /></label>
        <Link to="/reports" className="text-sm text-brand-600 hover:underline">{t("nav.reports")} →</Link>
      </div>
      <FuelHelp />
      {err && <p role="alert" className="text-sm text-red-600">{err}</p>}
      {!vehicle && !err && <FleetSummary from={from} to={to} onPick={setVehicle} />}
      {vehicle && !err && (
        <>
          <div role="tablist" className="flex gap-2 border-b border-slate-200">
            {(["levels", "sensor"] as Tab[]).map((x) => (
              <button key={x} role="tab" aria-selected={tab === x} onClick={() => setTab(x)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === x ? "border-brand-600 font-medium text-brand-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>{t(`fuel.tab.${x}`)}</button>))}
          </div>
          {tab === "levels" ? <Levels vehicleId={vehicle} from={from} to={to} onSetup={() => setTab("sensor")} canWrite={can("fuel.write")} /> : <SensorForm vehicleId={vehicle} />}
        </>
      )}
    </div>
  );
}
