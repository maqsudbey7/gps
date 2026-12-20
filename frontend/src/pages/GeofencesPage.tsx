import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import GeofenceMap, { type Draft } from "../components/GeofenceMap";
import { Field, QueryState, btnGhost, btnPrimary, inputCls, useToast } from "../components/ui";
import { t } from "../i18n";
import { formatDateTime, formatDuration } from "../lib/format";
import type { Geofence, Page, Vehicle } from "../lib/types";

interface Form {
  id: string | null; name: string; description: string; shape: "circle" | "polygon"; radius: string; hysteresis: string; confirm: string;
  allVehicles: boolean; vehicleIds: string[]; useSchedule: boolean; days: number[]; from: string; to: string; active: boolean;
}

const blank = (): Form => ({ id: null, name: "", description: "", shape: "circle", radius: "300", hysteresis: "20", confirm: "2", allVehicles: false,
  vehicleIds: [], useSchedule: false, days: [0, 1, 2, 3, 4], from: "08:00", to: "18:00", active: true });

function fromFence(g: Geofence): Form {
  return { id: g.id, name: g.name, description: g.description ?? "", shape: g.shape, radius: String(g.radius_m ?? 300), hysteresis: String(g.hysteresis_m),
    confirm: String(g.confirm_points), allVehicles: g.all_vehicles, vehicleIds: g.vehicle_ids, useSchedule: !!g.schedule,
    days: g.schedule?.days ?? [0, 1, 2, 3, 4, 5, 6], from: g.schedule?.from ?? "08:00", to: g.schedule?.to ?? "18:00", active: g.active };
}

function Events({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["gf-events", id], queryFn: () => api<{ total: number; stats: { visits: number; total_inside_s: number };
    items: { id: string; vehicle_plate: string | null; kind: "enter" | "exit"; at: string; duration_s: number | null; in_schedule: boolean }[] }>(`/geofences/${id}/events?page_size=20`) });
  return (
    <QueryState isLoading={q.isLoading} isError={q.isError} empty={false} refetch={q.refetch}>
      {q.data && (
        <div className="text-sm">
          <div className="mb-2 flex gap-4"><span>{t("gf.stats")}: <b>{q.data.stats.visits}</b></span><span>{t("gf.inside")}: <b>{formatDuration(q.data.stats.total_inside_s)}</b></span></div>
          {q.data.items.length === 0 ? <p className="text-slate-500">{t("gf.no_events")}</p> : (
            <ul className="max-h-48 space-y-1 overflow-y-auto" aria-label={t("gf.events")}>
              {q.data.items.map((e) => (
                <li key={e.id}>{formatDateTime(e.at)} · <b>{e.vehicle_plate}</b> · {t(`gf.${e.kind}`)}{e.duration_s != null && ` (${t("gf.dur")} ${formatDuration(e.duration_s)})`}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </QueryState>
  );
}

export default function GeofencesPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const canWrite = can("geofences.write");
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [center, setCenter] = useState<[number, number] | null>(null);
  const [poly, setPoly] = useState<[number, number][]>([]);

  const list = useQuery({ queryKey: ["geofences", "all"], queryFn: () => api<Page<Geofence>>("/geofences?page_size=100") });
  const vehicles = useQuery({ queryKey: ["vehicles", "all"], queryFn: () => api<Page<Vehicle>>("/vehicles?page_size=100"), enabled: !!form });
  const fences = list.data?.items ?? [];

  const draft: Draft | null = form ? { shape: form.shape, center, radius: Number(form.radius) || 0, polygon: poly } : null;

  const startNew = () => { setForm(blank()); setCenter(null); setPoly([]); setSelected(null); };
  const startEdit = (g: Geofence) => {
    setForm(fromFence(g)); setCenter(g.center_lat != null && g.center_lon != null ? [g.center_lat, g.center_lon] : null);
    setPoly((g.polygon as [number, number][] | null) ?? []);
  };
  const onMapClick = (lat: number, lon: number) => {
    if (!form) return;
    if (form.shape === "circle") setCenter([lat, lon]); else setPoly((p) => [...p, [lat, lon]]);
  };

  const errors: Record<string, string> = {};
  if (form) {
    if (!form.name.trim()) errors.name = t("common.required");
    const r = Number(form.radius);
    if (form.shape === "circle") {
      if (!center) errors.shape = t("gf.need_center");
      if (Number.isNaN(r) || r < 10 || r > 100000) errors.radius = t("gf.radius_range");
    } else if (poly.length < 3) errors.shape = t("gf.need_polygon");
    const h = Number(form.hysteresis), c = Number(form.confirm);
    if (Number.isNaN(h) || h < 0 || h > 500) errors.hysteresis = "0 – 500";
    if (!Number.isInteger(c) || c < 1 || c > 10) errors.confirm = "1 – 10";
    if (form.useSchedule && form.days.length === 0) errors.days = t("common.required");
  }

  const save = useMutation({
    mutationFn: (f: Form) => {
      const body = {
        name: f.name.trim(), description: f.description.trim() || null, shape: f.shape,
        center_lat: f.shape === "circle" ? center![0] : null, center_lon: f.shape === "circle" ? center![1] : null,
        radius_m: f.shape === "circle" ? Number(f.radius) : null, polygon: f.shape === "polygon" ? poly : null,
        all_vehicles: f.allVehicles, vehicle_ids: f.allVehicles ? [] : f.vehicleIds, hysteresis_m: Number(f.hysteresis), confirm_points: Number(f.confirm),
        schedule: f.useSchedule ? { days: f.days, from: f.from, to: f.to } : null, active: f.active,
      };
      return f.id ? api<Geofence>(`/geofences/${f.id}`, { method: "PUT", body: JSON.stringify(body) }) : api<Geofence>("/geofences", { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: (g) => { qc.invalidateQueries({ queryKey: ["geofences"] }); toast(t("common.saved")); setForm(null); setSelected(g.id); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });
  const archive = useMutation({
    mutationFn: (id: string) => api(`/geofences/${id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["geofences"] }); setSelected(null); setForm(null); toast(t("common.saved")); },
    onError: (e) => toast(e instanceof ApiError ? e.message : t("common.error"), "err"),
  });

  const sel = fences.find((g) => g.id === selected) ?? null;
  const set = (p: Partial<Form>) => setForm((f) => (f ? { ...f, ...p } : f));
  const toggle = (arr: number[] | string[], v: never) => (arr as never[]).includes(v) ? (arr as never[]).filter((x) => x !== v) : [...(arr as never[]), v];

  return (
    <div className="flex h-[calc(100vh-7rem)] min-h-[520px] flex-col gap-3 lg:flex-row">
      <aside className="flex w-full flex-col gap-3 overflow-y-auto lg:w-96 lg:shrink-0">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold text-brand-900">{t("gf.title")}</h1>
          {canWrite && !form && <button className={btnPrimary} onClick={startNew}>{t("gf.new")}</button>}
        </div>

        {!form && (
          <QueryState isLoading={list.isLoading} isError={list.isError} empty={fences.length === 0} refetch={list.refetch}>
            <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white" aria-label={t("gf.title")}>
              {fences.map((g) => (
                <li key={g.id}>
                  <button className={`w-full px-3 py-2 text-left text-sm ${g.id === selected ? "bg-brand-50" : "hover:bg-slate-50"}`} onClick={() => setSelected(g.id)} aria-pressed={g.id === selected}>
                    <span className="font-medium">{g.name}</span>
                    <span className="block text-xs text-slate-500">{t(`gf.${g.shape}`)}{!g.active && " · nofaol"}{g.all_vehicles ? ` · ${t("gf.all_vehicles")}` : ` · ${g.vehicle_ids.length} ta transport`}</span>
                  </button>
                </li>
              ))}
            </ul>
          </QueryState>
        )}

        {!form && sel && (
          <section className="rounded-xl border border-slate-200 bg-white p-3" data-testid="gf-detail">
            <div className="mb-2 flex items-start justify-between gap-2">
              <div><div className="font-semibold text-brand-900">{sel.name}</div>{sel.description && <div className="text-sm text-slate-500">{sel.description}</div>}</div>
              {canWrite && <div className="flex gap-2">
                <button className={btnGhost} onClick={() => startEdit(sel)}>{t("common.edit")}</button>
                <button className={btnGhost} onClick={() => confirm(t("common.confirm_archive")) && archive.mutate(sel.id)}>{t("common.archive")}</button>
              </div>}
            </div>
            <h2 className="mb-1 text-sm font-medium">{t("gf.events")}</h2>
            <Events id={sel.id} />
          </section>
        )}

        {form && (
          <form noValidate className="space-y-3 rounded-xl border border-slate-200 bg-white p-3" onSubmit={(e) => { e.preventDefault(); if (Object.keys(errors).length === 0) save.mutate(form); }}>
            <h2 className="font-semibold text-brand-900">{form.id ? t("gf.edit") : t("gf.new")}</h2>
            <Field label={t("gf.name")} error={errors.name}><input className={inputCls} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
            <Field label={t("gf.description")}><input className={inputCls} value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
            <fieldset className="flex gap-4 text-sm"><legend className="mb-1 font-medium">{t("gf.shape")}</legend>
              {(["circle", "polygon"] as const).map((s) => (
                <label key={s} className="flex items-center gap-1"><input type="radio" name="shape" checked={form.shape === s} onChange={() => set({ shape: s })} />{t(`gf.${s}`)}</label>))}
            </fieldset>
            <p className="text-xs text-slate-500">{form.shape === "circle" ? t("gf.center_hint") : t("gf.polygon_hint")}</p>
            {errors.shape && <p role="alert" className="text-xs text-red-600">{errors.shape}</p>}
            {form.shape === "circle"
              ? <Field label={t("gf.radius")} error={errors.radius}><input inputMode="decimal" className={inputCls} value={form.radius} onChange={(e) => set({ radius: e.target.value })} /></Field>
              : <div className="flex gap-2"><button type="button" className={btnGhost} disabled={poly.length === 0} onClick={() => setPoly((p) => p.slice(0, -1))}>{t("gf.undo")}</button>
                  <button type="button" className={btnGhost} disabled={poly.length === 0} onClick={() => setPoly([])}>{t("gf.clear")}</button><span className="self-center text-xs text-slate-500">{poly.length} ta</span></div>}
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("gf.hysteresis")} error={errors.hysteresis}><input inputMode="decimal" className={inputCls} value={form.hysteresis} onChange={(e) => set({ hysteresis: e.target.value })} /></Field>
              <Field label={t("gf.confirm")} error={errors.confirm}><input inputMode="numeric" className={inputCls} value={form.confirm} onChange={(e) => set({ confirm: e.target.value })} /></Field>
            </div>
            <p className="text-xs text-slate-500">{t("gf.hysteresis_hint")}</p>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.allVehicles} onChange={(e) => set({ allVehicles: e.target.checked })} />{t("gf.all_vehicles")}</label>
            {!form.allVehicles && (
              <fieldset><legend className="text-sm font-medium">{t("gf.vehicles")}</legend>
                <div className="mt-1 flex max-h-28 flex-wrap gap-3 overflow-y-auto">{vehicles.data?.items.map((v) => (
                  <label key={v.id} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={form.vehicleIds.includes(v.id)}
                    onChange={() => set({ vehicleIds: toggle(form.vehicleIds, v.id as never) as string[] })} />{v.plate_number}</label>))}</div>
              </fieldset>
            )}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.useSchedule} onChange={(e) => set({ useSchedule: e.target.checked })} />{t("gf.schedule")}</label>
            {form.useSchedule && (
              <div className="space-y-2 rounded-lg bg-slate-50 p-2">
                <div className="flex flex-wrap gap-2" role="group" aria-label={t("gf.schedule_days")}>{[0, 1, 2, 3, 4, 5, 6].map((d) => (
                  <label key={d} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={form.days.includes(d)} onChange={() => set({ days: toggle(form.days, d as never) as number[] })} />{t(`gf.day.${d}`)}</label>))}</div>
                {errors.days && <p role="alert" className="text-xs text-red-600">{errors.days}</p>}
                <div className="grid grid-cols-2 gap-2">
                  <Field label={t("gf.from")}><input type="time" className={inputCls} value={form.from} onChange={(e) => set({ from: e.target.value })} /></Field>
                  <Field label={t("gf.to")}><input type="time" className={inputCls} value={form.to} onChange={(e) => set({ to: e.target.value })} /></Field>
                </div>
              </div>
            )}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />{t("gf.active")}</label>
            <div className="flex justify-end gap-2">
              <button type="button" className={btnGhost} onClick={() => setForm(null)}>{t("common.cancel")}</button>
              <button className={btnPrimary} disabled={save.isPending || Object.keys(errors).length > 0}>{save.isPending ? t("common.saving") : t("common.save")}</button>
            </div>
          </form>
        )}
      </aside>
      <div className="min-h-[320px] flex-1 overflow-hidden rounded-xl border border-slate-200">
        <GeofenceMap fences={fences} selectedId={selected} draft={draft} onMapClick={onMapClick} onSelect={(id) => { if (!form) setSelected(id); }} />
      </div>
    </div>
  );
}
