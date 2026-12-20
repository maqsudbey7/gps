import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, downloadFile } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Field, Pagination, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { addDays, daysBetween, formatDate, formatDateTime, todayStr, weekStart } from "../lib/format";
import type { Driver, Page, ReportJob, ReportKind, Vehicle } from "../lib/types";

const PERIOD_KINDS = ["daily", "weekly", "monthly"];
const monthStart = (iso: string) => `${iso.slice(0, 7)}-01`;
const monthEnd = (iso: string) => { const d = new Date(`${monthStart(iso)}T00:00:00Z`); d.setUTCMonth(d.getUTCMonth() + 1, 0); return d.toISOString().slice(0, 10); };
const prevMonthDay = (iso: string) => addDays(monthStart(iso), -1);

function period(job: ReportJob): string {
  const p = job.params;
  if (p.anchor_date) return formatDate(p.anchor_date);
  if (p.date_from) return p.date_from === p.date_to ? formatDate(p.date_from) : `${formatDate(p.date_from)} – ${formatDate(p.date_to)}`;
  return "—";
}

const size = (n: number | null) => (n == null ? "—" : n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

function Jobs({ canWrite, kinds }: { canWrite: boolean; kinds: ReportKind[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["reports", page],
    queryFn: () => api<Page<ReportJob>>(`/reports?page=${page}&page_size=10`),
    refetchInterval: (query) => (query.state.data?.items.some((j) => j.status === "queued" || j.status === "running") ? 3000 : false),
  });
  const del = useMutation({ mutationFn: (id: string) => api(`/reports/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reports"] }), onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err") });
  const label = (k: string) => kinds.find((x) => x.kind === k)?.label ?? k;
  const dl = async (j: ReportJob) => {
    try { await downloadFile(`/reports/${j.id}/download`, j.file_name ?? `hisobot.${j.format}`); }
    catch (e) { toast(e instanceof ApiError && e.status === 410 ? e.message || t("rp.status.expired") : t("rp.download_failed"), "err"); qc.invalidateQueries({ queryKey: ["reports"] }); }
  };
  return (
    <section className="space-y-3">
      <h2 className="font-semibold text-brand-900">{t("rp.jobs")}</h2>
      <QueryState isLoading={q.isLoading} isError={q.isError} empty={q.data?.items.length === 0} refetch={q.refetch}>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500"><tr>{["rp.col.kind", "rp.col.period", "rp.col.status", "rp.col.created", "rp.col.size", "common.actions"].map((h) => <th key={h} className="px-3 py-2 font-medium">{t(h)}</th>)}</tr></thead>
            <tbody>
              {q.data?.items.map((j) => (
                <tr key={j.id} className="border-t border-slate-100 align-top">
                  <td className="px-3 py-2">{label(j.kind)} <span className="uppercase text-xs text-slate-400">{j.format}</span></td>
                  <td className="px-3 py-2">{period(j)}</td>
                  <td className="px-3 py-2">
                    <span className={`rounded-full px-2 py-0.5 text-xs ${j.status === "done" ? "bg-green-100 text-green-700" : j.status === "failed" ? "bg-red-100 text-red-700" : j.status === "expired" ? "bg-slate-200 text-slate-600" : "bg-amber-100 text-amber-700"}`}>{t(`rp.status.${j.status}`)}</span>
                    {j.error && <div className="mt-1 max-w-xs text-xs text-red-600">{j.error}</div>}
                  </td>
                  <td className="px-3 py-2">{formatDateTime(j.created_at)}</td>
                  <td className="px-3 py-2">{size(j.size_bytes)}</td>
                  <td className="space-x-2 whitespace-nowrap px-3 py-2">
                    {j.status === "done" && <button className={btnPrimary} onClick={() => dl(j)}>{t("rp.download")}</button>}
                    {canWrite && j.status !== "queued" && j.status !== "running" && (
                      <button className={btnGhost} onClick={() => confirm(t("rp.delete_confirm")) && del.mutate(j.id)}>{t("common.delete")}</button>)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={10} total={q.data?.total ?? 0} onPage={setPage} />
      </QueryState>
    </section>
  );
}

export default function ReportsPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const canWrite = can("reports.write");
  const kindsQ = useQuery({ queryKey: ["report-kinds"], queryFn: () => api<{ kinds: ReportKind[]; max_days: number }>("/reports/kinds") });
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100") });
  const drivers = useQuery({ queryKey: ["drivers", "all"], queryFn: () => api<Page<Driver>>("/drivers?page_size=100"), enabled: can("drivers.read") });
  const today = todayStr();
  const [kind, setKind] = useState("daily");
  const [fmt, setFmt] = useState<"xlsx" | "pdf">("xlsx");
  const [anchor, setAnchor] = useState(today);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [vehicle, setVehicle] = useState("");
  const [driver, setDriver] = useState("");

  const kinds = kindsQ.data?.kinds ?? [];
  const meta = kinds.find((k) => k.kind === kind);
  const isAnchor = PERIOD_KINDS.includes(kind);
  const needsPeriod = !!meta?.needs.includes("period");
  const needsVehicle = !!meta?.needs.includes("vehicle_id");
  const optVehicle = !!meta?.optional?.includes("vehicle_id");
  const optDriver = !!meta?.optional?.includes("driver_id");

  const errors: string[] = [];
  if (isAnchor && anchor > today) errors.push(t("rp.future"));
  if (needsPeriod) {
    if (from > to) errors.push(t("route.range_order"));
    else if (daysBetween(from, to) > (kindsQ.data?.max_days ?? 92)) errors.push(t("rp.max_range"));
    if (to > today) errors.push(t("rp.future"));
  }
  if (needsVehicle && !vehicle) errors.push(t("rp.need_vehicle"));

  const preset = (p: string) => {
    const d = {
      today: [today, today], yesterday: [addDays(today, -1), addDays(today, -1)], week: [weekStart(today), today],
      prev_week: [addDays(weekStart(today), -7), addDays(weekStart(today), -1)], month: [monthStart(today), today],
      prev_month: [monthStart(prevMonthDay(today)), prevMonthDay(today)],
    }[p] as [string, string];
    if (isAnchor) setAnchor(kind === "monthly" && p === "month" ? today : d[1] > today ? today : d[1]);
    else { setFrom(d[0]); setTo(d[1]); }
  };

  const create = useMutation({
    mutationFn: () => api("/reports", { method: "POST", body: JSON.stringify({
      kind, format: fmt, ...(isAnchor ? { anchor_date: anchor } : {}), ...(needsPeriod ? { date_from: from, date_to: to } : {}),
      ...((needsVehicle || optVehicle) && vehicle ? { vehicle_id: vehicle } : {}), ...(optDriver && driver ? { driver_id: driver } : {}) }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["reports"] }); toast(t("rp.created_ok")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold text-brand-900">{t("rp.title")}</h1>
      {canWrite && (
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="font-semibold text-brand-900">{t("rp.new")}</h2>
          <QueryState isLoading={kindsQ.isLoading} isError={kindsQ.isError} empty={false} refetch={kindsQ.refetch}>
            <form noValidate className="grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); if (errors.length === 0) create.mutate(); }}>
              <Field label={t("rp.kind")}>
                <select className={inputCls} value={kind} onChange={(e) => setKind(e.target.value)}>
                  {kinds.map((k) => <option key={k.kind} value={k.kind} disabled={!k.implemented}>{k.label}{k.implemented ? "" : ` (${t("rp.unavailable")})`}</option>)}
                </select>
              </Field>
              {meta?.note && <p className="self-end text-xs text-slate-500 md:col-span-2">{meta.note}</p>}
              {isAnchor && <Field label={t("rp.anchor")}><input type="date" className={inputCls} value={anchor} max={today} onChange={(e) => setAnchor(e.target.value)} /></Field>}
              {needsPeriod && <>
                <Field label={t("rp.from")}><input type="date" className={inputCls} value={from} max={today} onChange={(e) => setFrom(e.target.value)} /></Field>
                <Field label={t("rp.to")}><input type="date" className={inputCls} value={to} max={today} onChange={(e) => setTo(e.target.value)} /></Field>
              </>}
              {(needsVehicle || optVehicle) && (
                <Field label={t("rp.vehicle")}>
                  <select className={inputCls} value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
                    <option value="">{needsVehicle ? t("route.pick_vehicle") : t("rp.vehicle_all")}</option>
                    {vehicles.data?.items.map((v) => <option key={v.id} value={v.id}>{v.plate_number}</option>)}
                  </select>
                </Field>
              )}
              {optDriver && (
                <Field label={t("rp.driver")}>
                  <select className={inputCls} value={driver} onChange={(e) => setDriver(e.target.value)}>
                    <option value="">{t("rp.driver_all")}</option>
                    {drivers.data?.items.map((d) => <option key={d.id} value={d.id}>{d.last_name} {d.first_name}</option>)}
                  </select>
                </Field>
              )}
              <fieldset className="flex items-end gap-4 text-sm"><legend className="mb-1 font-medium">{t("rp.format")}</legend>
                {(["xlsx", "pdf"] as const).map((f) => <label key={f} className="flex items-center gap-1"><input type="radio" name="fmt" checked={fmt === f} onChange={() => setFmt(f)} />{f === "xlsx" ? "Excel (.xlsx)" : "PDF"}</label>)}
              </fieldset>
              {(isAnchor || needsPeriod) && (
                <div className="flex flex-wrap items-end gap-2 md:col-span-3" role="group" aria-label="presets">
                  {["today", "yesterday", "week", "prev_week", "month", "prev_month"].map((p) => <button type="button" key={p} className={btnGhost} onClick={() => preset(p)}>{t(`rp.preset.${p}`)}</button>)}
                </div>
              )}
              {errors.map((e) => <p key={e} role="alert" className="text-sm text-red-600 md:col-span-3">{e}</p>)}
              <div className="md:col-span-3"><button className={btnPrimary} disabled={create.isPending || errors.length > 0 || !meta?.implemented}>{create.isPending ? t("rp.creating") : t("rp.create")}</button></div>
              <p className="text-xs text-slate-500 md:col-span-3">{t("rp.bg_hint")}</p>
            </form>
          </QueryState>
        </section>
      )}
      <Jobs canWrite={canWrite} kinds={kinds} />
    </div>
  );
}
